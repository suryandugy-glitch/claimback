"""Synthetic evaluation of extraction + rules on documents written in different styles.

Run:  python -m backend.evals

Each case writes a policy, a rejection letter and a bill in a different format (date style, currency style,
wording) and states the verdict a careful person would reach. The cases are written by the project authors, so
this measures regression and format robustness, not accuracy on real insurer documents."""
from __future__ import annotations

import sys
from datetime import date

from . import rules
from .extract import extract_all
from .textutil import split_pages

_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _fmt(style: str, d: date) -> str:
    return {
        "long": f"{d.day:02d} {_MONTHS[d.month - 1]} {d.year}",
        "mdy": f"{_MONTHS[d.month - 1]} {d.day}, {d.year}",
        "slash": f"{d.day:02d}/{d.month:02d}/{d.year}",
        "dash": f"{d.day:02d}-{_MONTHS[d.month - 1][:3]}-{d.year}",
        "ordinal": f"{d.day}{'th' if 10 < d.day < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(d.day % 10, 'th')} {_MONTHS[d.month - 1]} {d.year}",
        "iso": d.isoformat(),
    }[style]


def _rs(style: str, n: int) -> str:
    body = f"{n:,}"  # western grouping is fine: the extractor strips separators
    return {"Rs": f"Rs {body}", "Rs.": f"Rs. {body}", "rupee": f"₹{body}", "INR": f"INR {body}"}[style]


def build_case(*, inception, wait="36 months", admission, discharge=None, limit=5000, rate=4500, nights=4, window=48,
               intimation=None, date_style="long", rs="Rs", continuous=True, full=True, cited=("ped", "room", "intim"),
               total=None) -> dict:
    discharge = discharge or date(admission.year, admission.month, min(admission.day + nights, 28))
    intimation = intimation or admission
    total = total or (rate * nights + 100000)
    f, m = (lambda d: _fmt(date_style, d)), (lambda n: _rs(rs, n))
    policy = f"""=== PAGE 1 ===
TEST HEALTH INSURANCE CO. (synthetic)
Policy No: TEST-2024-0001
Insured: Asha Verma
Sum Insured: {m(500000)}
First policy inception date: {f(inception)}
{"Renewals: every year, each without a break in cover" if continuous else "Renewals: see schedule"}

=== PAGE 2 ===
SECTION 4. WAITING PERIODS
4.1 Expenses related to the treatment of a pre-existing disease are excluded only until {wait} of continuous coverage have been
completed since the inception of the first policy.
5.1 Room rent is covered up to {m(limit)} per day.
5.2 A proportionate deduction on other expenses applies only when the room rent charged exceeds the limit in 5.1.
7.1 The Insured or the hospital should inform the Company within {window} hours of admission.
7.2 Delay in intimation shall not by itself be a ground for rejecting a claim if the Insured shows that earlier intimation was not reasonably possible.
9.1 A policyholder may write to the Grievance Officer, who shall reply within 15 days.
"""
    reasons = []
    if "ped" in cited:
        reasons.append("The condition is a pre-existing disease and its treatment is excluded.")
    if "room" in cited:
        reasons.append("The room rent charged exceeded the eligible limit.")
    if "intim" in cited:
        reasons.append(f"Intimation of the emergency admission was received on {f(intimation)}, beyond the stipulated period.")
    numbered = "\n".join(f"{i}. {r}" for i, r in enumerate(reasons, 1))
    if full:
        opening = f"Your claim of {m(total)} for hospitalisation at City Hospital from {f(admission)} to {f(discharge)} is repudiated"
    else:
        opening = (f"Your claim of {m(total)} for hospitalisation at City Hospital from {f(admission)} to {f(discharge)} has been "
                   f"partially settled after a deduction")
    letter = (f"TEST HEALTH INSURANCE CO. (synthetic)\nDate: {f(discharge)}\nRef: TEST/CL/1\n\nTo: Mrs Asha Verma\n"
              f"Subject: Claim decision - Policy No: TEST-2024-0001\n\nDear Madam,\n\n{opening} for the following reasons:\n\n{numbered}\n\nRegards,\nClaims\n")
    bill = f"""CITY HOSPITAL (synthetic)
Patient: Asha Verma
Admission: {f(admission)}
Discharge: {f(discharge)}
Insurer intimation made by hospital: {f(intimation)}

Room rent, {nights} nights at {m(rate)} per day: {m(rate * nights)}
Treatment and procedures: {m(total - rate * nights - 20000)}
Pharmacy and consumables: {m(20000)}
TOTAL: {m(total)}
"""
    return {"policy": policy, "letter": letter, "bill": bill}


def run_case(case: dict) -> dict:
    ex = extract_all(split_pages(case["policy"]), split_pages(case["letter"]), split_pages(case["bill"]))
    return rules.run_checks(ex["facts"], ex["clauses"], ex["cited"])


