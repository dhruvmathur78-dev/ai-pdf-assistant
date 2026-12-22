"""Animated cartoon player (Update 4).

Builds a self-contained HTML/CSS/JS player from an editable storyboard:
16:9 stage, own SVG/CSS central visual per scene (no external CDN,
fonts, or images), numbered callout boxes revealing one by one in time
with the narration sentences, captions bar, source citation footer,
and play/pause/previous/next/restart/speed/seek/scene-jump controls.

Timing is estimated from narration length (words per sentence share
the scene's estimated seconds). Update 5 adds instant browser voice
(speechSynthesis, sentence-synced); MP4 export lives in video.py. Central visuals are original SVG/icon templates, not AI
artwork, and no DistilBook assets or text are used.

Safety: storyboard text is embedded only as JSON with ``</`` escaped,
and the JS builds every user-text node with ``textContent`` — PDF text
can never inject markup or script into the player.
"""

from __future__ import annotations

import html
import json
import re

from .storyboard import Scene, Storyboard, derive_callouts

# Style name -> theme. Keys match storyboard.STYLES, plus friendly
# aliases so older/alternate labels still map to a palette.
THEMES = {
    "Cartoon Classroom": {"class_name": "theme-classroom",
                          "label": "Cartoon Classroom"},
    "Hand-drawn Whiteboard": {"class_name": "theme-whiteboard",
                              "label": "Hand-drawn Whiteboard"},
    "Motion Explainer": {"class_name": "theme-motion",
                         "label": "Motion Explainer"},
    "Whiteboard": {"class_name": "theme-whiteboard", "label": "Whiteboard"},
    "Storybook": {"class_name": "theme-storybook", "label": "Storybook"},
}
DEFAULT_THEME = THEMES["Cartoon Classroom"]


def theme_for_style(style: str) -> dict:
    return THEMES.get((style or "").strip(), DEFAULT_THEME)


def split_narration_sentences(narration: str) -> list[str]:
    text = re.sub(r"\s+", " ", (narration or "")).strip()
    if not text:
        return []
    parts = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text)
             if s.strip()]
    return parts or [text]


def sentence_schedule(scene: Scene) -> list[dict]:
    """Split scene seconds across sentences, proportional to words.

    Durations sum exactly to ``scene.estimated_seconds`` (last segment
    absorbs rounding), so captions stay in step with the scene timer.
    """
    sentences = split_narration_sentences(scene.narration)
    total = float(max(1, scene.estimated_seconds))
    if not sentences:
        return [{"text": "", "start": 0.0, "duration": total, "end": total}]
    weights = [max(1, len(s.split())) for s in sentences]
    weight_sum = sum(weights)
    schedule: list[dict] = []
    start = 0.0
    for i, (sentence, weight) in enumerate(zip(sentences, weights)):
        if i == len(sentences) - 1:
            duration = total - start
        else:
            duration = total * weight / weight_sum
        schedule.append({
            "text": sentence,
            "start": round(start, 3),
            "duration": round(duration, 3),
            "end": round(start + duration, 3),
        })
        start += duration
    return schedule


def callout_schedule(scene: Scene) -> list[dict]:
    """When each callout reveals, aligned to narration sentences."""
    callouts = scene.callouts or derive_callouts(
        scene.narration, scene.keywords, scene.title)
    total = float(max(1, scene.estimated_seconds))
    if not callouts:
        return []
    segments = sentence_schedule(scene)
    starts: list[float] = []
    if len(segments) >= len(callouts):
        for i in range(len(callouts)):
            seg_index = int(i * len(segments) / len(callouts))
            starts.append(float(segments[seg_index]["start"]))
    else:
        starts = [total * i / len(callouts) for i in range(len(callouts))]
    starts[0] = 0.0
    schedule = []
    for i, (text, start) in enumerate(zip(callouts, starts)):
        end = starts[i + 1] if i + 1 < len(starts) else total
        schedule.append({
            "text": text,
            "start": round(start, 3),
            "duration": round(max(0.0, end - start), 3),
            "end": round(end, 3),
        })
    return schedule


def player_data(storyboard: Storyboard) -> dict:
    """JSON-safe player payload built from the current storyboard."""
    theme = theme_for_style(storyboard.style)
    scenes = []
    for scene in storyboard.scenes:
        scenes.append({
            "number": scene.number,
            "title": scene.title,
            "narration": scene.narration,
            "visual_description": scene.visual_description,
            "on_screen_text": scene.on_screen_text,
            "visual_type": scene.visual_type,
            "icon": scene.icon,
            "keywords": list(scene.keywords),
            "citation": scene.citation,
            "source_file": scene.source_file,
            "source_pages": list(scene.source_pages),
            "estimated_seconds": scene.estimated_seconds,
            "sentences": sentence_schedule(scene),
            "callouts": callout_schedule(scene),
        })
    return {
        "title": storyboard.title,
        "language": storyboard.language,
        "audience": storyboard.audience,
        "style": storyboard.style,
        "theme_class": theme["class_name"],
        "theme_label": theme["label"],
        "total_seconds": storyboard.total_seconds,
        "scenes": scenes,
    }


