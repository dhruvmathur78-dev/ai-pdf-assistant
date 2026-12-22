"""AI PDF Assistant core package.

Update 1: smart Q&A foundation. Update 2: sample documents + UI polish.
Update 3: cartoon storyboard generation.
"""

from .core import (
    Chunk,
    ProcessedUploads,
    TfidfIndex,
    chat_to_markdown,
    process_uploads,
)
from .llm import AnswerResult, answer_question, mode_label, select_provider, summarize
from .sample import sample_documents, starter_questions
from .storyboard import (
    Scene,
    Storyboard,
    delete_scene,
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
    "delete_scene",
    "extractive_storyboard",
    "generate_storyboard",
    "move_scene",
    "storyboard_from_dict",
    "storyboard_to_json",
    "storyboard_to_markdown",
    "update_scene",
]
