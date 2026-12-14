import hashlib, json, os, shutil, sqlite3, pathlib, sys
from datetime import datetime

root = pathlib.Path(r"d:\appfilate\tool")
inst = pathlib.Path(os.environ["LOCALAPPDATA"]) / "Programs" / "AFFtool"
ud = pathlib.Path(os.environ["LOCALAPPDATA"]) / "AFFtool"
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
bak = root / ".update-backup" / stamp
bak.mkdir(parents=True, exist_ok=False)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "MISSING"

manifest = {"stamp": stamp, "files": {}}
# SQLite consistent backups (main DB + WAL checkpoint)
for label, src in [("repo_db", root / "data/affiliate.db"), ("user_db", ud / "affiliate.db")]:
    if not src.exists():
        continue
    dst = bak / (label + ".affiliate.db.backup")
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(dst))
    with d:
        s.backup(d)
    check = d.execute("PRAGMA integrity_check").fetchone()[0]
    d.close(); s.close()
    manifest["files"][label] = {"src": str(src), "backup": str(dst),
                                "src_sha256": sha(src), "backup_sha256": sha(dst),
                                "integrity": check}
    if check != "ok":
        sys.exit("backup integrity failed for " + label)
# Full installed bundle + user config (no deletion, copy only)
for label, src in [("installed_bundle", inst), ("user_config", ud)]:
    if not src.exists():
        continue
    dst = bak / label
    shutil.copytree(src, dst, dirs_exist_ok=True)
    manifest["files"][label] = {"src": str(src), "backup": str(dst)}
manifest["installed_exe_sha256"] = sha(inst / "AFFtool.exe")
manifest["installed_ui_sha256"] = sha(inst / "_internal/public/index.html")
(bak / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print(json.dumps(manifest, indent=2))
