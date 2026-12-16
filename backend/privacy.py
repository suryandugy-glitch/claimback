"""Mask personal identifiers before any text is sent to an AI service.
Names, policy numbers and clause text are left alone because the appeal needs them."""
from __future__ import annotations

import re

_RULES = [
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[PAN]"),
    ("Aadhaar", re.compile(r"(?<!\d)(?<!\d,)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)(?!,\d)"), "[AADHAAR]"),
    ("phone", re.compile(r"(?<!\d)(?<!\d,)(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)(?!,\d)"), "[PHONE]"),
]
_ACCOUNT = re.compile(r"(?i)(account\s*(?:no\.?|number|#)?\s*[:\-]?\s*)\d{9,18}")


def redact(text: str):
    """Returns (masked_text, {kind: count})."""
    counts: dict[str, int] = {}
    out = text or ""
    for kind, rx, token in _RULES:
        out, n = rx.subn(token, out)
        if n:
            counts[kind] = counts.get(kind, 0) + n
    out, n = _ACCOUNT.subn(lambda m: m.group(1) + "[ACCOUNT]", out)
    if n:
        counts["account number"] = n
    return out, counts
