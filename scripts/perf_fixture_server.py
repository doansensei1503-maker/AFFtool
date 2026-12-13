"""Throwaway benchmark server with generated product fixtures.

Creates a temporary SQLite database with N generated products (default from
AFFTOOL_PERF_COUNT, else 1000), starts the real app on 127.0.0.1 and prints the
URL. No network, no AI calls and no paid APIs are used.

    py -m scripts.perf_fixture_server 5179 10000
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from app import db  # noqa: E402


def seed(path: str, count: int) -> None:
    db.init_db(path)
    conn = db.connect(path)
    try:
        conn.executemany(
            """INSERT INTO products (name, category, platform, price, commission_rate,
                 sales_volume, rating, review_count, purchase_intent, content_opportunity,
                 seller_trust, competition_level, source, collected_at, last_updated,
                 data_status, confidence)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [(f"Sản phẩm {i:05d}", "gia dụng" if i % 3 else "beauty",
              ("tiktok", "shopee", "other")[i % 3], 100_000 + i * 37, 5 + (i % 20),
              i % 5000, 3.5 + (i % 15) / 10, i % 1000, (i % 10) / 10, (i % 7) / 7,
              (i % 9) / 9, (i % 5) / 5, "generated", "2026-01-01T00:00:00+00:00",
              "2026-01-01T00:00:00+00:00", "real", 0.8) for i in range(count)])
        conn.commit()
    finally:
        conn.close()


def main() -> int:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5179
    count = int(sys.argv[2]) if len(sys.argv) > 2 else int(os.environ.get("AFFTOOL_PERF_COUNT", "1000"))
    tmp = tempfile.mkdtemp(prefix="afftool-perf-")
    path = os.path.join(tmp, "perf.db")
    seed(path, count)
    app = create_app({"DB_PATH": path, "EXTENSION_TOKEN": ""})
    print(f"perf fixture server: {count} products at http://127.0.0.1:{port} (db={path})", flush=True)
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
