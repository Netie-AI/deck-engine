"""Motion harness: primitives, onset snap, recipes, QC extras. Fast, no 1080p film render."""
from __future__ import annotations

import copy
import json
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from vid_engine import planner, presets, qc, spec as spec_mod
from vid_engine.motion import backend, onsets, primitives, recipes as recipes_mod
from vid_engine.motion.assemble import render_primitive_clip, side_by_side

ROOT = Path(__file__).resolve().parents[1]


def _mono_wav(path: Path, dur_s: float = 4.0, sr: int = 22050, hits: list[float] | None = None) -> Path:
    n = int(dur_s * sr)
    t = np.arange(n, dtype=np.float32) / float(sr)
    sig = 0.04 * np.sin(2.0 * np.pi * 220.0 * t)
    for h in hits or (0.40, 1.20, 2.00, 2.80):
        dt = np.maximum(0.0, t - h)
        sig += 0.55 * np.sin(2.0 * np.pi * 90.0 * dt) * np.exp(-18.0 * dt) * (t >= h)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(np.clip(sig, -0.95, 0.95).astype(np.float32).__mul__(32767).astype("<i2").tobytes())
    return path


def test_every_primitive_is_deterministic_and_previewable(tmp_path):
    names = [p["id"] for p in primitives.catalog()]
    required = {
        "screen_explode", "implode", "light_flash", "text_shatter", "wordmark_slam",
        "camera_pullback", "circle_reveal", "card_pill_morph", "orb_morph",
        "panel_3d", "carousel_3d", "stagger_list", "waveform_ring", "kinetic_type",
        "button_spark", "speed_ramp", "hold_ui", "live_plate", "photo_collage",
    }
    assert required <= set(names)
    w, h = 320, 180
    for name in names:
        a = primitives.render_frame(name, 0.20, 1.2, w, h, seed=7, text="Netie", ui_kind="ledger")
        b = primitives.render_frame(name, 0.20, 1.2, w, h, seed=7, text="Netie", ui_kind="ledger")
        assert a.size == (w, h) and a.mode == "RGBA"
        assert list(a.convert("RGB").tobytes())[:120] == list(b.convert("RGB").tobytes())[:120], name
        clip = tmp_path / f"{name}.mp4"
        render_primitive_clip(name, 0.40, w, h, 12, clip, seed=7, params={"text": "Netie", "ui_kind": "ledger"})
        assert clip.is_file() and clip.stat().st_size > 400


def test_explode_implode_carry_directional_blur():
    w, h = 480, 270
    ex = primitives.render_frame("screen_explode", 0.22, 1.6, w, h, seed=11, n=18, burst_s=0.28)
    im = primitives.render_frame("implode", 0.18, 1.4, w, h, seed=11, n=16, rush_s=0.22)
    tmp = Path("/tmp")
    p1, p2 = tmp / "ex_blur.jpg", tmp / "im_blur.jpg"
    ex.convert("RGB").save(p1, quality=90)
    im.convert("RGB").save(p2, quality=90)
    assert qc._anisotropy(p1) >= 1.15
    assert qc._anisotropy(p2) >= 1.15


def test_onset_snap_locks_cuts_inside_80ms(tmp_path):
    wav = _mono_wav(tmp_path / "hits.wav", dur_s=6.0, hits=[1.00, 2.50, 4.00])
    info = onsets.detect_onsets(wav, duration_s=6.0)
    assert info["n"] >= 3
    spec = {
        "kind": "film",
        "meta": {"aspect": "16:9", "fps": 30, "lang": "en"},
        "scenes": [
            {"id": "a", "dur": 1.04, "template": "stage_plate", "motion": "blur_reveal", "transition": "cut"},
            {"id": "b", "dur": 1.48, "template": "stage_plate", "motion": "blur_reveal", "transition": "cut"},
            {"id": "c", "dur": 1.52, "template": "stage_plate", "motion": "blur_reveal", "transition": "cut"},
        ],
    }
    snapped = onsets.snap_spec_to_onsets(spec, info["onsets"])
    acc = 0.0
    cuts = []
    for sc in snapped["scenes"][:-1]:
        acc = round(acc + float(sc["dur"]), 3)
        cuts.append(acc)
    offs = onsets.cut_onset_offsets(cuts, info["onsets"])
    assert min(offs) <= onsets.ONSET_WINDOW_S
    issues = qc.check_onset_sync(cuts, info["onsets"])
    assert not any(i["severity"] == "fail" for i in issues)


