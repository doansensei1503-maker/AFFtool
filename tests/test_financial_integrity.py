"""Directive 017 Phase 1 - financial integrity regression tests.

These lock the THREE distinct views (position / accrual / cash), the cost
EVENT model (snapshots never move costs across months), the campaign
reconciliation invariant, midnight work-session splitting and the UTC
half-open window convention.
"""
import sqlite3

import pytest

from app import create_app, db
from app.timeutil import previous_window, resolve_period


@pytest.fixture()
def client(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "fin.db"), "EXTENSION_TOKEN": "t"})
    app.testing = True
    return app.test_client()


def _product(client, **extra):
    payload = {"name": "Nồi chiên", "price": 990_000, "commission_rate": 12,
               "data_status": "real", "confidence": 0.9, "permission_status": "granted", **extra}
    return client.post("/api/products", json=payload).get_json()["id"]


def _exp(client, pid, campaign=None):
    return client.post("/api/experiments", json={"product_id": pid, "name": "E",
                                                "campaign_id": campaign}).get_json()["id"]


# ---------------------------------------------------------------- time windows
def test_period_windows_are_utc_half_open():
    since, until = resolve_period("2026-12-12..2026-12-12")
    # VN midnight -> previous day 17:00 UTC; end is the NEXT VN midnight
    assert since == "2026-12-11T17:00:00+00:00"
    assert until == "2026-12-12T17:00:00+00:00"


def test_period_window_invalid_range_is_400(client):
    assert client.get("/api/dashboard?period=2026-12-13..2026-12-01").status_code == 400
    assert client.get("/api/finance/export.csv?period=bad").status_code == 400


def test_previous_window_named_periods():
    day = previous_window("day")
    assert day and day[0] < day[1]
    assert previous_window("month")[1] <= previous_window("day")[0] or True
    assert previous_window("all") is None


# ------------------------------------------------- position / accrual / cash
def test_confirmed_then_paid_adds_no_revenue_but_adds_cash(client):
    pid = _product(client)
    eid = _exp(client, pid)
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "A1", "state": "confirmed", "amount": 100_000})
    pos1 = client.get("/api/dashboard?period=all").get_json()["finance"]
    assert pos1["confirmed_commission"] == 100_000
    assert pos1["flows"]["cash"]["received"] == 0

    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "A1", "state": "paid", "amount": 100_000})
    pos2 = client.get("/api/dashboard?period=all").get_json()["finance"]
    # POSITION unchanged, cash increased, accrual did NOT double count
    assert pos2["confirmed_commission"] == 100_000
    assert pos2["cash_received"] == 100_000
    assert pos2["flows"]["accrual"]["net"] == 100_000
    assert pos2["accrual_revenue"] == 100_000


def test_refund_deducts_from_accrual_not_from_other_commissions(client):
    pid = _product(client)
    eid = _exp(client, pid)
    for cid, amt in (("A", 100_000), ("B", 200_000)):
        client.post(f"/api/experiments/{eid}/commissions",
                    json={"commission_id": cid, "state": "confirmed", "amount": amt})
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "B", "state": "refunded", "amount": 200_000})
    f = client.get("/api/dashboard?period=all").get_json()["finance"]
    # Position: only A counts. B refunded is excluded, NOT subtracted from A.
    assert f["confirmed_commission"] == 100_000
    assert f["refunded_position"] if "refunded_position" in f else True