def _safe_json(data: dict) -> str:
    """JSON for embedding in a <script> tag without breaking out of it."""
    return (json.dumps(data, ensure_ascii=False)
            .replace("<", "\\u003c")
            .replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029"))


def build_player_html(storyboard: Storyboard,
                      preview_label: str | None = None) -> str:
    """Return the complete standalone player HTML document.

    Works embedded in Streamlit via ``components.html`` and as a
    standalone file Dhruv can open and play. No external references.
    """
    data = player_data(storyboard)
    banner = ""
    if preview_label:
        banner = (f'<div class="preview-banner">'
                  f'{html.escape(preview_label)}</div>')
    return (_PLAYER_TEMPLATE
            .replace("__PREVIEW_BANNER__", banner)
            .replace("__PLAYER_DATA_JSON__", _safe_json(data)))


_PLAYER_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI PDF Assistant — Cartoon Player</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, "Segoe UI",
         Roboto, sans-serif; background: #f4f7f5; color: #14231e; }
  .preview-banner { background: #fff3cd; color: #5c4300; font-weight: 700;
    padding: 10px 14px; text-align: center; font-size: 15px; }
  .player { max-width: 980px; margin: 0 auto; padding: 12px; outline: none; }
  .player:fullscreen { background: #f4f7f5; overflow: auto; }

  /* ---- themes (style palettes) ---- */
  .theme-classroom { --stage-a:#e8f6ff; --stage-b:#fff3d6; --ink:#14231e;
    --accent:#0b6e4f; --accent2:#f59e0b; --card:#ffffff;
    --header:#0b3d2e; --header-ink:#ffffff; }
  .theme-whiteboard { --stage-a:#ffffff; --stage-b:#fdfdf4; --ink:#1f2937;
    --accent:#2563eb; --accent2:#dc2626; --card:#ffffff;
    --header:#1f2937; --header-ink:#ffffff; }
  .theme-motion { --stage-a:#1e3a5f; --stage-b:#0f2748; --ink:#f8fafc;
    --accent:#38bdf8; --accent2:#fbbf24; --card:#ffffff;
    --header:#0b1f38; --header-ink:#ffffff; }
  .theme-storybook { --stage-a:#fdf2e3; --stage-b:#fde8ef; --ink:#3b2a20;
    --accent:#b45309; --accent2:#be185d; --card:#fffaf2;
    --header:#5b3427; --header-ink:#ffffff; }

  .stage { position: relative; aspect-ratio: 16 / 9; min-height: 430px;
    border-radius: 18px; overflow: hidden; color: var(--ink);
    background: linear-gradient(160deg, var(--stage-a), var(--stage-b));
    border: 2px solid rgba(0,0,0,.14); display: flex;
    flex-direction: column; box-shadow: 0 8px 28px rgba(0,0,0,.16); }
  .theme-whiteboard .stage {
    background-image:
      linear-gradient(rgba(37,99,235,.07) 1px, transparent 1px),
      linear-gradient(90deg, rgba(37,99,235,.07) 1px, transparent 1px),
      linear-gradient(160deg, var(--stage-a), var(--stage-b));
    background-size: 28px 28px, 28px 28px, 100% 100%; }
  .stage-header { background: var(--header); color: var(--header-ink);
    display: flex; align-items: center; gap: 12px;
    padding: 10px 16px; }
  .stage-header .scene-count { font-weight: 800; white-space: nowrap;
    background: rgba(255,255,255,.16); border-radius: 999px;
    padding: 3px 12px; }
  .stage-header .scene-title { font-size: clamp(18px, 3.2vw, 27px);
    font-weight: 800; line-height: 1.15; flex: 1; min-width: 0;
    overflow-wrap: anywhere; }
  .stage-header .scene-time { font-weight: 700; white-space: nowrap;
    opacity: .92; }
  .main { flex: 1; display: grid; gap: 12px; padding: 14px 16px 8px;
    grid-template-columns: 1fr 1.55fr 1fr; align-items: stretch;
    min-height: 0; }
  .callouts { display: flex; flex-direction: column; gap: 10px;
    justify-content: center; min-width: 0; }
  .callout { background: var(--card); color: #14231e; border-radius: 14px;
    border: 2px solid rgba(0,0,0,.12); padding: 10px 12px;
    display: flex; gap: 9px; align-items: flex-start;
    font-size: clamp(13px, 1.9vw, 17px); font-weight: 650;
    line-height: 1.3; overflow-wrap: anywhere;
    opacity: .16; transform: scale(.96);
    transition: opacity .45s ease, transform .45s ease,
                border-color .3s ease, box-shadow .3s ease; }
  .callout .num { flex: 0 0 auto; width: 26px; height: 26px;
    border-radius: 50%; background: var(--accent); color: #fff;
    display: flex; align-items: center; justify-content: center;
    font-weight: 800; font-size: 14px; }
  .callout.revealed { opacity: 1; transform: scale(1); }
  .callout.active { border-color: var(--accent2);
    box-shadow: 0 0 0 3px rgba(245,158,11,.35);
    transform: scale(1.03); }
  .visual-wrap { display: flex; flex-direction: column; align-items: center;
    justify-content: center; gap: 6px; min-width: 0; }
  .visual { width: 100%; max-width: 430px; animation: fadeUp .55s ease; }
  .visual svg { width: 100%; height: auto; display: block; }
  .visual-caption { background: var(--header); color: var(--header-ink);
    font-weight: 800; border-radius: 10px; padding: 5px 14px;
    font-size: clamp(14px, 2.2vw, 19px); text-align: center;
    overflow-wrap: anywhere; }
  .keywords { display: flex; flex-wrap: wrap; gap: 6px;
    justify-content: center; }
  .keyword { background: rgba(255,255,255,.75); color: #14231e;
    border: 1.5px solid rgba(0,0,0,.14); border-radius: 999px;
    padding: 2px 10px; font-size: 13px; font-weight: 700; }
  .theme-motion .keyword { background: rgba(255,255,255,.16);
    color: #f8fafc; border-color: rgba(255,255,255,.35); }
  .caption-bar { margin: 6px 16px 0; background: rgba(10,14,20,.92);
    color: #ffffff; border-radius: 12px; padding: 10px 16px;
    font-size: clamp(15px, 2.4vw, 20px); line-height: 1.4;
    text-align: center; min-height: 52px; display: flex;
    align-items: center; justify-content: center; }
  .caption-bar.hidden { display: none; }
  .source-footer { padding: 7px 16px 12px; font-size: 13.5px;
    font-weight: 650; opacity: .9; display: flex; gap: 10px;
    justify-content: space-between; flex-wrap: wrap; }
  .end-overlay { position: absolute; inset: 0; display: none;
    background: rgba(8,30,24,.93); color: #ffffff; z-index: 5;
    flex-direction: column; align-items: center; justify-content: center;
    gap: 14px; padding: 28px; text-align: center; }
  .end-overlay.show { display: flex; }
  .end-overlay h2 { margin: 0; font-size: clamp(24px, 4vw, 36px); }
  .end-overlay p { margin: 0; max-width: 640px; line-height: 1.55;
    font-size: clamp(15px, 2.4vw, 19px); }

  .controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
    margin-top: 12px; }
  .controls button, .controls select { font: inherit; font-weight: 750;
    border-radius: 10px; border: 2px solid #0b6e4f; background: #ffffff;
    color: #0b3d2e; padding: 8px 14px; cursor: pointer; }
  .controls button.primary { background: #0b6e4f; color: #ffffff;
    min-width: 118px; }
  .controls button:disabled { opacity: .45; cursor: default; }
  .controls button:focus-visible, .controls select:focus-visible,
  .seek:focus-visible { outline: 3px solid #f59e0b; outline-offset: 2px; }
  .seek-row { display: flex; align-items: center; gap: 12px;
    margin-top: 10px; font-weight: 700; }
  .seek { flex: 1; accent-color: #0b6e4f; height: 28px; }
  .scene-progress { height: 7px; background: rgba(0,0,0,.14);
    border-radius: 999px; overflow: hidden; margin-top: 4px; }
  .scene-progress > div { height: 100%; width: 0%;
    background: var(--accent2, #f59e0b); transition: width .15s linear; }
  .empty-note { padding: 40px 24px; text-align: center; font-size: 18px;
    font-weight: 700; }
  .voice-note { margin-top: 8px; font-size: 14px; font-weight: 650;
    color: #3d5548; min-height: 20px; }

  @keyframes fadeUp { from { opacity: 0; transform: translateY(14px); }
                      to { opacity: 1; transform: none; } }
  @keyframes floaty { 0%,100% { transform: translateY(0); }
                      50% { transform: translateY(-7px); } }
  @keyframes dashmove { to { stroke-dashoffset: -28; } }
  @keyframes drawline { from { stroke-dashoffset: 120; }
                        to { stroke-dashoffset: 0; } }
  @keyframes popin { 0% { transform: scale(.6); opacity: 0; }
                     70% { transform: scale(1.12); }
                     100% { transform: scale(1); opacity: 1; } }
  .floaty { animation: floaty 3.2s ease-in-out infinite;
    transform-origin: center; transform-box: fill-box; }
  .dash { stroke-dasharray: 7 7; animation: dashmove 1.1s linear infinite; }
  .draw { stroke-dasharray: 120; animation: drawline 1.6s ease forwards; }
  .pop { animation: popin .6s ease both; transform-origin: center;
    transform-box: fill-box; }
  @media (prefers-reduced-motion: reduce) {
    .visual, .floaty, .dash, .draw, .pop { animation: none !important; }
    .callout, .scene-progress > div { transition: none !important; }
  }
  @media (max-width: 680px) {
    .stage { aspect-ratio: auto; min-height: 0; }
    .main { grid-template-columns: 1fr; padding: 12px 12px 4px; }
    .visual-wrap { order: -1; }
    .callouts { flex-direction: row; flex-wrap: wrap; }
    .callout { flex: 1 1 44%; }
    .caption-bar { margin: 6px 12px 0; }
    .controls button, .controls select { padding: 8px 10px; }
  }
</style>
</head>
<body>
__PREVIEW_BANNER__
<div class="player" id="player" tabindex="0"
     aria-label="Animated cartoon player. Space plays or pauses, arrow keys change scene.">
  <div class="stage" id="stage">
    <div class="stage-header">
      <span class="scene-count" id="sceneCount">Scene –</span>
      <span class="scene-title" id="sceneTitle">Cartoon player</span>
      <span class="scene-time" id="sceneTime"></span>
    </div>
    <div class="main" id="main"></div>
    <div class="caption-bar" id="captionBar"></div>
    <div class="source-footer">
      <span id="sourceText"></span><span id="styleText"></span>
    </div>
    <div class="end-overlay" id="endOverlay">
      <h2>🎉 The End</h2>
      <p id="recapText"></p>
      <button type="button" class="primary" id="replayBtn"
        style="font:inherit;font-weight:800;border-radius:10px;border:none;
               background:#f59e0b;color:#1c1200;padding:11px 22px;
               cursor:pointer;">↻ Watch again</button>
    </div>
  </div>
  <div class="scene-progress" aria-hidden="true"><div id="sceneBar"></div></div>
  <div class="seek-row">
    <span id="timeNow">0:00</span>
    <input class="seek" id="seek" type="range" min="0" max="1000" value="0"
           aria-label="Seek through the cartoon">
    <span id="timeTotal">0:00</span>
  </div>
  <div class="controls">
    <button type="button" class="primary" id="playBtn">▶️ Play</button>
    <button type="button" id="prevBtn">⏮ Previous</button>
    <button type="button" id="nextBtn">Next ⏭</button>
    <button type="button" id="restartBtn">↻ Restart</button>
    <select id="speedSel" aria-label="Playback speed">
      <option value="1" selected>1x speed</option>
      <option value="1.5">1.5x speed</option>
      <option value="2">2x speed</option>
    </select>
    <button type="button" id="captionBtn" aria-pressed="true">Captions: On</button>
    <button type="button" id="voiceBtn" aria-pressed="false">🔊 Voice: Off</button>
    <select id="sceneSel" aria-label="Jump to scene"></select>
    <button type="button" id="fullBtn">⛶ Fullscreen</button>
  </div>
  <div class="voice-note" id="voiceNote" aria-live="polite"></div>
</div>
<script>
"use strict";
const DATA = __PLAYER_DATA_JSON__;
const $ = (id) => document.getElementById(id);
const playerEl = $("player"), stageEl = $("stage"), mainEl = $("main");
stageEl.classList.add(DATA.theme_class || "theme-classroom");
$("styleText").textContent = DATA.style ? ("Style: " + DATA.style) : "";

const scenes = DATA.scenes || [];
const totalSeconds = scenes.reduce((a, s) => a + s.estimated_seconds, 0);
let sceneIndex = 0, sceneElapsed = 0, playing = false, speed = 1;
let captionsOn = true, ended = false, lastTs = null, seeking = false;
let voiceOn = false, spokenKey = "", voiceDirty = false;

function fmt(sec) {
  sec = Math.max(0, Math.round(sec));
  return Math.floor(sec / 60) + ":" + String(sec % 60).padStart(2, "0");
}
function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}
const SVGNS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs) {
  const node = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
  return node;
}
function shape(tag, attrs, style) {
  const node = svgEl(tag, attrs);
  if (style) node.setAttribute("style", style);
  return node;
}
const ACCENT = "fill:var(--accent)", ACCENT2 = "fill:var(--accent2)",
      CARD = "fill:var(--card)", INK = "fill:var(--ink)";

/* ---- central SVG visual per visual_type (own templates) ---- */
function buildVisual(scene) {
  const wrap = el("div", "visual-wrap");
  const visual = el("div", "visual");
  const svg = svgEl("svg", {viewBox: "0 0 340 230", role: "img",
    "aria-label": scene.visual_description || scene.title});
  const type = scene.visual_type || "diagram";
  // sky sun + cloud + ground, shared cartoon backdrop
  const sun = shape("circle", {cx: 292, cy: 42, r: 24, class: "floaty"}, ACCENT2);
  svg.appendChild(sun);
  for (let i = 0; i < 8; i++) {
    const a = i * Math.PI / 4;
    svg.appendChild(shape("line", {
      x1: 292 + 30 * Math.cos(a), y1: 42 + 30 * Math.sin(a),
      x2: 292 + 39 * Math.cos(a), y2: 42 + 39 * Math.sin(a),
      stroke: "#f59e0b", "stroke-width": 4, "stroke-linecap": "round"}));
  }
  const cloud = shape("g", {class: "floaty"});
  cloud.appendChild(shape("ellipse", {cx: 70, cy: 46, rx: 42, ry: 20}, CARD));
  cloud.appendChild(shape("ellipse", {cx: 102, cy: 38, rx: 30, ry: 17}, CARD));
  svg.appendChild(cloud);
  svg.appendChild(shape("ellipse", {cx: 170, cy: 214, rx: 158, ry: 16},
                        ACCENT));

  if (type === "title") {
    svg.appendChild(shape("rect", {x: 62, y: 62, width: 216, height: 122,
      rx: 18, class: "pop"}, CARD));
    svg.appendChild(shape("rect", {x: 62, y: 62, width: 216, height: 122,
      rx: 18, fill: "none", stroke: "#f59e0b", "stroke-width": 5}));
    const star = shape("polygon", {class: "pop",
      points: "170,82 182,112 214,114 189,134 197,166 170,148 143,166 151,134 126,114 158,112"}, ACCENT2);
    svg.appendChild(star);
  } else if (type === "character") {
    // cartoon teacher with pointer + speech bubble
    svg.appendChild(shape("circle", {cx: 128, cy: 92, r: 30, class: "pop"},
                          "fill:#f2c49b"));
    svg.appendChild(shape("path", {d: "M98 88 Q128 48 158 88 Q128 70 98 88"},
                          "fill:#3b2a20"));
    svg.appendChild(shape("circle", {cx: 117, cy: 92, r: 3.5}, INK));
    svg.appendChild(shape("circle", {cx: 139, cy: 92, r: 3.5}, INK));
    svg.appendChild(shape("path", {d: "M116 106 Q128 114 140 106",
      fill: "none", stroke: "#3b2a20", "stroke-width": 3.5,
      "stroke-linecap": "round"}));
    svg.appendChild(shape("path", {d: "M96 196 L108 126 L148 126 L160 196 Z"},
                          ACCENT));
    svg.appendChild(shape("line", {x1: 148, y1: 138, x2: 206, y2: 104,
      stroke: "#8a5a2b", "stroke-width": 6, "stroke-linecap": "round",
      class: "draw"}));
    svg.appendChild(shape("rect", {x: 196, y: 56, width: 104, height: 56,
      rx: 16, class: "pop"}, CARD));
    svg.appendChild(shape("polygon", {points: "206,112 196,128 224,112"}, CARD));
    [222, 248, 274].forEach((cx) =>
      svg.appendChild(shape("circle", {cx, cy: 84, r: 6}, ACCENT)));
  } else if (type === "flow") {
    const xs = [62, 170, 278];
    xs.forEach((cx, i) => {
      svg.appendChild(shape("circle", {cx, cy: 128, r: 38, class: "pop"},
                            i === 1 ? ACCENT2 : ACCENT));
      const t = shape("text", {x: cx, y: 140, "text-anchor": "middle",
        "font-size": 30, "font-weight": 800, fill: "#ffffff"});
      t.textContent = String(i + 1);
      svg.appendChild(t);
      if (i < 2) {
        svg.appendChild(shape("path", {
          d: `M ${cx + 42} 128 L ${xs[i + 1] - 46} 128`,
          fill: "none", stroke: "#f59e0b", "stroke-width": 6,
          "stroke-linecap": "round", class: "dash"}));
        svg.appendChild(shape("polygon", {
          points: `${xs[i + 1] - 40},128 ${xs[i + 1] - 58},116 ${xs[i + 1] - 58},140`},
          ACCENT2));
      }
    });
  } else if (type === "comparison") {
    svg.appendChild(shape("rect", {x: 34, y: 70, width: 118, height: 118,
      rx: 16, class: "pop"}, ACCENT));
    svg.appendChild(shape("rect", {x: 188, y: 70, width: 118, height: 118,
      rx: 16, class: "pop"}, ACCENT2));
    svg.appendChild(shape("circle", {cx: 170, cy: 129, r: 27}, CARD));
    const vs = shape("text", {x: 170, y: 139, "text-anchor": "middle",
      "font-size": 22, "font-weight": 800}, INK);
    vs.textContent = "VS";
    svg.appendChild(vs);
    [93, 247].forEach((cx) => {
      svg.appendChild(shape("circle", {cx, cy: 112, r: 17}, CARD));
      svg.appendChild(shape("rect", {x: cx - 30, y: 144, width: 60,
        height: 10, rx: 5}, CARD));
      svg.appendChild(shape("rect", {x: cx - 22, y: 162, width: 44,
        height: 10, rx: 5}, CARD));
    });
  } else if (type === "timeline") {
    svg.appendChild(shape("line", {x1: 34, y1: 140, x2: 306, y2: 140,
      stroke: "#f59e0b", "stroke-width": 7, "stroke-linecap": "round",
      class: "dash"}));
    [58, 132, 206, 282].forEach((cx, i) => {
      svg.appendChild(shape("circle", {cx, cy: 140, r: 15, class: "pop"},
                            i % 2 ? ACCENT2 : ACCENT));
      svg.appendChild(shape("line", {x1: cx, y1: 140, x2: cx, y2: 96,
        stroke: "#64748b", "stroke-width": 4}));
      svg.appendChild(shape("polygon", {
        points: `${cx},80 ${cx + 34},90 ${cx},100`},
        i % 2 ? ACCENT : ACCENT2));
    });
  } else if (type === "summary") {
    svg.appendChild(shape("rect", {x: 74, y: 52, width: 192, height: 140,
      rx: 14, class: "pop"}, CARD));
    svg.appendChild(shape("rect", {x: 74, y: 52, width: 192, height: 140,
      rx: 14, fill: "none", stroke: "#0b6e4f", "stroke-width": 5}));
    [88, 122, 156].forEach((y) => {
      svg.appendChild(shape("path", {
        d: `M96 ${y} l10 10 l18 -20`, fill: "none", stroke: "#0b6e4f",
        "stroke-width": 6, "stroke-linecap": "round",
        "stroke-linejoin": "round", class: "draw"}));
      svg.appendChild(shape("rect", {x: 140, y: y - 6, width: 104,
        height: 11, rx: 5.5, fill: "#cbd5e1"}));
    });
  } else {  // diagram: centre node + satellites
    const cx = 170, cy = 128;
    [[70, 76], [270, 76], [70, 182], [270, 182]].forEach(([x, y], i) => {
      svg.appendChild(shape("line", {x1: cx, y1: cy, x2: x, y2: y,
        stroke: "#f59e0b", "stroke-width": 5, "stroke-linecap": "round",
        class: "dash"}));
      svg.appendChild(shape("circle", {cx: x, cy: y, r: 25, class: "pop"},
                            i % 2 ? ACCENT2 : ACCENT));
    });
    svg.appendChild(shape("circle", {cx, cy, r: 44, class: "pop"}, CARD));
    svg.appendChild(shape("circle", {cx, cy, r: 44, fill: "none",
      stroke: "#0b6e4f", "stroke-width": 5}));
  }
  // large scene icon over the visual centre (title/diagram/summary board
  // already carry their own centrepiece, so offset it there)
  const iconText = shape("text", {
    x: 170, y: type === "character" ? 66 : 142, "text-anchor": "middle",
    "font-size": type === "character" ? 34 : 44, class: "floaty"});
  if (type !== "title" && type !== "summary" && type !== "comparison") {
    iconText.textContent = scene.icon || "🎬";
    svg.appendChild(iconText);
  }
  visual.appendChild(svg);
  wrap.appendChild(visual);
  if (scene.on_screen_text) {
    wrap.appendChild(el("div", "visual-caption", scene.on_screen_text));
  }
  if (scene.keywords && scene.keywords.length) {
    const row = el("div", "keywords");
    scene.keywords.slice(0, 4).forEach((k) =>
      row.appendChild(el("span", "keyword", k)));
    wrap.appendChild(row);
  }
  return wrap;
}

function buildCallouts(scene) {
  const left = el("div", "callouts"), right = el("div", "callouts");
  const items = scene.callouts || [];
  const split = Math.ceil(items.length / 2);
  items.forEach((callout, i) => {
    const box = el("div", "callout");
    box.dataset.index = String(i);
    box.appendChild(el("span", "num", String(i + 1)));
    box.appendChild(el("span", "", callout.text));
    (i < split ? left : right).appendChild(box);
  });
  return [left, right];
}

function currentScene() { return scenes[sceneIndex]; }
function elapsedBefore(index) {
  return scenes.slice(0, index)
    .reduce((a, s) => a + s.estimated_seconds, 0);
}

function renderScene() {
  const scene = currentScene();
  if (!scene) return;
  $("sceneCount").textContent =
    "Scene " + scene.number + " / " + scenes.length;
  $("sceneTitle").textContent = (scene.icon ? scene.icon + " " : "")
    + scene.title;
  $("sourceText").textContent = scene.citation
    ? ("Source: " + scene.citation) : "";
  mainEl.textContent = "";
  const [left, right] = buildCallouts(scene);
  mainEl.appendChild(left);
  mainEl.appendChild(buildVisual(scene));
  mainEl.appendChild(right);
  $("sceneSel").value = String(sceneIndex);
  $("prevBtn").disabled = sceneIndex === 0;
  $("nextBtn").disabled = sceneIndex === scenes.length - 1;
  updateFrame();
}

function updateFrame() {
  const scene = currentScene();
  if (!scene) return;
  const t = Math.min(sceneElapsed, scene.estimated_seconds);
  $("sceneTime").textContent =
    fmt(t) + " / " + fmt(scene.estimated_seconds);
  // callout reveals + active highlight
  let active = -1;
  (scene.callouts || []).forEach((callout, i) => {
    if (t >= callout.start) active = i;
  });
  mainEl.querySelectorAll(".callout").forEach((box) => {
    const i = Number(box.dataset.index);
    box.classList.toggle("revealed", i <= active);
    box.classList.toggle("active", i === active && playing);
  });
  // caption = current narration sentence
  const seg = (scene.sentences || []).find((s) => t < s.end)
    || (scene.sentences || [])[scene.sentences.length - 1];
  $("captionBar").textContent = seg ? seg.text : "";
  $("captionBar").classList.toggle("hidden", !captionsOn);
  // progress
  const done = elapsedBefore(sceneIndex) + t;
  $("timeNow").textContent = fmt(done);
  $("timeTotal").textContent = fmt(totalSeconds);
  if (!seeking && totalSeconds > 0) {
    $("seek").value = String(Math.round(1000 * done / totalSeconds));
  }
  $("sceneBar").style.width =
    (100 * t / Math.max(1, scene.estimated_seconds)) + "%";
  speakCurrent(false);
}

function setPlaying(value) {
  playing = value;
  $("playBtn").textContent = playing ? "⏸ Pause" : "▶️ Play";
  if (voiceOn && voiceSupported) {
    if (!playing) {
      window.speechSynthesis.pause();
    } else if (window.speechSynthesis.paused
               && window.speechSynthesis.speaking) {
      window.speechSynthesis.resume();
    } else {
      voiceDirty = true;
    }
  }
  updateFrame();
}
function showEnd() {
  stopVoice();
  ended = true;
  setPlaying(false);
  const last = scenes[scenes.length - 1];
  $("recapText").textContent = last ? last.narration : "";
  $("endOverlay").classList.add("show");
  $("playBtn").textContent = "↻ Replay";
}
function goToScene(index, autoplay) {
  stopVoice();
  sceneIndex = Math.max(0, Math.min(index, scenes.length - 1));
  sceneElapsed = 0;
  ended = false;
  $("endOverlay").classList.remove("show");
  renderScene();
  if (autoplay) setPlaying(true);
}
function tick(ts) {
  if (lastTs === null) lastTs = ts;
  const dt = Math.min(0.25, (ts - lastTs) / 1000);
  lastTs = ts;
  if (playing && scenes.length && !ended) {
    sceneElapsed += dt * speed;
    const scene = currentScene();
    if (sceneElapsed >= scene.estimated_seconds) {
      if (sceneIndex < scenes.length - 1) {
        goToScene(sceneIndex + 1, true);
      } else {
        sceneElapsed = scene.estimated_seconds;
        updateFrame();
        showEnd();
      }
    } else {
      updateFrame();
    }
  }
  requestAnimationFrame(tick);
}


/* ---- instant browser voice (Update 5, free, no key) ---- */
const voiceSupported = "speechSynthesis" in window;
function sentenceLang(text) {
  if (/[\u0900-\u097f]/.test(text || "")) return "hi-IN";
  if (DATA.language === "Hindi") return "hi-IN";
  return "en-IN";  // English and Hinglish: Indian English voice
}
function pickVoice(lang) {
  if (!voiceSupported) return null;
  const voices = window.speechSynthesis.getVoices() || [];
  const prefix = lang.slice(0, 2).toLowerCase();
  const matching = voices.filter((v) =>
    (v.lang || "").toLowerCase().startsWith(prefix));
  if (!matching.length) return null;
  return matching.find((v) => (v.lang || "").toLowerCase() === lang.toLowerCase())
    || matching.find((v) => /india|hindi/i.test(v.name || ""))
    || matching[0];
}
function currentSentence() {
  const scene = currentScene();
  if (!scene) return null;
  const t = Math.min(sceneElapsed, scene.estimated_seconds);
  const index = Math.max(0, (scene.sentences || [])
    .findIndex((seg) => t < seg.end));
  const seg = (scene.sentences || [])[index]
    || (scene.sentences || [])[scene.sentences.length - 1];
  if (!seg) return null;
  return {key: sceneIndex + ":" + index, text: seg.text};
}
function speakCurrent(force) {
  if (!voiceOn || !voiceSupported || !playing || ended || seeking) return;
  const current = currentSentence();
  if (!current || !current.text) return;
  if (!force && !voiceDirty && current.key === spokenKey) return;
  voiceDirty = false;
  spokenKey = current.key;
  window.speechSynthesis.cancel();
  const lang = sentenceLang(current.text);
  const utterance = new SpeechSynthesisUtterance(current.text);
  utterance.lang = lang;
  const voice = pickVoice(lang);
  if (voice) {
    utterance.voice = voice;
    $("voiceNote").textContent = "";
  } else {
    $("voiceNote").textContent = "No " +
      (lang === "hi-IN" ? "Hindi" : "Indian English") +
      " voice on this device — using the default voice. " +
      "The MP4 download below always includes narration.";
  }
  utterance.rate = Math.max(0.5, Math.min(2, speed));
  utterance.pitch = DATA.audience === "Kids" ? 1.15 : 1.0;
  window.speechSynthesis.speak(utterance);
}
function stopVoice() {
  if (voiceSupported) window.speechSynthesis.cancel();
  spokenKey = "";
  voiceDirty = true;
}
if (voiceSupported && window.speechSynthesis.onvoiceschanged !== undefined) {
  window.speechSynthesis.onvoiceschanged = () => {
    if (voiceOn && playing) speakCurrent(true);
  };
}

/* ---- controls ---- */
$("playBtn").addEventListener("click", () => {
  if (!scenes.length) return;
  if (ended) { goToScene(0, true); return; }
  setPlaying(!playing);
});
$("prevBtn").addEventListener("click", () =>
  goToScene(sceneIndex - 1, playing));
$("nextBtn").addEventListener("click", () =>
  goToScene(sceneIndex + 1, playing));
$("restartBtn").addEventListener("click", () => goToScene(0, playing));
$("replayBtn").addEventListener("click", () => goToScene(0, true));
$("speedSel").addEventListener("change", (e) => {
  speed = parseFloat(e.target.value) || 1;
  if (voiceOn) { stopVoice(); updateFrame(); }
});
$("captionBtn").addEventListener("click", () => {
  captionsOn = !captionsOn;
  $("captionBtn").textContent = "Captions: " + (captionsOn ? "On" : "Off");
  $("captionBtn").setAttribute("aria-pressed", String(captionsOn));
  updateFrame();
});
$("voiceBtn").addEventListener("click", () => {
  if (!voiceSupported) {
    $("voiceNote").textContent =
      "Voice is not supported in this browser. " +
      "Use the MP4 download below for narration.";
    return;
  }
  voiceOn = !voiceOn;
  $("voiceBtn").textContent = voiceOn ? "🔊 Voice: On" : "🔇 Voice: Off";
  $("voiceBtn").setAttribute("aria-pressed", String(voiceOn));
  if (voiceOn) {
    voiceDirty = true;
    if (!playing && scenes.length && !ended) setPlaying(true);
    else updateFrame();
    if (!playing) $("voiceNote").textContent =
      "Voice is on — press Play to hear the narration.";
  } else {
    stopVoice();
    $("voiceNote").textContent = "";
  }
});
$("sceneSel").addEventListener("change", (e) =>
  goToScene(Number(e.target.value), playing));
$("seek").addEventListener("input", (e) => {
  seeking = true;
  stopVoice();
  const target = totalSeconds * Number(e.target.value) / 1000;
  let acc = 0, index = 0;
  while (index < scenes.length - 1
         && acc + scenes[index].estimated_seconds <= target) {
    acc += scenes[index].estimated_seconds;
    index += 1;
  }
  const wasPlaying = playing;
  goToScene(index, false);
  sceneElapsed = Math.min(target - acc,
                          currentScene().estimated_seconds);
  ended = false;
  $("endOverlay").classList.remove("show");
  updateFrame();
  setPlaying(wasPlaying);
});
$("seek").addEventListener("change", () => { seeking = false; voiceDirty = true; updateFrame(); });
if (document.fullscreenEnabled && playerEl.requestFullscreen) {
  $("fullBtn").addEventListener("click", () => {
    if (document.fullscreenElement) {
      document.exitFullscreen();
    } else {
      playerEl.requestFullscreen().catch(() => {});
    }
  });
} else {
  $("fullBtn").style.display = "none";
}
playerEl.addEventListener("keydown", (e) => {
  if (e.target.tagName === "SELECT" || e.target.tagName === "INPUT") return;
  if (e.code === "Space") { e.preventDefault(); $("playBtn").click(); }
  if (e.code === "ArrowRight") goToScene(sceneIndex + 1, playing);
  if (e.code === "ArrowLeft") goToScene(sceneIndex - 1, playing);
});

/* ---- init ---- */
if (!scenes.length) {
  mainEl.appendChild(el("div", "empty-note",
    "Generate a cartoon storyboard first, then press Play here."));
  ["playBtn", "prevBtn", "nextBtn", "restartBtn", "seek"]
    .forEach((id) => { $(id).disabled = true; });
  $("captionBar").classList.add("hidden");
} else {
  const select = $("sceneSel");
  scenes.forEach((scene, i) => {
    const option = document.createElement("option");
    option.value = String(i);
    option.textContent = "Scene " + scene.number + ": " + scene.title;
    select.appendChild(option);
  });
  renderScene();
}
requestAnimationFrame(tick);
</script>
</body>
</html>
"""