def test_recipes_validate_and_carry_netie_copy_not_vendor_copy():
    for name in ("launch-vo-kinetic", "explode-demo", "agent-ui-showcase"):
        rec = recipes_mod.load_recipe(name)
        total = sum(float(s["dur"]) for s in rec["shots"])
        assert 35.0 <= total <= 50.0, (name, total)
        sp = recipes_mod.recipe_to_spec(rec, aspect="16:9")
        assert spec_mod.validate(sp) == [], spec_mod.validate(sp)
        blob = json.dumps(sp)
        assert "Holo" not in blob and "Claude" not in blob and "Evey" not in blob and "tryholo" not in blob
        assert "Do more. Hire less." in blob
        assert "up to" not in blob.lower()
        assert "Dramatised story with sample data" in blob
        assert "Concept film, not affiliated" in blob
        assert sp["captions"]["enabled"] is False
        social = recipes_mod.recipe_to_spec(rec, aspect="4:5")
        assert social["meta"]["social_cut"] is True
        assert social["scenes"][0]["template"] != "end_card"
        assert social["scenes"][-1]["template"] != "end_card"
        rep = qc.review(spec=social)
        assert rep["ok"] is True, (name, [i for i in rep["issues"] if i["severity"] == "fail"])


def test_planner_marks_onset_sync_not_beat_grid():
    plan = planner.plan_film({"brief": "Netie workers back office", "tone": "apple-drop", "target_s": 40.0})
    assert plan["onset_sync"]["window_s"] == 0.080
    assert plan["onset_sync"]["lock"] == "onsets_not_beats"
    sp = planner.plan_to_film_spec(plan, aspect="4:5")
    assert sp["meta"]["onset_sync"] is True


def test_carousel_fills_the_frame_not_a_wedge():
    im = primitives.render_frame("carousel_3d", 0.55, 1.4, 640, 360, seed=7, n=4)
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    lum = arr.mean(axis=2)
    col_hit = (lum > 90).any(axis=0)
    frac = float(col_hit.sum()) / float(arr.shape[1])
    assert frac >= 0.55, frac
    row_hit = (lum > 90).any(axis=1)
    assert float(row_hit.sum()) / float(arr.shape[0]) >= 0.35


def test_hold_ui_fills_sixty_percent_width():
    im = primitives.render_frame("hold_ui", 0.6, 1.2, 640, 360, seed=3, ui_kind="ledger")
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    lum = arr.mean(axis=2)
    col_hit = (lum > 55).any(axis=0)
    frac = float(col_hit.sum()) / float(arr.shape[1])
    assert 0.50 <= frac <= 0.95, frac


def test_ae_backend_is_stub_numpy_is_ready():
    ids = {b["id"]: b for b in backend.available_backends()}
    assert ids["numpy"]["ready"] is True
    assert ids["after-effects"]["ready"] is False
    be = backend.get_backend("after-effects")
    try:
        be.render_frame("light_flash", 0.1, 1.0, 64, 64)
        raise AssertionError("AE backend should raise on Linux")
    except backend.BackendError as e:
        assert "Linux" in str(e)
    img = backend.get_backend("numpy").render_frame("light_flash", 0.1, 0.4, 64, 36, seed=1)
    assert img.size == (64, 36)


def test_qc_dropped_frames_motion_blur_onset_and_size(tmp_path):
    clip = tmp_path / "ex.mp4"
    render_primitive_clip("screen_explode", 0.8, 320, 180, 12, clip, seed=3, params={"n": 12})
    issues = qc.check_dropped_and_black_frames(clip, expected_fps=12, expected_dur=0.8)
    assert not any(i["rule"] == "dropped_frames" and i["severity"] == "fail" for i in issues)
    frames = []
    img = primitives.render_frame("screen_explode", 0.24, 0.8, 320, 180, seed=3, n=14)
    fp = tmp_path / "f.jpg"
    img.convert("RGB").save(fp)
    frames.append(fp)
    spec = {"scenes": [{"primitive": "screen_explode", "dur": 0.8}]}
    mb = qc.check_motion_blur(spec, frames, sample_fps=12)
    assert not any(i["severity"] == "fail" for i in mb)
    far = qc.check_onset_sync([1.0, 2.0, 3.0], [0.0, 5.0])
    assert any(i["rule"] == "onset_sync" and i["severity"] == "fail" for i in far)