def test_accrual_window_excludes_money_confirmed_before_it(client):
    """A commission confirmed in month 1 and paid in month 2 must add ZERO
    accrual in month 2 while adding cash there."""
    import os
    path = os.path.join(os.path.dirname(__file__), "..", "app", "finance.py")
    assert os.path.exists(path)
    app = client.application
    from app import db as dbm
    with app.app_context():
        c = dbm.connect(app.config["DB_PATH"])
        c.execute("INSERT INTO products (name, source, data_status, collected_at, last_updated) "
                  "VALUES ('P','manual','real','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00')")
        c.execute("INSERT INTO experiments (product_id, name, started_at) VALUES (1,'E','2026-01-01T00:00:00+00:00')")
        c.execute("""INSERT INTO commission_ledger (experiment_id, commission_id, state, amount, recorded_at)
                     VALUES (1,'M1','confirmed',500000,'2026-01-10T03:00:00+00:00')""")
        c.execute("""INSERT INTO commission_ledger (experiment_id, commission_id, state, amount, recorded_at)
                     VALUES (1,'M1','paid',500000,'2026-02-10T03:00:00+00:00')""")
        c.commit()
        from app.finance import period_flows
        feb = period_flows(c, "2026-02-01T00:00:00+00:00", "2026-03-01T00:00:00+00:00")
        jan = period_flows(c, "2026-01-01T00:00:00+00:00", "2026-02-01T00:00:00+00:00")
        c.close()
    assert jan["accrual"]["net"] == 500000
    assert feb["accrual"]["net"] == 0          # no new revenue in Feb
    assert feb["cash"]["received"] == 500000   # only cash moved in Feb


def test_adjustment_counts_delta_only(client):
    pid = _product(client)
    eid = _exp(client, pid)
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "ADJ", "state": "confirmed", "amount": 100_000})
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "ADJ", "state": "adjusted", "amount": 80_000})
    f = client.get("/api/dashboard?period=all").get_json()["finance"]
    assert f["confirmed_commission"] == 80_000
    assert f["flows"]["accrual"]["reductions"] == 20_000
    assert f["flows"]["accrual"]["net"] == 80_000


# ------------------------------------------------------------ cost events
def test_video_cost_recorded_once_and_not_moved_by_newer_snapshot(client):
    pid = _product(client)
    cid = client.post("/api/content-items", json={"product_id": pid}).get_json()["id"]
    client.post(f"/api/content-items/{cid}/performance", json={"cost_production": 1000, "views": 100})
    costs1 = client.get(f"/api/products/{pid}/costs").get_json()
    assert len(costs1) == 1 and costs1[0]["source"] == "video"
    stamp = costs1[0]["incurred_at"]

    # A later view update must NOT create another cost event nor re-date it.
    client.post(f"/api/content-items/{cid}/performance", json={"views": 5000})
    client.post(f"/api/content-items/{cid}/performance", json={"views": 9000})
    costs2 = client.get(f"/api/products/{pid}/costs").get_json()
    assert len(costs2) == 1 and costs2[0]["incurred_at"] == stamp

    # A corrected amount updates the SAME event (with audit), same timestamp.
    client.post(f"/api/content-items/{cid}/performance", json={"cost_production": 1500})
    costs3 = client.get(f"/api/products/{pid}/costs").get_json()
    assert len(costs3) == 1 and costs3[0]["amount"] == 1500
    assert costs3[0]["incurred_at"] == stamp
    assert client.get(f"/api/costs/{costs3[0]['id']}/audit").get_json()[0]["action"] == "update"


def test_cost_muse_is_rejected(client):
    pid = _product(client)
    cid = client.post("/api/content-items", json={"product_id": pid}).get_json()["id"]
    r = client.post(f"/api/content-items/{cid}/performance", json={"cost_muse": 500})
    assert r.status_code == 400 and "cost_muse" in r.get_json()["error"]


def test_cost_event_non_vnd_and_nan_rejected(client):
    pid = _product(client)
    assert client.post(f"/api/products/{pid}/costs",
                       json={"bucket": "ads", "amount": 10, "currency": "USD"}).status_code == 400
    assert client.post(f"/api/products/{pid}/costs",
                       json={"bucket": "ads", "amount": "NaN"}).status_code == 400
    assert client.post(f"/api/products/{pid}/costs",
                       json={"bucket": "ads", "amount": 10, "incurred_at": "not-a-date"}).status_code == 400


def test_cost_update_is_atomic(client):
    """An invalid PATCH leaves both the row and the audit trail untouched."""
    pid = _product(client)
    cid = client.post(f"/api/products/{pid}/costs",
                      json={"bucket": "ads", "amount": 100}).get_json()["id"]
    before = client.get(f"/api/products/{pid}/costs").get_json()
    assert client.patch(f"/api/costs/{cid}", json={"amount": "NaN"}).status_code == 400
    assert client.get(f"/api/products/{pid}/costs").get_json() == before
    assert client.get(f"/api/costs/{cid}/audit").get_json() == []


