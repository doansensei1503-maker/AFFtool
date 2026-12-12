"""Directive 017 Phase 8: operator decision tracking + closed measurement loop."""
import pytest

from app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "decisions.db"), "EXTENSION_TOKEN": "t"})
    app.testing = True
    return app.test_client()


def test_create_and_list_decision(client):
    r = client.post("/api/operator/decisions", json={
        "action": "Đăng 3 video cho sản phẩm nồi chiên",
        "reason": "CVR cao nhưng views thấp",
        "confidence": "vừa",
        "next_step": "Quay hôm nay",
    })
    assert r.status_code == 201
    did = r.get_json()["id"]
    rows = client.get("/api/operator/decisions").get_json()
    assert rows[0]["id"] == did
    assert rows[0]["source"] == "user"
    assert rows[0]["status"] == "open"


def test_decision_validation(client):
    assert client.post("/api/operator/decisions", json={}).status_code == 400
    assert client.post("/api/operator/decisions", json={"action": "x", "source": "bot"}).status_code == 400
    assert client.post("/api/operator/decisions", json={"action": "x", "status": "weird"}).status_code == 400
    assert client.get("/api/operator/decisions?status=weird").status_code == 400


def test_update_status_and_measure(client):
    did = client.post("/api/operator/decisions", json={"action": "A"}).get_json()["id"]
    r = client.patch(f"/api/operator/decisions/{did}", json={"status": "done"})
    assert r.get_json()["status"] == "done"
    # done without measurement is flagged by review
    rev = client.get("/api/operator/decisions/review").get_json()
    assert any(d["id"] == did for d in rev["done_unmeasured"])
    r = client.patch(f"/api/operator/decisions/{did}", json={"measured_result": "clicks +18%, 0 đơn"})
    body = r.get_json()
    assert body["measured_result"] == "clicks +18%, 0 đơn"
    assert body["measured_at"]
    rev = client.get("/api/operator/decisions/review").get_json()
    assert not any(d["id"] == did for d in rev["done_unmeasured"])
    assert rev["measured"] == 1


def test_decision_patch_errors(client):
    assert client.patch("/api/operator/decisions/999", json={"status": "done"}).status_code == 404
    did = client.post("/api/operator/decisions", json={"action": "B"}).get_json()["id"]
    assert client.patch(f"/api/operator/decisions/{did}", json={}).status_code == 400
    assert client.patch(f"/api/operator/decisions/{did}", json={"status": "nope"}).status_code == 400
    assert client.patch(f"/api/operator/decisions/{did}", json={"measured_result": "  "}).status_code == 400


def test_evidence_serialized(client):
    import json
    did = client.post("/api/operator/decisions",
                      json={"action": "C", "evidence": {"clicks": 120, "orders": 0}}).get_json()["id"]
    row = client.get("/api/operator/decisions").get_json()[0]
    assert row["id"] == did
    assert json.loads(row["evidence_json"]) == {"clicks": 120, "orders": 0}
