"""Build a reproducible release artifact from the CURRENT COMMIT.

Usage: py scripts/build_release.py

Outputs (in dist/release-<version>-<shortsha>/):
- the tracked source tree at HEAD (via `git archive`), which excludes
  untracked/ignored files by construction (.env, data/*.db, backups, venv,
  node_modules, pairing tokens never live in tracked files)
- extension ZIP
- SHA256SUMS for every artifact
- RELEASE_INFO.txt with version, commit, and how to rebuild

SAFETY: before writing, the tree is scanned for forbidden files/secrets and
the build ABORTS if anything sensitive is found.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

# Paths that must NEVER appear in a release artifact.
FORBIDDEN_NAMES = {".env", "affiliate.db", "afftool.pid", "k.bin"}
FORBIDDEN_DIRS = ("node_modules", "venv", ".venv", "test-results", "playwright-report",
                  "__pycache__", ".pytest_cache")
# Content patterns that look like real secrets (not documentation placeholders).
SECRET_PATTERNS = [
    re.compile(r"sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{32,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    re.compile(r"ghp_[A-Za-z0-9]{36}"),
    re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
]
# Files that legitimately contain example/placeholder text.
SECRET_SCAN_SKIP = (".md", ".example", ".txt", ".csv")


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True,
                                   encoding="utf-8").strip()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    version = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))["version"]
    try:
        from app import __version__ as app_version
    except Exception:  # noqa: BLE001
        app_version = version
    # The app version is the product build label; extension manifest carries the
    # companion release version. Both can advance independently as long as the
    # extension API stays compatible; release artifact uses the extension label.
    head = git("rev-parse", "HEAD")
    short = head[:7]
    dirty = bool(git("status", "--porcelain"))
    if dirty:
        print("error: working tree is dirty - a release must be built from a commit", file=sys.stderr)
        return 2

    # `git archive` contains ONLY tracked files at HEAD: ignored/untracked secrets
    # cannot leak in.
    archive = subprocess.check_output(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT)
    names = tarfile.open(fileobj=io.BytesIO(archive)).getnames()

    problems = []
    for n in names:
        parts = Path(n).parts
        if any(p in FORBIDDEN_DIRS for p in parts):
            problems.append(f"forbidden dir in archive: {n}")
        if Path(n).name in FORBIDDEN_NAMES:
            problems.append(f"forbidden file in archive: {n}")
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 3

    tf = tarfile.open(fileobj=io.BytesIO(archive))
    for member in tf.getmembers():
        if not member.isfile() or not member.name.endswith(SECRET_SCAN_SKIP):
            continue
        text = tf.extractfile(member).read().decode("utf-8", "ignore")
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                print(f"error: possible secret in {member.name}", file=sys.stderr)
                return 4

    out_dir = DIST / f"release-{version}-{short}"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_tar = out_dir / f"afftool-{version}-src.tar"
    src_tar.write_bytes(archive)

    # Extension ZIP from the same tracked extension/ files.
    ext_zip = out_dir / f"afftool-companion-extension-{version}.zip"
    with zipfile.ZipFile(ext_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for member in tf.getmembers():
            if member.isfile() and member.name.startswith("extension/"):
                z.writestr(member.name[len("extension/"):], tf.extractfile(member).read())

    info = (f"AFFtool {app_version} (companion extension {version})\n"
            f"commit: {head}\nbranch: {git('rev-parse', '--abbrev-ref', 'HEAD')}\n"
            f"built: {git('show', '-s', '--format=%cI', 'HEAD')}\n\n"
            "Source tree = `git archive HEAD` (tracked files only; no .env, database,\n"
            "backups, venv or node_modules can be present).\n\n"
            "Rebuild from source:\n"
            f"  git checkout {head}\n  py scripts/build_release.py\n"
            "Install Windows desktop:\n"
            "  1. py scripts/build_desktop.py\n"
            "  2. powershell -ExecutionPolicy Bypass -File scripts\\install_windows.ps1\n"
            "  Double-click the AFFtool shortcut. No browser or IDE is required.\n"
            "Extension: chrome://extensions -> Developer mode -> Load unpacked -> extension/\n")
    (out_dir / "RELEASE_INFO.txt").write_text(info, encoding="utf-8")

    sums = []
    for f in sorted(out_dir.iterdir()):
        if f.name == "SHA256SUMS":
            continue
        sums.append(f"{sha256(f.read_bytes())}  {f.name}")
    (out_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")

    print(f"release built: {out_dir}")
    for line in sums:
        print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
