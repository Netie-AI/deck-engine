# vid_engine

Voice-first director's video pipeline next to `deck_engine/`, `doc_studio/` and `app_studio/`.
Turns a short brief or client URL into a governed, editable film (`40 to 55s` or shorter social cuts)
mixing on-camera lip-synced dialogue (shot / reverse-shot / OTS / two-shot), back-script narration
over tactile B-roll, planar-tracked physical device screen inserts showing live Netie UI, speech-free
natural-sound breathing beats, multi-cue music (`-9 dB` look-ahead ducking under speech), broadcast
two-line subtitles, and a calm three-beat ending (`calm_payoff` -> solitary `clean_slogan` -> `label_frame`).

No Remotion code or packages, no `Wav2Lip` (LRS2 non-commercial restriction), and no Hunyuan3D assets.

## Voice-First Pipeline

```
brief / URL -> planner.plan_film (corpus-driven from vid_engine/data/pacing_corpus.json:
                                  1. research + SEA non-coffee world -> 2. tone rotation ->
                                  3. spoken script paragraphs + multi-mode shots [dialogue, interview,
                                     vo, ambient, chat] -> 4. multi-character casting bible ->
                                  5. escalating storyboard energy curve)
            -> footage.resolve_plan_footage (cast_characters locks one actor series per character;
                                             mouth-visibility routing keeps VO B-roll free of unsynced lips)
            -> audio.build_voice_first_timeline (synthesizes full dialogue & VO FIRST via Kokoro v1.0 +
                                                 per-voice 80/105Hz HPF, 260Hz mud cut & 3.2kHz presence EQ;
                                                 measures real word timestamps via faster-whisper DTW or
                                                 24kHz energy-island DTW; stretches shots to speech + varied
                                                 pauses; cuts inside pauses, zero truncation, zero mid-word cuts)
            -> compile + lipsync + render (YuNet 5-landmark face/mouth tracking + 24fps acoustic-viseme lip-sync
                                           on dialogue/interview shots; 4-corner planar screen tracking on
                                           device_screen_insert; <=2-line >=1.0s subtitles; HeyGen HyperFrames
                                           + FFmpeg -16 LUFS master with -9 dB look-ahead music ducking)
            -> qc.review (lip_sync_integrity, no_text_overlap [layout + OCR TSV boxes], caption_timing >= 1.0s,
                          cut_mid_word == 0, character_consistency, product_shown, <= 15 MB, zero leaks)
```

Core modules hold no keys and call no LLM (Law 3); Studio modules share `deck_engine/studio/harness.py`.

## Key Modules

1. **Empirical Pacing Module (`vid_engine/pacing.py` & `vid_engine/docs/pacing-research.md`):** Encodes
   distributions measured across 20 public short brand films, warm Asian festive dramas, and Apple/Google/Nike
   ads (`vid_engine/data/pacing_corpus.json`), including ~139 WPM conversational speech, varied turn-taking
   gaps (`0.19-0.31s` quick vs `0.62-0.84s` reflective, Stivers et al. 2009 PNAS), `1.0-1.5s` pre-twist pauses,
   `3.5 wps + 0.85s` silent chat reading, and Netflix/BBC subtitle rules (`<= 2` lines, `<= 17` cps, `>= 1.0s`).
2. **Voice-First Director Planner (`vid_engine/planner.py`):** Defaults to non-coffee Southeast Asian worlds
   (*Pelita Maths Studio* tuition workshop, *Tanah & Kiln Workshop* pottery studio, *Kampung Loaf House*),
   writes complete spoken sentences and multi-shot `vo_group` paragraphs, includes `ambient` breathing moments,
   escalates visual scale act by act (`energy_curve` in `director.md`), and trims optional lines in the planner
   if total runtime exceeds budget rather than rushing speech in the edit.
3. **Voice-First Synthesis, Alignment & Mix (`vid_engine/audio.py`, `tempo.py`, `sfx.py`):** Synthesizes full
   dialogue & VO first (`kokoro-onnx` Apache-2.0 + `chatterbox`/`orpheus`/`parler`/`http-local`), applies
   subtractive-first per-voice EQ, aligns exact words (`faster-whisper` MIT DTW + 24 kHz fallback), stretches
   shots to speech, and ducks music `-9.0 dB` (`-8 to -10 dB`) with a `-2.5 dB` `3 kHz` presence pocket.
4. **Documentary Mouth-Free Staging, Pre-Synced Hook & Zero-Swim Product Cutaways (`lipsync.py`, `compile.py`):**
   Refuses both non-commercial `Wav2Lip` and 2D pixel jaw warps (`viseme-articulator` is permanently disabled).
   Provides a clean per-shot hook (`footage.register_presynced_clip` / `sync_mode: "native-synced"`) for natively
   synced talking clips (e.g. Google Veo / Flow dialogue clips) and optional `LatentSync` / `MuseTalk` GPU hooks,
   while staging stock-footage dialogue with unreadable mouths (OTS from behind, hands, wide exterior paths).
   `device_screen_insert` defaults to `mode: "cutaway"` (a clean flat laptop/phone bezel drawn by the engine with
   a gentle push-in, one cursor/tap click, and auto-cropped live screen recordings via `auto_crop_demo_panel` when
   `demo_src` / `--demo` is supplied); also supports `locked_pin` (verified `<= 0.50 px/frame` static camera with
   matched grain, blur & glow), `ots_defocus_cutaway`, and opt-in-only `tracked_screen` (guarded by QC
   `device_pin_stability` at `<= 0.65 px/frame` corner residual).
5. **Storybook, 6-Track Timeline & NL Edits (`nl_edit.py`, `router.py`, `static/`):** Storybook page with
   shot thumbnails, mode/lip-sync badges, VO, caption, SFX and music cues + single-shot reorder/swap/upload.

## QC Gate (`vid_engine/qc.py`)

Refuses delivery (`ok: false`, `strict` exit 1 / HTTP 422) on any fail:

- `lip_sync_integrity`: fails if on-camera `dialogue`/`interview` speech lacks applied lip-sync or if a `vo`
  B-roll shot displays a visibly speaking mouth without sync
- `no_text_overlap`: fails on concurrent titles, title-caption zone collisions, cluttered `clean_slogan` frames,
  or overlapping Tesseract OCR TSV bounding boxes on rendered frames
- `caption_timing` & `cut_mid_word`: fails on any subtitle `< 1.0s` or `> 2` lines, speaker overlap, or any
  visual cut slicing mid-word
- `title_hold` & `voice_pacing`: enforces `>= 1.5s` title hold, zero speech speed-up (`<= 1.05x`), and corpus
  speech density ceiling (`<= 1.95` overall words/s)
- `character_consistency`, `product_shown`, `file_size <= 15.0 MB`, `stream_aspect`, `audio_loudness`
  (`-16.0 LUFS`, `<= -1.0 dBTP`), `no_dashes`, never `"up to"`, `slogan`, `concept_disclaimer`,
  `dramatised_disclaimer`, `no_social_logo_card`, `no_secrets`, `no_emails`, `no_urls`, `no_qr_codes`,
  `no_editor_ui`, and `no_vendor_models`
