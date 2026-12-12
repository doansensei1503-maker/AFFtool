from app.decision_report import decision_report


def test_decision_report_is_evidence_grounded_and_offline():
    r = decision_report({"name": "P", "price": 990000, "commission_rate": 12,
                         "data_status": "manual", "permission_status": "unknown"})
    assert r["ai_used"] is False
    assert r["action"] in ("RESEARCH_MORE", "WATCHLIST", "TEST", "REJECT", "PAUSE", "SCALE_WITH_APPROVAL")
    assert r["action"] != "nên bán"
    assert "permission_not_verified" in r["compliance"]["reasons"] or r["compliance"]["permission_verified"] is False
    assert r["evidence_status"] == "NO_ORDER_EVIDENCE"
    assert r["proposed_experiment"]["hypothesis"] is None  # no ungrounded experiment


def test_decision_report_rejects_blocked_product():
    r = decision_report({"name": "P", "price": 100000, "commission_rate": 10,
                         "permission_status": "denied", "data_status": "real"})
    assert r["action"] == "REJECT"
    assert any("permission_denied" in x for x in r["risks"])


def test_decision_report_high_score_without_order_evidence_is_test_only():
    r = decision_report({"name": "P", "price": 990000, "commission_rate": 20,
                         "sales_volume": 8000, "review_count": 1500, "rating": 4.8,
                         "purchase_intent": 0.9, "content_opportunity": 0.8,
                         "competition_level": 0.2, "seller_trust": 0.9,
                         "commission_stability": 0.8, "confidence": 0.9,
                         "data_status": "real", "permission_status": "granted"})
    assert r["action"] == "TEST"  # never SCALE without verified order evidence
