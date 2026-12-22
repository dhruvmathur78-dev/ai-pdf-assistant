"""Update 5 tests: voice mapping, timeline/subtitles, frames, MP4 render
with mocked TTS, silent fallback, cache key, player voice JS."""

import math
import struct
import wave

import pytest

from pdf_assistant.player import build_player_html
from pdf_assistant.sample import sample_documents
from pdf_assistant.core import process_uploads
from pdf_assistant.storyboard import Scene, Storyboard, extractive_storyboard
from pdf_assistant.video import (
    FORMATS,
    build_subtitles,
    build_timeline,
    find_ffmpeg,
    render_frame,
    render_video,
    video_cache_key,
    voice_for,
)


def _storyboard(language="English", scenes=2):
    scene_list = []
    for i in range(scenes):
        scene_list.append(Scene(
            number=i + 1,
            title=f"Water Cycle Part {i + 1}",
            narration=("The sun heats the water. "
                       "Warm vapour rises into the sky."),
            visual_description="flow arrows",
            on_screen_text="Water Cycle",
            visual_type="flow",
            icon="💧",
            keywords=["water", "vapour"],
            callouts=["Sun heats water", "Vapour rises up",
                      "Clouds form above"],
            source_file="notes.pdf",
            source_pages=[i + 1],
            estimated_seconds=10,
        ))
    return Storyboard(
        title="Explain: water cycle", language=language,
        audience="Student", style="Cartoon Classroom", target_minutes=1,
        scenes=scene_list, mode="No-key extractive mode")


