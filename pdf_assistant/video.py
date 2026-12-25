"""Voice narration + MP4 export (Update 5).

Turns an editable storyboard into a downloadable cartoon video:

* **Voice (free, no key):** Microsoft Edge neural voices via
  ``edge-tts`` are tried first (Indian English / Hindi, female and
  male). If that service is unreachable, a small built-in client for
  Google Translate's free TTS endpoint is used. If both fail, the MP4
  is still produced with burned-in captions and a silent audio track,
  and the result says so honestly — voice success is never faked.
* **Frames:** Pillow renders one still per narration sentence matching
  the Update 4 player design (title bar, central cartoon visual,
  numbered callouts revealed progressively with the active one
  highlighted, caption bar, source citation footer, progress bar).
  Segment durations come from the *actual* TTS audio when available.
* **Encoding:** H.264/AAC MP4 via the ffmpeg binary bundled with
  ``imageio-ffmpeg`` (Streamlit Cloud has no system ffmpeg/apt), with
  a system ``ffmpeg`` fallback. 16:9 (1280x720) and 9:16 (720x1280).
* **Subtitles:** SRT + VTT with sentence timings from the same plan.

Fonts: no binary font is committed (the GitHub push route is
text-only), so frames use the first font found on the host (Noto Sans
/ DejaVu / Liberation, Devanagari variant when Hindi text is present)
and Pillow's built-in scalable default otherwise. If no Devanagari
font exists on the host, Hindi captions in the *video* may not render
(the SRT/VTT subtitles and the voice are still correct) — this is
reported in the result notice.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .player import split_narration_sentences
from .storyboard import Scene, Storyboard, derive_callouts, estimate_seconds

# --------------------------------------------------------------------------
# Voices
# --------------------------------------------------------------------------

# language -> gender -> (edge-tts voice, google tts lang, label)
VOICES: dict[str, dict[str, dict]] = {
    "English": {
        "Female": {"edge": "en-IN-NeerjaNeural", "google": "en-IN",
                   "label": "Female · Indian English (Neerja)"},
        "Male": {"edge": "en-IN-PrabhatNeural", "google": "en-IN",
                 "label": "Male · Indian English (Prabhat)"},
    },
    "Hindi": {
        "Female": {"edge": "hi-IN-SwaraNeural", "google": "hi",
                   "label": "Female · Hindi (Swara)"},
        "Male": {"edge": "hi-IN-MadhurNeural", "google": "hi",
                 "label": "Male · Hindi (Madhur)"},
    },
    # Hinglish is Roman-script Hindi+English; an Indian English voice
    # reads it most naturally. Devanagari sentences (intro/recap in
    # no-key mode are Roman too) still work with this choice.
    "Hinglish": {
        "Female": {"edge": "en-IN-NeerjaNeural", "google": "en-IN",
                   "label": "Female · Indian English for Hinglish (Neerja)"},
        "Male": {"edge": "en-IN-PrabhatNeural", "google": "en-IN",
                 "label": "Male · Indian English for Hinglish (Prabhat)"},
    },
}
VOICE_GENDERS = ["Female", "Male"]
FORMATS = {
    "16:9 landscape (YouTube)": (1280, 720),
    "9:16 vertical (Shorts/Reels)": (720, 1280),
}
INTRO_SECONDS = 2.0
END_SECONDS = 2.5
MAX_SCENES = 14
MAX_NARRATION_WORDS = 1000  # ~7-8 minutes of speech; cloud-friendly cap
FPS = 10


def voice_for(language: str, gender: str) -> dict:
    lang = VOICES.get(language) or VOICES["English"]
    return lang.get(gender) or lang["Female"]


def _has_devanagari(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u097f]", text or ""))


# --------------------------------------------------------------------------
# Timeline planning (pure, testable)
# --------------------------------------------------------------------------

@dataclass
class Segment:
    kind: str                      # "intro" | "scene" | "end"
    duration: float
    scene_index: int = -1
    sentence: str = ""
    revealed_callouts: int = 0     # how many callouts are visible
    active_callout: int = -1
    start: float = 0.0

    @property
    def end(self) -> float:
        return self.start + self.duration


def build_timeline(storyboard: Storyboard,
                   sentence_durations: list[list[float]] | None = None,
                   ) -> list[Segment]:
    """Intro card + one segment per narration sentence + end card.

    ``sentence_durations[scene][sentence]`` comes from real TTS audio
    when available; otherwise scene seconds are split by word count.
    """
    segments: list[Segment] = [Segment("intro", INTRO_SECONDS)]
    for scene_index, scene in enumerate(storyboard.scenes):
        sentences = split_narration_sentences(scene.narration) or [""]
        callouts = scene.callouts or derive_callouts(
            scene.narration, scene.keywords, scene.title)
        durations = None
        if sentence_durations and scene_index < len(sentence_durations):
            candidate = sentence_durations[scene_index]
            if len(candidate) == len(sentences) and all(
                    d and d > 0 for d in candidate):
                durations = [float(d) for d in candidate]
        if durations is None:
            total = float(max(1, scene.estimated_seconds))
            weights = [max(1, len(s.split())) for s in sentences]
            durations = [total * w / sum(weights) for w in weights]
        for i, (sentence, duration) in enumerate(zip(sentences, durations)):
            if callouts:
                revealed = min(
                    len(callouts),
                    max(1, round((i + 1) * len(callouts) / len(sentences))))
            else:
                revealed = 0
            segments.append(Segment(
                kind="scene", duration=max(0.6, float(duration)),
                scene_index=scene_index, sentence=sentence,
                revealed_callouts=revealed,
                active_callout=revealed - 1 if revealed else -1,
            ))
    segments.append(Segment("end", END_SECONDS))
    start = 0.0
    for segment in segments:
        segment.start = round(start, 3)
        start += segment.duration
    return segments


def _srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_subtitles(segments: list[Segment]) -> tuple[str, str]:
    """(SRT, VTT) for narration sentences, timed from the timeline."""
    cues = [s for s in segments if s.kind == "scene" and s.sentence]
    srt_blocks, vtt_blocks = [], ["WEBVTT", ""]
    for number, segment in enumerate(cues, start=1):
        # "-->" inside cue text would corrupt SRT/VTT timing lines.
        text = re.sub(r"\s+", " ", segment.sentence).strip().replace(
            "-->", "->")
        srt_blocks.append(
            f"{number}\n{_srt_time(segment.start)} --> "
            f"{_srt_time(segment.end)}\n{text}\n")
        vtt_blocks.append(
            f"{_srt_time(segment.start).replace(',', '.')} --> "
            f"{_srt_time(segment.end).replace(',', '.')}\n{text}\n")
    return "\n".join(srt_blocks), "\n".join(vtt_blocks)


def video_cache_key(storyboard: Storyboard, gender: str, fmt: str,
                    burned_captions: bool) -> str:
    payload = json.dumps(
        {"storyboard": storyboard.to_dict(), "gender": gender,
         "format": fmt, "captions": burned_captions},
        sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


# --------------------------------------------------------------------------
# TTS providers (free, no key)
# --------------------------------------------------------------------------

class TTSUnavailable(Exception):
    pass


def _edge_tts(text: str, voice: str, out_path: Path,
              timeout: float = 30.0) -> None:
    try:
        import edge_tts
    except ImportError as exc:
        raise TTSUnavailable("edge-tts not installed") from exc

    async def _run() -> None:
        communicate = edge_tts.Communicate(text, voice)
        await asyncio.wait_for(communicate.save(str(out_path)),
                               timeout=timeout)

    try:
        asyncio.run(_run())
    except Exception as exc:
        raise TTSUnavailable(f"Edge voice failed: {exc}") from exc
    if not out_path.exists() or out_path.stat().st_size < 1000:
        raise TTSUnavailable("Edge voice returned no audio.")


def _google_chunks(text: str, limit: int = 180) -> list[str]:
    chunks, current = [], ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > limit:
            chunks.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        chunks.append(current)
    return chunks or [text[:limit]]


def _google_tts(text: str, lang: str, out_path: Path,
                timeout: float = 20.0) -> None:
    """Small client for Google Translate's free TTS endpoint."""
    audio = b""
    for chunk in _google_chunks(text):
        query = urllib.parse.urlencode(
            {"ie": "UTF-8", "client": "tw-ob", "q": chunk, "tl": lang})
        request = urllib.request.Request(
            f"https://translate.google.com/translate_tts?{query}",
            headers={"User-Agent": "Mozilla/5.0"})
        last_error: Exception | None = None
        for _attempt in range(2):
            try:
                with urllib.request.urlopen(request,
                                            timeout=timeout) as response:
                    data = response.read()
                if len(data) < 500:
                    raise TTSUnavailable("Google voice returned no audio.")
                audio += data
                last_error = None
                break
            except Exception as exc:  # network/HTTP -> retry once
                last_error = exc
        if last_error is not None:
            raise TTSUnavailable(f"Google voice failed: {last_error}")
    out_path.write_bytes(audio)


