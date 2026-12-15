# ClaimBack

An AI agent that helps patients prepare appeals against health-insurance claim rejections.

Upload or paste the policy, the rejection letter and the hospital bill. ClaimBack compares the insurer's stated reasons with the policy's own clauses and returns:

- **Grounds for appeal**, each rated `strong`, `arguable` or `weak`
- **A verified citation for every ground.** The quoted clause must appear word for word in the uploaded policy (smart quotes, dashes, line-break hyphens and page breaks are handled). Anything that does not is downgraded to `weak` and flagged as unverified, and the result says how many citations checked out.
- **A ready-to-edit appeal letter** (English, Hindi or Bengali), with print-to-PDF
- **An escalation path** (the insurer's Grievance Officer, then the Insurance Ombudsman)

> Not legal advice. ClaimBack helps you prepare and file a stronger appeal. Review everything before sending.

## Live demo

https://chakrabortydisha841-tech.github.io/claimback/ is a static demo of the sample case, deployed from `docs/` by GitHub Actions. It runs the clause checks in your browser. Analysing your own documents needs the server below.

## How it works

1. **Ingest.** PDF (via `pypdf`), `.txt` or pasted text, split into pages. Size, page-count and file-type limits apply; scanned PDFs are reported, not silently ignored.
2. **Reason.** Claude compares the rejection letter and bill against the policy and returns structured JSON. Documents are untrusted data: they sit inside tags with a random suffix so a document cannot close its own tag or issue instructions.
3. **Validate.** Model output is coerced into a strict shape (unknown strengths become `weak`).
4. **Verify.** Every quoted clause is searched in the policy text. This is the anti-hallucination step.
5. **Present.** Grounds with the highlighted source page, the letter, and the escalation timeline.

## Run locally

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=your-key     # optional: without it only the built-in sample case works
uvicorn backend.main:app --reload
```

Open http://localhost:8000. The same page works as the UI and detects the server automatically. Click **Run the sample case**.

The sample (`samples/`) is entirely fictional: a Rs 1,80,000 claim rejected as "pre-existing disease" even though the policy's own 36-month waiting period ended about 15 months before admission.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

29 tests cover citation verification (including fabricated and short quotes), parsing, PDF reading, model-output validation, prompt-injection delimiters, upload limits, rate limiting, CORS and the API. CI runs them on every push.

## Deploy

**Server (live analysis):** connect the repo to Render (`render.yaml` is included) and set `ANTHROPIC_API_KEY`. Optional settings:

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Enables live analysis |
| `CLAIMBACK_MODEL` | `claude-sonnet-5-5` | Model used |
| `CLAIMBACK_RATE_LIMIT` | `6` | Live analyses per IP per 10 minutes |
| `CLAIMBACK_CORS_ORIGINS` | `*` | Comma-separated origins allowed to call the API |

The sample case keeps working if the key is missing, the API fails or the rate limit is hit.

**Static demo (GitHub Pages):** in the repo, go to Settings, then Pages, and set Source to **GitHub Actions**. To let the Pages site use your server, put its address in `docs/config.js`.

## Limits

- Scanned PDFs need OCR, which is not built in. Paste the text instead.
- The rate limiter is in memory and per process, so it resets on restart and is not shared between instances.
- Time limits for the Insurance Ombudsman beyond what the policy states must be checked on official sources.
- Demo mode returns a prepared analysis for the unedited sample only; citations are still verified on the actual text.
- Uploaded documents are sent to the AI provider in live mode. Do not upload anything you are not comfortable sharing.
