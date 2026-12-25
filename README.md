# 📄 AI PDF Assistant

**Live demo: https://ai-pdf-assistant-dhruv.streamlit.app/** — free,
no sign-up, no API key needed. Press **▶️ Try sample PDFs** and demo
it in one click.

Upload one or more PDFs and:

- **Ask questions** — answers cite the exact **source file + page
  number**, with the passages shown under Sources.
- **Summarize** the whole document into cited key points.
- **Explain the whole PDF as a cartoon** — editable scenes with a
  narration script, an animated player where callout points reveal
  one by one with captions and voice, and a **downloadable narrated
  MP4** (16:9 or 9:16) with SRT/VTT subtitles.

Built by **Dhruv Mathur** (Jaipur, India) as an original free version
of the PDF-to-cartoon idea, similar in spirit to DistilBook — no
third-party artwork, templates, or paid services. Everything runs on
free tiers with no card: Streamlit Community Cloud hosting, local
TF-IDF retrieval, free Edge/Google voices, and an optional free Groq
key for fuller AI answers (added last, in host secrets).

## Demo flow (2 minutes)

1. Open the [live demo](https://ai-pdf-assistant-dhruv.streamlit.app/)
   and press **▶️ Try sample PDFs** in the sidebar (or upload your own).
2. Ask a starter question — note the `[file.pdf, p. N]` citations and
   the **Sources** expander. Try **📝 Summarize PDFs** too.
3. Scroll to **🎬 Explain as Cartoon**, pick language / audience /
   length / style, and **Generate cartoon storyboard**. Edit any
   scene's title, narration, or callout points.
4. Press **Play** in **▶️ Watch cartoon** — callouts reveal in time
   with captions; toggle **🔊 Voice** to hear narration instantly.
5. In **🎙️ Voice + MP4 download**, choose a voice and format, press
   **Create MP4**, then preview and download the video + subtitles.

## Features

- **Cited Q&A over multiple PDFs** — up to 10 PDFs, 25 MB each,
  300 pages total; per-file stats; duplicate, corrupt, empty,
  oversized, and scanned/image PDFs get clear messages and never
  crash the app (OCR planned).
- **Free no-key mode** — answers and summaries come directly from the
  document's own passages, clearly labelled; nothing leaves the app.
  Hindi (Devanagari) and Hinglish questions are searchable too.
- **Groq primary (free) / OpenAI optional** — when a key is configured
  in host secrets, answers are written by the model grounded only in
  retrieved passages, with automatic extractive fallback on failure.
- **Editable cartoon storyboard** — language (English/Hindi/Hinglish),
  audience (Kids/Student/General), length (~1/3/5 min ≈ 5/8/12
  scenes), style (Cartoon Classroom / Hand-drawn Whiteboard / Motion
  Explainer). Every scene has narration, visual description, on-screen
  caption, 3–5 callout points, duration estimate, and a source
  citation. Edit, move, delete, and download as Markdown/JSON.
  Coverage (pages covered / total) is always shown — long PDFs are
  condensed evenly, never silently.
- **Animated player** — one self-contained HTML/CSS/JS file, no
  external assets. Own SVG scene visuals, numbered callouts revealing
  with the narration, captions toggle, play/pause/previous/next/
  restart/seek/speed/scene-jump/fullscreen, source page always
  visible, reduced-motion respected, PDF text escaped against markup
  injection.
- **Voice + MP4** — instant browser voice in the player, plus a
  server-rendered MP4: free Edge neural voices (Indian English
  Neerja/Prabhat, Hindi Swara/Madhur) with Google voice backup and an
  honest captioned-silent fallback if both are unreachable. Frames
  match the player, timing comes from the real voice audio, output is
  **1280×720 or 720×1280 H.264/AAC + SRT + VTT**, capped at 14 scenes /
  1000 narration words and cached by storyboard hash.
- **Chat history** with sources per answer, Markdown chat download,
  clear-chat, starter questions, and a mode indicator that never
  shows any key.

## Architecture

```mermaid
flowchart TD
    A[PDFs / sample PDFs] --> B[pdfplumber<br/>page-aware extraction]
    B --> C[Chunking within pages<br/>exact page metadata]
    C --> D[TF-IDF index<br/>free, local, Unicode-aware]
    D --> E[Top passages]
    E --> F{Groq key set?}
    F -- yes --> G[Groq / OpenAI<br/>grounded, cited answer]
    F -- no / failure --> H[Extractive answer<br/>from the passages]
    C --> I[Storyboard<br/>sentences sampled across<br/>the whole document]
    I --> J[Editable scenes + callouts<br/>every scene cited]
    J --> K[Animated player<br/>SVG visuals, captions,<br/>browser voice]
    J --> L[Free TTS per sentence<br/>Edge, then Google]
    L --> M[Pillow frames timed<br/>to real audio]
    M --> N[ffmpeg H.264/AAC<br/>MP4 16:9 / 9:16 + SRT/VTT]
```

Retrieval is a small pure-Python TF-IDF index with cosine similarity:
no paid embeddings and no model download, which keeps the free demo
fast. Honest limit: TF-IDF matches shared words, so it is weaker than
semantic embeddings when a question paraphrases the document. The
index sits behind a small interface so embeddings can replace it
later without changing the UI.

```
app.py                    Streamlit UI (entry point)
.streamlit/config.toml    theme (light, high-contrast)
pdf_assistant/
  core.py                 extraction, chunking, TF-IDF, extractive
                          answer/summary, chat export, small talk
  llm.py                  Groq/OpenAI selection, grounded Q&A, summary
  sample.py               built-in sample PDFs (generated in code)
  storyboard.py           cartoon scenes + callouts, validation, export
  player.py               animated player (self-contained HTML/CSS/JS)
  video.py                MP4 export: free TTS, Pillow frames, ffmpeg
tests/                    80 automated tests (LLM/TTS mocked)
.github/workflows/ci.yml  CI: pytest on Python 3.12
DEPLOYMENT.md             step-by-step free deployment guide
REPORT_UPDATE*.md         per-update build/test reports
```

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| UI / hosting | Streamlit + Streamlit Community Cloud | Free, no card, Python-only |
| PDF extraction | pdfplumber | Page-aware text for exact citations |
| Retrieval | Pure-Python TF-IDF + cosine | Free, local, no model download |
| AI answers (optional) | Groq `openai/gpt-oss-20b`, OpenAI optional | Free tier; extractive fallback |
| Player | Own HTML/CSS/JS + SVG | No CDN, no artwork cost, XSS-safe |
| Voice | Edge neural TTS, Google TTS backup, browser speech | Free, no key, Hindi + Indian English |
| Video | Pillow frames + bundled ffmpeg (`imageio-ffmpeg`) | Works on hosts without system ffmpeg |

## Run locally

Python 3.12 recommended (3.10+ works).

```bash
pip install -r requirements.txt
streamlit run app.py
```

No key is needed — press **Try sample PDFs** or upload your own.

## Configuration (names only — never commit real keys)

Keys go in the **host's secrets settings** (Streamlit Cloud → app
⋮ menu → Settings → Secrets), never in code, chat, or GitHub:

