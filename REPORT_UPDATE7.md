# Update 7 — Groq HTTP 403 fix (local, awaiting Dhruv's OK)

Date: 2026-12-25

## What happened live
Dhruv saved a fresh `GROQ_API_KEY` in Streamlit Secrets. The live app correctly
showed **Mode: Groq AI mode** (secret is being read), but every AI call fell
back with **"Provider returned HTTP 403"** — chat, summarize, and Hindi
storyboard all used the extractive fallback. Rechecked after 60 seconds; same
403, so it was not secrets propagation delay. The key itself was not the
problem to chase first: this exact 403 happened on Restaurant AI on
2026-12-20 and was traced to Groq's edge (Cloudflare, error 1010) rejecting
Python's default `Python-urllib` User-Agent.

## Fix (local only)
- `pdf_assistant/llm.py`: provider requests now send
  `User-Agent: AIPDFAssistant/1.0` and `Accept: application/json`.
- Same file: for Groq `gpt-oss` models, payload now sets
  `reasoning_effort: "low"` and `max_completion_tokens: 2000`, so reasoning
  cannot consume the whole budget and return empty visible text (the second
  Restaurant AI lesson).
- `tests/test_update7.py`: 3 new tests (User-Agent/Accept headers actually
  sent, gpt-oss payload params, OpenAI payload unchanged).

## Tests
- **83 passed** (80 previous + 3 new), Python venv, 2026-12-25.
- No key used or seen; secret scan not needed (no secret material touched).

## After Dhruv's OK
Push to GitHub `main`, Streamlit redeploys, then live retest: sidebar Groq AI
mode, paraphrased question (real AI answer + citations, no fallback notice),
Summarize, Hindi storyboard (full Hindi narration). If 403 persists after
this fix, next suspects are key validity/model access for that key — checked
in Groq Console without exposing the key.
