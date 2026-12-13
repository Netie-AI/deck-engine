# Video Studio learning log

What each harness round found while building and probing `vid_engine`. All example shops, characters
and sample data are fictional and labelled `"Concept film, not affiliated"` and
`"Dramatised story with sample data"`.

## Round 1 (2026-12): HyperFrames + QC Gate Foundation

- Caught post-AAC inter-sample true-peak overshoot (`-0.1 dBTP` vs `-1.0 dBTP`) on Kokoro + Mixkit mixes;
  fixed with a 4x-oversampled (`192 kHz`) brickwall limiter after two-pass `loudnorm`.
- Eliminated HyperFrames `timeline_track_too_dense` warnings (`0 errors, 0 warnings`) by chunking
  `captions_XX.html` to at most 3 `.clip` elements per sub-composition.
- Caught `iframe.srcdoc` masking `iframe.src` in the Web UI stage by inspecting `vid-studio-ui.png`.

## Round 2 (2026-12): Director Planner, Stock Footage, VO, Tempo, SFX & Storybook

- Added 5-stage `planner.py`, Pexels + `Mixkit Stock Video Free License` (`copyrightNotice == "Free"` only)
  footage matcher, blended/per-character Kokoro VO with breaths, low-band onset beat detection, multi-cue
  music crossfades, 6-cue Mixkit SFX library, Storybook shot cards, 6-track timeline, and NL chat edits.
- Caught a 1-sample float32 `NaN` in `np.sin(pi * t) ** 1.6` at `t = 1.0` and clamped `np.maximum(0.0, ...)`.

## Round 3 (2026-12): Casting Continuity, Planar-Tracked Device UI & Layered Twist

Review of the Round 2 *Bunga Pagi* proof against the Penang bar found three story-layer failures that the
Round 2 QC gate had let through:

1. **Character drift across shots (`character_consistency`).** Tagging all 8 shots `@Lin` without an actor
   casting lock picked a man's hairy forearms in `SH02` (`mk-41856`), a woman in a white jacket in `SH04`
   (`mk-42652`), and two other cafe women in `SH07` (`mk-41222`), plus hairy male arms in `mk-42137`.
   - **Engine fix:** Added `footage.cast_characters`, which groups character shots before clip selection,
     locks ONE `actor_id` / contributor series (`founder_woman_426`: `mk-42651` + `mk-42652`, identical woman
     in white linen jacket over black-and-white checkered top), aligns the character bible wardrobe, replaces
     `mk-42137` with arm-free macro box-sealing `mk-42131`, and stages cutaways with `character: ""` (macro
     objects, smartphone hands, back-view silhouette `mk-8717`).
   - **QC gate fix:** Added `qc.compute_character_embedding` & `compare_character_keyframes` (64-bin torso
     wardrobe colour histogram cosine + YCbCr skin/forearm texture & spread distance). Re-checking the broken
     Round 2 render under Round 3 QC immediately failed with 5 `character_consistency` + `product_shown` errors.
2. **Product never shown on a real device (`product_shown` & `device_screen_insert`).** Round 2 mentioned
   overnight sorting in VO without showing Netie on a physical device.
   - **Engine fix:** Added `device_screen_insert` with `compile.track_and_pin_screen_clip`: detects the 4
     dark-bezel-enclosed corners of a real moving MacBook Pro screen (`mk-308`), temporally smooths the 4
     corner tracks across the dolly, and projectively warps live animated Netie UI (`Netie - Bunga Pagi
     Roasters`, `30 Morning Bags Sorted`, `Sabah Dark Roast Low`, `30 Dispatch Dockets Ready - Approved by Lin`)
     onto the physical glass screen with preserved daylight reflection, plus a subtle mid-film `Netie` tag on
     `SH06` (never a standalone logo card at start or end of social cuts).
   - **QC gate fix:** Director-planned films now fail `product_shown` if no twist/product shot shows a device insert.
3. **Thin twist & missing Shot-1 visual clue.**
   - **Engine fix:** Shot 1 (`SH01`) now visibly opens on sealing the brown kraft parcels at `5:45 AM`; `SH02`
     sets the misjudgement and human stake (missing evenings and morning school walks with her young daughter);
     `SH03` keeps the captions-only smartphone chat strictly VO-silent; `SH04` reveals Layer 1 on the tracked
     Netie laptop screen; `SH05` recontextualises Shot 1's parcels (packed in 20 calm morning minutes); `SH06`
     shows `@Lin` (same actress & wardrobe) approving in one tap; `SH07` pays off the sunny palm-lined school
     walk; and `SH08` holds on sunlit coffee pouring with `"Do more. Hire less."`.
