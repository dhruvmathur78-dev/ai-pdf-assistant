"""Update 8: one automatic retry on malformed storyboard JSON."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pdf_assistant.core import process_uploads  # noqa: E402
from pdf_assistant.llm import LLMError  # noqa: E402
from pdf_assistant.sample import sample_documents  # noqa: E402
from pdf_assistant.storyboard import generate_storyboard  # noqa: E402

GOOD = json.dumps({"title": "Water", "scenes": [
    {"title": "Intro", "narration": "Let us learn the water cycle.",
     "visual_description": "Teacher.", "on_screen_text": "Water",
     "visual_type": "title", "icon": "🎬", "keywords": ["water"],
     "callouts": ["Water cycle", "Rain", "Rivers"],
     "source_file": "sample-water-cycle.pdf", "source_pages": [1]},
]})


def sample_chunks():
    return process_uploads(sample_documents()).chunks


def sequence_transport(replies, calls):
    def transport(url, payload, headers, timeout):
        calls.append(payload)
        reply = replies[min(len(calls) - 1, len(replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        return {"choices": [{"message": {"content": reply}}]}
    return transport


def test_bad_json_then_good_succeeds_with_repair_prompt():
    calls = []
    sb = generate_storyboard(
        sample_chunks(), {"GROQ_API_KEY": "test-key"}, language="Hindi",
        transport=sequence_transport(['{"title": "broken", }', GOOD], calls))
    assert sb.mode.startswith("Groq")
    assert len(calls) == 2
    repair = calls[1]["messages"][-1]["content"]
    assert "not valid JSON" in repair


def test_bad_json_twice_falls_back_after_one_retry():
    calls = []
    sb = generate_storyboard(
        sample_chunks(), {"GROQ_API_KEY": "test-key"},
        transport=sequence_transport(["not json", "still not json"], calls))
    assert "fallback" in sb.mode
    assert len(calls) == 2
    assert len(sb.scenes) == 8


def test_provider_error_is_not_retried():
    calls = []
    sb = generate_storyboard(
        sample_chunks(), {"GROQ_API_KEY": "test-key"},
        transport=sequence_transport(
            [LLMError("Provider returned HTTP 403.")], calls))
    assert "fallback" in sb.mode
    assert "HTTP 403" in (sb.notice or "")
    assert len(calls) == 1