def synthesize_sentence(text: str, language: str, gender: str,
                        out_path: Path, providers: list[str]) -> str:
    """Try providers in order; return the provider name that worked.

    ``providers`` is mutated by the caller: once a provider fails it is
    dropped for the remaining sentences so a dead service cannot add a
    timeout to every sentence.
    """
    voice = voice_for(language, gender)
    # Devanagari sentences always use the Hindi voice, whatever the
    # storyboard language label says.
    if _has_devanagari(text) and language != "Hindi":
        voice = voice_for("Hindi", gender)
    errors = []
    for provider in list(providers):
        try:
            if provider == "edge":
                _edge_tts(text, voice["edge"], out_path)
            else:
                _google_tts(text, voice["google"], out_path)
            return provider
        except Exception as exc:
            errors.append(str(exc)[:160])
            providers.remove(provider)
    raise TTSUnavailable("; ".join(errors) or "No voice provider.")


# --------------------------------------------------------------------------
# ffmpeg helpers
# --------------------------------------------------------------------------

def find_ffmpeg() -> str | None:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    return shutil.which("ffmpeg")


def probe_duration(ffmpeg: str, path: Path) -> float | None:
    """Duration in seconds via ffmpeg -i (no ffprobe on Streamlit Cloud)."""
    try:
        result = subprocess.run(
            [ffmpeg, "-i", str(path)], capture_output=True, text=True,
            timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)",
                      result.stderr or "")
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _run_ffmpeg(ffmpeg: str, args: list[str], timeout: float = 600) -> None:
    result = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args],
        capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(
            "Video encoding failed: "
            + (result.stderr or "ffmpeg error").strip()[-400:])


