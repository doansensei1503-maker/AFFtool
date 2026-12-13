"""P0 acceptance tests — ONE CLICK / ONE TASK / ONE AI CALL / ONE RESPONSE.

All offline. Stubbed transport only, no paid API calls.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app import create_app
from app.ai import manager as m
from app.ai import task_lifecycle as life

ROOT = Path(__file__).resolve().parent.parent


class Resp:
    def __init__(self, body: dict):
        self.body = json.dumps(body).encode()

    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self, n=-1): return self.body


class Opener:
    def __init__(self, body=None, fail=None):
        self.calls, self.body, self.fail = [], body, fail

    def open(self, req, timeout=None):
        self.calls.append(req)
        if self.fail:
            raise self.fail
        return Resp(self.body or {"content": [{"type": "text", "text": "Một câu trả lời hoàn chỉnh."}],
                                  "model": "gemini-4-carbon",
                                  "usage": {"input_tokens": 100, "output_tokens": 50},
                                  "stop_reason": "end_turn"})


@pytest.fixture()
def c(tmp_path, monkeypatch):
    a = create_app({"DB_PATH": str(tmp_path / "life.db")})
    a.testing = True
    with a.app_context():
        p = a.config["AI_MANAGER"].get("genzshop")
        if p: p.set_api_key("sk-test")
    # Existing historical mismatches must not block tests.
    from app import db
    db.execute(a.config["AI_MANAGER"].usage_store._conn_factory(),
               "INSERT OR REPLACE INTO settings (key,value,updated_at) VALUES ('ai_anomaly_ack_count','999999',datetime('now'))")
    return a.test_client()


def send(c, *, message="Chào bạn", rid="req-1", tid=None, extra=None):
    body = {"message": message, "contexts": [], "request_id": rid}
    if tid: body["task_id"] = tid
    if extra: body.update(extra)
    return c.post("/api/ai/chat", json=body)


# 1 — one click creates exactly one task
def test_one_click_one_task(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    r = send(c).get_json()
    assert r["ok"] and r["state"] == "COMPLETED"
    runs = c.get("/api/ai/tasks/" + r["task_id"]).get_json()
    assert runs["state"] == "COMPLETED" and runs["generation_calls"] == 1
    assert len(op.calls) == 1


# 2 — send button locked before first await (UI contract in source)
def test_send_button_locked_synchronously():
    src = (ROOT / "public/index.html").read_text(encoding="utf-8")
    fn = src[re.search(r"async function sendChat\([^)]*\)", src).start():src.index("async function retryChat()")]
    first_await = re.search(r"\bawait\s+(api|renderChat)", fn).start()
    assert fn.index('chatState("VALIDATING"') < first_await
    assert fn.index('chatState("VALIDATING"') < fn.index("AbortController")
    locked = (re.search(r"function chatState\([^)]*\)\s*\{(.*?)\n\}", src, re.S).group(1))
    assert "send.disabled = busy" in locked and "cSend.disabled = busy" in locked
    assert "BUSY_STATES.includes(s)" in locked
    assert "comp-stop" in locked


# 3 — Enter while processing creates no new task
def test_enter_while_busy_is_blocked(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    # Hold the slot with a local task in-flight? Use busy state by direct lifecycle insert.
    with c.application.app_context():
        from app import db
        conn = c.application.config["AI_MANAGER"].usage_store._conn_factory()
        db.execute(conn, "INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,started_at,updated_at) "
                         "VALUES ('busy1','r1','CONNECTING','f',?,?)", (__import__("time").time(), __import__("time").time()))
    r = send(c, rid="req-new")
    assert r.status_code == 409 and r.get_json()["error_class"] == "BUSY"
    assert not op.calls


# 4 — repeated clicks send only one outbound request
def test_ten_clicks_one_outbound(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    results = [send(c, rid="dup-click").get_json() for _ in range(10)]
    assert len(op.calls) == 1
    assert sum(1 for r in results if r["ok"] and not r.get("duplicate_suppressed")) == 1
    assert all(r.get("duplicate_suppressed") for r in results[1:])


# 5 — frontend lock bypassed: backend still protects
def test_backend_protects_when_frontend_bypassed(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    with c.application.app_context():
        from app import db
        import time as t
        conn = c.application.config["AI_MANAGER"].usage_store._conn_factory()
        db.execute(conn, "INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,started_at,updated_at) "
                         "VALUES ('active','r0','GENERATING','f',?,?)", (t.time(), t.time()))
    assert send(c, rid="evil").status_code == 409
    assert len(op.calls) == 0


# 6 — success renders exactly one final assistant message
def test_success_one_final_message(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    conv = c.post("/api/ai/conversations", json={"title": "t"}).get_json()
    r = send(c, extra={"conversation_id": conv["id"], "request_id": "final-1"}).get_json()
    msgs = c.get(f"/api/ai/conversations/{conv['id']}/messages").get_json()
    assert len([x for x in msgs if x["role"] == "assistant"]) == 1
    assert msgs[-1]["content"] == r["text"]


# 7 — failure appears in conversation with clear error class
def test_failure_class_is_clear(c, monkeypatch):
    from urllib.error import HTTPError
    err = HTTPError("https://1gw.gwai.cloud/v1/messages", 401, "Unauthorized", {}, None)
    op = Opener(fail=err); monkeypatch.setattr(m, "_opener", op)
    r = send(c, rid="bad-key")
    out = r.get_json()
    assert r.status_code == 400 and out["error_class"] == "INVALID_API_KEY"
    assert out["state"] == "FAILED"


# 8 — timeout does not auto retry
def test_timeout_no_retry(c, monkeypatch):
    import socket
    op = Opener(fail=socket.timeout("timed out")); monkeypatch.setattr(m, "_opener", op)
    out = send(c, rid="timeout-1").get_json()
    assert out["error_class"] in ("TIMEOUT", "NETWORK_ERROR")
    assert len(op.calls) == 1
    # Gateway outcome is unknown; never assert it stopped.
    assert c.get("/api/ai/tasks/" + out["task_id"]).get_json()["state"] == "UNKNOWN"


# 9 — network loss no loop
def test_network_error_no_loop(c, monkeypatch):
    import urllib.error
    op = Opener(fail=urllib.error.URLError("offline")); monkeypatch.setattr(m, "_opener", op)
    out = send(c, rid="net-1").get_json()
    assert out["error_class"] == "NETWORK_ERROR" and len(op.calls) == 1


# 10 — refresh does not resend (duplicate request ID replays saved result)
def test_refresh_replays_result(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    first = send(c, rid="refresh-1").get_json()
    second = send(c, rid="refresh-1").get_json()
    assert second.get("duplicate_suppressed") and second["text"] == first["text"]
    assert len(op.calls) == 1


# 11 — switching tab / reopening workspace creates no generation
def test_reopen_workspace_no_generation(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    for _ in range(5):
        c.get("/")
        c.get("/api/ai/conversations")
        c.get("/api/ai/tasks/active")
    assert not op.calls


# 12 — active task state can be restored via status-only endpoint
def test_restore_state_no_generation(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    with c.application.app_context():
        from app import db
        import time as t
        conn = c.application.config["AI_MANAGER"].usage_store._conn_factory()
        db.execute(conn, "INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,started_at,updated_at) "
                         "VALUES ('restore1','rr','GENERATING','f',?,?)", (t.time(), t.time()))
    active = c.get("/api/ai/tasks/active").get_json()
    st = c.get("/api/ai/tasks/restore1").get_json()
    assert active["state"] == st["state"] == "GENERATING"
    assert not op.calls


# 13 — cancel creates no new request
def test_cancel_no_new_request(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    with c.application.app_context():
        from app import db
        import time as t
        conn = c.application.config["AI_MANAGER"].usage_store._conn_factory()
        db.execute(conn, "INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,started_at,updated_at) "
                         "VALUES ('cancel1','cc','CONNECTING','f',?,?)", (t.time(), t.time()))
    out = c.post("/api/ai/tasks/cancel1/cancel", json={}).get_json()
    assert out["state"] == "CANCELLING" and out["cancellation_requested"] and not op.calls
    # Slot is held until the transport really ends and the user reconciles.
    assert c.get("/api/ai/tasks/active").get_json()["state"] == "CANCELLING"
    c.post("/api/ai/tasks/cancel1/transport-cancelled", json={})
    assert c.get("/api/ai/tasks/active").get_json()["state"] == "RECONCILING"
    done = c.post("/api/ai/tasks/cancel1/reconcile", json={"confirm": True}).get_json()
    assert done["state"] == "UNKNOWN"
    assert c.get("/api/ai/tasks/active").get_json()["state"] == "IDLE"


# 14 — budget blocked before outbound call
def test_budget_blocked_before_call(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    with c.application.app_context():
        app = c.application
        app.config["AI_MANAGER"].daily_input_token_limit = 1
        app.config["AI_MANAGER"].daily_output_token_limit = 1
        p = app.config["AI_MANAGER"].get("genzshop")
        if p: p.set_api_key("sk-test")
    out = send(c, rid="budget-1").get_json()
    assert out["error_class"] in ("TOKEN_LIMIT", "BUDGET_EXCEEDED") and not op.calls


# 15 — cache hit no AI call
def test_cache_hit_no_ai_call(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    first = send(c, rid="cache-1").get_json()
    # Same prompt + same max_tokens -> manager cache; different request_id bypasses ledger.
    second = send(c, rid="cache-2").get_json()
    assert second.get("cached") is True
    assert len(op.calls) == 1 and second["text"] == first["text"]


# 16 — local task no AI call
def test_local_task_no_ai_call(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    for msg in ("hoa hồng 12% của 500000", "tính ROI 20% với hoa hồng 10%", "đếm sản phẩm"):
        out = send(c, rid="local-" + msg[:6], message=msg).get_json()
        assert out["local_only"] is True
    assert not op.calls


# 17 — startup no generation
def test_startup_no_generation(monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    app = create_app({"DB_PATH": str(ROOT / "data" / "affiliate.db")})
    app.testing = True
    assert not op.calls


# 18 — API key survives app rebuild (stored, not in request payload)
def test_api_key_preserved(tmp_path):
    from app.ai import secrets as s
    path = str(tmp_path / "key.bin")
    s.save_api_key("sk-preserved", path=path, allow_plaintext=True)
    assert s.load_api_key(path=path) == "sk-preserved"
    # Existing config path uses the same loader — no input required on startup.


# 19 — usage mismatch triggers protection
def test_usage_mismatch_circuit(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    with c.application.app_context():
        conn = c.application.config["AI_MANAGER"].usage_store._conn_factory()
        conn.execute("UPDATE settings SET value='0' WHERE key='ai_anomaly_ack_count'")
        conn.commit()
        today = m._today()
        conn.execute("INSERT INTO ai_usage (day,provider,input_tokens,output_tokens,usage_mismatch) "
                     "VALUES (?,?,?,?,1)", (today, "genzshop", 70000, 30000))
        conn.commit()
        c.application.config["AI_MANAGER"]._health_cache = None
    out = send(c, rid="mismatch-1").get_json()
    assert out["error_class"] == "USAGE_MISMATCH" and not op.calls


# 20 — no infinite loading: every terminal path sets finished_at
def test_no_infinite_loading(c, monkeypatch):
    from urllib.error import HTTPError
    cases = [Opener(), Opener(fail=HTTPError("u", 401, "x", {}, None))]
    for i, op in enumerate(cases):
        monkeypatch.setattr(m, "_opener", op)
        out = send(c, rid=f"end-{i}").get_json()
        run = c.get("/api/ai/tasks/" + out["task_id"]).get_json()
        assert run["state"] in life.TERMINAL and run["finished_at"] > 0
    assert c.get("/api/ai/tasks/active").get_json()["state"] == "IDLE"


# Extra: illegal transitions rejected
def test_illegal_transition_rejected(c):
    with c.application.app_context():
        conn = c.application.config["AI_MANAGER"].usage_store._conn_factory()
        conn.execute("INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,started_at,updated_at) "
                     "VALUES ('bad','r','COMPLETED','f',0,0)")
        conn.commit()
        with pytest.raises(ValueError):
            life.transition(conn, "bad", "CONNECTING")


# Extra: same request ID with different payload rejected
def test_request_id_conflict_rejected(c, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    send(c, rid="conflict", message="Câu A")
    r = send(c, rid="conflict", message="Câu B")
    assert r.status_code == 400 and r.get_json()["error_class"] == "INVALID_REQUEST"
    assert len(op.calls) == 1
