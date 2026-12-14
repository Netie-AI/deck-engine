# Motion tools survey: AE-grade motion on Linux CI

Goal: produce After Effects-style motion (explode, implode, light flash, morph, 3D
panels, kinetic type) headlessly on Linux, with a path to plug After Effects itself
in later on a licensed Windows box. Use commercially usable licences only.

This document is the pick, not a wish list. The harness that shipped is
`vid_engine/motion/` (numpy + Pillow primitives) plus the existing HyperFrames +
GSAP 2D path and FFmpeg packaging.

## Verdict

| Backend | Use here | Licence | Headless Linux CI | 3D explode / implode | Notes |
|---|---|---|---|---|---|
| NumPy + Pillow primitives (`vid_engine/motion/`) | **Default** | BSD-3 / MIT-CMU | Yes | Yes (software 3D + directional / radial blur) | Deterministic, no extra daemon, tests in CI |
| HyperFrames + GSAP | Keep for 2D kinetic type and HTML UI | Apache-2.0 + GSAP Standard No Charge | Yes | No | Already in vid_engine; do not replace |
| FFmpeg xfade / zoompan / concat | Packaging, dips, size budget | LGPL/GPL (system binary) | Yes | No | Mix, contact sheets, 15 MB cap |
| After Effects via aerender / nexrender | Future plug-in only | Adobe commercial | **No** | Yes, if someone authors .aep comps | Needs Windows or macOS + a licence |
| Remotion | Do not use | Company / source-available | Yes | Limited | Blocked by LICENCES.md and `test_no_remotion` |
| Motion Canvas | Not picked | MIT | Yes (Node) | Weak 3D | Fine 2D; extra runtime we do not need |
| Three.js / WebGL | Explode / implode / carousel / panel clips | MIT | Playwright + SwiftShader | Yes | Headless Chromium, cached `three.min.js` r128. Numpy is the preview/test fallback. |
| gl-transitions | Not picked | MIT | ffmpeg-glsl or GL | No (2D xfade only) | Dip-through-white we already do in numpy |
| Lottie (lottie-web / rlottie) + LottieFiles | Assets later, not the renderer | Lottie MIT; files vary | Possible | No | Free files must be checked one by one for commercial use |
| Blender bpy | Optional later for device plates | GPL-2.0-or-later | Yes | Yes (best particles / mesh explode) | Heavy; GPL output is fine, GPL as a library import is not |
| Natron | Not picked | GPL-2.0 | Yes | Weak | Node compositor, another binary to ship |

**Picked stack:** numpy/Pillow motion primitives (this PR) + HyperFrames/GSAP for 2D
HTML kinetic type + FFmpeg for concat, mix, contact sheets and size. After Effects
is a documented backend stub (`vid_engine/motion/backend.py::AfterEffectsBackend`)
that raises on Linux and can POST to nexrender later.

## Why this pick

1. The three reference reels live on morphs and 3D camera moves, not on hard cuts.
   A 2D HTML timeline cannot clone a UI screen into 28 depth-sorted cards with
   directional motion blur. That has to be drawn.
2. Linux CI has no After Effects, no CUDA requirement we can count on, and no
   licence key store (Law 3). The renderer must be a library already in
   `requirements.txt`.
3. Every primitive is `fn(t, dur, w, h, seed=...) -> Image`. Same seed, same
   frame. Recipes and QC can preview one shot without spinning Node.
4. HyperFrames stays for films that are mostly live footage + GSAP type. Motion
   films (`scene.primitive` set, or `meta.motion_backend = numpy`) take the
   primitive assembler instead of HTML.

## Tool notes (what we evaluated)

### Remotion

React, Node, good for 2D social films. The estate already forbids it: no Remotion
in `requirements.txt`, no `@remotion` import, QC fails `no_vendor_models` if
on-screen copy names it. Even the MIT-shaped pieces would still pull a stack we
do not want to operate. Skip.

### Motion Canvas

MIT, TypeScript, generator-based 2D. Headless render exists. 3D explode would
still be custom WebGL. Adding Node + a second composition language next to
HyperFrames is cost with no extra motion we cannot draw in numpy. Skip.

### HyperFrames + GSAP (already here)

Apache-2.0 renderer, GSAP Standard No Charge for interpolation. Excellent for
word-by-word type, logo swipe, iris clip-path, dip-to-white overlays. Weak for
3D scatter and radial zoom blur. Keep as the 2D path. New transition names
(`dip_white`, `dip_dark`, `light_flash`, `iris`, `explode`, `implode`,
`particle_burst`, `arc_wipe`) compile to GSAP overlays so mixed films still
flash on the cut.

### Three.js / WebGL

