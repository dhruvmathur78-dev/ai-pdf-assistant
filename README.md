# 📄 AI PDF Assistant

Upload one or more PDFs, ask questions, and get answers with **source file
+ page citations**, summarize the whole document in key points, or
**explain the whole PDF as editable cartoon scenes, watch them in
an animated player with voice, and download a narrated MP4**.
No PDF handy? Press **▶️ Try sample PDFs** and demo it in one click.

> **Live demo:** https://ai-pdf-assistant-dhruv.streamlit.app/
> (free no-key mode; the Groq key is added at last in host secrets)

> **Cartoon explainer:** Update 3 adds the editable storyboard
> (script → scenes), Update 4 the animated player (callouts reveal
> one by one with captions), and Update 5 voice + MP4 download
> (instant browser voice in the player, plus a narrated MP4 with
> subtitles) — an original free version of the PDF-to-cartoon idea,
> similar in spirit to DistilBook.

## Preview

A real screenshot of the live app will be added here after deployment.
Until then, press **▶️ Try sample PDFs** in the app to see cited answers
and a summary in one click.

## Features

- **🎙️ Voice + MP4 download** — two free voice paths, no key needed.
  In the player, **Voice: On** speaks the narration sentence by
  sentence with the device/browser voice (Indian English / Hindi
  chosen by storyboard language; Devanagari sentences use Hindi).
  **Create MP4** renders a downloadable video server-side: narration
  recorded with a free Edge neural voice (Indian English Neerja/
  Prabhat, Hindi Swara/Madhur; Hinglish uses Indian English), Google
  voice as automatic backup, and — if both are unreachable — captions
  with a silent track and a clear notice, never fake voice. Frames
  match the player (title bar, central visual, callouts revealing
  with the active one highlighted, burned-in captions toggle, source
  citation, progress), segment timing comes from the real voice
  audio, and you get **MP4 (16:9 1280×720 or 9:16 720×1280) + SRT +
  VTT subtitles** with an in-app preview. Rendering is capped
  (14 scenes / 1000 narration words) and cached by storyboard hash,
  so edits simply ask for a re-render.
- **▶️ Watch cartoon (animated player)** — press Play and the scenes
  play on a 16:9 stage: own SVG cartoon visual per scene (teacher,
  flow arrows, diagram, comparison, timeline, checklist), numbered
  callout boxes revealing one by one in time with the narration,
  captions bar with on/off toggle, source page always visible, and
  Play/Pause, Previous/Next, Restart, seek bar, 1x/1.5x/2x speed,
  scene jump, and fullscreen. Style themes match the storyboard
  style (Cartoon Classroom / Hand-drawn Whiteboard / Motion
  Explainer); animation respects reduced-motion settings. Player
  timing is estimated from narration length and the optional browser
  voice follows the same sentence schedule; the player is one
  self-contained HTML file with no external assets, and PDF text is
  escaped so it can never inject markup.
