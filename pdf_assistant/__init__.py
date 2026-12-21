"""AI PDF Assistant core package (Update 1: smart Q&A foundation)."""

from .core import (
    Chunk,
    ProcessedUploads,
    TfidfIndex,
    chat_to_markdown,
    process_uploads,
)
from .llm import AnswerResult, answer_question, select_provider, summarize

__all__ = [
    "AnswerResult",
    "Chunk",
    "ProcessedUploads",
    "TfidfIndex",
    "answer_question",
    "chat_to_markdown",
    "process_uploads",
    "select_provider",
    "summarize",
]
