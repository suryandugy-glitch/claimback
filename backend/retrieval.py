"""Clause segmentation and BM25 retrieval, so long policies are searched instead of truncated."""
from __future__ import annotations

import math
import re
from collections import Counter

from .textutil import norm

_CLAUSE_START = re.compile(r"^\s*(?P<id>(?:\d+\.)+\d+|\d+\))\s+(?P<text>\S.*)$")
_HEADING = re.compile(r"^\s*(?:SECTION\s+\d+.*|\d+\.\s+[A-Z][A-Z\s&/,\-]+)\s*$")
_STOP = set("the of and or to a an in is are be by for on as at it its this that with from any shall may not".split())


def segment(pages: list[dict]) -> list[dict]:
    """Split pages into blocks: numbered clauses (id like '4.1') and unnumbered paragraphs (id None).
    Wrapped lines are joined with single spaces. Each block is {id, page, text}."""
    blocks: list[dict] = []
    for p in pages:
        cur = None
        for line in p["text"].split("\n"):
            s = line.strip()
            if not s:
                cur = None
                continue
            m = _CLAUSE_START.match(line)
            if m:
                cur = {"id": m["id"].rstrip(")."), "page": p["page"], "text": m["text"].strip()}
                blocks.append(cur)
            elif _HEADING.match(line):
                cur = None
            elif cur is not None:
                cur["text"] += " " + s
            else:
                cur = {"id": None, "page": p["page"], "text": s}
                blocks.append(cur)
    return blocks


def tokens(s: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", norm(s)) if len(t) > 1 and t not in _STOP]


def bm25_scores(docs: list[list[str]], query: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n = len(docs)
    if n == 0:
        return []
    avgdl = (sum(len(d) for d in docs) / n) or 1.0
    df: Counter = Counter()
    for d in docs:
        df.update(set(d))
    out = []
    for d in docs:
        tf, dl, score = Counter(d), len(d), 0.0
        for t in set(query):
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * dl / avgdl))
        out.append(score)
    return out


def _label(b: dict) -> str:
    return f"[PAGE {b['page']}" + (f", CLAUSE {b['id']}" if b["id"] else "") + "]"


def compress_policy(pages: list[dict], query: str, limit: int, must_quotes=()):
    """If the policy fits in `limit` characters return None. Otherwise return
    (text, kept_blocks, total_blocks) with the blocks most relevant to `query` (plus any block containing
    one of `must_quotes`), in original order."""
    blocks = segment(pages)
    lines = [f"{_label(b)}\n{b['text']}" for b in blocks]
    if sum(len(x) + 2 for x in lines) <= limit:
        return None
    scores = bm25_scores([tokens(b["text"]) for b in blocks], tokens(query))
    quotes = [norm(q) for q in must_quotes if q]
    chosen: set[int] = set()
    used = 0

    def take(i: int) -> None:
        nonlocal used
        if i not in chosen and used + len(lines[i]) + 2 <= limit:
            chosen.add(i)
            used += len(lines[i]) + 2

    for i, b in enumerate(blocks):
        if any(q in norm(b["text"]) for q in quotes):
            take(i)
    for i in sorted(range(len(blocks)), key=lambda i: -scores[i]):
        if scores[i] <= 0:
            break
        take(i)
    ordered = sorted(chosen)
    return "\n\n".join(lines[i] for i in ordered), len(ordered), len(blocks)
