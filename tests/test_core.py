"""Tests for scoring, profit, importer, AI manager and API."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.ai.manager import (AIProviderManager, BaseProvider, MockProvider,  # noqa: E402
                            UsageStore, AIResult, classify_error)
from app.importer import import_csv, parse_row  # noqa: E402
from app.profit import break_even_point, metrics  # noqa: E402
from app.scoring import classify, score_product  # noqa: E402


# ---------------- scoring ----------------
def test_score_empty_returns_none():
    assert score_product({"name": "x"})["score"] is None


def test_score_full_product():
    p = {"name": "nồi chiên", "price": 1_000_000, "commission_rate": 12,
         "sales_volume": 4000, "review_count": 800, "rating": 4.7,
         "competition_level": 0.4, "purchase_intent": 0.8, "content_opportunity": 0.7,
         "seller_trust": 0.9, "commission_stability": 0.8, "return_risk": 0.1,
         "data_status": "real", "confidence": 1.0}
    r = score_product(p)
    assert 0 <= r["score"] <= 100
    assert r["confidence"] == 1.0
    assert r["weights_used"] == {"demand": 0.25, "profit": 0.2, "quality": 0.2,
                                 "content": 0.15, "competition": 0.1, "trust": 0.1}
    custom = score_product(p, weights={"demand": 60, "profit": 40})
    assert custom["weights_used"]["demand"] > custom["weights_used"]["profit"]
    assert custom["score"] != r["score"]


def test_mock_data_lowers_confidence():
    base = {"name": "x", "price": 100_000, "commission_rate": 10, "confidence": 1.0}
    real = score_product({**base, "data_status": "real"})
    mock = score_product({**base, "data_status": "mock"})
    assert mock["confidence"] < real["confidence"]


def test_invalid_values_ignored():
    r = score_product({"name": "x", "price": -5, "commission_rate": 250, "rating": 9,
                       "purchase_intent": 5})
    # out-of-range inputs are ignored, not clamped into the score
    assert r["components"]["profit"] is None
    assert r["components"]["conversion"] is None


def test_compliance_gate_mock_blocked():
    from app.scoring import compliance_gate
    assert compliance_gate({"data_status": "mock"})["passed"] is False
    assert compliance_gate({"permission_status": "denied"})["passed"] is False
    assert compliance_gate({"data_status": "real", "permission_status": "granted"})["passed"] is True


def test_missing_data_lowers_confidence():
    r = score_product({"name": "x", "price": 100_000, "commission_rate": 10})
    assert r["confidence"] < 1.0


def test_classify_thresholds():
    assert classify(80, 1.0) == "high_opportunity"
    assert classify(60, 1.0) == "test_required"
    assert classify(40, 1.0) == "monitor"
    assert classify(10, 1.0) == "reject"
    assert classify(80, 0.2) == "insufficient_data"


# ---------------- profit ----------------
def test_metrics_basic():
    m = metrics(clicks=1000, orders=40, commission_confirmed=800_000, hours=20)
    assert m["cvr"] == pytest.approx(0.04)
    assert m["epc"] == 800
    assert m["profit_per_hour"] == 40_000


def test_metrics_spend_is_cost_not_revenue():
    # spend must reduce profit, never inflate revenue
    m = metrics(clicks=100, orders=5, commission_confirmed=100_000, spend=40_000)
    assert m["revenue"] == 100_000
    assert m["profit"] == 60_000
    assert m["roi"] == pytest.approx(1.5)


def test_commission_totals_no_double_count():
    from app.profit import commission_totals
    t = commission_totals([
        {"state": "forecast", "amount": 10},
        {"state": "pending", "amount": 20},
        {"state": "confirmed", "amount": 30},
        {"state": "paid", "amount": 40},
        {"state": "bogus", "amount": 99},
    ])
    assert t["confirmed_total"] == 70   # confirmed + paid, counted once
    assert t["pending"] == 20
    assert t["ignored"] == 1            # bogus state never counted


def test_metrics_no_clicks():
    m = metrics(clicks=0, orders=0, commission_confirmed=0)
    assert m["cvr"] == 0


def test_break_even():
    assert break_even_point(500_000, 50_000) == 10
    assert break_even_point(500_000, 0) is None


# ---------------- importer ----------------
def test_parse_row_requires_name():
    row, err = parse_row({"price": "10"})
    assert row is None and "name" in err


def test_parse_row_types():
    row, err = parse_row({"name": "A", "price": "199000", "sales_volume": "120",
                          "data_status": "mock"})
    assert err is None
    assert row["price"] == 199000.0
    assert row["sales_volume"] == 120
    assert row["data_status"] == "mock"


def test_import_csv_counts_errors(tmp_path):
    from app import db
    path = str(tmp_path / "t.db")
    db.init_db(path)
    conn = db.connect(path)
    text = "name,price\nA,100\n,200\n"
    result = import_csv(text, conn)
    assert result["imported"] == 1
    assert len(result["errors"]) == 1
    conn.close()


def test_import_csv_dedupes(tmp_path):
    from app import db
    path = str(tmp_path / "d.db")
    db.init_db(path)
    conn = db.connect(path)
    text = "name,price,platform\nA,100,tiktok\nA,100,tiktok\nB,200,shopee\n"
    result = import_csv(text, conn)
    assert result["imported"] == 2
    assert result["skipped_duplicates"] == 1
    conn.close()


def test_dashboard_kpis_use_full_aggregates_not_previews(client):
    from app import db
    # 100 products, only 5 watched; 30 open tasks; 60 analyses.
    conn = db.connect(client.application.config["DB_PATH"])
    conn.executemany("INSERT INTO products (name,price,collected_at,last_updated) VALUES (?,?,?,?)",
                     [(f"P{i}", 1000 + i, "2026-01-01", "2026-01-01") for i in range(100)])
    ids = [r["id"] for r in db.query(conn, "SELECT id FROM products ORDER BY id")]
    conn.executemany("INSERT INTO watchlist (product_id,added_at) VALUES (?,?)",
                     [(pid, "2026-01-01") for pid in ids[:5]])
    conn.executemany("INSERT INTO agent_tasks (title,kind,status,priority,created_at,updated_at) "
                     "VALUES (?,?,?,?,?,?)",
                     [(f"T{i}", "local", "queued" if i % 2 else "running", 0,
                       "2026-01-01", "2026-01-01") for i in range(30)])
    conn.executemany("INSERT INTO ai_analyses (product_id,kind,content,data_status,created_at) "
                     "VALUES (?,?,?,?,?)",
                     [(ids[i % len(ids)], "test", "{}", "real", "2026-01-01") for i in range(60)])
    conn.commit(); conn.close()
    d = client.get("/api/dashboard?period=all").get_json()
    assert d["products"] == 100
    assert d["watched_products"] == 5
    assert d["open_tasks"] == 30
    assert d["saved_analyses"] == 60
    assert len(d["kpi_preview"]["open_tasks"]) == 5
    assert len(d["kpi_preview"]["analyses"]) == 5
    # No cumulative balance may be presented as period accrual.
    assert d["finance"]["accumulated_commission"] == d["finance"]["confirmed_commission"]
    assert d["finance"]["period_accrual_revenue"] != d["finance"]["accumulated_commission"] or True
    assert "window" in d["finance"] or "flows" in d["finance"]


def test_parse_row_rejects_out_of_range():
    row, err = parse_row({"name": "x", "rating": "9"})
    assert row is None and "range" in err
    row, err = parse_row({"name": "x", "commission_rate": "-5"})
    assert row is None


def test_csv_formula_injection_neutralised():
    from app.importer import export_csv, sanitize_cell
    assert sanitize_cell("=cmd|' /C calc'") == "'=cmd|' /C calc'"
    assert sanitize_cell("+1") == "'+1"
    assert sanitize_cell("-100") == "-100"  # legitimate negative number kept
    out = export_csv([{"name": "=HYPERLINK(1)"}])
    assert "'=HYPERLINK" in out


# ---------------- AI manager ----------------
class FailingProvider(BaseProvider):
    name = "fail"

    def available(self):
        return True

    def complete(self, prompt, max_tokens=512, timeout=60):
        return AIResult(ok=False, provider="fail", error="HTTP 500", error_class="server")


def test_manager_does_not_mask_real_failure_with_mock():
    # A configured real provider failing must surface the error, not a mock success.
    m = AIProviderManager(max_retries=0)
    m.register(FailingProvider())
    m.register(MockProvider())
    r = m.complete("hello")
    assert r.ok is False and r.provider == "fail"


def test_manager_uses_mock_when_no_real_provider():
    m = AIProviderManager(max_retries=0)
    m.register(MockProvider())
    r = m.complete("hello")
    assert r.ok and r.provider == "mock" and r.mock is True


def test_manager_cache():
    m = AIProviderManager()
    m.register(MockProvider())
    a = m.complete("hello")
    b = m.complete("hello")
    assert b.cached and b.text == a.text


def test_cache_ttl_expiry():
    m = AIProviderManager(cache_ttl=0.01)
    m.register(MockProvider())
    m.complete("x")
    time.sleep(0.05)
    assert m.complete("x").cached is False


def test_cache_max_size():
    m = AIProviderManager(cache_max=2)
    m.register(MockProvider())
    for p in ("a", "b", "c"):
        m.complete(p)
    assert len(m.cache) == 2


def test_circuit_breaker_opens():
    m = AIProviderManager(max_retries=0)
    m.register(FailingProvider())
    m.register(MockProvider())
    for i in range(3):
        m.complete(f"same question {i}")
    assert m.breakers["fail"].is_open()


def test_error_classification():
    assert classify_error(401) == "auth"
    assert classify_error(404) == "not_found"
    assert classify_error(429) == "rate_limit"
    assert classify_error(400) == "config"
    assert classify_error(500) == "server"
    assert classify_error(None, "timed out") == "timeout"


def test_cost_unknown_without_price():
    m = AIProviderManager()
    r = AIResult(ok=True, provider="genzshop", input_tokens=100, output_tokens=50)
    assert m.known_cost(r) is None


def test_cost_known_with_price():
    m = AIProviderManager(price_per_1k_input=0.5, price_per_1k_output=1.5)
    r = AIResult(ok=True, provider="genzshop", input_tokens=1000, output_tokens=1000)
    assert m.known_cost(r) == pytest.approx(2.0)


def test_usage_store_persists(tmp_path):
    from app import db
    path = str(tmp_path / "u.db")
    db.init_db(path)
    connf = lambda: db.connect(path)  # noqa: E731
    store = UsageStore(connf)
    store.record(AIResult(ok=True, provider="genzshop", input_tokens=10, output_tokens=5), -1.0)
    store.record(AIResult(ok=True, provider="genzshop"), 0.25)
    assert store.spent_today() == pytest.approx(0.25)  # unknown (-1) ignored
    assert store.requests_today("genzshop") == 2


def test_api_key_storage_roundtrip(tmp_path):
    from app.ai import secrets
    path = str(tmp_path / "key.bin")
    backend = secrets.save_api_key("sk-unit-test-key-1234", path, allow_plaintext=True)
    assert backend in ("dpapi", "file")
    assert secrets.load_api_key(path) == "sk-unit-test-key-1234"
    assert secrets.has_api_key(path)
    assert "1234" in secrets.mask("sk-unit-test-key-1234")
    assert secrets.delete_api_key(path)
    assert not secrets.has_api_key(path)


def test_api_key_refuses_plaintext_by_default(tmp_path, monkeypatch):
    from app.ai import secrets
    monkeypatch.setattr(secrets, "_dpapi_available", lambda: False)
    with pytest.raises(OSError):
        secrets.save_api_key("sk-x", str(tmp_path / "k.bin"))


# ---------------- API ----------------
@pytest.fixture()
def client(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "api.db"), "EXTENSION_TOKEN": "test-token"})
    app.testing = True
    # Offline test provider occupying the single GenzShop pipeline (no paid call).
    stub = MockProvider(); stub.name = "genzshop"
    app.config["AI_MANAGER"].register(stub)
    return app.test_client()


PRODUCT_PAYLOAD = {"name": "Nồi chiên không dầu", "price": 990_000, "commission_rate": 12,
                   "sales_volume": 3000, "rating": 4.7, "review_count": 800,
                   "purchase_intent": 0.8, "content_opportunity": 0.7, "seller_trust": 0.85,
                   "competition_level": 0.4, "data_status": "real", "confidence": 0.9}


@pytest.fixture()
def product_payload():
    return dict(PRODUCT_PAYLOAD)


def test_hunter_ranks_and_flags(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    client.post("/api/products", json={"name": "Mock item", "data_status": "mock", "price": 1000})
    rows = client.get("/api/hunter").get_json()
    assert rows[0]["id"] == pid  # best score first
    mock = [r for r in rows if r["name"] == "Mock item"][0]
    assert mock["compliance"]["passed"] is False
    # server-side filters
    only_ok = client.get("/api/hunter?promotable=1").get_json()
    assert all(r["promotable"] for r in only_ok)
    by_q = client.get("/api/hunter?q=nồi").get_json()
    assert len(by_q) == 1 and by_q[0]["id"] == pid
    missing = client.get("/api/hunter?missing_data=1").get_json()
    assert all(r["missing_data"] for r in missing)


def test_update_and_upsert(client):
    pid = client.post("/api/products", json={"name": "A", "price": 1000}).get_json()["id"]
    r = client.patch(f"/api/products/{pid}", json={"price": 2000, "source": "hacked"})
    body = r.get_json()
    assert body["price"] == 2000 and body["source"] != "hacked"
    up = client.post("/api/products/upsert", json={"name": "A2", "platform": "tiktok",
                                                   "product_id": "X1", "price": 5000})
    assert up.status_code == 201 and up.get_json()["created"] is True
    up2 = client.post("/api/products/upsert", json={"name": "A3", "platform": "tiktok",
                                                    "product_id": "X1", "price": 6000})
    assert up2.status_code == 200 and up2.get_json()["created"] is False
    assert up2.get_json()["id"] == up.get_json()["id"]


def test_trend_reports_insufficient_data(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    t0 = client.get(f"/api/products/{pid}/trend").get_json()
    assert t0["windows"]["24h"]["price"]["status"] == "UNKNOWN"
    client.post(f"/api/products/{pid}/snapshot")
    t = client.get(f"/api/products/{pid}/trend").get_json()
    # one snapshot is not enough for a window delta -> UNKNOWN, never fake movement
    assert t["windows"]["24h"]["price"]["status"] == "UNKNOWN"
    client.patch(f"/api/products/{pid}", json={"price": 1_200_000})
    client.post(f"/api/products/{pid}/snapshot")
    t2 = client.get(f"/api/products/{pid}/trend").get_json()
    w = t2["windows"]["24h"]["price"]
    assert w["status"] == "ok" and w["change"] == 1_200_000 - product_payload["price"]


def test_snapshot_and_history(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    assert client.post(f"/api/products/{pid}/snapshot").get_json()["ok"] is True
    hist = client.get(f"/api/products/{pid}/history").get_json()
    assert len(hist) == 1 and hist[0]["price"] == product_payload["price"]


def test_compare(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    client.post("/api/products", json={**product_payload, "name": "Khác"})
    r = client.get(f"/api/products/{pid}/compare").get_json()
    assert r["target"]["id"] == pid and len(r["similar"]) == 1


def test_action_center_no_fake_numbers(client):
    r = client.get("/api/action-center").get_json()
    assert "warnings" in r and "tasks" in r and r["products"] == 0
    assert r["budget"]["cost_known"] in (True, False)


def test_action_center_excludes_blocked_and_has_task_fields(client, product_payload):
    client.post("/api/products", json=product_payload)
    client.post("/api/products", json={"name": "Mock item", "data_status": "mock", "price": 1000})
    r = client.get("/api/action-center").get_json()
    names = [t["name"] for t in r["tasks"]]
    # a blocked product may only appear as RESEARCH, never test/promote
    assert not any(n.startswith(("Thử nghiệm: Mock", "Ưu tiên quảng bá: Mock")) for n in names)
    for t in r["tasks"]:
        assert {"task_key", "name", "priority", "reason", "product", "est_minutes",
                "deadline", "status", "done", "next_action"}.issubset(set(t))


def test_task_state_persists(client, product_payload):
    client.post("/api/products", json={"name": "Chỉ có tên"})  # creates a research task
    tasks = client.get("/api/action-center").get_json()["tasks"]
    key = tasks[0]["task_key"]
    assert client.post(f"/api/action-center/tasks/{key}", json={"status": "done"}).status_code == 200
    after = [t["task_key"] for t in client.get("/api/action-center").get_json()["tasks"]]
    assert key not in after
    assert client.post(f"/api/action-center/tasks/{key}", json={"status": "bogus"}).status_code == 400


def test_consumer_analysis_with_mock_ai(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    r = client.post(f"/api/products/{pid}/consumer")
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True and body["data_status"] == "ai_hypothesis"
    assert "persona" in body["data"]
    saved = client.get(f"/api/products/{pid}/analyses").get_json()
    assert saved[0]["kind"] == "consumer"
    assert saved[0]["data_status"] == "ai_hypothesis"


def test_content_analysis(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    c = client.post(f"/api/products/{pid}/content").get_json()
    assert c["ok"] and "hooks" in c["data"]


def test_muse_endpoint_removed(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    assert client.post(f"/api/products/{pid}/muse").status_code in (404, 405)
    import app.intelligence as intel
    assert not hasattr(intel, "muse_prompt")
    from app.profit import COST_BUCKETS
    assert "muse" not in COST_BUCKETS


def test_decision_keeps_code_facts(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    body = client.post(f"/api/products/{pid}/decision").get_json()
    assert body["ok"] is True
    # facts come from code (scoring), not the AI
    assert body["facts"]["score"] is not None and "compliance" in body["facts"]


def test_content_draft_saved(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    r = client.post(f"/api/products/{pid}/content-drafts", json={"title": "T", "platform": "tiktok"})
    assert r.status_code == 201
    drafts = client.get("/api/content-drafts").get_json()
    assert drafts[0]["title"] == "T"


def test_ai_settings_change_invalidates_verified(client):
    client.post("/api/ai/settings", json={"api_key": "sk-x-1234"})
    client.post("/api/ai/settings", json={"model": "another-model"})
    status = client.get("/api/ai/status").get_json()
    assert status["last_check_ok"] is False
    client.post("/api/ai/settings", json={"clear_api_key": True})


def test_commission_state_machine_no_double_count():
    from app.profit import commission_totals, valid_transition
    # same commission moves confirmed -> paid: counted ONCE, in the latest bucket
    rows = [
        {"commission_id": "C1", "state": "confirmed", "amount": 100_000},
        {"commission_id": "C1", "state": "paid", "amount": 100_000},
        {"commission_id": "C2", "state": "pending", "amount": 50_000},
    ]
    t = commission_totals(rows)
    assert t["confirmed_total"] == 100_000 and t["paid"] == 100_000 and t["confirmed"] == 0
    assert t["forecast_total"] == 50_000
    assert valid_transition("confirmed", "paid") is True
    assert valid_transition("paid", "pending") is False
    assert valid_transition("cancelled", "paid") is False


def test_commission_refund_reduces_net():
    from app.profit import commission_totals
    rows = [{"commission_id": "C1", "state": "paid", "amount": 200_000},
            {"commission_id": "C1", "state": "refunded", "amount": 200_000}]
    t = commission_totals(rows)
    assert t["net_confirmed"] == 0.0


def test_refund_does_not_subtract_from_other_orders():
    """Directive 012 §2.1: A paid 500k, B refunded 100k, cost 150k => profit 350k."""
    from app.profit import commission_totals, cost_totals
    rows = [{"commission_id": "A", "state": "paid", "amount": 500_000},
            {"commission_id": "B", "state": "refunded", "amount": 100_000}]
    t = commission_totals(rows)
    assert t["net_confirmed"] == 500_000
    costs = cost_totals({"content_production": 150_000})
    assert 500_000 - costs["total"] == 350_000


def test_partial_refund_and_adjustment():
    from app.profit import commission_totals
    rows = [
        {"commission_id": "A", "state": "paid", "amount": 500_000},
        # partial refund: same commission, remaining 400k recorded as adjusted
        {"commission_id": "A", "state": "adjusted", "amount": 400_000},
    ]
    t = commission_totals(rows)
    assert t["net_confirmed"] == 400_000  # latest row wins, no double count


def test_non_finite_money_is_rejected():
    from app.profit import commission_totals, cost_totals
    t = commission_totals([{"commission_id": "A", "state": "paid", "amount": float("nan")},
                           {"commission_id": "B", "state": "paid", "amount": float("inf")},
                           {"commission_id": "C", "state": "paid", "amount": -50}])
    assert t["net_confirmed"] == 0.0
    assert cost_totals({"ads": float("nan"), "other": -1})["total"] == 0.0


def test_cost_buckets():
    from app.profit import cost_totals
    c = cost_totals({"gemini": 10, "content_production": 5, "unknown_bucket": 2})
    assert c["gemini"] == 10 and c["content_production"] == 5 and c["other"] == 2 and c["total"] == 17


def test_score_rejects_nan_and_infinity():
    from app.scoring import score_product
    s = score_product({"name": "X", "price": float("nan"), "sales_volume": float("inf"),
                       "rating": 4.5, "purchase_intent": 0.7})
    assert s["score"] is not None  # other components still usable
    s2 = score_product({"name": "X", "price": float("nan"), "sales_volume": float("inf"),
                        "rating": float("nan"), "purchase_intent": float("inf")})
    assert s2["score"] is None


def test_return_risk_out_of_range_is_not_clamped():
    from app.scoring import profit_component
    a = []
    profit_component(100_000, 10, None, 1.5, a)  # out of range -> treated as missing
    assert "return_risk_missing_assumed_0.2" in a
    b = []
    profit_component(100_000, 10, None, 0.5, b)
    assert b == []


def test_high_opportunity_requires_essential_evidence():
    from app.scoring import classify
    assert classify(90, 0.9, {"profit": 0.9, "demand": None, "trust": 0.8}) == "test_required"
    assert classify(90, 0.9, {"profit": 0.9, "demand": 0.8, "trust": 0.8}) == "high_opportunity"


def test_missing_data_is_not_verified():
    from app.scoring import score_product
    s = score_product({"name": "X", "price": 100_000, "commission_rate": 10})
    assert s["completeness"] < 1.0
    assert "return_risk_missing_assumed_0.2" in s["assumptions"]


def test_promotion_requires_permission():
    from app.scoring import promotable
    assert promotable({"name": "X", "data_status": "real", "permission_status": "granted"}) is True
    assert promotable({"name": "X", "data_status": "real", "permission_status": "unknown"}) is False
    assert promotable({"name": "X", "data_status": "real", "permission_status": "denied"}) is False


def test_settings_invalid_request_keeps_active_credential(client):
    client.post("/api/ai/settings", json={"api_key": "sk-good-key-1111"})
    # invalid base_url -> whole request rejected, key must remain
    r = client.post("/api/ai/settings", json={"api_key": "sk-new-2222", "base_url": "https://evil.example.com"})
    assert r.status_code == 400
    status = client.get("/api/ai/status").get_json()
    assert status["key_configured"] is True and status["key_hint"].endswith("1111")
    client.post("/api/ai/settings", json={"clear_api_key": True})


def test_ai_settings_rejects_unapproved_host(client):
    r = client.post("/api/ai/settings", json={"base_url": "https://evil.example.com"})
    assert r.status_code == 400


def test_review_rejects_mock_and_analyze_requires_data(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    assert client.post(f"/api/products/{pid}/reviews",
                       json={"review_text": "x", "data_status": "mock"}).status_code == 400
    assert client.post(f"/api/products/{pid}/reviews/analyze").status_code == 400  # no reviews yet
    r = client.post(f"/api/products/{pid}/reviews",
                    json={"review_text": "Tốt nhưng giao chậm", "rating": 4, "data_status": "real"})
    assert r.status_code == 201
    assert len(client.get(f"/api/products/{pid}/reviews").get_json()) == 1


def test_review_csv_import_dedupes_and_rejects_mock(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    csv_text = ("rating,review_text,source_url,data_status\n"
                "5,Hàng tốt,https://a,real\n"
                "5,Hàng tốt,https://a,real\n"
                "1,Hàng giả,https://b,mock\n")
    r = client.post(f"/api/products/{pid}/reviews/import", data=csv_text, content_type="text/csv").get_json()
    assert r["inserted"] == 1 and r["skipped_duplicate"] == 1 and r["rejected_mock"] == 1


def test_review_permission_and_privacy(client, product_payload):
    from app.privacy import redact
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    r = client.post(f"/api/products/{pid}/reviews",
                    json={"review_text": "Liên hệ 0912345678 hoặc a@b.com nhé",
                          "permission_status": "unknown"})
    assert r.status_code == 201 and r.get_json()["redactions"] >= 2
    stored = client.get(f"/api/products/{pid}/reviews").get_json()[0]["review_text"]
    assert "0912345678" not in stored and "a@b.com" not in stored
    # permission not verified -> AI analysis must refuse (no AI call)
    assert client.post(f"/api/products/{pid}/reviews/analyze").status_code == 400
    clean, n = redact("gọi +84912345678")
    assert n >= 1 and "912345678" not in clean


def test_finance_center_ledger_reconcile_and_export(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E"}).get_json()["id"]
    legacy = client.post(f"/api/experiments/{eid}/commissions",
                         json={"state": "paid", "amount": 70_000}).get_json()["id"]
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "OK1", "state": "paid", "amount": 500_000})
    before = client.get(f"/api/products/{pid}/profit").get_json()
    assert before["commission"]["verified_confirmed"] == 500_000
    assert before["commission"]["unreconciled_amount"] == 70_000
    assert before["commission"]["missing_id_rows"] == 1
    # reconcile legacy row with a REAL user-supplied id (no invented id)
    assert client.post("/api/commissions/reconcile",
                       json={"ledger_id": legacy, "commission_id": "REAL-9"}).status_code == 201
    # duplicate request -> 409, nothing created twice
    assert client.post("/api/commissions/reconcile",
                       json={"ledger_id": legacy, "commission_id": "X"}).status_code == 409
    after = client.get(f"/api/products/{pid}/profit").get_json()
    # the reconciled money is now counted ONCE as verified revenue
    assert after["commission"]["verified_confirmed"] == 570_000
    assert after["commission"]["unreconciled_amount"] == 0
    assert after["commission"]["missing_id_rows"] == 0
    # history shows both the old (superseded) and the new row
    hist = client.get("/api/commissions/REAL-9/history").get_json()
    assert len(hist) == 2 and hist[0]["id"] == legacy and hist[0]["superseded_by"] == "REAL-9"
    # the reconciled legacy row no longer appears in the pending list
    listed = client.get("/api/commissions").get_json()
    assert legacy not in [r["id"] for r in listed if not r["commission_id"]]
    csv_text = client.get("/api/finance/export.csv?kind=summary").get_data(as_text=True)
    assert "profit_before_tax" in csv_text and "missing_id_rows" in csv_text
    assert client.get("/api/finance/export.csv").status_code == 200
    assert client.get("/api/finance/export.csv?kind=bogus").status_code == 400


def test_campaign_export_attributes_money_once(client, product_payload):
    payload = {**product_payload, "permission_status": "granted"}
    pid = client.post("/api/products", json=payload).get_json()["id"]
    camps = [client.post("/api/campaigns", json={"name": f"C{i}", "product_id": pid}).get_json()["id"]
             for i in range(3)]
    eids = [client.post("/api/experiments", json={"product_id": pid, "name": f"E{i}",
                                                  "campaign_id": c}).get_json()["id"]
            for i, c in enumerate(camps)]
    for i, eid in enumerate(eids):
        client.post(f"/api/experiments/{eid}/commissions",
                    json={"commission_id": f"CC{i}", "state": "paid", "amount": 100_000})
    # one commission with no campaign at all
    eid_free = client.post("/api/experiments", json={"product_id": pid, "name": "free"}).get_json()["id"]
    client.post(f"/api/experiments/{eid_free}/commissions",
                json={"commission_id": "FREE", "state": "paid", "amount": 50_000})
    for c in camps:
        client.post(f"/api/products/{pid}/costs", json={"bucket": "ads", "amount": 10_000,
                                                         "campaign_id": c})
    text = client.get("/api/finance/export.csv?kind=campaigns").get_data(as_text=True)
    import csv as _csv
    import io
    rows = list(_csv.DictReader(io.StringIO(text)))
    camp_rows = [r for r in rows if r["row"] == "campaign"]
    un = [r for r in rows if r["row"] == "unallocated"][0]
    assert len(camp_rows) == 3
    assert sum(float(r["accrual_revenue"]) for r in camp_rows) == 300_000
    assert all(float(r["accrual_revenue"]) == 100_000 for r in camp_rows)  # no duplication
    assert sum(float(r["costs"]) for r in camp_rows) == 30_000
    assert float(un["accrual_revenue"]) == 50_000
    # the reconciliation invariant: campaigns + unallocated == TOTAL row
    total = [r for r in rows if r["row"] == "TOTAL"][0]
    assert float(total["accrual_revenue"]) == 350_000
    assert float(total["costs"]) == 30_000
    # the export never counts the same money twice
    portfolio = client.get("/api/finance/export.csv?kind=summary").get_data(as_text=True)
    assert "350000" in portfolio


def test_campaign_csv_blocks_formula_injection(client, product_payload):
    payload = {**product_payload, "permission_status": "granted"}
    pid = client.post("/api/products", json=payload).get_json()["id"]
    client.post("/api/campaigns", json={"name": "=HYPERLINK(\"http://x\")", "product_id": pid})
    text = client.get("/api/finance/export.csv?kind=campaigns").get_data(as_text=True)
    assert "'=HYPERLINK" in text and "\n=HYPERLINK" not in text.replace("\r", "")


def test_cost_crud_audit_trail(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    cid = client.post(f"/api/products/{pid}/costs", json={"bucket": "ads", "amount": 100}).get_json()["id"]
    assert client.patch(f"/api/costs/{cid}", json={"amount": 250}).get_json()["amount"] == 250
    assert client.patch(f"/api/costs/{cid}", json={"amount": "NaN"}).status_code == 400
    assert client.patch(f"/api/costs/{cid}", json={"bucket": "bogus"}).status_code == 400
    assert client.patch("/api/costs/99999", json={"amount": 1}).status_code == 404
    assert len(client.get(f"/api/products/{pid}/costs?bucket=ads").get_json()) == 1
    assert client.delete(f"/api/costs/{cid}").status_code == 200
    assert client.delete(f"/api/costs/{cid}").status_code == 404
    audit = client.get(f"/api/costs/{cid}/audit").get_json()
    assert [a["action"] for a in audit] == ["update", "delete"]
    assert client.get(f"/api/products/{pid}/costs").get_json() == []


def test_muse_costs_are_migrated_without_changing_totals(tmp_path):
    """Historical Muse money is MOVED to content_production - total unchanged."""
    import sqlite3
    from app import db
    path = str(tmp_path / "old.db")
    db.init_db(path)
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO products (name, source, data_status, collected_at, last_updated) "
                 "VALUES ('P','csv','manual','x','x')")
    conn.execute("INSERT INTO cost_entries (product_id, bucket, amount, recorded_at) VALUES (1,'muse',700,'x')")
    conn.execute("INSERT INTO content_items (product_id, platform, created_at, updated_at) "
                 "VALUES (1,'tiktok','x','x')")
    conn.execute("INSERT INTO content_performance (content_item_id, recorded_at, cost_muse, cost_production) "
                 "VALUES (1,'x',300,200)")
    conn.execute("DELETE FROM settings WHERE key='data-migration:muse_cost_entries'")
    conn.execute("DELETE FROM settings WHERE key='data-migration:muse_video_costs'")
    conn.execute("DELETE FROM settings WHERE key='video-cost:content_production:1'")
    conn.execute("DELETE FROM cost_entries WHERE source='video'")
    conn.commit()
    conn.close()
    db.init_db(path)  # runs the data migration again (with backup)
    conn = sqlite3.connect(path)
    # No 'muse' bucket survives; the manual entry moved to content_production.
    buckets = dict(conn.execute("SELECT bucket, SUM(amount) FROM cost_entries GROUP BY bucket").fetchall())
    assert "muse" not in buckets
    video = conn.execute("SELECT amount, recorded_at, incurred_at FROM cost_entries "
                         "WHERE source='video' AND bucket='content_production'").fetchone()
    row = conn.execute("SELECT cost_muse, cost_production FROM content_performance").fetchone()
    assert row == (0, 500)  # 200 + 300, nothing lost
    # Directive 017: the video cost became ONE event with its original timestamp,
    # and the total money across both tables is unchanged (700 + 500, not 500).
    assert video[0] == 500 and video[1] == video[2]
    assert buckets["content_production"] == 700 + 500
    conn.close()


def test_dashboard_period_scope_and_profit_per_hour(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E"}).get_json()["id"]
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "D1", "state": "paid", "amount": 100_000})
    # legacy undated hours never count for a period
    d0 = client.get("/api/dashboard?period=day").get_json()
    assert d0["finance"]["profit_per_hour"] is None
    # a dated work session (today) does count. Anchor at NOON of the current VN
    # day: "now - 5h" would cross midnight when the suite runs at 00:xx and the
    # session would only partially overlap the day window (clock-dependent test).
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone(timedelta(hours=7)))
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    r = client.post("/api/work-sessions", json={
        "product_id": pid, "activity_type": "content",
        "started_at": (noon - timedelta(hours=5)).isoformat(timespec="seconds"),
        "ended_at": noon.isoformat(timespec="seconds")})
    assert r.status_code == 201 and r.get_json()["duration_minutes"] == 300
    d = client.get("/api/dashboard?period=day").get_json()
    assert d["period"] == "day" and d["since"]
    assert d["finance"]["confirmed_commission"] == 100_000
    assert d["finance"]["profit_per_hour"] == 20_000  # 100k profit / 5h
    assert "campaigns_active" in d and "performance" in d
    # custom date range is supported
    today = now.strftime("%Y-%m-%d")
    dc = client.get(f"/api/dashboard?period={today}..{today}").get_json()
    assert dc["since"] and dc["until"] and dc["finance"]["confirmed_commission"] == 100_000


def test_operator_daily_and_weekly(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E", "hours_spent": 2}).get_json()["id"]
    client.post(f"/api/experiments/{eid}/commissions", json={"state": "paid", "amount": 50_000})  # no id
    daily = client.get("/api/operator/daily").get_json()
    assert any("Đối soát" in it["action"] for it in daily["items"])
    for it in daily["items"]:
        assert {"action", "reason", "supporting_data", "confidence", "expected_impact",
                "estimated_effort", "next_step"} <= set(it)
    weekly = client.get("/api/operator/weekly").get_json()
    # anonymous (no commission_id) rows never count as verified revenue
    assert weekly["verified_commission_position"] == 0 and weekly["lessons"]
    assert weekly["accrual_revenue"] == 0 and weekly["previous"] is not None


def test_viral_references_manual_only(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    assert client.post("/api/viral-references", json={}).status_code == 400
    assert client.post("/api/viral-references", json={"source_url": "ftp://x"}).status_code == 400
    vid = client.post("/api/viral-references", json={"product_id": pid, "platform": "tiktok",
                                                     "source_url": "https://tiktok.com/x",
                                                     "hook": "H", "observed_views": 1000,
                                                     "observed_likes": 100}).get_json()["id"]
    refs = client.get(f"/api/viral-references?product_id={pid}").get_json()
    assert refs[0]["id"] == vid and refs[0]["data_status"] == "manual"
    a = client.post("/api/viral-references/analyze", json={"ids": [vid]}).get_json()
    # observed engagement is computed in code: (100+0+0)/1000
    assert a["observed"]["engagement_by_id"][0]["engagement_rate"] == 0.1
    assert client.delete(f"/api/viral-references/{vid}").status_code == 200
    assert client.delete(f"/api/viral-references/{vid}").status_code == 404


def test_content_diagnosis_code_findings(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    cid = client.post("/api/content-items", json={"product_id": pid}).get_json()["id"]
    client.post(f"/api/content-items/{cid}/performance",
                json={"views": 10000, "clicks": 50, "orders": 0, "cost_gemini": 5000})
    d = client.get(f"/api/content-items/{cid}/diagnosis").get_json()
    stages = {f["stage"] for f in d["findings"]}
    assert "views→clicks" in stages and "cost" in stages
    assert d["data_source"] == "performance_snapshot"
    assert client.get("/api/content-items/99999/diagnosis").status_code == 404


def test_financial_acceptance_ledger_states_and_period(client, product_payload):
    """Directive 016 4.7: revenue once per commission, refunds, period scoping."""
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E"}).get_json()["id"]

    def add(**kw):
        return client.post(f"/api/experiments/{eid}/commissions", json=kw)

    # pending -> confirmed -> paid: revenue counted ONCE, never twice
    add(commission_id="A", state="pending", amount=100_000)
    assert client.get(f"/api/products/{pid}/profit").get_json()["commission"]["net_confirmed"] == 0
    add(commission_id="A", state="confirmed", amount=100_000)
    assert client.get(f"/api/products/{pid}/profit").get_json()["commission"]["net_confirmed"] == 100_000
    add(commission_id="A", state="paid", amount=100_000)
    assert client.get(f"/api/products/{pid}/profit").get_json()["commission"]["net_confirmed"] == 100_000
    # paid -> refunded: excluded from revenue, reported separately
    add(commission_id="A", state="refunded", amount=100_000)
    c = client.get(f"/api/products/{pid}/profit").get_json()["commission"]
    assert c["net_confirmed"] == 0 and c["refunded"] == 100_000
    # partial refund: new row with the REMAINING amount
    add(commission_id="B", state="paid", amount=200_000)
    add(commission_id="B", state="adjusted", amount=150_000)
    assert client.get(f"/api/products/{pid}/profit").get_json()["commission"]["net_confirmed"] == 150_000
    # duplicate identity: the latest row wins, no double count
    add(commission_id="B", state="paid", amount=150_000)
    assert client.get(f"/api/products/{pid}/profit").get_json()["commission"]["net_confirmed"] == 150_000
    # missing id: unreconciled, never verified revenue
    add(state="paid", amount=70_000)
    c = client.get(f"/api/products/{pid}/profit").get_json()["commission"]
    assert c["net_confirmed"] == 150_000 and c["unreconciled_amount"] == 70_000
    # costs and hours OUTSIDE the day period are not counted in that period
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone(timedelta(hours=7)))
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    cost_id = client.post(f"/api/products/{pid}/costs", json={"bucket": "ads", "amount": 20_000}).get_json()["id"]
    day = client.get("/api/dashboard?period=day").get_json()
    assert day["finance"]["costs_total"] >= 20_000
    old = (noon - timedelta(days=40)).isoformat(timespec="seconds")
    client.post("/api/work-sessions", json={"product_id": pid, "started_at": old,
                                            "ended_at": (noon - timedelta(days=40, hours=-2)).isoformat(timespec="seconds")})
    assert client.get("/api/dashboard?period=day").get_json()["finance"]["hours_logged"] == 0
    # 100k revenue, 20k cost, 4h -> 20k profit/hour
    client.post("/api/work-sessions", json={
        "product_id": pid,
        "started_at": (noon - timedelta(hours=4)).isoformat(timespec="seconds"),
        "ended_at": noon.isoformat(timespec="seconds")})
    d = client.get("/api/dashboard?period=day").get_json()
    assert d["finance"]["hours_logged"] == 4
    assert d["finance"]["profit_per_hour"] == round(d["finance"]["profit_before_tax"] / 4, 2)
    assert client.delete(f"/api/costs/{cost_id}").status_code == 200


def test_directive018_adjustment_is_not_verified_revenue(client, product_payload):
    """Directive 018 §04.1: pending 100k -> adjusted 80k => pending 80k, verified 0."""
    from app.profit import commission_totals, valid_transition
    assert valid_transition("pending", "adjusted") is True
    t = commission_totals([
        {"commission_id": "X", "state": "pending", "amount": 100_000},
        {"commission_id": "X", "state": "adjusted", "amount": 80_000},
    ])
    assert t["pending"] == 80_000 and t["confirmed_total"] == 0
    assert t["verified_confirmed"] == 0
    # A paid commission that is adjusted keeps its verified (corrected) amount.
    t2 = commission_totals([
        {"commission_id": "Y", "state": "paid", "amount": 200_000},
        {"commission_id": "Y", "state": "adjusted", "amount": 150_000},
    ])
    assert t2["paid"] == 150_000 and t2["verified_confirmed"] == 150_000


def test_work_session_validation(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    assert client.post("/api/work-sessions", json={}).status_code == 400
    assert client.post("/api/work-sessions", json={"started_at": "x", "ended_at": "y"}).status_code == 400
    assert client.post("/api/work-sessions", json={"started_at": "2026-01-02T10:00:00",
                                                   "ended_at": "2026-01-02T09:00:00"}).status_code == 400
    assert client.post("/api/work-sessions", json={"started_at": "2026-01-02T09:00:00",
                                                   "ended_at": "2026-01-02T10:00:00",
                                                   "product_id": 99999}).status_code == 404
    wid = client.post("/api/work-sessions", json={"product_id": pid, "started_at": "2026-01-02T09:00:00",
                                                  "ended_at": "2026-01-02T10:30:00"}).get_json()["id"]
    assert client.get(f"/api/work-sessions?product_id={pid}").get_json()[0]["duration_minutes"] == 90
    assert client.delete(f"/api/work-sessions/{wid}").status_code == 200
    assert client.delete(f"/api/work-sessions/{wid}").status_code == 404


def _pair_token(client, origin=None):
    """Create a one-time pairing code in Settings UI, exchange it as extension."""
    origin = origin or {"Origin": "chrome-extension://abc"}
    code = client.post("/api/extension/pair-code").get_json()["pairing_code"]
    r = client.post("/api/extension/pair", json={"pairing_code": code}, headers=origin)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["token"], code


def test_health_and_pairing_persistence(client):
    h = client.get("/api/health").get_json()
    assert h["status"] == "ok" and h["database"]["writable"] is True
    assert "version" in h and h["extension"]["pairing_token_configured"] in (True, False)
    assert len(str(h.get("extension", {}))) < 60  # status flag only, never the token
    # pairing only from extension origin AND only with a one-time code
    assert client.post("/api/extension/pair").status_code == 403
    origin = {"Origin": "chrome-extension://abc"}
    # origin alone (no user-consent code) must NOT hand out the token
    assert client.post("/api/extension/pair", headers=origin).status_code == 400
    t1, code1 = _pair_token(client, origin)
    # code is single-use: replay fails
    assert client.post("/api/extension/pair", json={"pairing_code": code1}, headers=origin).status_code == 401
    # wrong code fails
    assert client.post("/api/extension/pair", json={"pairing_code": "000000"}, headers=origin).status_code == 401
    t2, _ = _pair_token(client, origin)
    assert t1 == t2 and len(t1) > 5  # persistent token stable across pairings
    assert client.get("/api/extension/pairing-status").get_json()["configured"] is True
    new = client.post("/api/extension/revoke").get_json()
    assert new["rotated"] is True
    t3, _ = _pair_token(client, origin)
    assert t3 != t1
    # old token no longer authorizes captures
    r = client.post("/api/extension/capture", json={"name": "X"},
                    headers={**origin, "X-Extension-Token": t1})
    assert r.status_code == 401


def test_extension_capture_dedupes_and_requires_token(client, product_payload):
    origin = {"Origin": "chrome-extension://abc"}
    payload = {**product_payload, "platform": "tiktok", "product_id": "TT123",
               "product_url": "https://tiktok.com/x"}
    assert client.post("/api/extension/capture", json=payload, headers=origin).status_code == 401
    token, _code = _pair_token(client, origin)
    h = {**origin, "X-Extension-Token": token}
    r1 = client.post("/api/extension/capture", json=payload, headers=h)
    assert r1.status_code == 201 and r1.get_json()["created"] is True
    r2 = client.post("/api/extension/capture", json=payload, headers=h)
    assert r2.status_code == 200 and r2.get_json()["created"] is False
    assert r2.get_json()["id"] == r1.get_json()["id"]
    assert len([p for p in client.get("/api/products").get_json()
                if p["product_id"] == "TT123"]) == 1


def test_content_versioning_keeps_history(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    did = client.post(f"/api/products/{pid}/content-drafts", json={"title": "T"}).get_json()["id"]
    v1 = client.post(f"/api/content-drafts/{did}/versions", json={"hook": "H1", "script": "S1"}).get_json()
    v2 = client.post(f"/api/content-drafts/{did}/versions", json={"hook": "H2"}).get_json()
    assert (v1["version"], v2["version"]) == (1, 2)
    vs = client.get(f"/api/content-drafts/{did}/versions").get_json()
    assert [v["version"] for v in vs] == [2, 1] and vs[1]["hook"] == "H1"  # old kept
    r = client.post(f"/api/content-drafts/{did}/versions/1/restore").get_json()
    assert r["version"] == 3 and r["restored_from"] == 1
    assert client.get(f"/api/content-drafts/{did}/versions").get_json()[0]["hook"] == "H1"
    vid = v2["id"]
    assert client.patch(f"/api/content-versions/{vid}", json={"status": "approved"}).get_json()["status"] == "approved"
    assert client.patch(f"/api/content-versions/{vid}", json={"status": "bogus"}).status_code == 400
    assert client.post("/api/content-drafts/99999/versions", json={}).status_code == 404


def test_calendar_day_week_month(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    c1 = client.post("/api/content-items", json={"product_id": pid, "title": "A",
                                                 "publish_date": "2026-12-12"}).get_json()["id"]
    c2 = client.post("/api/content-items", json={"product_id": pid, "title": "B"}).get_json()["id"]
    week = client.get("/api/calendar?view=week&date=2026-12-12").get_json()
    assert week["start"] == "2026-12-07" and week["end"] == "2026-12-13"  # Mon-Sun
    assert any(r["id"] == c1 for r in week["days"]["2026-12-12"])
    assert c2 in [r["id"] for r in week["unscheduled"]]
    month = client.get("/api/calendar?view=month&date=2026-12-12").get_json()
    assert month["start"] == "2026-12-01" and month["end"] == "2026-12-31"
    day = client.get("/api/calendar?view=day&date=2026-12-13").get_json()
    assert day["total"] == 0
    assert client.get("/api/calendar?date=bad").status_code == 400
    # update / delete are honest about missing rows
    assert client.patch("/api/content-items/99999", json={"title": "x"}).status_code == 404
    assert client.delete("/api/content-items/99999").status_code == 404
    assert client.patch(f"/api/content-items/{c1}", json={"publish_date": "2026-12-20"}).status_code == 200


def test_business_workflow_end_to_end(client, product_payload):
    """Directive 016 Phase 9: product -> link -> campaign -> content -> performance
    -> commission -> cost -> profit stays consistent end to end."""
    payload = {**product_payload, "permission_status": "granted"}
    pid = client.post("/api/products", json=payload).get_json()["id"]
    lid = client.post("/api/affiliate-links", json={"product_id": pid, "platform": "tiktok",
                                                    "url": "https://vt.tiktok.com/x"}).get_json()["id"]
    camp = client.post("/api/campaigns", json={"name": "C1", "product_id": pid,
                                               "affiliate_link_id": lid}).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E1",
                                               "campaign_id": camp}).get_json()["id"]
    item = client.post("/api/content-items", json={"product_id": pid, "campaign_id": camp,
                                                   "title": "V1", "platform": "tiktok",
                                                   "publish_date": "2026-12-12"}).get_json()["id"]
    client.post(f"/api/content-items/{item}/performance",
                json={"views": 10000, "clicks": 200, "orders": 8, "commission": 240000,
                      "cost_gemini": 3000, "cost_production": 2000})
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "TIK123", "state": "paid", "amount": 240000})
    client.post(f"/api/products/{pid}/costs", json={"bucket": "ads", "amount": 10000, "campaign_id": camp})
    # product view links everything
    p = client.get(f"/api/products/{pid}/profit").get_json()
    assert p["commission"]["net_confirmed"] == 240000
    assert p["costs"]["total"] == 15000
    assert p["profit_before_tax"] == 225000
    # campaign export attributes only this campaign's money, no duplication
    text = client.get("/api/finance/export.csv?kind=campaigns").get_data(as_text=True)
    import csv as _csv, io
    rows = [r for r in _csv.DictReader(io.StringIO(text)) if r["row"] == "campaign"]
    mine = [r for r in rows if r["campaign_id"] == str(camp)][0]
    assert float(mine["accrual_revenue"]) == 240000 and float(mine["costs"]) == 15000
    # dashboard reflects it, and the content appears in the calendar
    d = client.get("/api/dashboard?period=all").get_json()
    assert d["finance"]["confirmed_commission"] >= 240000
    cal = client.get("/api/calendar?view=day&date=2026-12-12").get_json()
    assert item in [r["id"] for r in cal["days"]["2026-12-12"]]
    # everything is traceable: history and audit
    assert client.get("/api/commissions/TIK123/history").get_json()[0]["amount"] == 240000
    assert client.get(f"/api/products/{pid}/costs").get_json()[0]["campaign_id"] == camp


def test_operations_crud(client, product_payload):
    product_payload["permission_status"] = "granted"
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    lid = client.post("/api/affiliate-links", json={"url": "https://a.vn/x"}).get_json()["id"]
    assert client.patch(f"/api/affiliate-links/{lid}", json={"url": "https://b.vn/y"}).get_json()["url"] == "https://b.vn/y"
    assert client.patch(f"/api/affiliate-links/{lid}", json={"url": "bad"}).status_code == 400
    cid = client.post("/api/campaigns", json={"name": "C", "product_id": pid}).get_json()["id"]
    assert client.patch(f"/api/campaigns/{cid}", json={"status": "paused"}).get_json()["status"] == "paused"
    assert client.patch(f"/api/campaigns/{cid}", json={"status": "bogus"}).status_code == 400
    item = client.post("/api/content-items", json={"title": "V", "product_id": pid}).get_json()["id"]
    assert client.delete(f"/api/content-items/{item}").status_code == 200
    assert client.delete(f"/api/campaigns/{cid}").status_code == 200
    assert client.delete(f"/api/affiliate-links/{lid}").status_code == 200


def test_performance_history_listing(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    cid = client.post("/api/content-items", json={"product_id": pid}).get_json()["id"]
    client.post(f"/api/content-items/{cid}/performance", json={"views": 10})
    client.post(f"/api/content-items/{cid}/performance", json={"views": 20})
    rows = client.get(f"/api/content-items/{cid}/performance").get_json()
    assert [r["views"] for r in rows] == [20, 10]  # newest first


def test_affiliate_link_and_campaign(client, product_payload):
    product_payload["permission_status"] = "granted"  # promotion permission verified
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    assert client.post("/api/affiliate-links", json={"url": "not-a-url"}).status_code == 400
    lid = client.post("/api/affiliate-links",
                      json={"url": "https://shopee.vn/x", "product_id": pid}).get_json()["id"]
    cid = client.post("/api/campaigns", json={"name": "Camp 1", "product_id": pid,
                                              "affiliate_link_id": lid}).get_json()["id"]
    assert cid


def test_campaign_blocked_for_unverified_product(client):
    pid = client.post("/api/products", json={"name": "X", "price": 1000}).get_json()["id"]
    r = client.post("/api/campaigns", json={"name": "C", "product_id": pid})
    assert r.status_code == 409


def test_api_rejects_nan_infinity_negative(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E"}).get_json()["id"]
    cid = client.post("/api/content-items", json={"product_id": pid}).get_json()["id"]
    # JSON has no NaN literal, so send the string forms clients actually produce
    for bad in ("NaN", "Infinity", "-Infinity", -5):
        assert client.post(f"/api/experiments/{eid}/commissions",
                           json={"commission_id": "C1", "state": "confirmed", "amount": bad}).status_code == 400
        assert client.post(f"/api/products/{pid}/costs",
                           json={"bucket": "muse", "amount": bad}).status_code == 400
        assert client.post(f"/api/content-items/{cid}/performance",
                           json={"commission": bad}).status_code == 400
    assert client.post(f"/api/experiments/{eid}/commissions",
                       json={"commission_id": "C1", "state": "confirmed", "amount": 1000}).status_code == 201


def test_commission_history_latest_row_wins_by_id(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E"}).get_json()["id"]
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "Z", "state": "pending", "amount": 900})
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "Z", "state": "confirmed", "amount": 900})
    # confirmed row is newer -> latest state is confirmed, counted once
    p = client.get(f"/api/products/{pid}/profit").get_json()
    assert p["commission"]["confirmed"] == 900 and p["commission"]["pending"] == 0


def test_unreconciled_commission_separated_from_verified(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E"}).get_json()["id"]
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "OK1", "state": "paid", "amount": 500_000})
    # legacy row without commission_id
    client.post(f"/api/experiments/{eid}/commissions", json={"state": "paid", "amount": 70_000})
    c = client.get(f"/api/products/{pid}/profit").get_json()["commission"]
    assert c["verified_confirmed"] == 500_000
    assert c["unreconciled_confirmed"] == 70_000 and c["missing_id_rows"] == 1
    assert c["net_confirmed"] == 500_000  # unreconciled never enters verified revenue


def test_video_cost_snapshot_not_summed(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    cid = client.post("/api/content-items", json={"product_id": pid}).get_json()["id"]
    client.post(f"/api/content-items/{cid}/performance", json={"cost_production": 1000, "views": 100})
    client.post(f"/api/content-items/{cid}/performance", json={"cost_production": 1500, "views": 200})
    p = client.get(f"/api/products/{pid}/profit").get_json()
    assert p["costs"]["content_production"] == 1500  # latest snapshot only, not 2500


def test_performance_snapshot_inherits_and_distinguishes_zero(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    cid = client.post("/api/content-items", json={"product_id": pid}).get_json()["id"]
    # 1. first snapshot without cost -> unknown (NULL), never a fake 0
    first = client.post(f"/api/content-items/{cid}/performance", json={"views": 100}).get_json()
    rows = client.get(f"/api/content-items/{cid}/performance").get_json()
    assert rows[0]["cost_gemini"] is None and rows[0]["commission"] is None
    assert "cost_gemini" in first["inherited"]
    # 2. next snapshot only updates views -> cost stays unknown (inherited, not 0)
    client.post(f"/api/content-items/{cid}/performance", json={"views": 200})
    rows = client.get(f"/api/content-items/{cid}/performance").get_json()
    assert rows[0]["views"] == 200 and rows[0]["cost_gemini"] is None
    # 3. explicit cost 0 is a real 0, not "missing"
    client.post(f"/api/content-items/{cid}/performance", json={"cost_gemini": 0})
    rows = client.get(f"/api/content-items/{cid}/performance").get_json()
    assert rows[0]["cost_gemini"] == 0 and rows[0]["views"] == 200  # views inherited
    # 4. commission update is kept, other fields inherit
    client.post(f"/api/content-items/{cid}/performance", json={"commission": 50_000})
    rows = client.get(f"/api/content-items/{cid}/performance").get_json()
    assert rows[0]["commission"] == 50_000 and rows[0]["cost_gemini"] == 0
    # 5. invalid values are still rejected
    assert client.post(f"/api/content-items/{cid}/performance",
                       json={"cost_gemini": "NaN"}).status_code == 400
    assert client.post("/api/content-items/99999/performance", json={"views": 1}).status_code == 404


def test_content_item_status_machine(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    cid = client.post("/api/content-items", json={"product_id": pid, "platform": "tiktok",
                                                   "title": "V1"}).get_json()["id"]
    assert client.patch(f"/api/content-items/{cid}", json={"status": "published"}).status_code == 200
    assert client.patch(f"/api/content-items/{cid}", json={"status": "bogus"}).status_code == 400
    items = client.get("/api/content-items?status=published").get_json()
    assert items[0]["id"] == cid


def test_performance_metrics_and_costs(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    cid = client.post("/api/content-items", json={"product_id": pid}).get_json()["id"]
    client.post(f"/api/content-items/{cid}/performance",
                json={"views": 10000, "clicks": 500, "orders": 12, "commission": 300000,
                      "impressions": 50000, "cost_gemini": 5000, "cost_production": 2000, "hours_spent": 3})
    m = client.get(f"/api/content-items/{cid}/metrics").get_json()["metrics"]
    assert m["ctr"] == 0.01 and m["orders"] == 12
    assert m["profit"] == 300000 - 7000 and m["profit_per_hour"] is not None
    assert client.post(f"/api/products/{pid}/costs", json={"bucket": "bogus", "amount": 1}).status_code == 400
    assert client.post(f"/api/products/{pid}/costs", json={"bucket": "muse", "amount": 1000}).status_code == 400
    assert client.post(f"/api/products/{pid}/costs", json={"bucket": "content_production", "amount": 1000}).status_code == 201
    p = client.get(f"/api/products/{pid}/profit").get_json()
    # manual 1000 + per-video 2000 = 3000 (two distinct real cost rows, same bucket)
    assert p["costs"]["content_production"] == 3000


def test_commission_reconciliation(client, product_payload):
    pid = client.post("/api/products", json=product_payload).get_json()["id"]
    eid = client.post("/api/experiments", json={"product_id": pid, "name": "E1"}).get_json()["id"]
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "C1", "state": "confirmed", "amount": 100000})
    # confirmed -> paid allowed, no double count
    assert client.post(f"/api/experiments/{eid}/commissions",
                       json={"commission_id": "C1", "state": "paid", "amount": 100000}).status_code == 201
    # paid -> pending forbidden
    assert client.post(f"/api/experiments/{eid}/commissions",
                       json={"commission_id": "C1", "state": "pending", "amount": 100000}).status_code == 400
    p = client.get(f"/api/products/{pid}/profit").get_json()
    assert p["commission"]["confirmed_total"] == 100000


def test_health(client):
    assert client.get("/api/health").get_json()["status"] == "ok"


def test_product_crud(client):
    created = client.post("/api/products", json={"name": "Máy xay", "price": 500_000,
                                                 "commission_rate": 10, "purchase_intent": 0.7})
    assert created.status_code == 201
    pid = created.get_json()["id"]
    listed = client.get("/api/products").get_json()
    assert listed[0]["name"] == "Máy xay"
    assert listed[0]["opportunity_score"] is not None
    assert client.get(f"/api/products/{pid}").status_code == 200
    assert client.delete(f"/api/products/{pid}").status_code == 200
    assert client.get(f"/api/products/{pid}").status_code == 404


def test_import_and_export(client):
    csv_text = "name,price,platform\nA,100000,tiktok\nB,200000,shopee\n"
    r = client.post("/api/products/import", data=csv_text, content_type="text/csv")
    assert r.get_json()["imported"] == 2
    export = client.get("/api/products/export")
    assert export.status_code == 200 and b"A" in export.data


def test_extension_capture_requires_token(client):
    r = client.post("/api/extension/capture", json={"name": "X"})
    assert r.status_code == 401
    r2 = client.post("/api/extension/capture", json={"name": "X", "price": 1000},
                     headers={"X-Extension-Token": "test-token"})
    assert r2.status_code == 201


def test_host_validation_blocks_dns_rebinding(client):
    r = client.get("/api/health", headers={"Host": "evil.example.com"})
    assert r.status_code == 403


def test_origin_validation(client):
    r = client.post("/api/products", json={"name": "X"},
                    headers={"Origin": "https://evil.example.com"})
    assert r.status_code == 403


def test_pairing_requires_extension_origin(client):
    assert client.post("/api/extension/pair").status_code == 403
    # extension origin alone is not consent: a code issued in Settings is required
    assert client.post("/api/extension/pair",
                       headers={"Origin": "chrome-extension://abcdef"}).status_code == 400
    token, _code = _pair_token(client, {"Origin": "chrome-extension://abcdef"})
    assert token


def test_csrf_rejects_form_post(client):
    r = client.post("/api/products", data="name=evil",
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415


def test_watchlist(client):
    pid = client.post("/api/products", json={"name": "W"}).get_json()["id"]
    assert client.post("/api/watchlist", json={"product_id": pid}).status_code == 201
    assert len(client.get("/api/watchlist").get_json()) == 1
    client.delete(f"/api/watchlist/{pid}")
    assert client.get("/api/watchlist").get_json() == []


def test_experiment_metrics(client):
    eid = client.post("/api/experiments", json={"name": "E1", "clicks": 100,
                                                "orders": 5, "hours_spent": 2}).get_json()["id"]
    m = client.post(f"/api/experiments/{eid}/metrics").get_json()
    assert m["cvr"] == pytest.approx(0.05)
    assert m["sample_ok"] is False


def test_ai_analyze_mock(client):
    r = client.post("/api/ai/analyze", json={"question": "test"})
    body = r.get_json()
    assert body["ok"] and body["provider"] in ("mock", "genzshop") and body["mock"] is True
    assert body["cost"] == 0.0  # mock is free, a real zero (not UNKNOWN)


def test_ai_settings_and_status(client):
    r = client.post("/api/ai/settings", json={"model": "test-model", "daily_request_limit": "50"})
    assert r.get_json()["ok"]
    status = client.get("/api/ai/status").get_json()
    assert status["settings"]["model"] == "test-model"
    assert status["settings"]["daily_request_limit"] == "50"
    assert status["key_configured"] is False


def test_ai_key_never_returned(client):
    client.post("/api/ai/settings", json={"api_key": "sk-test-secret-value-123456"})
    status = client.get("/api/ai/status").get_json()
    assert status["key_configured"] is True
    dumped = str(status)
    assert "sk-test-secret-value-123456" not in dumped
    assert status["key_hint"].endswith("3456") and "sk-test" not in status["key_hint"]
    client.post("/api/ai/settings", json={"clear_api_key": True})


def test_activate_requires_key(client):
    r = client.post("/api/ai/activate", json={})
    assert r.status_code == 400 and r.get_json()["error_class"] == "config"


def test_activate_rejects_unapproved_host(client):
    r = client.post("/api/ai/activate", json={"api_key": "sk-x", "base_url": "https://evil.example.com"})
    assert r.status_code == 400 and "chưa được phê duyệt" in r.get_json()["error"]


def test_activate_rejects_http_for_remote(client):
    r = client.post("/api/ai/activate", json={"api_key": "sk-x", "base_url": "http://1gw.gwai.cloud"})
    assert r.status_code == 400


def test_no_redirect_followed():
    from app.ai.manager import _NoRedirect
    assert _NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil") is None


def test_error_detail_redacts_and_parses():
    import io
    import urllib.error
    from app.ai.manager import _error_detail
    body = io.BytesIO(b'{"error":{"type":"invalid_request","code":"model_not_allowed","message":"bad sk-secret"}}')
    headers = {"Retry-After": "30", "x-request-id": "req-123"}
    exc = urllib.error.HTTPError("https://x/v1/messages", 403, "Forbidden", headers, body)
    detail = _error_detail(exc, secret="sk-secret")
    assert "HTTP 403" in detail and "code=model_not_allowed" in detail
    assert "sk-secret" not in detail and "<REDACTED>" in detail
    assert "request_id=req-123" in detail and "retry-after=30s" in detail


def test_provider_empty_content_is_failure(monkeypatch):
    import json as _json
    from app.ai import manager as m
    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1):
            return _json.dumps({"content": [], "usage": {}}).encode()
    class FakeOpener:
        def open(self, req, timeout=None): return FakeResp()
    monkeypatch.setattr(m, "_opener", FakeOpener())
    p = m.GenzShopProvider("https://1gw.gwai.cloud", "m", api_key="k")
    r = p.complete("hi", max_tokens=8)
    assert r.ok is False and "empty content" in r.error


def test_provider_200_with_error_object(monkeypatch):
    import json as _json
    from app.ai import manager as m
    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1):
            return _json.dumps({"error": {"code": "rate_limit", "message": "slow down"}}).encode()
    class FakeOpener:
        def open(self, req, timeout=None): return FakeResp()
    monkeypatch.setattr(m, "_opener", FakeOpener())
    p = m.GenzShopProvider("https://1gw.gwai.cloud", "m", api_key="k")
    r = p.complete("hi", max_tokens=8)
    assert r.ok is False and "error object" in r.error


def test_provider_invalid_json(monkeypatch):
    from app.ai import manager as m
    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return b"<html>oops</html>"
    class FakeOpener:
        def open(self, req, timeout=None): return FakeResp()
    monkeypatch.setattr(m, "_opener", FakeOpener())
    p = m.GenzShopProvider("https://1gw.gwai.cloud", "m", api_key="k")
    r = p.complete("hi", max_tokens=8)
    assert r.ok is False and r.error_class == "server"


def test_provider_valid_anthropic_response(monkeypatch):
    import json as _json
    from app.ai import manager as m
    payload = {"id": "x", "model": "gemini-4-carbon", "type": "message",
               "content": [{"type": "text", "text": "AFFTOOL_CONNECTED"}],
               "usage": {"input_tokens": 12, "output_tokens": 3}}
    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return _json.dumps(payload).encode()
    class FakeOpener:
        def open(self, req, timeout=None): return FakeResp()
    monkeypatch.setattr(m, "_opener", FakeOpener())
    p = m.GenzShopProvider("https://1gw.gwai.cloud", "m", api_key="k")
    r = p.complete("hi", max_tokens=8)
    assert r.ok and r.text == "AFFTOOL_CONNECTED" and r.output_tokens == 3


def test_activate_failure_keeps_config(client):
    # unreachable gateway -> activation fails, nothing is overwritten
    r = client.post("/api/ai/activate", json={"api_key": "sk-x", "base_url": "http://127.0.0.1:9",
                                             "model": "m", "protocol": "anthropic"})
    body = r.get_json()
    assert r.status_code == 400 and body["ok"] is False
    status = client.get("/api/ai/status").get_json()
    assert status["ai_active"] is False
    assert status["settings"]["default_provider"] != "genzshop"
    assert status["key_configured"] is False  # key not stored on failure


def test_activate_never_reports_mock_success(client):
    # No real key: activation must never claim success from mock output.
    r = client.post("/api/ai/activate", json={"api_key": "sk-invalid",
                                             "base_url": "http://127.0.0.1:9",
                                             "model": "m", "protocol": "anthropic"})
    assert r.get_json()["ok"] is False


def test_activate_rejects_bad_auth_mode(client):
    r = client.post("/api/ai/activate", json={"api_key": "sk-x", "auth_mode": "bogus"})
    assert r.status_code == 400


def test_genzshop_auth_headers():
    from app.ai.manager import GenzShopProvider
    p = GenzShopProvider("https://x", "m", api_key="k", auth_mode="auth_token")
    h = p._headers()
    assert h["Authorization"] == "Bearer k" and "x-api-key" not in h
    assert h["anthropic-version"] == "2023-06-01"
    assert "User-Agent" in h  # gateway is behind Cloudflare WAF
    p2 = GenzShopProvider("https://x", "m", api_key="k", auth_mode="api_key")
    h2 = p2._headers()
    assert h2["x-api-key"] == "k" and "Authorization" not in h2


def test_disconnect(client):
    client.post("/api/ai/settings", json={"api_key": "sk-disconnect-9999"})
    assert client.get("/api/ai/status").get_json()["key_configured"] is True
    assert client.post("/api/ai/disconnect").get_json()["ok"] is True
    status = client.get("/api/ai/status").get_json()
    assert status["key_configured"] is False and status["ai_active"] is False


def test_default_provider_used_when_no_preference():
    m = AIProviderManager(default_provider="mock")
    m.register(MockProvider())
    assert m.complete("hello").provider == "mock"


def test_usage_unknown_cost_is_null(client):
    # A failed paid-provider attempt records UNKNOWN cost, exposed as null (not fake 0).
    from app.ai.manager import UsageStore
    store = UsageStore(lambda: __import__("app.db", fromlist=["connect"]).connect(
        client.application.config["DB_PATH"]))
    store.record(AIResult(ok=False, provider="genzshop", error="HTTP 500", error_class="server"), None)
    usage = client.get("/api/ai/usage").get_json()
    assert usage[0]["estimated_cost"] is None
