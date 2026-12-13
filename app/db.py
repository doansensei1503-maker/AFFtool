"""SQLite access layer.

Uses a single schema file and thin helpers. Every product record carries
provenance fields (source, source_url, collected_at, data_status, confidence)
so mock and real data can never be silently mixed.
"""
import os
import sqlite3
import sys
import time

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")

# Additive migrations for databases created before a column existed.
# (table, column, declaration) - never drops or rewrites existing data.
MIGRATIONS = (
    ("commission_ledger", "commission_id", "TEXT"),
    ("commission_ledger", "order_id", "TEXT"),
    ("commission_ledger", "transaction_id", "TEXT"),
    ("commission_ledger", "superseded_by", "TEXT"),
    ("commission_ledger", "campaign_id", "INTEGER"),
    ("commission_ledger", "account", "TEXT"),
    ("experiments", "campaign_id", "INTEGER"),
    ("cost_entries", "content_item_id", "INTEGER"),
    ("cost_entries", "incurred_at", "TEXT"),
    ("cost_entries", "currency", "TEXT NOT NULL DEFAULT 'VND'"),
    ("cost_entries", "source", "TEXT NOT NULL DEFAULT 'manual'"),
    ("cost_entries", "external_id", "TEXT"),
    ("cost_entries", "status", "TEXT NOT NULL DEFAULT 'confirmed'"),
    # Directive NextGen — AI observability (additive; existing rows keep data)
    ("ai_usage", "ts_utc", "TEXT"),
    ("ai_usage", "ts_local", "TEXT"),
    ("ai_usage", "task_id", "TEXT"),
    ("ai_usage", "conversation_id", "TEXT"),
    ("ai_usage", "module", "TEXT"),
    ("ai_usage", "protocol", "TEXT"),
    ("ai_usage", "request_id", "TEXT"),
    ("ai_usage", "payload_bytes", "INTEGER DEFAULT 0"),
    ("ai_usage", "max_tokens", "INTEGER DEFAULT 0"),
    ("ai_usage", "est_input_tokens", "INTEGER DEFAULT 0"),
    ("ai_usage", "cache_read_tokens", "INTEGER DEFAULT 0"),
    ("ai_usage", "cache_write_tokens", "INTEGER DEFAULT 0"),
    ("ai_usage", "stop_reason", "TEXT"),
    ("ai_usage", "status_code", "INTEGER"),
    ("ai_usage", "retry_count", "INTEGER DEFAULT 0"),
    ("ai_usage", "latency_ms", "INTEGER DEFAULT 0"),
    ("ai_usage", "provider_cost", "REAL DEFAULT -1"),
    ("ai_usage", "error_class", "TEXT"),
    ("ai_usage", "usage_mismatch", "INTEGER DEFAULT 0"),
    ("ai_conversations", "archived", "INTEGER NOT NULL DEFAULT 0"),
    ("ai_conversations", "pinned", "INTEGER NOT NULL DEFAULT 0"),
    ("ai_task_runs", "cancellation_requested", "INTEGER DEFAULT 0"),
    ("ai_task_runs", "transport_cancelled", "INTEGER DEFAULT 0"),
    ("ai_task_runs", "gateway_confirmed", "INTEGER DEFAULT 0"),
    ("ai_task_runs", "risk_note", "TEXT"),
    ("ai_task_runs", "reservation_id", "TEXT"),
    # D84ED49: compact evidence snapshot carried from Research to AI Workspace.
    ("ai_saved_results", "evidence_json", "TEXT"),
    ("ai_saved_results", "scope_json", "TEXT"),
)

# One-time DATA migrations (idempotent, run after the schema exists, always
# after a backup). Directive 014: the Muse cost bucket is retired - historical
# money is MOVED to content_production so the total cost never changes.
DATA_MIGRATIONS = (
    ("muse_cost_entries",
     "UPDATE cost_entries SET bucket='content_production' WHERE bucket='muse'"),
    ("muse_video_costs",
     "UPDATE content_performance SET cost_production=COALESCE(cost_production,0)+COALESCE(cost_muse,0), "
     "cost_muse=0 WHERE COALESCE(cost_muse,0)!=0"),
    # NextGen: flag implausible historical usage WITHOUT changing any numbers.
    ("ai-usage-mismatch-backfill",
     "UPDATE ai_usage SET usage_mismatch=1 WHERE COALESCE(output_tokens,0)>2400 "
     "OR COALESCE(input_tokens,0)>50000"),
)


