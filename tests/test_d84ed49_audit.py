"""D84ED49 independent audit regression tests — mixed categories, offline only.

Every generation is a stubbed Opener. No paid API, no marketplace simulation.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import create_app
from app import db as app_db
from app import research_scope as rs
from app.scoring import rank_products

ROOT = Path(__file__).resolve().parent.parent
OK_BODY = {"content": [{"type": "text", "text": "Trả lời offline."}],
           "model": "offline-model", "usage": {"input_tokens": 10, "output_tokens": 5},
           "stop_reason": "end_turn"}


class Resp:
    def __init__(self, body): self.raw = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self, n=-1): return self.raw


class Opener:
    def __init__(self, body=None): self.calls = []; self.body = body or OK_BODY
    def open(self, req, timeout=None):
        self.calls.append(req)
        return Resp(self.body)


@pytest.fixture()
def app(tmp_path):
    a = create_app({"DB_PATH": str(tmp_path / "d84.db")})
    a.testing = True
    with a.app_context():
        p = a.config["AI_MANAGER"].get("genzshop")
        if p: p.set_api_key("sk-offline")
    return a


@pytest.fixture()
def c(app):
    return app.test_client()


def seed_mixed(app):
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    now = "2026-12-13T10:00:00+07:00"
    rows = [
        # household: two different sellers, identical title -> must NOT merge
        (1, "Nồi chiên điện", "đồ gia dụng", "shopee", "SKU-1", "SHOP-A", 1200000, 12, 4.6,
         300, 0.8, 0.4, 0.5, 0.7, 0.6, 0.5, "https://shopee.vn/a", "real", 0.9, now),
        (2, "Nồi chiên điện", "đồ gia dụng", "shopee", "SKU-1", "SHOP-B", 1300000, 10, 4.4,
         250, 0.8, 0.4, 0.5, 0.7, 0.6, 0.5, "https://shopee.vn/b", "real", 0.9, now),
        # other categories must never enter a household scope
        (3, "Serum vitamin C", "mỹ phẩm", "shopee", "SKU-C", "SHOP-C", 400000, 20, 4.5,
         900, 0.2, 0.3, 0.5, 0.8, 0.7, 0.6, "https://shopee.vn/c", "real", 0.9, now),
        (4, "Áo khoác gió", "thời trang", "tiktok", "SKU-F", "SHOP-F", 350000, 15, 4.1,
         700, 0.3, 0.5, 0.4, 0.6, 0.5, 0.4, "https://tiktok.com/f", "real", 0.9, now),
    ]
    for (pid, name, cat, plat, sku, shop, price, comm, rating, sales, rr, comp, st, pi, co, ct, url,
         status, conf, ts) in rows:
        conn.execute("""INSERT INTO products
            (id,product_id,name,category,platform,shop_id,price,commission_rate,rating,sales_volume,
             return_risk,competition_level,seller_trust,purchase_intent,content_opportunity,
                 commission_stability,source_url,data_status,confidence,collected_at,last_updated)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (pid, sku, name, cat, plat, shop, price, comm, rating, sales, rr, comp, st, pi, co, ct,
             url, status, conf, ts, ts))
    reviews = [
        (1, 1, 5, "Giá rất tốt, giao hàng nhanh, chất lượng ổn.", "https://shopee.vn/a/r1", ts),
        (2, 1, 1, "Giao hàng chậm, chất lượng kém.", "https://shopee.vn/a/r2", ts),
        (3, 3, 5, "Serum mịn da, giá mềm.", "https://shopee.vn/c/r3", ts),
    ]
    for rid, pid, rating, text, url, ts in reviews:
        conn.execute("INSERT INTO reviews (id,product_id,rating,review_text,source_url,collected_at) "
                     "VALUES (?,?,?,?,?,?)", (rid, pid, rating, text, url, ts))
    conn.execute("INSERT INTO product_history (product_id,price,sales_volume,rating,review_count,source,recorded_at) "
                 "VALUES (1,1200000,300,4.6,300,'local',?)", (ts,))
    conn.commit()
    return conn


