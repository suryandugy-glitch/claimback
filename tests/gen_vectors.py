"""Generates tests/vectors.json: inputs for run_checks plus the Python output. The Node test
(tests/js/checks.test.mjs) requires docs/checks.js to produce byte-for-byte identical results.

Regenerate with:  python tests/gen_vectors.py"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import rules  # noqa: E402
from backend.extract import extract_all  # noqa: E402
from backend.textutil import split_pages  # noqa: E402

OUT = Path(__file__).parent / "vectors.json"


def _base(case: str):
    def pages(n):
        return split_pages((ROOT / "samples" / case / f"{n}.txt").read_text(encoding="utf-8"))

    ex = extract_all(pages("policy"), pages("rejection_letter"), pages("bill"))
    return ex["facts"], ex["clauses"], ex["cited"]


def _vec(name, base, facts=None, drop_clauses=(), cited=None):
    f, c, ci = copy.deepcopy(base)
    f.update(facts or {})
    for k in drop_clauses:
        c.pop(k, None)
    return {"name": name, "facts": f, "clauses": c, "cited": ci if cited is None else cited}


def inputs() -> list[dict]:
    a, b = _base("a"), _base("b")
    ALL = ["pre_existing", "room_rent", "intimation"]
    return [
        _vec("sample A as extracted", a),
        _vec("sample B as extracted", b),
        _vec("waiting period not yet over", a, {"admission": "2023-06-10"}),
        _vec("admission exactly on the day the waiting period ends", a, {"admission": "2024-03-01"}),
        _vec("admission one day before the waiting period ends", a, {"admission": "2024-02-29"}),
        _vec("continuous cover not evidenced", a, {"continuous_cover": None}),
        _vec("month-end clamp (31 Jan + 1 month)", a, {"inception": "2021-01-31", "ped_waiting_months": 1, "admission": "2021-03-01"}),
        _vec("leap-day clamp (29 Feb + 12 months)", a, {"inception": "2020-02-29", "ped_waiting_months": 12, "admission": "2021-02-27"}),
        _vec("admission before inception", a, {"admission": "2020-01-01"}),
        _vec("condition started after cover began", a, {"condition_since": "2022-01-01"}),
        _vec("room rent within limit", a, {"room_rate_per_day": 5000}),
        _vec("room rent over limit, full repudiation", a, {"room_rate_per_day": 6500, "room_nights": 5, "bill_total": 200000}),
        _vec("room rent over limit, rounding", a, {"room_rate_per_day": 7001, "room_nights": 3, "bill_total": 98765}),
        _vec("room rent over limit, partial settlement", a, {"room_rate_per_day": 6500, "repudiated_in_full": False}),
        _vec("room rent over limit, nights unknown", a, {"room_rate_per_day": 6500, "room_nights": None}),
        _vec("room rent over limit, no proportionate clause", a, {"room_rate_per_day": 6500}, drop_clauses=["proportionate"]),
        _vec("intimation in time", a, {"insurer_intimation": "2025-06-11"}),
        _vec("intimation late, no relief clause", a, drop_clauses=["intimation_relief"]),
        _vec("intimation date before admission", a, {"insurer_intimation": "2025-06-01"}),
        _vec("intimation falls back to the hospital's date", a, {"insurer_intimation": None, "hospital_intimation": "2025-06-12"}),
        _vec("no facts at all", ({}, {}, ALL)),
        _vec("only clauses, no facts", ({}, a[1], ALL)),
        _vec("unchecked reasons", a, cited=["documents", "non_payable", "pre_existing", "other"]),
        _vec("no reasons cited", a, cited=[]),
        _vec("name, amount, arithmetic and date mismatches", a, {
            "patient_name": "Ramesh K. Das", "insured_name": "Suresh Das", "letter_policy_no": "SHI-2021-FHS-000000",
            "letter_claimed": 150000, "bill_lines_sum": 175000, "letter_admission": "2025-06-09",
            "letter_discharge": "2025-06-16", "hospital_intimation": "2025-06-11"}),
        _vec("name subset match with titles", a, {"insured_name": "Mr Ramesh Das", "patient_name": "RAMESH KUMAR DAS"}),
        _vec("large amounts use Indian grouping", a, {"room_rate_per_day": 123456, "room_limit_per_day": 100000, "room_nights": 7, "bill_total": 12345678}),
        _vec("zero waiting period", a, {"ped_waiting_months": 0}),
        _vec("sample B with a lapse-free policy and admission inside waiting period", b, {"continuous_cover": True}),
        _vec("sample B room rent within limit", b, {"room_rate_per_day": 3000}),
    ]


def compute(vec: dict) -> dict:
    out = rules.run_checks(vec["facts"], vec["clauses"], vec["cited"])
    for g in out["grounds"]:
        g.pop("letter_point", None)  # server-only text
    return json.loads(json.dumps(out))


def build() -> list[dict]:
    return [{**v, "expected": compute(v)} for v in inputs()]


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("wrote", OUT, len(build()), "vectors")
