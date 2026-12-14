import hashlib, json, os, pathlib, sqlite3
inst = pathlib.Path(os.environ["LOCALAPPDATA"]) / "Programs" / "AFFtool"
ud = pathlib.Path(os.environ["LOCALAPPDATA"]) / "AFFtool"
h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
exe = h(inst / "AFFtool.exe")
ui = h(inst / "_internal/public/index.html")
css = h(inst / "_internal/public/app-shell.css")
c = sqlite3.connect(str(ud / "affiliate.db"))
tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
counts = {}
for t in ("ai_conversations", "ai_messages", "ai_usage", "ai_request_ledger", "media_files"):
    if t in tables:
        counts[t] = c.execute("SELECT count(*) FROM " + t).fetchone()[0]
print(json.dumps({"exe": exe, "ui": ui, "css": css,
                  "db_integrity": c.execute("PRAGMA integrity_check").fetchone()[0],
                  "db_sha256": h(ud / "affiliate.db"), "counts": counts,
                  "extension": json.loads((inst / "_internal/extension/manifest.json").read_text())["version"]}, indent=2))