# --- P0 research correctness + P1 intelligence quality ---
def test_mixed_category_scope_isolation_and_no_cross_category_contamination(app, c):
    seed_mixed(app)
    out = c.post("/api/research/workflow", json={
        "goal": "Nghiên cứu ngành hàng đồ gia dụng", "scope_confirmed": True}).get_json()
    assert out["ok"] and out["scope"]["category"] == "đồ gia dụng"
    assert "Serum vitamin C" not in out["content"] and "Áo khoác gió" not in out["content"]
    assert out["counts"]["products"] == 2  # two sellers of same name both in scope
    snap = out["snapshot"]
    assert any(p["name"] == "Nồi chiên điện" for p in snap["products"])
    assert snap["reviews"] and snap["reviews"][0]["source_url"].startswith("https://")


def test_two_sellers_same_name_not_merged():
    products = [
        {"id": 1, "name": "Nồi chiên điện", "platform": "shopee", "product_id": "SKU-1", "shop_id": "A"},
        {"id": 2, "name": "Nồi chiên điện", "platform": "shopee", "product_id": "SKU-1", "shop_id": "B"},
    ]
    unique, dropped = rs.dedupe_products(products)
    assert len(unique) == 2 and not dropped
    same = [dict(products[1], id=3)]
    unique2, dropped2 = rs.dedupe_products([products[1], *same])
    assert len(unique2) == 1 and len(dropped2) == 1


def test_positive_review_not_classified_as_pain():
    cs = rs.classify_reviews([
        {"id": 1, "rating": 5, "review_text": "Giá tốt, giao hàng nhanh, chất lượng ổn."},
        {"id": 2, "rating": 1, "review_text": "Giao hàng chậm, chất lượng kém."},
        {"id": 3, "rating": None, "review_text": "Chất lượng ổn."},
    ])
    assert cs["counts"]["positive"] == 1 and cs["counts"]["negative"] == 1
    assert cs["counts"]["unknown"] == 1
    assert {e["id"] for e in cs["pain_evidence"]} == {2}
    assert cs["themes"]["giá"] == 1  # mentioned != pain


def test_ranking_separates_insufficient_evidence_and_invalid_values():
    good = {"price": 100, "commission_rate": 12, "rating": 4.5, "sales_volume": 100,
            "review_count": 50, "seller_trust": 0.8, "data_status": "real", "confidence": 0.9}
    weak = dict(good, confidence=0.1, seller_trust=None, sales_volume=None)
    bad = dict(good, commission_rate=140)
    ranked = rank_products([good, weak, bad])
    assert len(ranked["sufficient"]) == 1 and ranked["sufficient"][0][0] is good
    assert any(p is weak for p, _ in ranked["insufficient"])
    assert ranked["invalid"] == [bad]


def test_data_version_changes_when_content_changes_not_count():
    p = [{"id": 1, "name": "A", "price": 10}]
    v1 = rs.evidence_version(p, [], [], [])
    v2 = rs.evidence_version([dict(p[0], price=11)], [], [], [])
    assert v1 != v2


def test_workflow_with_no_scoped_data_reports_blocked(app, c):
    seed_mixed(app)
    out = c.post("/api/research/workflow", json={
        "goal": "Nghiên cứu sản phẩm chăm sóc da", "scope_confirmed": True}).get_json()
    assert out.get("data_status") == "BLOCKED" and out["missing"]
    assert "Serum vitamin C" not in out.get("content", "")


# --- P0 deep research evidence + AI handoff ---
def test_research_id_and_evidence_reach_ai_with_one_generation(app, c, monkeypatch):
    seed_mixed(app)
    op = Opener()
    monkeypatch.setattr("app.ai.manager._opener", op)
    wf = c.post("/api/research/workflow", json={
        "goal": "Nghiên cứu ngành hàng đồ gia dụng", "scope_confirmed": True}).get_json()
    rid = wf["research_id"]
    out = c.post("/api/ai/chat", json={
        "message": "Phân tích review trong nghiên cứu này", "mode": "deep_research",
        "research_id": rid, "snapshot": wf["snapshot"], "contexts": []}).get_json()
    assert out.get("ok") and len(op.calls) == 1
    prompt = json.loads(op.calls[0].data.decode("utf-8"))["messages"][0]["content"]
    assert rid in prompt and "Giao hàng chậm" in prompt
    assert "Serum vitamin C" not in prompt


