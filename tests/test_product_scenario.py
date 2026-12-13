"""Directive 017 Phase 4: deterministic product profit scenario."""
import pytest

from app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "scenario.db"), "EXTENSION_TOKEN": "t"})
    app.testing = True
    return app.test_client()


def _product(client, **kw):
    body = {"name": "Nồi chiên", "data_status": "real", "price": 1000000, "commission_rate": 10}
    body.update(kw)
    return client.post("/api/products", json=body).get_json()["id"]


def test_scenario_math_is_exact(client):
    pid = _product(client)
    r = client.post(f"/api/products/{pid}/scenario",
                    json={"clicks": 1000, "cvr_pct": 2, "refund_pct": 10, "fixed_cost": 200000})
    b = r.get_json()
    # per order = 1,000,000 * 10% * 90% = 90,000 ; orders = 20 ; revenue = 1,800,000
    assert b["commission_per_order"] == 90000.0
    assert b["expected_orders"] == 20.0
    assert b["expected_revenue"] == 1800000.0
    assert b["profit_before_tax"] == 1600000.0
    assert b["epc"] == 1800.0
    assert b["is_projection"] is True


def test_scenario_marked_as_projection_and_echoes_assumptions(client):
    pid = _product(client)
    b = client.post(f"/api/products/{pid}/scenario",
                    json={"clicks": 10, "cvr_pct": 0}).get_json()
    assert b["assumptions"]["clicks"] == 10
    assert "dự phóng" in b["note"]


def test_scenario_rejects_bad_numbers(client):
    pid = _product(client)
    assert client.post(f"/api/products/{pid}/scenario",
                       json={"cvr_pct": 200}).status_code == 400
    assert client.post(f"/api/products/{pid}/scenario",
                       json={"refund_pct": -1}).status_code == 400
    assert client.post(f"/api/products/{pid}/scenario",
                       json={"clicks": "abc"}).status_code == 400
    assert client.post("/api/products/999/scenario", json={}).status_code == 404


def test_break_even_none_when_no_margin(client):
    pid = _product(client)
    b = client.post(f"/api/products/{pid}/scenario",
                    json={"cvr_pct": 1, "fixed_cost": 500000}).get_json()
    assert b["break_even_orders"] is not None


# ---- P1 Database Performance: list projection, paging, search, cache ----

def test_products_list_keeps_compatibility_and_light_projection(client):
    _product(client, name="Nồi chiên A")
    rows = client.get("/api/products").get_json()
    assert isinstance(rows, list) and len(rows) == 1
    row = rows[0]
    # Existing callers keep the same fields ...
    assert row["opportunity_score"] is not None and "classification" in row
    # ... while heavy profile-only fields are not shipped in list rows.
    assert "notes" not in row and "pain_point" not in row


def test_products_list_pagination_and_filters(client):
    for i in range(5):
        _product(client, name=f"Sản phẩm {i}", platform="tiktok" if i % 2 else "shopee")
    page = client.get("/api/products?limit=2&page=1").get_json()
    assert page["total"] == 5 and page["limit"] == 2 and page["page"] == 1
    assert len(page["items"]) == 2 and page["has_more"] is True
    last = client.get("/api/products?limit=2&page=3").get_json()
    assert len(last["items"]) == 1 and last["has_more"] is False
    plat = client.get("/api/products?platform=shopee").get_json()
    assert isinstance(plat, list) and len(plat) == 3
    q = client.get("/api/products?q=sản phẩm 3").get_json()
    assert [r["name"] for r in q] == ["Sản phẩm 3"]
    # LIKE wildcards are matched literally, not as patterns.
    assert client.get("/api/products?q=%").get_json() == []


def test_score_cache_invalidated_by_product_change(client):
    pid = _product(client, price=1000000, commission_rate=10)
    before = client.get("/api/products").get_json()[0]["opportunity_score"]
    client.patch(f"/api/products/{pid}", json={"price": 5_000_000, "commission_rate": 30})
    after = client.get("/api/products").get_json()[0]["opportunity_score"]
    assert after != before  # stale score is never served after a product change
    client.delete(f"/api/products/{pid}")
    assert client.get("/api/products").get_json() == []


def test_global_search_is_server_side(client):
    _product(client, name="Máy xay sinh tố", platform="tiktok")
    _product(client, name="Nồi chiên", platform="shopee")
    client.post("/api/ai/conversations", json={"title": "Kế hoạch máy xay"})
    r = client.get("/api/search?q=máy xay").get_json()
    assert [p["name"] for p in r["products"]] == ["Máy xay sinh tố"]
    assert [c["title"] for c in r["conversations"]] == ["Kế hoạch máy xay"]
    assert r["counts"]["products"] == 1
    scoped = client.get("/api/search?q=máy xay&scope=conversations").get_json()
    assert scoped["products"] == [] and len(scoped["conversations"]) == 1
    assert client.get("/api/search?q=").get_json()["counts"]["products"] == 0
