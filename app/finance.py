"""Financial Service - the SINGLE source of truth for money.

Three DISTINCT views, never mixed (Directive 017 §1.1):

1. CURRENT POSITION  - value of every commission at its latest state. This is
   "where the money stands now", independent of any reporting window.
2. ACCRUAL FLOW      - how VERIFIED revenue changed INSIDE a window: new
   confirmations (+), reductions/refunds (-), computed from each commission's
   state before vs after the event, never by re-reading only in-window rows.
3. CASH FLOW         - money actually received (paid) or returned (refunded/
   cancelled after payment) inside a window.

Costs come ONLY from cost_events (table cost_entries), each with its own
incurrence timestamp. Performance snapshots are measurements, not cost rows:
video costs are captured ONCE as events when the number is first entered.
"""
from __future__ import annotations

import math

from app.profit import commission_totals, cost_totals, metrics
from app.timeutil import iso, now_dt, overlap_minutes, parse_ts, resolve_period

# `adjusted` is an EVENT, not a settlement state. It keeps the bucket of the
# last verified settlement in that commission's history (see
# app.profit.commission_totals), so it must be handled per-row, not globally.
CONFIRMED = ("confirmed", "paid", "adjusted")
PAID = ("paid", "adjusted")


def _rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _row(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else {}


def _nonneg(x) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) else 0.0


# --------------------------------------------------------------------------
# work time
# --------------------------------------------------------------------------
def hours_in_period(conn, since: str | None, until: str | None = None) -> float:
    """Working hours OVERLAPPING [since, until), from individually dated rows.

    A session 23:00->01:00 contributes one hour to each day it touches.
    Sessions without timestamps (legacy experiments.hours_spent) are never
    spliced into a window - they are reported separately as undated.
    """
    since = since or "1970-01-01T00:00:00+00:00"
    until = until or "9999-12-31T23:59:59+00:00"
    total = 0.0
    for r in _rows(conn, "SELECT started_at, ended_at, duration_minutes FROM work_sessions "
                         "WHERE started_at < ? AND ended_at > ?", (until, since)):
        ov = overlap_minutes(r["started_at"], r["ended_at"], since, until)
        if ov <= 0:
            continue
        try:
            full = float(r["duration_minutes"] or 0)
        except (TypeError, ValueError):
            full = 0.0
        span = overlap_minutes(r["started_at"], r["ended_at"], "1970-01-01T00:00:00+00:00",
                               "9999-12-31T23:59:59+00:00")
        # duration_minutes may be edited; scale overlap proportionally only
        # when it disagrees with the timestamps.
        total += ov * (full / span) if span and full else ov
    return round(total / 60.0, 4)


def undated_hours(conn) -> float:
    """Legacy experiments.hours_spent with no date - reported, never attributed."""
    h = _row(conn, "SELECT COALESCE(SUM(hours_spent),0) h FROM experiments "
                   "WHERE COALESCE(hours_spent,0) > 0").get("h") or 0
    return round(float(h), 4)


# --------------------------------------------------------------------------
# commission identity + flows
# --------------------------------------------------------------------------
def _identity(row: dict) -> str:
    """Stable key: platform-scoped when the platform is known.

    Platforms may reuse the same commission id, so identity is
    'platform:account:commission_id'. Legacy rows without an id keep their
    ledger row id so they are never merged with anything else.
    """
    cid = (row.get("commission_id") or "").strip()
    if not cid:
        return f"ledger:{row.get('id')}"
    plat = (row.get("platform") or "").strip().lower()
    acct = (row.get("account") or "").strip().lower()
    return f"{plat}:{acct}:{cid}"


def _recognized(state: str, amount: float) -> float:
    """Revenue recognized in the CURRENT POSITION for one state."""
    state = (state or "").lower()
    if state in CONFIRMED:
        return _nonneg(amount)
    return 0.0