# --- P0 token/budget integrity ---
def test_anomaly_ack_keeps_same_manager_and_admits_generation(app, c):
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    conn.execute("INSERT INTO ai_usage (day,provider,model,ok,module,usage_mismatch,input_tokens,output_tokens) "
                 "VALUES ('2026-12-13','test','m',0,'test',1,10,5)")
    conn.commit()
    manager_before = app.config["AI_MANAGER"]
    ids = manager_before.usage_store.unacknowledged_mismatch_ids()
    out = c.post("/api/ai/anomaly/acknowledge", json={"confirm": True, "ids": ids}).get_json()
    assert out["ok"] and out["circuit_closed"]
    assert app.config["AI_MANAGER"] is manager_before
    assert manager_before.admission_error("x", 100) is None


def test_usage_persist_failure_keeps_reservation_uncertain(app):
    store = app.config["AI_MANAGER"].usage_store
    conn = store._conn_factory()
    conn.execute("INSERT INTO ai_reservations (reservation_id,task_id,request_id,estimated_cost,"
                 "input_tokens,output_tokens,created_at,updated_at) "
                 "VALUES ('r-fail','t-fail','req-fail',0.01,10,20,'x','x')")
    conn.commit()
    result = type("R", (), {"provider": "p", "model": "m", "request_id": "req-fail",
                            "input_tokens": 10, "output_tokens": 20, "stop_reason": "",
                            "status": 200, "latency_ms": 1, "ok": True, "mock": False,
                            "error": "", "error_class": "", "usage": {}})()
    def boom(*a, **k): raise RuntimeError("disk full")
    store._insert = boom
    with pytest.raises(RuntimeError):
        store.record_and_settle(result, 0.01, {}, "r-fail")
    row = conn.execute("SELECT settled_at,uncertain FROM ai_reservations WHERE reservation_id='r-fail'").fetchone()
    assert row["settled_at"] is None and row["uncertain"] == 1


def test_daily_request_limit_counts_active_reservation_once(app):
    manager = app.config["AI_MANAGER"]
    manager.daily_request_limit = 1
    rid = "r-limit"
    conn = manager.usage_store._conn_factory()
    conn.execute("INSERT INTO ai_reservations (reservation_id,task_id,request_id,estimated_cost,"
                 "input_tokens,output_tokens,created_at,updated_at) "
                 "VALUES (?,?,?,0.01,10,20,'x','x')", (rid, "t-limit", "req-limit"))
    conn.commit()
    assert manager.admission_error("hello", 100) == "daily_request_limit"
    # Same request persisted to usage: still ONE request, not two.
    conn.execute("INSERT INTO ai_usage (day,provider,model,ok,request_id,input_tokens,output_tokens) "
                 "VALUES (?,?,?,?,?,?,?)", (app_db._today() if hasattr(app_db, '_today') else __import__('app.ai.manager', fromlist=['_today'])._today(),
                                           'test', 'm', 1, 'req-limit', 10, 20))
    conn.commit()
    snap = manager.usage_store.admission_snapshot()
    assert snap["requests"] == 1 and snap["requests_recorded"] == 1 and snap["requests_reserved"] == 0


def test_reconcile_refuses_running_task(app, c):
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    now = time.time()
    conn.execute("INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,reservation_id,"
                 "started_at,updated_at) VALUES ('t-held','req-held','GENERATING','f','r-held',?,?)",
                 (now, now))
    conn.execute("INSERT INTO ai_reservations (reservation_id,task_id,request_id,estimated_cost,"
                 "input_tokens,output_tokens,created_at,updated_at) "
                 "VALUES ('r-held','t-held','req-held',0.01,10,20,'x','x')")
    conn.commit()
    r = c.post("/api/ai/tasks/t-held/reconcile", json={"confirm": True})
    assert r.status_code == 409 and r.get_json()["error_class"] == "TASK_ACTIVE"
    row = conn.execute("SELECT settled_at FROM ai_reservations WHERE reservation_id='r-held'").fetchone()
    assert row["settled_at"] is None


