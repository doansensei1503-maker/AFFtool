"""Product Opportunity Score (0-100) - pure, testable heuristic.

Initial weights (adjustable per call via `weights=`; NOT a revenue forecast):
    demand (market need) .... 25%
    profit potential ....... 20%
    quality (reviews/risk) . 20%
    content opportunity .... 15%
    competition advantage .. 10%
    seller/product trust ... 10%

Assumptions (explicit, not hidden):
- return_risk is a 0..1 fraction of orders that come back. When it is missing
  we assume 0.2 (20%) for scoring ONLY - the assumption is reported in
  `assumptions` so it is never mistaken for verified data.

Missing inputs are NOT invented: each missing component is skipped and the
remaining weights are renormalised. Two separate quality factors are reported:
- `completeness` (0..1): how much of the total weight had data.
- `reliability`  (0..1): provenance quality x stated confidence.
`confidence` = completeness x reliability.
"""
from __future__ import annotations

import math

WEIGHTS = {
    "demand": 0.25,
    "profit": 0.20,
    "quality": 0.20,
    "content": 0.15,
    "competition": 0.10,
    "trust": 0.10,
}
# Kept for older callers/tests that inspect the `conversion` diagnostic.
LEGACY_COMPONENT_KEYS = ("conversion", "stability")

REQUIRED = ("name",)

# Essential evidence before a product may be labelled high_opportunity.
ESSENTIAL_FOR_HIGH = ("profit", "demand", "trust")

DEFAULT_RETURN_RISK = 0.2


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _num(value):
    """Finite float or None. Rejects None, bool, NaN, Infinity, non-numeric."""
    try:
        if value is None or isinstance(value, bool):
            return None
        v = float(value)
        if not math.isfinite(v):  # NaN or +/-Infinity
            return None
        return v
    except (TypeError, ValueError):
        return None


def _norm01(value):
    """Accept only 0..1 inputs; out-of-range values are treated as missing."""
    v = _num(value)
    return v if v is not None and 0.0 <= v <= 1.0 else None


def _norm_risk(value):
    """Return risk in 0..1 or None. Out-of-range values are NOT silently clamped
    to a 'safe' value: a 1.5 return_risk is treated as missing (unknown)."""
    v = _num(value)
    if v is None or not (0.0 <= v <= 1.0):
        return None
    return v


def profit_component(price, commission_rate, commission_amount, return_risk, assumptions=None):
    """Normalised profit potential: expected commission per sale after risk."""
    price = _num(price)
    commission_rate = _num(commission_rate)
    commission_amount = _num(commission_amount)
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
    risk = _norm_risk(return_risk)
    if risk is None:
        risk = DEFAULT_RETURN_RISK
        if assumptions is not None:
            assumptions.append(f"return_risk_missing_assumed_{DEFAULT_RETURN_RISK}")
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


def quality_component(rating, return_risk) -> float | None:
    """Observed product quality signals only: rating and verified return risk."""
    signals = []
    r = _num(rating)
    if r is not None and 0 <= r <= 5:
        signals.append(r / 5)
    risk = _num(return_risk)
    if risk is not None and 0 <= risk <= 1:
        signals.append(1.0 - risk)
    return sum(signals) / len(signals) if signals else None


def resolve_weights(overrides: dict | None = None) -> dict:
    """Return normalised weights; only known heuristic factors are accepted."""
    raw = dict(WEIGHTS)
    if overrides:
        for k in WEIGHTS:
            v = _num(overrides.get(k))
            if v is not None and v > 0:
                raw[k] = v
    total = sum(raw.values())
    return {k: round(v / total, 6) for k, v in raw.items()}