- **🎬 Explain as Cartoon (storyboard)** — turn the whole PDF into
  editable cartoon scenes: choose language (English/Hindi/Hinglish),
  audience (Kids/Student/General), length (~1/3/5 minutes ≈ 5/8/12
  scenes), and style (Cartoon Classroom / Hand-drawn Whiteboard /
  Motion Explainer). Each scene has a title, simple narration script,
  visual description, on-screen caption, icon, 3-5 callout points
  (short labels shortened from the scene's own sentences), duration
  estimate, and source file + page citation. Edit (including
  callouts, one per line), move, or delete scenes, then
  download the storyboard as Markdown or JSON. In free no-key mode the
  narration is selected from the PDF's own sentences across the whole
  document (intro + concepts + recap); Hindi/Hinglish localizes labels
  and intro/recap, while full Hindi/Hinglish rewriting activates when
  the Groq key is added at last. Long PDFs are condensed evenly and
  the app says how many pages the scenes cover — never silently.
- **One-click sample PDFs** — two built-in documents (water cycle +
  photosynthesis) generated in code, loaded through the same pipeline as
  real uploads, so anyone can try cited answers instantly
- **Starter questions** that match the loaded documents
- **Multiple PDFs** at once, with per-file stats (pages, characters, sections)
- **Page citations** on every answer and summary point, e.g. `[notes.pdf, p. 3]`,
  with a Sources expander showing the exact passages
- **Chat history** that survives reruns, sources saved per answer
- **Summarize button** — key points with citations
- **Download chat** as Markdown, including sources; **Clear chat** button
- **Mode indicator** — clearly shows Free no-key / Groq / OpenAI mode
  (never shows any key)
- **Clear errors** for corrupt, empty, duplicate, oversized, and
  scanned/image PDFs (OCR planned later) — one bad file never crashes the app
- **Caching by file content**, so questions never re-extract the PDFs
- **Free no-key mode:** with no API key, answers/summaries come directly
  from the document passages, clearly labelled
- **Groq primary (free)** for fuller AI answers, OpenAI optional fallback,
  automatic extractive fallback if a provider fails

## How it works

```
PDFs / sample PDFs ──► pdfplumber (page-aware extraction)
     ──► chunking within pages (keeps exact page metadata)
     ──► TF-IDF index (free, local, no model download)
     ──► top passages ──► Groq / OpenAI (grounded, cited)
                      └─► or extractive answer from the passages (no key)
     ──► storyboard: sentences sampled evenly across the whole document
         ──► intro + concept scenes + recap (editable, cited, callouts)
         ──► or strict-JSON scenes from Groq/OpenAI when a key is set
             (validated; any failure falls back to extractive scenes)
         ──► animated player: SVG scene visuals + callout reveals timed
             to narration sentences + captions + browser voice
         ──► MP4 export: free TTS per sentence (Edge → Google → silent)
             ──► Pillow frames timed to real audio ──► ffmpeg H.264/AAC
             ──► MP4 (16:9 / 9:16) + SRT/VTT subtitles
```

Retrieval uses a small pure-Python TF-IDF index with cosine similarity.
It needs no paid embeddings and no large model download, which keeps the
free demo fast on Streamlit Cloud. Honest limit: TF-IDF matches shared
words, so it is weaker than semantic embeddings when a question paraphrases
the document. The index sits behind a small interface so embeddings can be
added later without changing the UI.

Project structure:

```
app.py                    Streamlit UI (entry point)
.streamlit/config.toml    theme (light, high-contrast)
pdf_assistant/
  core.py                 extraction, chunking, TF-IDF, extractive answer/summary, chat export
  llm.py                  Groq/OpenAI provider selection, mode label, grounded Q&A, summary
  sample.py               built-in sample PDFs (generated in code) + starter questions
  storyboard.py           cartoon scenes + callouts: extractive + LLM JSON, validation, edit/export
  player.py               animated player: self-contained HTML/CSS/JS, SVG visuals, browser voice
  video.py                MP4 export: free TTS, Pillow frames, ffmpeg encode, SRT/VTT
tests/                    automated tests (sample PDFs generated in code, LLM mocked)
DEPLOYMENT.md             step-by-step free deployment guide
```

## Run locally

Python 3.10+ (3.12 recommended; Streamlit Community Cloud defaults to 3.12).

```bash
pip install -r requirements.txt
streamlit run app.py
```

No key is needed to try it — press **Try sample PDFs** or upload your own.

## Deploy free on Streamlit Community Cloud

Full step-by-step guide: [DEPLOYMENT.md](DEPLOYMENT.md). Short version:

1. Push this repo to GitHub (`dhruvmathur78-dev/ai-pdf-assistant`, branch `main`).
2. On Streamlit Community Cloud, create an app from that repo with
   main file path `app.py`. Suggested app name/subdomain:
   `ai-pdf-assistant-dhruv` (or any available name you like).
3. Optional, last step: in **Advanced settings → Secrets** (or later
   **App settings → Secrets**), paste the secrets template below with your
   own free Groq key. The app also works with no key at all.

## Optional: enable AI answers (free Groq key)

Keys go in the **host's secrets settings** (Streamlit Cloud → App settings
→ Secrets), never in code, chat, or GitHub:

```toml
GROQ_API_KEY = "your-free-groq-key"
# GROQ_MODEL = "openai/gpt-oss-20b"   # optional, this is the default
```

Or locally, copy `.env.example` to `.env` / export the variables:

| Variable | Required | Default |
|---|---|---|
| `GROQ_API_KEY` | No (free key from Groq Console) | — |
| `GROQ_MODEL` | No | `openai/gpt-oss-20b` |
| `OPENAI_API_KEY` | No (optional fallback) | — |
| `OPENAI_MODEL` | No | `gpt-4o-mini` |

## Privacy and limits (shown in the app, never silent)

- Uploaded files are processed **in memory for the session only**; the app
  does not store them. In AI mode, the passages matching your question are
  sent to the configured provider (Groq/OpenAI) to write the answer. In
  free no-key mode, nothing leaves the app.
- Up to 10 PDFs, 25 MB each, 300 pages total
- Scanned/image PDFs have no readable text yet — OCR is planned
- Summaries of long documents use at most 40 evenly spaced sections and
  tell the user when that cap applies
- Storyboards are a condensed explanation (5/8/12 scenes); coverage
  (pages covered / total) is shown, and full Hindi/Hinglish narration
  rewriting needs the Groq key added at last — no-key mode never
  fake-translates the document's sentences
- MP4 narration text is sent to the free voice service (Edge/Google)
  only when you press **Create MP4**; if both are unreachable the
  video is produced with captions + silent audio and the app says so.
  No font binary is committed, so Hindi text inside video frames
  needs a Devanagari font on the host (voice and subtitles are
  unaffected); the app notes this when it applies

## Tests

```bash
pip install pytest
python -m pytest tests/ -q
```

## Roadmap

1. ✅ Smart Q&A foundation
2. ✅ Better UI + sample PDFs + live Streamlit demo
3. ✅ Cartoon storyboard: whole-PDF narration script you can edit
4. ✅ Animated cartoon player with callout reveals + captions
5. ✅ Voice narration + MP4 download with subtitles
6. Company-ready polish: bug hunt, demo video, architecture docs
