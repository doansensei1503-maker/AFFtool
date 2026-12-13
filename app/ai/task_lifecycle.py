"""Authoritative AI request lifecycle (P0 single pipeline).

One task = one persistent Task ID + one Request ID + at most one generation
call. State transitions are atomic and validated in SQLite; a process-wide
lock enforces global AI concurrency = 1. Frontend mirrors these states but
the backend is the source of truth for the running task.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass, field

from app.ai.manager import ai_task_key

STATES = ("IDLE", "VALIDATING", "PREPARING", "QUEUED", "CONNECTING", "GENERATING",
          "COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED", "UNKNOWN")
TERMINAL = frozenset({"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED", "UNKNOWN"})
ALLOWED: dict[str, frozenset[str]] = {
    "IDLE": frozenset({"VALIDATING"}),
    "VALIDATING": frozenset({"PREPARING", "FAILED"}),
    "PREPARING": frozenset({"QUEUED", "COMPLETED", "FAILED", "CANCELLED"}),
    "QUEUED": frozenset({"CONNECTING", "COMPLETED", "CANCELLED", "FAILED"}),
    "CONNECTING": frozenset({"GENERATING", "FAILED", "TIMED_OUT", "CANCELLED", "UNKNOWN"}),
    "GENERATING": frozenset({"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED", "UNKNOWN"}),
    **{s: frozenset({"IDLE", "FAILED"}) for s in TERMINAL},
}

# Classifier → user-facing error class required by the directive.
ERROR_MAP = {
    "config": "INVALID_REQUEST", "auth": "INVALID_API_KEY", "not_found": "PERMISSION_DENIED",
    "rate_limit": "RATE_LIMIT", "budget": "BUDGET_EXCEEDED", "server": "PROVIDER_ERROR",
    "network": "NETWORK_ERROR", "timeout": "TIMEOUT", "cancelled": "CANCELLED",
    "invalid_response": "INVALID_RESPONSE", "usage_mismatch": "USAGE_MISMATCH",
}

_lock = threading.Lock()   # process-wide single-flight; SQLite enforces persistence


@dataclass
class TaskRun:
    task_id: str
    request_id: str
    state: str
    fingerprint: str
    payload: dict = field(default_factory=dict)
    result: dict | None = None
    error_class: str = ""
    error: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0
    generation_calls: int = 0

    @property
    def elapsed_ms(self) -> int:
        end = self.finished_at or time.time()
        return int((end - self.started_at) * 1000) if self.started_at else 0

    def public(self) -> dict:
        return {"task_id": self.task_id, "request_id": self.request_id, "state": self.state,
                "error_class": self.error_class, "error": self.error,
                "elapsed_ms": self.elapsed_ms, "finished_at": self.finished_at,
                "generation_calls": self.generation_calls,
                **({"result": self.result} if self.result else {})}


def _row_to_run(row: sqlite3.Row | None) -> TaskRun | None:
    if not row:
        return None
    return TaskRun(task_id=row["task_id"], request_id=row["request_id"], state=row["state"],
                   fingerprint=row["fingerprint"], payload=json.loads(row["payload"] or "{}"),
                   result=json.loads(row["result"]) if row["result"] else None,
                   error_class=row["error_class"] or "", error=row["error"] or "",
                   started_at=row["started_at"] or 0.0, finished_at=row["finished_at"] or 0.0,
                   generation_calls=row["generation_calls"] or 0)


def get_run(conn: sqlite3.Connection, task_id: str) -> TaskRun | None:
    return _row_to_run(conn.execute("SELECT * FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone())


def active_run(conn: sqlite3.Connection) -> TaskRun | None:
    row = conn.execute(
        "SELECT * FROM ai_task_runs WHERE state NOT IN "
        "('COMPLETED','FAILED','TIMED_OUT','CANCELLED','UNKNOWN') "
        "ORDER BY started_at DESC LIMIT 1").fetchone()
    if row and row["started_at"] and time.time() - row["started_at"] > 900:
        # No backend task can legitimately run >15 min: mark UNKNOWN, release lock.
        conn.execute("UPDATE ai_task_runs SET state='UNKNOWN',finished_at=?,updated_at=? WHERE task_id=?",
                     (time.time(), time.time(), row["task_id"]))
        conn.commit()
        row = conn.execute("SELECT * FROM ai_task_runs WHERE task_id=?", (row["task_id"],)).fetchone()
    return _row_to_run(row)


def transition(conn: sqlite3.Connection, task_id: str, target: str) -> TaskRun:
    """Atomic validated transition. Raises ValueError on an illegal transition."""
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                raise ValueError("unknown task")
            current = row["state"]
            if target not in ALLOWED.get(current, frozenset()):
                raise ValueError(f"illegal transition {current} -> {target}")
            now = time.time()
            finished = now if target in TERMINAL else 0.0
            conn.execute("UPDATE ai_task_runs SET state=?,finished_at=?,updated_at=? WHERE task_id=?",
                         (target, finished, now, task_id))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    run = get_run(conn, task_id)
    assert run is not None
    return run


def begin(conn: sqlite3.Connection, *, task_id: str, request_id: str,
          payload: dict, fingerprint: str) -> tuple[TaskRun | None, str | None]:
    """Claim the single AI slot. Returns (run, None) or (existing_run, conflict)."""
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        now = time.time()
        try:
            conn.execute(
                "UPDATE ai_task_runs SET state='UNKNOWN',finished_at=?,updated_at=? "
                "WHERE state NOT IN ('COMPLETED','FAILED','TIMED_OUT','CANCELLED','UNKNOWN') AND started_at < ?",
                (now, now, now - 900))
            busy = conn.execute(
                "SELECT * FROM ai_task_runs WHERE state NOT IN "
                "('COMPLETED','FAILED','TIMED_OUT','CANCELLED','UNKNOWN') LIMIT 1").fetchone()
            if busy:
                conn.commit()
                return _row_to_run(busy), "busy"
            prior = conn.execute("SELECT * FROM ai_task_runs WHERE request_id=?", (request_id,)).fetchone()
            if prior:
                if prior["fingerprint"] != fingerprint:
                    conn.commit()
                    return _row_to_run(prior), "request_id_conflict"
                conn.commit()
                return _row_to_run(prior), "duplicate"
            conn.execute(
                "INSERT INTO ai_task_runs (task_id,request_id,state,fingerprint,payload,started_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (task_id, request_id, "VALIDATING", fingerprint,
                 json.dumps(payload, ensure_ascii=False), now, now))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    run = get_run(conn, task_id)
    assert run is not None
    return run, None


def mark_generation(conn: sqlite3.Connection, task_id: str) -> None:
    """Record the single billable generation call. Never call twice per task."""
    with _lock:
        row = conn.execute("SELECT generation_calls FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone()
        if not row or row["generation_calls"] >= 1:
            raise ValueError("generation call already made for this task")
        conn.execute("UPDATE ai_task_runs SET generation_calls=1 WHERE task_id=?", (task_id,))
        conn.commit()


def finish(conn: sqlite3.Connection, task_id: str, *, result: dict | None = None,
           error_class: str = "", error: str = "", state: str = "COMPLETED") -> TaskRun:
    run = transition(conn, task_id, state)
    conn.execute("UPDATE ai_task_runs SET result=?,error_class=?,error=? WHERE task_id=?",
                 (json.dumps(result or {}, ensure_ascii=False), error_class, error[:500], task_id))
    conn.commit()
    return get_run(conn, task_id) or run


def fingerprint_payload(**parts) -> str:
    return ai_task_key(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str))


def request_id_mismatch_message() -> str:
    return "Request ID đã dùng cho một yêu cầu khác. Không gửi lại request trùng."