def connect(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    # P1 Database Performance: wait for a writer instead of failing instantly,
    # and keep the WAL-style journal in memory (never fsync-heavy rollback).
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def data_version(conn: sqlite3.Connection, scope: str = "products") -> int:
    """Current data version for a scope (bumped by triggers on write).

    Cache keys use this value: any product INSERT/UPDATE/DELETE invalidates
    every cached score for that scope in the same transaction.
    """
    try:
        row = conn.execute("SELECT version FROM data_versions WHERE scope=?",
                           (scope,)).fetchone()
        return int(row["version"]) if row else 0
    except sqlite3.OperationalError:
        return 0


# Columns compared against period windows. Directive 017: one timestamp format
# (UTC ISO with offset), otherwise string range comparisons silently mislead.
TS_COLUMNS = (
    ("commission_ledger", "recorded_at", "id"),
    ("cost_entries", "incurred_at", "id"),
    ("cost_entries", "recorded_at", "id"),
    ("content_performance", "recorded_at", "id"),
    ("work_sessions", "started_at", "id"),
    ("work_sessions", "ended_at", "id"),
    ("product_history", "recorded_at", "id"),
    ("reviews", "collected_at", "id"),
    ("viral_references", "collected_at", "id"),
)
# NOT id: these are primary keys, never dates.
TS_COLUMNS = tuple((t, c, pk) for (t, c, pk) in TS_COLUMNS if c != "id")


def normalize_timestamps(conn: sqlite3.Connection) -> int:
    """Rewrite naive/legacy timestamps as UTC ISO with offset. Idempotent.

    Legacy naive values are treated as UTC (the app always wrote UTC).
    Returns the number of values rewritten.
    """
    from app.timeutil import iso, parse_ts
    changed = 0
    for table, col, pk in TS_COLUMNS:
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            continue
        for row in conn.execute(f"SELECT {pk} AS pk, {col} AS v FROM {table} "
                                f"WHERE {col} IS NOT NULL AND {col} != ''").fetchall():
            raw = row["v"]
            dt = parse_ts(raw)
            if not dt:
                continue
            new = iso(dt)
            if new != raw:
                conn.execute(f"UPDATE {table} SET {col}=? WHERE {pk}=?", (new, row["pk"]))
                changed += 1
    return changed


def _backup(path: str) -> str | None:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    dest = f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
    with open(path, "rb") as src, open(dest, "wb") as out:
        out.write(src.read())
    return dest


def _backfill_video_cost_events(conn: sqlite3.Connection) -> int:
    """Create cost_entries rows for video costs entered before this rule.

    For each content item we take the FIRST snapshot that had a positive
    cost_gemini / cost_production and record that amount as one event at that
    snapshot's timestamp. Idempotent: keyed by source='video' + content id.
    """
    created = 0
    try:
        items = conn.execute("SELECT id, product_id, campaign_id FROM content_items").fetchall()
    except sqlite3.OperationalError:
        return 0
    for it in items:
        for bucket, col in (("gemini", "cost_gemini"), ("content_production", "cost_production")):
            marker = f"video-cost:{bucket}:{it['id']}"
            if conn.execute("SELECT value FROM settings WHERE key=?", (marker,)).fetchone():
                continue
            row = conn.execute(
                f"SELECT {col} AS v, recorded_at FROM content_performance "
                f"WHERE content_item_id=? AND COALESCE({col},0) > 0 ORDER BY id LIMIT 1",
                (it["id"],)).fetchone()
            if not row:
                continue
            conn.execute(
                """INSERT INTO cost_entries (product_id, campaign_id, content_item_id, bucket,
                     amount, recorded_at, incurred_at, currency, source, external_id, status, note)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (it["product_id"], it["campaign_id"], it["id"], bucket, float(row["v"]),
                 row["recorded_at"], row["recorded_at"], "VND", "video", marker, "confirmed",
                 "chi phí video nhập trước Directive 017 (giữ nguyên thời điểm phát sinh)"))
            conn.execute("INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?,?,?)",
                         (marker, "done", time.strftime("%Y-%m-%dT%H:%M:%S")))
            created += 1
    return created


def schema_text() -> str:
    """Load the schema from source, or from the frozen bundle's top-level data."""
    if os.path.isfile(SCHEMA_PATH):
        with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
            return fh.read()
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        # PyInstaller places the whole app/ folder under afftool_data/.
        for candidate in ("afftool_schema.sql",
                          os.path.join("afftool_data", "schema.sql")):
            p = os.path.join(bundled, candidate)
            if os.path.isfile(p):
                with open(p, "r", encoding="utf-8") as fh:
                    return fh.read()
        raise FileNotFoundError(SCHEMA_PATH)


def init_db(path: str) -> None:
    """Create schema and apply additive migrations.

    A backup is taken before any migration on an existing database, and all
    statements are idempotent (CREATE IF NOT EXISTS / ADD COLUMN only).
    """
    backup = _backup(path) if os.path.exists(path) and os.path.getsize(path) > 0 else None
    conn = connect(path)
    try:
        conn.executescript(schema_text())
        for table, column, decl in MIGRATIONS:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
        for name, sql in DATA_MIGRATIONS:
            marker = f"data-migration:{name}"
            done = conn.execute("SELECT value FROM settings WHERE key=?", (marker,)).fetchone()
            if done:
                continue
            conn.execute(sql)
            conn.execute("INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?,?,?)",
                         (marker, "done", time.strftime("%Y-%m-%dT%H:%M:%S")))
        # Directive 017: one timestamp format (UTC ISO with offset).
        normalize_timestamps(conn)
        # Directive 017: video costs become ONE cost event per content item,
        # captured the first time the number is entered - snapshots afterwards
        # are measurements only, so costs never drift into another month.
        _backfill_video_cost_events(conn)
        # Index on the identity column (NOT unique: the ledger is append-only
        # history and one commission may have several state rows).
        conn.execute("CREATE INDEX IF NOT EXISTS idx_commission_identity "
                     "ON commission_ledger(commission_id)")
        conn.commit()
    finally:
        conn.close()
    return backup


def query(conn: sqlite3.Connection, sql: str, params=()):
    cur = conn.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def execute(conn: sqlite3.Connection, sql: str, params=()):
    cur = conn.execute(sql, params)
    conn.commit()
    return cur.lastrowid