4. **Pure-Python WAV path for CI `test` container.** CI's fast `test` job runs without `ffmpeg` installed;
   `tempo.py` and `audio.py` now decode `.wav` files directly via stdlib `wave` + NumPy IIR filtering when
   `ffmpeg` is absent.

## Round 4 (2026-12): Voice-First Multi-Mode Rebuild, Lip-Sync, Pacing Corpus & Calm Ending

Direct review of Round 3 *Bunga Pagi* identified five deeper filmmaking issues: squeezed wall-to-wall sentences,
beat-snapping crushing `SH07` and stacking closing titles/captions, lack of real conversational turn-taking and
ambient breathing room, unsynced mouths vs voiceover, and over-reliance on coffee themes. Rebuilt the timing and
staging architecture as voice-first:

1. **20-film empirical pacing corpus (`vid_engine/docs/pacing-research.md`, `data/pacing_corpus.json`, `pacing.py`).**
   Measured 20 public short brand films, warm Asian festive dramas (Tokyo Gas, Thai Life, Petronas, MCYS SG,
   Gov.sg, Pantene Thailand, 7-Eleven Taiwan, Grab, Singtel), and Apple/Google/Nike/Shopify/Squarespace ads,
   plus Stivers et al. (2009, PNAS) turn-taking and Netflix/BBC subtitle standards:
   - Articulated speech median `139.1 WPM` (`2.32 wps`), while overall film speech coverage median is `56.7%`
     (`1.30` overall words/s), leaving ~43% of the film for varied turn-taking gaps (`0.19-0.31s` quick vs
     `0.62-0.84s` reflective), `1.08-1.45s` pre-twist pauses, `~2.4s` speech-free `ambient` moments, silent
     `chat` reading (`3.5 wps + 0.85s` beat), and a three-beat calm ending.
2. **Voice-first synthesis & real forced alignment (`audio.build_voice_first_timeline`).**
   Synthesizes complete dialogue turns and multi-shot `vo_group` paragraphs FIRST, applies subtractive-first
   per-voice EQ (`80/105 Hz` HPF, `-2 dB` at `260 Hz`, `+2.2 dB` presence at `3.2 kHz`), runs MIT-licensed
   `faster-whisper` cross-attention DTW word alignment (with 24 kHz syllable-envelope DTW fallback in offline
   CI), stretches shot durations to the speech (never speeding up or truncating), places visual cuts strictly
   inside pauses (`cut_mid_word == 0`), and ducks music `-9.0 dB` with a `-2.5 dB` `3 kHz` presence pocket.
3. **On-camera lip-sync & mouth-visibility QC (`vid_engine/lipsync.py`).**
   Audited lip-sync licences: excluded `Rudrabha/Wav2Lip` (non-commercial LRS2 dataset restriction), documented
   `LatentSync` (Apache-2.0) and `MuseTalk` (MIT code), and built `viseme-articulator` (OpenCV Zoo YuNet MIT
   5-landmark face/mouth tracker + smart speaker-centered `4:5` portrait crop + silent-beat closed-lip
   stabilization + 24 fps audio RMS/formant jaw-and-lip warp). QC (`lip_sync_integrity`) fails if an on-camera
   `dialogue`/`interview` shot lacks lip sync or if a `vo` B-roll shot shows a visibly speaking mouth.
4. **Zero-overlap layout & three-beat calm ending (`compile.py`, `qc.py`).**
   Enforces max 1 active title (`>= 1.5s` hold with smooth in+out fades, `>= 0.35s` gap), `>= 1.0s` 2-line
   subtitles (`caption_timing`), Tesseract OCR TSV bounding-box collision checks (`no_text_overlap`), and a
   three-stage ending (`calm_payoff` slow-motion golden reveal -> `"Do more. Hire less."` alone on `clean_slogan`
   -> disclaimers alone on `label_frame`).
5. **New non-coffee SEA proof film (`vid_engine/examples/pelita-maths-studio/`).**
   *Pelita Maths Studio - Eight PM Ledger* (`46.18s`, `4:5` `12.60 MB` and `16:9` `12.49 MB`, both `100/100`
   with `0` fails and `0` warns): Cikgu Harun and his nephew Danish in documentary mouth-free OTS-from-behind
   and notebook-hands dialogue, a speech-free folder breathing beat, a crisp `3.2s` parent chat card, a 2-shot
   VO paragraph bridging squared-paper graph B-roll to planar-tracked Netie laptop UI, a dedicated speech-free
   `"8:00 PM. Ledger closed."` title beat, off-duty park & sunset walk payoff, solitary `"Do more. Hire less."`,
   and two clean stacked closing label lines.

