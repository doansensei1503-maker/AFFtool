"""SQLite access layer.

Uses a single schema file and thin helpers. Every product record carries
provenance fields (source, source_url, collected_at, data_status, confidence)
so mock and real data can never be silently mixed.
"""
import os
import sqlite3

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def connect(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path: str) -> None:
    conn = connect(path)
    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
            conn.executescript(fh.read())
        conn.commit()
    finally:
        conn.close()


def query(conn: sqlite3.Connection, sql: str, params=()):
    cur = conn.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def execute(conn: sqlite3.Connection, sql: str, params=()):
    cur = conn.execute(sql, params)
    conn.commit()
    return cur.lastrowid