def score_product(p: dict, weights: dict | None = None) -> dict:
    """Return {'score', 'confidence', 'completeness', 'reliability', 'components', 'assumptions'}."""
    assumptions: list[str] = []
    competition = _num(p.get("competition_level"))

    components = {
        "profit": profit_component(p.get("price"), p.get("commission_rate"),
                                   p.get("commission_amount"), p.get("return_risk"), assumptions),
        "demand": demand_component(p.get("sales_volume"), p.get("review_count"), p.get("rating")),
        "quality": quality_component(p.get("rating"), p.get("return_risk")),
        "content": _norm01(p.get("content_opportunity")),
        # Lower competition = higher advantage.
        "competition": (1.0 - _clamp(competition)) if competition is not None else None,
        "trust": _norm01(p.get("seller_trust")),
        # Diagnostics kept for older callers; not part of the 6-factor score.
        "conversion": _norm01(p.get("purchase_intent")),
        "stability": _norm01(p.get("commission_stability")),
    }
    active_weights = resolve_weights(weights)

    available = {k: v for k, v in components.items() if v is not None and k in active_weights}
    if not available:
        return {"score": None, "confidence": 0.0, "completeness": 0.0, "reliability": 0.0,
                "components": components, "assumptions": assumptions}

    total_weight = sum(active_weights[k] for k in available)
    raw = sum(components[k] * active_weights[k] for k in available) / total_weight

    # Two distinct quality factors.
    completeness = total_weight  # how much of the weight had data
    status = (p.get("data_status") or "manual").lower()
    provenance = DATA_STATUS_QUALITY.get(status, 0.6)
    stated = _norm01(p.get("confidence"))
    stated = 0.5 if stated is None else stated
    reliability = provenance * stated
    confidence = completeness * reliability

    return {
        "score": round(raw * 100, 1),
        "confidence": round(_clamp(confidence), 3),
        "completeness": round(_clamp(completeness), 3),
        "reliability": round(_clamp(reliability), 3),
        "components": {k: (round(v, 3) if v is not None else None) for k, v in components.items()},
        "assumptions": assumptions,
        "weights_used": active_weights,
        "formula": "heuristic weighted sum; no revenue forecast",
    }


def rank_products(products: list[dict]) -> dict:
    """Evidence-gated ranking. A score alone never makes a recommendation.

    Returns two explicit tiers plus invalid/out-of-range values. Scores are
    heuristic relative ranks, never revenue forecasts.
    """
    def in_range(p, field, lo, hi):
        v = p.get(field)
        return isinstance(v, (int, float)) and lo <= v <= hi

    sufficient, insufficient, invalid = [], [], []
    for p in products:
        s = score_product(p)
        bad = (not in_range(p, "price", 0, 10**12)
               or not in_range(p, "commission_rate", 0, 100)
               or (p.get("rating") is not None and not in_range(p, "rating", 0, 5))
               or (p.get("confidence") is not None and not in_range(p, "confidence", 0, 1)))
        if bad:
            invalid.append(p)
            continue
        comps = s.get("components") or {}
        evidence_ok = (s.get("completeness", 0) >= 0.7 and s.get("confidence", 0) >= 0.5
                       and all(comps.get(k) is not None for k in ESSENTIAL_FOR_HIGH))
        (sufficient if evidence_ok else insufficient).append((p, s))
    key = lambda x: (x[1]["score"] is None, -(x[1]["score"] or 0))
    return {"sufficient": sorted(sufficient, key=key),
            "insufficient": sorted(insufficient, key=key),
            "invalid": invalid}


LABELS = (
    (75.0, "high_opportunity"),
    (55.0, "test_required"),
    (35.0, "monitor"),
)


def classify(score, confidence, components=None) -> str:
    """Classify a score. high_opportunity requires essential evidence."""
    if score is None or confidence is None or confidence < 0.3:
        return "insufficient_data"
    essential_ok = True
    if components is not None:
        essential_ok = all(components.get(k) is not None for k in ESSENTIAL_FOR_HIGH)
    for threshold, label in LABELS:
        if score >= threshold:
            if label == "high_opportunity" and not essential_ok:
                return "test_required"  # downgrade: missing essential evidence
            return label
    return "reject"


PERMISSION_BLOCKED = {"denied", "prohibited", "revoked", "expired"}
PERMISSION_OK = {"granted", "allowed", "approved", "affiliate"}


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
    return {"passed": not reasons, "reasons": reasons,
            "permission_verified": permission in PERMISSION_OK}


def promotable(p: dict, score_result: dict | None = None) -> bool:
    """True only if compliance passes AND promotion permission is verified."""
    gate = compliance_gate(p)
    if not gate["passed"] or not gate["permission_verified"]:
        return False
    if score_result is not None:
        return classify(score_result["score"], score_result["confidence"],
                        score_result["components"]) != "insufficient_data"
    return True