# --------------------------------------------------------------------------
# Frame rendering (Pillow)
# --------------------------------------------------------------------------

_FONT_CANDIDATES = {
    (False, False): [
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    (True, False): [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    (False, True): [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    ],
    (True, True): [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    ],
}
_font_cache: dict = {}


def _font(size: int, bold: bool = False, devanagari: bool = False):
    from PIL import ImageFont

    key = (size, bold, devanagari)
    if key in _font_cache:
        return _font_cache[key]
    font = None
    for path in _FONT_CANDIDATES.get((bold, devanagari), []):
        if Path(path).exists():
            try:
                font = ImageFont.truetype(path, size)
                break
            except OSError:
                continue
    if font is None and devanagari:  # fall back to the Latin font
        return _font(size, bold, False)
    if font is None:
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:
            font = ImageFont.load_default()
    _font_cache[key] = font
    return font


def devanagari_font_available() -> bool:
    return any(Path(p).exists()
               for p in _FONT_CANDIDATES[(False, True)])


# Palettes mirror player.py themes: (stage top, stage bottom, ink,
# accent, accent2, header, header ink, card)
_PALETTES = {
    "Cartoon Classroom": ((232, 246, 255), (255, 243, 214), (20, 35, 30),
                          (11, 110, 79), (245, 158, 11), (11, 61, 46),
                          (255, 255, 255), (255, 255, 255)),
    "Hand-drawn Whiteboard": ((255, 255, 255), (253, 253, 244),
                              (31, 41, 55), (37, 99, 235), (220, 38, 38),
                              (31, 41, 55), (255, 255, 255),
                              (255, 255, 255)),
    "Motion Explainer": ((30, 58, 95), (15, 39, 72), (248, 250, 252),
                         (56, 189, 248), (251, 191, 36), (11, 31, 56),
                         (255, 255, 255), (255, 255, 255)),
    "Whiteboard": ((255, 255, 255), (253, 253, 244), (31, 41, 55),
                   (37, 99, 235), (220, 38, 38), (31, 41, 55),
                   (255, 255, 255), (255, 255, 255)),
    "Storybook": ((253, 242, 227), (253, 232, 239), (59, 42, 32),
                  (180, 83, 9), (190, 24, 93), (91, 52, 39),
                  (255, 255, 255), (255, 250, 242)),
}


def _palette(style: str):
    return _PALETTES.get((style or "").strip(),
                         _PALETTES["Cartoon Classroom"])


def _wrap(draw, text: str, font, max_width: int,
          max_lines: int = 4) -> list[str]:
    words = (text or "").split()
    lines, current = [], ""
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
            if len(lines) >= max_lines:
                break
    if current and len(lines) < max_lines:
        lines.append(current)
    if lines and len(words) > len(" ".join(lines).split()):
        lines[-1] = lines[-1].rstrip(" .,;:") + "…"
    return lines or [""]


def _draw_text_block(draw, xy, text, font, fill, max_width,
                     line_spacing=1.25, max_lines=4, align="left"):
    x, y = xy
    lines = _wrap(draw, text, font, max_width, max_lines)
    size = getattr(font, "size", 20)
    for line in lines:
        line_x = x
        if align == "center":
            line_x = x + (max_width - draw.textlength(line, font=font)) / 2
        draw.text((line_x, y), line, font=font, fill=fill)
        y += size * line_spacing
    return y


def _gradient(width: int, height: int, top, bottom):
    from PIL import Image

    base = Image.new("RGB", (1, height))
    for y in range(height):
        ratio = y / max(1, height - 1)
        base.putpixel((0, y), tuple(
            round(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3)))
    return base.resize((width, height))


def _draw_central_visual(draw, box, scene: Scene, palette) -> None:
    """Simplified shapes version of the player's SVG visual."""
    _top, _bottom, ink, accent, accent2, _header, _hink, card = palette
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    cx, cy = x0 + w / 2, y0 + h / 2
    # sun + cloud + ground backdrop
    sun_r = min(w, h) * 0.09
    sx, sy = x1 - sun_r * 2.2, y0 + sun_r * 2.0
    for angle in range(0, 360, 45):
        import math
        rad = math.radians(angle)
        draw.line([sx + sun_r * 1.25 * math.cos(rad),
                   sy + sun_r * 1.25 * math.sin(rad),
                   sx + sun_r * 1.65 * math.cos(rad),
                   sy + sun_r * 1.65 * math.sin(rad)],
                  fill=accent2, width=max(3, int(sun_r / 6)))
    draw.ellipse([sx - sun_r, sy - sun_r, sx + sun_r, sy + sun_r],
                 fill=accent2)
    cloud_w = w * 0.30
    draw.ellipse([x0 + w * 0.04, y0 + h * 0.05,
                  x0 + w * 0.04 + cloud_w, y0 + h * 0.20], fill=card)
    draw.ellipse([x0 + w * 0.14, y0 + h * 0.01,
                  x0 + w * 0.14 + cloud_w * 0.7, y0 + h * 0.16], fill=card)
    draw.ellipse([x0 + w * 0.03, y1 - h * 0.10, x1 - w * 0.03,
                  y1 + h * 0.04], fill=accent)

    visual_type = scene.visual_type or "diagram"
    if visual_type == "title":
        draw.rounded_rectangle(
            [cx - w * 0.32, cy - h * 0.30, cx + w * 0.32, cy + h * 0.30],
            radius=24, fill=card, outline=accent2, width=6)
        import math
        points = []
        for i in range(10):
            angle = -math.pi / 2 + i * math.pi / 5
            radius = min(w, h) * (0.20 if i % 2 == 0 else 0.085)
            points.append((cx + radius * math.cos(angle),
                           cy + radius * math.sin(angle)))
        draw.polygon(points, fill=accent2)
    elif visual_type == "character":
        head_r = min(w, h) * 0.14
        hx, hy = cx - w * 0.14, cy - h * 0.16
        draw.ellipse([hx - head_r, hy - head_r, hx + head_r, hy + head_r],
                     fill=(242, 196, 155))
        draw.pieslice([hx - head_r, hy - head_r * 1.15, hx + head_r,
                       hy + head_r * 0.4], start=180, end=360,
                      fill=(59, 42, 32))
        for dx in (-0.35, 0.35):
            draw.ellipse([hx + dx * head_r - 4, hy - 4,
                          hx + dx * head_r + 4, hy + 4], fill=ink)
        draw.arc([hx - head_r * 0.45, hy, hx + head_r * 0.45,
                  hy + head_r * 0.7], start=15, end=165, fill=ink, width=4)
        draw.polygon([(hx - head_r * 1.05, y1 - h * 0.06),
                      (hx - head_r * 0.65, hy + head_r * 1.05),
                      (hx + head_r * 0.65, hy + head_r * 1.05),
                      (hx + head_r * 1.05, y1 - h * 0.06)], fill=accent)
        draw.line([hx + head_r * 0.7, hy + head_r * 1.5,
                   cx + w * 0.10, cy - h * 0.10],
                  fill=(138, 90, 43), width=7)
        bubble = [cx + w * 0.08, y0 + h * 0.16, x1 - w * 0.05,
                  y0 + h * 0.42]
        draw.rounded_rectangle(bubble, radius=20, fill=card)
        draw.polygon([(bubble[0] + 18, bubble[3]),
                      (bubble[0] + 2, bubble[3] + h * 0.08),
                      (bubble[0] + 52, bubble[3])], fill=card)
        for i in range(3):
            dot_x = bubble[0] + (bubble[2] - bubble[0]) * (0.28 + 0.22 * i)
            dot_y = (bubble[1] + bubble[3]) / 2
            draw.ellipse([dot_x - 8, dot_y - 8, dot_x + 8, dot_y + 8],
                         fill=accent)
    elif visual_type == "flow":
        centres = [x0 + w * f for f in (0.18, 0.50, 0.82)]
        radius = min(w, h) * 0.15
        for i, centre_x in enumerate(centres):
            if i < 2:
                draw.line([centre_x + radius + 8, cy,
                           centres[i + 1] - radius - 20, cy],
                          fill=accent2, width=8)
                draw.polygon([(centres[i + 1] - radius - 8, cy),
                              (centres[i + 1] - radius - 30, cy - 14),
                              (centres[i + 1] - radius - 30, cy + 14)],
                             fill=accent2)
            draw.ellipse([centre_x - radius, cy - radius,
                          centre_x + radius, cy + radius],
                         fill=accent2 if i == 1 else accent)
            number_font = _font(int(radius), bold=True)
            label = str(i + 1)
            draw.text((centre_x - draw.textlength(label, font=number_font) / 2,
                       cy - radius * 0.62), label, font=number_font,
                      fill=(255, 255, 255))
    elif visual_type == "comparison":
        left = [x0 + w * 0.06, y0 + h * 0.22, cx - w * 0.07, y1 - h * 0.14]
        right = [cx + w * 0.07, y0 + h * 0.22, x1 - w * 0.06, y1 - h * 0.14]
        draw.rounded_rectangle(left, radius=20, fill=accent)
        draw.rounded_rectangle(right, radius=20, fill=accent2)
        for rect in (left, right):
            mid = (rect[0] + rect[2]) / 2
            draw.ellipse([mid - 26, rect[1] + h * 0.08, mid + 26,
                          rect[1] + h * 0.08 + 52], fill=card)
            draw.rounded_rectangle(
                [mid - 52, rect[1] + h * 0.34, mid + 52,
                 rect[1] + h * 0.34 + 14], radius=7, fill=card)
            draw.rounded_rectangle(
                [mid - 38, rect[1] + h * 0.46, mid + 38,
                 rect[1] + h * 0.46 + 14], radius=7, fill=card)
        draw.ellipse([cx - 38, cy - 38, cx + 38, cy + 38], fill=card)
        vs_font = _font(30, bold=True)
        draw.text((cx - draw.textlength("VS", font=vs_font) / 2, cy - 20),
                  "VS", font=vs_font, fill=ink)
    elif visual_type == "timeline":
        line_y = cy + h * 0.08
        draw.line([x0 + w * 0.06, line_y, x1 - w * 0.06, line_y],
                  fill=accent2, width=9)
        for i, frac in enumerate((0.14, 0.38, 0.62, 0.86)):
            px = x0 + w * frac
            draw.line([px, line_y, px, line_y - h * 0.24],
                      fill=(100, 116, 139), width=5)
            draw.polygon([(px, line_y - h * 0.36),
                          (px + w * 0.10, line_y - h * 0.29),
                          (px, line_y - h * 0.22)],
                         fill=accent if i % 2 else accent2)
            draw.ellipse([px - 17, line_y - 17, px + 17, line_y + 17],
                         fill=accent2 if i % 2 else accent)
    elif visual_type == "summary":
        board = [cx - w * 0.30, y0 + h * 0.14, cx + w * 0.30,
                 y1 - h * 0.12]
        draw.rounded_rectangle(board, radius=18, fill=card,
                               outline=accent, width=6)
        for i in range(3):
            row_y = board[1] + (board[3] - board[1]) * (0.24 + 0.26 * i)
            draw.line([board[0] + 34, row_y, board[0] + 48, row_y + 14,
                       board[0] + 74, row_y - 16], fill=accent, width=8,
                      joint="curve")
            draw.rounded_rectangle(
                [board[0] + 96, row_y - 7, board[2] - 34, row_y + 7],
                radius=7, fill=(203, 213, 225))
    else:  # diagram
        satellites = [(x0 + w * 0.16, y0 + h * 0.28),
                      (x1 - w * 0.16, y0 + h * 0.28),
                      (x0 + w * 0.16, y1 - h * 0.24),
                      (x1 - w * 0.16, y1 - h * 0.24)]
        for i, (px, py) in enumerate(satellites):
            draw.line([cx, cy, px, py], fill=accent2, width=6)
            draw.ellipse([px - 34, py - 34, px + 34, py + 34],
                         fill=accent2 if i % 2 else accent)
        radius = min(w, h) * 0.17
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius],
                     fill=card, outline=accent, width=6)
        keyword = (scene.keywords[0] if scene.keywords else "idea").title()
        kw_font = _font(max(18, int(radius * 0.42)), bold=True)
        while (draw.textlength(keyword, font=kw_font) > radius * 1.8
               and kw_font.size > 13):
            kw_font = _font(kw_font.size - 2, bold=True)
        draw.text((cx - draw.textlength(keyword, font=kw_font) / 2,
                   cy - kw_font.size * 0.62), keyword, font=kw_font,
                  fill=ink)


