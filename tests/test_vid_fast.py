"""Fast unit tests for `vid_engine` and `deck_engine.studio.harness` (no browser, runs in CI `test` job)."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from deck_engine.studio import harness
from vid_engine import audio, compile as compile_mod, floor, intake, presets, qc, spec as spec_mod, structures, style as style_mod

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_DIR = ROOT / "vid_engine" / "examples" / "northgate-refill"


def _make_qr_png(path: Path, size: int = 240) -> Path:
    """Draw a synthetic QR-like image with three 7x7 `1:1:3:1:1` concentric finder squares."""
    arr = np.full((size, size), 255, dtype=np.uint8)
    mod = 8

    def draw_finder(ox: int, oy: int):
        # 7x7 dark, 5x5 white, 3x3 dark -> scanline through center is 1:1:3:1:1
        arr[oy:oy + 7 * mod, ox:ox + 7 * mod] = 0
        arr[oy + mod:oy + 6 * mod, ox + mod:ox + 6 * mod] = 255
        arr[oy + 2 * mod:oy + 5 * mod, ox + 2 * mod:ox + 5 * mod] = 0

    draw_finder(20, 20)
    draw_finder(size - 20 - 7 * mod, 20)
    draw_finder(20, size - 20 - 7 * mod)
    # Add deterministic data modules in center
    rng = np.random.default_rng(42)
    grid = (rng.integers(0, 2, size=(10, 10)) * 255).astype(np.uint8)
    for gy in range(10):
        for gx in range(10):
            y0, x0 = 84 + gy * mod, 84 + gx * mod
            arr[y0:y0 + mod, x0:x0 + mod] = grid[gy, gx]
    Image.fromarray(arr, mode="L").save(path)
    return path


def test_no_remotion_and_core_holds_no_studio_imports():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "remotion" not in req
    core_files = ("__init__.py", "presets.py", "structures.py", "style.py", "spec.py",
                  "audio.py", "floor.py", "compile.py", "render.py", "qc.py", "api.py")
    for name in core_files:
        src = (ROOT / "vid_engine" / name).read_text(encoding="utf-8")
        if name != "qc.py":
            assert "remotion" not in src.lower() or "no remotion" in src.lower(), name
        assert "import remotion" not in src.lower() and "@remotion" not in src.lower(), name
        assert "deck_engine.studio" not in src, f"core module {name} must not import deck_engine.studio (Law 3)"
        assert "OPENVAULT_KEY" not in src or name == "qc.py", f"core module {name} must hold no keys (Law 3)"


def test_shared_harness_candidate_rank_and_repair_loop(tmp_path):
    # Tie-breaker must prefer fewer warnings and higher score when fails are equal
    c_noisy = {"report": {"fails": 1, "warns": 5, "score": 49}, "spec": {"v": 1}}
    c_cleaner = {"report": {"fails": 1, "warns": 1, "score": 49}, "spec": {"v": 2}}
    c_pass = {"report": {"fails": 0, "warns": 0, "score": 100}, "spec": {"v": 3}}
    assert harness.candidate_rank(c_cleaner) < harness.candidate_rank(c_noisy)
    assert harness.candidate_rank(c_pass) < harness.candidate_rank(c_cleaner)

    # Info issues cost 0 points; fails cap score <= 49 and set ok=False
    rep_info = harness.score_report([{"rule": "empty_user_col", "severity": "info", "msg": "filled later"}])
    assert rep_info["ok"] is True and rep_info["score"] == 100 and rep_info["info"] == 1
    rep_fail = harness.score_report([{"rule": "x", "severity": "fail", "msg": "broken"}])
    assert rep_fail["ok"] is False and rep_fail["score"] <= 49

    # Repair loop stops as soon as fails reach 0
    calls = []

    def ask_fn(r, cur):
        calls.append(r)
        return {"v": r + 1}

    def make_fn(sp, r):
        return c_pass if r == 2 else c_cleaner

    best, rounds = harness.repair_loop(c_noisy, max_rounds=3, ask_fn=ask_fn, make_fn=make_fn)
    assert rounds == 2 and best["spec"] == {"v": 3} and calls == [1, 2]


def test_all_packs_keep_4_5_contrast_and_structures_cover_warm_twist_payoff():
    names = set(style_mod.pack_names())
    assert {"apple-reveal", "heartwarming", "deadpan-comedy", "hero-rescue", "behind-the-scenes", "chat-story"} <= names
    for name in names:
        st = style_mod.resolve({"pack": name})
        c = st["colors"]
        assert style_mod.contrast_ratio(c["ink"], c["bg"]) >= 4.5, name
        assert style_mod.contrast_ratio(c["ink"], c["surface"]) >= 4.5, name

    assert set(structures.ARCS) == {"warm", "twist", "payoff"}
    assert set(structures.ORDER) == {"S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"}
    for arc in ("warm", "twist", "payoff"):
        resolved = structures.resolve(arc)
        assert resolved["arc"] == arc
    for sid in structures.ORDER:
        beats = structures.allocate_durations(sid, 24.0)
        assert len(beats) >= 4
        assert abs(sum(b["dur"] for b in beats) - 24.0) < 0.05, sid


def test_presets_cover_required_motion_captions_chat_and_export_ratios():
    assert {"hard_cuts_beat", "logo_swipe", "logo_morph", "scale_slam", "blur_reveal"} <= set(presets.MOTION_PRESETS)
    assert {"clean", "pop", "karaoke", "boxed", "none"} <= set(presets.CAPTION_STYLES)
    assert "chat_conversation" in presets.SCENE_TEMPLATES
    assert presets.SCENE_TEMPLATES["chat_conversation"]["captions_only_default"] is True

    assert set(presets.EXPORT_PRESETS) == {"16:9", "9:16", "4:5"}
    assert (presets.EXPORT_PRESETS["16:9"]["width"], presets.EXPORT_PRESETS["16:9"]["height"]) == (1920, 1080)
    assert (presets.EXPORT_PRESETS["9:16"]["width"], presets.EXPORT_PRESETS["9:16"]["height"]) == (1080, 1920)
    assert (presets.EXPORT_PRESETS["4:5"]["width"], presets.EXPORT_PRESETS["4:5"]["height"]) == (1080, 1350)


def test_conversational_intake_asks_back_then_builds_clean_storyboard_and_spec(tmp_path):
    # Turn 1: brief alone leaves all 6 slots open and asks 6 targeted questions
    st = intake.start_or_turn(message="Make a promo video for Harbor Tea House (fictional example).")
    assert st["ready"] is False
    asked_slots = [q["slot"] for q in st["questions"]]
    assert asked_slots == ["audience", "story", "style", "length", "assets", "claims"]

    # Turn 2: user answers in prose -> settles all 6 slots and builds storyboard + spec
    reply = (
        "Audience: customers on mobile social. "
        "Story: Warm S2 small object carries it. "
        "Style: heartwarming. Length: 24s in 4:5. "
        "Assets: phone chat with captions only, product stage, bf_emma voiceover, Mixkit warm-piano. "
        "Approved claims: Brewed fresh in 4 minutes | Whole leaf oolong | Ready at the pickup shelf"
    )
    st = intake.start_or_turn(st, message=reply)
    assert st["ready"] is True and st["missing"] == []
    sb = st["storyboard"]
    assert sb["structure"] == "S2" and sb["arc"] == "warm" and sb["total_s"] == 24.0

    sp = floor.build_spec(st["normalised"])
    assert spec_mod.validate(sp) == []
    assert sp["meta"]["aspect"] == "4:5"
    assert any(s["template"] == "chat_conversation" and s["captions_only"] is True for s in sp["scenes"])
    rep = qc.review(spec=sp)
    assert rep["ok"] is True and rep["fails"] == 0 and rep["score"] == 100, rep["issues"]

    # Compile across all 3 export presets and verify HyperFrames composition output
    for aspect, (w, h) in (("16:9", (1920, 1080)), ("9:16", (1080, 1920)), ("4:5", (1080, 1350))):
        sp_a = copy.deepcopy(sp)
        sp_a["meta"]["aspect"] = aspect
        comp = compile_mod.compile_composition(sp_a, tmp_path / aspect.replace(":", "x"))
        assert (comp["width"], comp["height"]) == (w, h)
        idx_html = (comp["composition_dir"] / "index.html").read_text(encoding="utf-8")
        assert f'data-width="{w}"' in idx_html and f'data-height="{h}"' in idx_html
        assert "https://" not in idx_html and "http://" not in idx_html  # zero CDN fetches


def test_qc_gate_catches_every_banned_category_and_qr_code(tmp_path):
    good = json.loads((EXAMPLE_DIR / "film.json").read_text(encoding="utf-8"))
    assert qc.review(spec=good)["ok"] is True

    def with_bad_headline(bad_text: str, also_approve: bool = True) -> dict:
        s = copy.deepcopy(good)
        s["scenes"][0]["headline"] = bad_text
        if also_approve:
            s["onscreen_copy"].append(bad_text)
        return s

    # 1. Secrets & personal IDs
    rep = qc.review(spec=with_bad_headline("Key sk-live1234567890abcdef"))
    assert any(i["rule"] == "no_secrets" and i["severity"] == "fail" for i in rep["issues"])
    rep_ic = qc.review(spec=with_bad_headline("ID 900101-14-5521"))
    assert any(i["rule"] == "no_secrets" for i in rep_ic["issues"])

    # 2. Emails
    rep = qc.review(spec=with_bad_headline("Email help@northgate.org"))
    assert any(i["rule"] == "no_emails" and i["severity"] == "fail" for i in rep["issues"])

    # 3. URLs, localhost & bare domains
    for url_leak in ("Visit https://northgate.example/app", "Open localhost:8790", "See northgate.ai now"):
        rep = qc.review(spec=with_bad_headline(url_leak))
        assert any(i["rule"] == "no_urls" and i["severity"] == "fail" for i in rep["issues"]), url_leak

    # 4. Editor UI chrome
    for ui_leak in ("Exported from CapCut", "Timeline in After Effects", "Edit with Framey"):
        rep = qc.review(spec=with_bad_headline(ui_leak))
        assert any(i["rule"] == "no_editor_ui" and i["severity"] == "fail" for i in rep["issues"]), ui_leak

    # 5. Vendor & AI model names
    for model_leak in ("Made with Sora", "Generated in Google Flow", "Powered by Gemini", "Built on Remotion"):
        rep = qc.review(spec=with_bad_headline(model_leak))
        assert any(i["rule"] == "no_vendor_models" and i["severity"] == "fail" for i in rep["issues"]), model_leak

    # 6. Em and en dashes on screen
    for dash_leak in ("Ready \u2014 in 3 minutes", "Monday \u2013 Friday"):
        rep = qc.review(spec=with_bad_headline(dash_leak))
        assert any(i["rule"] == "no_dashes" and i["severity"] == "fail" for i in rep["issues"]), dash_leak

    # 7. Unapproved claim (not verbatim in onscreen_copy) and 'up to' inflation
    rep_unapproved = qc.review(spec=with_bad_headline("Guaranteed 10x faster refills", also_approve=False))
    assert any(i["rule"] == "verbatim_claims" and i["severity"] == "fail" for i in rep_unapproved["issues"])
    rep_upto = qc.review(spec=with_bad_headline("Save up to 50% today", also_approve=True))
    assert any(i["rule"] == "verbatim_claims" and i["severity"] == "fail" for i in rep_upto["issues"])

    # 8. QR codes in assets & frames (pure-Python 1:1:3:1:1 finder detector + zbarimg)
    qr_img = _make_qr_png(tmp_path / "qr.png")
    assert qc.detect_qr_in_image(qr_img) is not None
    clean_img = tmp_path / "clean.png"
    Image.new("RGB", (320, 180), (15, 23, 42)).save(clean_img)
    assert qc.detect_qr_in_image(clean_img) is None

    sp_qr = copy.deepcopy(good)
    sp_qr["assets"] = [{"id": "a1", "src": "qr.png", "licence": "own"}]
    rep_qr = qc.review(spec=sp_qr, base_dir=tmp_path)
    assert any(i["rule"] == "no_qr_codes" and i["severity"] == "fail" for i in rep_qr["issues"])

    # 9. Banned TTS voices refused
    with pytest.raises(ValueError, match="banned"):
        audio.validate_voice("edge-tts", "Hello world.")
    with pytest.raises(ValueError, match="dashes"):
        audio.validate_voice("bf_emma", "Hello \u2014 world.")


def test_example_and_estate_docs_are_fictional_and_laptop_ascii():
    ex_spec = json.loads((EXAMPLE_DIR / "film.json").read_text(encoding="utf-8"))
    assert spec_mod.validate(ex_spec) == []
    assert "fictional" in json.dumps(ex_spec).lower()
    conv = json.loads((EXAMPLE_DIR / "conversation.json").read_text(encoding="utf-8"))
    assert len(conv["turn_1_questions"]) == 6
    assert 20.0 <= conv["storyboard"]["total_s"] <= 30.0

    # Law 6: estate documents use laptop-ASCII punctuation (no em/en dash, curly quotes, or Unicode arrows)
    bad_glyphs = re.compile(r"[\u2013\u2014\u2018\u2019\u201c\u201d\u2190\u2192]")
    for doc_rel in ("vid_engine/director.md", "docs/VID-ENGINE.md", "docs/VIDEO-LEARNING-LOG.md",
                    "CLAUDE.md", "README.md", "LICENCES.md"):
        p = ROOT / doc_rel
        if p.is_file():
            txt = p.read_text(encoding="utf-8")
            m = bad_glyphs.search(txt)
            assert m is None, f"{doc_rel} contains non-ASCII punctuation {m.group(0)!r} at pos {m.start()}"
