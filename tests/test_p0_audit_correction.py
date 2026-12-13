"""Targeted P0 independent-audit correction tests — all offline.

Every outbound call is a stubbed Opener; no paid provider is contacted.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app import create_app
from app import db as app_db
from app.ai import manager as m
from app.ai import task_lifecycle as life
from app.ai import secrets as ai_secrets

ROOT = Path(__file__).resolve().parent.parent
OK_BODY = {"content": [{"type": "text", "text": "Câu trả lời offline."}],
           "model": "gemini-4-carbon", "usage": {"input_tokens": 10, "output_tokens": 5},
           "stop_reason": "end_turn"}


class Resp:
    def __init__(self, body): self.body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self, n=-1): return self.body


class Opener:
    def __init__(self, body=None, delay=0.0):
        self.calls, self.body, self.delay = [], body or OK_BODY, delay
        self.lock = threading.Lock()

    def open(self, req, timeout=None):
        with self.lock:
            self.calls.append(req)
        if self.delay:
            time.sleep(self.delay)
        return Resp(self.body)


@pytest.fixture()
def app(tmp_path):
    a = create_app({"DB_PATH": str(tmp_path / "audit.db")})
    a.testing = True
    with a.app_context():
        p = a.config["AI_MANAGER"].get("genzshop")
        if p: p.set_api_key("sk-offline")
    return a


@pytest.fixture()
def c(app):
    return app.test_client()


def post_chat(client, rid, message="Chào bạn", extra=None):
    body = {"message": message, "contexts": [], "request_id": rid}
    body.update(extra or {})
    return client.post("/api/ai/chat", json=body)


def insert_anomaly(app, day="2000-01-01"):
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    conn.execute("INSERT INTO ai_usage (day,provider,model,usage_mismatch,ok) VALUES (?,?,?,?,?)",
                 (day, "genzshop", "gemini-4-carbon", 1, 0))
    conn.commit()
    return conn.execute("SELECT MAX(id) FROM ai_usage").fetchone()[0]


# 1 — concurrent POST from real threads: one outbound call, one slot holder
def test_concurrent_posts_one_generation(app, monkeypatch):
    op = Opener(delay=0.05); monkeypatch.setattr(m, "_opener", op)

    def one(i):
        return post_chat(app.test_client(), f"race-{i}").get_json()

    with ThreadPoolExecutor(max_workers=6) as pool:
        out = list(pool.map(one, range(6)))
    assert sum(1 for o in out if o.get("state") == "COMPLETED") == 1
    assert sum(1 for o in out if o.get("error_class") == "BUSY") == 5
    assert len(op.calls) == 1


# 2 — analyze and chat compete for the SAME global generation slot
def test_analyze_chat_slot_contention(app, monkeypatch, tmp_path):
    op = Opener(delay=0.05); monkeypatch.setattr(m, "_opener", op)
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    conn.execute("INSERT INTO products (id,name,price,collected_at,last_updated) VALUES (1,'Áo',100,'2026-01-01','2026-01-01')")
    conn.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        def chat(): return post_chat(app.test_client(), "slot-chat").status_code
        def analyze(): return app.test_client().post("/api/ai/analyze", json={
            "product_id": 1, "question": "Phân tích?", "request_id": "slot-analyze"}).status_code
        f1 = pool.submit(chat)
        f2 = pool.submit(analyze)
        codes = [f1.result(), f2.result()]
    assert sorted(codes) == [200, 409]
    assert len(op.calls) == 1


# 3 — cancel while provider is processing: no second call, slot held until reconcile
def test_cancel_during_transport(app, monkeypatch):
    op = Opener(delay=0.4); monkeypatch.setattr(m, "_opener", op)
    client = app.test_client()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(lambda: post_chat(client, "cancel-transport"))
        time.sleep(0.05)
        conn = app.config["AI_MANAGER"].usage_store._conn_factory()
        row = conn.execute("SELECT task_id FROM ai_task_runs WHERE request_id='cancel-transport'").fetchone()
        canceled = client.post(f"/api/ai/tasks/{row[0]}/cancel", json={}).get_json()
        assert canceled["state"] == "CANCELLING"
        assert client.get("/api/ai/tasks/active").get_json()["state"] == "CANCELLING"
        client.post(f"/api/ai/tasks/{row[0]}/transport-cancelled", json={})
        future.result()
    assert len(op.calls) == 1
    assert client.get("/api/ai/tasks/" + row[0]).get_json()["state"] == "UNKNOWN"


# 4 — late provider response after cancel cannot create a final message
def test_late_response_after_cancel_no_final(app, monkeypatch):
    op = Opener(delay=0.3); monkeypatch.setattr(m, "_opener", op)
    client = app.test_client()
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(lambda: post_chat(client, "late-1"))
        time.sleep(0.05)
        tid = conn.execute("SELECT task_id FROM ai_task_runs WHERE request_id='late-1'").fetchone()[0]
        client.post(f"/api/ai/tasks/{tid}/cancel", json={})
        out = future.result().get_json()
    assert out["state"] == "UNKNOWN"
    assert out.get("risk_note")
    assert client.get("/api/ai/tasks/" + tid).get_json()["state"] == "UNKNOWN"


# 5 — startup recovery frees the slot but keeps the unresolved budget hold
def test_stale_task_recovery(app):
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    old = time.time() - 1000
    conn.execute("INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,started_at,updated_at) "
                 "VALUES ('stale','stale-r','GENERATING','f',?,?)", (old, old))
    conn.execute("""INSERT INTO ai_reservations
        (reservation_id,task_id,request_id,estimated_cost,input_tokens,output_tokens,
         uncertain,created_at,updated_at) VALUES ('res-stale','stale','stale-r',0.01,10,5,0,'x','x')""")
    conn.commit()
    assert life.active_run(conn).task_id == "stale"
    recovered = life.recover_startup(conn)
    assert recovered == ["stale"]
    run = life.get_run(conn, "stale")
    assert run.state == "UNKNOWN" and run.gateway_confirmed == 0
    assert "restart" in run.risk_note.lower()
    assert life.active_run(conn) is None
    hold = conn.execute("SELECT settled_at,uncertain FROM ai_reservations WHERE reservation_id='res-stale'").fetchone()
    assert hold["settled_at"] is None and hold["uncertain"] == 1  # never auto-release
    # UNKNOWN remains terminal: no retry and no late-write resurrection.
    life.finish(conn, "stale", state="FAILED", error="late")
    assert life.get_run(conn, "stale").state == "UNKNOWN"


# 5b — reservations survive manager restart and can be settled by the new manager
def test_reservation_survives_restart(app):
    store = app.config["AI_MANAGER"].usage_store
    mgr = app.config["AI_MANAGER"]
    mgr.daily_input_token_limit = mgr.estimate_tokens("x" * 100)
    rid, err = mgr.admit("x" * 100, 10, task_id="restart-task", request_id="restart-req")
    assert rid and not err
    fresh = m.AIProviderManager(usage_store=store,
                                daily_input_token_limit=mgr.estimate_tokens("x" * 100))
    _, blocked = fresh.admit("x" * 100, 10)
    assert blocked == "daily_input_token_limit"
    fresh.settle(rid)
    _, allowed = fresh.admit("x" * 100, 10, task_id="after", request_id="after-req")
    assert allowed is None


# 5c — explicit reconciliation releases the matching persistent reservation
def test_reconcile_releases_matching_reservation(app):
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    now = time.time()
    conn.execute("INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,reservation_id,started_at,updated_at) "
                 "VALUES ('rec','rec-r','RECONCILING','f','res-rec',?,?)", (now, now))
    conn.execute("""INSERT INTO ai_reservations
        (reservation_id,task_id,request_id,estimated_cost,input_tokens,output_tokens,
         uncertain,created_at,updated_at) VALUES ('res-rec','rec','rec-r',0.01,10,5,1,'x','x')""")
    conn.commit()
    client = app.test_client()
    out = client.post("/api/ai/tasks/rec/reconcile", json={"confirm": True, "error_class": "UNKNOWN"}).get_json()
    assert out["state"] == "UNKNOWN" and out["reservations_released"] >= 1
    hold = conn.execute("SELECT settled_at FROM ai_reservations WHERE reservation_id='res-rec'").fetchone()
    assert hold["settled_at"] is not None
    assert life.active_run(conn) is None


# 5d — usage without token telemetry is UNKNOWN: never auto-release the hold
def test_unknown_usage_keeps_reservation(app, monkeypatch):
    body = {"content": [{"type": "text", "text": "Trả lời offline."}],
            "model": "gemini-4-carbon", "stop_reason": "end_turn"}
    monkeypatch.setattr(m, "_opener", Opener(body))
    out = post_chat(app.test_client(), "unknown-usage").get_json()
    assert out["ok"] and out["state"] == "COMPLETED"
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    hold = conn.execute("SELECT settled_at,uncertain,task_id,request_id FROM ai_reservations "
                        "WHERE task_id=?", (out["task_id"],)).fetchone()
    assert hold and hold["settled_at"] is None and hold["uncertain"] == 1
    assert hold["request_id"] == out["request_id"]


# 5e — actual create_app boot reconciles interrupted work before serving requests
def test_create_app_recovers_stale_task_on_boot(tmp_path):
    path = str(tmp_path / "boot.db")
    app_db.init_db(path)
    conn = app_db.connect(path)
    old = time.time() - 5000
    conn.execute("INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,started_at,updated_at) "
                 "VALUES ('boot-stale','boot-r','GENERATING','f',?,?)", (old, old))
    conn.execute("""INSERT INTO ai_reservations
        (reservation_id,task_id,request_id,estimated_cost,input_tokens,output_tokens,
         uncertain,created_at,updated_at) VALUES ('res-boot','boot-stale','boot-r',0.01,10,5,0,'x','x')""")
    conn.commit()
    conn.close()

    a = create_app({"DB_PATH": path})
    store = a.config["AI_MANAGER"].usage_store
    boot_conn = store._conn_factory()
    run = life.get_run(boot_conn, "boot-stale")
    assert run.state == "UNKNOWN" and run.gateway_confirmed == 0
    assert life.active_run(boot_conn) is None
    hold = boot_conn.execute(
        "SELECT settled_at,uncertain FROM ai_reservations WHERE reservation_id='res-boot'").fetchone()
    assert hold["settled_at"] is None and hold["uncertain"] == 1


# 6 — UNKNOWN polling terminates via explicit user reconciliation
def test_unknown_polling_termination(app):
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    conn.execute("INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,started_at,updated_at) "
                 "VALUES ('unc','unc-r','GENERATING','f',?,?)", (time.time(), time.time()))
    conn.commit()
    life.reconcile_unknown(conn, "unc")
    assert life.get_run(conn, "unc").state == "UNKNOWN"
    assert life.active_run(conn) is None
    # Terminal state is immutable under late callback: no exception, no change.
    life.finish(conn, "unc", state="FAILED", error="late")
    assert life.get_run(conn, "unc").state == "UNKNOWN"


# 7 — cache hit and budget block produce generation_calls=0
def test_cache_hit_no_generation_call(app, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    client = app.test_client()
    first = post_chat(client, "cache-1").get_json()
    second = post_chat(client, "cache-2").get_json()
    assert first["state"] == "COMPLETED" and second["ok"]
    assert len(op.calls) == 1
    tid = second["task_id"]
    assert client.get("/api/ai/tasks/" + tid).get_json()["generation_calls"] == 0


def test_budget_blocked_no_generation_call(app, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    app.config["AI_MANAGER"].daily_input_token_limit = 1
    out = post_chat(app.test_client(), "block-1").get_json()
    assert out["error_class"] in ("TOKEN_LIMIT", "BUDGET_EXCEEDED")
    assert len(op.calls) == 0
    assert app.test_client().get("/api/ai/tasks/" + out["task_id"]).get_json()["generation_calls"] == 0


# 8 — full outbound payload cap, including system prompt and question
def test_full_payload_cap(app, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    out = post_chat(app.test_client(), "big-1", message="x" * 4000).get_json()
    assert out["error_class"] == "TOKEN_LIMIT"
    assert len(op.calls) == 0


# 9 — admission race: one reserving thread wins
def test_atomic_admission_race(app):
    mgr = app.config["AI_MANAGER"]
    mgr.daily_input_token_limit = mgr.estimate_tokens("x" * 100)  # room for exactly one
    results = []

    def attempt():
        rid, err = mgr.admit("x" * 100, 10)
        if rid:
            mgr.settle(rid)
        results.append(err)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: attempt(), range(8)))
    assert results.count(None) == 1
    assert results.count("daily_input_token_limit") == 7


# 10 — anomaly circuit survives a day rollover and restart, ack by exact IDs
def test_anomaly_circuit_rollover_and_restart(app, monkeypatch):
    store = app.config["AI_MANAGER"].usage_store
    aid = insert_anomaly(app, "2000-01-01")
    assert store.unacknowledged_mismatch_ids() and aid in store.unacknowledged_mismatch_ids()
    _, err = app.config["AI_MANAGER"].admit("hello", 10)
    assert err == "usage_mismatch_circuit_open"
    # Recreate manager (simulates restart) — original usage row untouched.
    from app.ai import manager as mgrmod
    fresh = mgrmod.build_manager_from_env(
        api_key="sk-offline", usage_store=mgrmod.UsageStore(store._conn_factory),
        settings={"daily_request_limit": "30", "daily_input_tokens": "60000",
                  "daily_output_tokens": "24000", "daily_cost_budget": "1",
                  "strict_usd_budget": "0", "model": "gemini-4-carbon"})
    _, err = fresh.admit("hello", 10)
    assert err == "usage_mismatch_circuit_open"
    assert store.acknowledge_mismatch_ids([aid]) == 1
    fresh2 = mgrmod.build_manager_from_env(
        api_key="sk-offline", usage_store=mgrmod.UsageStore(store._conn_factory),
        settings={"daily_request_limit": "30", "daily_input_tokens": "60000",
                  "daily_output_tokens": "24000", "daily_cost_budget": "1",
                  "strict_usd_budget": "0", "model": "gemini-4-carbon"})
    rid, err = fresh2.admit("hello", 10)
    assert err is None and rid
    fresh2.settle(rid)
    conn = store._conn_factory()
    assert conn.execute("SELECT usage_mismatch FROM ai_usage WHERE id=?", (aid,)).fetchone()[0] == 1


# 11 — same Request ID + different payload is rejected while task runs
def test_request_id_conflict_while_running(app, monkeypatch):
    op = Opener(delay=0.3); monkeypatch.setattr(m, "_opener", op)
    client = app.test_client()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(lambda: post_chat(client, "same-rid"))
        time.sleep(0.05)
        conflict = post_chat(client, "same-rid", message="Khác payload")
        assert conflict.status_code == 400
        assert conflict.get_json()["error_class"] == "INVALID_REQUEST"
        duplicate = post_chat(client, "same-rid")
        assert duplicate.status_code in (200, 409)
        future.result()
    assert len(op.calls) == 1


# 12 — no silent fallback from ai_analyze
def test_analyze_no_fallback(app, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    conn = app.config["AI_MANAGER"].usage_store._conn_factory()
    conn.execute("INSERT INTO products (id,name,price,collected_at,last_updated) VALUES (7,'Sản phẩm',10,'2026-01-01','2026-01-01')")
    conn.commit()
    out = app.test_client().post("/api/ai/analyze", json={"product_id": 7, "question": "Tóm tắt?"}).get_json()
    assert out["provider"] == "genzshop" and not out.get("mock")
    assert len(op.calls) == 1


# 13 — API key survives an upgrade-equivalent migration/restart
def test_api_key_preservation_migration(tmp_path):
    path = str(tmp_path / "secrets" / "key.bin")
    ai_secrets.save_api_key("sk-upgrade-preserved", path=path, allow_plaintext=True)
    for _ in range(3):  # repeated app init, as in version upgrades
        create_app({"DB_PATH": str(tmp_path / "db.sqlite")})
    assert ai_secrets.load_api_key(path) == "sk-upgrade-preserved"


# 14 — deep research uses ONE shared generation with local, versioned evidence
def test_deep_research_mode_uses_one_generation_with_data_version(app, monkeypatch):
    op = Opener(); monkeypatch.setattr(m, "_opener", op)
    out = post_chat(app.test_client(), "deep-mode-1", "Cơ hội ngành hàng?",
                    extra={"mode": "deep_research"}).get_json()
    assert out["ok"] and out["request_mode"] == "deep_research"
    assert out["source"] == "deep_research" and out["data_version"]
    assert len(op.calls) == 1
    sent = json.loads(op.calls[0].data.decode("utf-8", "ignore"))["messages"][0]["content"]
    assert "CHẾ ĐỘ NGHIÊN CỨU SÂU" in sent and "DATA_VERSION=" in sent
    assert "search_volume" in sent and "không suy ra quy mô thị trường" in sent