def test_import_does_not_merge_two_sellers_with_same_name(tmp_path):
    from app import db
    from app.importer import import_csv
    path = str(tmp_path / "dedup.db")
    db.init_db(path)
    conn = db.connect(path)
    text = ("name,platform,product_id,shop_id,price\n"
            "Nồi chiên điện,shopee,SKU-1,SHOP-A,1000000\n"
            "Nồi chiên điện,shopee,SKU-1,SHOP-B,1100000\n")
    result = import_csv(text, conn)
    assert result["imported"] == 2 and result["skipped_duplicates"] == 0


# --- P0 research finance: scope propagation + Finance Engine data contract ---
def _seed_commissions(conn, product_id):
    conn.execute("INSERT INTO experiments (id,product_id,name,started_at) VALUES (1,?,?,?)",
                 (product_id, "audit-exp", "2026-12-01T00:00:00+00:00"))
    conn.execute("INSERT INTO commission_ledger (experiment_id,commission_id,state,amount,recorded_at) "
                 "VALUES (1,'C-IN','paid',300000,?)",
                 (datetime.now(timezone.utc).isoformat(timespec="seconds"),))
    conn.execute("INSERT INTO commission_ledger (experiment_id,commission_id,state,amount,recorded_at) "
                 "VALUES (1,'C-OUT','paid',900000,'2020-01-01T00:00:00+00:00')")
    conn.commit()


def test_workflow_finance_uses_research_window_and_engine_keys(app, c):
    conn = seed_mixed(app)
    _seed_commissions(conn, 1)
    out = c.post("/api/research/workflow", json={
        "goal": "Đánh giá hiệu suất 7 ngày", "scope_confirmed": True}).get_json()
    assert out["ok"]
    body = out["content"]
    # Finance Engine contract, not the legacy keys.
    for legacy in ('"verified_revenue"', '"roi"', '"spend"', '"orders"'):
        assert legacy not in body
    line = next(l for l in body.splitlines() if l.startswith('- {"accrual_revenue"'))
    keep = json.loads(line[2:])
    assert "profit_before_tax" in keep and "costs_total" in keep
    # The 2020 commission is outside the 7-day research scope window.
    assert keep["accrual_revenue"] == 300000.0
    assert keep["cash_received"] == 300000.0
    assert keep["window"]["since"] is not None


def test_workflow_finance_narrow_scope_blocks_instead_of_portfolio(app, c):
    seed_mixed(app)
    out = c.post("/api/research/workflow", json={
        "goal": "Đánh giá hiệu suất cho Serum vitamin C", "scope_confirmed": True}).get_json()
    assert out["ok"] and out["scope"]["category"] == "serum"
    assert "BLOCKED: finance theo scope" in out["content"]
    assert '"accrual_revenue"' not in out["content"]
    assert any("phân bổ" in m for m in out["missing"])


# --- P0 desktop reliability (source-level, no GUI launch) ---
def test_desktop_native_errors_no_browser_fallback():
    src = (ROOT / "scripts" / "desktop_app.py").read_text(encoding="utf-8")
    assert "MessageBoxW" in src and "native_error(" in src
    assert "webbrowser" not in src
    installer = (ROOT / "scripts" / "install_windows.ps1").read_text(encoding="utf-8")
    uninstaller = (ROOT / "scripts" / "uninstall_windows.ps1").read_text(encoding="utf-8")
    assert "Test-BundleChecksums" in installer and "Rollback" in installer
    assert "Get-Process -Name 'AFFtool'" in installer and "Get-Process -Name 'AFFtool'" in uninstaller
    assert "$dataDir" in uninstaller and "Remove-Item -Path $dataDir" not in uninstaller