def test_side_by_side_sheet(tmp_path):
    a = tmp_path / "a.mp4"
    b = tmp_path / "b.mp4"
    render_primitive_clip("light_flash", 0.6, 320, 180, 12, a, seed=1)
    render_primitive_clip("orb_morph", 0.6, 320, 180, 12, b, seed=2)
    out = tmp_path / "pair.jpg"
    side_by_side(a, b, [0.1, 0.3], out, width=160)
    assert out.is_file() and Image.open(out).size[0] >= 160


def test_no_remotion_in_motion_tree():
    motion_root = ROOT / "vid_engine" / "motion"
    for p in motion_root.rglob("*.py"):
        src = p.read_text(encoding="utf-8").lower()
        assert "import remotion" not in src and "@remotion" not in src
    docs = [
        ROOT / "vid_engine" / "docs" / "motion-tools.md",
        ROOT / "vid_engine" / "docs" / "recreate-a-reel.md",
    ]
    bad = __import__("re").compile(r"[\u2013\u2014\u2018\u2019\u201c\u201d\u2190\u2192]")
    for d in docs:
        txt = d.read_text(encoding="utf-8")
        m = bad.search(txt)
        assert m is None, f"{d} {m.group(0)!r}"


def test_text_on_light_stage_beats_wcag(tmp_path):
    im = primitives.render_frame("kinetic_type", 0.8, 1.2, 640, 360, seed=3,
                                 text="Keeping up?", stage="light", color="gradient")
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    # Centre band should be dark type, not yellow-cyan on white.
    band = arr[140:220, 80:560]
    fg = band.reshape(-1, 3)[band.reshape(-1, 3).mean(axis=1) < 80].mean(axis=0)
    bg = band.reshape(-1, 3)[band.reshape(-1, 3).mean(axis=1) > 160].mean(axis=0)
    assert qc.contrast_ratio_rgb(tuple(fg), tuple(bg)) >= 4.5
    fp = tmp_path / "kt.jpg"
    im.convert("RGB").save(fp, quality=92)
    issues = qc.check_frame_text_contrast([fp], sample_fps=1.0)
    assert not any(i["severity"] == "fail" for i in issues), issues


def test_dead_and_frozen_qc(tmp_path):
    from vid_engine.motion.assemble import render_primitive_clip
    clip = tmp_path / "hold.mp4"
    render_primitive_clip("hold_ui", 1.6, 320, 180, 12, clip, seed=3, params={"ui_kind": "ledger"})
    issues = qc.check_dead_and_frozen(clip, spec={"scenes": [{"dur": 1.6, "primitive": "hold_ui"}]}, fps=8)
    assert not any(i["rule"] == "dead_frame" and i["severity"] == "fail" for i in issues)
    assert not any(i["rule"] == "frozen_hold" and i["severity"] == "fail" for i in issues)


def test_hold_ui_rows_tick_over_time():
    a = primitives.render_frame("hold_ui", 0.20, 2.4, 480, 270, seed=3, ui_kind="extract")
    b = primitives.render_frame("hold_ui", 1.40, 2.4, 480, 270, seed=3, ui_kind="extract")
    mae = float(np.mean(np.abs(
        np.asarray(a.convert("L"), dtype=np.float32) - np.asarray(b.convert("L"), dtype=np.float32)
    )))
    assert mae > 4.0, mae


def test_extract_chips_beat_wcag(tmp_path):
    im = primitives.render_frame("hold_ui", 1.0, 1.2, 640, 360, seed=3, ui_kind="extract")
    fp = tmp_path / "ex.jpg"
    im.convert("RGB").save(fp, quality=92)
    issues = qc.check_frame_text_contrast([fp], sample_fps=1.0)
    assert not any(i["severity"] == "fail" for i in issues), issues


def test_live_plate_has_no_smear_filter():
    src = (ROOT / "vid_engine" / "motion" / "primitives.py").read_text(encoding="utf-8")
    assert "_scrub_urls" not in src
    assert "No smear" in src