def _status(out: dict, category: str):
    r = next((r for r in out["reasons"] if r["category"] == category), None)
    return (r["status"], r["strength"]) if r else (None, None)


D = date
CASES = [
    # (name, kwargs, expected {category: (status, strength)}, text that must appear in a ground's finding or None)
    ("waiting period over, long dates", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), cited=("ped",)), {"pre_existing": ("rebutted", "strong")}, "51 months after inception"),
    ("waiting period not over", dict(inception=D(2024, 9, 1), admission=D(2025, 6, 10), cited=("ped",)), {"pre_existing": ("insurer_right", None)}, None),
    ("admission exactly when the waiting period ends", dict(inception=D(2022, 6, 10), admission=D(2025, 6, 10), cited=("ped",)), {"pre_existing": ("rebutted", "strong")}, "36 months after inception"),
    ("admission a day before the waiting period ends", dict(inception=D(2022, 6, 11), admission=D(2025, 6, 10), cited=("ped",)), {"pre_existing": ("insurer_right", None)}, None),
    ("rupee symbol and DD/MM/YYYY dates", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), date_style="slash", rs="rupee", cited=("ped",)), {"pre_existing": ("rebutted", "strong")}, None),
    ("Rs. and 10-Jun-2025 dates", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), date_style="dash", rs="Rs.", cited=("ped",)), {"pre_existing": ("rebutted", "strong")}, None),
    ("US-style June 10, 2025 dates", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), date_style="mdy", rs="INR", cited=("ped",)), {"pre_existing": ("rebutted", "strong")}, None),
    ("ordinal dates (10th June 2025)", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), date_style="ordinal", cited=("ped",)), {"pre_existing": ("rebutted", "strong")}, None),
    ("ISO dates", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), date_style="iso", cited=("ped",)), {"pre_existing": ("rebutted", "strong")}, None),
    ("waiting period written in years", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), wait="3 years", cited=("ped",)), {"pre_existing": ("rebutted", "strong")}, None),
    ("continuity not stated", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), continuous=False, cited=("ped",)), {"pre_existing": ("rebutted", "arguable")}, "depends on your cover having been continuous"),
    ("room rent within limit", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), limit=5000, rate=4500, cited=("room",)), {"room_rent": ("rebutted", "strong")}, "no room-rent deduction applies"),
    ("room rent over limit, full repudiation", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), limit=3000, rate=5000, nights=4, total=120000, cited=("room",)), {"room_rent": ("rebutted", "strong")}, "Rs 72,000 payable out of Rs 1,20,000"),
    ("room rent over limit, partial settlement", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), limit=3000, rate=5000, full=False, cited=("room",)), {"room_rent": ("insurer_right", None)}, None),
    ("intimation in time", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), intimation=D(2025, 6, 11), cited=("intim",)), {"intimation": ("rebutted", "strong")}, "within the limit"),
    ("intimation late but policy excuses delay", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), intimation=D(2025, 6, 13), cited=("intim",)), {"intimation": ("rebutted", "arguable")}, "about 72 hours"),
    ("three reasons at once", dict(inception=D(2021, 3, 1), admission=D(2025, 6, 10), intimation=D(2025, 6, 13)), {"pre_existing": ("rebutted", "strong"), "room_rent": ("rebutted", "strong"), "intimation": ("rebutted", "arguable")}, None),
    ("insurer right on one, wrong on another", dict(inception=D(2024, 9, 1), admission=D(2025, 6, 10), limit=3000, rate=5000, total=120000), {"pre_existing": ("insurer_right", None), "room_rent": ("rebutted", "strong")}, None),
]


def run_all() -> list[dict]:
    results = []
    for name, kwargs, expected, must_say in CASES:
        out = run_case(build_case(**kwargs))
        got = {c: _status(out, c) for c in expected}
        ok = got == expected
        if ok and must_say:
            ok = any(must_say in g["finding"] for g in out["grounds"])
        results.append({"name": name, "ok": ok, "expected": expected, "got": got})
    # garbage in must not crash and must not invent grounds
    junk = run_case({"policy": "lorem ipsum", "letter": "dolor sit amet", "bill": "consectetur"})
    results.append({"name": "unrelated text produces no grounds and no crash", "ok": junk["grounds"] == [] and junk["reasons"] == [], "expected": "[]", "got": junk["grounds"]})
    return results


def main() -> int:
    results = run_all()
    width = max(len(r["name"]) for r in results)
    for r in results:
        print(f"{'PASS' if r['ok'] else 'FAIL'}  {r['name']:<{width}}" + ("" if r["ok"] else f"  expected {r['expected']} got {r['got']}"))
    passed = sum(r["ok"] for r in results)
    print(f"\n{passed}/{len(results)} synthetic cases passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
