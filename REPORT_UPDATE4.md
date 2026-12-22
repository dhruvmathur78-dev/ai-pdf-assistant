# Update 4 Report — Animated Cartoon Player

**Status: LOCAL ONLY.** GitHub `main` and the live app
(https://ai-pdf-assistant-dhruv.streamlit.app/) still show Update 3.
Nothing pushed, nothing deployed, no API key added (key at last, as
Dhruv decided). Waiting for Dhruv's check and OK.

## What was built

- **Callout points per scene:** every scene now has 3–5 short labelled
  callouts, shortened from the scene's own narration sentences (no
  invented facts). They show as a numbered list on the scene cards,
  are editable in the scene edit form (one per line), and are included
  in the Markdown/JSON storyboard downloads. The AI-provider JSON
  schema now requests callouts too, with validation and automatic
  derivation as fallback. Storyboards saved before Update 4 (without
  callouts) still load — callouts are derived on load.
- **▶️ Watch cartoon animated player** above the scene cards, rebuilt
  from the current storyboard on every run, so edits and regeneration
  show in the player immediately. Guidance text appears before a
  storyboard exists.
- **Player features:**
  - 16:9 responsive stage (stacks cleanly on mobile), style themes
    for Cartoon Classroom / Hand-drawn Whiteboard / Motion Explainer
    (plus Whiteboard/Storybook aliases).
  - Per scene: title bar with scene number/total and scene time,
    central animated visual built from our own SVG/CSS by visual type
    (title card, cartoon teacher with speech bubble, flow arrows,
    diagram nodes, comparison panels, timeline, summary checklist),
    large scene icon, keyword chips, on-screen caption chip.
  - Numbered callout boxes on both sides revealing one by one, timed
    to the narration sentences, with the active callout highlighted.
  - Captions bar showing the current narration sentence, with
    Captions On/Off toggle.
  - Controls: Play/Pause, Previous, Next, Restart, seek bar with
    elapsed/total time, scene progress bar, 1x/1.5x/2x speed, scene
    jump dropdown, fullscreen (hidden automatically if the browser
    does not support it), keyboard Space/←/→, auto-advance between
    scenes, and an end screen with recap + Watch again.
  - Source citation footer (file + pages) always visible.
  - Gentle draw-on/fade/slide/pop animation, disabled under
    `prefers-reduced-motion`.
- **Playable preview:** `ai-pdf-assistant-update4-player-preview.html`
  (actual player code + sample storyboard, labelled preview) and
  `ai-pdf-assistant-update4-preview.png` (rendered layout preview of
  sample Scene 3, labelled, not a live screenshot).

## What was used / how

- New `pdf_assistant/player.py` generates one self-contained
  HTML/CSS/JS document — no external CDN, fonts, or images (the only
  URL in the file is the SVG namespace identifier, which is never
  fetched). Embedded in Streamlit via `st.iframe` with a
  `components.html` fallback for older hosts; also works standalone.
- Timing: each scene's estimated seconds are split across its
  narration sentences proportionally to word count (sums exactly to
  the scene duration); callout reveals align to sentence starts.
- Safety: storyboard text is embedded only as JSON with `<` escaped
  (`\u003c`), and the JS renders all PDF/storyboard text with
  `textContent`, so document text cannot inject markup or script.
  Covered by an XSS-payload test.
- No DistilBook assets/text; original free design in the spirit of
  the callout preview Dhruv saw (central diagram, numbered callouts,
  caption, source).
- All Update 1–3 behaviour preserved (Q&A, summary, chat, samples,
  storyboard edit/move/delete/download).

## Files

- New: `pdf_assistant/player.py`, `tests/test_update4.py`,
  `REPORT_UPDATE4.md`
- Changed: `app.py` (player embed, callouts on cards + edit form,
  updated copy), `pdf_assistant/storyboard.py` (callouts derivation/
  validation/edit/export/LLM schema), `pdf_assistant/__init__.py`,
  `README.md`

## Tests — exact results

- `pytest tests/ -q` → **40 passed** (30 previous + 10 new)
- Compile check (`compileall app.py pdf_assistant tests`) → OK
- AppTest end-to-end: Try sample PDFs → Generate storyboard → 8
  scenes with callouts, "▶️ Watch cartoon" present, callout edit +
  Save reflected in storyboard state, no exceptions
- Player JS extracted and checked with `node --check` → syntax OK;
  preview HTML has no external references
- Headless app run: `/healthz` 200, then stopped
- Secret scan → no key patterns

## Limits (honest)

- No voice or MP4 yet — Update 5 (voice narration, subtitles, MP4
  16:9/9:16). Player timing is estimated from narration length until
  voice sync arrives.
- Central visuals are our own SVG/icon templates, not AI-generated
  artwork per scene (that is the expensive part of DistilBook).
- Callout labels are shortened source phrases in free no-key mode;
  with the Groq key at last, the AI script can write smoother
  callouts. They are editable either way.
- Full Hindi/Hinglish narration rewriting still needs the key at last.

## Next choice

OK → push Update 4 to GitHub → deploy to live Streamlit → verify the
live player with sample PDFs → start Update 5 (voice + MP4).
