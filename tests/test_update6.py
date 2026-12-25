"""Update 6 regression tests: bug-hunter round fixes.

Covers Hindi/Hinglish search, greetings, same-name PDFs, page-limit
pre-check, storyboard validation caps, markdown injection, subtitle
sanitising, and empty-player guard.
"""

import pytest

from pdf_assistant.core import (
    Chunk,
    TfidfIndex,
    chat_to_markdown,
    extract_pages,
    markdown_escape,
    process_uploads,
    small_talk_reply,
    split_sentences,
    tokenize,
)
from pdf_assistant.llm import answer_question
from pdf_assistant.player import build_player_html
from pdf_assistant.sample import sample_documents
from pdf_assistant.storyboard import (
    Storyboard,
    delete_scene,
    extractive_storyboard,
    move_scene,
    update_scene,
    validate_storyboard,
)
from pdf_assistant.video import Segment, build_subtitles

HINDI = (
    "पानी का चक्र प्रकृति की एक महत्वपूर्ण प्रक्रिया है। "
    "सूर्य की गर्मी से पानी भाप बनता है। "
    "भाप ठंडी होकर बादल बनती है और वर्षा होती है।"
)


def _sample_storyboard():
    processed = process_uploads(sample_documents())
    return extractive_storyboard(processed.chunks, total_pages=5)


# --- Hindi / Hinglish -------------------------------------------------------

def test_hindi_tokens_keep_devanagari_words():
    tokens = tokenize(HINDI)
    assert "पानी" in tokens and "भाप" in tokens and "सूर्य" in tokens


def test_hindi_question_finds_hindi_document():
    index = TfidfIndex([Chunk("hindi.pdf", 1, HINDI)])
    hits = index.search("पानी भाप कैसे बनता है")
    assert hits and hits[0].chunk.source == "hindi.pdf"
    result = answer_question("पानी भाप कैसे बनता है", hits, {})
    assert "hindi.pdf" in result.text


def test_split_sentences_on_danda():
    sentences = split_sentences(HINDI)
    assert len(sentences) == 3
    assert sentences[0].endswith("।")


def test_hinglish_question_words_are_stopwords():
    tokens = tokenize("evaporation kya hai samjhao")
    assert tokens == ["evaporation"]


# --- Greetings / empty questions ---------------------------------------------

@pytest.mark.parametrize("question", ["hii", "hello", "namaste", "Hey!"])
def test_greetings_get_friendly_reply(question):
    result = answer_question(question, [], {})
    assert "Ask me anything" in result.text
    assert result.sources == []


@pytest.mark.parametrize("question", ["", "   ", "???"])
def test_empty_question_gets_guidance(question):
    assert "type a question" in small_talk_reply(question)


def test_hindi_question_is_not_small_talk():
    assert small_talk_reply("पानी क्या है") is None


def test_real_question_is_not_small_talk():
    assert small_talk_reply("What is evaporation?") is None


# --- Same-name PDFs / limits ---------------------------------------------------

def test_same_filename_different_pdfs_get_distinct_citations():
    water, photo = sample_documents()
    processed = process_uploads(
        [("notes.pdf", water[1]), ("notes.pdf", photo[1])])
    names = [f.name for f in processed.files]
    assert names == ["notes.pdf", "notes (2).pdf"]
    assert all(f.ok for f in processed.files)
    # Per-file chunk counts match the final chunk list per source.
    for result in processed.files:
        actual = sum(1 for c in processed.chunks
                     if c.source == result.name)
        assert result.chunks == actual > 0


def test_page_limit_checked_before_extraction():
    water = sample_documents()[0]
    pages, result = extract_pages("big.pdf", water[1], max_pages=2,
                                  total_page_limit=300)
    assert pages == []
    assert "300-page limit" in result.error
    assert result.pages == 3


def test_process_uploads_page_budget_across_files():
    water, photo = sample_documents()  # 3 + 2 pages
    processed = process_uploads(
        [water, photo], max_total_pages=4)
    assert processed.files[0].ok
    assert "4-page limit" in processed.files[1].error


