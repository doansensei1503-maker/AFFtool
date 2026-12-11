"""Product Opportunity Score (0-100) - pure, testable functions.

Weights (initial, to be validated against real data):
    profit potential ...... 25%
    market demand ......... 20%
    conversion potential .. 15%
    content opportunity ... 15%
    competition advantage . 10%
    seller/product trust .. 10%
    commission stability ... 5%

Missing inputs are NOT invented: each missing component is skipped and the
remaining weights are renormalised. A `confidence` factor (0..1) is reported
separately so a product scored from little data is clearly less certain.
"""
from __future__ import annotations

WEIGHTS = {
    "profit": 0.25,
    "demand": 0.20,
    "conversion": 0.15,
    "content": 0.15,
    "competition": 0.10,
    "trust": 0.10,
    "stability": 0.05,
}

REQUIRED = ("name",)


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def profit_component(price, commission_rate, commission_amount, return_risk):
    """Normalised profit potential: expected commission per sale after risk."""
    if commission_amount is not None:
        per_sale = commission_amount
    elif price is not None and commission_rate is not None:
        per_sale = price * commission_rate / 100.0
    else:
        return None
    risk = return_risk if return_risk is not None else 0.2
    expected = per_sale * (1 - _clamp(risk))
    # 200k VND expected per sale ~= strong; saturates above that.
    return _clamp(expected / 200_000.0)


def demand_component(sales_volume, review_count, rating):
    parts = []
    if sales_volume is not None:
        parts.append(_clamp(sales_volume / 5000.0))
    if review_count is not None:
        parts.append(_clamp(review_count / 1000.0))
    if rating is not None:
        parts.append(_clamp((rating - 3.0) / 2.0))
    if not parts:
        return None
    return sum(parts) / len(parts)


def score_product(p: dict) -> dict:
    """Return {'score': float|None, 'confidence': float, 'components': {...}}."""
    price = _num(p.get("price"))
    commission_rate = _num(p.get("commission_rate"))
    commission_amount = _num(p.get("commission_amount"))
    return_risk = _num(p.get("return_risk"))
    sales_volume = _num(p.get("sales_volume"))
    review_count = _num(p.get("review_count"))
    rating = _num(p.get("rating"))
    competition = _num(p.get("competition_level"))
    purchase_intent = _num(p.get("purchase_intent"))
    content_opportunity = _num(p.get("content_opportunity"))
    seller_trust = _num(p.get("seller_trust"))
    commission_stability = _num(p.get("commission_stability"))

    components = {
        "profit": profit_component(price, commission_rate, commission_amount, return_risk),
        "demand": demand_component(sales_volume, review_count, rating),
        "conversion": purchase_intent,
        "content": content_opportunity,
        # Lower competition = higher advantage.
        "competition": (1.0 - _clamp(competition)) if competition is not None else None,
        "trust": seller_trust,
        "stability": commission_stability,
    }

    available = {k: v for k, v in components.items() if v is not None}
    if not available:
        return {"score": None, "confidence": 0.0, "components": components}

    total_weight = sum(WEIGHTS[k] for k in available)
    raw = sum(components[k] * WEIGHTS[k] for k in available) / total_weight
    confidence = total_weight  # share of the full weight model we could fill
    return {
        "score": round(raw * 100, 1),
        "confidence": round(confidence, 2),
        "components": {k: (round(v, 3) if v is not None else None) for k, v in components.items()},
    }


LABELS = (
    (75.0, "high_opportunity"),
    (55.0, "test_required"),
    (35.0, "monitor"),
)


def classify(score, confidence) -> str:
    if score is None or confidence < 0.3:
        return "insufficient_data"
    for threshold, label in LABELS:
        if score >= threshold:
            return label
    return "reject"


def compliance_gate(p: dict) -> dict:
    """Block products that must not be promoted regardless of score."""
    reasons = []
    status = (p.get("data_status") or "").lower()
    permission = (p.get("permission_status") or "").lower()
    if permission in ("denied", "prohibited"):
        reasons.append("permission_denied")
    if status == "mock" and p.get("allow_mock_promotion") is False:
        reasons.append("mock_data")
    return {"passed": not reasons, "reasons": reasons}
