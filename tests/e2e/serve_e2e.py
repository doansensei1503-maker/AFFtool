"""Start AFFtool for Playwright E2E with a throwaway database.

Usage: py tests/e2e/serve_e2e.py  (reads AFFTOOL_E2E_DB and AFFTOOL_E2E_PORT)
"""
import os
import sys
from pathlib import Path

# Make the repo root importable regardless of the cwd Playwright uses.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app import create_app

db_path = os.environ.get("AFFTOOL_E2E_DB", "e2e.db")
port = int(os.environ.get("AFFTOOL_E2E_PORT", "5177"))

if not db_path or not db_path.strip():
    sys.exit("AFFTOOL_E2E_DB must point at a throwaway database file")

app = create_app({"DB_PATH": db_path, "AI_ALLOW_MOCK": "1"})
app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)
