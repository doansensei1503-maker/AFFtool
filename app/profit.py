"""Profit metrics - pure functions, testable.

Distinguishes forecast / pending / confirmed / paid commission so we never
count money that has not been confirmed, and never double-counts:

- Commission is counted exactly once, only in the CONFIRMED states.
- `revenue` is commission only (gross). `spend` is a COST, never added to it.
- `profit` = confirmed commission - spend.
"""
from __future__ import annotations

# Commission state machine. Each state is counted in exactly ONE bucket.
# A commission row moving confirmed -> paid changes bucket, never doubles.
CONFIRMED_STATES = ("confirmed", "paid")
UNCONFIRMED_STATES = ("forecast", "pending")
CANCELLED_STATES = ("cancelled", "refunded")
ADJUSTED_STATE = "adjusted"

STATE_ORDER = ("forecast", "pending", "confirmed", "paid", "adjusted",
               "cancelled", "refunded")


def valid_transition(old: str, new: str) -> bool:
    """Allowed state transitions (prevents accidental resurrection of money)."""
    old, new = (old or "").lower(), (new or "").lower()
    if old == new:
        return True
    if old in CANCELLED_STATES:  # terminal
        return False
    if old == "paid":           # paid can only be adjusted or refunded
        return new in ("adjusted", "refunded")
    if old == "confirmed":
        return new in ("paid", "cancelled", "refunded", "adjusted")
    if old == "pending":
        return new in ("confirmed", "cancelled", "adjusted")
    if old == "forecast":
        return new in ("pending", "confirmed", "cancelled")
    if old == "adjusted":
        return new in ("confirmed", "paid", "cancelled")
    return False



def _safe_div(a, b):
    return a / b if b else 0.0


def _nonneg(x) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return max(v, 0.0)


def commission_totals(ledger_rows: list) -> dict:
    """Sum a commission ledger without double counting.

    Each logical commission is identified by commission_id (when present):
    only its LATEST row is counted, in exactly one bucket. Rows without an id
    are counted individually. cancelled/refunded reduce the confirmed total.
    """
    totals = {"forecast": 0.0, "pending": 0.0, "confirmed": 0.0, "paid": 0.0,
              "cancelled": 0.0, "refunded": 0.0, "adjusted": 0.0, "ignored": 0}
    latest = {}
    anonymous = []
    for idx, row in enumerate(ledger_rows):
        row = row or {}
        cid = row.get("commission_id")
        if cid:
            latest[str(cid)] = row  # last row wins (rows are append-only history)
        else:
            anonymous.append(row)
    for row in list(latest.values()) + anonymous:
        state = str(row.get("state", "")).lower()
        amount = _nonneg(row.get("amount"))
        if state in totals:
            totals[state] += amount
        else:
            totals["ignored"] += 1
    totals["confirmed_total"] = totals["confirmed"] + totals["paid"] + totals["adjusted"]
    totals["net_confirmed"] = max(
        totals["confirmed_total"] - totals["refunded"] - totals["cancelled"], 0.0)
    totals["forecast_total"] = totals["forecast"] + totals["pending"]
    return totals


COST_BUCKETS = ("gemini", "muse", "sample_product", "ads", "content_production", "other")


def cost_totals(costs: dict | None) -> dict:
    """Sum manual cost entries by bucket. Unknown buckets go to 'other'."""
    out = {k: 0.0 for k in COST_BUCKETS}
    for k, v in (costs or {}).items():
        bucket = k if k in out else "other"
        out[bucket] += _nonneg(v)
    out["total"] = round(sum(out[k] for k in COST_BUCKETS), 2)
    return out


def metrics(clicks: int, orders: int, commission_confirmed: float,
            commission_pending: float = 0.0, spend: float = 0.0,
            hours: float = 0.0, impressions: int = 0,
            revenue_views: int = 0, costs: dict | None = None) -> dict:
    clicks = max(int(clicks or 0), 0)
    orders = max(int(orders or 0), 0)
    impressions = max(int(impressions or 0), 0)
    revenue_views = max(int(revenue_views or 0), 0)
    commission_confirmed = _nonneg(commission_confirmed)
    commission_pending = _nonneg(commission_pending)
    hours = _nonneg(hours)
    cost_detail = cost_totals(costs)
    spend = _nonneg(spend) + cost_detail["total"]  # combined manual + bucketed cost

    revenue = commission_confirmed           # gross commission (confirmed only)
    profit = commission_confirmed - spend    # net of production/API cost
    return {
        "clicks": clicks,
        "orders": orders,
        "ctr": round(_safe_div(clicks, impressions), 4) if impressions else None,
        "cvr": round(_safe_div(orders, clicks), 4),
        "epc": round(_safe_div(commission_confirmed, clicks), 2),
        "cpa": round(_safe_div(spend, orders), 2) if orders else None,
        "rpm": round(_safe_div(commission_confirmed, revenue_views) * 1000, 2) if revenue_views else None,
        "roi": round(_safe_div(profit, spend), 3) if spend else None,
        "revenue": round(revenue, 2),
        "spend": round(spend, 2),
        "cost_detail": cost_detail,
        "profit": round(profit, 2),
        "profit_before_tax": round(profit, 2),
        "profit_per_hour": round(_safe_div(profit, hours), 2) if hours else None,
        "pending": round(commission_pending, 2),
        "pending_excluded_from_profit": True,
        "sample_ok": orders >= 10,
        "sample_note": "orders>=10 is a heuristic, not proof a product wins",
    }


def break_even_point(fixed_cost: float, profit_per_order: float):
    fixed_cost = _nonneg(fixed_cost)
    profit_per_order = _nonneg(profit_per_order)
    if profit_per_order <= 0:
        return None
    return round(fixed_cost / profit_per_order, 1)