def _tone_tts(text, language, gender, out_path, providers):
    """Mock TTS: 1.2s sine tone wav (ffmpeg probes/converts it)."""
    rate = 22050
    frames = int(rate * 1.2)
    with wave.open(str(out_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(
            struct.pack("<h", int(9000 * math.sin(2 * math.pi * 440 * t / rate)))
            for t in range(frames)))
    return "edge"


def _failing_tts(text, language, gender, out_path, providers):
    raise RuntimeError("voice service down")


def test_voice_mapping_indian_english_and_hindi():
    assert voice_for("English", "Female")["edge"] == "en-IN-NeerjaNeural"
    assert voice_for("English", "Male")["edge"] == "en-IN-PrabhatNeural"
    assert voice_for("Hindi", "Female")["edge"] == "hi-IN-SwaraNeural"
    assert voice_for("Hindi", "Male")["google"] == "hi"
    # Hinglish reads best with an Indian English voice.
    assert voice_for("Hinglish", "Female")["google"] == "en-IN"
    assert voice_for("Unknown", "Unknown")["edge"] == "en-IN-NeerjaNeural"


def test_timeline_intro_scenes_end_and_callout_reveals():
    storyboard = _storyboard()
    segments = build_timeline(storyboard, [[3.0, 4.0], [2.0, 2.5]])
    assert segments[0].kind == "intro"
    assert segments[-1].kind == "end"
    scene_segments = [s for s in segments if s.kind == "scene"]
    assert [s.duration for s in scene_segments] == [3.0, 4.0, 2.0, 2.5]
    # starts are cumulative and total = intro + narration + end
    assert segments[-1].end == pytest.approx(2.0 + 11.5 + 2.5)
    for previous, current in zip(segments, segments[1:]):
        assert current.start == pytest.approx(previous.end)
    # callouts reveal progressively, all visible by the last sentence
    assert scene_segments[0].revealed_callouts >= 1
    assert scene_segments[1].revealed_callouts == 3
    assert scene_segments[1].active_callout == 2


def test_timeline_estimated_durations_sum_to_scene_seconds():
    storyboard = _storyboard()
    segments = build_timeline(storyboard)
    for scene_index in (0, 1):
        total = sum(s.duration for s in segments
                    if s.scene_index == scene_index)
        assert total == pytest.approx(10.0, abs=0.01)


def test_subtitles_srt_and_vtt_timing():
    segments = build_timeline(_storyboard(), [[3.0, 4.0], [2.0, 2.5]])
    srt, vtt = build_subtitles(segments)
    assert srt.startswith("1\n00:00:02,000 --> 00:00:05,000\n"
                          "The sun heats the water.")
    assert "00:00:09,000 --> 00:00:11,000" in srt
    assert vtt.startswith("WEBVTT")
    assert "00:00:02.000 --> 00:00:05.000" in vtt
    assert srt.count("-->") == 4 and vtt.count("-->") == 4


def test_frame_sizes_both_formats():
    storyboard = _storyboard()
    segment = build_timeline(storyboard)[1]
    for size in FORMATS.values():
        frame = render_frame(storyboard, segment, size, progress=0.4)
        assert frame.size == size
        assert frame.mode == "RGB"
    intro = render_frame(storyboard, build_timeline(storyboard)[0],
                         (1280, 720))
    assert intro.size == (1280, 720)


def test_cache_key_changes_with_edits_and_settings():
    storyboard = _storyboard()
    key = video_cache_key(storyboard, "Female",
                          "16:9 landscape (YouTube)", True)
    assert key == video_cache_key(storyboard, "Female",
                                  "16:9 landscape (YouTube)", True)
    assert key != video_cache_key(storyboard, "Male",
                                  "16:9 landscape (YouTube)", True)
    assert key != video_cache_key(storyboard, "Female",
                                  "9:16 vertical (Shorts/Reels)", True)
    edited = _storyboard()
    edited.scenes[0].narration = "Completely different narration here."
    assert key != video_cache_key(edited, "Female",
                                  "16:9 landscape (YouTube)", True)


@pytest.mark.skipif(not find_ffmpeg(), reason="ffmpeg unavailable")
def test_render_video_with_mocked_voice():
    result = render_video(
        _storyboard(), gender="Female", fmt="16:9 landscape (YouTube)",
        tts_func=_tone_tts, use_cache=False)
    assert result.mp4_bytes[4:8] == b"ftyp"  # MP4 container
    assert result.voice_status == "edge"
    # intro 2 + 4 sentences x 1.2s tone + end 2.5
    assert result.duration_seconds == pytest.approx(9.3, abs=0.6)
    assert (result.width, result.height) == (1280, 720)
    assert "The sun heats the water." in result.srt
    assert result.size_mb > 0


@pytest.mark.skipif(not find_ffmpeg(), reason="ffmpeg unavailable")
def test_render_video_vertical_format():
    result = render_video(
        _storyboard(scenes=1), gender="Male",
        fmt="9:16 vertical (Shorts/Reels)", burned_captions=False,
        tts_func=_tone_tts, use_cache=False)
    assert (result.width, result.height) == (720, 1280)
    assert result.mp4_bytes[4:8] == b"ftyp"


@pytest.mark.skipif(not find_ffmpeg(), reason="ffmpeg unavailable")
def test_render_video_tts_failure_falls_back_to_silent_captions():
    result = render_video(
        _storyboard(scenes=1), tts_func=_failing_tts, use_cache=False)
    assert result.voice_status == "silent"
    assert "silent audio track" in result.notice
    assert result.mp4_bytes[4:8] == b"ftyp"  # video still produced
    assert "The sun heats the water." in result.srt


def test_render_video_caps_are_honest():
    with pytest.raises(ValueError, match="Generate a storyboard"):
        render_video(_storyboard(scenes=0))
    many = _storyboard(scenes=15)
    with pytest.raises(ValueError, match="up to 14 scenes"):
        render_video(many)
    long_storyboard = _storyboard(scenes=1)
    long_storyboard.scenes[0].narration = " ".join(["word"] * 1001) + "."
    with pytest.raises(ValueError, match="capped at 1000 words"):
        render_video(long_storyboard)


def test_player_voice_js_present_and_safe():
    storyboard = _storyboard()
    storyboard.scenes[0].narration = (
        "Safe text </script><script>alert(1)</script> here. "
        "Second sentence follows.")
    html = build_player_html(storyboard)
    assert "voiceBtn" in html
    assert "speechSynthesis" in html
    assert "SpeechSynthesisUtterance" in html
    assert "hi-IN" in html and "en-IN" in html
    # PDF text still cannot break out of the script tag.
    assert "</script><script>alert(1)" not in html


def test_sample_storyboard_timeline_covers_all_scenes():
    processed = process_uploads(sample_documents())
    storyboard = extractive_storyboard(processed.chunks)
    segments = build_timeline(storyboard)
    covered = {s.scene_index for s in segments if s.kind == "scene"}
    assert covered == set(range(len(storyboard.scenes)))
    srt, _vtt = build_subtitles(segments)
    assert srt.count("-->") == sum(
        1 for s in segments if s.kind == "scene")
