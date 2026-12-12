"""Profit metrics - pure functions, testable.

Distinguishes forecast / pending / confirmed / paid commission so we never
count money that has not been confirmed, and never double-counts:

- Commission is counted exactly once, only in the CONFIRMED states.
- `revenue` is commission only (gross). `spend` is a COST, never added to it.
- `profit` = confirmed commission - spend.
"""
from __future__ import annotations

import math

# Commission state machine. Each state is counted in exactly ONE bucket.
# A commission row moving confirmed -> paid changes bucket, never doubles.
# `adjusted` is an EVENT (a corrected amount), NOT a settlement state: it never
# counts as verified/confirmed revenue. A pending 100k -> adjusted 80k leaves
# pending=80k, confirmed=0.
CONFIRMED_STATES = ("confirmed", "paid")
UNCONFIRMED_STATES = ("forecast", "pending", "adjusted")
CANCELLED_STATES = ("cancelled", "refunded")
ADJUSTED_STATE = "adjusted"

STATE_ORDER = ("forecast", "pending", "adjusted", "confirmed", "paid",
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
        # 'paid' without an intervening confirmation is a malformed/out-of-order
        # event: never silently promote unverified money to verified revenue.
        return new in ("confirmed", "cancelled", "adjusted")
    if old == "forecast":
        return new in ("pending", "confirmed", "cancelled")
    if old == "adjusted":
        # An adjustment is a corrected amount, not a new settlement. The next
        # platform event may confirm/pay that corrected amount or cancel it.
        return new in ("pending", "confirmed", "paid", "cancelled")
    return False



def _safe_div(a, b):
    return a / b if b else 0.0


def _nonneg(x) -> float:
    """Finite, non-negative float. NaN/Infinity/negative/currency strings -> 0."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(v):
        return 0.0
    return max(v, 0.0)


def commission_totals(ledger_rows: list) -> dict:
    """Sum a commission ledger without double counting.

    Each logical commission (identified by commission_id) contributes exactly
    ONCE, using its LATEST row:
      - confirmed / paid       -> counted in that verified bucket
      - adjusted               -> an adjustment EVENT: the corrected amount is
        pending, NEVER verified revenue (pending 100k -> adjusted 80k = 80k pending)
      - refunded / cancelled   -> counted 0 (excluded, NOT subtracted from
        other commissions' revenue)
      - forecast / pending     -> forecast total only

    A partial refund is a new row for the same commission_id with the remaining
    amount; the latest row wins.
    """
    totals = {"forecast": 0.0, "pending": 0.0, "confirmed": 0.0, "paid": 0.0,
              "cancelled": 0.0, "refunded": 0.0, "adjusted": 0.0, "ignored": 0,
              "missing_id_rows": 0, "unreconciled_amount": 0.0,
              "unreconciled_confirmed": 0.0, "verified_confirmed": 0.0}
    latest = {}
    anonymous = []
    for row in ledger_rows:
        row = row or {}
        cid = row.get("commission_id")
        if cid:
            latest[str(cid)] = row  # last row wins (rows are append-only history)
        elif row.get("superseded_by"):
            # A legacy row that was reconciled into a commission_id: its money
            # is already represented by the new identified row - never twice.
            continue
        else:
            anonymous.append(row)
            totals["missing_id_rows"] += 1
    for row in list(latest.values()) + anonymous:
        state = str(row.get("state", "")).lower()
        amount = _nonneg(row.get("amount"))
        # `adjusted` is an EVENT, not a settlement state. Its bucket follows the
        # last verified settlement in that commission's history: pending 100k ->
        # adjusted 80k stays pending; paid 200k -> adjusted 150k stays paid.
        bucket = state
        if state == "adjusted":
            cid = row.get("commission_id")
            hist = [str(r.get("state", "")).lower() for r in ledger_rows
                    if r and r.get("commission_id") == cid]
            settled = [s for s in hist if s in CONFIRMED_STATES]
            bucket = settled[-1] if settled else "pending"
            totals["adjustments"] = totals.get("adjustments", 0) + 1
        if bucket in totals:
            totals[bucket] += amount
        else:
            totals["ignored"] += 1
        if not row.get("commission_id"):
            totals["unreconciled_amount"] += amount
            if bucket in ("confirmed", "paid"):
                totals["unreconciled_confirmed"] += amount
    # Refunded/cancelled are excluded from revenue; reported separately.
    totals["confirmed_total"] = totals["confirmed"] + totals["paid"]
    totals["verified_confirmed"] = max(totals["confirmed_total"] - totals["unreconciled_confirmed"], 0.0)
    totals["net_confirmed"] = totals["verified_confirmed"]
    totals["forecast_total"] = totals["forecast"] + totals["pending"]
    return totals


COST_BUCKETS = ("gemini", "sample_product", "ads", "content_production", "other")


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
