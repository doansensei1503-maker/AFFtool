"""Profit metrics - pure functions, testable.

Distinguishes forecast / pending / confirmed / paid commission so we never
count money that has not been confirmed.
"""
from __future__ import annotations

CONFIRMED_STATES = ("confirmed", "paid")


def _safe_div(a, b):
    return a / b if b else 0.0


def metrics(clicks: int, orders: int, commission_confirmed: float,
            commission_pending: float = 0.0, spend: float = 0.0,
            hours: float = 0.0) -> dict:
    revenue = commission_confirmed + spend  # gross contribution before cost
    profit = commission_confirmed - spend
    return {
        "clicks": clicks,
        "orders": orders,
        "ctr_note": "CTR needs impressions; use CVR/EPC here",
        "cvr": round(_safe_div(orders, clicks), 4),
        "epc": round(_safe_div(commission_confirmed, clicks), 2),
        "cpa": round(_safe_div(spend, orders), 2),
        "roi": round(_safe_div(profit, spend), 3) if spend else None,
        "profit": round(profit, 2),
        "profit_per_hour": round(_safe_div(profit, hours), 2) if hours else None,
        "pending": round(commission_pending, 2),
        "gross_contribution": round(revenue, 2),
        "sample_ok": orders >= 10,
    }


def break_even_point(fixed_cost: float, profit_per_order: float):
    if profit_per_order <= 0:
        return None
    return round(fixed_cost / profit_per_order, 1)
