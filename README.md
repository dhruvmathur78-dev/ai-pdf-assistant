# 📄 AI PDF Assistant

Upload one or more PDFs, ask questions, and get answers with **source file
+ page citations** — or summarize the whole document in key points.

> **Roadmap:** the next big update explains the whole PDF as a **cartoon
> animation** (editable narration script → animated scenes with captions →
> voice + MP4 download), similar in spirit to DistilBook.

## Features (Update 1 — smart Q&A foundation)

- **Multiple PDFs** at once, with per-file stats (pages, characters, sections)
- **Page citations** on every answer and summary point, e.g. `[notes.pdf, p. 3]`
- **Chat history** that survives reruns, with a sources expander per answer
- **Summarize button** — key points with citations
- **Download chat** as Markdown, including sources
- **Clear errors** for corrupt, empty, duplicate, oversized, and
  scanned/image PDFs (OCR planned later) — one bad file never crashes the app
- **Caching by file content**, so questions never re-extract the PDFs
- **Free no-key mode:** with no API key, answers/summaries come directly
  from the document passages, clearly labelled
- **Groq primary (free)** for fuller AI answers, OpenAI optional fallback,
  automatic extractive fallback if a provider fails

## How it works

```
PDFs ──► pdfplumber (page-aware extraction)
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
app.py                 Streamlit UI
pdf_assistant/
  core.py              extraction, chunking, TF-IDF, extractive answer/summary, chat export
  llm.py               Groq/OpenAI provider selection, grounded Q&A, map-reduce summary
tests/test_update1.py  automated tests (sample PDFs generated in code, LLM mocked)
```

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

No key is needed to try it — upload a PDF and ask a question.

## Optional: enable AI answers (free Groq key)

Keys go in the **host's secrets settings** (Streamlit Cloud → App settings
→ Secrets), never in code or GitHub:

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

## Limits (shown in the app, never silent)

- Up to 10 PDFs, 25 MB each, 300 pages total
- Scanned/image PDFs have no readable text yet — OCR is planned
- Summaries of long documents use at most 40 evenly spaced sections and
  tell the user when that cap applies
- Uploaded files are processed in memory for the session only

## Tests

```bash
pip install pytest
python -m pytest tests/ -q
```

## Roadmap

1. ✅ Smart Q&A foundation (this update)
2. Better UI + live Streamlit demo + screenshots
3. Cartoon storyboard: whole-PDF narration script you can edit
4. Animated cartoon player with captions
5. Voice narration + MP4 download
6. Company-ready polish: bug hunt, demo video, architecture docs
