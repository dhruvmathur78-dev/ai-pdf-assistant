"""Tests for Update 4: callouts + animated cartoon player. Offline."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pdf_assistant.core import process_uploads  # noqa: E402
from pdf_assistant.player import (  # noqa: E402
    build_player_html,
    callout_schedule,
    player_data,
    sentence_schedule,
    theme_for_style,
)
from pdf_assistant.sample import sample_documents  # noqa: E402
from pdf_assistant.storyboard import (  # noqa: E402
    Scene,
    Storyboard,
    derive_callouts,
    extractive_storyboard,
    storyboard_from_dict,
    storyboard_to_json,
    storyboard_to_markdown,
    update_scene,
)


def sample_storyboard(style="Cartoon Classroom"):
    chunks = process_uploads(sample_documents()).chunks
    return extractive_storyboard(chunks, target_minutes=3, style=style)


def test_every_sample_scene_has_3_to_5_callouts():
    sb = sample_storyboard()
    assert len(sb.scenes) == 8
    for scene in sb.scenes:
        assert 3 <= len(scene.callouts) <= 5
        assert all(3 <= len(c) <= 80 for c in scene.callouts)
        # Callouts come from the scene's own words, not invented facts:
        # most callout words appear in narration/title/keywords.
        source_words = set(re.findall(
            r"[a-z]+", (scene.narration + " " + scene.title + " "
                        + " ".join(scene.keywords)).lower()))
        for callout in scene.callouts:
            words = [w for w in re.findall(r"[a-z]+", callout.lower())
                     if len(w) > 2]
            assert words
            assert sum(w in source_words for w in words) >= len(words) - 1


def test_derive_callouts_short_and_long_narration():
    short = derive_callouts("Water rises into the sky.", ["water"], "Rising")
    assert 3 <= len(short) <= 5
    long_text = " ".join(
        f"Step {i} explains how rivers carry water through valleys "
        f"and plains during season {i} of the year." for i in range(9))
    long_callouts = derive_callouts(long_text, ["rivers"], "Rivers")
    assert len(long_callouts) == 5
    assert derive_callouts("", [], "") == []


def test_callouts_editable_and_exported():
    sb = sample_storyboard()
    edited = update_scene(
        sb, 2, callouts="Sun heats the water\nVapour rises up\n"
                         "It cools and forms clouds")
    assert edited.scenes[2].callouts == [
        "Sun heats the water", "Vapour rises up",
        "It cools and forms clouds"]
    markdown = storyboard_to_markdown(edited)
    assert "Callout points" in markdown
    assert "1. Sun heats the water" in markdown
    data = json.loads(storyboard_to_json(edited))
    assert data["scenes"][2]["callouts"][1] == "Vapour rises up"
    round_trip = storyboard_from_dict(data)
    assert round_trip.scenes[2].callouts == edited.scenes[2].callouts


def test_old_storyboard_without_callouts_still_loads():
    sb = sample_storyboard()
    data = sb.to_dict()
    for scene in data["scenes"]:
        scene.pop("callouts", None)  # pre-Update-4 saved storyboard
    loaded = storyboard_from_dict(data)
    assert all(3 <= len(s.callouts) <= 5 for s in loaded.scenes)


def test_sentence_and_callout_timing_sums_to_scene_duration():
    sb = sample_storyboard()
    for scene in sb.scenes:
        sentences = sentence_schedule(scene)
        assert abs(sum(s["duration"] for s in sentences)
                   - scene.estimated_seconds) < 0.01
        assert sentences[0]["start"] == 0
        assert abs(sentences[-1]["end"]
                   - scene.estimated_seconds) < 0.01
        starts = [s["start"] for s in sentences]
        assert starts == sorted(starts)

        callouts = callout_schedule(scene)
        assert len(callouts) == len(scene.callouts)
        assert callouts[0]["start"] == 0
        assert abs(callouts[-1]["end"]
                   - scene.estimated_seconds) < 0.01
        c_starts = [c["start"] for c in callouts]
        assert c_starts == sorted(c_starts)
        assert all(c["duration"] >= 0 for c in callouts)


def test_player_html_controls_captions_citations_themes():
    sb = sample_storyboard()
    page = build_player_html(sb)
    for marker in ("playBtn", "prevBtn", "nextBtn", "restartBtn",
                   "speedSel", "captionBtn", "sceneSel", "seek",
                   "captionBar", "endOverlay", "replayBtn",
                   "prefers-reduced-motion", "aspect-ratio: 16 / 9"):
        assert marker in page
    assert "theme-classroom" in page
    assert "[sample-water-cycle.pdf, p. 1" in page  # citations embedded
    assert "Water Vapour Rises" in page
    # Self-contained: no external scripts, styles, fonts, or images.
    assert "http://" not in page.replace(
        "http://www.w3.org/2000/svg", "")
    assert "https://" not in page
    assert "<link" not in page and "<img" not in page
    assert 'src="' not in page


def test_player_style_themes_and_aliases():
    assert theme_for_style("Cartoon Classroom")["class_name"] == \
        "theme-classroom"
    assert theme_for_style("Hand-drawn Whiteboard")["class_name"] == \
        "theme-whiteboard"
    assert theme_for_style("Motion Explainer")["class_name"] == \
        "theme-motion"
    assert theme_for_style("Whiteboard")["class_name"] == "theme-whiteboard"
    assert theme_for_style("Storybook")["class_name"] == "theme-storybook"
    assert theme_for_style("unknown")["class_name"] == "theme-classroom"
    for style, cls in (("Hand-drawn Whiteboard", "theme-whiteboard"),
                       ("Motion Explainer", "theme-motion")):
        page = build_player_html(sample_storyboard(style=style))
        assert cls in page
        assert f'"style": "{style}"' in page


def test_player_escapes_script_payload():
    payload = '</script><script>alert("xss")</script>'
    scene = Scene(
        number=1, title=payload, narration=f"Safe text {payload} here.",
        visual_description=payload, on_screen_text=payload,
        visual_type="diagram", icon="💧", keywords=["water"],
        callouts=[payload, "Second point", "Third point"],
        source_file="evil.pdf", source_pages=[1], estimated_seconds=9)
    sb = Storyboard(title=payload, language="English", audience="Student",
                    style="Cartoon Classroom", target_minutes=1,
                    scenes=[scene], mode="test")
    page = build_player_html(sb)
    assert payload not in page
    assert "\\u003c/script>" in page  # JSON-escaped, cannot break out
    assert page.count("<script>") == 1  # only the player's own script
    assert "textContent" in page  # user text rendered via DOM text


def test_player_empty_and_single_scene():
    empty = Storyboard(title="Empty", language="English",
                       audience="Student", style="Cartoon Classroom",
                       target_minutes=1, scenes=[], mode="test")
    page = build_player_html(empty)
    assert "Generate a cartoon storyboard first" in page
    assert player_data(empty)["total_seconds"] == 0

    sb = sample_storyboard()
    single = Storyboard(title="One", language="English",
                        audience="Student", style="Cartoon Classroom",
                        target_minutes=1, scenes=[sb.scenes[2]],
                        mode="test")
    data = player_data(single)
    assert len(data["scenes"]) == 1
    assert data["scenes"][0]["callouts"]
    assert "Scene" in build_player_html(single)


def test_player_data_reflects_edits():
    sb = sample_storyboard()
    edited = update_scene(sb, 0, title="Edited Opening",
                          callouts=["First edited point",
                                    "Second edited point",
                                    "Third edited point"])
    page = build_player_html(edited)
    assert "Edited Opening" in page
    assert "First edited point" in page
