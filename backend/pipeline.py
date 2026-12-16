"""Turns documents into the analysis shown to the user.

prepare():  documents -> facts + clauses + deterministic checks (no AI, no network)
assemble(): checks (+ optional AI output) -> the final response, with every quote verified."""
from __future__ import annotations

from . import rules
from .extract import FACT_META, extract_all, fact_info
from .textutil import norm

DISCLAIMER = (
    "ClaimBack helps you prepare and file a stronger appeal. It is not legal advice. "
    "Review everything before sending."
)
VALID_CATEGORIES = set(rules.CAT_LABEL)


# ------------------------------------------------------------------ verification
def find_quote(quote: str, pages: list[dict]):
    """Page number where the quote appears verbatim (after normalisation), else None."""
    q = norm(quote)
    if len(q) < 20:
        return None
    normed = [norm(p["text"]) for p in pages]
    for i, t in enumerate(normed):
        if q in t:
            return pages[i]["page"]
    for i in range(len(pages) - 1):  # a clause that runs across a page break
        if q in normed[i] + " " + normed[i + 1]:
            return pages[i]["page"]
    return None


def verify_grounds(grounds: list[dict], policy_pages: list[dict]) -> list[dict]:
    """A ground only counts as verified if its quoted clause appears verbatim in the uploaded policy.
    Otherwise it is downgraded to weak and flagged."""
    for g in grounds:
        page = find_quote(g.get("clause_quote", ""), policy_pages)
        g["verified"] = page is not None
        if page is not None:
            g["clause_page"] = page
            g.pop("note", None)
        else:
            g["strength"] = "weak"
            g["note"] = "The quoted clause could not be found word for word in your policy. Treat this ground as unverified."
    return grounds


# ------------------------------------------------------------------ pipeline
def prepare(policy_pages, letter_pages, bill_pages) -> dict:
    ex = extract_all(policy_pages, letter_pages, bill_pages)
    checks = rules.run_checks(ex["facts"], ex["clauses"], ex["cited"])
    return {"ex": ex, "checks": checks}


def _rejection_summary(ex: dict) -> str:
    seen, items = set(), []
    for r in ex["reasons_text"]:
        if r["text"] not in seen:
            seen.add(r["text"])
            items.append(r["text"])
    if not items:
        return "Not found in the letter."
    return " ".join(f"({i}) {t}" for i, t in enumerate(items, 1))[:700]


def merge_ai(rule_grounds: list[dict], reasons: list[dict], ai_grounds: list[dict]) -> list[dict]:
    """Computed rule grounds win. AI grounds are kept only for reasons the rules did not settle."""
    settled = {r["category"] for r in reasons if r["status"] in ("rebutted", "insurer_right")}
    out = list(rule_grounds)
    for g in ai_grounds:
        cat = g.get("category") or "other"
        cat = "pre_existing" if cat == "waiting_period" else cat
        cat = cat if cat in VALID_CATEGORIES else "other"
        if cat in settled:
            continue
        out.append({**g, "category": cat, "source": "ai"})
    return out


def assemble(ctx: dict, policy_pages: list[dict], ai: dict | None = None, notices: list[str] | None = None) -> dict:
    ex, checks = ctx["ex"], ctx["checks"]
    facts, clauses = ex["facts"], ex["clauses"]
    notices = list(notices or [])
    grounds = list(checks["grounds"])
    if ai:
        grounds = merge_ai(grounds, checks["reasons"], ai.get("grounds", []))
    letter = (ai or {}).get("letter") or rules.draft_letter(facts, clauses, checks["grounds"])
    escalation = (ai or {}).get("escalation") or rules.draft_escalation(facts, clauses)
    if not grounds:
        notices.append("No grounds were found, so no appeal letter was drafted. Read 'Where the insurer may be right' and the facts below, "
                       "and correct any value that was read wrongly.")
    verify_grounds(grounds, policy_pages)
    verified = sum(1 for g in grounds if g["verified"])
    if grounds and not verified:
        notices.append("None of the cited clauses could be verified in your policy. Do not rely on this analysis.")
    amount = facts.get("letter_claimed") or facts.get("bill_total")
    assumptions = list(checks["assumptions"]) + list(ex["notes"])
    return {
        "mode": "ai" if ai else "rules",
        "rejection_reason": (ai or {}).get("rejection_reason") or _rejection_summary(ex),
        "claimed_amount": rules.inr(amount) if amount else "Not found",
        "overall_assessment": (ai or {}).get("overall_assessment") or rules.overall_assessment(checks["reasons"]),
        "grounds": grounds,
        "insurer_points": checks["points"],
        "assumptions": assumptions,
        "reasons": checks["reasons"],
        "consistency": checks["consistency"],
        "letter": letter,
        "escalation": escalation,
        "facts": facts,
        "fact_info": fact_info(ex),
        "clauses": clauses,
        "cited": ex["cited"],
        "policy_pages": policy_pages,
        "notices": notices,
        "citations_verified": verified,
        "disclaimer": DISCLAIMER,
    }


__all__ = ["prepare", "assemble", "verify_grounds", "find_quote", "merge_ai", "FACT_META", "DISCLAIMER"]
