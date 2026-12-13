"""Package the Chrome extension into a distributable ZIP (Directive 017 Phase 12).

Usage: py scripts/package_extension.py
Output: dist/mon-dang-mua-extension-<version>.zip
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extension"
DIST = ROOT / "dist"

# Only web-accessible runtime files. Tests, docs and manifests stay out of the zip
# except manifest.json itself which Chrome requires.
INCLUDE = ("manifest.json", "background.js", "common.js", "popup.html", "options.html",
           "sidepanel.html", "sidepanel.js", "PRIVACY.md", "README.md")


def main() -> int:
    manifest_path = EXT / "manifest.json"
    if not manifest_path.exists():
        print(f"error: {manifest_path} not found", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    version = manifest.get("version", "0.0.0")

    missing = [f for f in INCLUDE if not (EXT / f).exists()]
    if missing:
        print(f"error: missing extension files: {missing}", file=sys.stderr)
        return 1

    DIST.mkdir(exist_ok=True)
    out = DIST / f"mon-dang-mua-extension-{version}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in INCLUDE:
            z.write(EXT / name, arcname=name)
    print(f"packaged {len(INCLUDE)} files -> {out}")
    print(f"size: {out.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
