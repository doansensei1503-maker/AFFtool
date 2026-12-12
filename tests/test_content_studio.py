"""Directive 017 Phase 6/9/3: production checklist, assets, work-log summary,
platform adapters (JS), and extension platform-specific parsing (Node test)."""
import pytest

from app import create_app, db


@pytest.fixture()
def client(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "studio.db"), "EXTENSION_TOKEN": "t"})
    app.testing = True
    return app.test_client()


def _product(client):
    return client.post("/api/products", json={"name": "P", "data_status": "real"}).get_json()["id"]


def _item(client, pid):
    return client.post("/api/content-items", json={"product_id": pid, "title": "V"}).get_json()["id"]


def test_checklist_auto_created_and_toggles(client):
    pid = _product(client)
    cid = _item(client, pid)
    cl = client.get(f"/api/content-items/{cid}/checklist").get_json()
    assert cl["total"] == cl["done"] + cl["total"] - cl["done"] and cl["total"] > 0
    assert cl["complete"] is False and cl["done"] == 0
    step = cl["items"][0]["step"]
    r = client.patch(f"/api/content-items/{cid}/checklist/{step}", json={"done": True})
    assert r.get_json()["done"] == 1
    assert client.patch(f"/api/content-items/{cid}/checklist/{step}", json={"done": "yes"}).status_code == 400
    assert client.patch(f"/api/content-items/{cid}/checklist/xxx", json={"done": True}).status_code == 400
    assert client.get("/api/content-items/99999/checklist").status_code == 404
    # complete all steps
    for it in client.get(f"/api/content-items/{cid}/checklist").get_json()["items"]:
        client.patch(f"/api/content-items/{cid}/checklist/{it['step']}", json={"done": True})
    assert client.get(f"/api/content-items/{cid}/checklist").get_json()["complete"] is True


def test_checklist_items_persist_across_calls(client):
    pid = _product(client)
    cid = _item(client, pid)
    first = client.get(f"/api/content-items/{cid}/checklist").get_json()["items"]
    client.patch(f"/api/content-items/{cid}/checklist/{first[0]['step']}", json={"done": True})
    again = client.get(f"/api/content-items/{cid}/checklist").get_json()["items"]
    assert len(again) == len(first)
    assert any(i["done"] for i in again)


def test_assets_crud_and_validation(client):
    pid = _product(client)
    cid = _item(client, pid)
    assert client.post(f"/api/content-items/{cid}/assets", json={}).status_code == 400
    assert client.post(f"/api/content-items/{cid}/assets",
                       json={"label": "x", "url": "ftp://bad"}).status_code == 400
    r = client.post(f"/api/content-items/{cid}/assets",
                    json={"label": "Hook ref", "url": "https://example.com/x", "kind": "reference"})
    assert r.status_code == 201
    aid = r.get_json()["id"]
    rows = client.get(f"/api/content-items/{cid}/assets").get_json()
    assert rows[0]["label"] == "Hook ref"
    assert client.delete(f"/api/assets/{aid}").status_code == 200
    assert client.get(f"/api/content-items/{cid}/assets").get_json() == []
    assert client.delete(f"/api/assets/{aid}").status_code == 404
    assert client.post(f"/api/content-items/{cid}/assets",
                       json={"label": "z", "kind": "bogus"}).status_code == 400


def test_work_session_summary_splits_correctly(client):
    pid = _product(client)
    # 16:00Z..19:00Z with week window ending at 17:00Z boundary on 2026-12-11
    client.post("/api/work-sessions", json={"product_id": pid, "activity_type": "content",
                                            "started_at": "2026-12-11T16:00:00+00:00",
                                            "ended_at": "2026-12-11T19:00:00+00:00"})
    r = client.get("/api/work-sessions/summary?period=2026-12-11..2026-12-11").get_json()
    # VN day 2026-12-11 = 2026-12-10T17:00Z..2026-12-11T17:00Z -> 1h inside
    assert r["hours"] == 1.0
    assert r["minutes_by_activity"]["content"] == 60.0
    assert r["undated_hours"] == 0


def test_checklist_requires_valid_item(client):
    assert client.get("/api/content-items/888/checklist").status_code == 404
    assert client.patch("/api/content-items/888/checklist/hook", json={"done": True}).status_code == 404
