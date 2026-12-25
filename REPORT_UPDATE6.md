# Update 6 Report — Company-ready polish (LOCAL ONLY)

Status: built and tested locally. **Not pushed, not deployed.** The
live app still shows Update 5. Waiting for Dhruv's OK before push/deploy.
No API key added; the Groq key stays for last, after Update 6.

## What was done

### 1. User + bug-hunter rounds — bugs found and fixed

Probed edge inputs first (empty/huge/corrupt/scanned/duplicate PDFs,
weird/Hinglish/Hindi questions, empty storyboard edits, deleting all
scenes, long narration, XSS in titles/callouts/filenames, invalid
settings), confirmed each bug, fixed it, and added regression tests
(`tests/test_update6.py`, 28 new tests).

| # | Bug found | Fix |
|---|---|---|
| 1 | **Hindi PDFs were unsearchable** — the tokenizer only kept `[a-z0-9]`, so Devanagari text produced zero tokens and every Hindi question answered "not found". Sentence splitting also ignored the danda (।). | Unicode-aware tokenizer (combining marks + Devanagari block, danda excluded); sentence split on `।`. Hindi question now finds the Hindi passage with citation. |
| 2 | **Greetings answered "not found"** — "hii", "hello", "namaste", empty and "???" questions all got the not-found message. | Friendly small-talk replies (greeting / thanks / empty guidance) in English + Hinglish words; Hindi questions are not mistaken for small talk. |
| 3 | **Hinglish questions matched poorly** — question words (kya, hai, samjhao…) polluted retrieval. | Hinglish stopwords added; content words drive the match. |
| 4 | **Same filename merged two PDFs** — uploading two different `notes.pdf` files merged citations and per-file stats into one name. | Later same-name files get a distinct display name (`notes (2).pdf`); citations/stats stay separate. |
| 5 | **Page limit checked after extraction** — a PDF with thousands of pages was fully extracted before being rejected. | Page count is checked before extracting any text, against the remaining page budget. |
| 6 | **Empty/huge scene edit crashed the app** — clearing narration and pressing Save raised an uncaught error. | Edit/move/delete actions show a friendly in-app error and keep the old scene; narration capped at 4000 characters per scene with guidance. |
| 7 | **Storyboard validation had no caps** — 100 scenes, 500-char icons, 5000-char visuals, negative/huge page numbers, 200-char keywords were all accepted (also from LLM JSON). | Max 30 scenes; icon/visual/keyword caps; page numbers filtered to valid range. |
| 8 | **Move with direction 0 moved the scene** up. | Direction 0 is a no-op. |
| 9 | **Markdown injection via filenames/PDF text** — a file named `[click](http://evil)` became a live link in the UI and chat export; brackets in filenames broke citations. | Filenames, messages, sources, coverage, storyboard title, and extractive sentences are Markdown-escaped; citation filenames have brackets neutralised. Mode label HTML-escaped. |
| 10 | **Subtitle corruption** — narration containing `-->` broke SRT/VTT cue timing. | `-->` sanitised in subtitle text. |
| 11 | **Stale storyboard risk** — the storyboard signature used names/counts, so replacing a PDF with a same-name/same-size file could keep old scenes. | Signature now uses per-file content hashes. |
| 12 | **Corrupt storyboard state could crash the page.** | Loading is guarded with a friendly "generate again" error. |

Checked and already correct (no change): empty-storyboard player
empty-state, delete-last-scene guard, MP4 scene/word caps, player XSS
escaping (`textContent` + `\u003c` JSON), duplicate/corrupt/empty/
oversized file messages, invalid language/audience/style/voice/format
fallbacks. Contrast: all custom text/background pairs pass WCAG AA
(minimum 4.53:1; body text 7.6–14.8:1).

### 2. Company README

Rewritten: live link first, 2-minute demo flow, features, Mermaid
architecture diagram, tech-stack table with reasons, project layout,
run-locally, configuration (variable names only), testing, privacy/
limits, roadmap (Updates 1–6 done), author Dhruv Mathur. No image
references (the GitHub push route is text-only, so screenshots stay
local — see demo assets). License is **not added**: Dhruv chose no license yet; README says
no license chosen, all rights reserved by Dhruv Mathur.

### 3. CI + repo hygiene

- `.github/workflows/ci.yml` — pytest on Python 3.12 for pushes to
  `main` and pull requests.
- `.gitignore` — added `.DS_Store`, `*.log` (secrets/venv/caches were
  already covered).
- `DEPLOYMENT.md` — dependency list corrected (Pillow/edge-tts/
  imageio-ffmpeg included).
- No LICENSE file (Dhruv chose no license yet).

### 4. UI polish

Footer now says Updates 1–6 with author credit; sidebar/step copy
mentions the cartoon explainer + voice/MP4; empty-question guard in
chat. No layout or colour changes (contrast already AA).

### 5. Demo assets (local)

- Preview collage (actual app-code frames + sample PDFs, labelled not
  a live screenshot): `your_files/ai-pdf-assistant-update6-preview.png`
- 90-second recording script: `docs/DEMO_SCRIPT.md` (also copied to
  `your_files/ai-pdf-assistant-demo-script.md`)

## How it was verified

- Full test suite: **80 passed** (52 previous + 28 new), Python 3.12.
- Bug probes run before/after each fix (Hindi search, greetings,
  same-name PDFs, caps, injection).
- AppTest end-to-end: load samples → starter question cited →
  generate storyboard (8 scenes) → Create MP4 button present →
  empty-narration edit shows friendly error, scene preserved →
  "namaste" gets greeting reply. No exceptions.
- Headless Streamlit health check: `/healthz` 200.
- Secret scan over the snapshot: clean, no key patterns.

## Files changed / added

- Changed: `app.py`, `pdf_assistant/core.py`, `pdf_assistant/llm.py`,
  `pdf_assistant/storyboard.py`, `pdf_assistant/video.py`,
  `README.md`, `DEPLOYMENT.md`, `.gitignore`
- Added: `tests/test_update6.py`, `.github/workflows/ci.yml`,
  `docs/DEMO_SCRIPT.md`, `REPORT_UPDATE6.md`
- Local only (not in repo): preview collage PNG, demo script copy,
  `ai-pdf-assistant-update6.zip`

## Remaining limits (honest)

- Groq AI mode still untested live — key goes in last (steps below).
- OCR for scanned PDFs, semantic embeddings, and AI scene artwork
  remain roadmap items.
- TF-IDF retrieval still matches shared words (weaker on paraphrase).
- No LICENSE — Dhruv chose no license yet; all rights reserved.
- README has no screenshot because the push route is text-only; the
  collage can be added later via a normal git push or GitHub web UI.

## Next step after Dhruv's OK

1. Push Update 6 to GitHub `main`, verify CI passes, confirm the
   Streamlit redeploy, and live-check: samples → question → greeting
   → storyboard → player → Create MP4.
2. Then the Groq key, last, entered by Dhruv himself:
   - Open https://share.streamlit.io and sign in.
   - Open the app's ⋮ menu → **Settings → Secrets**.
   - Paste exactly (with his own free Groq key inside the quotes):
     `GROQ_API_KEY = "your-groq-key-here"` and press **Save**.
   - The app restarts; the sidebar should show **Groq AI mode**.
   - Tell Muse, and live AI Q&A / summary / Hindi-Hinglish
     storyboard rewriting will be tested together.
   - Never paste the key in chat or GitHub.
