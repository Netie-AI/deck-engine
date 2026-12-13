# vid_engine

Director's video pipeline next to `deck_engine/`, `doc_studio/` and `app_studio/`.
Turns a short brief or client URL into a governed, editable film (`35 to 45s` or shorter social cuts)
with real live-action stock or uploaded footage, expressive per-character voiceover, multi-cue music
with beat-snapped cuts, sound effects, editorial motion titles, and a 6-track timeline + Storybook UI.

No Remotion code or packages (Remotion's free tier stops at teams of 3) and no Hunyuan3D assets.

## Director Pipeline

```
brief / URL -> planner.plan_film (1. research -> 2. tone rotation -> 3. logline & S1..S8 剧情 arc
                                  -> 4. character bible -> 5. beat sheet & shot list -> plan.json + director.md)
            -> footage.resolve_plan_footage (Pexels API + Mixkit Free Stock Video + local uploads,
                                             ranked by query, character, orientation & colour consistency;
                                             extracts Storybook shot stills)
            -> tempo.detect_beats + snap_spec_to_beats (spectral-flux onset BPM; setup slow, twist fast, payoff held)
            -> audio.synthesize_vo (Kokoro v1.0 blended/character voices + breaths + pauses, or open-weight TTS adapter)
            -> audio.resolve_music + sfx.render_sfx_track (multi-cue Mixkit score with crossfade/stinger + 6 SFX cues)
            -> compile + render (HeyGen HyperFrames 0.10.x + FFmpeg cinema grade & -16 LUFS ducked mix)
            -> qc.review + footage.write_edit_md (strict QC gate + per-clip licence & credit ledger in edit.md)
```

Core modules hold no keys and call no LLM (Law 3); Studio modules share `deck_engine/studio/harness.py`.

## Key Modules

1. **Director Planner (`vid_engine/planner.py`):** Produces research notes, logline, automatic tone rotation
   (`warm`, `apple-drop`, `funny-pro`, `heartwarming`), 4-act 剧情 beat sheet (`hook`, `setup`,
   `layered_twist`, `payoff` across `S1..S8`), character bible (locked wardrobe, light and voice within one day),
   and shot list (`plan.json` + `director.md`).
2. **Footage Engine (`vid_engine/footage.py`):** Queries Pexels Videos API (`PEXELS_API_KEY`), verified
   `Mixkit Stock Video Free License` clips (`copyrightNotice == "Free"` only; rejects Restricted), Wikimedia CC0,
   and user uploads; scores query, actor, orientation and keyframe warmth consistency; writes `edit.md`.
3. **Expressive Voice (`vid_engine/audio.py`):** Kokoro-82M (`kokoro-onnx` Apache-2.0) default with per-character
   and blended voices (`warm_narrator`, `af_heart`, `af_bella`, `am_adam`, `bm_george`, `zf_xiaobei`), clause
   micro-pauses, shaped inhalation breaths and condenser EQ, plus pluggable adapters for commercial-OK open-weight
   TTS (`chatterbox` MIT, `orpheus` Apache-2.0, `parler` Apache-2.0, `http-local`). Both narration and character
   dialogue emit word-matched subtitles; `chat_conversation` scenes stay `captions_only: true`.
4. **Tempo & Multi-Cue Music (`vid_engine/tempo.py`, `audio.py`):** Spectral-flux onset autocorrelation detects
   BPM and beat timestamps, snapping cuts to beats along the act pace curve (`setup` slow -> `layered_twist`
   faster -> `payoff` held) and transitioning between music cues via smooth crossfades or stingers, ducked under VO.
5. **SFX Library (`vid_engine/sfx.py`):** Mixkit SFX Free License + CC0 foley fallback for `whoosh`, `ui_tap`,
   `phone_buzz`, `room_tone`, `crowd`, `impact` and `stinger`, placed per shot on a dedicated timeline track.
6. **Storybook, 6-Track Timeline & NL Edits (`nl_edit.py`, `router.py`, `static/`):** Storybook page with one
   footage-still card per shot (inline VO, caption, SFX, music cue, reorder, swap clip, upload, and single-shot
   regenerate); 6 timeline tracks (`V1 Video`, `T1 Titles`, `CC Captions`, `VO Voice`, `MU Music`, `FX SFX`);
   and natural-language edits in chat (`"make shot 4 slower"`, `"swap the music to warmer"`, `"add whoosh on shot 3"`).

## QC Gate (`vid_engine/qc.py`)

Refuses delivery (`ok: false`, `strict` exit 1 / HTTP 422) on any fail:

- `<= 15.0 MB`, valid H.264 + AAC stream matching `16:9` (`1920x1080`), `4:5` (`1080x1350`) or `9:16` (`1080x1920`)
- `-16.0 LUFS` integrated loudness (`-19.5..-11.5`), `<= -1.0 dBTP` true peak (4x-oversampled brickwall limiter)
- Zero em or en dashes (`no_dashes`), never `"up to"` anywhere on screen (`verbatim_claims`)
- Slogan `"Do more. Hire less."` verified when set (`slogan`)
- No invented clients (`no_invented_clients`); concept films carry `"Concept film, not affiliated"`
  (`concept_disclaimer`) and dramatised stories carry `"Dramatised story with sample data"` (`dramatised_disclaimer`)
- No standalone logo card at the very start or very end on social cuts (`no_social_logo_card`, `story_hook`)
- Blocks secrets/IDs (`no_secrets`), emails (`no_emails`), URLs/domains/ports (`no_urls`), QR codes (`no_qr_codes`),
  editor UI (`no_editor_ui`), and vendor/AI model names incl. Hunyuan3D and Remotion (`no_vendor_models`)

## Commands

```
.venv/bin/python -m vid_engine catalog
.venv/bin/python -m vid_engine plan --brief "Warm 40s SEA roastery story" --aspect 4:5 -o out/roasters
.venv/bin/python -m vid_engine edit out/roasters/film.json "make shot 4 slower"
.venv/bin/python -m vid_engine render out/roasters/film.json -o out/roasters --strict
.venv/bin/python vid_engine/examples/bunga-pagi-roasters/run_example.py -o out/bunga-pagi-roasters
.venv/bin/python -m vid_engine serve --port 8796
```
