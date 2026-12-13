"""Offline scale fixture: products + reviews + business records, no network/AI.

Usage: py scripts/perf_scale_fixture.py <db-path> <products> <reviews> [tasks]
Never point this at a user database; it only writes to the path given by the
caller (benchmark scripts use a temp directory).
"""
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import db  # noqa: E402


def main() -> int:
    path = Path(sys.argv[1])
    products = int(sys.argv[2])
    reviews = int(sys.argv[3])
    tasks = int(sys.argv[4]) if len(sys.argv) > 4 else min(500, products // 2 or 1)
    if path.exists():
        raise SystemExit("refusing to seed an existing database")
    db.init_db(str(path))
    conn = db.connect(str(path))
    now = datetime.now(timezone.utc).isoformat()
    try:
        conn.executemany(
            """INSERT INTO products (name, category, platform, price, commission_rate,
                 sales_volume, rating, review_count, purchase_intent, content_opportunity,
                 seller_trust, competition_level, source, collected_at, last_updated,
                 data_status, confidence)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [(f"Nồi chiên số {i:06d}" if i % 3 else f"Serum số {i:06d}",
              "gia dụng" if i % 3 else "skincare",
              ("shopee", "tiktok", "lazada")[i % 3],
              100_000 + (i * 37) % 3_000_000, 5 + i % 20, i % 5000,
              3.5 + (i % 15) / 10, i % 1000, (i % 10) / 10, (i % 7) / 7,
              (i % 9) / 9, (i % 5) / 5, "benchmark", now, now, "real", 0.8)
             for i in range(products)])
        # Scale reviews without loading a per-product profile.
        conn.executemany(
            "INSERT INTO reviews (product_id, rating, review_text, collected_at, data_status) "
            "VALUES (?,?,?,?,'real')",
            [(1 + i % products, 3 + i % 3, f"đánh giá {i} chất lượng tốt", now)
             for i in range(reviews)])
        conn.executemany(
            "INSERT INTO ai_analyses (product_id, kind, content, created_at) "
            "VALUES (?,'consumer','{\"score\":0.8}',?)",
            [(1 + i % products, now) for i in range(min(products, 2000))])
        conn.executemany(
            "INSERT INTO content_drafts (product_id, angle, title, status, created_at) "
            "VALUES (?,?,?,'draft',?)",
            [(1 + i % products, "review", f"Draft {i}", now)
             for i in range(min(products, 2000))])
        conn.executemany(
            "INSERT INTO campaigns (name, product_id, status, created_at) "
            "VALUES (?,?,'active',?)",
            [(f"Campaign {i}", 1 + i % products, now) for i in range(min(products, 2000))])
        conn.executemany(
            "INSERT INTO agent_tasks (title, kind, status, job_state, executor, created_at, updated_at) "
            "VALUES (?,'local','done','completed','local_steps',?,?)",
            [(f"Task {i}", now, now) for i in range(tasks)])
        conn.executemany(
            "INSERT INTO commission_ledger (state, amount, recorded_at, order_id) "
            "VALUES ('confirmed',?,?,?)",
            [(10_000 + i % 1000, now, f"order-{i}") for i in range(min(products, 2000))])
        conn.commit()
        print(f"seeded products={products} reviews={reviews} tasks={tasks} db={path}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
