"""P0 migration-integrity tests for scripts/migrate_web_to_desktop.py.

Every test uses throw-away fixture databases copied from app/schema.sql; the
real user databases are never touched. Covers colliding numeric ids, active
WAL content, canonical product identity, foreign-key remapping, idempotent
rerun, rollback and credential handling.
"""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "app" / "schema.sql"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "migrate_web_to_desktop", ROOT / "scripts" / "migrate_web_to_desktop.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = _load_module()


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

def make_db(path: Path, rows: dict[str, list[tuple]]) -> sqlite3.Connection:
    """Create a schema-complete SQLite db and insert (columns, values) rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute("pragma journal_mode = wal")
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    for table, entries in rows.items():
        for cols, values in entries:
            conn.execute(
                f'insert into "{table}" ({",".join(cols)}) values ({",".join("?" for _ in values)})',
                values)
    conn.commit()
    return conn


def dirs(tmp_path: Path):
    source = tmp_path / "web"
    destination = tmp_path / "desktop"
    source.mkdir()
    destination.mkdir()
    return source, destination


def row(conn: sqlite3.Connection, sql: str, params=()):
    return conn.execute(sql, params).fetchone()


def count(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f'select count(*) from "{table}"').fetchone()[0]


def prepopulate_destination(path: Path) -> None:
    conn = make_db(path, {})
    conn.close()


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

def test_colliding_conversation_ids_are_remapped_not_deduped(tmp_path):
    source, destination = dirs(tmp_path)
    prepopulate_destination(destination / "affiliate.db")
    src = make_db(source / "affiliate.db", {
        "ai_conversations": [
            (["id", "title", "created_at", "updated_at"], (1, "Source thread", "2026-01-01", "2026-01-01")),
        ],
        "ai_messages": [
            (["id", "conversation_id", "role", "content", "created_at"],
             (1, 1, "user", "source message", "2026-01-01")),
        ],
    })
    dst = sqlite3.connect(destination / "affiliate.db")
    dst.execute("insert into ai_conversations(id,title,created_at) values(1,'Desktop thread','2026-02-02')")
    dst.execute("insert into ai_messages(id,conversation_id,role,content) values(1,1,'user','desktop message')")
    dst.commit()

    migration.migrate(source, destination, apply=True)

    assert count(dst, "ai_conversations") == 2
    assert count(dst, "ai_messages") == 2
    source_conv = row(dst, "select id from ai_conversations where title='Source thread'")[0]
    desktop_conv = row(dst, "select id from ai_conversations where title='Desktop thread'")[0]
    assert source_conv != desktop_conv
    assert row(dst, "select conversation_id from ai_messages where content='source message'")[0] == source_conv
    assert row(dst, "select conversation_id from ai_messages where content='desktop message'")[0] == desktop_conv
    assert dst.execute("pragma foreign_key_check").fetchall() == []
    src.close()
    dst.close()


def test_product_identity_does_not_merge_name_platform_price(tmp_path):
    source, destination = dirs(tmp_path)
    prepopulate_destination(destination / "affiliate.db")
    src = make_db(source / "affiliate.db", {
        "products": [
            (["id", "product_id", "name", "platform", "price", "source", "collected_at", "last_updated"],
             (1, "SRC-1", "Same name", "shopee", 10.0, "manual", "2026-01-01", "2026-01-01")),
        ],
        "watchlist": [
            (["id", "product_id", "added_at"], (1, 1, "2026-01-01")),
        ],
    })
    dst = sqlite3.connect(destination / "affiliate.db")
    dst.execute("insert into products(id,product_id,name,platform,price,source,collected_at,last_updated) "
                "values(1,'DST-1','Same name','shopee',10.0,'manual','2026-02-02','2026-02-02')")
    dst.execute("insert into watchlist(id,product_id,added_at) values(1,1,'2026-02-02')")
    dst.commit()

    migration.migrate(source, destination, apply=True)

    assert count(dst, "products") == 2, "different product ids must not merge on name+platform+price"
    new_id = row(dst, "select id from products where product_id='SRC-1'")[0]
    assert new_id != 1
    assert count(dst, "watchlist") == 2
    assert row(dst, "select product_id from watchlist where added_at='2026-01-01'")[0] == new_id
    src.close()
    dst.close()


def test_usage_rows_with_colliding_ids_are_kept(tmp_path):
    source, destination = dirs(tmp_path)
    prepopulate_destination(destination / "affiliate.db")
    src = make_db(source / "affiliate.db", {
        "ai_usage": [
            (["id", "day", "provider", "model", "input_tokens", "output_tokens"],
             (1, "2026-01-01", "p", "m-src", 3, 4)),
        ],
    })
    dst = sqlite3.connect(destination / "affiliate.db")
    dst.execute("insert into ai_usage(id,day,provider,model,input_tokens,output_tokens) "
                "values(1,'2026-02-02','p','m-dst',7,8)")
    dst.commit()

    migration.migrate(source, destination, apply=True)

    assert count(dst, "ai_usage") == 2
    assert row(dst, "select count(*) from ai_usage where id=1")[0] == 1
    assert row(dst, "select input_tokens from ai_usage where model='m-src'")[0] == 3
    assert row(dst, "select input_tokens from ai_usage where model='m-dst'")[0] == 7
    src.close()
    dst.close()


def test_active_wal_is_included_in_snapshot(tmp_path):
    source, destination = dirs(tmp_path)
    prepopulate_destination(destination / "affiliate.db")
    # Keep the writer connection open so the -wal file is not checkpointed away.
    src = make_db(source / "affiliate.db", {
        "ai_conversations": [
            (["id", "title", "created_at"], (1, "WAL thread", "2026-01-01")),
        ],
    })
    wal = source / "affiliate.db-wal"
    assert wal.exists() and wal.stat().st_size > 0, "fixture must have uncheckpointed WAL content"

    migration.migrate(source, destination, apply=True)

    dst = sqlite3.connect(destination / "affiliate.db")
    assert row(dst, "select count(*) from ai_conversations where title='WAL thread'")[0] == 1
    src.close()
    dst.close()


def test_rerun_is_refused_then_idempotent_with_force(tmp_path):
    source, destination = dirs(tmp_path)
    prepopulate_destination(destination / "affiliate.db")
    src = make_db(source / "affiliate.db", {
        "ai_conversations": [
            (["id", "title", "created_at"], (1, "Thread", "2026-01-01")),
        ],
    })
    migration.migrate(source, destination, apply=True)
    dst = sqlite3.connect(destination / "affiliate.db")
    before = count(dst, "ai_conversations")

    with pytest.raises(migration.MigrationRefused):
        migration.migrate(source, destination, apply=True)
    assert count(dst, "ai_conversations") == before

    result = migration.migrate(source, destination, apply=True, force=True)
    assert result["tables"]["ai_conversations"]["inserted"] == 0
    assert result["tables"]["ai_conversations"]["deduped"] == 1
    assert count(dst, "ai_conversations") == before
    assert dst.execute("pragma foreign_key_check").fetchall() == []
    src.close()
    dst.close()


def test_failure_rolls_back_destination_atomically(tmp_path, monkeypatch):
    source, destination = dirs(tmp_path)
    prepopulate_destination(destination / "affiliate.db")
    src = make_db(source / "affiliate.db", {
        "ai_conversations": [
            (["id", "title", "created_at"], (1, "New thread", "2026-01-01")),
        ],
    })
    dst = sqlite3.connect(destination / "affiliate.db")
    dst.execute("insert into ai_conversations(id,title,created_at) values(1,'Existing','2026-02-02')")
    dst.commit()
    before = dst.execute("select id,title from ai_conversations order by id").fetchall()

    def boom(*args, **kwargs):
        raise RuntimeError("simulated credential failure")

    monkeypatch.setattr(migration, "_copy_credential", boom)
    with pytest.raises(RuntimeError):
        migration.migrate(source, destination, apply=True)

    assert dst.execute("select id,title from ai_conversations order by id").fetchall() == before
    assert dst.execute("select count(*) from settings where key=?", (migration.MARKER_KEY,)).fetchone()[0] == 0
    src.close()
    dst.close()


def test_newer_credential_is_never_overwritten(tmp_path):
    source, destination = dirs(tmp_path)
    prepopulate_destination(destination / "affiliate.db")
    src = make_db(source / "affiliate.db", {})
    src_secret = source / "secrets" / migration.CREDENTIAL_NAME
    dst_secret = destination / "secrets" / migration.CREDENTIAL_NAME
    src_secret.parent.mkdir(parents=True)
    dst_secret.parent.mkdir(parents=True)
    src_secret.write_bytes(b"older-credential-bytes")
    dst_secret.write_bytes(b"newer-credential-bytes")
    old = time.time() - 3600
    os.utime(src_secret, (old, old))
    os.utime(dst_secret, (time.time(), time.time()))

    result = migration.migrate(source, destination, apply=True)

    assert result["credential"] == "keep-destination"
    assert dst_secret.read_bytes() == b"newer-credential-bytes"
    assert not list((destination / "secrets").glob("*.bak-*"))
    src.close()


def test_text_primary_key_tables_are_migrated(tmp_path):
    """Settings, saved results and AI ledgers must survive web->desktop migration."""
    source, destination = dirs(tmp_path)
    prepopulate_destination(destination / "affiliate.db")
    src = make_db(source / "affiliate.db", {
        "settings": [
            (["key", "value", "updated_at"], ("ai_base_url", "https://1gw.gwai.cloud", "2026-01-01")),
        ],
        "ai_saved_results": [
            (["result_id", "title", "content", "data_version", "created_at"],
             ("r-1", "Báo cáo", "nội dung", "v1", "2026-01-01")),
        ],
        "ai_request_ledger": [
            (["key", "response", "created_at"], ("idem-1", "{}", "2026-01-01")),
        ],
        "data_versions": [
            (["scope", "version", "updated_at"], ("campaigns", 4, "2026-01-01")),
        ],
    })
    src.close()

    result = migration.migrate(source, destination, apply=True)
    assert result["tables"]["settings"]["inserted"] == 1
    dst = sqlite3.connect(destination / "affiliate.db")
    assert row(dst, "select value from settings where key='ai_base_url'")[0] == "https://1gw.gwai.cloud"
    assert count(dst, "ai_saved_results") == 1
    assert count(dst, "ai_request_ledger") == 1
    assert row(dst, "select version from data_versions where scope='campaigns'")[0] == 4
    assert row(dst, "select count(*) from settings where key like 'afftool_migrated%'")[0] >= 1
    dst.close()