def _draw_callout(draw, box, number: int, text: str, state: str,
                  palette, font_size: int) -> None:
    """state: pending (pale) | revealed | active (highlighted)."""
    _t, _b, _ink, accent, accent2, _h, _hi, card = palette
    x0, y0, x1, y1 = box
    if state == "pending":
        fill, text_fill, outline, width = (240, 244, 242), (148, 163, 156), \
            (203, 213, 225), 2
    elif state == "active":
        fill, text_fill, outline, width = card, (20, 35, 30), accent2, 5
    else:
        fill, text_fill, outline, width = card, (20, 35, 30), \
            (185, 214, 200), 2
    draw.rounded_rectangle(box, radius=16, fill=fill, outline=outline,
                           width=width)
    badge_r = 17
    badge_cx, badge_cy = x0 + 30, y0 + 30
    draw.ellipse([badge_cx - badge_r, badge_cy - badge_r,
                  badge_cx + badge_r, badge_cy + badge_r],
                 fill=accent if state != "pending" else (180, 190, 184))
    badge_font = _font(19, bold=True)
    label = str(number)
    draw.text((badge_cx - draw.textlength(label, font=badge_font) / 2,
               badge_cy - 12), label, font=badge_font, fill=(255, 255, 255))
    font = _font(font_size, bold=True,
                 devanagari=_has_devanagari(text))
    _draw_text_block(draw, (x0 + 58, y0 + 14), text, font, text_fill,
                     x1 - x0 - 72, max_lines=3)


