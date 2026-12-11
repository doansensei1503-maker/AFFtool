"""Privacy redaction for customer review text.

IMPORTANT (honest limitation): this is REGEX/HEURISTIC masking, not proven
anonymisation. It removes the most common personal identifiers but can miss
unusual formats. We never claim reviews are fully anonymised.
"""
from __future__ import annotations

import re

_PATTERNS = (
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),                      # email
    (re.compile(r"(?<!\d)(?:\+84|0)\d{9,10}(?!\d)"), "[phone]"),               # VN phone
    (re.compile(r"(?<!\d)\d{9,12}(?!\d)"), "[number]"),                        # long ids
    (re.compile(r"\b\d{1,3}[./]\d{1,3}[./]\d{2,4}\b"), "[date]"),              # dates
    (re.compile(r"(?i)\b(?:mr|mrs|ms|anh|chị|chi|em)\s+[A-ZÀ-Ỹ][a-zà-ỹ]+"),   # name prefixes
     "[name]"),
    (re.compile(r"\b(?:sđt|sdt|phone|tel)\s*[:.]?\s*\S+", re.I), "[phone]"),
    (re.compile(r"\b(?:địa chỉ|dia chi|address)\s*[:.]?\s*[^\n.,;]{5,}", re.I), "[address]"),
)


def redact(text: str) -> tuple[str, int]:
    """Return (redacted_text, replacements). Best-effort, not guaranteed."""
    if not text:
        return text, 0
    total = 0
    out = text
    for pattern, repl in _PATTERNS:
        out, n = pattern.subn(repl, out)
        total += n
    return out, total
