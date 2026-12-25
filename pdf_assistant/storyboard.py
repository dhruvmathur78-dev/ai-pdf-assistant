"""Cartoon storyboard generation (Updates 3-4).

Turns the uploaded PDF(s) into an editable list of cartoon scenes — the
"brain" of the cartoon explainer. Update 4 adds 3-5 short callout
points per scene (revealed one by one by the animated player in
``player.py``); voice/MP4 export is Update 5. The user checks and
edits the script/storyboard first, like a narration script review step.

Two generation paths:

* **No-key extractive (default, free):** representative sentences are
  selected from across the *whole* document in document order (intro +
  concept scenes + recap). Narration is the document's own sentences,
  only selected/trimmed — facts are never invented, and every scene
  cites its source file + page(s). Hindi/Hinglish in this mode localizes
  the scene labels and intro/recap templates only; concept narration
  stays in the source language. Full Hindi/Hinglish rewriting needs an
  AI provider key (added last, in host secrets).
* **LLM-ready:** if a Groq/OpenAI key is configured later, the provider
  is asked for a strict-JSON storyboard in the chosen language /
  audience / style / length, grounded only in the provided sections.
  The JSON is extracted and validated; any failure falls back to the
  extractive storyboard with a clear notice.

No DistilBook assets or text are used; this is an original free version
of the same idea (upload -> editable script -> scenes).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Mapping

from .core import Chunk, split_sentences, tokenize
from .llm import Transport, chat_completion, select_provider

LANGUAGES = ["English", "Hindi", "Hinglish"]
AUDIENCES = ["Kids", "Student", "General"]
STYLES = ["Cartoon Classroom", "Hand-drawn Whiteboard", "Motion Explainer"]
# Target length (minutes) -> total scenes including intro + recap.
LENGTH_SCENES = {1: 5, 3: 8, 5: 12}
VISUAL_TYPES = [
    "title", "character", "diagram", "flow", "comparison", "timeline",
    "summary",
]
WORDS_PER_SECOND = 2.2  # ~132 spoken words per minute
MAX_LLM_CHUNKS = 24

# Localized labels/templates for no-key mode. Concept narration itself is
# never fake-translated; only these framing lines are localized.
_LABELS = {
    "English": {
        "intro_title": "Let's begin",
        "intro": "In this short cartoon, we will understand {topic} in "
                 "simple steps, using only what your PDF says.",
        "recap_title": "Quick recap",
        "recap": "So remember the main ideas: {keywords}. That is the "
                 "whole story in short — now you know the key points!",
        "scene": "Scene",
        "source_note": "Narration is taken from your PDF's own sentences.",
    },
    "Hindi": {
        "intro_title": "चलिए शुरू करते हैं",
        "intro": "इस छोटे कार्टून में हम {topic} को आसान कदमों में समझेंगे, "
                 "सिर्फ़ वही जो आपकी PDF में लिखा है।",
        "recap_title": "जल्दी से दोहराएँ",
        "recap": "तो मुख्य बातें याद रखिए: {keywords}। यही पूरी कहानी "
                 "संक्षेप में है — अब आपको मुख्य बिंदु पता हैं!",
        "scene": "दृश्य",
        "source_note": "कथन आपकी PDF के अपने वाक्यों से लिया गया है।",
    },
    "Hinglish": {
        "intro_title": "Chalo shuru karte hain",
        "intro": "Is chhote cartoon mein hum {topic} ko easy steps mein "
                 "samjhenge, sirf wahi jo aapki PDF mein likha hai.",
        "recap_title": "Quick recap",
        "recap": "Toh main points yaad rakho: {keywords}. Yahi poori "
                 "kahani short mein hai — ab aapko key points pata hain!",
        "scene": "Scene",
        "source_note": "Narration aapki PDF ke apne sentences se liya gaya hai.",
    },
}

_ICON_KEYWORDS = [
    (("photosynthesis", "chlorophyll", "plant", "leaf", "leaves"), "🌱"),
    (("water", "river", "ocean", "rain", "vapour", "vapor"), "💧"),
    (("sun", "sunlight", "solar"), "☀️"),
    (("cloud", "condensation"), "☁️"),
    (("oxygen", "air", "gas", "carbon"), "🫧"),
    (("energy", "power", "electric"), "⚡"),
    (("earth", "planet", "soil", "ground"), "🌍"),
    (("food", "glucose", "sugar", "crop"), "🍎"),
    (("cycle", "process", "journey"), "🔄"),
    (("money", "price", "cost"), "💰"),
    (("computer", "data", "software", "code"), "💻"),
    (("health", "body", "heart"), "❤️"),
]


@dataclass
class Scene:
    number: int
    title: str
    narration: str
    visual_description: str
    on_screen_text: str
    visual_type: str = "diagram"
    icon: str = "🎬"
    keywords: list[str] = field(default_factory=list)
    # 3-5 short labelled points the player reveals one by one (Update 4).
    callouts: list[str] = field(default_factory=list)
    source_file: str = ""
    source_pages: list[int] = field(default_factory=list)
    estimated_seconds: int = 8

    @property
    def citation(self) -> str:
        if not self.source_file:
            return ""
        pages = ", ".join(f"p. {p}" for p in self.source_pages) or "p. ?"
        source = self.source_file.replace("[", "(").replace("]", ")")
        return f"[{source}, {pages}]"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Storyboard:
    title: str
    language: str
    audience: str
    style: str
    target_minutes: int
    scenes: list[Scene]
    mode: str
    coverage: dict = field(default_factory=dict)
    notice: str | None = None

    @property
    def total_seconds(self) -> int:
        return sum(s.estimated_seconds for s in self.scenes)

    @property
    def total_words(self) -> int:
        return sum(len(s.narration.split()) for s in self.scenes)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["total_seconds"] = self.total_seconds
        data["total_words"] = self.total_words
        return data


def estimate_seconds(narration: str) -> int:
    words = len((narration or "").split())
    return max(4, round(words / WORDS_PER_SECOND))


def _renumber(storyboard: Storyboard) -> Storyboard:
    for i, scene in enumerate(storyboard.scenes, start=1):
        scene.number = i
        scene.estimated_seconds = estimate_seconds(scene.narration)
    return storyboard


_KEYWORD_STOP = {"called", "happens", "no", "matters", "also", "together",
                 "back", "small", "big", "main", "using", "used", "make",
                 "makes", "many", "much", "one", "two", "first"}


def _keywords(text: str, count: int = 4) -> list[str]:
    freq = Counter(w for w in tokenize(text) if w not in _KEYWORD_STOP)
    return [word for word, _ in freq.most_common(count)]


def _shorten_phrase(text: str, max_words: int = 8) -> str:
    """Shorten a source sentence/clause into a callout label.

    Only the document's own words are kept (first clause, trimmed) —
    callouts never invent facts.
    """
    cleaned = re.sub(r"\s+", " ", (text or "")).strip(" \t\"'“”")
    if not cleaned:
        return ""
    clauses = [c.strip() for c in re.split(r"[,;:—–]", cleaned) if c.strip()]
    clause = next((c for c in clauses if len(c.split()) >= 4),
                  clauses[0] if clauses else cleaned)
    words = clause.split()
    if len(words) > max_words:
        words = words[:max_words]
    while words and words[-1].lower().strip(".,") in {
            "and", "or", "the", "a", "an", "of", "to", "in", "with",
            "through", "into", "back"}:
        words.pop()
    phrase = " ".join(words).strip(" .,;:!?")
    return phrase[:1].upper() + phrase[1:] if phrase else ""


def derive_callouts(narration: str,
                    keywords: list[str] | None = None,
                    title: str = "") -> list[str]:
    """Derive 3-5 callout points from a scene's narration.

    One shortened label per narration sentence (evenly sampled when
    there are many), padded from clauses/keywords/title of the same
    scene when the narration is short. Backward compatible: scenes
    saved before Update 4 simply get callouts derived on load.
    """
    text = re.sub(r"\s+", " ", (narration or "")).strip()
    sentences = [s.strip() for s in
                 re.split(r"(?<=[.!?।])\s+", text) if len(s.strip()) > 8]
    if not sentences and text:
        sentences = [text]

    candidates: list[str] = []
    seen: set[str] = set()

    def add(phrase: str) -> None:
        key = phrase.lower()
        if phrase and len(phrase) >= 3 and key not in seen:
            seen.add(key)
            candidates.append(phrase[:80])

    for sentence in sentences:
        add(_shorten_phrase(sentence))
    if len(candidates) > 5:  # keep order, sample evenly across scene
        step = len(candidates) / 5
        candidates = [candidates[int(i * step)] for i in range(5)]
        seen = {c.lower() for c in candidates}
    if len(candidates) < 3:  # pad from the same narration's clauses
        for sentence in sentences:
            for clause in re.split(r"[,;:—–]", sentence):
                if len(clause.split()) >= 3:
                    add(_shorten_phrase(clause))
                if len(candidates) >= 3:
                    break
            if len(candidates) >= 3:
                break
    if len(candidates) < 3:
        for keyword in keywords or []:
            add(str(keyword).strip().title())
            if len(candidates) >= 3:
                break
    if len(candidates) < 3 and title:
        add(_shorten_phrase(title))
    if len(candidates) < 3 and text:  # last resort: narration chunks
        words = text.split()
        for i in range(0, len(words), 5):
            add(_shorten_phrase(" ".join(words[i:i + 5])))
            if len(candidates) >= 3:
                break
    return candidates[:5]


def _clean_callouts(raw, narration: str, keywords: list[str],
                    title: str) -> list[str]:
    """Validate callouts from JSON/editing; derive when missing."""
    if isinstance(raw, str):
        raw = raw.splitlines()
    cleaned: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            text = re.sub(r"\s+", " ", str(item)).strip()[:80]
            if text and text.lower() not in {c.lower() for c in cleaned}:
                cleaned.append(text)
    cleaned = cleaned[:5]
    if not cleaned:
        return derive_callouts(narration, keywords, title)
    return cleaned


def _icon_for(text: str, visual_type: str) -> str:
    lower = text.lower()
    for words, icon in _ICON_KEYWORDS:
        if any(w in lower for w in words):
            return icon
    return {"title": "🎬", "summary": "🏁", "character": "🧑‍🏫",
            "flow": "➡️", "comparison": "⚖️", "timeline": "🕐"}.get(
                visual_type, "💡")


def _visual_type(text: str, position: int) -> str:
    lower = text.lower()
    if any(w in lower for w in ("compared", "whereas", "difference",
                                 "versus", " vs ", "while ")):
        return "comparison"
    if any(w in lower for w in ("year", "century", "timeline", "history",
                                 "first,", "finally,")):
        return "timeline"
    if any(w in lower for w in ("process", "cycle", "then", "happens",
                                 "steps", "journey", "turns into",
                                 "changes back")):
        return "flow"
    # Alternate character/diagram so scenes do not all look the same.
    return "character" if position % 2 == 0 else "diagram"


def _visual_description(style: str, audience: str, visual_type: str,
                        keywords: list[str]) -> str:
    topic = ", ".join(keywords[:3]) or "the main idea"
    who = {
        "Kids": "a big friendly cartoon character",
        "Student": "a cartoon teacher character",
        "General": "a friendly cartoon presenter",
    }.get(audience, "a friendly cartoon presenter")
    look = {
        "Cartoon Classroom": "bright classroom colours, big simple shapes",
        "Hand-drawn Whiteboard": "hand-drawn whiteboard sketch, drawn stroke by stroke",
        "Motion Explainer": "clean motion-graphics shapes sliding in smoothly",
    }.get(style, "bright cartoon colours")
    action = {
        "title": f"{who} waves beside a big title card about {topic}",
        "character": f"{who} explains {topic} with a speech bubble",
        "diagram": f"a simple labelled diagram of {topic} builds up piece by piece",
        "flow": f"arrows move step by step through {topic} as each part lights up",
        "comparison": f"two sides of the screen compare {topic} point by point",
        "timeline": f"a timeline moves forward showing {topic} in order",
        "summary": f"{who} ticks off the key points about {topic} on a board",
    }.get(visual_type, f"a simple cartoon scene about {topic}")
    return f"{style}: {action} ({look})."


def _coverage(chunks: list[Chunk], scenes: list[Scene],
              total_pages: int | None) -> dict:
    files = sorted({c.source for c in chunks})
    covered = sorted({(s.source_file, p) for s in scenes
                      for p in s.source_pages if s.source_file})
    if total_pages is None:
        per_file_max: dict[str, int] = {}
        for c in chunks:
            per_file_max[c.source] = max(per_file_max.get(c.source, 0), c.page)
        total_pages = sum(per_file_max.values())
    return {
        "files": files,
        "pages_covered": [f"{f} p. {p}" for f, p in covered],
        "page_count_covered": len(covered),
        "total_pages": total_pages,
        "sections_total": len(chunks),
    }


def _topic_name(chunks: list[Chunk]) -> str:
    names = []
    for c in chunks:
        if c.source not in names:
            names.append(c.source)
    cleaned = [re.sub(r"[-_]+", " ", re.sub(r"\.pdf$", "", n, flags=re.I))
               .strip() for n in names]
    return " and ".join(cleaned[:2]) if cleaned else "your PDF"


def extractive_storyboard(
    chunks: list[Chunk],
    language: str = "English",
    audience: str = "Student",
    style: str = "Cartoon Classroom",
    target_minutes: int = 3,
    total_pages: int | None = None,
) -> Storyboard:
    """Build a storyboard from the document's own sentences (no key)."""
    if language not in LANGUAGES:
        language = "English"
    if audience not in AUDIENCES:
        audience = "Student"
    if style not in STYLES:
        style = "Cartoon Classroom"
    if target_minutes not in LENGTH_SCENES:
        target_minutes = 3
    labels = _LABELS[language]
    topic = _topic_name(chunks)
    title = f"Explain: {topic}" if language == "English" else \
        f"{labels['scene']}: {topic}"

    if not chunks:
        return Storyboard(
            title=title, language=language, audience=audience, style=style,
            target_minutes=target_minutes, scenes=[],
            mode="No-key extractive mode",
            coverage=_coverage(chunks, [], total_pages),
            notice="Upload a readable PDF first, then generate the storyboard.",
        )

    # All sentences in document order, each tied to its chunk (file+page).
    freq: Counter[str] = Counter()
    for chunk in chunks:
        freq.update(tokenize(chunk.text))
    ordered: list[tuple[int, str, Chunk]] = []
    for chunk in chunks:
        for sentence in split_sentences(chunk.text):
            if len(tokenize(sentence)) >= 5:
                ordered.append((len(ordered), sentence, chunk))
    if not ordered:  # very short text: use chunk text directly
        ordered = [(i, c.text[:400].strip(), c) for i, c in enumerate(chunks)]

    def score(sentence: str) -> float:
        terms = tokenize(sentence)
        if not terms:
            return 0.0
        return sum(freq[t] for t in set(terms)) / (len(terms) ** 0.5)

    target_scenes = LENGTH_SCENES[target_minutes]
    concept_target = max(1, target_scenes - 2)
    # Fewer concept scenes for tiny documents, gracefully.
    concept_count = min(concept_target, len(ordered))
    words_per_scene = max(
        24, round(target_minutes * 60 * WORDS_PER_SECOND / target_scenes))

    # Divide the document into equal ordered bins so scenes cover the
    # whole PDF (start to end, across files), not just top search hits.
    bins: list[list[tuple[int, str, Chunk]]] = []
    for b in range(concept_count):
        start = round(b * len(ordered) / concept_count)
        end = round((b + 1) * len(ordered) / concept_count)
        bins.append(ordered[start:max(end, start + 1)])

    scenes: list[Scene] = []
    first = chunks[0]
    intro_keywords = _keywords(" ".join(c.text for c in chunks[:3]), 3)
    scenes.append(Scene(
        number=1, title=labels["intro_title"],
        narration=labels["intro"].format(topic=topic),
        visual_description=_visual_description(
            style, audience, "title", intro_keywords),
        on_screen_text=topic[:60], visual_type="title", icon="🎬",
        keywords=intro_keywords,
        callouts=derive_callouts(
            labels["intro"].format(topic=topic), intro_keywords, topic),
        source_file=first.source,
        source_pages=[first.page],
    ))

    used_sentences: set[str] = set()
    all_keywords: list[str] = []
    for position, bin_items in enumerate(bins):
        ranked = sorted(bin_items, key=lambda item: score(item[1]),
                        reverse=True)
        picked: list[tuple[int, str, Chunk]] = []
        words = 0
        scene_source = ranked[0][2].source if ranked else None
        for item in ranked:
            key = item[1].lower()[:80]
            if key in used_sentences or item[2].source != scene_source:
                continue
            sentence_words = len(item[1].split())
            if picked and words + sentence_words > words_per_scene * 1.2:
                continue
            picked.append(item)
            used_sentences.add(key)
            words += sentence_words
            if words >= words_per_scene or len(picked) >= 4:
                break
        if not picked:
            continue
        picked.sort(key=lambda item: item[0])  # document order narration
        narration = " ".join(item[1] for item in picked)
        keywords = _keywords(narration, 4)
        all_keywords.extend(keywords[:2])
        visual_type = _visual_type(narration, position)
        scene_title = " ".join(w.title() for w in keywords[:3]) or \
            f"{labels['scene']} {len(scenes) + 1}"
        pages = sorted({item[2].page for item in picked})
        scenes.append(Scene(
            number=len(scenes) + 1, title=scene_title, narration=narration,
            visual_description=_visual_description(
                style, audience, visual_type, keywords),
            on_screen_text=scene_title[:60], visual_type=visual_type,
            icon=_icon_for(narration, visual_type), keywords=keywords,
            callouts=derive_callouts(narration, keywords, scene_title),
            source_file=picked[0][2].source, source_pages=pages,
        ))

    last = chunks[-1]
    recap_keywords = list(dict.fromkeys(all_keywords))[:5]
    scenes.append(Scene(
        number=len(scenes) + 1, title=labels["recap_title"],
        narration=labels["recap"].format(
            keywords=", ".join(recap_keywords) or topic),
        visual_description=_visual_description(
            style, audience, "summary", recap_keywords),
        on_screen_text=labels["recap_title"], visual_type="summary",
        icon="🏁", keywords=recap_keywords,
        callouts=derive_callouts(
            labels["recap"].format(
                keywords=", ".join(recap_keywords) or topic),
            recap_keywords, labels["recap_title"]),
        source_file=last.source,
        source_pages=[last.page],
    ))

    coverage = _coverage(chunks, scenes, total_pages)
    notices = [labels["source_note"]]
    if language != "English":
        notices.append(
            f"{language} labels/intro/recap are localized, but concept "
            "narration stays in the PDF's own language in free no-key "
            "mode — full Hindi/Hinglish rewriting activates when the "
            "Groq key is added at last in host secrets."
        )
    if coverage["total_pages"] > len(scenes) * 2 or len(chunks) > 40:
        notices.append(
            f"Condensed explanation: {len(scenes)} scenes cover "
            f"{coverage['page_count_covered']} of "
            f"{coverage['total_pages']} pages, sampled evenly across the "
            "whole document — not every line is included. Use a longer "
            "length or ask questions in chat for specific parts."
        )
    storyboard = Storyboard(
        title=title, language=language, audience=audience, style=style,
        target_minutes=target_minutes, scenes=scenes,
        mode="No-key extractive mode", coverage=coverage,
        notice=" ".join(notices),
    )
    return _renumber(storyboard)


