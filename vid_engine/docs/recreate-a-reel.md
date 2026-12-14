# Recreate a reel

Repeatable process for turning a public reference reel into a Netie (or client)
film that copies **structure, pacing, motion language and technique only**.
Never reuse their footage, logos, voiceover, music, copy or product UI.

Laptop-ASCII only in specs and on-screen text. Slogan is always
"Do more. Hire less." Never write "up to". Mark sample data.

## 1. Download

Public Instagram reels download with plain `yt-dlp`. No cookies needed on the
three founder refs.

```
python -m vid_engine dissect https://www.instagram.com/reel/XXXX/ -o out/ref-x
# or, already on disk:
python -m vid_engine dissect path/to/reel.mp4 -o out/ref-x
```

This writes `reel.mp4`, `dissect.json` (duration, ffmpeg scene cuts, onsets,
pacing) and `frames/f####.jpg` every 0.25 s. Keep that folder out of git
(other people's pictures). Internal side-by-side sheets live under
`/opt/cursor/artifacts` or `out/`, never in the repo.

Verify ffprobe against the brief: duration, fps, audio present, file size.

## 2. Dissect

`dissect.json` is the machine pass. It is not enough.

1. **Shots.** ffmpeg `scene>0.3` misses morphs. Walk frames every 0.25 s and
   write a shot list by eye. Record start, duration, what is on screen, and
   whether the change is a hard cut, a morph, a light flash, explode, implode,
   iris, or a UI state change.
2. **Onsets, not beats.** Run `vid_engine.motion.onsets.detect_onsets` on the
   audio (already in `dissect.json`). Score how many cuts sit within 80 ms of
   an onset vs a beat. The three founder reels were 71%, 75% and 95% onset-
   locked and near chance on the beat grid. Put SFX hits (whoosh, impact,
   riser) on those cuts.
3. **Voiceover.** Voice-first: transcribe with faster-whisper if you need the
   *structure* of the lines, then **rewrite every sentence** in our words.
   Keep pauses 0.3-0.8 s. One-word beats can sit ~1 s apart. Never overlap a
   title with a subtitle or with speech. Kinetic type *is* the caption track
   (`captions.style = none` or `kinetic`).
4. **On-screen type.** Note size, colour (gradient vs ink), and whether words
   appear one at a time with the VO. Tesseract misses gradient type; read the
   frames.
5. **Pacing curve.** List shot lengths. Reel 1 is even ~2.5 s. Reel 2 opens
   with two flashes then settles. Reel 3 is fast-slow-fast (setup 1.2-2.4 s,
   dashboard ~6 s, then a pickup).
6. **Structure.** Hook, reveal, body/demo, payoff, CTA/end. Social cuts must
   not start or end on a logo card.

## 3. Map to primitives

Pick from `python -m vid_engine catalog` (`motion_primitives`):

| Look | Primitive |
|---|---|
| UI clones fly out in depth with streaks | `screen_explode` |
| Scatter rushes in, radial blur, collapses to a pill | `implode` |
| Dip through white / dark / light leak | `light_flash` |
| Word fragments, pull to a dot, spark burst | `text_shatter` |
| Wordmark scales past the frame | `wordmark_slam` |
| Giant type shrinks onto a device | `camera_pullback` |
| Circle iris onto a UI plate | `circle_reveal` |
| Rounded card becomes a glass pill | `card_pill_morph` |
| Gradient orb, optional orbiting dots | `orb_morph` |
| Tilted panel swing-in | `panel_3d` |
| Isometric cards glide | `carousel_3d` |
| Rows appear one after another | `stagger_list` |
| Waveform lines collapse to a ring | `waveform_ring` |
| Word-by-word type as captions | `kinetic_type` / `kinetic_list` |
| Button shrinks to a spark | `button_spark` |
| Freeze, whip, settle | `speed_ramp` |
| Calm product hold | `hold_ui` |
| Rising integer (never "up to") | `payoff_counter` |

Snap `t=0` of the primitive to the audio onset. The assembler already calls
`snap_spec_to_onsets` (80 ms window, will not shrink a shot below its VO
floor).

Netie UI plates (`ui_kind`): `ledger`, `workers`, `report`, `extract`,
`prompt`, `review`. Drawn in `vid_engine/motion/ui.py`. For a client film,
paint their product the same way, or pass a `--demo` screen recording into
the existing HyperFrames path for hold shots.

## 4. Write a recipe

Copy `vid_engine/recipes/launch-vo-kinetic.json` (or explode-demo,
agent-ui-showcase). A recipe is JSON:

- `ref.duration_s` and `ref.pacing` from the dissection
- `shots[]`: `id`, `role`, `primitive`, `dur` (from the pacing curve),
  `transition`, `text`, `vo_line` (complete unhurried sentences, or omit),
  `sfx`, `params`
- `voice`, `music` (Mixkit id), `pack`, `caption_style: none`
- slogan on a `ending_role: clean_slogan` shot with **no VO**
- disclaimers on the next `ending_role: label_frame` shot
  ("Dramatised story with sample data" / "Concept film, not affiliated")

Do not put a logo card first or last on 4:5 / 9:16.

Generate the spec:

```
python -m vid_engine recipe render my-recipe --aspect 16:9 -o out/my-16x9
python -m vid_engine recipe render my-recipe --aspect 4:5  -o out/my-4x5
```

The assembler: VO first (Kokoro-82M via kokoro-onnx; guide-synth is refused),
onset-snap, primitive frames (Three.js WebGL for explode/implode with 48 UI
planes, subframe motion blur and DoF; numpy fallback at <=640px), Mixkit desk
footage + SFX + music bed with ducking, mix at -16 LUFS, size <= 15 MB, QC.

## 5. Render and QC

QC extras for motion films (`vid_engine/qc.py`):

- `dropped_frames` -- decoded frames vs duration * fps
- `onset_sync` -- fail if fewer than 65% of cuts sit within 80 ms of an onset
- `motion_blur` -- explode / implode / speed_ramp / text_shatter must show
  directional anisotropy >= 1.25
- `contrast` -- OCR'd type vs local background must beat WCAG 4.5:1
- `dead_frame` -- fail a span over 0.6 s with under 8% edge detail
- `frozen_hold` -- fail a span over 1.2 s of near-zero frame difference
  (end-card holds exempt)
- `no_urls` -- fail URL-like OCR in sampled frames (stock address bars)
- existing: no black freeze, no text overlap, no keys / emails / tunnel URLs /
  QR / editor UI / vendor names, file size, slogan, disclaimers, no "up to"

Internal comparison (never publish):

```
# after both mp4s exist, at matching beat times from the recipe pacing
python -c "from pathlib import Path; from vid_engine.motion.assemble import side_by_side; \
side_by_side(Path('out/ref-x/reel.mp4'), Path('out/my-16x9/film.mp4'), \
[0.4, 2, 5, 10, 16, 25], Path('out/my-16x9/compare.jpg'))"
```

Contact sheet is `contact.jpg` next to `film.mp4`.

Look at the pictures. Numbers passing QC is not the same as the explode
reading as 3D.

## 6. Ship the template, not the reference

Commit: recipe JSON, primitives if you added one, the Netie (or client) spec,
LICENCES.md row for any new asset. Do not commit the reference mp4, sampled
frames, or the side-by-side sheet.

Client work: same recipe family, their brand via `style.brand`, their UI
plates, their VO script. Still no their competitor's frames.

## Founder refs already in the harness

| Recipe | Ref | Motion language |
|---|---|---|
| `launch-vo-kinetic` | Holo launch, 44.6 s | Calm VO, kinetic type, even ~2.5 s shots, morphs |
| `explode-demo` | Claude edit demo, 34.9 s | Flashes, shatter, wordmark slam, explode, implode, iris, button-spark |
| `agent-ui-showcase` | Evey interviewer, 48.4 s | Orbs, 3D panels, card-to-pill, carousel, staggered lists, waveform ring, fast-slow-fast |

New reel from the founder: start at step 1 with this file, add
`vid_engine/recipes/<name>.json`, render both aspects, QC, compare, PR.
