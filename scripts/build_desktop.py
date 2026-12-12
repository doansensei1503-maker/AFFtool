"""Build the Windows release bundle reproducibly from a clean commit.

- Runs PyInstaller with scripts/afftool.spec (AFFtool.exe).
- Copies schema.sql into the bundle's _internal/afftool_data/ directory AFTER
  PyInstaller finishes (avoids PyInstaller's datas path ambiguity on Windows).
- Writes SHA256SUMS for the whole bundle.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "AFFtool"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    if not (ROOT / "scripts" / "afftool.spec").exists():
        print("missing spec", file=sys.stderr)
        return 2
    subprocess.check_call([sys.executable, "-m", "PyInstaller",
                           str(ROOT / "scripts" / "afftool.spec"), "--noconfirm"],
                          cwd=ROOT)
    internal = OUT / "_internal"
    target_dir = internal / "afftool_data"
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "app" / "schema.sql", target_dir / "schema.sql")
    sums = []
    for p in sorted(OUT.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS":
            sums.append(f"{sha256(p)}  {p.relative_to(OUT).as_posix()}")
    (OUT / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(f"bundle: {OUT} ({len(sums)} files hashed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