# --------------------------------------------------------------------------
# Validation / edit helpers / export
# --------------------------------------------------------------------------

def validate_storyboard(data: dict) -> Storyboard:
    """Validate (and gently repair) a storyboard dict. Raises ValueError."""
    if not isinstance(data, dict):
        raise ValueError("Storyboard must be a JSON object.")
    raw_scenes = data.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError("Storyboard has no scenes.")
    if len(raw_scenes) > 30:
        raise ValueError(
            f"Storyboard has {len(raw_scenes)} scenes; the maximum is 30. "
            "Use a shorter length or delete some scenes.")
    scenes: list[Scene] = []
    for i, raw in enumerate(raw_scenes, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"Scene {i} is not an object.")
        narration = str(raw.get("narration") or "").strip()
        if not narration:
            raise ValueError(
                f"Scene {i} has no narration. Write the spoken script "
                "for this scene, or delete the scene.")
        if len(narration) > 4000:
            raise ValueError(
                f"Scene {i} narration is {len(narration)} characters; "
                "keep each scene under 4000 characters so voice and "
                "video stay in sync.")
        visual_type = str(raw.get("visual_type") or "diagram").strip()
        if visual_type not in VISUAL_TYPES:
            visual_type = "diagram"
        pages_raw = raw.get("source_pages") or []
        if isinstance(pages_raw, (int, str)):
            pages_raw = [pages_raw]
        pages = []
        for page in pages_raw:
            try:
                page = int(page)
            except (TypeError, ValueError):
                continue
            if 1 <= page <= 100000:
                pages.append(page)
        keywords = raw.get("keywords") or _keywords(narration, 4)
        if isinstance(keywords, str):
            keywords = [k.strip() for k in keywords.split(",") if k.strip()]
        keywords = [str(k).strip()[:40] for k in keywords if str(k).strip()][:6]
        scene_title = str(raw.get("title") or f"Scene {i}").strip()[:120]
        scenes.append(Scene(
            number=i,
            title=scene_title,
            narration=narration,
            visual_description=str(
                raw.get("visual_description") or
                "A simple cartoon scene for this point.").strip()[:600],
            on_screen_text=str(
                raw.get("on_screen_text") or raw.get("title") or ""
            ).strip()[:80],
            visual_type=visual_type,
            icon=str(raw.get("icon") or _icon_for(narration, visual_type))[:16],
            keywords=keywords,
            callouts=_clean_callouts(raw.get("callouts"), narration,
                                     keywords, scene_title),
            source_file=str(raw.get("source_file") or "").strip(),
            source_pages=sorted(set(pages))[:20],
        ))
    language = data.get("language") if data.get("language") in LANGUAGES \
        else "English"
    audience = data.get("audience") if data.get("audience") in AUDIENCES \
        else "Student"
    style = data.get("style") if data.get("style") in STYLES \
        else "Cartoon Classroom"
    try:
        target = int(data.get("target_minutes") or 3)
    except (TypeError, ValueError):
        target = 3
    if target not in LENGTH_SCENES:
        target = 3
    storyboard = Storyboard(
        title=str(data.get("title") or "Cartoon storyboard").strip(),
        language=language, audience=audience, style=style,
        target_minutes=target, scenes=scenes,
        mode=str(data.get("mode") or "Storyboard"),
        coverage=data.get("coverage") if isinstance(
            data.get("coverage"), dict) else {},
        notice=data.get("notice"),
    )
    return _renumber(storyboard)


