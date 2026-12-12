"""Financial Service - the SINGLE source of truth for money.

Every screen (Profit Analytics, Dashboard, Daily Action Center, AI Decision
Engine) reads money through this module, so they can never disagree.

Rules:
- Commission comes ONLY from the commission ledger (latest state per
  commission_id). We never use SUM(experiments.commission_earned).
- Costs come from manual cost_entries (per product/campaign) PLUS per-video
  costs stored on content_performance rows. A per-video row and a manual entry
  are different rows, so nothing is counted twice; AI usage cost is reported
  separately and is NOT added again if the user already logged it manually.
- All arithmetic happens here in Python, never in the AI prompt.
"""
from __future__ import annotations

import math

from app.profit import commission_totals, cost_totals, metrics


def _rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _row(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else {}


def hours_in_period(conn, since: str | None, until: str | None = None) -> float:
    """DATED working hours inside the period, as decimal hours.

    Only work_sessions count (they have real timestamps). Legacy
    experiments.hours_spent has no date, so it is excluded from period
    reports rather than being silently attributed to an arbitrary window.
    """
    sql = "SELECT COALESCE(SUM(duration_minutes),0) m FROM work_sessions WHERE 1=1"
    params: list = []
    if since:
        sql += " AND started_at>=?"
        params.append(since)
    if until:
        sql += " AND started_at<?"
        params.append(until)
    minutes = _row(conn, sql, params).get("m") or 0
    return round(float(minutes) / 60.0, 4)


def product_finance(conn, product_id: int) -> dict:
    """Full financial picture for one product, computed in code."""
    ledger = _rows(conn, "SELECT * FROM commission_ledger WHERE experiment_id IN "
                         "(SELECT id FROM experiments WHERE product_id=?) ORDER BY id", (product_id,))
    totals = commission_totals(ledger)

    manual = _rows(conn, "SELECT bucket, amount FROM cost_entries WHERE product_id=? ORDER BY id", (product_id,))
    cost_map: dict[str, float] = {}
    for row in manual:
        cost_map[row["bucket"]] = cost_map.get(row["bucket"], 0.0) + float(row["amount"] or 0)

    # content_performance rows are SNAPSHOTS of one video's current state:
    # for each content item only its LATEST row counts (never SUM of history,
    # which would double-count re-entered cumulative numbers).
    video = _rows(conn, """SELECT COALESCE(SUM(p.cost_gemini),0) g,
                                  COALESCE(SUM(p.cost_production),0) p, COALESCE(SUM(p.orders),0) o,
                                  COALESCE(SUM(p.clicks),0) c, COALESCE(SUM(p.commission),0) comm,
                                  COALESCE(SUM(p.hours_spent),0) h
                           FROM content_performance p
                           JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                                 GROUP BY content_item_id) latest ON p.id = latest.mid
                           WHERE p.content_item_id IN
                           (SELECT id FROM content_items WHERE product_id=?)""", (product_id,))[0]
    # Per-video costs are their own rows: add them into their buckets.
    cost_map["gemini"] = cost_map.get("gemini", 0.0) + float(video["g"])
    cost_map["content_production"] = cost_map.get("content_production", 0.0) + float(video["p"])
    ct = cost_totals(cost_map)

    m = metrics(clicks=int(video["c"]), orders=int(video["o"]),
                commission_confirmed=totals["net_confirmed"],
                commission_pending=totals["forecast_total"], spend=0.0,
                hours=float(video["h"]), costs=cost_map)
    return {
        "commission": totals,
        "costs": ct,
        "metrics": m,
        "profit_before_tax": m["profit"],
        "warnings": _warnings(totals),
    }


def _warnings(totals: dict) -> list[str]:
    out = []
    if totals.get("missing_id_rows"):
        out.append(f"{totals['missing_id_rows']} dòng hoa hồng thiếu commission_id – cần đối soát.")
    if totals.get("refunded") or totals.get("cancelled"):
        out.append("Có hoa hồng hoàn/hủy – đã loại khỏi doanh thu xác nhận.")
    return out


def portfolio_finance(conn, since: str | None = None, until: str | None = None) -> dict:
    """Totals across all products (for dashboard / action center).

    since/until (ISO timestamps) scope BOTH sides to the same window: ledger
    rows and cost rows recorded inside it, and DATED work sessions. Nothing is
    estimated; legacy undated hours are never attributed to a window.
    """
    conds, params = [], []
    if since:
        conds.append("recorded_at>=?")
        params.append(since)
    if until:
        conds.append("recorded_at<?")
        params.append(until)
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    all_ledger = _rows(conn, f"SELECT * FROM commission_ledger{where} ORDER BY id", tuple(params))
    totals = commission_totals(all_ledger)
    manual = _rows(conn, f"SELECT bucket, amount FROM cost_entries{where}", tuple(params))
    cost_map: dict[str, float] = {}
    for row in manual:
        cost_map[row["bucket"]] = cost_map.get(row["bucket"], 0.0) + float(row["amount"] or 0)
    vconds = ([f"p.{c}" for c in conds]) if conds else []
    vwhere = (" WHERE " + " AND ".join(vconds)) if vconds else ""
    video = _row(conn, f"""SELECT COALESCE(SUM(p.cost_gemini),0) g,
                                  COALESCE(SUM(p.cost_production),0) p
                           FROM content_performance p
                           JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                                 GROUP BY content_item_id) latest ON p.id = latest.mid
                           {vwhere}""", tuple(params))
    cost_map["gemini"] = cost_map.get("gemini", 0.0) + float(video["g"])
    cost_map["content_production"] = cost_map.get("content_production", 0.0) + float(video["p"])
    ct = cost_totals(cost_map)
    profit = round(totals["net_confirmed"] - ct["total"], 2)
    hours = hours_in_period(conn, since, until)
    return {
        "commission": totals,
        "costs": ct,
        "profit_before_tax": profit,
        "hours_logged": hours,
        "hours_source": "work_sessions",
        "profit_per_hour": round(profit / hours, 2) if hours else None,
        "warnings": _warnings(totals),
    }


def period_start(period: str) -> str | None:
    """ISO start (Asia/Ho_Chi_Minh) for day/week/month/all. None means all time."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone(timedelta(hours=7)))
    if period == "day":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "week":
        start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        return None
    return start.strftime("%Y-%m-%dT%H:%M:%S")


def period_bounds(period: str) -> tuple[str | None, str | None]:
    """(since, until) for a named period or 'YYYY-MM-DD..YYYY-MM-DD' custom range."""
    from datetime import datetime, timedelta, timezone
    tz = timezone(timedelta(hours=7))
    if period and ".." in period:
        a, b = period.split("..", 1)
        try:
            start = datetime.strptime(a, "%Y-%m-%d").replace(tzinfo=tz)
            end = datetime.strptime(b, "%Y-%m-%d").replace(tzinfo=tz) + timedelta(days=1)
            return start.strftime("%Y-%m-%dT%H:%M:%S"), end.strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            return None, None
    since = period_start(period)
    return since, None


def campaign_finance(conn) -> dict:
    """Money attributed to campaigns ONLY - never the whole product again.

    A ledger row belongs to a campaign when its experiment belongs to that
    campaign or the row itself carries campaign_id. Cost entries belong by
    cost_entries.campaign_id. Anything not attributed is reported once in
    'unallocated' (both sides); it is never copied into each campaign.
    """
    camps = _rows(conn, "SELECT id, name, status, product_id, affiliate_link_id FROM campaigns ORDER BY id")
    exp_campaign = {r["id"]: r["campaign_id"] for r in
                    _rows(conn, "SELECT id, campaign_id FROM experiments")}
    campaign_exps: dict = {}
    for exp_id, camp_id in exp_campaign.items():
        if camp_id is not None:
            campaign_exps.setdefault(camp_id, set()).add(exp_id)
    ledger = _rows(conn, "SELECT * FROM commission_ledger ORDER BY id")
    cost_rows = _rows(conn, "SELECT campaign_id, amount FROM cost_entries")

    allocated_ledger: dict = {}
    unallocated_ledger = []
    for row in ledger:
        camp = row.get("campaign_id")
        if camp is None and row.get("experiment_id") in exp_campaign:
            camp = exp_campaign[row["experiment_id"]]
        if camp is None:
            unallocated_ledger.append(row)
        else:
            allocated_ledger.setdefault(camp, []).append(row)

    out = {"campaigns": [], "unallocated": {}}
    total_cost = 0.0
    allocated_cost = 0.0
    for camp in camps:
        t = commission_totals(allocated_ledger.get(camp["id"], []))
        costs = round(sum(float(r["amount"] or 0) for r in cost_rows if r["campaign_id"] == camp["id"]), 2)
        total_cost += costs
        allocated_cost += costs
        out["campaigns"].append({**camp, "commission": t, "costs": costs,
                                 "profit_before_tax": round(t["net_confirmed"] - costs, 2)})
    un_cost = round(sum(float(r["amount"] or 0) for r in cost_rows if r["campaign_id"] is None), 2)
    total_cost += un_cost
    ut = commission_totals(unallocated_ledger)
    out["unallocated"] = {"commission": ut, "costs": un_cost,
                          "profit_before_tax": round(ut["net_confirmed"] - un_cost, 2)}
    out["totals"] = {"allocated_costs": round(allocated_cost, 2), "costs": round(total_cost, 2)}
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


def _finite(x) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) else 0.0
