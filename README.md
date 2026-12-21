# 📄 AI PDF Assistant

Upload one or more PDFs, ask questions, and get answers with **source file
+ page citations** — or summarize the whole document in key points.
No PDF handy? Press **▶️ Try sample PDFs** and demo it in one click.

> **Live demo:** coming with the Streamlit Community Cloud deployment
> (Update 2). The link will be added here once the app is deployed —
> no placeholder URL is claimed before it exists.

> **Roadmap:** the next big update explains the whole PDF as a **cartoon
> animation** (editable narration script → animated scenes with captions →
> voice + MP4 download), similar in spirit to DistilBook.

## Preview

A real screenshot of the live app will be added here after deployment.
Until then, press **▶️ Try sample PDFs** in the app to see cited answers
and a summary in one click.

## Features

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

## Tests

```bash
pip install pytest
python -m pytest tests/ -q
```

## Roadmap

1. ✅ Smart Q&A foundation
2. ✅ Better UI + sample PDFs + live-demo preparation
   (live screenshot to be added after deployment)
3. Cartoon storyboard: whole-PDF narration script you can edit
4. Animated cartoon player with captions
5. Voice narration + MP4 download
6. Company-ready polish: bug hunt, demo video, architecture docs
