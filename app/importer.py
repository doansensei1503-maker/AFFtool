"""CSV import / export for products with validation, dedupe, provenance
and CSV formula-injection protection.
"""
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
NUMERIC_RANGES = {
    "price": (0, None),
    "discount": (0, None),
    "commission_rate": (0, 100),
    "commission_amount": (0, None),
    "rating": (0, 5),
    "return_risk": (0, 1),
    "competition_level": (0, 1),
    "purchase_intent": (0, 1),
    "content_opportunity": (0, 1),
    "seller_trust": (0, 1),
    "commission_stability": (0, 1),
    "confidence": (0, 1),
}
NUMERIC = set(NUMERIC_RANGES)
INTEGERS = {"sales_volume", "review_count"}
MAX_TEXT = 2000

# Fields a user may edit via PATCH (provenance/timestamps are server-owned).
EDITABLE_FIELDS = set(FIELDS) - {"source"} | {"notes"}

# Characters that make a spreadsheet treat a cell as a formula.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sanitize_cell(value: str) -> str:
    """Neutralise CSV/spreadsheet formula injection by prefixing a quote."""
    if value and value[0] in _FORMULA_PREFIXES:
        # A leading '-' before digits is a legitimate negative number; keep it numeric.
        if value[0] == "-" and value[1:2].isdigit():
            return value
        return "'" + value
    return value


def parse_row(raw: dict, default_source: str = "csv") -> tuple[dict | None, str | None]:
    row = {}
    name = str(raw.get("name") or "").strip()
    if not name:
        return None, "missing name"
    if len(name) > 200:
        return None, "name too long"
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
                num = float(value)
                lo, hi = NUMERIC_RANGES[key]
                if num != num or (lo is not None and num < lo) or (hi is not None and num > hi):
                    return None, f"out of range {key}: {value!r}"
                row[key] = num
            elif key in INTEGERS:
                num = int(float(value))
                if num < 0:
                    return None, f"negative {key}: {value!r}"
                row[key] = num
            else:
                row[key] = sanitize_cell(value[:MAX_TEXT])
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


def _find_duplicate(conn, row: dict):
    """Canonical duplicate check: listing ID first, then shop+listing, then URL.

    Same product NAME from two sellers is NOT a duplicate. Name alone is never
    used as canonical identity.
    """
    platform = row.get("platform") or ""
    pid = str(row.get("product_id") or "").strip()
    shop = str(row.get("shop_id") or "").strip()
    if pid and shop:
        found = conn.execute(
            "SELECT id FROM products WHERE product_id=? AND COALESCE(shop_id,'')=? "
            "AND COALESCE(platform,'')=?", (pid, shop, platform)).fetchone()
        return found[0] if found else None
    if pid:
        found = conn.execute(
            "SELECT id FROM products WHERE product_id=? AND COALESCE(platform,'')=?",
            (pid, platform)).fetchone()
        return found[0] if found else None
    url = str(row.get("source_url") or row.get("product_url") or "").strip()
    if url:
        found = conn.execute(
            "SELECT id FROM products WHERE COALESCE(source_url,'')=? OR COALESCE(product_url,'')=?",
            (url, url)).fetchone()
        return found[0] if found else None
    # Legacy CSV without ANY identity columns: name+platform+price is the only
    # available signal. Rows with listing/shop/URL never reach this fallback,
    # so two sellers offering the same title are never merged.
    if row.get("name") and not (row.get("product_id") or row.get("shop_id") or url):
        found = conn.execute(
            """SELECT id FROM products WHERE name=? AND COALESCE(platform,'')=COALESCE(?,'')
               AND COALESCE(price,-1)=COALESCE(?,-1)""",
            (row["name"], platform, row.get("price"))).fetchone()
        return found[0] if found else None
    return None


def import_csv(text: str, conn, default_source: str = "csv") -> dict:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return {"imported": 0, "skipped_duplicates": 0, "errors": [{"line": 1, "error": "empty CSV"}]}
    imported = 0
    skipped = 0
    errors = []
    for index, raw in enumerate(reader, start=2):
        row, err = parse_row(raw, default_source)
        if err:
            errors.append({"line": index, "error": err})
            continue
        dup = _find_duplicate(conn, row)
        if dup:
            skipped += 1
            errors.append({"line": index, "error": f"duplicate of product #{dup} (skipped)"})
            continue
        cols = list(row.keys())
        placeholders = ", ".join("?" for _ in cols)
        conn.execute(f"INSERT INTO products ({', '.join(cols)}) VALUES ({placeholders})",
                     [row[c] for c in cols])
        imported += 1
    conn.commit()
    return {"imported": imported, "skipped_duplicates": skipped, "errors": errors}


def export_csv(products: list) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for p in products:
        writer.writerow({k: sanitize_cell(str(p.get(k) if p.get(k) is not None else ""))
                         for k in FIELDS})
    return buf.getvalue()
