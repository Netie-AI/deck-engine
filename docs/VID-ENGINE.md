# vid_engine

Conversational video engine next to `deck_engine/`, `doc_studio/` and `app_studio/`.
A user describes a video in chat; the engine asks back for audience, 剧情 story structure
(warm, twist or payoff), style, length, assets and verbatim claims; builds a storyboard and flow;
renders a deterministic MP4 through HeyGen HyperFrames (Apache-2.0, HTML + paused GSAP timelines),
FFmpeg, Kokoro TTS (Apache-2.0) and Mixkit-licensed music; enforces the QC gate; and opens on an
editable multi-track timeline (CapCut / After Effects-lite).

No Remotion code or packages are used (Remotion's free tier stops at teams of 3).

## Pipeline

```
brief in chat -> intake.start_or_turn (asks missing slots: audience, story, style, length, assets, claims)
             -> storyboard + film.json (work.write via OpenVault/Cursor + director.md, or floor.build_spec)
             -> audio.synthesize_vo (Kokoro ONNX voiceover + word timings; silent on captions-only scenes)
             -> compile.compile_composition (HyperFrames index.html + compositions/*.html + preview.html)
             -> render (hyperframes@0.10.40 -> FFmpeg green-screen key, Mixkit ducked mix at -16 LUFS)
             -> qc.review (static + frame OCR + 2D QR scan + loudness + size <= 15 MB) -> report.json
```

Core modules (`spec.py`, `presets.py`, `structures.py`, `style.py`, `audio.py`, `floor.py`,
`compile.py`, `render.py`, `qc.py`, `api.py`) hold no keys and call no LLM (Law 3).
Studio modules (`intake.py`, `work.py`, `panel.py`, `router.py`) share `deck_engine/studio/harness.py`
with `doc_studio/` and `app_studio/`.

## Story structures (剧情)

Three top-level arcs map to eight named structures (`vid_engine/structures.py`):

| Arc | IDs | Pattern |
|-----|-----|---------|
| `warm` | `S2`, `S5` | Small Object Carries It (`小物件载意`), Everyday Detail Callback (`日常细节回调`) |
| `twist` | `S1`, `S3`, `S7` | Misdirection Reveal (`误读反转`), Role Reversal (`角色反转`), Question First (`设疑再揭晓`) |
| `payoff` | `S6`, `S4`, `S8` | Product as Stage (`产品即舞台`), Time-Jump Payoff (`时间跳跃回报`), Literal Pun (`字面梗`) |

## Motion presets, scene templates and export ratios

- Motion presets (`presets.MOTION_PRESETS`): `hard_cuts_beat` (Apple-style beat-locked cuts and micro punch-ins),
  `logo_swipe`, `logo_morph` (pill-to-emblem morph), `scale_slam` (2.25x -> 1.0x impact + shockwave ring),
  `blur_reveal` (word-by-word optical de-blur), `mask_wipe_type`, `kinetic_rise`, `ken_burns`.
- Transitions: `cut`, `logo_swipe`, `logo_morph`, `flash_cut`, `wipe`.
- Captions (`captions.style`): `clean`, `pop`, `karaoke`, `boxed`, `none`.
- Scene templates: `stage_plate`, `chat_conversation` (messages appearing sequentially on an unbranded
  phone or laptop screen with `captions_only: true`), `product_stage`, `kinetic_card`, `split_compare`,
  `end_card`.
- Style packs (`vid_engine/packs/*.json`): `apple-reveal`, `heartwarming`, `deadpan-comedy`, `hero-rescue`,
  `behind-the-scenes`, `chat-story`, plus live editable `style.theme` (colours, fonts, BPM, motion defaults).
- Export presets: `16:9` (`1920x1080`), `9:16` (`1080x1920`), `4:5` (`1080x1350`).

## QC gate (`vid_engine/qc.py`)

A render with `fails > 0` sets `ok: false`, caps score at 49, and is refused in `--strict` mode:

- `file_size`: MP4 non-empty and `<= 15.0 MB`
- `stream_aspect`: valid H.264 stream matching `16:9`, `9:16` or `4:5` dimensions (`long edge >= 1280`)
- `audio_loudness`: EBU R128 integrated loudness around `-16 LUFS` and true peak `<= -1.0 dBTP`
- `black_freeze` & `chroma_green`: no mid-film black stretches `> 0.5s`; no leftover `#00FF00` (`>= 0.08%`)
- `no_secrets`: blocks API keys, tokens, passwords, private keys, NRIC/IC and phone numbers
- `no_emails`: blocks email addresses in spec, DOM and frame OCR
- `no_urls`: blocks `http(s)://`, `www.`, `localhost`, port numbers and bare domains in spec and frame OCR
- `no_qr_codes`: blocks QR codes in assets and rendered frames (`zbarimg` + pure-NumPy 2D `1:1:3:1:1` finder detector)
- `no_editor_ui`: blocks CapCut, After Effects, Premiere, Figma, DevTools and HyperFrames Studio chrome
- `no_vendor_models`: blocks Veo, Gemini, Sora, Runway, Midjourney, ChatGPT, Claude, Remotion, Kokoro, Whisper
- `no_dashes`: bans em dash (`U+2014`) and en dash (`U+2013`) across all on-screen strings, VO and frame OCR
- `verbatim_claims`: every visible string on screen must match `onscreen_copy` verbatim; bans `"up to"` inflation

## Commands

```
.venv/bin/python -m vid_engine catalog
.venv/bin/python -m vid_engine intake --brief "Promo for Northgate Pharmacy" -o out/intake.json
.venv/bin/python -m vid_engine compose vid_engine/examples/northgate-refill/conversation.json -o out/film.json
.venv/bin/python -m vid_engine render vid_engine/examples/northgate-refill/film.json -o out/northgate --strict
.venv/bin/python -m vid_engine render vid_engine/examples/northgate-refill/film.json --aspect 9:16 -o out/northgate-9x16
.venv/bin/python -m vid_engine check out/northgate/film.mp4 --spec out/northgate/film.json
.venv/bin/python -m vid_engine serve --port 8796
```

In Deck Studio (`python -m deck_engine studio`), open the fourth tab **Video** at `http://127.0.0.1:8795/video/`.
