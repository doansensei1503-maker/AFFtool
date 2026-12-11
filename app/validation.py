"""Input validation helpers for numeric/money fields.

Rules (Directive 013 §2.1):
- Reject NaN, +Infinity and -Infinity explicitly (a `< 0` check does NOT catch
  NaN: every comparison with NaN is False, so NaN would silently pass).
- Reject non-numeric values.
- Currency fields must be finite and non-negative.
"""
from __future__ import annotations

import math


class InvalidNumber(ValueError):
    pass


def parse_finite(value, field: str = "value") -> float:
    """Return a finite float or raise InvalidNumber. Rejects bool too."""
    if isinstance(value, bool) or value is None:
        raise InvalidNumber(f"{field} phải là số")
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise InvalidNumber(f"{field} phải là số") from None
    if not math.isfinite(v):
        raise InvalidNumber(f"{field} không được là NaN/Infinity")
    return v


def parse_money(value, field: str = "amount", allow_zero: bool = True) -> float:
    """Finite, non-negative money value (VND)."""
    v = parse_finite(value, field)
    if v < 0:
        raise InvalidNumber(f"{field} không được âm")
    if not allow_zero and v == 0:
        raise InvalidNumber(f"{field} phải lớn hơn 0")
    return v


def parse_count(value, field: str = "count") -> int:
    """Finite, non-negative integer count."""
    v = parse_finite(value, field)
    if v < 0 or v != int(v):
        raise InvalidNumber(f"{field} phải là số nguyên không âm")
    return int(v)