def commission_position(conn) -> dict:
    """CURRENT POSITION: every commission at its latest state (all history)."""
    ledger = _rows(conn, """SELECT l.*, p.platform AS product_platform
                            FROM commission_ledger l
                            LEFT JOIN experiments e ON e.id=l.experiment_id
                            LEFT JOIN products p ON p.id=e.product_id
                            ORDER BY l.id""")
    latest: dict[str, dict] = {}
    anonymous: list[dict] = []
    for r in ledger:
        r = {**r, "platform": r.get("platform") or r.get("product_platform")}
        if r.get("superseded_by"):
            continue
        if r.get("commission_id"):
            latest[_identity(r)] = r
        else:
            anonymous.append(r)
    states = {}
    for key, v in latest.items():
        state = str(v.get("state", "")).lower()
        amount = _nonneg(v.get("amount"))
        if state == "adjusted":
            # Adjustment event: settle bucket from the last verified state in
            # this commission's history; a confirmed 100k -> adjusted 80k is
            # still 80k of verified revenue (the corrected amount).
            hist = [str(r.get("state", "")).lower() for r in ledger
                    if r.get("commission_id") and _identity(r) == key]
            settled = [s for s in hist if s in CONFIRMED]
            state = settled[-1] if settled else "pending"
        states[key] = {"state": state, "amount": amount, "id": v["id"]}
    # Single source of truth: app.profit.commission_totals handles adjustment
    # events (bucket follows the last verified settlement) and dedupe.
    # Single source of truth: pass the full append-only history so adjustment
    # events can resolve against their earlier verified settlement.
    totals = commission_totals(ledger)
    totals["_state_map"] = states
    return totals


def _ledger_series(conn) -> dict[str, list[dict]]:
    """Identity -> ordered history rows (append-only order by id)."""
    rows = _rows(conn, """SELECT l.*, p.platform AS product_platform
                          FROM commission_ledger l
                          LEFT JOIN experiments e ON e.id=l.experiment_id
                          LEFT JOIN products p ON p.id=e.product_id
                          ORDER BY l.id""")
    series: dict[str, list[dict]] = {}
    for r in rows:
        r = {**r, "platform": r.get("platform") or r.get("product_platform")}
        series.setdefault(_identity(r), []).append(r)
    return series


def period_flows(conn, since: str | None, until: str | None = None) -> dict:
    """ACCRUAL + CASH flows for a window, from state-before vs state-after.

    For every commission we replay its history and only count the CHANGE that
    happened inside the window, so confirmed(month 1) -> paid(month 2) adds 0
    revenue in month 2 while cash increases by the paid amount.
    """
    since = since or "1970-01-01T00:00:00+00:00"
    until = until or "9999-12-31T23:59:59+00:00"
    s_dt, u_dt = parse_ts(since), parse_ts(until)
    accrual = {"new_confirmed": 0.0, "adjustments": 0.0, "reductions": 0.0, "net": 0.0,
               "unreconciled_new_confirmed": 0.0, "unreconciled_reductions": 0.0}
    cash = {"received": 0.0, "refunded": 0.0, "net": 0.0, "unreconciled_received": 0.0}
    changed = 0
    for ident, history in _ledger_series(conn).items():
        prev_rec = 0.0
        prev_state = None
        prev_amount = 0.0
        for r in history:
            if r.get("superseded_by"):
                continue
            if prev_state is None and not r.get("commission_id"):
                prev_rec = 0.0
            state = str(r.get("state", "")).lower()
            amount = _nonneg(r.get("amount"))
            rec = _recognized(state, amount)
            ts = parse_ts(r.get("recorded_at"))
            in_window = bool(ts and s_dt <= ts < u_dt)
            anonymous = not r.get("commission_id")
            if in_window:
                delta = rec - prev_rec
                if abs(delta) > 1e-9:
                    changed += 1
                    # Unreconciled money is reported separately, never as
                    # verified accrual (Directive 016 split, kept in 017).
                    if anonymous:
                        key = "unreconciled_new_confirmed" if delta > 0 else "unreconciled_reductions"
                        accrual[key] += abs(delta)
                    elif prev_state is None:
                        if delta > 0:
                            accrual["new_confirmed"] += delta
                        else:
                            accrual["reductions"] += -delta
                    elif delta > 0:
                        accrual["adjustments"] += delta
                    else:
                        accrual["reductions"] += -delta
                if state == "paid" and prev_state not in PAID:
                    if anonymous:
                        cash["unreconciled_received"] += amount
                    else:
                        cash["received"] += amount
                elif state in ("refunded", "cancelled") and prev_state in PAID:
                    if not anonymous:
                        cash["refunded"] += amount
                elif state == "adjusted" and prev_state == "paid" and amount < prev_amount:
                    # A paid commission corrected downward returns the
                    # difference: cash goes back, accrual reduction is counted
                    # above. Never treat the adjustment as a fresh payment.
                    if not anonymous:
                        cash["refunded"] += prev_amount - amount
            prev_rec, prev_state, prev_amount = rec, state, amount
    accrual["net"] = round(accrual["new_confirmed"] + accrual["adjustments"] - accrual["reductions"], 2)
    for k in ("new_confirmed", "adjustments", "reductions",
              "unreconciled_new_confirmed", "unreconciled_reductions"):
        accrual[k] = round(accrual[k], 2)
    cash["net"] = round(cash["received"] - cash["refunded"], 2)
    for k in ("received", "refunded", "unreconciled_received"):
        cash[k] = round(cash[k], 2)
    return {"accrual": accrual, "cash": cash, "changed_transactions": changed,
            "window": {"since": since, "until": until}}


