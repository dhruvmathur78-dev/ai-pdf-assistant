"""Tests for Update 3: cartoon storyboard. Offline; LLM mocked."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pdf_assistant.core import Chunk, process_uploads  # noqa: E402
from pdf_assistant.sample import make_pdf_bytes, sample_documents  # noqa: E402
from pdf_assistant.storyboard import (  # noqa: E402
    delete_scene,
    extractive_storyboard,
    generate_storyboard,
    move_scene,
    storyboard_from_dict,
    storyboard_to_json,
    storyboard_to_markdown,
    update_scene,
    validate_storyboard,
)


def sample_chunks():
    return process_uploads(sample_documents()).chunks


def test_scene_counts_by_length():
    chunks = sample_chunks()
    assert len(extractive_storyboard(chunks, target_minutes=1).scenes) == 5
    assert len(extractive_storyboard(chunks, target_minutes=3).scenes) == 8
    assert len(extractive_storyboard(chunks, target_minutes=5).scenes) == 12


def test_intro_recap_citations_and_coverage():
    sb = extractive_storyboard(sample_chunks(), target_minutes=3)
    assert sb.scenes[0].visual_type == "title"
    assert sb.scenes[-1].visual_type == "summary"
    for scene in sb.scenes:
        assert scene.source_file.startswith("sample-")
        assert scene.source_pages
        assert scene.citation.startswith("[sample-")
        assert scene.narration and scene.visual_description
        assert scene.on_screen_text and scene.icon
        assert scene.estimated_seconds >= 4
    # Coverage across both files and all 5 sample pages.
    assert sb.coverage["page_count_covered"] == 5
    assert sb.coverage["total_pages"] == 5
    assert len(sb.coverage["files"]) == 2
    assert sb.total_seconds == sum(s.estimated_seconds for s in sb.scenes)
    assert sb.total_words > 200


def test_document_order_across_pages_and_files():
    sb = extractive_storyboard(sample_chunks(), target_minutes=5)
    order = []
    for scene in sb.scenes[1:-1]:
        file_index = 0 if "water" in scene.source_file else 1
        order.append((file_index, min(scene.source_pages)))
    assert order == sorted(order)


def test_small_one_page_document_graceful():
    data = make_pdf_bytes([[
        "Gravity Basics",
        "Gravity pulls objects toward the Earth with a steady force. "
        "Heavier and lighter objects fall together when air resistance "
        "is removed from the experiment completely.",
    ]])
    processed = process_uploads([("gravity.pdf", data)])
    sb = extractive_storyboard(processed.chunks, target_minutes=5)
    assert 3 <= len(sb.scenes) <= 12
    assert all(s.source_file == "gravity.pdf" for s in sb.scenes)


def test_empty_chunks_no_crash():
    sb = extractive_storyboard([], target_minutes=3)
    assert sb.scenes == []
    assert "Upload" in (sb.notice or "")


def test_hindi_hinglish_no_key_honesty():
    for language in ("Hindi", "Hinglish"):
        sb = extractive_storyboard(sample_chunks(), language=language)
        assert sb.language == language
        assert "Groq key is added at last" in (sb.notice or "")
        # Intro is localized; concept narration stays source language.
        assert sb.scenes[0].title != "Let's begin"
        concept_text = " ".join(s.narration for s in sb.scenes[1:-1])
        assert "water" in concept_text.lower()


def test_long_document_cap_notice():
    chunks = [
        Chunk(source="big.pdf", page=i + 1,
              text=(f"Topic {i} explains an important idea about rivers "
                    f"and mountains in region {i} with clear examples "
                    "for students to remember during revision time."),
              index=i)
        for i in range(60)
    ]
    sb = extractive_storyboard(chunks, target_minutes=3, total_pages=60)
    assert "Condensed explanation" in (sb.notice or "")
    assert sb.coverage["total_pages"] == 60
    pages = [min(s.source_pages) for s in sb.scenes[1:-1]]
    assert pages == sorted(pages)
    assert pages[0] <= 10 and pages[-1] >= 50  # covers start to end


def _mock_transport(content):
    def transport(url, payload, headers, timeout):
        assert "chat/completions" in url
        return {"choices": [{"message": {"content": content}}]}
    return transport


def test_llm_json_storyboard_mocked():
    payload = {
        "title": "Water and Plants Cartoon",
        "scenes": [
            {"title": "Start", "narration": "Welcome to the cartoon.",
             "visual_description": "Teacher waves.",
             "on_screen_text": "Welcome", "visual_type": "title",
             "icon": "🎬", "keywords": ["water"],
             "source_file": "sample-water-cycle.pdf", "source_pages": [1]},
            {"title": "Evaporation",
             "narration": "The sun heats water and vapour rises.",
             "visual_description": "Sun over a river, arrows rise.",
             "on_screen_text": "Evaporation", "visual_type": "flow",
             "icon": "☀️", "keywords": ["evaporation"],
             "source_file": "sample-water-cycle.pdf", "source_pages": [1]},
            {"title": "Recap", "narration": "Remember evaporation.",
             "visual_description": "Teacher ticks a board.",
             "on_screen_text": "Recap", "visual_type": "summary",
             "icon": "🏁", "keywords": ["recap"],
             "source_file": "sample-photosynthesis.pdf",
             "source_pages": [2]},
        ],
    }
    sb = generate_storyboard(
        sample_chunks(), {"GROQ_API_KEY": "test-key"},
        language="Hinglish", transport=_mock_transport(json.dumps(payload)))
    assert sb.mode.startswith("Groq")
    assert sb.language == "Hinglish"
    assert len(sb.scenes) == 3
    assert sb.scenes[1].citation == "[sample-water-cycle.pdf, p. 1]"


def test_llm_bad_json_and_bad_citations_fall_back():
    bad = generate_storyboard(
        sample_chunks(), {"GROQ_API_KEY": "test-key"},
        transport=_mock_transport("not json at all"))
    assert "fallback" in bad.mode
    assert len(bad.scenes) == 8

    invented = {"title": "X", "scenes": [
        {"title": "A", "narration": "Made up.", "source_file": "nope.pdf",
         "source_pages": [99]}]}
    sb = generate_storyboard(
        sample_chunks(), {"GROQ_API_KEY": "test-key"},
        transport=_mock_transport(json.dumps(invented)))
    assert "fallback" in sb.mode
    assert all(s.source_file.startswith("sample-") for s in sb.scenes)


def test_edit_delete_move_and_export():
    sb = extractive_storyboard(sample_chunks(), target_minutes=1)
    edited = update_scene(sb, 1, title="My Title",
                          narration="Short new narration here.")
    assert edited.scenes[1].title == "My Title"
    assert edited.scenes[1].estimated_seconds >= 4
    assert sb.scenes[1].title != "My Title"  # original untouched

    moved = move_scene(edited, 1, 1)
    assert moved.scenes[2].title == "My Title"
    assert [s.number for s in moved.scenes] == [1, 2, 3, 4, 5]
    assert move_scene(moved, 0, -1).scenes[0].number == 1  # edge no-op

    deleted = delete_scene(moved, 0)
    assert len(deleted.scenes) == 4
    assert [s.number for s in deleted.scenes] == [1, 2, 3, 4]

    markdown = storyboard_to_markdown(deleted)
    assert "Scene 1" in markdown and "Narration:" in markdown
    assert "[sample-" in markdown
    data = json.loads(storyboard_to_json(deleted))
    assert data["scenes"] and data["total_seconds"] > 0
    round_trip = storyboard_from_dict(data)
    assert len(round_trip.scenes) == 4


def test_validation_rejects_empty():
    with pytest.raises(ValueError):
        validate_storyboard({"scenes": []})
    with pytest.raises(ValueError):
        validate_storyboard({"scenes": [{"title": "No narration"}]})
