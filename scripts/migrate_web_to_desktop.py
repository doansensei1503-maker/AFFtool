"""Safe web -> desktop SQLite migration (offline, backup-first, remapped IDs).

Consistent snapshots via SQLite Backup API (including WAL), canonical product
identity, explicit source-id -> destination-id maps, FK verification,
transactional rollback, and no credential reads/prints.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "app" / "schema.sql"
DB_NAME = "affiliate.db"
CREDENTIAL_NAME = "genzshop_api_key.bin"
MARKER_KEY = "afftool_migrated_web_to_desktop"

class MigrationError(RuntimeError):
    pass

class MigrationRefused(MigrationError):
    pass


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def table_names(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]


def primary_key(conn: sqlite3.Connection, table: str):
    info = list(conn.execute(f'PRAGMA table_info("{table}")'))
    pk = [r[1] for r in info if r[5]]
    return (pk[0], info) if len(pk) == 1 else (None, info)


def foreign_keys(conn: sqlite3.Connection, table: str):
    out = []
    for r in conn.execute(f'PRAGMA foreign_key_list("{table}")'):
        out.append((r[3], r[2]))
    return out


def table_order(conn: sqlite3.Connection, tables: set[str]) -> list[str]:
    pending = set(tables)
    ordered = []
    while pending:
        progressed = False
        for table in sorted(pending):
            deps = {target for col, target in foreign_keys(conn, table)
                    if target in pending and target != table}
            if not deps:
                ordered.append(table)
                pending.remove(table)
                progressed = True
        if not progressed:
            ordered.extend(sorted(pending))
            break
    return ordered


def backup(src: sqlite3.Connection, dest_path: Path) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dst = sqlite3.connect(str(dest_path))
    try:
        src.backup(dst)
        dst.commit()
    finally:
        dst.close()


def canonical_identity(row: dict) -> str:
    pid = str(row.get("product_id") or "").strip()
    platform = str(row.get("platform") or "unknown").strip().lower()
    url = str(row.get("source_url") or row.get("product_url") or "").strip().lower()
    if pid:
        return f"listing:{platform}:{pid}"
    if url:
        return f"url:{url}"
    # No name+platform+price fallback: use a full natural fingerprint.
    cols = ("name", "platform", "price", "source", "collected_at", "shop_id")
    return "natural:" + "|".join(str(row.get(c) if row.get(c) is not None else "") for c in cols)


def _copy_credential(src_path: Path, dst_path: Path) -> str:
    if not src_path.is_file():
        return "absent"
    if not dst_path.is_file():
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dst_path)
        return "copied"
    # Destination credential wins; never read/decrypt/compare its bytes.
    if dst_path.stat().st_mtime >= src_path.stat().st_mtime:
        return "keep-destination"
    backup_path = dst_path.with_name(dst_path.name + ".bak-" + str(int(time.time())))
    shutil.copy2(dst_path, backup_path)
    shutil.copy2(src_path, dst_path)
    return "replaced-older-destination"


def _ensure_destination(path: Path) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def _checkpoint(path: Path) -> None:
    conn = connect(path)
    try:
        busy, _, _ = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if busy:
            raise MigrationError("destination database is in use; close AFFtool before migrating")
    finally:
        conn.close()


def _migrate_records(src: sqlite3.Connection, dest: sqlite3.Connection, *,
                     allow_orphans: bool) -> dict:
    common = set(table_names(src)) & set(table_names(dest))
    common -= {"sqlite_sequence"}
    order = table_order(dest, common)
    maps: dict[str, dict[object, object]] = {}
    result = {"tables": {}}

    for table in order:
        pk, info = primary_key(src, table)
        pk_types = {r[1]: str(r[2] or "").upper() for r in info}
        # Only INTEGER PRIMARY KEY columns are rowid aliases that SQLite fills
        # in automatically. A single TEXT/BLOB primary key (settings.key,
        # ai_saved_results.result_id, ai_request_ledger.key, ...) must be copied
        # explicitly or every row lands with a NULL key.
        auto_pk = pk is not None and pk_types.get(pk) == "INTEGER"
        if pk is None or not auto_pk:
            # Tables with a TEXT/composite primary key (settings, AI ledgers,
            # saved results, reservations, task keys) are still user data.
            # Copy them row-by-row with their original key instead of silently
            # dropping the entire table. Tables without any PK cannot be safely
            # re-imported and remain skipped.
            key_cols = [pk] if pk else [r[1] for r in info if r[5]]
            if not key_cols:
                result["tables"][table] = {"inserted": 0, "deduped": 0,
                                           "remapped": 0, "skipped": 1,
                                           "text_key": False}
                continue
            src_cols_all = [r[1] for r in info]
            dest_cols_all = {r[1] for r in dest.execute(f'PRAGMA table_info("{table}")')}
            # Use explicit column names on BOTH sides: table_info order may
            # differ between an older source DB and the current schema.
            cols = [c for c in src_cols_all if c in dest_cols_all]
            select_cols = key_cols + [c for c in cols if c not in key_cols]
            quoted = lambda c: chr(34) + c + chr(34)
            placeholders = ",".join("?" for _ in select_cols)
            inserted = deduped = 0
            for row in src.execute(f'SELECT {",".join(quoted(c) for c in select_cols)} FROM "{table}"'):
                values = [row[c] for c in select_cols]
                before = dest.total_changes
                dest.execute(
                    f'INSERT OR IGNORE INTO "{table}" ({",".join(quoted(c) for c in select_cols)}) '
                    f'VALUES ({placeholders})', values)
                if dest.total_changes > before:
                    inserted += 1
                else:
                    deduped += 1
                if len(key_cols) == 1:
                    maps.setdefault(table, {})[values[0]] = values[0]
            result["tables"][table] = {"inserted": inserted, "deduped": deduped,
                                       "remapped": 0, "skipped": 0, "text_key": True}
            continue
        dest_cols = {r[1] for r in dest.execute(f'PRAGMA table_info("{table}")')}
        src_cols = [r[1] for r in info]
        fks = foreign_keys(dest, table)
        existing = [dict(r) for r in dest.execute(f'SELECT * FROM "{table}"')]
        identity_cache: dict[object, object] = {}
        for row in existing:
            if table == "products":
                identity_cache[canonical_identity(row)] = row[pk]
            else:
                natural = tuple(sorted((k, str(v)) for k, v in row.items()
                                       if k not in (pk, "updated_at", "last_updated", "added_at")))
                identity_cache[natural] = row[pk]

        inserted = deduped = remapped = skipped = 0
        for row in src.execute(f'SELECT * FROM "{table}" ORDER BY "{pk}"'):
            d = dict(row)
            source_pk = d[pk]
            overrides: dict[str, object] = {}
            skip = False
            for col, target in fks:
                if col not in d or d[col] is None:
                    continue
                if d[col] in maps.get(target, {}):
                    new_value = maps[target][d[col]]
                    if new_value != d[col]:
                        overrides[col] = new_value
                        remapped += 1
                elif target in maps:
                    if not allow_orphans:
                        skip = True
                        break
                    overrides[col] = None
            if skip:
                skipped += 1
                continue
            d.update(overrides)
            if table == "products":
                ident = canonical_identity(d)
                if ident in identity_cache:
                    maps.setdefault(table, {})[source_pk] = identity_cache[ident]
                    deduped += 1
                    continue
            else:
                # Conversations/usage with colliding integer IDs are distinct
                # rows; dedupe by complete natural content, not by source ID.
                natural = tuple(sorted((k, str(v)) for k, v in d.items()
                                       if k not in (pk, "updated_at", "last_updated", "added_at")))
                if natural in identity_cache:
                    maps.setdefault(table, {})[source_pk] = identity_cache[natural]
                    deduped += 1
                    continue
            cols = [c for c in src_cols if c in dest_cols and c != pk]
            values = [d[c] for c in cols]
            cur = dest.execute(
                f'INSERT INTO "{table}" ({",".join(chr(34)+c+chr(34) for c in cols)}) '
                f'VALUES ({",".join("?" for _ in cols)})', values)
            maps.setdefault(table, {})[source_pk] = cur.lastrowid
            if table == "products":
                identity_cache[canonical_identity(dict(d, id=cur.lastrowid))] = cur.lastrowid
            else:
                natural = tuple(sorted((k, str(v)) for k, v in d.items()
                                       if k not in (pk, "updated_at", "last_updated", "added_at")))
                identity_cache[natural] = cur.lastrowid
            identity_cache[cur.lastrowid] = cur.lastrowid
            inserted += 1
        result["tables"][table] = {
            "inserted": inserted, "deduped": deduped,
            "remapped": remapped, "skipped": skipped,
        }
    fk_violations = [tuple(r) for r in dest.execute("PRAGMA foreign_key_check")]
    if fk_violations:
        raise MigrationError(f"foreign_key_check failed: {fk_violations[:3]}")
    return result


def migrate(source: Path, destination: Path, *, apply: bool = False,
            force: bool = False, allow_orphans: bool = False) -> dict:
    source, destination = Path(source), Path(destination)
    source_db = source / DB_NAME
    dest_db = destination / DB_NAME
    if not source_db.is_file():
        raise MigrationError(f"missing source database: {source_db}")
    _ensure_destination(dest_db)

    src = connect(source_db)
    marker = dest_db.exists() and connect(dest_db).execute("SELECT value FROM settings WHERE key=?", (MARKER_KEY,)).fetchone()
    if marker and not force:
        src.close()
        raise MigrationRefused("already migrated to desktop")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    work = Path(tempfile.mkdtemp(prefix="afftool-migrate-"))
    staged = work / "dest.db"
    snapshot = destination / f"{DB_NAME}.snapshot-{stamp}"
    try:
        if dest_db.exists():
            backup(connect(dest_db), staged)
        else:
            shutil.copy2(SCHEMA_FILE, work / "schema.sql")
            staged_conn = connect(staged)
            staged_conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
            staged_conn.commit()
            staged_conn.close()
        backup(connect(source_db), work / "source.db")

        dest = connect(staged)
        src_snap = connect(work / "source.db")
        try:
            if src_snap.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise MigrationError("source integrity_check failed")
            result = _migrate_records(src_snap, dest, allow_orphans=allow_orphans)
            dest.execute(
                "INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)",
                (MARKER_KEY, stamp, datetime.now(timezone.utc).isoformat()))
            dest.commit()
            violations = [tuple(r) for r in dest.execute("PRAGMA foreign_key_check")]
            if violations:
                raise MigrationError(f"foreign_key_check failed: {violations[:3]}")
            integrity = dest.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise MigrationError(f"integrity_check failed: {integrity}")
        finally:
            dest.close()
            src_snap.close()

        credential = _copy_credential(
            source / "secrets" / CREDENTIAL_NAME,
            destination / "secrets" / CREDENTIAL_NAME)
        result["credential"] = credential
        result["source"] = str(source_db)
        result["destination"] = str(dest_db) if apply else None
        result["snapshot"] = str(snapshot)

        if apply:
            backup(connect(staged), snapshot)
            before = dest_db.with_name(dest_db.name + ".pre-migration-" + stamp)
            if dest_db.exists():
                shutil.copy2(dest_db, before)
            try:
                _checkpoint(dest_db)
                shutil.copy2(staged, dest_db)
            except Exception:
                if before.exists():
                    shutil.copy2(before, dest_db)
                raise
        return result
    finally:
        src.close()
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--source", required=True)
    p.add_argument("--destination", required=True)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--allow-orphans", action="store_true")
    args = p.parse_args()
    result = migrate(Path(args.source), Path(args.destination), apply=args.apply,
                     force=args.force, allow_orphans=args.allow_orphans)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

