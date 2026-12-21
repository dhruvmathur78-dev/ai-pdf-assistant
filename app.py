"""AI PDF Assistant — ask questions, get answers with page citations.

Update 1: multiple PDFs, file + page citations, chat history, summarize,
download chat, duplicate/scanned/corrupt handling, caching, Groq-first /
OpenAI optional / free no-key extractive fallback.
Update 2: polished UI, one-click sample PDFs, starter questions, mode
indicator, deployment-ready theme.

Keys are read from Streamlit secrets / environment only and are never
displayed or logged. Uploaded files are processed in memory for the
session; the app does not store them. If an AI provider is configured,
the relevant passages are sent to that provider to write the answer.
"""

from __future__ import annotations

import os

import streamlit as st

from pdf_assistant.core import (
    MAX_FILES,
    MAX_TOTAL_PAGES,
    TfidfIndex,
    chat_to_markdown,
    process_uploads,
)
from pdf_assistant.llm import answer_question, mode_label, select_provider, summarize
from pdf_assistant.sample import sample_documents, starter_questions

st.set_page_config(
    page_title="AI PDF Assistant",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Scoped styling only. Every custom block sets BOTH background and text
# colour explicitly (dark text on light cards, white text only on the dark
# hero) so nothing can render as white-on-light in light or dark mode.
CSS = """
<style>
.pdf-hero {
  background: linear-gradient(135deg, #0b3d2e 0%, #0e7c66 100%);
  color: #ffffff;
  border-radius: 16px;
  padding: 1.4rem 1.6rem 1.2rem 1.6rem;
  margin-bottom: 1rem;
}
.pdf-hero h1 { color: #ffffff; margin: 0 0 0.35rem 0; font-size: 2rem; line-height: 1.15; }
.pdf-hero p { color: #e6f4ef; margin: 0; font-size: 1.02rem; line-height: 1.5; }
.pdf-card {
  background: #eef6f3;
  color: #14231e;
  border: 1px solid #cfe3da;
  border-radius: 12px;
  padding: 0.9rem 1rem;
  min-height: 6.2rem;
}
.pdf-card b { color: #0b3d2e; }
.pdf-card p { color: #24382f; margin: 0.3rem 0 0 0; font-size: 0.94rem; line-height: 1.45; }
.pdf-empty {
  background: #f7faf8;
  color: #14231e;
  border: 1.5px dashed #9fc4b4;
  border-radius: 12px;
  padding: 1.1rem 1.2rem;
  margin: 0.6rem 0 1rem 0;
}
.pdf-empty b { color: #0b3d2e; }
.pdf-empty p { color: #24382f; margin: 0.35rem 0 0 0; line-height: 1.5; }
.pdf-mode {
  background: #eef6f3;
  color: #14231e;
  border: 1px solid #cfe3da;
  border-radius: 10px;
  padding: 0.7rem 0.85rem;
  margin-bottom: 0.8rem;
}
.pdf-mode b { color: #0b3d2e; }
.pdf-mode p { color: #24382f; margin: 0.25rem 0 0 0; font-size: 0.9rem; line-height: 1.45; }
.pdf-footer { color: #43564d; font-size: 0.88rem; line-height: 1.55; margin-top: 1.2rem; }
@media (max-width: 640px) {
  .pdf-hero { padding: 1.05rem 1.1rem 0.95rem 1.1rem; }
  .pdf-hero h1 { font-size: 1.55rem; }
  .pdf-card { min-height: 0; margin-bottom: 0.6rem; }
}
</style>
"""


def load_env() -> dict[str, str]:
    """Read config from Streamlit secrets first, then environment."""
    env: dict[str, str] = {}
    for key in (
        "GROQ_API_KEY", "GROQ_MODEL", "GROQ_BASE_URL",
        "OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_BASE_URL",
    ):
        value = None
        try:
            value = st.secrets.get(key)  # type: ignore[attr-defined]
        except Exception:
            value = None
        if not value:
            value = os.getenv(key)
        if value:
            env[key] = str(value)
    return env


@st.cache_data(show_spinner=False)
def process_cached(uploads: tuple[tuple[str, bytes], ...]):
    """Cached by file content: reruns/questions never re-extract PDFs."""
    return process_uploads(list(uploads))


@st.cache_resource(show_spinner=False)
def index_cached(chunk_keys: tuple[tuple[str, int, int], ...], chunks):
    return TfidfIndex(list(chunks))


def ask(question: str, processed, index, env: dict[str, str]) -> None:
    """Run one question through search + answer and save it to history."""
    st.session_state.messages.append({"role": "user", "content": question})
    with st.spinner("Searching your PDFs…"):
        retrieved = index.search(question, k=5)
        result = answer_question(question, retrieved, env)
    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": result.text,
            "sources": result.sources,
            "notice": result.notice,
            "mode": result.mode,
        }
    )


