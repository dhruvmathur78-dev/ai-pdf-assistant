# Deploying AI PDF Assistant (free, no card)

The app is ready to deploy as-is. It works with **no API key at all**
(free no-key mode), so deployment never waits on a key: deploy first,
add the free Groq key last, in the host's own secrets settings.

- Repository: `dhruvmathur78-dev/ai-pdf-assistant`
- Branch: `main`
- Main file path: `app.py`
- Python: 3.12 (Streamlit Community Cloud default; 3.10+ works)
- Dependencies: `streamlit`, `pdfplumber`, `Pillow`, `edge-tts`,
  `imageio-ffmpeg` (see `requirements.txt`; all pip-only, free)

## Option A — Streamlit Community Cloud (first choice, free)

1. Make sure the latest approved update is pushed to GitHub `main`.
2. Go to Streamlit Community Cloud and sign in with GitHub
   (`dhruvmathur78-dev`). Authorize access to the `ai-pdf-assistant`
   repository if asked.
3. Click **Create app** (or **New app**).
4. Fill in exactly:
   - Repository: `dhruvmathur78-dev/ai-pdf-assistant`
   - Branch: `main`
   - Main file path: `app.py`
   - App URL / subdomain: `ai-pdf-assistant-dhruv`
     (if taken, try `dhruv-ai-pdf-assistant` — the exact name is your choice)
5. Click **Advanced settings**:
   - Python version: `3.12`
   - Secrets: leave empty for the first deploy, **or** paste the template
     below with your key (step "Add the Groq key" explains how).
   - Click **Save**.
6. Click **Deploy** and wait for the app to build (a few minutes).
7. Open the live link and test like a real user:
   - Press **▶️ Try sample PDFs**
   - Ask a starter question — check the answer cites file + page
   - Press **📝 Summarize PDFs**
   - Upload one of your own PDFs and ask a question
   - Check it on your phone as well
8. Send Muse the live link so it can be added to the README and resume.
   (Do not invent the link before the deploy finishes.)

### Add the Groq key (last step, only in Streamlit secrets)

The key is entered **by you, only in Streamlit's Secrets field** —
never in chat, never in GitHub, never in the code. A key saved in a
secure vault for Muse cannot be taken out and pasted into the host;
the host needs its own copy entered in its settings.

1. In Streamlit Community Cloud, open your app's **Settings**
   (overflow menu ⋮ → **Settings**).
2. Open the **Secrets** tab. You will see one large text field.
3. Paste exactly this format, replacing the placeholder with your own
   free Groq key from the Groq Console:

   ```toml
   GROQ_API_KEY = "your-free-groq-key"
   ```

   Optional second line only if you want a different model:

   ```toml
   GROQ_MODEL = "openai/gpt-oss-20b"
   ```

4. Click **Save**. The app restarts; the sidebar mode should change to
   **Groq AI mode**.
5. Ask a sample question again and confirm the answer still cites
   file + page. If anything fails, the app falls back to document
   passages automatically — tell Muse what you see.

⚠️ The Secrets text field is the only correct place. Chat boxes, search
boxes, or AI assistant boxes on any website are **not** the secrets field.
If a key is ever pasted in the wrong place, treat it as exposed: delete /
revoke it in the Groq Console and create a fresh one.

## If Streamlit sign-in blocks again

On 2026-12-19, Streamlit sign-in for another project was blocked
(`policy_denied`). If that happens again:

1. Do not keep retrying the same sign-in route.
2. Try once in your own browser (phone or laptop) where you are already
   signed in to GitHub, following the steps above — they take a few minutes.
3. If it is still blocked, use the fallback below and tell Muse the exact
   step where it stopped.

## Option B — Fallback host (check current free terms first)

**Hugging Face Spaces** can host Streamlit apps. Free/no-card terms for
Spaces have changed over time, so **check the current pricing/hardware
options on the create-Space screen before creating anything** — only
continue if a free CPU option with no card is offered. If it asks for a
paid plan or a card, stop and tell Muse; we will pick another free host.

If a free Streamlit Space is available:

1. Create a new Space, SDK: **Streamlit**, hardware: the free CPU option.
2. Upload / sync the same files as this repo (`app.py`,
   `pdf_assistant/`, `requirements.txt`, `.streamlit/config.toml`).
   Do **not** upload `.streamlit/secrets.toml` or any `.env` file.
3. In Space **Settings → Variables and secrets**, add a secret named
   `GROQ_API_KEY` with your key as the value (entered by you there only).
4. Open the Space link and run the same tests as Option A step 7.

## After deployment checklist

- [ ] Live link opens on phone and desktop
- [ ] Sample PDFs load, starter question answers with citations
- [ ] Summary works, download chat works
- [ ] Sidebar shows the expected mode (Free no-key or Groq AI)
- [ ] Live link added to README + resume
- [ ] No key in GitHub, chat, or screenshots
