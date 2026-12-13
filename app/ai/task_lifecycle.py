"""Authoritative AI task lifecycle (P0-2 corrections).

One task = one persistent Task ID + Request ID + at most one outbound
generation. The backend owns the state. Cancellation is explicit and never
claims the gateway stopped; uncertain outcomes stay in RECONCILING/UNKNOWN
and keep their budget reservation until a user reviews the evidence.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass, field

from app.ai.manager import ai_task_key, _now_iso

STATES = (
    "IDLE", "VALIDATING", "PREPARING", "QUEUED", "CONNECTING", "GENERATING",
    "CANCELLING", "RECONCILING", "COMPLETED", "FAILED", "TIMED_OUT",
    "CANCELLED", "UNKNOWN",
)
TERMINAL = frozenset({"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED", "UNKNOWN"})
# States that still hold the single global generation slot. CANCELLING keeps
# the slot until the transport is actually cancelled; RECONCILING keeps it
# until the user reviews an uncertain gateway outcome.
HELD = frozenset({"VALIDATING", "PREPARING", "QUEUED", "CONNECTING", "GENERATING",
                  "CANCELLING", "RECONCILING"})
ALLOWED: dict[str, frozenset[str]] = {
    "IDLE": frozenset({"VALIDATING"}),
    "VALIDATING": frozenset({"PREPARING", "FAILED"}),
    "PREPARING": frozenset({"QUEUED", "COMPLETED", "FAILED", "CANCELLING"}),
    "QUEUED": frozenset({"CONNECTING", "COMPLETED", "FAILED", "CANCELLING"}),
    "CONNECTING": frozenset({"GENERATING", "FAILED", "TIMED_OUT", "CANCELLING", "RECONCILING", "UNKNOWN"}),
    "GENERATING": frozenset({"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLING", "RECONCILING", "UNKNOWN"}),
    "CANCELLING": frozenset({"CANCELLED", "RECONCILING", "FAILED", "UNKNOWN"}),
    "RECONCILING": frozenset({"UNKNOWN", "COMPLETED", "FAILED"}),
    # A normal terminal result can NEVER be overwritten by a late callback.
    "COMPLETED": frozenset(), "FAILED": frozenset(), "TIMED_OUT": frozenset(),
    "CANCELLED": frozenset(), "UNKNOWN": frozenset(),
}

ERROR_MAP = {
    "config": "INVALID_REQUEST", "auth": "INVALID_API_KEY", "not_found": "PERMISSION_DENIED",
    "rate_limit": "RATE_LIMIT", "budget": "BUDGET_EXCEEDED", "server": "PROVIDER_ERROR",
    "network": "NETWORK_ERROR", "timeout": "TIMEOUT", "cancelled": "CANCELLED",
    "invalid_response": "INVALID_RESPONSE", "usage_mismatch": "USAGE_MISMATCH",
}

_lock = threading.RLock()  # process-wide single-flight; SQLite enforces persistence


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
    cancellation_requested: int = 0
    transport_cancelled: int = 0
    gateway_confirmed: int = 0
    risk_note: str = ""
    reservation_id: str = ""

    @property
    def elapsed_ms(self) -> int:
        end = self.finished_at or time.time()
        return int((end - self.started_at) * 1000) if self.started_at else 0

    def public(self) -> dict:
        out = {"task_id": self.task_id, "request_id": self.request_id, "state": self.state,
               "error_class": self.error_class, "error": self.error,
               "elapsed_ms": self.elapsed_ms, "finished_at": self.finished_at,
               "generation_calls": self.generation_calls,
               "cancellation_requested": bool(self.cancellation_requested),
               "transport_cancelled": bool(self.transport_cancelled),
               "gateway_confirmed": bool(self.gateway_confirmed),
               "reservation_id": self.reservation_id,
               "risk_note": self.risk_note}
        if self.result:
            out["result"] = self.result
        return out


def _row_to_run(row: sqlite3.Row | None) -> TaskRun | None:
    if not row:
        return None
    keys = set(row.keys())
    return TaskRun(
        task_id=row["task_id"], request_id=row["request_id"], state=row["state"],
        fingerprint=row["fingerprint"], payload=json.loads(row["payload"] or "{}"),
        result=json.loads(row["result"]) if row["result"] else None,
        error_class=row["error_class"] or "", error=row["error"] or "",
        started_at=row["started_at"] or 0.0, finished_at=row["finished_at"] or 0.0,
        generation_calls=row["generation_calls"] or 0,
        cancellation_requested=int(row["cancellation_requested"] or 0) if "cancellation_requested" in keys else 0,
        transport_cancelled=int(row["transport_cancelled"] or 0) if "transport_cancelled" in keys else 0,
        gateway_confirmed=int(row["gateway_confirmed"] or 0) if "gateway_confirmed" in keys else 0,
        risk_note=row["risk_note"] or "" if "risk_note" in keys else "",
        reservation_id=row["reservation_id"] or "" if "reservation_id" in keys else "",
    )


def get_run(conn: sqlite3.Connection, task_id: str) -> TaskRun | None:
    return _row_to_run(conn.execute("SELECT * FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone())


def active_run(conn: sqlite3.Connection) -> TaskRun | None:
    """Return the slot holder. Stale tasks are NOT proof of gateway stop."""
    placeholders = ",".join("?" * len(HELD))
    row = conn.execute(
        f"SELECT * FROM ai_task_runs WHERE state IN ({placeholders}) "
        "ORDER BY started_at DESC LIMIT 1", tuple(HELD)).fetchone()
    return _row_to_run(row)


def recover_startup(conn: sqlite3.Connection) -> list[str]:
    """Release system slots for tasks interrupted by a crash/restart.

    The gateway outcome is UNKNOWN after a restart: never claim cancellation,
    never retry, and never free the budget hold. Only the slot is released so
    new work can be admitted; the user reconciles usage explicitly later.
    """
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            placeholders = ",".join("?" * len(HELD))
            rows = conn.execute(
                f"SELECT task_id FROM ai_task_runs WHERE state IN ({placeholders})",
                tuple(HELD)).fetchall()
            ids = [r["task_id"] for r in rows]
            if ids:
                marks = ",".join("?" * len(ids))
                now = time.time()
                conn.execute(
                    f"""UPDATE ai_task_runs
                        SET state='UNKNOWN', gateway_confirmed=0, finished_at=?, updated_at=?,
                            risk_note='Server restarted while task was active; gateway outcome UNKNOWN. No auto retry.'
                        WHERE task_id IN ({marks})""",
                    (now, now, *ids))
                # Keep every hold associated with the interrupted tasks. Usage
                # cannot be confirmed after a restart, so only label it UNKNOWN;
                # explicit user reconciliation is the sole release path.
                conn.execute(
                    f"""UPDATE ai_reservations SET uncertain=1,updated_at=?
                        WHERE settled_at IS NULL AND task_id IN ({marks})""",
                    (_now_iso(), *ids))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return ids


def bind_reservation(conn: sqlite3.Connection, task_id: str, reservation_id: str) -> None:
    """Link the authoritative task to its persistent budget hold."""
    with _lock:
        conn.execute("UPDATE ai_task_runs SET reservation_id=?,updated_at=? WHERE task_id=?",
                     (reservation_id, time.time(), task_id))
        conn.commit()


def transition(conn: sqlite3.Connection, task_id: str, target: str,
               *, allow_terminal_overwrite: bool = False) -> TaskRun:
    """Atomic validated transition. Late callbacks cannot overwrite terminal state."""
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT state FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                raise ValueError("unknown task")
            current = row["state"]
            if target not in ALLOWED.get(current, frozenset()) and not (
                    allow_terminal_overwrite and current in TERMINAL):
                raise ValueError(f"illegal transition {current} -> {target}")
            now = time.time()
            conn.execute("UPDATE ai_task_runs SET state=?,finished_at=?,updated_at=? WHERE task_id=?",
                         (target, now if target in TERMINAL else 0.0, now, task_id))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    run = get_run(conn, task_id)
    assert run is not None
    return run


def begin(conn: sqlite3.Connection, *, task_id: str, request_id: str,
          payload: dict, fingerprint: str) -> tuple[TaskRun | None, str | None]:
    """Idempotency FIRST, then the global slot.

    (same Request ID, same fingerprint) -> replay current/terminal state
    (same Request ID, different fingerprint) -> request_id_conflict
    otherwise, claim the one generation slot.
    """
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        now = time.time()
        try:
            prior = conn.execute("SELECT * FROM ai_task_runs WHERE request_id=?", (request_id,)).fetchone()
            if prior:
                conn.commit()
                if prior["fingerprint"] != fingerprint:
                    return _row_to_run(prior), "request_id_conflict"
                return _row_to_run(prior), "duplicate"
            placeholders = ",".join("?" * len(HELD))
            busy = conn.execute(
                f"SELECT * FROM ai_task_runs WHERE state IN ({placeholders}) LIMIT 1",
                tuple(HELD)).fetchone()
            if busy:
                conn.commit()
                return _row_to_run(busy), "busy"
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
    """Only called immediately before the real outbound generation begins."""
    with _lock:
        row = conn.execute("SELECT generation_calls,state FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone()
        if not row or row["generation_calls"] >= 1:
            raise ValueError("generation call already made for this task")
        if row["state"] != "CONNECTING":
            raise ValueError("generation must start from CONNECTING")
        conn.execute("UPDATE ai_task_runs SET generation_calls=1 WHERE task_id=?", (task_id,))
        conn.commit()


def request_cancel(conn: sqlite3.Connection, task_id: str, *, user: bool = True) -> TaskRun | None:
    """User requested cancellation. Slot stays held until transport is cancelled."""
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone()
            if not row or row["state"] in TERMINAL:
                conn.commit()
                return _row_to_run(row)
            current = row["state"]
            target = "CANCELLING" if current in ("PREPARING", "QUEUED", "CONNECTING", "GENERATING") else current
            note = "Người dùng yêu cầu hủy; chưa xác nhận gateway đã dừng." if user else "Hủy transport local."
            conn.execute(
                "UPDATE ai_task_runs SET state=?,cancellation_requested=1,risk_note=?,updated_at=? WHERE task_id=?",
                (target, note, time.time(), task_id))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return get_run(conn, task_id)


def mark_transport_cancelled(conn: sqlite3.Connection, task_id: str) -> TaskRun | None:
    """AFFtool transport cancelled; gateway outcome still unconfirmed."""
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone()
            if not row or row["state"] in TERMINAL:
                conn.commit()
                return _row_to_run(row)
            conn.execute("UPDATE ai_task_runs SET transport_cancelled=1,state='RECONCILING',"
                         "risk_note='Transport local đã hủy; gateway có thể đã tiêu thụ token.',updated_at=? "
                         "WHERE task_id=?", (time.time(), task_id))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return get_run(conn, task_id)


def finish(conn: sqlite3.Connection, task_id: str, *, result: dict | None = None,
           error_class: str = "", error: str = "", state: str = "COMPLETED",
           gateway_confirmed: bool = False, risk_note: str = "") -> TaskRun:
    """Persist state + result + error + finished_at in ONE transaction.

    A late provider callback cannot overwrite an already terminal result.
    """
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT state FROM ai_task_runs WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                raise ValueError("unknown task")
            current = row["state"]
            if current in TERMINAL:
                conn.commit()
                return get_run(conn, task_id)  # immutable terminal state
            if target_allowed(current, state):
                target = state
            elif state == "CANCELLED" and current in HELD:
                target = "CANCELLED"
            else:
                raise ValueError(f"illegal transition {current} -> {state}")
            now = time.time()
            confirmed = 1 if gateway_confirmed else 0
            conn.execute(
                "UPDATE ai_task_runs SET state=?,result=?,error_class=?,error=?,finished_at=?,"
                "updated_at=?,gateway_confirmed=?,risk_note=? WHERE task_id=?",
                (target, json.dumps(result or {}, ensure_ascii=False), error_class,
                 error[:500], now, now, confirmed, risk_note[:500], task_id))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return get_run(conn, task_id)


def target_allowed(current: str, target: str) -> bool:
    return target in ALLOWED.get(current, frozenset())


def reconcile_unknown(conn: sqlite3.Connection, task_id: str, *, error_class: str = "TIMEOUT",
                      error: str = "Không thể xác định kết quả gateway.") -> TaskRun:
    """Uncertain outcome: keep risk state, release slot, NEVER auto retry."""
    return finish(conn, task_id, state="UNKNOWN", error_class=error_class,
                  error=error, gateway_confirmed=False,
                  risk_note="Gateway outcome unknown; token có thể đã phát sinh. Không tự retry.")


def fingerprint_payload(**parts) -> str:
    return ai_task_key(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str))


def request_id_mismatch_message() -> str:
    return "Request ID đã dùng cho một yêu cầu khác. Không gửi lại request trùng."
