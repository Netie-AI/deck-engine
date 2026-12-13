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