```toml
GROQ_API_KEY = "your-free-groq-key"
# GROQ_MODEL = "openai/gpt-oss-20b"   # optional, this is the default
```

| Variable | Required | Default |
|---|---|---|
| `GROQ_API_KEY` | No (free key from Groq Console) | — |
| `GROQ_MODEL` | No | `openai/gpt-oss-20b` |
| `OPENAI_API_KEY` | No (optional fallback) | — |
| `OPENAI_MODEL` | No | `gpt-4o-mini` |

Locally, copy `.env.example` to `.env` / export the variables.
Deployment steps: [DEPLOYMENT.md](DEPLOYMENT.md).

## Testing

```bash
pip install -r requirements.txt pytest
python -m pytest tests/ -q
```

80 tests cover extraction limits, citations, Hindi/Hinglish search,
greetings, duplicate/same-name/corrupt PDFs, storyboard generation
and validation caps, player safety (XSS), voice/MP4 timeline and
subtitles, and full sample flows. CI runs the suite on Python 3.12
for every push and pull request.

## Privacy and limits (shown in the app, never silent)

- Uploaded files are processed **in memory for the session only**;
  the app does not store them. In AI mode, passages matching your
  question are sent to the configured provider. Narration text is
  sent to the free voice service only when you press **Create MP4**.
  In free no-key Q&A mode, nothing leaves the app.
- Limits: 10 PDFs · 25 MB each · 300 pages total · storyboard is a
  condensed explanation with coverage shown · MP4 capped at
  14 scenes / 1000 narration words.
- Scanned/image PDFs have no readable text yet — OCR is planned.
- Full Hindi/Hinglish narration *rewriting* needs the Groq key;
  no-key mode localizes labels/intro/recap and never fake-translates
  the document's sentences. Hindi voice already works.
- Central visuals are original SVG/shape templates, not AI artwork.
  Hindi text inside MP4 frames needs a Devanagari font on the host
  (voice and subtitles are unaffected); the app notes this.

## Roadmap

1. ✅ Smart Q&A foundation — multi-PDF, citations, chat, summary
2. ✅ Polished UI + sample PDFs + live Streamlit demo
3. ✅ Cartoon storyboard — editable cited scenes
4. ✅ Animated player — callout reveals + captions
5. ✅ Voice narration + MP4 download with subtitles
6. ✅ Company-ready polish — bug hunt, CI, docs, demo assets
7. ⏳ Groq key added at last in host secrets + live AI verification
8. 🔜 OCR for scanned PDFs · semantic embeddings · AI scene artwork

## Author

**Dhruv Mathur** — MCA student, Jaipur, India.
GitHub: [@dhruvmathur78-dev](https://github.com/dhruvmathur78-dev)

License: no license has been chosen yet. All rights reserved by
Dhruv Mathur — please ask before reusing the code.
