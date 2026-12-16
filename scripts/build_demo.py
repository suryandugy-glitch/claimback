"""Regenerate docs/sample.json: the two sample cases with their analysis, computed by the same engine the
server uses. The static GitHub Pages demo shows exactly this output. A test fails if the file is stale."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import pipeline  # noqa: E402
from backend.main import SAMPLE_CASES, sample_texts  # noqa: E402
from backend.textutil import split_pages  # noqa: E402


def build() -> dict:
    samples = {}
    for case, label in SAMPLE_CASES.items():
        t = sample_texts(case)
        pp, lp, bp = split_pages(t["policy"]), split_pages(t["letter"]), split_pages(t["bill"])
        result = pipeline.assemble(pipeline.prepare(pp, lp, bp), pp, None, [])
        samples[case] = {"label": label, **t, "result": result}
    return {"samples": samples}


def main() -> None:
    out = ROOT / "docs" / "sample.json"
    out.write_text(json.dumps(build(), ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