def test_photo_collage_is_3d_not_rotate_fan():
    src = (ROOT / "vid_engine" / "motion" / "primitives.py").read_text(encoding="utf-8")
    fn = src.split("def photo_collage", 1)[1].split("def payoff_counter", 1)[0]
    assert "paste_card" in fn
    assert ".rotate(" not in fn
    a = primitives.render_frame("photo_collage", 0.20, 1.8, 480, 270, seed=5)
    b = primitives.render_frame("photo_collage", 1.20, 1.8, 480, 270, seed=5)
    mae = float(np.mean(np.abs(
        np.asarray(a.convert("L"), dtype=np.float32) - np.asarray(b.convert("L"), dtype=np.float32)
    )))
    assert mae > 8.0, mae


def test_text_shatter_keeps_word_readable():
    im = primitives.render_frame("text_shatter", 0.10, 2.4, 640, 360, seed=3,
                                 text="Keeping up?", stage="paper")
    arr = np.asarray(im.convert("L"), dtype=np.float32)
    assert arr.std() > 12.0
    # Must not be a tunnel of edge-on slabs this early.
    fp = Path("/tmp") / "shatter_keep.jpg"
    im.convert("RGB").save(fp, quality=90)
    assert not qc._is_stretched_slab(fp)


def test_photo_collage_stays_under_sixty_deg():
    src = (ROOT / "vid_engine" / "motion" / "geom.py").read_text(encoding="utf-8")
    assert "60.0" in src.split("def card_quad", 1)[1].split("def paste_card", 1)[0]
    im = primitives.render_frame("photo_collage", 0.80, 1.8, 640, 360, seed=5,
                                 text="The desk, the files")
    fp = Path("/tmp") / "collage_r5.jpg"
    im.convert("RGB").save(fp, quality=90)
    assert not qc._is_stretched_slab(fp)


def test_panel_3d_fills_the_frame():
    im = primitives.render_frame("panel_3d", 0.40, 2.0, 640, 360, seed=3, ui_kind="extract")
    arr = np.asarray(im.convert("L"), dtype=np.float32)
    hh, ww = arr.shape
    center = arr[int(hh * 0.15):int(hh * 0.85), int(ww * 0.12):int(ww * 0.88)]
    bg = float(np.median(np.concatenate([arr[:6, :].ravel(), arr[-6:, :].ravel()])))
    gy, gx = np.gradient(center)
    mag = np.hypot(gx, gy)
    hit = (np.abs(center - bg) > 12.0) | (mag > 5.0)
    ys, xs = np.where(hit)
    cover = float((xs.max() - xs.min() + 1) * (ys.max() - ys.min() + 1)) / float(center.size)
    assert cover >= 0.40, cover


def test_live_plate_subline_is_not_a_black_bar():
    im = primitives.render_frame(
        "live_plate", 0.6, 1.2, 640, 360, seed=3,
        footage_id="mk-308",
        subline="Dramatised story with sample data\nConcept film, not affiliated",
    )
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    band = arr[int(arr.shape[0] * 0.82):, int(arr.shape[1] * 0.35):int(arr.shape[1] * 0.65)]
    assert float(band.mean()) > 40.0
    # Disclaimer chip is cream, not a solid near-black redaction.
    chip = arr[int(arr.shape[0] * 0.88):, :int(arr.shape[1] * 0.28)]
    assert float(chip.mean()) > 80.0


def test_live_plate_hides_laptop_address_bar():
    im = primitives.render_frame("live_plate", 0.4, 1.4, 640, 360, seed=3,
                                 footage_id="mk-308")
    fp = Path("/tmp") / "mk308_crop.jpg"
    im.convert("RGB").save(fp, quality=90)
    assert not qc._is_stretched_slab(fp)
    from vid_engine.qc import _run_nice
    if __import__("shutil").which("tesseract"):
        tsv = (_run_nice(["tesseract", str(fp), "-", "--psm", "6"],
                         env_extra={"OMP_THREAD_LIMIT": "1"}).stdout or "").lower()
        assert "http" not in tsv and "www." not in tsv
        assert "docs.google" not in tsv and "tryholo" not in tsv


