# Update 8 — Auto-retry storyboard JSON (local, awaiting Dhruv's OK)

Date: 2026-12-25

## Why
Live Hindi storyboard test after Update 7: first Groq attempt returned
malformed JSON (`Expecting ',' delimiter...`) and the app fell back to
extractive scenes; manually regenerating worked with full Hindi narration.
Users should not need that manual retry.

## What changed (local only)
- `pdf_assistant/storyboard.py` — `generate_storyboard` now retries **once**
  automatically when the provider reply is malformed JSON or invalid scenes
  (including missing/invalid citations). The retry adds a repair instruction:
  reply with only one valid JSON object, properly quoted/escaped.
- Provider HTTP errors (e.g. 403/401) are **not** retried — they would fail
  again and waste time; the app falls back immediately with the same notice.
- If the retry also fails, behaviour is unchanged: extractive storyboard
  with a clear fallback notice. User always gets editable scenes.
- `tests/test_update8.py` — 3 new tests: bad JSON then good succeeds with
  repair prompt sent; bad JSON twice falls back after exactly one retry;
  provider HTTP error is not retried.

## Tests
- **86 passed** (83 previous + 3 new), 2026-12-25.
- No UI change, no new dependency, no key touched.

## After Dhruv's OK
Push `pdf_assistant/storyboard.py`, `tests/test_update8.py`,
`REPORT_UPDATE8.md` to GitHub `main`; Streamlit redeploys; live retest Hindi
storyboard generation.
