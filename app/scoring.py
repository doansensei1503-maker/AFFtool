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
remaining weights are renormalised. `confidence` is a data-quality factor
(0..1): it combines weight coverage with provenance quality, so a product
scored from mock or low-quality data is clearly less certain.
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
        if value is None or isinstance(value, bool):
            return None
        v = float(value)
        if v != v:  # NaN
            return None
        return v
    except (TypeError, ValueError):
        return None


def _norm01(value):
    """Accept only 0..1 inputs; out-of-range values are treated as missing."""
    v = _num(value)
    return v if v is not None and 0.0 <= v <= 1.0 else None


def profit_component(price, commission_rate, commission_amount, return_risk):
    """Normalised profit potential: expected commission per sale after risk."""
    price = _num(price)
    commission_rate = _num(commission_rate)
    commission_amount = _num(commission_amount)
    return_risk = _num(return_risk)
    if price is not None and price < 0:
        price = None
    if commission_rate is not None and not (0 <= commission_rate <= 100):
        commission_rate = None
    if commission_amount is not None and commission_amount < 0:
        commission_amount = None
    if commission_amount is not None:
        per_sale = commission_amount
    elif price is not None and commission_rate is not None:
        per_sale = price * commission_rate / 100.0
    else:
        return None
    risk = _norm01(return_risk) if return_risk is not None else 0.2
    expected = per_sale * (1 - risk)
    # 200k VND expected per sale ~= strong; saturates above that.
    return _clamp(expected / 200_000.0)


def demand_component(sales_volume, review_count, rating):
    parts = []
    sales_volume = _num(sales_volume)
    review_count = _num(review_count)
    rating = _num(rating)
    if sales_volume is not None and sales_volume >= 0:
        parts.append(_clamp(sales_volume / 5000.0))
    if review_count is not None and review_count >= 0:
        parts.append(_clamp(review_count / 1000.0))
    if rating is not None and 0 <= rating <= 5:
        parts.append(_clamp((rating - 3.0) / 2.0))
    if not parts:
        return None
    return sum(parts) / len(parts)


DATA_STATUS_QUALITY = {"real": 1.0, "manual": 0.8, "mock": 0.25}


def score_product(p: dict) -> dict:
    """Return {'score': float|None, 'confidence': float, 'components': {...}}."""
    competition = _num(p.get("competition_level"))

    components = {
        "profit": profit_component(p.get("price"), p.get("commission_rate"),
                                   p.get("commission_amount"), p.get("return_risk")),
        "demand": demand_component(p.get("sales_volume"), p.get("review_count"), p.get("rating")),
        "conversion": _norm01(p.get("purchase_intent")),
        "content": _norm01(p.get("content_opportunity")),
        # Lower competition = higher advantage.
        "competition": (1.0 - _clamp(competition)) if competition is not None else None,
        "trust": _norm01(p.get("seller_trust")),
        "stability": _norm01(p.get("commission_stability")),
    }

    available = {k: v for k, v in components.items() if v is not None}
    if not available:
        return {"score": None, "confidence": 0.0, "components": components}

    total_weight = sum(WEIGHTS[k] for k in available)
    raw = sum(components[k] * WEIGHTS[k] for k in available) / total_weight

    # Confidence = weight coverage x provenance quality x stated confidence.
    status = (p.get("data_status") or "manual").lower()
    provenance = DATA_STATUS_QUALITY.get(status, 0.6)
    stated = _norm01(p.get("confidence"))
    stated = 0.5 if stated is None else stated
    confidence = total_weight * provenance * stated

    return {
        "score": round(raw * 100, 1),
        "confidence": round(_clamp(confidence), 3),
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


PERMISSION_BLOCKED = {"denied", "prohibited", "revoked", "expired"}


def compliance_gate(p: dict) -> dict:
    """Block products that must not be promoted regardless of score."""
    reasons = []
    status = (p.get("data_status") or "").lower()
    permission = (p.get("permission_status") or "").lower()
    if permission in PERMISSION_BLOCKED:
        reasons.append(f"permission_{permission}")
    if status == "mock":
        reasons.append("mock_data_not_promotable")
    price = _num(p.get("price"))
    if price is not None and price < 0:
        reasons.append("invalid_price")
    rate = _num(p.get("commission_rate"))
    if rate is not None and not (0 <= rate <= 100):
        reasons.append("invalid_commission_rate")
    return {"passed": not reasons, "reasons": reasons}
