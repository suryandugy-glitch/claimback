"""Fact extraction: turn the policy, rejection letter and bill into typed facts, the policy clauses that
matter, and the insurer's cited reasons. Every fact keeps provenance (document, page, snippet) so the
user can see where it came from and correct it.

All dates are ISO strings (YYYY-MM-DD) and all money is whole rupees (int)."""
from __future__ import annotations

import re
from datetime import date

from .retrieval import segment

MONTH_NAMES = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4, "may": 5,
    "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATE_PATTERNS = [
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/.]*({_MON})\.?,?[\s\-/.]*(\d{{4}})\b", re.I), "dmy_name"),
    (re.compile(rf"\b({_MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I), "mdy_name"),
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b"), "dmy_num"),
]
NUMERIC_DATE_NOTE = "Dates written like 03/04/2025 are read as day/month/year."
_RS = r"(?:Rs\.?|INR|₹|Rupees)"

FACT_KEYS = [
    "policy_no", "insured_name", "sum_insured", "inception", "ped_waiting_months", "ped_lookback_months",
    "continuous_cover", "room_limit_per_day", "intimation_window_hours", "grievance_days", "insurer_name",
    "patient_name", "admission", "discharge", "room_rate_per_day", "room_nights", "bill_total",
    "bill_lines_sum", "bill_lines_count", "hospital_intimation", "condition_since", "hospital_name",
    "letter_name", "letter_date", "letter_ref", "letter_policy_no", "letter_claimed", "letter_admission",
    "letter_discharge", "insurer_intimation", "repudiated_in_full",
]

# category -> regex (a reason can match several)
_CATEGORIES = [
    ("pre_existing", r"pre[\s\-]?existing|\bPED\b|known (?:case|hypertensive|diabetic)"),
    ("waiting_period", r"waiting period|initial waiting|exclusion period"),
    ("room_rent", r"room\s*(?:rent|charges?|category|eligib)|proportionate|eligible limit"),
    ("intimation", r"intimat|not informed|informed (?:late|beyond)|notice of (?:admission|hospitali)|stipulated"),
    ("non_payable", r"non[\s\-]?payable|non[\s\-]?medical|consumables|inadmissible items"),
    ("documents", r"\bdocuments?\b|discharge summary|not (?:submitted|furnished|provided)|incomplete|missing"),
    ("lapse", r"\blapse|not in force|premium (?:not|unpaid)"),
]


# ------------------------------------------------------------------ dates and money
def _build_date(kind: str, m) -> str | None:
    try:
        if kind == "dmy_name":
            d, mo, y = int(m[1]), MONTH_NAMES[m[2].lower()], int(m[3])
        elif kind == "mdy_name":
            mo, d, y = MONTH_NAMES[m[1].lower()], int(m[2]), int(m[3])
        elif kind == "ymd":
            y, mo, d = int(m[1]), int(m[2]), int(m[3])
        else:
            d, mo, y = int(m[1]), int(m[2]), int(m[3])
        if not 1990 <= y <= 2100:
            return None
        return date(y, mo, d).isoformat()
    except (ValueError, KeyError):
        return None


def find_date(text: str, start: int = 0, end: int | None = None):
    """Earliest date in text[start:end]: (iso, (span_start, span_end), kind) or None."""
    end = len(text) if end is None else end
    seg = text[start:end]
    best = None
    for rx, kind in _DATE_PATTERNS:
        for m in rx.finditer(seg):
            iso = _build_date(kind, m)
            if iso:
                if best is None or m.start() < best[1][0] - start:
                    best = (iso, (start + m.start(), start + m.end()), kind)
                break
    return best


def date_after(text: str, label_rx: str, window: int = 80):
    """First date within `window` characters after a label: (iso, label_start, date_end, kind) or None."""
    for m in re.finditer(label_rx, text, re.I):
        found = find_date(text, m.end(), m.end() + window)
        if found:
            return found[0], m.start(), found[1][1], found[2]
    return None


def money(s: str) -> int | None:
    digits = re.sub(r"[^\d]", "", s or "")
    return int(digits) if digits else None


def month_start(text: str, label_rx: str):
    """'since February 2019' -> ('2019-02-01', start, end)"""
    m = re.search(label_rx + rf"\s*(?:\d{{1,2}}\s+)?({_MON})\.?,?\s+(\d{{4}})", text, re.I)
    if not m:
        return None
    try:
        return date(int(m[2]), MONTH_NAMES[m[1].lower()], 1).isoformat(), m.start(), m.end()
    except (ValueError, KeyError):
        return None


# ------------------------------------------------------------------ clause helpers
def _best_sentence(text: str, rx: str) -> str:
    """Shortest verbatim sentence of a block that contains the pattern (the whole block if it is short)."""
    if len(text) <= 320:
        return text.strip()
    sentences = re.split(r"(?<=[.;])\s+(?=[A-Z])", text)
    for s in sentences:
        if re.search(rx, s, re.I):
            return s.strip()
    return text[:320].strip()


def _pick(blocks, score_fn, minimum):
    best, best_score = None, minimum - 1
    for b in blocks:
        s = score_fn(b["text"].lower())
        if s > best_score:
            best, best_score = b, s
    return best


def _clause(b, rx: str) -> dict:
    ref = f"Clause {b['id']}" if b["id"] else f"Page {b['page']}"
    return {"id": b["id"], "ref": ref, "page": b["page"], "quote": _best_sentence(b["text"], rx)}


def _has(rx: str, t: str) -> bool:
    return re.search(rx, t) is not None


def _score_ped_wait(t: str) -> int:
    if not _has(r"pre[\s\-]?existing|\bped\b", t) or not _has(r"\d+\s*(?:months?|years?)", t):
        return -9
    s = 2 * _has(r"\bexclu|not covered|not payable|not admissible", t) + 2 * _has(r"waiting|until|after|completed|continuous", t)
    return s - 3 * _has(r"\bmeans\b|\bdefin", t)


def _score_room(t: str) -> int:
    if not _has(r"\broom\b", t) or not _has(r"rent|charges|category", t):
        return -9
    s = 2 * _has(r"limit|up to|capped|restricted|eligible|covered", t) + _has(r"per day|per night|/day|%", t)
    return s - 4 * _has(r"proportion", t)


def _score_intimation(t: str) -> int:
    if not _has(r"intimat|inform the company|inform us|notify|notice to the company", t) or not _has(r"\d+\s*(?:hours?|hrs?|days?)", t):
        return -9
    return 2 + 2 * _has(r"emergency|admission|hospital", t)


def _score_relief(t: str) -> int:
    if not _has(r"delay", t) or not _has(r"intimat|claim", t):
        return -9
    return 4 if _has(r"shall not|not by itself|not alone|not be (?:a )?ground|condon", t) else -9


def _split_reasons(text: str) -> list[str]:
    items, cur = [], None
    for ln in text.split("\n"):
        m = re.match(r"^\s*(?:\d+[.)]|\([a-z0-9]\)|[-•*])\s+(.*\S)\s*$", ln)
        if m:
            cur = [m[1]]
            items.append(cur)
        elif cur is not None and ln.strip():
            cur.append(ln.strip())
        else:
            cur = None
    return [" ".join(i) for i in items]


def classify(text: str) -> list[str]:
    cats = [c for c, rx in _CATEGORIES if re.search(rx, text, re.I)]
    if "pre_existing" in cats and "waiting_period" in cats:
        cats.remove("waiting_period")
    return cats or ["other"]


# ------------------------------------------------------------------ main entry
def extract_all(policy_pages, letter_pages, bill_pages) -> dict:
    facts: dict = {k: None for k in FACT_KEYS}
    prov: dict = {}
    notes: list[str] = []

    def put(key, value, source, page, snippet="", kind=None):
        facts[key] = value
        prov[key] = {"source": source, "page": page, "snippet": re.sub(r"\s+", " ", snippet).strip()[:200]}
        if kind == "dmy_num" and NUMERIC_DATE_NOTE not in notes:
            notes.append(NUMERIC_DATE_NOTE)

    def regex(pages, rx, flags=re.I | re.M):
        for p in pages:
            m = re.search(rx, p["text"], flags)
            if m:
                return m, p
        return None, None

    def dated(pages, key, source, labels):
        for lab in labels:
            for p in pages:
                r = date_after(p["text"], lab)
                if r:
                    put(key, r[0], source, p["page"], p["text"][r[1]:r[2]], r[3])
                    return True
        return False

    # ---------------- policy
    m, p = regex(policy_pages, r"Policy\s*(?:No\.?|Number)\s*[:\-.]?\s*([A-Z0-9][A-Z0-9\-/]{4,})")
    if m:
        put("policy_no", m[1], "policy", p["page"], m[0])
    m, p = regex(policy_pages, r"^\s*(?:Name\s+of\s+(?:the\s+)?(?:Insured|Policyholder)|Insured(?:\s+Name)?|Policyholder|Proposer)\s*[:\-]\s*(.+)$")
    if m:
        put("insured_name", m[1].strip(), "policy", p["page"], m[0])
    m, p = regex(policy_pages, rf"Sum\s+Insured\s*[:\-]?\s*{_RS}\s*([\d,]+)")
    if m:
        put("sum_insured", money(m[1]), "policy", p["page"], m[0])
    first = (policy_pages[0]["text"].split("\n") or [""])[0].strip() if policy_pages else ""
    if re.search(r"insur|assur", first, re.I):
        put("insurer_name", re.sub(r"\s*\([^)]*\)\s*", " ", first).strip(), "policy", policy_pages[0]["page"], first)
    dated(policy_pages, "inception", "policy", [
        r"first\s+policy\s+inception\s+date\s*[:\-]?",
        r"(?:policy\s+)?(?:inception|commencement|start)\s+date\s*[:\-]?",
        r"date\s+of\s+(?:commencement|inception|first\s+(?:enrol(?:l)?ment|policy|inception))\s*[:\-]?",
        r"(?:continuous\s+)?cover(?:age)?\s+(?:since|from)\s*",
    ])
    m, p = regex(policy_pages, r"^\s*Renewals?(?:\s+history)?\s*[:\-].*?(?:without\s+(?:a\s+)?break|continuous|unbroken|no\s+break)")
    if not m:
        m, p = regex(policy_pages, r"(?:continuous(?:ly)?|unbroken)\s+renewed?|renewed\s+continuous(?:ly)?")
    if m:
        put("continuous_cover", True, "policy", p["page"], m[0])

    blocks = segment(policy_pages)
    clauses: dict = {}
    b = _pick(blocks, _score_ped_wait, 3)
    if b:
        c = _clause(b, r"pre[\s\-]?existing")
        mm = re.search(r"(\d+)\s*(months?|years?)", c["quote"], re.I)
        if mm:
            clauses["ped_waiting"] = c
            put("ped_waiting_months", int(mm[1]) * (12 if mm[2].lower().startswith("y") else 1), "policy", b["page"], c["quote"])
    for blk in blocks:
        t = blk["text"]
        if re.search(r"pre[\s\-]?existing", t, re.I) and re.search(r"\bmeans\b|\bdefined\b", t, re.I):
            mm = re.search(r"(\d+)\s*months?\s+(?:prior|before|preceding)", t, re.I)
            if mm:
                clauses["ped_definition"] = _clause(blk, r"pre[\s\-]?existing")
                put("ped_lookback_months", int(mm[1]), "policy", blk["page"], t)
                break
    b = _pick(blocks, _score_room, 3)
    if b:
        c = _clause(b, r"room")
        clauses["room_rent"] = c
        mm = re.search(rf"{_RS}\s*([\d,]+)\s*(?:/|per|a)\s*(?:day|night)", b["text"], re.I)
        limit = money(mm[1]) if mm else None
        if limit is None and facts["sum_insured"]:
            pm = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(?:the\s*)?sum\s+insured", b["text"], re.I)
            if pm:
                limit = int(float(pm[1]) * facts["sum_insured"] / 100 + 0.5)
        if limit is not None:
            put("room_limit_per_day", limit, "policy", b["page"], c["quote"])
    for blk in blocks:
        if re.search(r"proportion", blk["text"], re.I) and re.search(r"\broom\b", blk["text"], re.I):
            clauses["proportionate"] = _clause(blk, r"proportion")
            break
    b = _pick(blocks, _score_intimation, 4)
    if b:
        c = _clause(b, r"intimat|inform|notif|notice")
        mm = re.search(r"within\s+(\d+)\s*(hours?|hrs?|days?)", b["text"], re.I) or re.search(r"(\d+)\s*(hours?|hrs?|days?)", b["text"], re.I)
        if mm:
            clauses["intimation"] = c
            put("intimation_window_hours", int(mm[1]) * (24 if mm[2].lower().startswith("d") else 1), "policy", b["page"], c["quote"])
    b = _pick(blocks, _score_relief, 4)
    if b:
        clauses["intimation_relief"] = _clause(b, r"delay")
    for blk in blocks:
        if re.search(r"grievance", blk["text"], re.I):
            mm = re.search(r"within\s+(\d+)\s+(?:working\s+)?days", blk["text"], re.I)
            if mm:
                clauses["grievance"] = _clause(blk, r"grievance")
                put("grievance_days", int(mm[1]), "policy", blk["page"], blk["text"])
                break
    for blk in blocks:
        if re.search(r"ombudsman", blk["text"], re.I):
            clauses["ombudsman"] = _clause(blk, r"ombudsman")
            break

    # ---------------- rejection letter
    ltext = "\n".join(p["text"] for p in letter_pages)
    lpage = lambda: letter_pages[0]["page"] if letter_pages else 1  # noqa: E731
    dated(letter_pages, "letter_date", "letter", [r"^\s*Date\s*[:\-]"])
    if not facts["letter_date"]:
        m = re.search(r"^\s*Date\s*[:\-]", ltext, re.I | re.M)
        if m:
            f = find_date(ltext, m.end(), m.end() + 40)
            if f:
                put("letter_date", f[0], "letter", lpage(), ltext[m.start():f[1][1]], f[2])
    m, p = regex(letter_pages, r"\bRef(?:erence)?(?:\s*No\.?)?\s*[:\-]\s*([A-Za-z0-9][A-Za-z0-9\-/._]+)")
    if m:
        put("letter_ref", m[1].rstrip("."), "letter", p["page"], m[0])
    m, p = regex(letter_pages, r"Policy\s*(?:No\.?|Number)\s*[:\-.]?\s*([A-Z0-9][A-Z0-9\-/]{4,})")
    if m:
        put("letter_policy_no", m[1], "letter", p["page"], m[0])
    m, p = regex(letter_pages, rf"claim\s+(?:of|for|amount(?:ing)?(?:\s+to)?)\s*{_RS}\s*([\d,]+)")
    if m:
        put("letter_claimed", money(m[1]), "letter", p["page"], m[0])
    m, p = regex(letter_pages, r"^\s*To\s*:\s*(.+)$")
    if not m:
        m, p = regex(letter_pages, r"Dear\s+((?:Mr|Mrs|Ms|Shri|Smt|Dr)\.?\s+[^,\n]+)")
    if m:
        put("letter_name", m[1].strip(), "letter", p["page"], m[0])
    m = re.search(r"hospitali[sz]ation\s+at\s+(.+?)\s+from\b", ltext, re.I)
    if m:
        put("hospital_name", m[1].strip(), "letter", lpage(), m[0])
    for m in re.finditer(r"\bfrom\s+", ltext, re.I):
        d1 = find_date(ltext, m.end(), m.end() + 30)
        if d1 and d1[1][0] - m.end() <= 2:
            d2 = find_date(ltext, d1[1][1], d1[1][1] + 30)
            if d2 and re.match(r"\s*(?:to|till|until|-)\s*$", ltext[d1[1][1]:d2[1][0]], re.I):
                put("letter_admission", d1[0], "letter", lpage(), ltext[m.start():d2[1][1]], d1[2])
                put("letter_discharge", d2[0], "letter", lpage(), ltext[m.start():d2[1][1]], d2[2])
                break
    m = re.search(r"intimation[^.]{0,120}?(?:received|recorded|reported)[^.]{0,60}?\bon\s+", ltext, re.I)
    if m:
        f = find_date(ltext, m.end(), m.end() + 30)
        if f:
            put("insurer_intimation", f[0], "letter", lpage(), ltext[m.start():f[1][1]], f[2])
    full = bool(re.search(r"repudiat|reject|declin|denied|not payable", ltext, re.I)) and not re.search(
        r"partial|approved amount|settled for|sanction(?:ed)? amount", ltext, re.I)
    if re.search(r"repudiat|reject|declin|denied|deduct", ltext, re.I):
        put("repudiated_in_full", full, "letter", lpage(), "")
    reasons = []  # a reason can cite several categories, so one reason may produce several entries
    for t in _split_reasons(ltext):
        for c in classify(t):
            reasons.append({"category": c, "text": t})
    if not reasons:
        for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", ltext)):
            cats = classify(s)
            if cats != ["other"]:
                reasons.extend({"category": c, "text": s} for c in cats)
    cited: list[str] = []
    for r in reasons:
        if r["category"] not in cited:
            cited.append(r["category"])

    # ---------------- bill / discharge summary
    btext = "\n".join(p["text"] for p in bill_pages)
    bpage = lambda: bill_pages[0]["page"] if bill_pages else 1  # noqa: E731
    m, p = regex(bill_pages, r"^\s*Patient(?:\s+name)?\s*[:\-]\s*(.+)$")
    if m:
        put("patient_name", m[1].strip(), "bill", p["page"], m[0])
    dated(bill_pages, "admission", "bill", [r"(?:date\s+of\s+)?admission(?:\s+date)?\s*[:\-]", r"\bDOA\s*[:\-]?"])
    dated(bill_pages, "discharge", "bill", [r"(?:date\s+of\s+)?discharge(?:\s+date)?\s*[:\-]", r"\bDOD\s*[:\-]?"])
    dated(bill_pages, "hospital_intimation", "bill", [r"intimation[^\n:]{0,60}[:\-]", r"intimated[^\n:]{0,40}[:\-]"])
    if not facts["hospital_name"]:
        first_b = (btext.split("\n") or [""])[0].strip()
        if re.search(r"hospital|clinic|medical|nursing", first_b, re.I):
            put("hospital_name", re.sub(r"\s*\([^)]*\)\s*", " ", first_b).strip(), "bill", bpage(), first_b)
    rm = re.search(rf"^[^\n]*\broom\b[^\n]*?(\d+)\s*(?:nights?|days?)\s*(?:at|@|x|×)\s*{_RS}\s*([\d,]+)", btext, re.I | re.M)
    if rm:
        put("room_nights", int(rm[1]), "bill", bpage(), rm[0])
        put("room_rate_per_day", money(rm[2]), "bill", bpage(), rm[0])
    else:
        rm = re.search(rf"^[^\n]*\broom\b[^\n]*?{_RS}\s*([\d,]+)\s*(?:x|×|\*)\s*(\d+)\s*(?:nights?|days?)", btext, re.I | re.M)
        if rm:
            put("room_rate_per_day", money(rm[1]), "bill", bpage(), rm[0])
            put("room_nights", int(rm[2]), "bill", bpage(), rm[0])
    total = None
    line_sum, line_count = 0, 0
    for ln in btext.split("\n"):
        lm = re.match(rf"^\s*(?P<label>[^:\n]{{3,90}}?)\s*[:\-]\s*{_RS}\s*(?P<amt>[\d,]+)(?:\.\d{{2}})?\s*$", ln, re.I)
        if not lm:
            continue
        label, amt = lm["label"], money(lm["amt"])
        if re.search(r"\b(?:total|grand|net payable|bill amount)\b", label, re.I):
            total = amt
        elif not re.search(r"advance|deposit|paid|received|balance|refund|insurer|tpa|approved|discount", label, re.I):
            line_sum += amt or 0
            line_count += 1
    if total is not None:
        put("bill_total", total, "bill", bpage(), "")
    if line_count:
        facts["bill_lines_sum"], facts["bill_lines_count"] = line_sum, line_count
    for text, source, pg in ((btext, "bill", bpage()), (ltext, "letter", lpage())):
        r = month_start(text, r"(?:known|diagnosed|history of|case of|suffer\w*|(?:have|has|had) had)[^.\n]{0,60}?since")
        if r and not facts["condition_since"]:
            put("condition_since", r[0], source, pg, text[r[1]:r[2]])

    return {"facts": facts, "provenance": prov, "clauses": clauses, "cited": cited, "reasons_text": reasons, "notes": notes}


FACT_META = [
    # key, label, type, editable
    ("inception", "Policy start (first inception)", "date", True),
    ("ped_waiting_months", "Waiting period for pre-existing disease (months)", "int", True),
    ("continuous_cover", "Cover renewed every year without a break", "bool", True),
    ("admission", "Admission date", "date", True),
    ("insurer_intimation", "Date the insurer says it was told", "date", True),
    ("hospital_intimation", "Date the hospital says it informed the insurer", "date", True),
    ("intimation_window_hours", "Intimation window in the policy (hours)", "int", True),
    ("room_limit_per_day", "Room rent limit per day (Rs)", "int", True),
    ("room_rate_per_day", "Room rent charged per day (Rs)", "int", True),
    ("room_nights", "Nights in the room", "int", True),
    ("bill_total", "Bill total (Rs)", "int", True),
    ("repudiated_in_full", "Insurer rejected the whole claim", "bool", True),
    ("discharge", "Discharge date", "date", False),
    ("sum_insured", "Sum insured (Rs)", "int", False),
    ("letter_claimed", "Amount claimed per the letter (Rs)", "int", False),
    ("condition_since", "Condition known since", "date", False),
]


def fact_info(ex: dict) -> list[dict]:
    out = []
    for key, label, typ, editable in FACT_META:
        pv = ex["provenance"].get(key, {})
        out.append({"key": key, "label": label, "type": typ, "editable": editable,
                    "source": pv.get("source"), "page": pv.get("page"), "snippet": pv.get("snippet", "")})
    return out