def test_card_quad_caps_at_sixty_deg():
    q = primitives.geom.card_quad(400, 220, 240, 140, yaw=2.4, pitch=1.8, z=0.2, focal=0.3)
    xs = [p[0] for p in q]
    ys = [p[1] for p in q]
    ww = max(xs) - min(xs)
    hh = max(ys) - min(ys)
    assert ww >= 240 * 0.40
    assert hh >= 140 * 0.40
    # Aspect change vs the source card stays under ~2x.
    src_ar = 240 / 140
    dst_ar = ww / max(1.0, hh)
    assert max(src_ar / dst_ar, dst_ar / src_ar) <= 2.15


def test_glyph_line_uses_font_advances():
    font = primitives.geom.load_font(48, bold=True)
    word = primitives._glyph_line("Keeping up?", font, (8, 8, 10))
    expect = int(round(font.getlength("Keeping up?"))) + 6
    assert abs(word.width - expect) <= 16
    assert word.width > font.size * 4


def test_qc_stretched_slab_and_caption_ocr(tmp_path):
    good = primitives.render_frame("photo_collage", 0.9, 1.8, 640, 360, seed=5,
                                   text="The desk, the files")
    fp = tmp_path / "good.jpg"
    good.convert("RGB").save(fp, quality=90)
    assert not qc._is_stretched_slab(fp)
    clip = tmp_path / "keep.mp4"
    from vid_engine.motion.assemble import render_primitive_clip
    render_primitive_clip(
        "kinetic_type", 0.9, 640, 360, 12, clip, seed=3,
        params={"text": "Keeping up?", "stage": "light"},
    )
    spec = {"scenes": [{"primitive": "kinetic_type", "dur": 0.9,
                        "headline": "Keeping up?",
                        "visual": {"params": {"text": "Keeping up?"}}}]}
    issues = qc.check_caption_ocr(clip, spec=spec)
    assert not any(i["severity"] == "fail" for i in issues), issues
    issues2 = qc.check_stretched_slabs(clip, spec=spec, fps=4.0)
    assert not any(i["severity"] == "fail" for i in issues2), issues2


def test_wordmark_keeps_full_word_and_subtle_ca():
    from vid_engine.qc import _run_nice
    for t in (0.20, 0.90, 1.70):
        im = primitives.render_frame("wordmark_slam", t, 2.2, 640, 360, seed=3, text="Netie")
        arr = np.asarray(im.convert("L"), dtype=np.float32)
        ink = arr > 140
        ys, xs = np.where(ink)
        assert xs.size > 80, t
        left = float(xs.min()) / 640.0
        right = float(xs.max()) / 640.0
        assert left >= 0.12, (t, left)
        assert right <= 0.88, (t, right)
        fp = Path("/tmp") / f"wm_{int(t * 100)}.jpg"
        im.convert("RGB").save(fp, quality=92)
        if __import__("shutil").which("tesseract"):
            tsv = (_run_nice(["tesseract", str(fp), "-", "--psm", "7"],
                             env_extra={"OMP_THREAD_LIMIT": "1"}).stdout or "").lower()
            assert "netie" in tsv.replace(" ", ""), (t, tsv)


def test_text_shatter_stack_fills_width():
    im = primitives.render_frame("text_shatter", 1.20, 2.4, 640, 360, seed=3,
                                 text="Keeping up?", stage="paper")
    arr = np.asarray(im.convert("L"), dtype=np.float32)
    hh, ww = arr.shape
    bg = float(np.median(np.concatenate([arr[:6, :].ravel(), arr[-6:, :].ravel()])))
    gy, gx = np.gradient(arr)
    mag = np.hypot(gx, gy)
    hit = (np.abs(arr - bg) > 14.0) | (mag > 6.0)
    ys, xs = np.where(hit)
    assert xs.size > 40
    cover_w = float(xs.max() - xs.min() + 1) / float(ww)
    assert cover_w >= 0.55, cover_w


def test_photo_collage_uses_three_panels():
    src = (ROOT / "vid_engine" / "motion" / "primitives.py").read_text(encoding="utf-8")
    fn = src.split("def photo_collage", 1)[1].split("def payoff_counter", 1)[0]
    assert "n = 3" in fn
    assert "GaussianBlur" in fn