def test_empty_and_corrupt_and_duplicate_still_friendly():
    water = sample_documents()[0]
    processed = process_uploads([
        ("empty.pdf", b""),
        ("fake.pdf", b"not a pdf at all"),
        water,
        ("copy.pdf", water[1]),
    ])
    assert processed.files[0].error == "The file is empty."
    assert "Could not read" in processed.files[1].error
    assert processed.files[2].ok
    assert processed.files[3].duplicate_of == water[0]
    assert processed.chunks  # one bad file never kills the rest


# --- Storyboard validation caps -------------------------------------------------

def test_empty_narration_edit_rejected_with_guidance():
    storyboard = _sample_storyboard()
    with pytest.raises(ValueError, match="no narration"):
        update_scene(storyboard, 0, narration="   ")


def test_huge_narration_edit_rejected():
    storyboard = _sample_storyboard()
    with pytest.raises(ValueError, match="4000 characters"):
        update_scene(storyboard, 0, narration="word " * 2000)


def test_too_many_scenes_rejected():
    data = {"scenes": [
        {"narration": f"Scene {i} narration text here.",
         "source_file": "f.pdf", "source_pages": [1]}
        for i in range(100)]}
    with pytest.raises(ValueError, match="maximum is 30"):
        validate_storyboard(data)


def test_validate_caps_icon_visual_keywords_and_pages():
    data = {"scenes": [{
        "title": "T", "narration": "Hello world, this is narration.",
        "icon": "X" * 500, "visual_description": "y" * 5000,
        "source_file": "f.pdf", "source_pages": [-3, 0, 2, 999999999],
        "keywords": ["k" * 200] * 10,
    }]}
    scene = validate_storyboard(data).scenes[0]
    assert len(scene.icon) <= 16
    assert len(scene.visual_description) <= 600
    assert scene.source_pages == [2]
    assert all(len(k) <= 40 for k in scene.keywords)


def test_move_scene_direction_zero_is_noop():
    storyboard = _sample_storyboard()
    moved = move_scene(storyboard, 1, 0)
    assert [s.title for s in moved.scenes] == \
        [s.title for s in storyboard.scenes]


def test_delete_last_scene_rejected():
    storyboard = _sample_storyboard()
    while len(storyboard.scenes) > 1:
        storyboard = delete_scene(storyboard, 0)
    with pytest.raises(ValueError, match="at least one scene"):
        delete_scene(storyboard, 0)


def test_xss_title_survives_as_plain_text_in_player():
    data = {"scenes": [{
        "title": "<script>alert(1)</script>",
        "narration": "Safe narration text for the scene.",
        "callouts": ["<img src=x onerror=alert(1)>", "Point two here",
                     "Point three here"],
        "source_file": "f.pdf", "source_pages": [1],
    }]}
    storyboard = validate_storyboard(data)
    html = build_player_html(storyboard)
    assert "<script>alert(1)</script>" not in html
    assert "\\u003cscript>" in html


def test_empty_storyboard_player_shows_guidance():
    # Already handled by the player JS empty-state (verified, not a bug).
    empty = Storyboard("t", "English", "Student", "Cartoon Classroom",
                       3, [], "m")
    assert "Generate a cartoon storyboard first" in \
        build_player_html(empty)


# --- Markdown / subtitle injection ----------------------------------------------

def test_markdown_escape_blocks_link_injection():
    assert markdown_escape("[click](http://evil)") == \
        "\\[click\\]\\(http://evil\\)"
    exported = chat_to_markdown(
        [{"role": "assistant", "content": "hi",
          "sources": [{"file": "[click](http://evil)", "page": 1}]}],
        ["[x](http://evil)"])
    assert "[click](http://evil)" not in exported
    assert "[x](http://evil)" not in exported


def test_citation_escapes_brackets_in_filename():
    chunk = Chunk("weird [name].pdf", 2, "text")
    assert chunk.citation == "[weird (name).pdf, p. 2]"


def test_subtitles_sanitise_timing_arrow():
    segment = Segment("scene", 2.0, scene_index=0,
                      sentence="a --> b is not a cue break", start=0.0)
    srt, vtt = build_subtitles([segment])
    assert srt.count("-->") == 1  # only the real timing line
    assert vtt.count("-->") == 1
