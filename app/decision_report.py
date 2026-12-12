"""Code-first, evidence-grounded product decision report (Directive 018, Phase 06.4).

No AI, no invented numbers. Every conclusion is derived from stored data plus
explicit assumptions. Labels are deliberately operational (RESEARCH MORE, TEST,
...) instead of the unsupported "nên bán".
"""
from __future__ import annotations

from app.scoring import classify, compliance_gate, score_product
from app.profit import break_even_point


def decision_report(product: dict, finance: dict | None = None) -> dict:
    p = product or {}
    s = score_product(p)
    gate = compliance_gate(p)
    cls = classify(s["score"], s["confidence"], s["components"])
    fin = finance or {}
    missing = [k for k, v in s["components"].items() if v is None]
    if not p.get("price"):
        missing.append("price")
    if not p.get("commission_rate") and not p.get("commission_amount"):
        missing.append("commission_rate")

    strengths, risks = [], []
    if s["components"].get("profit") is not None:
        strengths.append(f"Lợi nhuận mỗi đơn ước tính: {round(s['components']['profit'] * 200_000):,}₫ (has evidence)")
    if s["components"].get("demand") is not None:
        strengths.append("Có tín hiệu nhu cầu (doanh số/review/rating) từ dữ liệu đã lưu")
    if s["components"].get("trust") is None:
        risks.append("Chưa có bằng chứng độ tin cậy người bán")
    if s["components"].get("conversion") is None:
        risks.append("Chưa có tín hiệu ý định mua / conversion")
    if p.get("data_status") == "manual":
        risks.append("Dữ liệu nhập thủ công, chưa xác minh độc lập")
    if p.get("data_status") == "mock":
        risks.append("Dữ liệu MOCK — không được dùng làm bằng chứng quyết định")
    for reason in gate["reasons"]:
        risks.append(f"Compliance: {reason}")

    verified = float(fin.get("confirmed_commission") or fin.get("net_confirmed") or 0)
    confirmed_orders = int(fin.get("confirmed_orders") or fin.get("orders") or 0)
    if confirmed_orders <= 0 and verified <= 0:
        evidence_status = "NO_ORDER_EVIDENCE"
    else:
        evidence_status = "HAS_ORDER_EVIDENCE"

    # Action label: business-safe, never "should sell" without verification.
    if not gate["passed"]:
        action = "REJECT"
    elif cls == "insufficient_data" or s["confidence"] < 0.3:
        action = "RESEARCH_MORE"
    elif not gate["permission_verified"]:
        action = "RESEARCH_MORE"
    elif cls == "high_opportunity":
        action = "SCALE_WITH_APPROVAL" if evidence_status == "HAS_ORDER_EVIDENCE" else "TEST"
    elif cls == "test_required":
        action = "TEST"
    elif cls == "monitor":
        action = "WATCHLIST"
    else:
        action = "PAUSE"

    break_even = break_even_point(
        (fin.get("costs_total") or 0) if isinstance(fin, dict) else 0,
        (p.get("price") or 0) * (p.get("commission_rate") or 0) / 100
        if p.get("price") and p.get("commission_rate") else 0,
    )
    return {
        "action": action,
        "opportunity_score": s["score"],
        "class": cls,
        "data_confidence": s["confidence"],
        "compliance": gate,
        "evidence_status": evidence_status,
        "strengths": strengths,
        "risks": risks,
        "missing_information": missing,
        "score_components": s["components"],
        "assumptions": s["assumptions"],
        "profit_scenario": {
            "verified_revenue": verified,
            "confirmed_orders": confirmed_orders,
            "break_even_orders_with_current_costs": break_even,
            "note": "Dự phóng không phải dữ liệu quan sát; thiếu input → UNKNOWN",
        },
        "proposed_experiment": {
            "hypothesis": "Hook/angle mới cải thiện CTR cho sản phẩm này" if action == "TEST" else None,
            "success_criteria": "Tăng CTR so với baseline cùng sản phẩm trong cùng kỳ" if action == "TEST" else None,
            "stop_criteria": "Dừng khi chi phí vượt ngân sách đã duyệt hoặc có phản hồi tiêu cực" if action == "TEST" else None,
        },
        "ai_used": False,
    }