def render_frame(storyboard: Storyboard, segment: Segment,
                 size: tuple[int, int], burned_captions: bool = True,
                 progress: float = 0.0):
    """Render one video frame (PIL Image) for a timeline segment."""
    from PIL import ImageDraw

    width, height = size
    vertical = height > width
    palette = _palette(storyboard.style)
    top, bottom, ink, accent, accent2, header, header_ink, card = palette
    image = _gradient(width, height, top, bottom)
    draw = ImageDraw.Draw(image)
    scale = width / 1280 if not vertical else width / 720

    def fs(base: int) -> int:
        return max(13, round(base * (scale if not vertical else 1.0)))

    if segment.kind in ("intro", "end"):
        title = storyboard.title if segment.kind == "intro" else "The End"
        subtitle = (
            f"{len(storyboard.scenes)} cartoon scenes · "
            f"{storyboard.language} · {storyboard.style}"
            if segment.kind == "intro" else
            (storyboard.scenes[-1].narration if storyboard.scenes else ""))
        draw.rectangle([0, 0, width, height], fill=header)
        # decorative sun/star circles
        draw.ellipse([width * 0.80, height * 0.08, width * 0.80 + 110,
                      height * 0.08 + 110], fill=accent2)
        draw.ellipse([width * 0.06, height * 0.72, width * 0.06 + 80,
                      height * 0.72 + 80], fill=accent)
        title_font = _font(fs(58 if not vertical else 46), bold=True,
                           devanagari=_has_devanagari(title))
        y = height * 0.34
        y = _draw_text_block(
            draw, (width * 0.10, y), title, title_font, header_ink,
            width * 0.80, max_lines=3, align="center")
        sub_font = _font(fs(27 if not vertical else 24),
                         devanagari=_has_devanagari(subtitle))
        _draw_text_block(draw, (width * 0.12, y + 26), subtitle, sub_font,
                         (230, 244, 239), width * 0.76, max_lines=4,
                         align="center")
        return image

    scene = storyboard.scenes[segment.scene_index]
    header_h = round(height * (0.115 if not vertical else 0.085))
    draw.rectangle([0, 0, width, header_h], fill=header)
    count_text = f"Scene {scene.number} / {len(storyboard.scenes)}"
    count_font = _font(fs(24), bold=True)
    count_w = draw.textlength(count_text, font=count_font) + 34
    draw.rounded_rectangle([22, header_h / 2 - 24, 22 + count_w,
                            header_h / 2 + 24], radius=24,
                           fill=tuple(min(255, c + 28) for c in header))
    draw.text((22 + 17, header_h / 2 - 15), count_text, font=count_font,
              fill=header_ink)
    title_font = _font(fs(36 if not vertical else 32), bold=True,
                       devanagari=_has_devanagari(scene.title))
    title_text = scene.title
    while (draw.textlength(title_text, font=title_font)
           > width - count_w - 90 and len(title_text) > 8):
        title_text = title_text[:-2].rstrip() + "…"
    draw.text((42 + count_w, header_h / 2 - title_font.size * 0.62),
              title_text, font=title_font, fill=header_ink)

    caption_h = round(height * (0.145 if not vertical else 0.105)) \
        if burned_captions else 0
    footer_h = round(height * 0.052)
    main_top = header_h + round(height * 0.018)
    main_bottom = height - caption_h - footer_h - round(height * 0.014)
    callouts = scene.callouts or derive_callouts(
        scene.narration, scene.keywords, scene.title)

    def callout_state(i: int) -> str:
        if i == segment.active_callout:
            return "active"
        return "revealed" if i < segment.revealed_callouts else "pending"

    if not vertical:
        side_w = width * 0.235
        gap = width * 0.016
        left_x, right_x = gap, width - gap - side_w
        centre_box = (left_x + side_w + gap, main_top,
                      right_x - gap, main_bottom - round(height * 0.075))
        _draw_central_visual(draw, centre_box, scene, palette)
        # on-screen text chip under the visual
        chip = scene.on_screen_text or scene.title
        chip_font = _font(fs(25), bold=True,
                          devanagari=_has_devanagari(chip))
        chip_w = min(centre_box[2] - centre_box[0],
                     draw.textlength(chip, font=chip_font) + 44)
        chip_x = (centre_box[0] + centre_box[2] - chip_w) / 2
        chip_y = main_bottom - round(height * 0.062)
        draw.rounded_rectangle([chip_x, chip_y, chip_x + chip_w,
                                chip_y + round(height * 0.055)],
                               radius=12, fill=header)
        draw.text((chip_x + (chip_w - draw.textlength(
            chip, font=chip_font)) / 2, chip_y + 7), chip,
            font=chip_font, fill=header_ink)
        split = (len(callouts) + 1) // 2
        columns = [(left_x, callouts[:split], 0),
                   (right_x, callouts[split:], split)]
        for col_x, items, offset in columns:
            if not items:
                continue
            slot_h = (main_bottom - main_top) / max(split, 1)
            box_h = min(slot_h - 14, height * 0.21)
            start_y = main_top + (main_bottom - main_top
                                  - box_h * len(items)
                                  - 14 * (len(items) - 1)) / 2
            for j, text in enumerate(items):
                y = start_y + j * (box_h + 14)
                _draw_callout(draw, (col_x, y, col_x + side_w, y + box_h),
                              offset + j + 1, text,
                              callout_state(offset + j), palette, fs(25))
    else:
        visual_box = (width * 0.06, main_top, width * 0.94,
                      main_top + height * 0.30)
        _draw_central_visual(draw, visual_box, scene, palette)
        chip = scene.on_screen_text or scene.title
        chip_font = _font(27, bold=True, devanagari=_has_devanagari(chip))
        chip_w = min(width * 0.88, draw.textlength(chip, font=chip_font) + 44)
        chip_x = (width - chip_w) / 2
        chip_y = visual_box[3] + 12
        draw.rounded_rectangle([chip_x, chip_y, chip_x + chip_w, chip_y + 48],
                               radius=12, fill=header)
        draw.text((chip_x + (chip_w - draw.textlength(
            chip, font=chip_font)) / 2, chip_y + 8), chip,
            font=chip_font, fill=header_ink)
        list_top = chip_y + 66
        slot_h = (main_bottom - list_top) / max(1, len(callouts))
        for i, text in enumerate(callouts):
            y = list_top + i * slot_h
            _draw_callout(draw, (width * 0.055, y + 5, width * 0.945,
                                 y + slot_h - 9), i + 1, text,
                          callout_state(i), palette, 27)

    if burned_captions and segment.sentence:
        cap_top = height - footer_h - caption_h
        draw.rounded_rectangle(
            [width * 0.03, cap_top, width * 0.97,
             height - footer_h - round(height * 0.010)],
            radius=16, fill=(10, 14, 20))
        cap_font = _font(fs(29 if not vertical else 27), bold=True,
                         devanagari=_has_devanagari(segment.sentence))
        lines = _wrap(draw, segment.sentence, cap_font, width * 0.88, 3)
        text_h = len(lines) * cap_font.size * 1.25
        y = cap_top + (caption_h - round(height * 0.010) - text_h) / 2
        for line in lines:
            draw.text(((width - draw.textlength(line, font=cap_font)) / 2, y),
                      line, font=cap_font, fill=(255, 255, 255))
            y += cap_font.size * 1.25

    footer_font = _font(fs(20), devanagari=False)
    source_text = f"Source: {scene.citation}" if scene.citation else ""
    footer_y = height - footer_h + max(2, (footer_h - 28) // 2)
    draw.text((26, footer_y), source_text, font=footer_font, fill=ink)
    style_text = f"Style: {storyboard.style}"
    style_w = draw.textlength(style_text, font=footer_font)
    if 26 + draw.textlength(source_text, font=footer_font) + 24 \
            + style_w < width - 26:
        draw.text((width - 26 - style_w, footer_y), style_text,
                  font=footer_font, fill=ink)
    # overall progress bar along the very bottom
    draw.rectangle([0, height - 7, width, height], fill=(203, 213, 225))
    draw.rectangle([0, height - 7, width * max(0.0, min(1.0, progress)),
                    height], fill=accent)
    return image


# --------------------------------------------------------------------------
# Full render
# --------------------------------------------------------------------------

@dataclass
class VideoResult:
    mp4_bytes: bytes
    srt: str
    vtt: str
    duration_seconds: float
    width: int
    height: int
    voice_status: str          # "edge" | "google" | "mixed" | "silent"
    notice: str
    cache_key: str
    file_name: str = "cartoon-explainer.mp4"
    segments: list = field(default_factory=list)

    @property
    def size_mb(self) -> float:
        return len(self.mp4_bytes) / (1024 * 1024)


def _validate_for_video(storyboard: Storyboard) -> None:
    if not storyboard.scenes:
        raise ValueError("Generate a storyboard first, then create the MP4.")
    if len(storyboard.scenes) > MAX_SCENES:
        raise ValueError(
            f"MP4 export supports up to {MAX_SCENES} scenes "
            f"(this storyboard has {len(storyboard.scenes)}). "
            "Delete a few scenes or use a shorter length.")
    words = storyboard.total_words
    if words > MAX_NARRATION_WORDS:
        raise ValueError(
            f"Narration is {words} words — MP4 export is capped at "
            f"{MAX_NARRATION_WORDS} words (about 7 minutes) so the free "
            "host can render it. Shorten scenes or pick ~3 minutes.")


def render_video(storyboard: Storyboard, gender: str = "Female",
                 fmt: str = "16:9 landscape (YouTube)",
                 burned_captions: bool = True,
                 tts_func=None, progress=None,
                 use_cache: bool = True) -> VideoResult:
    """Render the storyboard to MP4 bytes + subtitles.

    ``tts_func(text, language, gender, out_path, providers) -> provider``
    is injectable for tests. ``progress(fraction, message)`` is called
    during voice synthesis and encoding.
    """
    _validate_for_video(storyboard)
    size = FORMATS.get(fmt) or FORMATS["16:9 landscape (YouTube)"]
    cache_key = video_cache_key(storyboard, gender, fmt, burned_captions)
    cache_dir = Path(tempfile.gettempdir()) / "ai-pdf-assistant-video"
    cache_mp4 = cache_dir / f"{cache_key}.mp4"
    cache_meta = cache_dir / f"{cache_key}.json"
    if use_cache and cache_mp4.exists() and cache_meta.exists():
        try:
            meta = json.loads(cache_meta.read_text(encoding="utf-8"))
            return VideoResult(
                mp4_bytes=cache_mp4.read_bytes(), srt=meta["srt"],
                vtt=meta["vtt"], duration_seconds=meta["duration"],
                width=size[0], height=size[1],
                voice_status=meta["voice_status"], notice=meta["notice"],
                cache_key=cache_key)
        except (OSError, KeyError, json.JSONDecodeError):
            pass  # corrupt cache -> re-render

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError(
            "ffmpeg is not available on this host, so MP4 export cannot "
            "run here. The animated player above still works.")

    def report(fraction: float, message: str) -> None:
        if progress:
            progress(max(0.0, min(1.0, fraction)), message)

    sentences_per_scene = [
        split_narration_sentences(scene.narration) or [""]
        for scene in storyboard.scenes]
    total_sentences = sum(len(s) for s in sentences_per_scene)
    providers = ["edge", "google"]
    providers_used: set[str] = set()
    voice_errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="cartoon-video-") as tmp:
        work = Path(tmp)
        # 1) Voice per sentence (cached inside this render by text hash)
        audio_files: list[list[Path | None]] = []
        durations: list[list[float]] = []
        done = 0
        for scene, sentences in zip(storyboard.scenes, sentences_per_scene):
            scene_audio, scene_durations = [], []
            for sentence in sentences:
                done += 1
                report(0.05 + 0.45 * done / max(1, total_sentences),
                       f"Recording voice… sentence {done}/{total_sentences}")
                estimated = max(1.2, estimate_seconds(sentence) * 0.9)
                audio_path = work / f"voice-{done:03d}.mp3"
                provider = None
                if sentence.strip():
                    try:
                        if tts_func is not None:
                            provider = tts_func(
                                sentence, storyboard.language, gender,
                                audio_path, providers)
                        else:
                            provider = synthesize_sentence(
                                sentence, storyboard.language, gender,
                                audio_path, providers)
                    except Exception as exc:
                        voice_errors.append(str(exc)[:160])
                if provider and audio_path.exists() \
                        and audio_path.stat().st_size > 500:
                    actual = probe_duration(ffmpeg, audio_path)
                    providers_used.add(provider)
                    scene_audio.append(audio_path)
                    scene_durations.append(
                        max(0.8, actual) if actual else estimated)
                else:
                    scene_audio.append(None)
                    scene_durations.append(estimated)
            audio_files.append(scene_audio)
            durations.append(scene_durations)

        segments = build_timeline(storyboard, durations)
        total_duration = segments[-1].end
        srt, vtt = build_subtitles(segments)

        # 2) Frames (one still per segment)
        report(0.55, "Drawing cartoon frames…")
        frame_files: list[Path] = []
        for i, segment in enumerate(segments):
            frame = render_frame(
                storyboard, segment, size,
                burned_captions=burned_captions,
                progress=segment.start / max(1.0, total_duration))
            frame_path = work / f"frame-{i:03d}.png"
            frame.save(frame_path, optimize=True)
            frame_files.append(frame_path)

        # 3) Audio track: per-segment wav padded/trimmed to duration
        report(0.65, "Mixing narration audio…")
        segment_wavs: list[Path] = []
        scene_sentence_index: dict[int, int] = {}
        for i, segment in enumerate(segments):
            wav_path = work / f"audio-{i:03d}.wav"
            source = None
            if segment.kind == "scene":
                index = scene_sentence_index.get(segment.scene_index, 0)
                scene_sentence_index[segment.scene_index] = index + 1
                source = audio_files[segment.scene_index][index]
            if source is not None:
                _run_ffmpeg(ffmpeg, [
                    "-i", str(source),
                    "-af", "aresample=44100,apad",
                    "-t", f"{segment.duration:.3f}",
                    "-ac", "1", "-ar", "44100", str(wav_path)])
            else:
                _run_ffmpeg(ffmpeg, [
                    "-f", "lavfi", "-i",
                    "anullsrc=channel_layout=mono:sample_rate=44100",
                    "-t", f"{segment.duration:.3f}", str(wav_path)])
            segment_wavs.append(wav_path)

        audio_list = work / "audio-list.txt"
        audio_list.write_text(
            "\n".join(f"file '{p.name}'" for p in segment_wavs),
            encoding="utf-8")
        full_audio = work / "narration.wav"
        _run_ffmpeg(ffmpeg, ["-f", "concat", "-safe", "0",
                             "-i", str(audio_list),
                             "-c:a", "pcm_s16le", str(full_audio)])

        # 4) Encode MP4 from segment stills + narration
        report(0.78, "Encoding MP4…")
        frame_list = work / "frames-list.txt"
        lines = []
        for frame_path, segment in zip(frame_files, segments):
            lines.append(f"file '{frame_path.name}'")
            lines.append(f"duration {segment.duration:.3f}")
        lines.append(f"file '{frame_files[-1].name}'")  # concat quirk
        frame_list.write_text("\n".join(lines), encoding="utf-8")
        output = work / "cartoon-explainer.mp4"
        _run_ffmpeg(ffmpeg, [
            "-f", "concat", "-safe", "0", "-i", str(frame_list),
            "-i", str(full_audio),
            "-vf", f"fps={FPS},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "1",
            "-t", f"{total_duration:.3f}",
            "-movflags", "+faststart", str(output)], timeout=900)
        mp4_bytes = output.read_bytes()
        report(1.0, "MP4 ready.")

    if not providers_used:
        voice_status = "silent"
        notice = ("Voice services could not be reached, so this MP4 has "
                  "captions and a silent audio track — no narration. "
                  "Try Create MP4 again in a few minutes for voice.")
    elif providers_used == {"edge"}:
        voice_status = "edge"
        notice = "Narration recorded with a free Edge neural voice."
    elif providers_used == {"google"}:
        voice_status = "google"
        notice = ("Narration recorded with the free Google voice "
                  "(Edge voice was unreachable from this host).")
    else:
        voice_status = "mixed"
        notice = "Narration recorded with free voices (Edge + Google)."
    if voice_errors and providers_used:
        notice += " A few sentences fell back to silence."
    hindi_text = any(_has_devanagari(s.narration + s.title)
                     for s in storyboard.scenes)
    if hindi_text and not devanagari_font_available():
        notice += (" Note: this host has no Devanagari font, so Hindi "
                   "text inside the video frames may not display — the "
                   "voice and SRT/VTT subtitles are still correct.")

    result = VideoResult(
        mp4_bytes=mp4_bytes, srt=srt, vtt=vtt,
        duration_seconds=round(total_duration, 2),
        width=size[0], height=size[1], voice_status=voice_status,
        notice=notice, cache_key=cache_key, segments=segments)
    if use_cache:
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_mp4.write_bytes(mp4_bytes)
            cache_meta.write_text(json.dumps({
                "srt": srt, "vtt": vtt, "duration": result.duration_seconds,
                "voice_status": voice_status, "notice": notice}),
                encoding="utf-8")
        except OSError:
            pass
    return result