## Round 5 (2026-12): Independent Video Review Fixes & 6-Gate Postability Enforcement

Independent frame-and-audio review of the initial `pelita-maths-4x5` caught six postability defects that the
Round 4 gate missed. Upgraded QC to fail all six on the previous render (`score=0, fails=20`), then fixed each
in the engine:

1. **Disabled `viseme-articulator` 2D jaw warp permanently (`lipsync.py`, `qc.py`).** 2D pixel mouth warping on
   stock faces looked uncanny (`0:00-0:09`). Banned `viseme-articulator` from shipping, added a clean per-shot
   drop-in hook (`register_presynced_clip` / `sync_mode: "native-synced"`) for pre-synced dialogue clips (such
   as Google Veo / Flow) or GPU `LatentSync`/`MuseTalk`, restaged stock dialogue with unreadable mouths (OTS
   from behind `mk-50114`, hands `mk-50113`, wide path `mk-2002`, sunset silhouette `mk-4629`), and made QC
   `lip_sync_integrity` fail ANY visible speaking mouth without real sync.
2. **Eliminated simultaneous title + subtitle on screen (`compile.py`, `qc.py`).** `no_text_overlap` now treats
   ANY title and ANY subtitle appearing at the same time (even top title + bottom subtitle) as a hard fail in
   both timeline schedules and multi-zone Tesseract OCR (`detect_ocr_tsv_overlap`); titles sit in dedicated
   speech-free beats (`SH07` `"8:00 PM. Ledger closed."` and `SH10` `"Do more. Hire less."`).
3. **Eliminated 1-frame black flashes at cuts (`compile.py`, `qc.py`).** Root cause of the `0:31` black flash
   was `clip_dur = dur - 0.02` (`20 ms` shorter than host `dur`, exposing `1` frame of `#root` background at
   `30 fps`). Fixed `clip_dur = dur` + `-t {dur + 0.25}` on encoded clips and tightened `blackdetect` from
   `d=0.5` to `d=0.03` (1 frame).
4. **Verified acoustic silence gaps (`>= 0.50s` median) & crisp chat formula (`pacing.py`, `audio.py`, `qc.py`).**
   `qc.measure_vo_utterance_gaps` measures inter-sentence silence directly on `vo.wav` (new render median
   `0.90s` across `[0.80, 0.99, 0.81, 3.34, 0.79, 1.54]s`; old render failed at `0.29s`), and `chat_duration`
   trims silent chat cards to `words / 3.5 + 0.65s` (`3.25s`, never dragging `5.5s`).
5. **Story-contradiction payoff check (`footage.py`, `qc.py` `story_footage_match`).** Once VO/titles declare
   work complete (`"ledger closed"`, `"close the book"`, `"get supper"`), QC and candidate scoring reject any
   clip showing someone still writing or working at a desk (`mk-50111`).
6. **Two clean closing label lines (`compile.py`, `qc.py` `clean_labels`).** Replaced `' . '` / `' | '` joined
   disclaimers with two clean stacked `<div>` lines (`Dramatised story with sample data` over `Concept film,
   not affiliated`) and added `clean_labels` QC to block stray dot/pipe separators.
7. **Zero-swim product cutaways, real-demo auto-crop & pin-jitter QC (`compile.py`, `qc.py` `device_pin_stability`).**
   Planar corner tracking on moving stock (`mk-308`) measured `2.25 px/frame` corner residual against `0.62 px/frame`
   camera motion, causing visible UI swim. Made `tracked_screen` opt-in only (failing `device_pin_stability` above
   `0.65 px/frame` corner residual), switched the default to `mode: "cutaway"` (clean flat bezel drawn by us, gentle
   `0.985 -> 1.042` push-in, one cursor glide + click ripple, hard-cut on the sentence boundary), added `locked_pin`
   for verified static tripod plates (`<= 0.50 px/frame` via 2D FFT phase correlation, with matched blur, grain &
   screen glow) and `ots_defocus_cutaway`, and added `auto_crop_demo_panel` (`--demo` / `demo_src`) for live product
   screen recordings.
