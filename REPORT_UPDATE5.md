# Update 5 — Voice + MP4 download (local only)

**Status:** built and tested locally. GitHub and the live app
(https://ai-pdf-assistant-dhruv.streamlit.app/) still show Update 4.
Nothing pushed, nothing deployed, no API key or card used. The Groq
key stays for last, as Dhruv decided.

## What was built

### A) Instant voice in the player (browser, free, no key)
- **🔊 Voice: On/Off** toggle in the Watch cartoon player.
- Uses the device/browser `speechSynthesis` voice, speaking the
  narration **sentence by sentence** in step with callout reveals and
  captions. Language follows the storyboard: English/Hinglish →
  Indian English (`en-IN`), Hindi → `hi-IN`, and any Devanagari
  sentence automatically uses the Hindi voice.
- Pause pauses the voice, Play resumes it; Previous/Next/seek/
  restart cancel and re-speak the new sentence; speed (1x/1.5x/2x)
  sets the speech rate; the end screen stops the voice.
- If the device has no matching voice, the player says so and uses
  the default voice; if speech is unsupported, it points to the MP4
  download. Voice quality/availability depends on the user's device.

### B) Downloadable narrated MP4 (server-side, free, no key)
- New **🎙️ Voice + MP4 download** section under the player: narration
  voice (Female/Male, labelled per language), format
  (**16:9 landscape 1280×720** or **9:16 vertical 720×1280**),
  captions-inside-video toggle, **🎬 Create MP4** with progress,
  in-app `st.video` preview, and **MP4 + SRT + VTT** download
  buttons with duration/size shown. Editing the storyboard or
  changing settings invalidates the old render (hash check) and asks
  for a re-render instead of silently serving a stale video.
- **Voice tech:** Microsoft Edge neural voices via `edge-tts` first
  (English/Hinglish: `en-IN-NeerjaNeural` / `en-IN-PrabhatNeural`;
  Hindi: `hi-IN-SwaraNeural` / `hi-IN-MadhurNeural`; Devanagari
  sentences always use the Hindi voice). If Edge is unreachable, a
  small built-in client for Google Translate's free TTS endpoint
  (`en-IN` / `hi`, chunked + retried) takes over — a failed provider
  is dropped for the remaining sentences so it cannot add a timeout
  to every sentence. If both fail, the MP4 is still produced with
  burned-in captions and a **silent audio track**, and the app says
  so plainly. Voice success is never faked.
- **Frames:** Pillow renders one still per narration sentence
  matching the player design — title bar (scene count + title),
  central cartoon visual (own shapes per visual type), numbered
  callouts revealed progressively with the active one highlighted in
  orange, burned-in caption bar, source citation footer, progress
  bar — plus intro title and end cards. Segment durations come from
  the **actual TTS audio** (probed with ffmpeg), so captions,
  callouts, and subtitles stay in sync with the voice.
- **Encoding:** H.264/AAC MP4 at 10 fps (segment stills, fast on the
  free host), `+faststart`, via the ffmpeg binary bundled with
  `imageio-ffmpeg` (Streamlit Cloud has no system ffmpeg/apt), with
  a system-ffmpeg fallback. SRT/VTT subtitles use the same sentence
  timings.
- **Caps (honest, in-app):** max 14 scenes and 1000 narration words
  (~7 minutes) per render; renders are cached by
  storyboard+voice+format+captions hash.
- **Fonts:** no binary font is committed (the GitHub push route is
  text-only), so frames use the first host font found (Noto Sans /
  DejaVu / Liberation; Noto Sans Devanagari for Hindi text) and
  Pillow's built-in scalable default otherwise. If the host has no
  Devanagari font, Hindi text inside video frames may not display —
  the result notice says so; voice and SRT/VTT remain correct.

## Proof — actual sample MP4 rendered locally

Full sample storyboard (8 scenes, both sample PDFs), Female voice,
16:9, burned captions:

- File: `ai-pdf-assistant-update5-sample.mp4` — **2 min 46 sec,
  3.5 MB**, H.264 1280×720 @10fps + AAC audio (ffprobe-verified).
- Narration is real and non-silent: mean volume **−19.6 dB**, max
  −1.4 dB (ffmpeg volumedetect). Voice provider used locally was
  **Google** — Edge TTS could not connect from this sandbox (its
  proxy breaks the TLS handshake; the fallback worked exactly as
  designed). Edge is still tried first on the live host and will be
  confirmed in the live MP4 test after deploy.
- Subtitles: 20 cues, first at 00:00:02,000, last ends 00:02:43,360,
  matching the sentence audio durations.
- Render took **~37 seconds** locally (voice + frames + encode).
  Streamlit Cloud free CPU will be slower — expect roughly 1–3
  minutes for a ~3-minute cartoon; the UI shows progress.
- Frames extracted at 1s/45s/120s/164s and visually checked:
  readable contrast, callout reveal states correct (active orange,
  pending pale), captions and source footer visible, no overflow.
  The preview PNG is an actual extracted MP4 frame with a label
  banner (not a live screenshot).

## Files

- New: `pdf_assistant/video.py`, `tests/test_update5.py`,
  `REPORT_UPDATE5.md`
- Changed: `app.py` (Voice + MP4 section, copy updates),
  `pdf_assistant/player.py` (browser voice), `pdf_assistant/__init__.py`,
  `README.md`, `requirements.txt`
- New dependencies (pip, Python 3.12 compatible, no card/key):
  `Pillow>=10.3,<14`, `edge-tts>=7,<8`, `imageio-ffmpeg>=0.5,<0.7`
  (imageio-ffmpeg wheel is ~25 MB because it bundles the ffmpeg
  binary — needed since Streamlit Cloud has no system ffmpeg).
  The Google fallback needs no extra package (stdlib `urllib`).

## Tests — exact results

- `pytest tests/ -q` → **52 passed** (40 previous + 12 new: voice
  mapping, timeline/callout reveals, estimated-duration sums,
  SRT/VTT timing, frame sizes both formats, cache-key invalidation,
  mocked-voice MP4 render, vertical render, TTS-failure silent
  fallback, caps, player voice JS + XSS safety, sample coverage)
- Player JS extracted and `node --check` → syntax OK
- AppTest end-to-end: sample PDFs → Generate storyboard → Watch
  cartoon + Voice + MP4 controls (voice/format selectors, Create MP4
  button) present, no exceptions (heavy render mocked in unit tests)
- Compile check OK; headless app `/healthz` 200; secret scan clean

## Limits

- Edge voice is **untested from this sandbox** (proxy TLS issue);
  Google fallback voice is verified end-to-end. Live test after
  deploy will confirm which provider Streamlit Cloud reaches.
- Browser voice quality/voices vary by device; MP4 voice is the
  consistent one.
- Player timing is still estimated; MP4 timing is exact (real audio).
- Central visuals are own shape/icon templates, not AI artwork.
- Full Hindi/Hinglish narration rewriting still needs the Groq key
  at last; Hindi/Hinglish *voice* already works for the narration
  text that exists.
- Free-host render time and the 14-scene/1000-word caps above.

## Next step

Dhruv checks the sample MP4 + this report → OK → push Update 5 to
GitHub → deploy live → live MP4 test (sample PDFs → Create MP4 →
play/download) → Update 6 company-ready polish, then Groq key last.