@pytest.fixture
def laptop(monkeypatch):
    """A drawn laptop on a desk in place of the stock clip: the placing of the screen is what is tested, not a download."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (1280, 720), (84, 78, 72, 255))
    d = ImageDraw.Draw(im)
    d.polygon([(262, 92), (786, 104), (768, 466), (248, 450)], fill=(16, 16, 18, 255))          # lid with a black bezel
    d.polygon([(282, 112), (764, 122), (750, 408), (270, 394)], fill=(214, 222, 230, 255))      # the glass
    d.polygon([(248, 454), (768, 470), (900, 620), (150, 600)], fill=(74, 74, 78, 255))         # keyboard and palm rest
    monkeypatch.setattr(primitives, "_footage_frame", lambda cid, t: im.copy())
    primitives._LCD_TRACK.clear()
    yield im
    primitives._LCD_TRACK.clear()


def test_live_plate_pins_netie_and_drops_dark_chip(laptop):
    im = primitives.render_frame(
        "live_plate", 0.50, 1.4, 960, 540, seed=3,
        footage_id="mk-308", ui_kind="ledger",
        text="So while you focus",
    )
    fp = Path("/tmp") / "mk308_pin.jpg"
    im.convert("RGB").save(fp, quality=92)
    from vid_engine.qc import _run_nice
    if __import__("shutil").which("tesseract"):
        tsv = (_run_nice(["tesseract", str(fp), "-", "--psm", "6"],
                         env_extra={"OMP_THREAD_LIMIT": "1"}).stdout or "").lower()
        assert "http" not in tsv and "www." not in tsv
        assert "docs.google" not in tsv
        joined = " ".join(tsv.split())
        assert "so while you focus" not in joined
        assert "send me a link" not in joined


def test_live_plate_ui_stays_inside_lcd(laptop):
    on_glass = primitives.detect_lcd_quad(laptop)
    assert on_glass and abs(on_glass[0][0] - 282) < 14 and abs(on_glass[2][1] - 408) < 14, on_glass
    primitives._LCD_TRACK.clear()
    im = primitives.render_frame(
        "live_plate", 0.55, 1.6, 960, 540, seed=3,
        footage_id="mk-308", ui_kind="ledger",
    )
    fp = Path("/tmp") / "mk308_inside.jpg"
    im.convert("RGB").save(fp, quality=92)
    assert not qc._ui_spills_onto_chassis(fp)
    slipped = Path("/tmp") / "mk308_slipped.jpg"           # the same screen a hand lower, on the keyboard: the check must see it
    low = im.convert("RGB")
    low.paste(im.convert("RGB").crop((210, 80, 640, 340)), (210, 250))
    low.save(slipped, quality=92)
    assert qc._ui_spills_onto_chassis(slipped)
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    orange = (r > 180) & (g > 85) & (g < 200) & (b < 130) & (r > g + 25)
    ys, xs = np.where(orange)
    assert xs.size > 40
    # Orange bars must sit on the glass, not the palm rest / right-side air.
    assert float(ys.max()) / 540.0 < 0.70, ys.max()
    assert float(xs.max()) / 960.0 < 0.68, xs.max()
    still = primitives._footage_frame("mk-308", 0.55)
    assert still is not None
    quad = primitives.detect_lcd_quad(still)
    assert quad is not None and primitives._quad_ok(quad, still.size[0], still.size[1])
    ww = max(p[0] for p in quad) - min(p[0] for p in quad)
    assert ww / still.size[0] < 0.55


def test_wordmark_keeps_moving_after_slam():
    a = primitives.render_frame("wordmark_slam", 1.55, 2.2, 640, 360, seed=3, text="Netie")
    b = primitives.render_frame("wordmark_slam", 2.05, 2.2, 640, 360, seed=3, text="Netie")
    mae = float(np.mean(np.abs(
        np.asarray(a.convert("L"), dtype=np.float32) - np.asarray(b.convert("L"), dtype=np.float32)
    )))
    assert mae > 0.90, mae


def test_catalog_lists_recipes_and_primitives():
    from vid_engine.api import catalog_payload
    cat = catalog_payload()
    ids = {r["id"] for r in cat["recipes"]}
    assert {"launch-vo-kinetic", "explode-demo", "agent-ui-showcase"} <= ids
    prims = {p["id"] for p in cat["motion_primitives"]}
    assert "screen_explode" in prims and "implode" in prims
    assert "live_plate" in prims and "photo_collage" in prims
    assert any(b["id"] == "numpy" for b in cat["motion_backends"])
    assert any(b["id"] == "webgl" for b in cat["motion_backends"])
