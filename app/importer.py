"""CSV import / export for products with validation + provenance."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

FIELDS = [
    "product_id", "name", "category", "platform", "product_url", "shop_id", "shop_name",
    "price", "discount", "commission_rate", "commission_amount", "sales_volume", "rating",
    "review_count", "return_risk", "competition_level", "target_customer", "pain_point",
    "purchase_intent", "content_opportunity", "seller_trust", "commission_stability",
    "source", "source_url", "data_status", "confidence", "permission_status", "notes",
]
NUMERIC = {
    "price", "discount", "commission_rate", "commission_amount", "rating",
    "return_risk", "competition_level", "purchase_intent", "content_opportunity",
    "seller_trust", "commission_stability", "confidence",
}
INTEGERS = {"sales_volume", "review_count"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_row(raw: dict, default_source: str = "csv") -> tuple[dict | None, str | None]:
    row = {}
    name = (raw.get("name") or "").strip()
    if not name:
        return None, "missing name"
    row["name"] = name
    for key in FIELDS:
        if key == "name":
            continue
        value = raw.get(key)
        if value is None or str(value).strip() == "":
            row[key] = None
            continue
        value = str(value).strip()
        try:
            if key in NUMERIC:
                row[key] = float(value)
            elif key in INTEGERS:
                row[key] = int(float(value))
            else:
                row[key] = value
        except ValueError:
            return None, f"invalid {key}: {value!r}"
    row["source"] = row.get("source") or default_source
    row["data_status"] = (row.get("data_status") or "real").lower()
    if row["data_status"] not in ("real", "mock", "manual"):
        row["data_status"] = "manual"
    row["confidence"] = row.get("confidence") if row.get("confidence") is not None else 0.5
    row["collected_at"] = _now()
    row["last_updated"] = _now()
    return row, None


def import_csv(text: str, conn, default_source: str = "csv") -> dict:
    from app.db import execute

    reader = csv.DictReader(io.StringIO(text))
    imported = 0
    errors = []
    for index, raw in enumerate(reader, start=2):
        row, err = parse_row(raw, default_source)
        if err:
            errors.append({"line": index, "error": err})
            continue
        cols = list(row.keys())
        placeholders = ", ".join("?" for _ in cols)
        execute(conn, f"INSERT INTO products ({', '.join(cols)}) VALUES ({placeholders})",
                [row[c] for c in cols])
        imported += 1
    return {"imported": imported, "errors": errors}


def export_csv(products: list) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for p in products:
        writer.writerow({k: p.get(k, "") for k in FIELDS})
    return buf.getvalue()
