# Video Studio learning log

What each harness round found while building and probing `vid_engine`, in the same format as
`docs/APP-LEARNING-LOG.md`. Example brands, scripts and claims in every round are fictional and say so.

## Round 1 (2026-12)

Briefs:
1. Northgate Pharmacy (24s, `16:9`, Twist `S1` Misdirection Reveal, `apple-reveal` pack, phone `chat_conversation`
   with captions only + `product_stage` + Kokoro `bf_emma` VO + Mixkit #32 *Driving Ambition*).
2. Harbor Freight Desk (20s, `9:16`, Payoff `S6` Product as Stage, `hero-rescue` pack).

### First tries and defects caught

| Case | First try | Final | What failed first and how it was fixed |
|------|-----------|-------|----------------------------------------|
| Northgate Pharmacy (24s 16:9) | 49 (1 fail, 3 HyperFrames lint warnings) | 100 (0 fails, 0 lint warnings) | Post-AAC true peak hit `-0.1 dBTP` above `-1.0 dBTP` ceiling; `captions_track.html` had 10 `.clip` nodes |
| Harbor Freight Desk (20s 9:16) | 100 | 100 | Clean after the audio limiter and caption chunking fixes |

### Missed errors and pipeline defects fixed in Round 1

- **Post-AAC inter-sample true-peak overshoot (`audio_loudness`).** `loudnorm=I=-16:TP=-1.6` followed by a
  48 kHz sample-peak `alimiter` let AAC encoding reconstruct inter-sample peaks at `-0.1 dBTP` on the 24s
  Kokoro + Mixkit #32 mix, failing the strict `-1.0 dBTP` gate. `audio.mix_audio_onto_video` now targets
  `TP=-2.2` and runs a 4x-oversampled (`192 kHz`) true-peak brickwall limiter (`aresample=192000,alimiter=limit=0.75`)
  before resampling to `48 kHz` AAC. Every render now lands cleanly below `-1.0 dBTP`.
- **HyperFrames `timeline_track_too_dense` warnings.** Putting 4 or more `.clip` nodes in one sub-composition
  triggered HyperFrames lint warnings. `compile.py` now chunks `captions_XX.html` into groups of at most 3
  phrase clips per sub-composition and animates chat bubbles / beat chips via `tl.fromTo` inside one outer
  scene `.clip`. Result: `0 errors, 0 warnings` on `hyperframes lint`.
- **`4:5` export ratio rejected by legacy `16:9 | 9:16` dimension check.** `qc.py` checks exact preset
  dimensions (`1920x1080`, `1080x1920`, `1080x1350`) against `spec.meta.aspect`.
- **Brand extraction on `about` clauses.** `_brand_from_brief` stopped before `showing|that|in` but not
  `about`, turning `"Northgate Pharmacy about how..."` into `"Northgate Studio"`. Added `about|how` to the
  delimiter lookahead so brand names extract cleanly.

### Screen defects read from `vid-studio-ui.png` and `contact.jpg`

- **`iframe.srcdoc` masking `iframe.src` in the Web UI stage.** Before a draft existed, `openProject` wrote an
  empty-state message to `previewFrame.srcdoc`. After building a draft, `loadVersion` set `previewFrame.src`
  without removing `srcdoc`; per the HTML5 spec, `srcdoc` takes precedence over `src`, leaving the placeholder
  on screen while the timeline was loaded underneath. Reading `vid-studio-ui.png` caught it immediately;
  `vidstudio.js` now calls `pf.removeAttribute("srcdoc")` before setting `pf.src`.

## Round 2 (2026-12): QC Gate Probes and Harness Tie-Breaking

Planted 12 defect probes into copies of the verified `northgate-refill` spec and synthetic MP4s
(`tests/test_vid_fast.py` and `tests/test_vid_engine.py`): 12 of 12 caught.

| Probe | Expected | Result |
|-------|----------|--------|
| Secret key (`sk-live...`) or NRIC (`900101-14-5521`) on screen | fail (`no_secrets`) | caught |
| Email (`help@northgate.org`) on screen | fail (`no_emails`) | caught |
| URL (`https://...`), `localhost:8790`, or bare `.ai` domain | fail (`no_urls`) | caught |
| Synthetic QR code in asset PNG and in rendered MP4 frame | fail (`no_qr_codes`) | caught |
| Editor UI string (`CapCut`, `After Effects`, `Edit with Framey`) | fail (`no_editor_ui`) | caught |
| Vendor model name (`Sora`, `Google Flow`, `Gemini`, `Remotion`) | fail (`no_vendor_models`) | caught |
| Em dash or en dash in headline, approved copy or VO script | fail (`no_dashes`) | caught |
| Unapproved headline or `"up to 50%"` claim inflation | fail (`verbatim_claims`) | caught |
| Unkeyed `#00FF00` green screen in MP4 | fail (`chroma_green`) | caught |
| Keyed green screen with padded capture underlay | quiet (pass) | quiet |
| Over-limit MP4 size budget | fail (`file_size`) | caught |
| Stand-in model first try with 3 fails -> 1 harness repair round | repaired to score 100 | caught & fixed |

### Shared harness improvements (`deck_engine/studio/harness.py`)

- Extracted common studio helpers (`tidy_sets`, `grid_sets`, `private_all`, `tables_text`, `normalise_questions`,
  `answers_text`, `settle_choice`, `keep_candidate`, `repair_loop`, `StudioTabStore`) out of `doc_studio` and
  `app_studio` into `deck_engine/studio/harness.py`, removing `app_studio`'s cross-import of `doc_studio.work`.
- Upgraded candidate comparison in `repair_loop` from `cand_fails <= best_fails` to
  `candidate_rank = (fails, warns, -score)` so a repair round with equal fails never overwrites a cleaner
  candidate that had fewer warnings.
- Added `ConversationalIntake` (`IntakeSlot` + `start_or_turn`) for multi-turn chat intake where missing slots
  are asked back and answered incrementally in prose or option pills.
