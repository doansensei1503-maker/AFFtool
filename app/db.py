"""SQLite access layer.

Uses a single schema file and thin helpers. Every product record carries
provenance fields (source, source_url, collected_at, data_status, confidence)
so mock and real data can never be silently mixed.
"""
import os
import sqlite3
import time

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")

# Additive migrations for databases created before a column existed.
# (table, column, declaration) - never drops or rewrites existing data.
MIGRATIONS = (
    ("commission_ledger", "commission_id", "TEXT"),
    ("commission_ledger", "order_id", "TEXT"),
    ("commission_ledger", "transaction_id", "TEXT"),
)


def connect(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _backup(path: str) -> str | None:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    dest = f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
    with open(path, "rb") as src, open(dest, "wb") as out:
        out.write(src.read())
    return dest


def init_db(path: str) -> None:
    """Create schema and apply additive migrations.

    A backup is taken before any migration on an existing database, and all
    statements are idempotent (CREATE IF NOT EXISTS / ADD COLUMN only).
    """
    backup = _backup(path) if os.path.exists(path) and os.path.getsize(path) > 0 else None
    conn = connect(path)
    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
            conn.executescript(fh.read())
        for table, column, decl in MIGRATIONS:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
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

