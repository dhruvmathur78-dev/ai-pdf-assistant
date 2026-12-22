"""AI PDF Assistant core package.

Update 1: smart Q&A foundation. Update 2: sample documents + UI polish.
Update 3: cartoon storyboard generation. Update 4: animated player.
Update 5: browser voice + narrated MP4 export with subtitles.
"""

from .core import (
    Chunk,
    ProcessedUploads,
    TfidfIndex,
    chat_to_markdown,
    process_uploads,
)
from .llm import AnswerResult, answer_question, mode_label, select_provider, summarize
from .player import build_player_html, callout_schedule, sentence_schedule
from .sample import sample_documents, starter_questions
from .video import (
    FORMATS,
    VideoResult,
    build_subtitles,
    build_timeline,
    render_frame,
    render_video,
    video_cache_key,
    voice_for,
)
from .storyboard import (
    Scene,
    Storyboard,
    delete_scene,
    derive_callouts,
    extractive_storyboard,
    generate_storyboard,
    move_scene,
    storyboard_from_dict,
    storyboard_to_json,
    storyboard_to_markdown,
    update_scene,
)

__all__ = [
    "AnswerResult",
    "Chunk",
    "ProcessedUploads",
    "TfidfIndex",
    "answer_question",
    "chat_to_markdown",
    "mode_label",
    "process_uploads",
    "sample_documents",
    "select_provider",
    "starter_questions",
    "summarize",
    "Scene",
    "Storyboard",
    "build_player_html",
    "callout_schedule",
    "delete_scene",
    "derive_callouts",
    "sentence_schedule",
    "extractive_storyboard",
    "generate_storyboard",
    "move_scene",
    "storyboard_from_dict",
    "storyboard_to_json",
    "storyboard_to_markdown",
    "update_scene",
    "FORMATS",
    "VideoResult",
    "build_subtitles",
    "build_timeline",
    "render_frame",
    "render_video",
    "video_cache_key",
    "voice_for",
]
