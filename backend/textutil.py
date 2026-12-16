"""Text helpers shared by every module."""
from __future__ import annotations

import re
import unicodedata

_TRANSLATE = str.maketrans(
    {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "­": None}
)


def norm(s: str) -> str:
    """Normalise text for comparison: unicode, smart quotes, dashes, line-break hyphens, whitespace, case.
    The browser (docs/app.js) mirrors this function exactly."""
    s = unicodedata.normalize("NFKC", s or "").translate(_TRANSLATE)
    s = re.sub(r"(?<=\w)-\s+(?=\w)", "-", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def split_pages(text: str) -> list[dict]:
    """Plain-text docs may mark pages as '=== PAGE n ==='; otherwise it is one page."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = re.split(r"^=== PAGE (\d+) ===[ \t]*$", text, flags=re.M)
    if len(parts) > 1:
        return [{"page": int(parts[i]), "text": parts[i + 1].strip()} for i in range(1, len(parts), 2)]
    return [{"page": 1, "text": text.strip()}]