# --------------------------------------------------------------------------
# costs - single event source
# --------------------------------------------------------------------------
def cost_events(conn, since: str | None = None, until: str | None = None,
                product_id: int | None = None, campaign_id: int | None = None) -> list[dict]:
    sql = "SELECT * FROM cost_entries WHERE 1=1"
    params: list = []
    # Cost windows follow the business event date, NOT the bookkeeping date.
    # A cost incurred in month 1 but recorded in month 2 belongs to month 1;
    # legacy rows without incurred_at fall back to recorded_at.
    event_date = "COALESCE(incurred_at, recorded_at)"
    if since:
        sql += f" AND {event_date}>=?"
        params.append(since)
    if until:
        sql += f" AND {event_date}<?"
        params.append(until)
    if product_id is not None:
        sql += " AND product_id=?"
        params.append(product_id)
    if campaign_id is not None:
        sql += " AND campaign_id=?"
        params.append(campaign_id)
    return _rows(conn, sql + f" ORDER BY {event_date}, id", params)


def _cost_map(events: list[dict]) -> dict:
    m: dict[str, float] = {}
    for e in events:
        bucket = e.get("bucket") or "other"
        m[bucket] = m.get(bucket, 0.0) + _nonneg(e.get("amount"))
    return m


def _warnings(totals: dict) -> list[str]:
    out = []
    if totals.get("missing_id_rows"):
        out.append(f"{totals['missing_id_rows']} dòng hoa hồng thiếu commission_id – cần đối soát.")
    if totals.get("refunded") or totals.get("cancelled"):
        out.append("Có hoa hồng hoàn/hủy – đã loại khỏi doanh thu xác nhận.")
    return out