def storyboard_from_dict(data: dict) -> Storyboard:
    return validate_storyboard(data)


def update_scene(storyboard: Storyboard, index: int, **fields) -> Storyboard:
    """Return an edited copy; only known scene fields can change."""
    data = storyboard.to_dict()
    if not 0 <= index < len(data["scenes"]):
        raise IndexError("Scene index out of range.")
    allowed = {"title", "narration", "visual_description",
               "on_screen_text", "visual_type", "icon", "callouts"}
    for key, value in fields.items():
        if key in allowed:
            data["scenes"][index][key] = value
    edited = validate_storyboard(data)
    edited.coverage = storyboard.coverage
    edited.notice = storyboard.notice
    edited.mode = storyboard.mode
    return edited


def delete_scene(storyboard: Storyboard, index: int) -> Storyboard:
    data = storyboard.to_dict()
    if not 0 <= index < len(data["scenes"]):
        raise IndexError("Scene index out of range.")
    if len(data["scenes"]) <= 1:
        raise ValueError("A storyboard needs at least one scene.")
    del data["scenes"][index]
    edited = validate_storyboard(data)
    edited.coverage = storyboard.coverage
    edited.notice = storyboard.notice
    edited.mode = storyboard.mode
    return edited


def move_scene(storyboard: Storyboard, index: int,
               direction: int) -> Storyboard:
    """Move a scene up (-1) or down (+1); no-op at the edges."""
    data = storyboard.to_dict()
    if direction == 0:
        return storyboard_from_dict(data)
    target = index + (1 if direction > 0 else -1)
    if not (0 <= index < len(data["scenes"])
            and 0 <= target < len(data["scenes"])):
        return storyboard_from_dict(data)
    data["scenes"][index], data["scenes"][target] = \
        data["scenes"][target], data["scenes"][index]
    edited = validate_storyboard(data)
    edited.coverage = storyboard.coverage
    edited.notice = storyboard.notice
    edited.mode = storyboard.mode
    return edited


