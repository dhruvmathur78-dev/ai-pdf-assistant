"""AI PDF Assistant — ask questions, get answers with page citations.

Update 1: multiple PDFs, file + page citations, chat history, summarize,
download chat, duplicate/scanned/corrupt handling, caching, Groq-first /
OpenAI optional / free no-key extractive fallback.
Update 2: polished UI, one-click sample PDFs, starter questions, mode
indicator, deployment-ready theme.
Update 3: cartoon storyboard — editable scenes explaining the whole PDF.
Update 4: animated cartoon player — callouts reveal one by one with
captions. Update 5: instant browser voice in the player plus
downloadable narrated MP4 (16:9 / 9:16) with subtitles; voice is
free/no-key, Groq key still added at last.

Keys are read from Streamlit secrets / environment only and are never
displayed or logged. Uploaded files are processed in memory for the
session; the app does not store them. If an AI provider is configured,
the relevant passages are sent to that provider to write the answer.
"""

from __future__ import annotations

import html
import os

import streamlit as st
import streamlit.components.v1 as components

from pdf_assistant.core import (
    MAX_FILES,
    MAX_TOTAL_PAGES,
    TfidfIndex,
    chat_to_markdown,
    markdown_escape,
    process_uploads,
)
from pdf_assistant.llm import answer_question, mode_label, select_provider, summarize
from pdf_assistant.player import build_player_html
from pdf_assistant.video import (
    FORMATS,
    VOICE_GENDERS,
    render_video,
    video_cache_key,
    voice_for,
)
from pdf_assistant.sample import sample_documents, starter_questions
from pdf_assistant.storyboard import (
    AUDIENCES,
    LANGUAGES,
    STYLES,
    delete_scene,
    generate_storyboard,
    move_scene,
    storyboard_from_dict,
    storyboard_to_json,
    storyboard_to_markdown,
    update_scene,
)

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
.scene-card {
  color: #14231e;
  border: 1.5px solid #b9d6c8;
  border-radius: 14px;
  padding: 1rem 1.1rem;
  margin: 0.7rem 0;
}
.scene-card h3 { color: #0b3d2e; margin: 0 0 0.4rem 0; font-size: 1.12rem; }
.scene-card p { color: #1d2f27; margin: 0.3rem 0; line-height: 1.55; }
.scene-card .scene-meta { color: #3d5548; font-size: 0.88rem; }
.scene-card .scene-caption {
  display: inline-block; background: #0b3d2e; color: #ffffff;
  border-radius: 8px; padding: 0.18rem 0.6rem; font-weight: 600;
}
.scene-card .scene-callouts { color: #1d2f27; margin: 0.35rem 0 0.35rem 1.15rem;
  padding: 0; line-height: 1.5; }
.scene-card .scene-callouts li { margin: 0.12rem 0; }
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
    if not question or not question.strip():
        return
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



SCENE_BACKGROUNDS = ["#eef6f3", "#fff7e6", "#eaf2ff", "#fdeef4", "#f1eafd"]


def _set_storyboard(storyboard, signature) -> None:
    st.session_state.storyboard = storyboard.to_dict()
    st.session_state.storyboard_signature = signature
    st.session_state.storyboard_version = (
        st.session_state.get("storyboard_version", 0) + 1)


def render_storyboard(processed, env, ready, provider, signature) -> None:
    """Updates 3-5: settings, player, voice/MP4, editable scenes."""
    st.subheader("🎬 Explain as Cartoon")
    st.caption(
        "Turn the whole PDF into editable cartoon scenes, check the "
        "script, then press Play in the animated player — callout "
        "points reveal one by one with captions and optional voice. "
        "Then create a downloadable narrated MP4 below."
    )
    col_lang, col_aud, col_len, col_style = st.columns(4)
    with col_lang:
        language = st.selectbox("Language", LANGUAGES, key="sb_language")
    with col_aud:
        audience = st.selectbox("Audience", AUDIENCES, index=1,
                                key="sb_audience")
    with col_len:
        length_label = st.selectbox(
            "Length", ["~1 minute", "~3 minutes", "~5 minutes"], index=1,
            key="sb_length")
    with col_style:
        style = st.selectbox("Style", STYLES, key="sb_style")
    target_minutes = int(length_label.split()[0].strip("~"))

    if language != "English" and provider is None:
        st.info(
            f"In free no-key mode, {language} labels and intro/recap are "
            "localized, but scene narration stays in the PDF's own "
            "language. Full Hindi/Hinglish rewriting activates when the "
            "Groq key is added at last in host secrets."
        )
    if not ready:
        st.caption(
            "Upload a PDF or press ▶️ Try sample PDFs in the sidebar, "
            "then generate your cartoon storyboard."
        )
    if st.button("🎬 Generate cartoon storyboard", disabled=not ready,
                 type="primary", use_container_width=True):
        total_pages = sum(f.pages for f in processed.usable_files)
        with st.spinner("Writing your cartoon scenes…"):
            storyboard = generate_storyboard(
                processed.chunks, env, language=language,
                audience=audience, style=style,
                target_minutes=target_minutes, total_pages=total_pages)
        _set_storyboard(storyboard, signature)
        st.rerun()

    data = st.session_state.get("storyboard")
    if not data:
        if ready:
            st.caption(
                "▶️ Generate the storyboard and the animated cartoon "
                "player will appear here, ready to play."
            )
        return
    if st.session_state.get("storyboard_signature") != signature:
        st.info("Your documents changed — generate the storyboard again "
                "so the scenes match the current PDFs.")
        return
    try:
        storyboard = storyboard_from_dict(data)
    except (ValueError, TypeError, KeyError) as exc:
        st.error(f"This storyboard could not be loaded ({exc}) "
                 "Generate the storyboard again to continue.")
        return
    version = st.session_state.get("storyboard_version", 0)

    minutes, seconds = divmod(storyboard.total_seconds, 60)
    coverage = storyboard.coverage or {}
    st.markdown(
        f"**{markdown_escape(storyboard.title)}** · {len(storyboard.scenes)} scenes · "
        f"~{minutes} min {seconds:02d} sec · {storyboard.total_words} "
        f"narration words · Mode: {storyboard.mode}"
    )
    if coverage:
        st.caption(
            f"Coverage: {coverage.get('page_count_covered', '?')} of "
            f"{coverage.get('total_pages', '?')} pages across "
            f"{', '.join(markdown_escape(f) for f in coverage.get('files', []))}."
        )
    if storyboard.notice:
        st.info(storyboard.notice)

    # Update 4: animated player, rebuilt from the current storyboard
    # state on every run so edits/regeneration are reflected at once.
    st.subheader("▶️ Watch cartoon")
    st.caption(
        "Press Play: each scene's callout points appear one by one "
        "with captions and the source page. Turn Voice on in the "
        "player to hear the narration instantly (free, uses your "
        "device/browser voice)."
    )
    player_html = build_player_html(storyboard)
    if hasattr(st, "iframe"):  # Streamlit >= 1.5x; older hosts fall back
        st.iframe(player_html, height=840)
    else:
        components.html(player_html, height=840, scrolling=True)

    # Update 5: downloadable narrated MP4 + subtitles.
    st.subheader("🎙️ Voice + MP4 download")
    st.caption(
        "Create a real video file with narration voice, burned-in "
        "captions, and subtitles. Voice is free (no key): Edge neural "
        "voice first, Google voice as backup. Rendering can take a "
        "minute or two on the free host — keep this tab open."
    )
    col_voice, col_format, col_caps = st.columns(3)
    with col_voice:
        voice_gender = st.selectbox(
            "Narration voice",
            VOICE_GENDERS,
            format_func=lambda gender: voice_for(
                storyboard.language, gender)["label"],
            key="sb_voice_gender")
    with col_format:
        video_format = st.selectbox(
            "Video format", list(FORMATS), key="sb_video_format")
    with col_caps:
        burned_captions = st.checkbox(
            "Captions inside video", value=True, key="sb_burned_captions",
            help="Burn the narration sentence into each frame. "
                 "SRT/VTT subtitle files are always included.")
    current_key = video_cache_key(
        storyboard, voice_gender, video_format, burned_captions)
    if st.button("🎬 Create MP4", type="primary", use_container_width=True):
        progress_bar = st.progress(0.0, text="Starting video render…")

        def _progress(fraction, message):
            progress_bar.progress(fraction, text=message)

        try:
            result = render_video(
                storyboard, gender=voice_gender, fmt=video_format,
                burned_captions=burned_captions, progress=_progress)
            st.session_state.video_result = {
                "key": current_key,
                "mp4": result.mp4_bytes,
                "srt": result.srt,
                "vtt": result.vtt,
                "duration": result.duration_seconds,
                "size_mb": result.size_mb,
                "notice": result.notice,
                "voice_status": result.voice_status,
            }
            progress_bar.progress(1.0, text="MP4 ready.")
        except (ValueError, RuntimeError) as exc:
            progress_bar.empty()
            st.error(str(exc))
    video = st.session_state.get("video_result")
    if video and video.get("key") == current_key:
        minutes_v, seconds_v = divmod(round(video["duration"]), 60)
        st.success(
            f"Your cartoon video is ready — {minutes_v} min "
            f"{seconds_v:02d} sec · {video['size_mb']:.1f} MB.")
        st.info(video["notice"])
        st.video(video["mp4"])
        col_mp4, col_srt, col_vtt = st.columns(3)
        with col_mp4:
            st.download_button(
                "⬇️ Download MP4", data=video["mp4"],
                file_name="cartoon-explainer.mp4", mime="video/mp4",
                use_container_width=True)
        with col_srt:
            st.download_button(
                "⬇️ Subtitles (SRT)", data=video["srt"],
                file_name="cartoon-explainer.srt",
                mime="application/x-subrip", use_container_width=True)
        with col_vtt:
            st.download_button(
                "⬇️ Subtitles (VTT)", data=video["vtt"],
                file_name="cartoon-explainer.vtt", mime="text/vtt",
                use_container_width=True)
    elif video:
        st.info(
            "The storyboard or video settings changed since the last "
            "MP4 — press Create MP4 again to render the updated video.")

    col_md, col_json = st.columns(2)
    with col_md:
        st.download_button(
            "⬇️ Download storyboard (Markdown)",
            data=storyboard_to_markdown(storyboard),
            file_name="cartoon-storyboard.md", mime="text/markdown",
            use_container_width=True)
    with col_json:
        st.download_button(
            "⬇️ Download storyboard (JSON)",
            data=storyboard_to_json(storyboard),
            file_name="cartoon-storyboard.json", mime="application/json",
            use_container_width=True)

    for index, scene in enumerate(storyboard.scenes):
        background = SCENE_BACKGROUNDS[index % len(SCENE_BACKGROUNDS)]
        callouts_html = ""
        if scene.callouts:
            items = "".join(
                f"<li>{html.escape(callout)}</li>"
                for callout in scene.callouts)
            callouts_html = (
                '<p class="scene-meta"><b>Callout points</b> '
                "(revealed one by one in the player):</p>"
                f'<ol class="scene-callouts">{items}</ol>')
        st.markdown(
            f'<div class="scene-card" style="background:{background}">'
            f"<h3>{html.escape(scene.icon)} Scene {scene.number}: "
            f"{html.escape(scene.title)}</h3>"
            f"<p>{html.escape(scene.narration)}</p>"
            f"{callouts_html}"
            f'<p class="scene-meta">🎨 {html.escape(scene.visual_type)} · '
            f"{html.escape(scene.visual_description)}</p>"
            f'<p><span class="scene-caption">'
            f"{html.escape(scene.on_screen_text)}</span></p>"
            f'<p class="scene-meta">Source: '
            f"{html.escape(scene.citation)} · "
            f"~{scene.estimated_seconds} seconds</p></div>",
            unsafe_allow_html=True,
        )
        with st.expander(f"✏️ Edit scene {scene.number}"):
            st.text_input("Scene title", value=scene.title,
                          key=f"sb_title_{version}_{index}")
            st.text_area("Narration (spoken script)",
                         value=scene.narration,
                         key=f"sb_narration_{version}_{index}")
            st.text_area("Visual description",
                         value=scene.visual_description,
                         key=f"sb_visual_{version}_{index}")
            st.text_input("On-screen text", value=scene.on_screen_text,
                          key=f"sb_caption_{version}_{index}")
            st.text_area(
                "Callout points (one per line, 3-5)",
                value="\n".join(scene.callouts),
                key=f"sb_callouts_{version}_{index}",
                help="Short labelled points the player reveals one by "
                     "one during this scene.")
            col_save, col_up, col_down, col_del = st.columns(4)

            def _apply(action) -> None:
                """Scene edits never crash the app on invalid input."""
                try:
                    _set_storyboard(action(), signature)
                except (ValueError, IndexError) as exc:
                    st.error(str(exc))
                    return
                st.rerun()

            with col_save:
                if st.button("💾 Save scene",
                             key=f"sb_save_{version}_{index}",
                             use_container_width=True):
                    _apply(lambda: update_scene(
                        storyboard, index,
                        title=st.session_state[f"sb_title_{version}_{index}"],
                        narration=st.session_state[
                            f"sb_narration_{version}_{index}"],
                        visual_description=st.session_state[
                            f"sb_visual_{version}_{index}"],
                        on_screen_text=st.session_state[
                            f"sb_caption_{version}_{index}"],
                        callouts=st.session_state[
                            f"sb_callouts_{version}_{index}"],
                    ))
            with col_up:
                if st.button("⬆️ Move up", key=f"sb_up_{version}_{index}",
                             disabled=index == 0, use_container_width=True):
                    _apply(lambda: move_scene(storyboard, index, -1))
            with col_down:
                if st.button("⬇️ Move down",
                             key=f"sb_down_{version}_{index}",
                             disabled=index == len(storyboard.scenes) - 1,
                             use_container_width=True):
                    _apply(lambda: move_scene(storyboard, index, 1))
            with col_del:
                if st.button("🗑️ Delete scene",
                             key=f"sb_del_{version}_{index}",
                             disabled=len(storyboard.scenes) <= 1,
                             use_container_width=True):
                    _apply(lambda: delete_scene(storyboard, index))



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
    if "storyboard" not in st.session_state:
        st.session_state.storyboard = None
        st.session_state.storyboard_signature = None
        st.session_state.storyboard_version = 0

    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="pdf-hero">
          <h1>📄 AI PDF Assistant</h1>
          <p>Upload a PDF, ask anything, and get a clear answer with the
          exact source file and page number, summarize it in key
          points, or explain the whole PDF as editable cartoon scenes.</p>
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
            "<p>Ask a question, press Summarize for key points, or "
            "generate a cartoon explainer with voice + MP4.</p></div>",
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
            f'<div class="pdf-mode"><b>Mode: {html.escape(mode_title)}</b>'
            f"<p>{html.escape(mode_detail)}</p></div>",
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
            "**🎬 Cartoon explainer:** explain the whole PDF as "
            "editable cartoon scenes, watch them with voice in the "
            "animated player, and download a narrated MP4 below."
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
            st.warning(markdown_escape(message))
        with st.sidebar:
            st.subheader("Loaded documents")
            for result in processed.files:
                if result.duplicate_of:
                    st.warning(f"**{markdown_escape(result.name)}** — "
                               f"duplicate of "
                               f"{markdown_escape(result.duplicate_of)}, skipped.")
                elif result.error:
                    st.error(f"**{markdown_escape(result.name)}** — "
                             f"{markdown_escape(result.error)}")
                else:
                    st.write(
                        f"✅ **{markdown_escape(result.name)}** — "
                        f"{result.pages} pages · "
                        f"{result.chars:,} characters · {result.chunks} sections"
                    )
                    for warning in result.warnings:
                        st.warning(markdown_escape(f"{result.name}: {warning}"))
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
                        st.write(f"- {markdown_escape(source['file'])}, "
                                 f"page {source['page']}")

    # Content hashes: replacing a PDF with a same-name/same-size file
    # must still invalidate the old storyboard.
    signature = tuple(
        (f.name, f.content_hash)
        for f in (processed.usable_files if processed else [])
    )
    render_storyboard(processed, env, ready, provider, signature)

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
                        st.write(f"**{markdown_escape(source['file'])}, "
                                 f"page {source['page']}**")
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
        + "<br>🎬 Cartoon storyboard, animated player with voice, "
        "and narrated MP4 download are ready above (Updates 1-6). "
        "Built by Dhruv Mathur. "
        "Narration text is sent to the free voice service only when "
        "you press Create MP4.</p>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
