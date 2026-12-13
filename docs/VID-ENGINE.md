# vid_engine

Director's video pipeline next to `deck_engine/`, `doc_studio/` and `app_studio/`.
Turns a short brief or client URL into a governed, editable film (`35 to 45s` or shorter social cuts)
with real live-action stock or uploaded footage, same-actor casting, planar-tracked physical device
screen inserts showing live Netie UI, expressive per-character voiceover, multi-cue music with
beat-snapped cuts, sound effects, editorial motion titles, and a 6-track timeline + Storybook UI.

No Remotion code or packages (Remotion's free tier stops at teams of 3) and no Hunyuan3D assets.

## Director Pipeline

```
brief / URL -> planner.plan_film (1. research + human stake -> 2. tone rotation -> 3. logline,
                                  Shot-1 planted visual clue & 4-act 剧情 layered twist
                                  -> 4. character bible & casting -> 5. beat sheet & shot list)
            -> footage.resolve_plan_footage (cast_characters locks one Pexels contributor or Mixkit shoot
                                             series per character; stages cutaways without face/sleeve conflicts;
                                             writes per-clip licences & credits to edit.md)
            -> tempo.detect_beats + snap_spec_to_beats (low-band onset BPM; setup slow, twist fast, payoff held)
            -> audio.synthesize_vo (Kokoro v1.0 blended/character voices + breaths + pauses; silent on chat scenes)
            -> audio.resolve_music + sfx.render_sfx_track (multi-cue Mixkit score with crossfade/stinger + 6 SFX cues)
            -> compile + render (4-corner planar screen tracking for device_screen_insert + HeyGen HyperFrames 0.10.x
                                 + FFmpeg cinema grade & -16 LUFS ducked mix)
            -> qc.review (character appearance/wardrobe embedding check, product_shown check, <= 15 MB, zero leaks)
```

Core modules hold no keys and call no LLM (Law 3); Studio modules share `deck_engine/studio/harness.py`.

## Key Modules

1. **Director Planner (`vid_engine/planner.py`):** Produces research notes & human stake, automatic tone
   rotation (`warm`, `apple-drop`, `funny-pro`, `heartwarming`), Shot-1 visible planted clue, layered
   misjudgement twist (`hook -> setup -> layered_twist -> payoff` across `S1..S8`), character bible, and
   shot list (`plan.json` + `director.md`).
2. **Casting & Footage Engine (`vid_engine/footage.py`):** `cast_characters` selects ONE actor series /
   contributor across all on-camera shots of a character (`@Lin`, `@Mei`) and aligns the character bible's
   wardrobe to the cast footage; cutaways use macro objects, hands, or back-view silhouettes so conflicting
   faces or forearms never appear. Queries Pexels API (`PEXELS_API_KEY`), verified `Mixkit Stock Video Free
   License` (`copyrightNotice == "Free"`), and local uploads; extracts Storybook stills and writes `edit.md`.
3. **Planar-Tracked Product Device Insert (`vid_engine/compile.py`):** `device_screen_insert` detects the 4
   bezel-enclosed corners of a real moving laptop/tablet screen (`track_and_pin_screen_clip`), smooths corner
   trajectories temporally, and projectively warps live Netie UI (`Orders Sorted`, `Stock Alert`, `Dockets Ready`,
   plus the `Netie` emblem on the app header and optional mid-film `brand_tag`) onto the physical glass screen
   while preserving real screen reflections.
4. **Expressive Voice, Tempo, Multi-Cue Music & SFX (`audio.py`, `tempo.py`, `sfx.py`):** Per-character Kokoro
   TTS with breaths and commercial-OK open-weight adapters (`chatterbox` MIT, `orpheus` Apache-2.0, `parler`
   Apache-2.0, `http-local`); `chat_conversation` scenes stay strictly `captions_only: true` with no VO;
   low-band onset beat detection snaps cuts and crossfades/stingers music cues alongside 6 Mixkit/CC0 SFX cues.
5. **Storybook, 6-Track Timeline & NL Edits (`nl_edit.py`, `router.py`, `static/`):** Storybook page with
   shot thumbnails, VO, caption, SFX and music cues + single-shot reorder/swap/upload/regenerate; 6 timeline
   tracks (`V1 Video`, `T1 Titles`, `CC Captions`, `VO Voice`, `MU Music`, `FX SFX`); and chat patching.

## QC Gate (`vid_engine/qc.py`)

Refuses delivery (`ok: false`, `strict` exit 1 / HTTP 422) on any fail:

- `character_consistency`: compares YCbCr skin/forearm appearance + 64-bin torso wardrobe colour embeddings
  (and `actor_id` metadata) across all keyframes sharing a `character` ID; fails when shots show different people
- `product_shown`: director films must show the actual product running on a device (`device_screen_insert`)
- `file_size <= 15.0 MB`, valid `16:9` (`1920x1080`), `4:5` (`1080x1350`) or `9:16` (`1080x1920`) stream
- `audio_loudness`: `-16.0 LUFS` integrated, `<= -1.0 dBTP` true peak (4x-oversampled brickwall limiter)
- `no_dashes`, never `"up to"`, `no_invented_clients`, `"Do more. Hire less."` (`slogan`), `"Concept film,
  not affiliated"` (`concept_disclaimer`), `"Dramatised story with sample data"` (`dramatised_disclaimer`),
  and `no_social_logo_card` (no standalone logo card at start or end of social cuts)
- `no_secrets`, `no_emails`, `no_urls`, `no_qr_codes`, `no_editor_ui`, and `no_vendor_models` (incl. Hunyuan3D & Remotion)