def storyboard_to_markdown(storyboard: Storyboard) -> str:
    lines = [
        f"# 🎬 {storyboard.title}",
        "",
        f"- Language: {storyboard.language} · Audience: "
        f"{storyboard.audience} · Style: {storyboard.style}",
        f"- Target: ~{storyboard.target_minutes} min · Scenes: "
        f"{len(storyboard.scenes)} · Estimated duration: "
        f"{storyboard.total_seconds} seconds · Narration words: "
        f"{storyboard.total_words}",
        f"- Mode: {storyboard.mode}",
    ]
    coverage = storyboard.coverage or {}
    if coverage:
        lines.append(
            f"- Coverage: {coverage.get('page_count_covered', '?')} of "
            f"{coverage.get('total_pages', '?')} pages "
            f"({', '.join(coverage.get('files', []))})"
        )
    if storyboard.notice:
        lines.append(f"- Note: {storyboard.notice}")
    lines.append("")
    for scene in storyboard.scenes:
        lines.append(f"## {scene.icon} Scene {scene.number}: {scene.title}")
        lines.append("")
        lines.append(f"**Narration:** {scene.narration}")
        lines.append("")
        lines.append(f"**Visual ({scene.visual_type}):** "
                     f"{scene.visual_description}")
        lines.append("")
        lines.append(f"**On-screen text:** {scene.on_screen_text}")
        lines.append("")
        if scene.callouts:
            lines.append("**Callout points (revealed one by one):**")
            lines.append("")
            for number, callout in enumerate(scene.callouts, start=1):
                lines.append(f"{number}. {callout}")
            lines.append("")
        lines.append(f"**Source:** {scene.citation} · "
                     f"~{scene.estimated_seconds} seconds")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def storyboard_to_json(storyboard: Storyboard) -> str:
    return json.dumps(storyboard.to_dict(), indent=2, ensure_ascii=False)