# --------------------------------------------------------------------------
# public API
# --------------------------------------------------------------------------
def product_finance(conn, product_id: int) -> dict:
    """Full financial picture for one product (all history, all cost events)."""
    ledger = _rows(conn, """SELECT l.*, p.platform AS product_platform
                            FROM commission_ledger l
                            JOIN experiments e ON e.id=l.experiment_id
                            JOIN products p ON p.id=e.product_id
                            WHERE e.product_id=? ORDER BY l.id""", (product_id,))
    latest: dict[str, dict] = {}
    anon: list[dict] = []
    for r in ledger:
        r = {**r, "platform": r.get("product_platform")}
        if r.get("superseded_by"):
            continue
        if r.get("commission_id"):
            latest[_identity(r)] = r
        else:
            anon.append(r)
    # Pass the FULL append-only history: commission_totals decides the latest
    # row per identity and needs the earlier settlement rows to resolve
    # adjustment events (paid 200k -> adjusted 150k stays verified 150k).
    totals = commission_totals(ledger)

    events = cost_events(conn, product_id=product_id)
    cost_map = _cost_map(events)
    ct = cost_totals(cost_map)

    perf = _row(conn, """SELECT COALESCE(SUM(p.clicks),0) c, COALESCE(SUM(p.orders),0) o
                         FROM content_performance p
                         JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                               GROUP BY content_item_id) latest ON p.id=latest.mid
                         WHERE p.content_item_id IN
                         (SELECT id FROM content_items WHERE product_id=?)""", (product_id,))
    m = metrics(clicks=perf.get("c") or 0, orders=perf.get("o") or 0,
                commission_confirmed=totals["net_confirmed"], spend=0.0,
                hours=0.0, costs=cost_map)
    m["profit_per_hour"] = None  # product-level hours need explicit sessions
    return {
        "commission": totals,
        "costs": ct,
        "cost_events_count": len(events),
        "metrics": m,
        "profit_before_tax": m["profit"],
        "undated_hours": undated_hours(conn),
        "warnings": _warnings(totals),
    }


def portfolio_finance(conn, since: str | None = None, until: str | None = None,
                      include_position: bool = True) -> dict:
    """Portfolio view for one window.

    - `commission` = CURRENT POSITION (all history, latest state per identity).
    - `flows`      = accrual + cash changes INSIDE the window.
    - `costs`      = cost events recorded inside the window.
    - `profit_before_tax` uses ACCRUAL revenue inside the window minus costs
      inside the window, so "lợi nhuận kỳ này" never counts last month's money.
    """
    position = commission_position(conn)
    flows = period_flows(conn, since, until)
    events = cost_events(conn, since, until)
    cost_map = _cost_map(events)
    ct = cost_totals(cost_map)
    accrual_revenue = flows["accrual"]["net"]
    profit = round(accrual_revenue - ct["total"], 2)
    hours = hours_in_period(conn, since, until)
    out = {
        "commission": {k: v for k, v in position.items() if k != "_state_map"},
        "unreconciled": {"accrual": flows["accrual"]["unreconciled_new_confirmed"]
                         - flows["accrual"]["unreconciled_reductions"],
                         "cash": flows["cash"]["unreconciled_received"],
                         "note": "Tiền chưa có commission_id: hiển thị riêng, không tính vào doanh thu xác minh."},
        "flows": flows,
        "costs": ct,
        "cost_events_count": len(events),
        "accrual_revenue": accrual_revenue,
        "cash_received": flows["cash"]["received"],
        "profit_before_tax": profit,
        "hours_logged": hours,
        "hours_source": "work_sessions",
        "undated_hours": undated_hours(conn),
        "profit_per_hour": round(profit / hours, 2) if hours else None,
        "warnings": _warnings(position),
        "window": {"since": since, "until": until},
    }
    if include_position:
        out["position"] = {
            "verified": position["verified_confirmed"],
            "pending": position["forecast_total"],
            "unreconciled": position["unreconciled_amount"],
        }
    return out


