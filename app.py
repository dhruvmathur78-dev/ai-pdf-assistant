"""AI PDF Assistant — Update 1: smart Q&A foundation.

Upload one or more PDFs, ask questions, get answers with source file +
page citations, summarize, and download the chat. Works with no API key
(extractive mode); a free Groq key in host secrets enables fuller AI
answers. Keys are read from Streamlit secrets / environment only and are
never displayed or logged.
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
from pdf_assistant.llm import answer_question, select_provider, summarize

st.set_page_config(page_title="AI PDF Assistant", page_icon="📄", layout="wide")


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


def main() -> None:
    env = load_env()
    provider = select_provider(env)

    st.title("📄 AI PDF Assistant")
    st.caption(
        "Upload PDFs, ask questions, and get answers with source page "
        "citations. Coming next: explain the whole PDF as a cartoon animation."
    )
    if provider is None:
        st.info(
            "**Free no-key mode:** answers and summaries come directly from "
            "your document passages, with citations. Add a free Groq key in "
            "the host secrets later for fuller AI answers — no card needed."
        )
    else:
        st.success(f"AI answers powered by {provider.name} ({provider.model}).")

    with st.sidebar:
        st.header("📂 Your PDFs")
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

    processed = None
    index = None
    if uploaded:
        uploads = tuple((f.name, f.getvalue()) for f in uploaded)
        with st.spinner("Reading PDFs…"):
            processed = process_cached(uploads)
        for message in processed.messages:
            st.warning(message)
        with st.sidebar:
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

    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "summary" not in st.session_state:
        st.session_state.summary = None

    doc_names = [f.name for f in processed.usable_files] if processed else []

    col_summary, col_download, col_clear = st.columns(3)
    with col_summary:
        if st.button("📝 Summarize PDFs", disabled=not (processed and processed.chunks),
                     use_container_width=True):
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
        st.subheader("Summary")
        st.caption(f"Mode: {summary.mode}")
        if summary.notice:
            st.info(summary.notice)
        st.markdown(summary.text)
        if summary.sources:
            with st.expander("Summary sources"):
                for source in summary.sources:
                    st.write(f"- {source['file']}, page {source['page']}")

    st.subheader("Chat")
    if not uploaded:
        st.write("Upload a PDF from the sidebar to start asking questions.")
    elif processed and not processed.chunks:
        st.write("No readable text yet — check the file messages in the sidebar.")

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message.get("notice"):
                st.info(message["notice"])
            if message.get("sources"):
                with st.expander("Sources"):
                    for source in message["sources"]:
                        st.write(f"**{source['file']}, page {source['page']}**")
                        st.caption(source["text"][:400])

    question = st.chat_input(
        "Ask a question about your PDF(s)…",
        disabled=not (processed and processed.chunks),
    )
    if question and processed and index is not None:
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
        st.rerun()


if __name__ == "__main__":
    main()
