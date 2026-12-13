"""Directive 017 Phase 2/3 runtime safety: SQLite Backup API, launcher PID,
health write probe, extension one-time pairing, background allowlist glue."""
import importlib.util
import os
import sqlite3
import sys

import pytest

from app import create_app, db


@pytest.fixture()
def client(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "rt.db"), "EXTENSION_TOKEN": "t0ken"})
    app.testing = True
    return app.test_client()


def _load_run_server():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location("run_server_mod", os.path.join(root, "scripts", "run_server.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_health_probe_writes_main_db_and_rolls_back(client):
    c = client.application.test_client()
    assert c.get("/api/health").get_json()["database"]["writable"] is True
    conn = db.connect(client.application.config["DB_PATH"])
    rows = conn.execute("SELECT COUNT(*) FROM settings WHERE key='_health_probe'").fetchone()[0]
    conn.close()
    assert rows == 0  # probe rolled back, nothing left behind


def test_sqlite_backup_api_snapshot_is_consistent(tmp_path):
    src_path = str(tmp_path / "live.db")
    db.init_db(src_path)
    conn = db.connect(src_path)
    conn.execute("INSERT INTO products (name, source, data_status, collected_at, last_updated) "
                 "VALUES ('B','manual','real','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00')")
    conn.commit()
    dest = str(tmp_path / "snap.db")
    dst = sqlite3.connect(dest)
    conn.backup(dst)
    dst.commit(); dst.close(); conn.close()
    snap = sqlite3.connect(dest)
    assert snap.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert snap.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 1
    snap.close()
    # Restore through backup API into a fresh file
    restored = str(tmp_path / "restored.db")
    src = sqlite3.connect(dest); out = sqlite3.connect(restored)
    src.backup(out); out.commit(); out.close(); src.close()
    chk = sqlite3.connect(restored)
    assert chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    chk.close()


def test_launcher_pid_file_and_identity_helpers(tmp_path, monkeypatch):
    mod = _load_run_server()
    monkeypatch.setattr(mod, "PID_FILE", str(tmp_path / "afftool.pid"))
    assert mod.existing_pid() is None
    mod.write_pid()
    assert mod.existing_pid() == os.getpid()
    assert mod.pid_alive(os.getpid()) is True
    assert mod.pid_alive(-1) is False
    assert mod.pid_alive(999_999_997) is False  # stale/never-used PID
    mod.remove_pid()
    assert mod.existing_pid() is None


def test_windows_pid_probe_never_signals_process(monkeypatch):
    """Regression: no os.kill(pid, 0) outside the POSIX branch."""
    import inspect
    mod = _load_run_server()
    src = inspect.getsource(mod.pid_alive)
    win_branch = src.split('if sys.platform == "win32":', 1)[1].split("try:\n        os.kill", 1)[0]
    assert "os.kill" not in win_branch


def test_stop_script_never_uses_port_kill():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "scripts", "stop_afftool.bat"), encoding="utf-8", errors="ignore").read()
    assert "afftool.pid" in text
    assert "netstat" not in text
    assert ":5000" not in text


def test_batch_blocks_have_balanced_parentheses():
    """A ')' inside a bare echo line closes the surrounding if-block early and
    produces '- was unexpected at this time'. Guard against reintroducing it."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for name in ("stop_afftool.bat", "start_afftool.bat"):
        path = os.path.join(root, "scripts", name)
        if not os.path.exists(path):
            continue
        depth = 0
        for i, line in enumerate(open(path, encoding="utf-8", errors="ignore"), 1):
            body = line.strip()
            if body.lower().startswith("rem"):
                continue
            opens = body.count("(") - body.count("^(")
            closes = body.count(")") - body.count("^)")
            if depth > 0 and body.lower().startswith("echo"):
                assert closes == 0, f"{name}:{i} echo inside block contains ')' -> breaks parsing"
            depth += opens - closes
            assert depth >= 0, f"{name}:{i} closes a block that was never opened"
        assert depth == 0, f"{name}: unbalanced block parentheses (depth={depth})"


def test_pairing_code_hash_only_and_expired_rejected(client):
    code = client.post("/api/extension/pair-code").get_json()["pairing_code"]
    conn = db.connect(client.application.config["DB_PATH"])
    row = conn.execute("SELECT code_hash FROM extension_pairing_codes").fetchone()
    assert row and code not in row[0] and len(row[0]) == 64
    # expire it, then exchange must fail
    conn.execute("UPDATE extension_pairing_codes SET expires_at='2000-01-01T00:00:00+00:00'")
    conn.commit(); conn.close()
    r = client.post("/api/extension/pair", json={"pairing_code": code},
                    headers={"Origin": "chrome-extension://abc"})
    assert r.status_code == 401


def test_backup_script_uses_backup_api():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for name in ("backup_database.ps1", "restore_database.ps1"):
        text = open(os.path.join(root, "scripts", name), encoding="utf-8").read()
        assert ".backup(" in text, name
        assert "Copy-Item $db" not in text and "Copy-Item $BackupFile $db" not in text, name
