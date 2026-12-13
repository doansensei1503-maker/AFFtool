"""Offline audit of AFFtool AI configuration sources. Never prints secrets."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "affiliate.db"
SECRET = ROOT / "data" / "secrets" / "genzshop_api_key.bin"

PROVIDER_ENV = ("GENZSHOP_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY")


def main() -> None:
    env_present = [k for k in PROVIDER_ENV if os.environ.get(k)]
    db_present = DB.exists()
    settings: dict[str, str] = {}
    if db_present:
        con = sqlite3.connect(str(DB))
        try:
            for key, value in con.execute(
                "SELECT key, value FROM settings WHERE key LIKE 'ai_%' AND key NOT LIKE 'ai_verified%' ORDER BY key"
            ):
                settings[key] = ("<set>" if value else "<empty>") if "key" in key else value
        finally:
            con.close()
    print(json.dumps({
        "provider_env_present": env_present,
        "provider_env_count": len(env_present),
        "db_secret_file_exists": SECRET.exists(),
        "db_settings": settings,
        "manager_instances_expected": 1,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