MIT. Real 3D cameras, dozens of Netie UI planes, shader bloom / grain / radial
zoom-blur. Round 3 drives headless Chrome (`--use-angle=swiftshader --use-gl=swiftshader`)
through Playwright and screenshots each frame (`vid_engine/motion/webgl_r.py`)
with 30-60 textured UI planes, subframe motion blur and a depth-of-field pass.
Numpy stays the deterministic preview and the CI fallback at <=640px. Production
explode/implode clips refuse to ship without WebGL.

### gl-transitions

MIT GLSL wipes (fade, morph, flyeye). Great as ffmpeg `gltransition` if we
shiped libgl. They are 2D A-to-B blends, not explode. Our `light_flash` and
`circle_reveal` primitives cover the same cuts. Skip as a dependency.

### Lottie + LottieFiles

lottie-web MIT, rlottie MIT. Useful for a spark, a toggle, an orb bounce.
LottieFiles "free" is a mix of public and licence-restricted files; we would
have to record each file in LICENCES.md. None of the three reels are Lottie
shows. We can add a `lottie` backend later that paints one JSON over a frame.
Not required to recreate the reels.

### Blender bpy headless

Best honest 3D: particle shatter, glass sphere, phone on a desk. bpy is
GPL-2.0-or-later. Driving Blender as a **subprocess** (like FFmpeg) is the
safe pattern; importing `bpy` into vid_engine would GPL the engine. A future
`BlenderBackend.render_clip` can write a .blend from a primitive id, call
`blender -b -P`, and return an MP4. Too heavy for 30 fps recipe tests in this
PR. Device plates here are Pillow bezels around Netie HTML-style UI.

### FFmpeg xfade / zoompan

Used. Concat of primitive clips, dip-through-white as a colour overlay we draw
ourselves, size recompress in `_enforce_size_budget`, contact sheets, side by
side. `zoompan` Ken Burns looks cheap next to a real pull-back, so
`camera_pullback` is a primitive, not a zoompan filter.

### Natron

GPL node compositor, Python API, OpenFX. Possible, but we would ship a 200 MB
binary and a graph format nobody on the team authors. Skip.

### After Effects + nexrender / aerender (plain answer)

**Not possible on this Linux CI.** After Effects is Windows and macOS only.
`aerender` is the official headless binary; nexrender wraps it with a job
queue. Both require:

- a licensed AE install on the worker (Adobe commercial, not redistributable)
- the worker OS to be Windows or macOS
- `.aep` comps authored per primitive, with footage placeholders

The harness is built so that can be plugged in without rewriting recipes:

1. Each recipe shot names a `primitive` id (`screen_explode`, `implode`, ...).
2. `vid_engine/motion/backend.py` exposes `render_frame` / `render_clip`.
3. `AfterEffectsBackend` currently raises `BackendError` with this paragraph.
4. A future Windows worker implements `render_clip(name, dur, width, height,
   seed, params) -> Path` by POSTing a nexrender job: template `.aep` for that
   primitive, image sequence of the Netie UI plate as footage, seed as a comp
   marker, fetch the MP4.
5. `get_backend("after-effects")` already routes there. Recipes do not change.

Until that box exists, Linux CI uses `numpy`.

## Free assets we will use (commercial OK)

| Kind | Source | Licence | Where |
|---|---|---|---|
| Music beds | Mixkit Free Music | Mixkit Free (commercial web/social, no standalone redistribute) | `vid_engine/audio.py`, cache only |
| SFX (whoosh, impact, riser, spark, ui_tap) | Mixkit Free SFX, with numpy synth fallback | Mixkit Free / CC0 fallback | `vid_engine/sfx.py` |
| Fonts | Inter / Outfit already on the machine; Google Fonts OFL | OFL | not bundled; `geom.load_font` |
| Netie UI | Drawn in `vid_engine/motion/ui.py` from the live product chrome | original | explode / implode / carousel plates |
| Procedural orbs, flashes, waveforms | drawn | CC0 | primitives |

Do not pull: vendor Lottie packs without a row in LICENCES.md, Mixkit Restricted
items, Pexels stills of other products, anyone else's reel frames.

## How a primitive is previewed

```
python -m vid_engine motion preview screen_explode --dur 2.4 -o out/explode.mp4
python -m vid_engine recipe render explode-demo --aspect 16:9 -o out/netie-explode
```

`tests/test_vid_motion.py` renders every primitive at 320x180 for a few frames
and checks that explode/implode frames have directional anisotropy.

## What still looks worse than AE

- Glass refraction and photographic caustics (we grade bloom and chroma in a
  post pass).
- Character animation / mascots (we do not draw a robot).
- Photoreal desk + phone (reel 1 payoff). Mixkit desk plates plus a Netie UI
  overlay stand in.
- Hand-authored easing on every card. Ours is one seeded layout plus expo /
  back-out.

Those gaps are listed again in the PR body. A Windows AE backend, or a Blender
subprocess for two hero shots, is the way to close them without abandoning
Linux CI for the rest of the film.
