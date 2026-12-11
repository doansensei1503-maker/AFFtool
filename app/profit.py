"""Profit metrics - pure functions, testable.

Distinguishes forecast / pending / confirmed / paid commission so we never
count money that has not been confirmed, and never double-counts:

- Commission is counted exactly once, only in the CONFIRMED states.
- `revenue` is commission only (gross). `spend` is a COST, never added to it.
- `profit` = confirmed commission - spend.
"""
from __future__ import annotations

CONFIRMED_STATES = ("confirmed", "paid")
UNCONFIRMED_STATES = ("forecast", "pending")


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

    Each row: {'state': 'forecast'|'pending'|'confirmed'|'paid', 'amount': number}.
    Rows in a CONFIRMED state are summed once each; unknown states are ignored
    (they are neither confirmed nor counted as pending).
    """
    totals = {"forecast": 0.0, "pending": 0.0, "confirmed": 0.0, "paid": 0.0, "ignored": 0}
    for row in ledger_rows:
        state = str((row or {}).get("state", "")).lower()
        amount = _nonneg((row or {}).get("amount"))
        if state in totals:
            totals[state] += amount
        else:
            totals["ignored"] += 1
    totals["confirmed_total"] = totals["confirmed"] + totals["paid"]
    return totals


def metrics(clicks: int, orders: int, commission_confirmed: float,
            commission_pending: float = 0.0, spend: float = 0.0,
            hours: float = 0.0, impressions: int = 0) -> dict:
    clicks = max(int(clicks or 0), 0)
    orders = max(int(orders or 0), 0)
    impressions = max(int(impressions or 0), 0)
    commission_confirmed = _nonneg(commission_confirmed)
    commission_pending = _nonneg(commission_pending)
    spend = _nonneg(spend)
    hours = _nonneg(hours)

    revenue = commission_confirmed           # gross commission (confirmed only)
    profit = commission_confirmed - spend    # net of production/API cost
    return {
        "clicks": clicks,
        "orders": orders,
        "ctr": round(_safe_div(clicks, impressions), 4) if impressions else None,
        "cvr": round(_safe_div(orders, clicks), 4),
        "epc": round(_safe_div(commission_confirmed, clicks), 2),
        "cpa": round(_safe_div(spend, orders), 2) if orders else None,
        "roi": round(_safe_div(profit, spend), 3) if spend else None,
        "revenue": round(revenue, 2),
        "spend": round(spend, 2),
        "profit": round(profit, 2),
        "profit_per_hour": round(_safe_div(profit, hours), 2) if hours else None,
        "pending": round(commission_pending, 2),
        "pending_excluded_from_profit": True,
        "sample_ok": orders >= 10,
    }


def break_even_point(fixed_cost: float, profit_per_order: float):
    fixed_cost = _nonneg(fixed_cost)
    profit_per_order = _nonneg(profit_per_order)
    if profit_per_order <= 0:
        return None
    return round(fixed_cost / profit_per_order, 1)