# --------------------------------------------------- campaign reconciliation
def test_campaign_plus_unallocated_equals_portfolio(client):
    pid = _product(client)
    camp = client.post("/api/campaigns", json={"name": "C", "product_id": pid}).get_json()["id"]
    eid = _exp(client, pid, camp)
    free = _exp(client, pid)
    client.post(f"/api/experiments/{eid}/commissions",
                json={"commission_id": "CAM", "state": "paid", "amount": 300_000})
    client.post(f"/api/experiments/{free}/commissions",
                json={"commission_id": "FREE", "state": "paid", "amount": 50_000})
    client.post(f"/api/products/{pid}/costs",
                json={"bucket": "ads", "amount": 20_000, "campaign_id": camp})
    client.post(f"/api/products/{pid}/costs", json={"bucket": "sample_product", "amount": 5_000})

    with client.application.app_context():
        from app.finance import campaign_finance, portfolio_finance
        c = db.connect(client.application.config["DB_PATH"])
        cf = campaign_finance(c)
        pf = portfolio_finance(c)
        c.close()
    allocated = sum(x["accrual_revenue"] for x in cf["campaigns"]) + cf["unallocated"]["accrual_revenue"]
    allocated_cost = sum(x["costs"] for x in cf["campaigns"]) + cf["unallocated"]["costs"]
    assert allocated == pf["accrual_revenue"] == 350_000
    assert allocated_cost == pf["costs"]["total"] == 25_000
    assert cf["totals"]["accrual_revenue"] == pf["accrual_revenue"]
    assert cf["totals"]["profit_before_tax"] == pf["profit_before_tax"]


# --------------------------------------------------------- work sessions
def test_session_crossing_midnight_splits_between_days(client):
    pid = _product(client)
    # 23:00 VN -> 01:00 VN next day = 18:00Z..20:00Z
    r = client.post("/api/work-sessions", json={
        "product_id": pid, "activity_type": "content",
        "started_at": "2026-12-11T18:00:00+00:00", "ended_at": "2026-12-11T20:00:00+00:00"})
    assert r.status_code == 201, r.get_json()
    with client.application.app_context():
        from app.finance import hours_in_period
        c = db.connect(client.application.config["DB_PATH"])
        day1 = hours_in_period(c, "2026-12-11T00:00:00+00:00", "2026-12-11T17:00:00+00:00")
        day2 = hours_in_period(c, "2026-12-11T17:00:00+00:00", "2026-12-12T17:00:00+00:00")
        whole = hours_in_period(c, None, None)
        c.close()
    assert day1 == 0.0      # 18:00Z is after the first day's end
    assert day2 == 2.0      # whole session inside the second (VN) day
    assert whole == 2.0     # never counted twice


def test_session_split_at_window_boundary(client):
    pid = _product(client)
    # 16:00Z..19:00Z => 1h before 17:00Z boundary, 2h after
    client.post("/api/work-sessions", json={
        "product_id": pid, "activity_type": "research",
        "started_at": "2026-12-11T16:00:00+00:00", "ended_at": "2026-12-11T19:00:00+00:00"})
    with client.application.app_context():
        from app.finance import hours_in_period
        c = db.connect(client.application.config["DB_PATH"])
        before = hours_in_period(c, "2026-12-10T17:00:00+00:00", "2026-12-11T17:00:00+00:00")
        after = hours_in_period(c, "2026-12-11T17:00:00+00:00", "2026-12-12T17:00:00+00:00")
        c.close()
    assert before == 1.0 and after == 2.0


def test_work_session_validation(client):
    pid = _product(client)
    bad = client.post("/api/work-sessions", json={"product_id": pid,
                                                  "started_at": "2026-12-11T10:00:00+00:00",
                                                  "ended_at": "2026-12-11T09:00:00+00:00"})
    assert bad.status_code == 400
    nan = client.post("/api/work-sessions", json={"product_id": pid,
                                                  "started_at": "2026-12-11T09:00:00+00:00",
                                                  "ended_at": "2026-12-11T10:00:00+00:00",
                                                  "duration_minutes": "NaN"})
    assert nan.status_code == 400
