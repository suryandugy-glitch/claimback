# ClaimBack

An AI agent that helps patients prepare appeals against health-insurance claim rejections.

Upload the policy, the rejection letter and the hospital bill. ClaimBack compares the insurer's stated reasons with the policy's own clauses and returns:

- **Grounds for appeal**, each rated `strong`, `arguable` or `weak`
- **A verified citation** for every ground: the quoted clause must appear word-for-word in the uploaded policy, otherwise the ground is downgraded to `weak` and flagged as unverified
- **A ready-to-edit appeal letter** (English, Hindi or Bengali)
- **An escalation path** (insurer's Grievance Officer, then the Insurance Ombudsman)

> Not legal advice. ClaimBack helps you prepare and file a stronger appeal. Review everything before sending.

## How it works

1. Ingest: PDF (via `pypdf`) or pasted text, split into pages.
2. Reason: Claude compares the rejection letter and bill against the policy and returns structured JSON.
3. Verify: every quoted clause is searched in the policy text. This is the anti-hallucination step.
4. Present: grounds with highlighted source page, the letter, and the escalation timeline.

Documents are treated as untrusted data in the prompt, so instructions hidden inside an uploaded file are ignored.

## Live demo

https://chakrabortydisha841-tech.github.io/claimback/ (static demo of the sample case, deployed from `docs/` by GitHub Actions)

## Run locally

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=your-key     # optional: without it, only the built-in sample case works
uvicorn backend.main:app --reload
```

Open http://localhost:8000 and click **Load sample case**, then **Analyze my claim**.

The sample case (`samples/`) is entirely fictional: a Rs 1,80,000 claim rejected as "pre-existing disease" even though the policy's own 36-month waiting period ended about 15 months before admission.

## Deploy

Connect this repo to Render (a `render.yaml` is included) and set `ANTHROPIC_API_KEY`. The sample case keeps working even if the key is missing or the API fails.

## Limits

- Scanned PDFs need OCR, which is not built in yet. Paste the text instead.
- Escalation time limits beyond what the policy states must be checked on official Ombudsman sources.
- Demo mode returns a prepared analysis for the sample policy only; citations are still verified live.
