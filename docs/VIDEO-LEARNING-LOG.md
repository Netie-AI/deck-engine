# Video Studio learning log

What each harness round found while building and probing `vid_engine`. All example shops, characters
and sample data in every round are fictional and labelled `"Concept film, not affiliated"` and
`"Dramatised story with sample data"`.

## Round 1 (2026-12): HyperFrames + QC Gate Foundation

- Caught post-AAC inter-sample true-peak overshoot (`-0.1 dBTP` vs `-1.0 dBTP` ceiling) on 24s Kokoro +
  Mixkit mixes; fixed with a 4x-oversampled (`192 kHz`) brickwall limiter (`aresample=192000,alimiter=limit=0.75`)
  after two-pass `loudnorm`.
- Eliminated HyperFrames `timeline_track_too_dense` warnings (`0 errors, 0 warnings`) by chunking
  `captions_XX.html` to at most 3 `.clip` elements per sub-composition.
- Caught `iframe.srcdoc` masking `iframe.src` in the Web UI stage by inspecting `vid-studio-ui.png`.
- Verified 12 planted QC defect probes (secrets, emails, URLs, 2D QR codes, editor UI, vendor models,
  em/en dashes, non-verbatim copy, green-screen spill, over-budget size, and stand-in model repair).

## Round 2 (2026-12): Penang-Bar Director's Pipeline

Feedback from Jian Hong after Round 1: plain graphic cards with a logo end card fall short of the bar set
by *"A little piece of Penang"* (`40s`, real people and places footage, character continuity, music changing
with the story, expressive VO with subtitles, SFX, beat-snapped cuts, titles added in the edit, `< 15 MB`).

### Architectural & pipeline upgrades

1. **5-Stage Director Planner (`vid_engine/planner.py`):** Replaced card composition with `research ->
   tone rotation -> logline & 4-act 剧情 arc (hook, setup, layered_twist, payoff) -> character bible ->
   beat sheet & shot list`, saving editable `plan.json` and `director.md`. Four consecutive runs rotate
   automatically across `warm`, `apple-drop`, `funny-pro` and `heartwarming`.
2. **Stock Footage & Licence Hygiene (`vid_engine/footage.py`):** Inspecting Mixkit's JSON-LD metadata
   revealed that some gallery items carry `"copyrightNotice": "Mixkit Restricted License"` (non-commercial)
   alongside `"Free"` items. `footage.py` strictly filters `copyrightNotice == "Free"` on Mixkit Video
   (plus Pexels Video API when `PEXELS_API_KEY` is set, Wikimedia CC0, and local uploads), ranks per shot on
   query/actor/orientation/colour warmth, extracts Storybook stills, and writes per-clip credits to `edit.md`.
3. **Expressive Per-Character VO & Breath NaN Fix (`vid_engine/audio.py`):** Added blended warm narrator
   (`0.65 * bf_emma + 0.35 * af_heart`), distinct character voice (`@Lin` on `af_heart`), clause-level
   pace/pauses, condenser mic EQ, and pluggable commercial-OK open-weight adapters (`chatterbox` MIT,
   `orpheus` Apache-2.0, `parler` Apache-2.0, `http-local`). Caught a 1-sample float32 `NaN` in
   `np.sin(pi * t) ** 1.6` at `t = 1.0` (`sin(pi) = -8.7e-8` in float32) during the first 40s render and
   clamped `np.maximum(0.0, np.sin(pi * t))`.
4. **Beat Detection, Pace Curve & Multi-Cue Music (`vid_engine/tempo.py`, `audio.py`):** Added spectral-flux
   onset autocorrelation (`detect_beats`) to measure true BPM (`92.5 BPM` on `classical-piano`), snap cut
   boundaries to beats along the act pace curve (`setup` slow -> `layered_twist` faster -> `payoff` held),
   and crossfade/stinger between setup and payoff music cues, sidechain-ducked under VO.
5. **SFX Track, Storybook & Natural-Language Edits (`sfx.py`, `nl_edit.py`, `static/`):** Added Mixkit/CC0
   SFX (`room_tone`, `phone_buzz`, `ui_tap`, `whoosh`, `crowd`, `impact`) on a 6th timeline track, Storybook
   thumbnail cards with single-shot swap/reorder/regenerate, and conversational `film.json` patching.
6. **Round 2 QC Rules (`vid_engine/qc.py`):** Enforced `"Do more. Hire less."` slogan, `"Concept film, not
   affiliated"`, `"Dramatised story with sample data"`, strict `\bup\s+to\b` ban (with or without digits),
   `no_invented_clients`, and `no_social_logo_card` (forbidding logo/end cards at start or end of `4:5`/`9:16`
   social cuts).

### Proof renders (`Bunga Pagi Roasters`, Jalan Bunga, 8 live-action shots)

| Cut | Resolution | Duration | Size | Detected BPM | Music Cues | SFX Cues | QC Score |
|-----|-----------|----------|------|--------------|------------|----------|----------|
| `4:5` social | `1080x1350` | `40.19s` | `12.9 MB` | `92.5` | `2` (crossfade) | `8` | `100` (`0` fails, `0` warns) |
| `16:9` master | `1920x1080` | `40.19s` | `12.6 MB` | `92.5` | `2` (crossfade) | `8` | `100` (`0` fails, `0` warns) |
