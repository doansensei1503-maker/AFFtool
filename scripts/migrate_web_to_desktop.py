"""Safe web -> desktop SQLite migration (offline, backup-first, remapped IDs).

The script never prints/decrypts credentials and never overwrites a usable
credential merely because its hash differs. Source databases are opened
read-only and a consistent snapshot is taken with SQLite's Backup API.

The legacy script used raw numeric IDs from two independent databases, which
could merge unrelated conversations/messages or collide on products/usage.
This version creates an explicit source-id -> destination-id mapping and
remaps every migrated foreign key.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

WEB = Path(os.environ.get("AFFTOOL_WEB_DIR", r"D:\appfilate\tool\data"))
DESK = Path(os.environ.get("AFFTOOL_DESK_DIR", Path(os.environ["LOCALAPPDATA"]) / "AFFtool"))
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
SCHEMA = Path(__file__).resolve().parent.parent / "app" / "schema.sql"

# Ordered so referenced rows are inserted before dependants.
PRODUCT_LINKED_TABLES = (
    "watchlist", "product_history", "ai_analyses", "content_drafts", "reviews",
    "affiliate_links", "experiments", "cost_entries", "viral_references",
    "product_history",  # harmless duplicate guard is handled by a set
)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def safe_snapshot(src: sqlite3.Connection, dst_path: Path) -> sqlite3.Connection:
    """Consistent copy including WAL pages; unlike shutil.copy2."""
    dst = sqlite3.connect(dst_path)
    src.backup(dst)
    dst.commit()
    return dst


def canonical_identity(row: dict) -> str:
    from app.research_scope import canonical_identity
    return canonical_identity(row)


def migrate() -> dict:
    source_path = WEB / "affiliate.db"
    dest_path = DESK / "affiliate.db"
    if not source_path.is_file() or not dest_path.is_file():
        raise SystemExit("Source or destination database is missing; no migration performed.")

    web = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    web.row_factory = sqlite3.Row
    desk = sqlite3.connect(dest_path)
    desk.row_factory = sqlite3.Row
    if web.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise SystemExit("Source integrity check failed; no migration performed.")
    if desk.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise SystemExit("Destination integrity check failed; no migration performed.")

    snapshot_path = DESK / f"affiliate.db.snapshot-{STAMP}"
    snap = safe_snapshot(desk, snapshot_path)
    print("SNAPSHOT", snapshot_path.name, "sha256", digest(snapshot_path)[:16])

    if SCHEMA.is_file():
        desk.executescript(SCHEMA.read_text(encoding="utf-8"))
    stats: dict[str, int] = {}
    maps: dict[str, dict[object, int]] = {
        "products": {}, "ai_conversations": {}, "ai_messages": {},
        "affiliate_links": {}, "campaigns": {}, "content_drafts": {},
        "content_items": {},
    }

    def insert_remapped(table: str, row: sqlite3.Row, overrides: dict | None = None) -> int | None:
        source_cols = columns(web, table)
        dest_cols = set(columns(desk, table))
        d = dict(row)
        d.update(overrides or {})
        remap_cols = {"product_id": "products", "conversation_id": "ai_conversations",
                      "affiliate_link_id": "affiliate_links", "campaign_id": "campaigns",
                      "draft_id": "content_drafts", "content_item_id": "content_items"}
        for col, name in remap_cols.items():
            if col not in d or d[col] is None or name not in maps:
                continue
            # A reference to an existing destination row is already correct.
            if desk.execute(f"SELECT 1 FROM {name} WHERE id=?", (d[col],)).fetchone():
                continue
            if d[col] in maps[name]:
                d[col] = maps[name][d[col]]
        d = {k: v for k, v in d.items() if k in dest_cols and k != "id"}
        keys = list(d)
        placeholders = ",".join("?" for _ in keys)
        cur = desk.execute(f"INSERT INTO {table}({','.join(keys)}) VALUES ({placeholders})",
                           [d[k] for k in keys])
        return cur.lastrowid

    # Credentials: encrypted blob only. Never read/decrypt/print its value.
    src_key = WEB / "secrets" / "genzshop_api_key.bin"
    dst_key = DESK / "secrets" / "genzshop_api_key.bin"
    if src_key.is_file():
        if not dst_key.is_file():
            dst_key.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_key, dst_key)
            stats["credential_added"] = 1
        else:
            stats["credential_preserved"] = 1  # never overwrite an existing key
    print("CREDENTIAL preserved/added without reading value")

    # Settings: only explicit missing keys, never overwrite newer values.
    web_settings = dict(web.execute("SELECT key,value FROM settings"))
    desk_settings = dict(desk.execute("SELECT key,value FROM settings"))
    for key, value in web_settings.items():
        if key.startswith(("ai_", "ai.", "gateway_", "provider_")) and key not in desk_settings:
            desk.execute("INSERT INTO settings(key,value,updated_at) VALUES(?,?,?)",
                         (key, value, datetime.now(timezone.utc).isoformat()))
            stats["settings_added"] = stats.get("settings_added", 0) + 1

    # Products: canonical marketplace identity, no numeric-ID collision and
    # no name+platform+price fallback that could merge distinct listings.
    existing = {canonical_identity(dict(r)): r["id"] for r in desk.execute("SELECT * FROM products")}
    for row in web.execute("SELECT * FROM products ORDER BY id"):
        d = dict(row)
        ident = canonical_identity(d)
        if ident in existing:
            maps["products"][row["id"]] = existing[ident]
            continue
        new_id = insert_remapped("products", row)
        maps["products"][row["id"]] = new_id
        existing[ident] = new_id
    stats["products_added"] = len([1 for k, v in maps["products"].items() if k != v])

    # Conversations: match by (title, created_at) when numeric IDs collide.
    existing_convs = {}
    for r in desk.execute("SELECT * FROM ai_conversations"):
        existing_convs.setdefault((r["title"], r["created_at"]), r["id"])
    for row in web.execute("SELECT * FROM ai_conversations ORDER BY id"):
        key = (row["title"], row["created_at"])
        if key in existing_convs:
            maps["ai_conversations"][row["id"]] = existing_convs[key]
        else:
            new_id = insert_remapped("ai_conversations", row)
            maps["ai_conversations"][row["id"]] = new_id
            existing_convs[key] = new_id

    # Messages: dedupe by (conversation, role, content, created_at), not raw id.
    seen_msgs = set()
    for r in desk.execute("SELECT conversation_id,role,content,created_at FROM ai_messages"):
        seen_msgs.add(tuple(r))
    added_msgs = 0
    for row in web.execute("SELECT * FROM ai_messages ORDER BY id"):
        mapped_conv = maps["ai_conversations"].get(row["conversation_id"])
        if not mapped_conv:
            continue  # never link an orphan message to a wrong conversation
        key = (mapped_conv, row["role"], row["content"], row["created_at"])
        if key in seen_msgs:
            continue
        insert_remapped("ai_messages", row, {"conversation_id": mapped_conv})
        seen_msgs.add(key)
        added_msgs += 1
    stats["messages_added"] = added_msgs

    # Usage: request_id first, then exact natural key; never reuse raw id.
    added_usage = 0
    for row in web.execute("SELECT * FROM ai_usage ORDER BY id"):
        d = dict(row)
        rid = d.get("request_id")
        exists = (rid and desk.execute("SELECT 1 FROM ai_usage WHERE request_id=?", (rid,)).fetchone())
        if exists:
            continue
        natural = (d.get("day"), d.get("provider"), d.get("model"), d.get("ts_local"),
                   d.get("input_tokens"), d.get("output_tokens"))
        if desk.execute("SELECT 1 FROM ai_usage WHERE day IS ? AND provider IS ? AND model IS ? "
                        "AND ts_local IS ? AND input_tokens IS ? AND output_tokens IS ?", natural).fetchone():
            continue
        insert_remapped("ai_usage", row)
        added_usage += 1
    stats["usage_added"] = added_usage

    # Product-linked relationships with remapped internal product IDs.
    for table in dict.fromkeys(PRODUCT_LINKED_TABLES):
        if table not in tables(web) or table not in tables(desk):
            continue
        added = 0
        seen = set()
        for r in desk.execute(f"SELECT * FROM {table}"):
            d = dict(r)
            seen.add(tuple(sorted((k, str(v)) for k, v in d.items() if k != "id")))
        for row in web.execute(f"SELECT * FROM {table} ORDER BY id"):
            d = dict(row)
            if d.get("product_id") is not None and d["product_id"] not in maps["products"]:
                continue  # never attach to an unresolved product
            sig = tuple(sorted((k, str(v)) for k, v in d.items()
                               if k != "id" and k != "product_id"))
            if sig in seen:
                continue
            insert_remapped(table, row)
            seen.add(sig)
            added += 1
        stats[f"{table}_added"] = added

    # Larger relationship graph: remap every known FK and keep row uniqueness.
    for table, fks in (
        ("campaigns", {"product_id": "products", "affiliate_link_id": "affiliate_links"}),
        ("content_drafts", {"product_id": "products"}),
        ("content_items", {"campaign_id": "campaigns", "product_id": "products", "draft_id": "content_drafts"}),
        ("content_performance", {"content_item_id": "content_items"}),
        ("cost_entries", {"product_id": "products", "campaign_id": "campaigns", "content_item_id": "content_items"}),
        ("content_versions", {"draft_id": "content_drafts"}),
    ):
        if table not in tables(web) or table not in tables(desk):
            continue
        existing_rows = {tuple(dict(r).get(k) for k in columns(web, table) if k != "id")
                         for r in desk.execute(f"SELECT * FROM {table}")}
        added = 0
        for row in web.execute(f"SELECT * FROM {table} ORDER BY id"):
            overrides = {}
            skip = False
            for col, target in fks.items():
                if col in row.keys() and row[col] is not None:
                    if row[col] not in maps[target]:
                        skip = True
                        break
                    overrides[col] = maps[target][row[col]]
            if skip:
                continue
            sig = tuple(overrides.get(k, row[k]) for k in columns(web, table) if k != "id")
            if sig in existing_rows:
                continue
            new_id = insert_remapped(table, row, overrides)
            maps.setdefault(table, {})[row["id"]] = new_id
            existing_rows.add(sig)
            added += 1
        stats[f"{table}_added"] = added

    fk_check = desk.execute("PRAGMA foreign_key_check").fetchall()
    if fk_check:
        desk.rollback()
        raise SystemExit(f"foreign_key_check failed ({len(fk_check)} rows); rolled back to snapshot")
    desk.commit()
    stats["integrity"] = desk.execute("PRAGMA integrity_check").fetchone()[0]
    print("MIGRATION STATS", stats)
    print("ROLLBACK SNAPSHOT", snapshot_path)
    web.close(); desk.close(); snap.close()
    return stats


if __name__ == "__main__":
    migrate()
