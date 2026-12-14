import hashlib, json, os, pathlib, shutil, sys
root = pathlib.Path(r"d:\appfilate\tool")
src = root / "dist" / "AFFtool"
inst = pathlib.Path(os.environ["LOCALAPPDATA"]) / "Programs" / "AFFtool"
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
expected_exe = sha(src / "AFFtool.exe")
assert expected_exe == "bc0f2170461391b18d0d1e4c25e34f99146dc2f79bfa840bff9cbe1ce59ba528", expected_exe
for p in (src / "_internal/public/index.html", src / "_internal/public/app-shell.css",
          src / "_internal/extension/manifest.json"):
    assert p.exists(), p
# replace installed bundle contents, preserving directory identity
for item in inst.iterdir():
    if item.is_dir(): shutil.rmtree(item)
    else: item.unlink()
for item in src.iterdir():
    if item.is_dir(): shutil.copytree(item, inst / item.name)
    else: shutil.copy2(item, inst / item.name)
checks = {"exe": sha(inst / "AFFtool.exe"),
          "ui": sha(inst / "_internal/public/index.html"),
          "css": sha(inst / "_internal/public/app-shell.css"),
          "ext_version": json.loads((inst / "_internal/extension/manifest.json").read_text(encoding="utf-8"))["version"]}
print(json.dumps(checks, indent=2))
assert checks["exe"] == expected_exe
assert checks["ui"] == sha(root / "public/index.html")
assert checks["css"] == sha(root / "public/app-shell.css")
assert checks["ext_version"] == "1.4.0"
