"""Engine tests: normalisation, verification, retrieval, privacy, extraction, rules, letters, evals, freshness."""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import evals, pipeline, privacy, retrieval, rules  # noqa: E402
from backend.extract import extract_all, find_date, money  # noqa: E402
from backend.textutil import norm, split_pages  # noqa: E402

POLICY = [
    {"page": 1, "text": "Intro text about the policy."},
    {"page": 2, "text": "4.1 Expenses related to the treatment of a pre-existing disease are excluded only until 36 months of continuous coverage have been completed."},
    {"page": 3, "text": "5.1 Room rent is covered up to 1% of the Sum Insured per day."},
]


# ---- text normalisation and page splitting
def test_norm_handles_smart_quotes_dashes_and_linebreak_hyphens():
    assert norm("The insured’s “claim” – pre-\nexisting") == 'the insured\'s "claim" - pre-existing'


def test_norm_handles_soft_hyphen_nbsp_and_case():
    assert norm("Pre­existing DISEASE") == "preexisting disease"


def test_split_pages_markers_and_crlf():
    assert split_pages("=== PAGE 1 ===\r\nalpha\r\n=== PAGE 2 ===\r\nbeta") == [{"page": 1, "text": "alpha"}, {"page": 2, "text": "beta"}]


def test_split_pages_without_markers_is_one_page():
    assert split_pages("just text") == [{"page": 1, "text": "just text"}]


# ---- citation verification
def test_verified_quote_reports_page():
    g = pipeline.verify_grounds([{"strength": "strong", "clause_quote": "excluded only until 36 months of continuous coverage"}], POLICY)[0]
    assert g["verified"] is True and g["clause_page"] == 2 and g["strength"] == "strong"


def test_fabricated_quote_is_downgraded_and_flagged():
    g = pipeline.verify_grounds([{"strength": "strong", "clause_quote": "The insurer must pay every claim within seven days of admission."}], POLICY)[0]
    assert g["verified"] is False and g["strength"] == "weak" and "note" in g


def test_short_quote_is_not_accepted():
    assert pipeline.verify_grounds([{"strength": "strong", "clause_quote": "the insured"}], POLICY)[0]["verified"] is False


def test_quote_with_different_quote_marks_still_verifies():
    pages = [{"page": 1, "text": "The Company’s liability is limited to the “sum insured” stated in the schedule."}]
    assert pipeline.find_quote("The Company's liability is limited to the \"sum insured\" stated in the schedule.", pages) == 1


def test_quote_spanning_a_page_break_verifies():
    pages = [{"page": 4, "text": "Waiting periods are counted from the first policy inception"}, {"page": 5, "text": "date, and continue across renewals made without a break."}]
    assert pipeline.find_quote("counted from the first policy inception date, and continue across renewals", pages) == 4


def test_merge_ai_keeps_only_unsettled_categories_and_maps_waiting_period():
    reasons = [{"category": "pre_existing", "status": "rebutted"}, {"category": "documents", "status": "unchecked"}]
    out = pipeline.merge_ai([{"title": "R"}], reasons, [
        {"category": "waiting_period", "title": "dup"},
        {"category": "documents", "title": "keep"},
        {"category": "nonsense", "title": "other"},
    ])
    assert [g["title"] for g in out] == ["R", "keep", "other"]
    assert out[2]["category"] == "other" and out[1]["source"] == "ai"


# ---- privacy
def test_redact_masks_identifiers_but_not_amounts_or_policy_numbers():
    text = "Mail a.b@x.co, PAN ABCDE1234F, Aadhaar 1234 5678 9012, mobile +91 98765 43210, Account No: 12345678901234. Policy No: P-77, Rs 1,23,456, ref 20250610."
    out, counts = privacy.redact(text)
    for secret in ("a.b@x.co", "ABCDE1234F", "1234 5678 9012", "98765 43210", "12345678901234"):
        assert secret not in out
    assert "Policy No: P-77" in out and "Rs 1,23,456" in out and "20250610" in out
    assert set(counts) == {"email", "PAN", "Aadhaar", "phone", "account number"}


def test_redact_masks_a_phone_number_followed_by_punctuation():
    assert privacy.redact("Call 9876543210, then 9876543211.")[0] == "Call [PHONE], then [PHONE]."


def test_redact_handles_empty():
    assert privacy.redact("")[0] == "" and privacy.redact(None)[0] == ""


# ---- retrieval
def test_segment_numbered_clauses_paragraphs_and_wrapped_lines():
    pages = [{"page": 1, "text": "SECTION 4. WAITING PERIODS\n4.1 First clause that wraps\nonto a second line.\n4.2 Second clause.\n\nA free paragraph."}]
    blocks = retrieval.segment(pages)
    assert [(b["id"], b["text"]) for b in blocks] == [("4.1", "First clause that wraps onto a second line."), ("4.2", "Second clause."), (None, "A free paragraph.")]


def test_bm25_ranks_relevant_documents_first():
    docs = [retrieval.tokens(t) for t in ("room rent limit per day", "address of the registered office", "premium receipt")]
    scores = retrieval.bm25_scores(docs, retrieval.tokens("room rent exceeded"))
    assert scores[0] > scores[1] and scores[0] > scores[2]