# --------------------------------------------------------------------------
# LLM-ready generation (activates when a key is added at last)
# --------------------------------------------------------------------------

def _extract_json(text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                     flags=re.MULTILINE).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("No JSON object in provider response.")
        return json.loads(cleaned[start:end + 1])


def _sample_evenly(chunks: list[Chunk], cap: int) -> tuple[list[Chunk], bool]:
    if len(chunks) <= cap:
        return chunks, False
    step = len(chunks) / cap
    return [chunks[int(i * step)] for i in range(cap)], True


def generate_storyboard(
    chunks: list[Chunk],
    env: Mapping[str, str],
    language: str = "English",
    audience: str = "Student",
    style: str = "Cartoon Classroom",
    target_minutes: int = 3,
    total_pages: int | None = None,
    transport: Transport | None = None,
) -> Storyboard:
    """Storyboard via AI provider if configured, else extractive.

    Any provider/JSON failure falls back to the extractive storyboard
    with a notice — the user always gets editable scenes.
    """
    fallback = extractive_storyboard(
        chunks, language, audience, style, target_minutes, total_pages)
    provider = select_provider(env)
    if provider is None or not chunks:
        return fallback

    sampled, capped = _sample_evenly(chunks, MAX_LLM_CHUNKS)
    scene_count = LENGTH_SCENES.get(target_minutes, 8)
    context = "\n\n".join(f"{c.citation}\n{c.text}" for c in sampled)
    messages = [
        {"role": "system", "content": (
            "You create cartoon explainer storyboards from PDF sections. "
            "Use ONLY the provided context; never invent facts or pages. "
            "Reply with ONLY a JSON object, no markdown fences.")},
        {"role": "user", "content": (
            f"Create a storyboard in {language} for audience '{audience}', "
            f"style '{style}', about {target_minutes} minutes "
            f"({scene_count} scenes including intro and recap). "
            "Simple spoken narration, grounded only in the context. "
            "JSON shape: {\"title\": str, \"scenes\": [{\"title\": str, "
            "\"narration\": str, \"visual_description\": str, "
            "\"on_screen_text\": str, \"visual_type\": one of "
            f"{VISUAL_TYPES}, \"icon\": emoji, \"keywords\": [str], "
            "\"callouts\": [3-5 short labelled points from the narration, "
            "revealed one by one], "
            "\"source_file\": str, \"source_pages\": [int]}]}. "
            "source_file/source_pages must match the citations in the "
            f"context.\n\nContext:\n{context}")},
    ]
    # One automatic retry when the model returns malformed JSON or invalid
    # scenes (seen live 2026-12-25: first Hindi storyboard hit a JSON parse
    # error, manual regenerate worked). Provider HTTP errors are not
    # retried — they would just fail again and waste the user's time.
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            raw = chat_completion(provider, messages, transport=transport,
                                  timeout=60.0)
            data = _extract_json(raw)
            data.update({
                "language": language, "audience": audience, "style": style,
                "target_minutes": target_minutes,
                "mode": f"{provider.name} ({provider.model})",
            })
            storyboard = validate_storyboard(data)
            # Every scene must cite a real source from the document.
            valid_files = {c.source for c in chunks}
            if any(s.source_file not in valid_files or not s.source_pages
                   for s in storyboard.scenes):
                raise ValueError("Provider scenes missing valid citations.")
            storyboard.coverage = _coverage(chunks, storyboard.scenes,
                                            total_pages)
            if capped:
                storyboard.notice = (
                    f"Long document: the script uses {len(sampled)} evenly "
                    "spaced sections across the whole PDF — a condensed "
                    "explanation, not every line."
                )
            return storyboard
        except ValueError as exc:  # malformed JSON / invalid scenes
            last_error = exc
            if attempt == 0:
                messages = messages + [{"role": "user", "content": (
                    "Your previous reply was not valid JSON for the "
                    "required shape. Reply again with ONLY one valid JSON "
                    "object, no markdown fences, no commentary, and make "
                    "sure every string is properly quoted and escaped.")}]
                continue
        except Exception as exc:  # provider down -> extractive, no retry
            last_error = exc
            break
    reason = str(last_error)[:120] if last_error else "AI provider error."
    fallback.mode = "No-key extractive mode (fallback)"
    fallback.notice = (
        f"{provider.name} storyboard could not be used ({reason}) "
        "Showing scenes built directly from the document instead. "
        + (fallback.notice or "")
    ).strip()
    return fallback
