# ClaimBack

An agent that helps patients prepare appeals against health-insurance claim rejections.

Upload or paste the policy, the rejection letter and the hospital bill. ClaimBack reads the dates, limits and amounts, checks every reason the insurer gave against the policy's own clauses, and returns:

- **A reason-by-reason scoreboard.** For each reason in the rejection letter: *insurer is wrong*, *insurer appears right*, *could not check*, or *not checked*. It says when the insurer is right.
- **Grounds for appeal**, each rated `strong`, `arguable` or `weak`, with the arithmetic shown ("51 months after inception, 15 after the 36-month waiting period ended").
- **A verified citation for every ground.** The quoted clause must appear word for word in the uploaded policy (smart quotes, dashes, line-break hyphens and page breaks are handled). Anything that does not is downgraded to `weak` and flagged.
- **A timeline** of policy inception, waiting-period end, admission, intimation and discharge.
- **Consistency checks** across the three documents (names, policy number, claimed amount vs bill, bill arithmetic, date order).
- **A ready-to-edit appeal letter** (print to PDF), an **escalation path**, and a **follow-up reminder** (`.ics`).

> Not legal advice. ClaimBack helps you prepare and file a stronger appeal. Review everything before sending.

## Design

**The numbers never come from the AI.** A deterministic engine (`backend/extract.py`, `backend/rules.py`) extracts facts and decides each check. It works with no API key and no network. The AI layer is optional: it writes the letter (in English, Hindi or Bengali) and may add grounds for reasons the engine could not settle. If the AI disagrees with a computed result, the computed result wins.

1. **Ingest.** PDF (`pypdf`), `.txt` or pasted text, split into pages. Size, page-count and file-type limits apply. Scanned PDFs are reported, not silently ignored.
2. **Extract.** Dates in six formats, amounts as `Rs`, `Rs.`, `₹` or `INR`, waiting periods in months or years, and the clauses that matter. Every fact keeps its source.
3. **Check.** Pre-existing-disease waiting period, room-rent proportionate deduction, intimation window, and cross-document consistency. Missing facts give "could not check", never a guess.
4. **Verify.** Every quoted clause is searched in the policy text.
5. **AI (optional).** Long policies are searched with BM25 rather than truncated. Personal identifiers (email, PAN, Aadhaar, phone, account numbers) are masked before text leaves the server. Documents sit inside tags with a random suffix and the prompt treats them as untrusted data. A failure or rate limit falls back to the rule-based result with a notice, not an error.
6. **What-if lab.** In the browser, every extracted fact is editable. The checks re-run instantly in a JavaScript port of the same engine (`docs/checks.js`), so you can fix a misread date and watch the verdict change. A test proves the JS and Python engines give identical results on 30 vectors.

## Live demo

https://chakrabortydisha841-tech.github.io/claimback/ runs the engine entirely in your browser on two sample cases and lets you play with the facts. It is deployed from `docs/` by GitHub Actions. Analysing your own documents needs the server below.

## Run locally

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=your-key     # optional: everything except the AI letter works without it
uvicorn backend.main:app --reload
```

Open http://localhost:8000. The same page works as the UI and detects the server automatically. Load sample A (the insurer is wrong) or sample B (the insurer is partly right), or paste your own documents.

The samples in `samples/` are entirely fictional.

## Tests and evaluation

```bash
pip install -r requirements-dev.txt
pytest                                   # 82 tests: API, engine, verification, privacy, retrieval, evals
python -m backend.evals                  # 19 synthetic cases across date and currency formats
node --test tests/js/checks.test.mjs     # Python and JavaScript engines agree
python tests/gen_vectors.py              # regenerate parity vectors after changing rules
python scripts/build_demo.py             # regenerate docs/sample.json after changing the engine
```

Tests fail if the generated vectors or `docs/sample.json` are stale. The evaluation cases are written by the project authors, so they measure regressions and format robustness, not accuracy on real insurer documents. CI runs everything on every push.

## Deploy

**Server:** connect the repo to Render (`render.yaml` is included). Add `ANTHROPIC_API_KEY` to turn on the AI letter.

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Enables the AI layer |
| `CLAIMBACK_MODEL` | `claude-sonnet-5-5` | Model used |
| `CLAIMBACK_RATE_LIMIT` | `6` | AI analyses per IP per 10 minutes |
| `CLAIMBACK_CORS_ORIGINS` | `*` | Comma-separated origins allowed to call the API |
| `CLAIMBACK_REDACT` | `1` | Set to `0` to stop masking identifiers before AI calls |

**Static demo (GitHub Pages):** in the repo, go to Settings, then Pages, and set Source to **GitHub Actions**, then re-run the "Deploy demo to GitHub Pages" workflow. To let the Pages site use your server, put its address in `docs/config.js`.

## Limits

- The extractor is tuned for Indian health policies written in English. Other layouts fall back to "could not check" and editable facts.
- Scanned PDFs need OCR, which is not built in. Paste the text instead.
- The AI layer has not been evaluated against a live model in this repository's tests; the model is faked there.
- The rate limiter is in memory and per process.
- Time limits for the Insurance Ombudsman beyond what the policy states must be checked on official sources.
- With an API key, uploaded text (masked) is sent to the AI provider. Masking covers common identifiers, not names.
