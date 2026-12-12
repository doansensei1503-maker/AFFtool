"""AI Business Operator - the decision layer of AFFtool.

Everything here is computed in CODE from real stored data (finance service,
action center tasks, performance rows). The optional AI call only EXPLAINS the
already-computed facts; it can never invent numbers or claim an action was
performed. When AI is unavailable the report is still fully usable.

Business goal served: MAXIMIZE VERIFIED NET PROFIT PER WORKING HOUR.
"""
from __future__ import annotations

import json


def _row(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else {}


def _rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _num(x) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if v == v and v not in (float("inf"), float("-inf")) else 0.0


def daily_plan(conn, tasks: list, finance: dict) -> dict:
    """Today's prioritized plan from persisted tasks + real finance.

    Each item carries action, reason, supporting data, confidence, impact,
    effort and risk so the user can judge it - never a bare opinion.
    """
    items = []
    prio = {"cao": 0, "trung bình": 1, "thấp": 2}

    def add(action, reason, data, confidence, impact, effort, risk, next_step):
        items.append({"action": action, "reason": reason, "supporting_data": data,
                      "source": "action_center+finance", "confidence": confidence,
                      "expected_impact": impact, "estimated_effort": effort,
                      "risk": risk, "next_step": next_step})

    fin = finance.get("commission", {})
    if fin.get("missing_id_rows"):
        add("Đối soát hoa hồng thiếu ID",
            f"{fin['missing_id_rows']} dòng chưa có commission_id – chưa thể tính là doanh thu xác minh",
            {"missing_id_rows": fin["missing_id_rows"],
             "unreconciled_amount": fin.get("unreconciled_amount", 0)},
            "cao", "Tăng doanh thu được xác minh, giảm sai lệch báo cáo", "thấp",
            "Có thể đối soát sai giao dịch nếu nhập sai ID",
            "Mở Finance Center → Đối soát giao dịch cũ")
    if (finance.get("profit_before_tax") or 0) < 0:
        add("Kiểm tra chi phí đang vượt doanh thu",
            f"Lợi nhuận trước thuế âm: {finance.get('profit_before_tax')}",
            {"profit_before_tax": finance.get("profit_before_tax"),
             "costs_total": finance.get("costs", {}).get("total")},
            "cao", "Tránh tiếp tục đốt chi phí không hiệu quả", "trung bình",
            "Cắt chi phí đúng chỗ cần dữ liệu per-video",
            "Xem Finance Center → Cost Management, lọc theo sản phẩm")
    for t in sorted(tasks, key=lambda x: prio.get(x.get("priority"), 3))[:8]:
        add(t.get("name"), t.get("reason") or "", {"task_key": t.get("task_key"),
                                                  "priority": t.get("priority"),
                                                  "product": t.get("product")},
            "cao" if t.get("priority") == "cao" else "trung bình",
            "Hoàn thành việc đang chặn tiến độ", f"{t.get('est_minutes', 15)} phút",
            "Thấp", t.get("next_action") or "Mở màn hình tương ứng")
    return {"generated_from": "code (action tasks + finance)", "items": items,
            "ai_available": None}


def weekly_review(conn, since: str | None, until: str | None = None) -> dict:
    """Real period facts. Missing data stays None - never faked.

    Revenue here is ACCRUAL revenue inside the window (state changes), costs
    are events inside the window, so "lợi nhuận tuần này" never includes money
    confirmed last month. Content ranking is scoped to snapshots recorded
    INSIDE the period.
    """
    from app.finance import portfolio_finance
    cur = portfolio_finance(conn, since, until)
    profit = cur["profit_before_tax"]
    hours = cur["hours_logged"]
    conds, params = [], []
    if since:
        conds.append("p.recorded_at>=?")
        params.append(since)
    if until:
        conds.append("p.recorded_at<?")
        params.append(until)
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    base = f"""SELECT p.content_item_id, p.views, p.clicks, p.orders, p.commission
               FROM content_performance p
               JOIN (SELECT content_item_id, MAX(id) AS mid FROM content_performance
                     GROUP BY content_item_id) latest ON p.id = latest.mid{where}"""
    best_content = _rows(conn, base + " ORDER BY p.commission DESC LIMIT 5", tuple(params))
    worst_content = _rows(conn, base + " ORDER BY p.commission ASC LIMIT 5", tuple(params))
    decisions = _rows(conn, "SELECT id, action, status, expected_impact, created_at, measured_result "
                            "FROM operator_decisions ORDER BY id DESC LIMIT 10")
    return {
        "period_since": since,
        "period_until": until,
        "content_scoped_to_period": bool(since),
        "accrual_revenue": cur["accrual_revenue"],
        "cash_received": cur["cash_received"],
        "profit_before_tax": profit,
        "verified_commission_position": cur["commission"]["net_confirmed"],
        "pending_commission_position": cur["commission"]["forecast_total"],
        "costs_total": cur["costs"]["total"],
        "hours_logged": hours,
        "undated_hours": cur["undated_hours"],
        "profit_per_hour": cur["profit_per_hour"],
        "best_content": best_content,
        "worst_content": worst_content,
        "recent_ai_decisions": decisions,
        "lessons": _lessons(cur, best_content, worst_content),
    }


def _lessons(fin: dict, best: list, worst: list) -> list:
    out = []
    if fin.get("profit_per_hour") is None:
        out.append("Chưa ghi nhận giờ làm việc – chưa tính được lợi nhuận/giờ.")
    if best and _num(best[0].get("commission")) > 0:
        out.append(f"Nội dung #{best[0]['content_item_id']} đóng góp hoa hồng cao nhất – "
                   "nhân rộng góc tiếp cận tương tự.")
    if worst and _num(worst[0].get("views")) > 0 and _num(worst[0].get("commission")) == 0:
        out.append(f"Nội dung #{worst[0]['content_item_id']} có views nhưng 0 hoa hồng – "
                   "kiểm tra hook/CTA/chuyển đổi.")
    if fin["commission"].get("missing_id_rows"):
        out.append("Còn giao dịch chưa đối soát – số liệu doanh thu có thể thấp hơn thực tế.")
    return out


def operator_prompt(facts: dict) -> str:
    return (
        "Bạn là AI Business Operator của AFFtool (thương hiệu Món Đáng Mua).\n"
        "Dưới đây là SỐ LIỆU ĐÃ TÍNH BẰNG CODE. Không được tạo số mới, không được bịa dữ liệu.\n"
        f"{json.dumps(facts, ensure_ascii=False)}\n\n"
        "Chỉ giữ vai trò giải thích & ưu tiên. Trả lời CHỈ bằng JSON hợp lệ:\n"
        '{"summary": "1-3 câu tóm tắt tuần",\n'
        ' "top_priority": "việc quan trọng nhất",\n'
        ' "why": "lý do dựa trên số liệu trên",\n'
        ' "next_week_plan": ["3-5 việc cụ thể"],\n'
        ' "risks": ["rủi ro cần lưu ý"]}\n'
        "Không tuyên bố đã thực hiện hành động nào. Trả lời bằng tiếng Việt."
    )