def test_compress_policy_returns_none_when_it_fits_and_keeps_must_quotes():
    pages = [{"page": 1, "text": "1.1 Short clause about renewals."}]
    assert retrieval.compress_policy(pages, "renewals", 10_000) is None
    filler = "\n".join(f"{i}.1 Unrelated provision {i} on addresses and receipts." for i in range(1, 40))
    pages = [{"page": 1, "text": filler + "\n99.1 Hidden but required clause about nothing relevant."}]
    text, kept, total = retrieval.compress_policy(pages, "receipts", 600, ["Hidden but required clause about nothing relevant."])
    assert "Hidden but required clause" in text and kept < total


# ---- extraction primitives
@pytest.mark.parametrize("text,expected", [
    ("on 10 June 2025", "2025-06-10"), ("June 10, 2025", "2025-06-10"), ("10th June 2025", "2025-06-10"),
    ("10-Jun-2025", "2025-06-10"), ("2025-06-10", "2025-06-10"), ("10/06/2025", "2025-06-10"),
])
def test_find_date_formats(text, expected):
    assert find_date(text)[0] == expected


@pytest.mark.parametrize("text,expected", [("Rs 1,20,000", 120000), ("Rs. 5,000", 5000), ("₹3,000", 3000), ("INR 72000", 72000)])
def test_money_formats(text, expected):
    assert money(text) == expected


# ---- rules helpers
def test_helpers():
    assert rules.inr(120000) == "Rs 1,20,000" and rules.inr(999) == "Rs 999" and rules.inr(10000000) == "Rs 1,00,00,000"
    assert rules.add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert rules.months_between(date(2021, 3, 1), date(2025, 6, 10)) == 51
    assert rules.parse_iso("2025-06-10") == date(2025, 6, 10)
    assert rules.parse_iso("10/06/2025") is None and rules.parse_iso("2025-13-45") is None and rules.parse_iso(None) is None


def test_missing_facts_give_unchecked_not_a_crash():
    out = rules.run_checks({}, {}, ["pre_existing", "room_rent", "intimation"])
    assert out["grounds"] == []
    assert {r["status"] for r in out["reasons"]} == {"unknown"}


def test_proportionate_deduction_arithmetic():
    case = evals.build_case(inception=date(2021, 3, 1), admission=date(2025, 6, 10), limit=3000, rate=5000, nights=4, total=120000, cited=("room",))
    out = evals.run_case(case)
    text = " ".join(" ".join(g["computation"]) for g in out["grounds"])
    assert "Rs 72,000" in text and "Rs 1,20,000" in text


def test_consistency_flags_a_name_and_total_mismatch():
    case = evals.build_case(inception=date(2021, 3, 1), admission=date(2025, 6, 10), cited=("ped",))
    case["bill"] = case["bill"].replace("Patient: Asha Verma", "Patient: Ravi Kumar")
    ex = extract_all(split_pages(case["policy"]), split_pages(case["letter"]), split_pages(case["bill"]))
    out = rules.run_checks(ex["facts"], ex["clauses"], ex["cited"])
    assert any(c["status"] != "ok" for c in out["consistency"])


# ---- letters
def test_letter_contains_computed_facts_and_placeholders():
    from backend import main
    s = main.sample_texts("a")
    ctx = pipeline.prepare(*(split_pages(s[k]) for k in ("policy", "letter", "bill")))
    letter = rules.draft_letter(ctx["ex"]["facts"], ctx["ex"]["clauses"], ctx["checks"]["grounds"])
    assert "51 months" in letter and ctx["ex"]["facts"]["policy_no"] in letter
    esc = rules.draft_escalation(ctx["ex"]["facts"], ctx["ex"]["clauses"])
    assert esc and all(e["step"] for e in esc)


def test_assemble_reports_no_grounds_honestly():
    ctx = pipeline.prepare([{"page": 1, "text": "lorem"}], [{"page": 1, "text": "ipsum"}], [{"page": 1, "text": "dolor"}])
    d = pipeline.assemble(ctx, [{"page": 1, "text": "lorem"}])
    assert d["grounds"] == [] and d["citations_verified"] == 0 and any("No grounds" in n for n in d["notices"])


# ---- synthetic evaluation set
@pytest.mark.parametrize("result", evals.run_all(), ids=lambda r: r["name"])
def test_synthetic_case(result):
    assert result["ok"], f"expected {result['expected']} got {result['got']}"


# ---- generated artefacts must be current
def test_parity_vectors_are_current():
    sys.path.insert(0, str(ROOT / "tests"))
    import gen_vectors
    assert json.loads((ROOT / "tests" / "vectors.json").read_text(encoding="utf-8")) == json.loads(json.dumps(gen_vectors.build()))


def test_static_demo_data_is_current():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_demo
    on_disk = json.loads((ROOT / "docs" / "sample.json").read_text(encoding="utf-8"))
    assert on_disk == json.loads(json.dumps(build_demo.build()))
