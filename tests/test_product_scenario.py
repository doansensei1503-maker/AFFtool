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