def main() -> None:
    env = load_env()
    provider = select_provider(env)
    mode_title, mode_detail = mode_label(env)

    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "summary" not in st.session_state:
        st.session_state.summary = None
    if "sample_loaded" not in st.session_state:
        st.session_state.sample_loaded = False

    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="pdf-hero">
          <h1>📄 AI PDF Assistant</h1>
          <p>Upload a PDF, ask anything, and get a clear answer with the
          exact source file and page number — or summarize the whole
          document in key points.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    step1, step2, step3 = st.columns(3)
    with step1:
        st.markdown(
            '<div class="pdf-card"><b>1 · Add PDFs</b>'
            "<p>Upload your own PDFs in the sidebar, or try the built-in "
            "sample PDFs with one click.</p></div>",
            unsafe_allow_html=True,
        )
    with step2:
        st.markdown(
            '<div class="pdf-card"><b>2 · Ask or summarize</b>'
            "<p>Use a starter question, type your own, or press "
            "Summarize for key points.</p></div>",
            unsafe_allow_html=True,
        )
    with step3:
        st.markdown(
            '<div class="pdf-card"><b>3 · Check the source</b>'
            "<p>Every answer cites the file and page, with the exact "
            "passages under Sources.</p></div>",
            unsafe_allow_html=True,
        )
    st.write("")

    with st.sidebar:
        st.header("📂 Your PDFs")
        st.markdown(
            f'<div class="pdf-mode"><b>Mode: {mode_title}</b>'
            f"<p>{mode_detail}</p></div>",
            unsafe_allow_html=True,
        )
        uploaded = st.file_uploader(
            "Upload PDF files",
            type="pdf",
            accept_multiple_files=True,
            help=f"Up to {MAX_FILES} PDFs, 25 MB each, {MAX_TOTAL_PAGES} pages total.",
        )
        st.caption(
            f"Limits: {MAX_FILES} PDFs · 25 MB each · {MAX_TOTAL_PAGES} pages total. "
            "Scanned/image PDFs need OCR (planned later)."
        )
        st.divider()
        st.subheader("No PDF handy?")
        if not st.session_state.sample_loaded:
            if st.button("▶️ Try sample PDFs", use_container_width=True,
                         type="primary"):
                st.session_state.sample_loaded = True
                st.session_state.summary = None
                st.rerun()
            st.caption(
                "Loads two short sample documents (water cycle + "
                "photosynthesis) so you can test questions, summary, and "
                "citations instantly."
            )
        else:
            st.success("Sample PDFs are loaded.")
            if st.button("Remove sample PDFs", use_container_width=True):
                st.session_state.sample_loaded = False
                st.session_state.summary = None
                st.rerun()
        st.divider()
        st.markdown(
            "**Coming in Update 3:** explain the whole PDF as a cartoon "
            "animation — editable script, animated scenes with captions, "
            "then voice + MP4 download. 🎬"
        )

    uploads: list[tuple[str, bytes]] = []
    if uploaded:
        uploads.extend((f.name, f.getvalue()) for f in uploaded)
    if st.session_state.sample_loaded:
        uploads.extend(sample_documents())

    processed = None
    index = None
    if uploads:
        with st.spinner("Reading PDFs…"):
            processed = process_cached(tuple(uploads))
        for message in processed.messages:
            st.warning(message)
        with st.sidebar:
            st.subheader("Loaded documents")
            for result in processed.files:
                if result.duplicate_of:
                    st.warning(f"**{result.name}** — duplicate of "
                               f"{result.duplicate_of}, skipped.")
                elif result.error:
                    st.error(f"**{result.name}** — {result.error}")
                else:
                    st.write(
                        f"✅ **{result.name}** — {result.pages} pages · "
                        f"{result.chars:,} characters · {result.chunks} sections"
                    )
                    for warning in result.warnings:
                        st.warning(f"{result.name}: {warning}")
        if processed.chunks:
            keys = tuple((c.source, c.page, c.index) for c in processed.chunks)
            index = index_cached(keys, tuple(processed.chunks))

    doc_names = [f.name for f in processed.usable_files] if processed else []
    ready = bool(processed and processed.chunks and index is not None)

    if not uploads:
        st.markdown(
            """
            <div class="pdf-empty">
              <b>Start in 10 seconds</b>
              <p>Upload a PDF from the sidebar — or press
              <b>▶️ Try sample PDFs</b> there to see cited answers and a
              summary without any file of your own.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    elif processed and not processed.chunks:
        st.markdown(
            """
            <div class="pdf-empty">
              <b>No readable text yet</b>
              <p>Check the file messages in the sidebar. Scanned/image
              PDFs have no text layer; OCR support is planned for a
              later update.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if ready:
        st.subheader("💡 Starter questions")
        questions = starter_questions(st.session_state.sample_loaded)
        columns = st.columns(2)
        for i, starter in enumerate(questions):
            with columns[i % 2]:
                if st.button(starter, key=f"starter_{i}",
                             use_container_width=True):
                    ask(starter, processed, index, env)
                    st.rerun()

    col_summary, col_download, col_clear = st.columns(3)
    with col_summary:
        if st.button("📝 Summarize PDFs", disabled=not ready,
                     use_container_width=True, type="primary"):
            with st.spinner("Summarizing…"):
                st.session_state.summary = summarize(processed.chunks, env)
    with col_download:
        st.download_button(
            "⬇️ Download chat",
            data=chat_to_markdown(st.session_state.messages, doc_names),
            file_name="ai-pdf-assistant-chat.md",
            mime="text/markdown",
            disabled=not st.session_state.messages,
            use_container_width=True,
        )
    with col_clear:
        if st.button("🧹 Clear chat", disabled=not st.session_state.messages,
                     use_container_width=True):
            st.session_state.messages = []
            st.session_state.summary = None
            st.rerun()

    summary = st.session_state.summary
    if summary is not None:
        with st.container(border=True):
            st.subheader("📝 Summary")
            st.caption(f"Mode: {summary.mode}")
            if summary.notice:
                st.info(summary.notice)
            st.markdown(summary.text)
            if summary.sources:
                with st.expander("Summary sources"):
                    for source in summary.sources:
                        st.write(f"- {source['file']}, page {source['page']}")

    st.subheader("💬 Chat")
    if ready and not st.session_state.messages:
        st.caption(
            "Ask a starter question above, or type your own question below. "
            "Answers stay grounded in your PDFs and cite the page."
        )
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message.get("mode"):
                st.caption(f"Mode: {message['mode']}")
            if message.get("notice"):
                st.info(message["notice"])
            if message.get("sources"):
                with st.expander("Sources"):
                    for source in message["sources"]:
                        st.write(f"**{source['file']}, page {source['page']}**")
                        st.caption(source["text"][:400])

    question = st.chat_input(
        "Ask a question about your PDF(s)…",
        disabled=not ready,
    )
    if question and ready:
        ask(question, processed, index, env)
        st.rerun()

    st.markdown(
        '<p class="pdf-footer">🔒 Privacy: your PDFs are processed in '
        "memory for this session only — the app does not store them. "
        + (
            "In AI mode, the passages that match your question are sent to "
            f"{provider.name} to write the answer."
            if provider is not None
            else "In free no-key mode, nothing leaves this app."
        )
        + "<br>🎬 Roadmap: cartoon-animation explainer for the whole PDF "
        "(Update 3), animated player with captions (Update 4), voice + "
        "MP4 download (Update 5).</p>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