def campaign_finance(conn, since: str | None = None, until: str | None = None) -> dict:
    """Campaign attribution with guaranteed portfolio reconciliation.

    Revenue/costs attach to a campaign ONLY with evidence (ledger campaign_id
    or experiment.campaign_id; cost_entries.campaign_id). Everything else is
    reported once under `unallocated`. The sum of campaign rows + unallocated
    EQUALS the portfolio totals for the same window.
    """
    camps = _rows(conn, "SELECT id, name, status, product_id, affiliate_link_id FROM campaigns ORDER BY id")
    exp_campaign = {r["id"]: r["campaign_id"] for r in
                    _rows(conn, "SELECT id, campaign_id FROM experiments")}
    series = _ledger_series(conn)
    s_dt, u_dt = parse_ts(since or "1970-01-01T00:00:00+00:00"), parse_ts(until or "9999-12-31T23:59:59+00:00")

    def row_campaign(r: dict):
        camp = r.get("campaign_id")
        if camp is None and r.get("experiment_id") in exp_campaign:
            camp = exp_campaign[r["experiment_id"]]
        return camp

    # Accrual delta per campaign, replaying each identity once.
    rev_by_camp: dict = {}
    rev_unallocated = 0.0
    for ident, history in series.items():
        prev_rec = 0.0
        prev_state = None
        for r in history:
            if r.get("superseded_by"):
                continue
            state = str(r.get("state", "")).lower()
            rec = _recognized(state, _nonneg(r.get("amount")))
            ts = parse_ts(r.get("recorded_at"))
            if ts and s_dt <= ts < u_dt:
                delta = rec - prev_rec
                if abs(delta) > 1e-9:
                    camp = row_campaign(r)
                    if camp is None:
                        rev_unallocated += delta
                    else:
                        rev_by_camp[camp] = rev_by_camp.get(camp, 0.0) + delta
            prev_rec, prev_state = rec, state

    events = cost_events(conn, since, until)
    cost_by_camp: dict = {}
    cost_unallocated = 0.0
    for e in events:
        camp = e.get("campaign_id")
        if camp is None:
            cost_unallocated += _nonneg(e.get("amount"))
        else:
            cost_by_camp[camp] = cost_by_camp.get(camp, 0.0) + _nonneg(e.get("amount"))

    out = {"campaigns": [], "window": {"since": since, "until": until}}
    live_ids = {c["id"] for c in camps}
    for camp in camps:
        rev = round(rev_by_camp.get(camp["id"], 0.0), 2)
        cost = round(cost_by_camp.get(camp["id"], 0.0), 2)
        out["campaigns"].append({**camp, "accrual_revenue": rev, "costs": cost,
                                 "profit_before_tax": round(rev - cost, 2)})
    # A transaction may reference a campaign that was later deleted. Those
    # amounts must still be reported exactly once (under `unallocated`), or
    # campaign totals silently stop matching portfolio_finance().
    for cid, amount in rev_by_camp.items():
        if cid not in live_ids:
            rev_unallocated += amount
    for cid, amount in cost_by_camp.items():
        if cid not in live_ids:
            cost_unallocated += amount
    rev_unallocated = round(rev_unallocated, 2)
    cost_unallocated = round(cost_unallocated, 2)
    out["unallocated"] = {"accrual_revenue": rev_unallocated, "costs": cost_unallocated,
                          "profit_before_tax": round(rev_unallocated - cost_unallocated, 2)}
    out["totals"] = {
        "accrual_revenue": round(sum(c["accrual_revenue"] for c in out["campaigns"]) + rev_unallocated, 2),
        "costs": round(sum(c["costs"] for c in out["campaigns"]) + cost_unallocated, 2),
        "profit_before_tax": round(sum(c["profit_before_tax"] for c in out["campaigns"])
                                   + out["unallocated"]["profit_before_tax"], 2),
    }
    return out


def finance_facts(conn, product_id: int) -> dict:
    """Compact, safe facts for the AI Decision Engine prompt (numbers from code)."""
    f = product_finance(conn, product_id)
    c = f["commission"]
    return {
        "confirmed_commission": c["net_confirmed"],
        "pending_commission": c["forecast_total"],
        "paid": c["paid"],
        "refunded_excluded": c["refunded"],
        "cancelled_excluded": c["cancelled"],
        "costs_total": f["costs"]["total"],
        "costs_by_bucket": {k: v for k, v in f["costs"].items() if k != "total" and v},
        "profit_before_tax": f["profit_before_tax"],
        "roi": f["metrics"]["roi"],
        "sample_ok": f["metrics"]["sample_ok"],
        "currency_note": "VND. Gateway credit USD KHÔNG được cộng vào chi phí VND khi chưa có tỷ giá xác minh.",
    }


__all__ = [
    "campaign_finance", "commission_position", "cost_events", "finance_facts",
    "hours_in_period", "iso", "now_dt", "period_flows", "portfolio_finance",
    "product_finance", "resolve_period", "undated_hours",
]
