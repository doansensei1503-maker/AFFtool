"""Milestone 5 — Action Engine and local task queue tests."""
import pytest
from app import create_app

@pytest.fixture()
def c(tmp_path):
    a = create_app({"DB_PATH": str(tmp_path / "a.db")})
    a.testing = True
    with a.app_context():
        from app import db
        dconn = db.connect(str(tmp_path / "a.db"))
        db.execute(dconn, "INSERT INTO products (name,collected_at,last_updated) VALUES ('Test',datetime('now'),datetime('now'))")
        dconn.close()
        p = a.config["AI_MANAGER"].get("genzshop")
        if p: p.set_api_key("sk-test")
    return a.test_client()

def test_action_allowlist_read_vs_write(c):
    tools = c.get("/api/ai/actions").get_json()
    reg = {t["name"]: t for t in tools}
    assert reg["find_products"]["read_only"] is True
    assert reg["add_watchlist"]["read_only"] is False
    proposal = {"actions": [
        {"tool": "calculate_profit", "args": {"revenue": 500000, "commission_rate": 12, "cost": 20000}},
        {"tool": "add_watchlist", "args": {"product_id": 1}},
    ]}
    blocked = c.post("/api/ai/actions/run", json=proposal).get_json()
    assert blocked["ok"] is False
    assert blocked["results"][0]["data"]["profit"] == 40000
    assert "confirmation" in blocked["results"][1]["error"]
    confirmed = c.post("/api/ai/actions/run", json=dict(proposal, confirm=True)).get_json()
    assert confirmed["ok"] is True

def test_action_rejects_unknown_tool_and_sensitive_field(c):
    r = c.post("/api/ai/actions/run", json={"actions": [
        {"tool": "run_shell", "args": {"cmd": "ls"}},
        {"tool": "find_products", "args": {"query": "x", "api_key": "leak"}},
    ]}).get_json()
    assert r["ok"] is False
    assert "unknown tool" in r["results"][0]["error"]
    assert "sensitive" in r["results"][1]["error"]

def test_task_queue_lifecycle(c):
    t = c.post("/api/tasks", json={"title": "So sánh 3 sản phẩm", "kind": "local", "priority": 2}).get_json()
    tid = t["id"]
    assert t["status"] == "queued"
    assert c.post(f"/api/tasks/{tid}/status", json={"status": "start"}).get_json()["status"] == "running"
    assert c.post(f"/api/tasks/{tid}/status", json={"status": "pause"}).get_json()["status"] == "paused"
    assert c.post(f"/api/tasks/{tid}/status", json={"status": "resume"}).get_json()["status"] == "queued"
    assert c.post(f"/api/tasks/{tid}/status", json={"status": "cancel"}).get_json()["status"] == "cancelled"
    log = c.get(f"/api/tasks/{tid}/log").get_json()
    assert any(x["message"] == "pause" for x in log)
    bad = c.post("/api/tasks", json={"title": "", "kind": "ai"})
    assert bad.status_code == 400
