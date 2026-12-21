"""AI PDF Assistant core package.

Update 1: smart Q&A foundation. Update 2: sample documents + UI polish.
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
]
