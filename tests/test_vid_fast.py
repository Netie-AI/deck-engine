"""Fast unit tests for `vid_engine` Voice-First Multi-Mode Director Pipeline & `deck_engine.studio.harness` (no browser/ffmpeg)."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from deck_engine.studio import harness
from vid_engine import (
    audio,
    compile as compile_mod,
    floor,
    footage,
    lipsync,
    nl_edit,
    pacing,
    planner,
    qc,
    sfx as sfx_mod,
    spec as spec_mod,
    tempo,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_R1 = ROOT / "vid_engine" / "examples" / "northgate-refill"
EXAMPLE_R2 = ROOT / "vid_engine" / "examples" / "bunga-pagi-roasters"
EXAMPLE_VF = ROOT / "vid_engine" / "examples" / "pelita-maths-studio"


def _make_qr_png(path: Path, size: int = 240) -> Path:
    """Draw a synthetic QR-like image with three 7x7 `1:1:3:1:1` concentric finder squares."""
    arr = np.full((size, size), 255, dtype=np.uint8)
    mod = 8

    def draw_finder(ox: int, oy: int):
        arr[oy:oy + 7 * mod, ox:ox + 7 * mod] = 0
        arr[oy + mod:oy + 6 * mod, ox + mod:ox + 6 * mod] = 255
        arr[oy + 2 * mod:oy + 5 * mod, ox + 2 * mod:ox + 5 * mod] = 0

    draw_finder(20, 20)
    draw_finder(size - 20 - 7 * mod, 20)
    draw_finder(20, size - 20 - 7 * mod)
    rng = np.random.default_rng(42)
    grid = (rng.integers(0, 2, size=(10, 10)) * 255).astype(np.uint8)
    for gy in range(10):
        for gx in range(10):
            y0, x0 = 84 + gy * mod, 84 + gx * mod
            arr[y0:y0 + mod, x0:x0 + mod] = grid[gy, gx]
    Image.fromarray(arr, mode="L").save(path)
    return path


def test_no_remotion_no_wav2lip_no_hunyuan_and_core_holds_no_studio_imports():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "remotion" not in req and "hunyuan" not in req and "wav2lip" not in req
    core_files = ("__init__.py", "presets.py", "structures.py", "style.py", "spec.py", "pacing.py",
                  "lipsync.py", "planner.py", "footage.py", "sfx.py", "tempo.py", "nl_edit.py",
                  "audio.py", "floor.py", "compile.py", "render.py", "qc.py", "api.py")
    for name in core_files:
        src = (ROOT / "vid_engine" / name).read_text(encoding="utf-8")
        assert "import remotion" not in src.lower() and "@remotion" not in src.lower(), name
        assert "deck_engine.studio" not in src, f"core module {name} must not import deck_engine.studio (Law 3)"
        assert "OPENVAULT_KEY" not in src or name == "qc.py", f"core module {name} must hold no keys (Law 3)"


def test_pacing_corpus_distributions_subtitles_and_chat_reading():
    corpus = pacing.load_corpus()
    assert len(corpus["films"]) == 20
    # Verify warm Asian brand films AND Apple/Google/Nike spots are in the measured 20-film corpus
    brands = {f["brand"] for f in corpus["films"]}
    assert {"Tokyo Gas", "Thai Life Insurance", "Petronas", "Gov.sg / MCI Singapore", "Apple", "Google", "Nike"} <= brands
    assert 130.0 <= pacing.VO_WPM_TARGET <= 148.0
    assert 0.18 <= pacing.QUICK_TURN_GAP_MEDIAN_S <= 0.32
    assert 0.58 <= pacing.REFLECTIVE_TURN_GAP_MEDIAN_S <= 0.85
    assert 1.00 <= pacing.PRE_TWIST_PAUSE_MEDIAN_S <= 1.50
    assert -10.0 <= pacing.MUSIC_DUCK_TARGET_DB <= -8.0

    # Varied turn-taking gaps (quick turn < sentence pause < reflective turn < reveal pause)
    assert pacing.pause_for_transition("quick_turn", 0) < pacing.pause_for_transition("sentence", 0)
    assert pacing.pause_for_transition("sentence", 0) < pacing.pause_for_transition("reflective_turn", 0)
    assert pacing.pause_for_transition("reflective_turn", 0) < pacing.pause_for_transition("reveal_pause", 0)

    # Chat scene reading rate (~3.5 wps + 0.85s beat per bubble)
    msgs = [{"text": "Can Aiman join Saturday's make-up class?"}, {"text": "Seat confirmed. Worksheet ready."}]
    assert pacing.chat_reading_duration_s(msgs) >= 4.2

    # Subtitle rules: max 2 lines, <= 17 cps, >= 1.0s min duration, >= 0.084s inter-caption gap
    words = [
        {"w": "Wait,", "s": 0.25, "e": 0.45, "speaker": "@Harun"},
        {"w": "why", "s": 0.55, "e": 0.72, "speaker": "@Harun"},
        {"w": "did", "s": 0.74, "e": 0.90, "speaker": "@Harun"},
        {"w": "that", "s": 0.92, "e": 1.12, "speaker": "@Harun"},
        {"w": "flatten?", "s": 1.14, "e": 1.55, "speaker": "@Harun"},
        {"w": "Yes.", "s": 2.10, "e": 2.32, "speaker": "@Danish"},  # short 0.22s word must still hold >= 1.0s!
    ]
    subs = pacing.build_subtitles_from_words(words, total_dur=8.0, aspect="4:5", forbidden_windows=[(6.0, 8.0)])
    assert len(subs) == 2
    for i, ev in enumerate(subs):
        assert ev["dur"] >= 1.0
        assert len(ev["lines"]) <= 2
        assert ev["cps"] <= 17.0
        assert ev["e"] <= 6.0  # respects forbidden clean_slogan window
        if i + 1 < len(subs):
            assert subs[i + 1]["s"] - ev["e"] >= 0.08


def test_shared_harness_candidate_rank_and_repair_loop():
    c_noisy = {"report": {"fails": 1, "warns": 5, "score": 49}, "spec": {"v": 1}}
    c_cleaner = {"report": {"fails": 1, "warns": 1, "score": 49}, "spec": {"v": 2}}
    c_pass = {"report": {"fails": 0, "warns": 0, "score": 100}, "spec": {"v": 3}}
    assert harness.candidate_rank(c_cleaner) < harness.candidate_rank(c_noisy)
    assert harness.candidate_rank(c_pass) < harness.candidate_rank(c_cleaner)

    rep_info = harness.score_report([{"rule": "empty_user_col", "severity": "info", "msg": "filled later"}])
    assert rep_info["ok"] is True and rep_info["score"] == 100 and rep_info["info"] == 1

    calls = []
    best, rounds = harness.repair_loop(
        c_noisy, max_rounds=3,
        ask_fn=lambda r, _cur: (calls.append(r) or {"v": r + 1}),
        make_fn=lambda _sp, r: c_pass if r == 2 else c_cleaner,
    )
    assert rounds == 2 and best["spec"] == {"v": 3} and calls == [1, 2]


def test_voice_first_planner_multi_mode_escalation_and_non_coffee_default(tmp_path):
    hist = tmp_path / "tone_history.json"
    seen_tones = []
    for _ in range(4):
        p = planner.plan_film("A warm SEA pottery studio film for Tanah & Kiln Workshop", history_path=hist)
        seen_tones.append(p["tone"]["picked"])
    assert len(set(seen_tones)) == 4
    assert all(seen_tones[i] != seen_tones[i + 1] for i in range(3))

    # Default unprompted world is NOT coffee -- defaults to Pelita Maths Studio (`tuition_workshop`)
    plan = planner.plan_film({"tone": "warm", "target_s": 48.0})
    assert plan["voice_first"] is True
    assert plan["research"]["domain_world"] == "tuition_workshop"
    assert "coffee" not in plan["title"].lower()
    assert plan["slogan"] == "Do more. Hire less."
    assert plan["disclaimers"]["concept_label"] == "Concept film, not affiliated"
    assert plan["disclaimers"]["dramatised_label"] == "Dramatised story with sample data"

    # Mixes all 4 required modes (`dialogue`, `vo`, `ambient`, `chat`) + 2-shot `vo_group` + 3-beat calm ending!
    modes = {s["speech_mode"] for s in plan["shots"]}
    assert {"dialogue", "vo", "ambient", "chat"} <= modes
    assert sum(1 for s in plan["shots"] if s.get("vo_group") == "VG_TWIST") == 2
    assert [s.get("ending_role") for s in plan["shots"][-3:]] == ["calm_payoff", "clean_slogan", "label_frame"]

    # Verify visual scale escalation curve: setup average energy < twist average energy < peak payoff energy
    setup_e = np.mean([s["energy"] for s in plan["shots"] if s["act"] in ("hook", "setup")])
    twist_e = np.mean([s["energy"] for s in plan["shots"] if s["act"] == "layered_twist"])
    peak_payoff_e = max(s["energy"] for s in plan["shots"] if s["act"] == "payoff")
    assert setup_e < twist_e < peak_payoff_e

    md = planner.render_director_md(plan)
    assert "Storyboard Energy & Visual Scale Curve" in md and "## 3. Character Bible" in md and "## 5. Shot List" in md

    for aspect in ("4:5", "16:9", "9:16"):
        sp = planner.plan_to_film_spec(plan, aspect=aspect)
        assert spec_mod.validate(sp) == [], aspect
        assert spec_mod.check_fields(sp) == [], aspect
        rep = qc.review(spec=sp)
        assert rep["ok"] is True and rep["fails"] == 0 and rep["score"] == 100, (aspect, rep["issues"])


def test_multi_character_casting_lipsync_licence_and_mouth_visibility_qc(tmp_path):
    # 1. Non-commercial Wav2Lip must be explicitly refused!
    with pytest.raises(ValueError, match="prohibited for commercial use"):
        lipsync.validate_lipsync_model("wav2lip-gan")
    lipsync.validate_lipsync_model("viseme-articulator")
    lipsync.validate_lipsync_model("latentsync")

    # 2. Multi-character casting locks two distinct actors (`mentor_harun_501` and `student_danish_501`)
    plan = planner.plan_film({"brief": "Warm SEA tuition workshop story for Pelita Maths Studio", "tone": "warm"})
    cast_map = footage.cast_characters(plan, list(footage.CURATED_FREE_STOCK))
    assert cast_map["@Harun"]["actor_id"] == "mentor_harun_501"
    assert cast_map["@Danish"]["actor_id"] == "student_danish_501"

    # 3. Mouth-visibility routing: VO B-roll shot must reject clips with `mouth_visible=True`!
    vo_shot = next(s for s in plan["shots"] if s["speech_mode"] == "vo")
    talking_clip = next(c for c in footage.CURATED_FREE_STOCK if c["id"] == "mk-50117")
    hands_clip = next(c for c in footage.CURATED_FREE_STOCK if c["id"] == "mk-50110")
    assert footage.score_candidate(talking_clip, vo_shot) < 0
    assert footage.score_candidate(hands_clip, vo_shot) >= 60.0

    # 4. Synthetic mouth motion inspection & QC `lip_sync_integrity` fail when VO plays over a visibly talking mouth
    frames = []
    for k in range(6):
        fr = np.full((240, 240, 3), (38, 42, 50), dtype=np.uint8)
        fr[40:185, 70:170] = (202, 152, 124)       # face skin region
        fr[82:92, 90:112] = (25, 20, 18)           # left eye
        fr[82:92, 128:150] = (25, 20, 18)          # right eye
        open_h = 4 + (14 if k % 2 == 1 else 0)     # oscillating open/closed mouth!
        fr[145:145 + open_h, 102:138] = (32, 14, 16)
        frames.append(fr)
    m_act = lipsync.inspect_frames_mouth_activity(frames)
    assert m_act["face_detected"] is True and m_act["mouth_speaking"] is True

    sp = planner.plan_to_film_spec(plan, aspect="4:5")
    # Turning off lip_sync on an on-camera dialogue shot must fail `lip_sync_integrity`
    bad_dial = copy.deepcopy(sp)
    bad_dial["scenes"][0]["lip_sync"] = False
    assert any(i["rule"] == "lip_sync_integrity" and i["severity"] == "fail" for i in qc.review(spec=bad_dial)["issues"])

    # Assigning a `mouth_visible=True` asset to a `vo` B-roll shot without lip_sync must fail `lip_sync_integrity`
    bad_vo = copy.deepcopy(sp)
    bad_vo["assets"].append({
        "id": "bad_talking_head", "kind": "video", "src": "clips/talk.mp4",
        "mouth_visible": True, "licence": "mixkit", "provider": "mixkit-video",
    })
    vo_sc = next(s for s in bad_vo["scenes"] if s["speech_mode"] == "vo")
    vo_sc["asset"] = "bad_talking_head"
    assert any(i["rule"] == "lip_sync_integrity" and i["severity"] == "fail" for i in qc.review(spec=bad_vo)["issues"])


def test_voice_first_synthesis_stretches_shots_and_cuts_never_slice_mid_word(tmp_path, monkeypatch):
    monkeypatch.setenv("VID_ENGINE_TTS", "synth")
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    monkeypatch.setenv("VID_ENGINE_SFX", "synth")

    plan = planner.plan_film({"brief": "Pelita Maths Studio story", "tone": "warm", "target_s": 48.0})
    sp = planner.plan_to_film_spec(plan, aspect="4:5")
    # Artificially squeeze scene 1 to 1.0s -- voice-first must stretch it back to fit the full spoken sentence!
    sp["scenes"][0]["dur"] = 1.0

    stretched, vo_res = audio.build_voice_first_timeline(sp, tmp_path / "vf")
    assert stretched["scenes"][0]["dur"] >= 2.8
    assert len(vo_res["words"]) >= 35

    # Verify ZERO mid-word cuts and ZERO caption timing < 1.0s!
    timing_issues = qc.check_word_and_caption_timing(stretched, vo_words=vo_res["words"])
    assert timing_issues == [], timing_issues

    # Verify -9 dB look-ahead music ducking envelope drops smoothly under speech and blooms to 1.0 in ambient silence
    vo_48k = np.zeros(48000 * 6, dtype=np.float32)
    t = np.arange(48000 * 2, dtype=np.float32) / 48000.0
    vo_48k[48000:48000 * 3] = 0.22 * np.sin(2.0 * np.pi * 220.0 * t)
    env = audio.compute_ducking_envelope(vo_48k, sr=48000, duck_db=-9.0)
    assert float(env[int(2.0 * 48000)]) < 0.40  # ~0.355 (-9 dB) under speech
    assert float(env[int(5.5 * 48000)]) > 0.95  # bloomed back up during ambient tail


def test_no_overlap_caption_min_1s_mid_word_cut_and_ocr_collision_qc(tmp_path):
    plan = planner.plan_film({"brief": "Pelita Maths Studio", "tone": "warm", "target_s": 48.0})
    good = planner.plan_to_film_spec(plan, aspect="4:5")
    assert qc.review(spec=good)["ok"] is True

    # 1. Stacking two titles at the same time must fail `no_text_overlap`
    stacked = copy.deepcopy(good)
    stacked["titles"].append({
        "id": "t_collide", "text": "Do more. Hire less.", "at": stacked["titles"][0]["at"] + 0.3,
        "dur": 2.0, "place": "top-center", "motion": "blur_reveal",
    })
    assert any(i["rule"] == "no_text_overlap" and i["severity"] == "fail" for i in qc.review(spec=stacked)["issues"])

    # 2. Putting subline or VO onto `clean_slogan` must fail `no_text_overlap`
    dirty_slogan = copy.deepcopy(good)
    sl_sc = next(s for s in dirty_slogan["scenes"] if s.get("ending_role") == "clean_slogan")
    sl_sc["subline"] = "Concept film, not affiliated"
    assert any(i["rule"] == "no_text_overlap" and i["severity"] == "fail" for i in qc.review(spec=dirty_slogan)["issues"])

    # 3. Title hold < 1.5s must fail `title_hold`
    short_title = copy.deepcopy(good)
    short_title["titles"][0]["dur"] = 0.9
    assert any(i["rule"] == "title_hold" and i["severity"] == "fail" for i in qc.review(spec=short_title)["issues"])

    # 4. Caption < 1.0s and visual cut mid-word must fail `caption_timing` and `cut_mid_word`
    cut0 = float(good["scenes"][0]["dur"])
    bad_words = [{"w": "flattened", "s": cut0 - 0.15, "e": cut0 + 0.20}]
    bad_subs = [{"s": 1.0, "e": 1.65, "text": "Too brief", "lines": ["Too brief"]}]
    tc_issues = qc.check_word_and_caption_timing(good, vo_words=bad_words, subtitle_events=bad_subs)
    rules_hit = {i["rule"] for i in tc_issues}
    assert "cut_mid_word" in rules_hit and "caption_timing" in rules_hit

    # 5. OCR TSV bounding-box collision detector must catch overlapping text blocks
    fake_tsv = "\n".join([
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
        "5\t1\t1\t1\t1\t1\t220\t580\t360\t48\t94.0\tOff the clock",
        "5\t1\t2\t1\t1\t1\t240\t592\t340\t46\t95.0\tDo more. Hire less.",
    ])
    assert qc.detect_ocr_tsv_overlap(fake_tsv) is not None


def test_qc_gate_catches_all_r1_r2_r3_violations_and_qr_codes(tmp_path):
    plan = planner.plan_film({"brief": "Pelita Maths Studio", "tone": "warm", "target_s": 48.0})
    good = planner.plan_to_film_spec(plan, aspect="4:5")
    assert qc.review(spec=good)["ok"] is True

    def with_bad_title(bad_text: str, approve: bool = True) -> dict:
        s = copy.deepcopy(good)
        s["titles"][0]["text"] = bad_text
        if approve:
            s["onscreen_copy"].append(bad_text)
        return s

    assert any(i["rule"] == "no_secrets" for i in qc.review(spec=with_bad_title("Key sk-live1234567890abcdef"))["issues"])
    assert any(i["rule"] == "no_emails" for i in qc.review(spec=with_bad_title("Contact harun@pelita.org"))["issues"])
    assert any(i["rule"] == "no_urls" for i in qc.review(spec=with_bad_title("Visit https://pelita.com"))["issues"])
    assert any(i["rule"] == "no_editor_ui" for i in qc.review(spec=with_bad_title("Made in After Effects"))["issues"])
    assert any(i["rule"] == "no_vendor_models" for i in qc.review(spec=with_bad_title("Rendered with Hunyuan3D"))["issues"])
    assert any(i["rule"] == "no_vendor_models" for i in qc.review(spec=with_bad_title("Built on Remotion"))["issues"])
    assert any(i["rule"] == "no_dashes" for i in qc.review(spec=with_bad_title("Fresh sheet \u2014 daily"))["issues"])
    assert any(i["rule"] == "verbatim_claims" for i in qc.review(spec=with_bad_title("Save up to half your time"))["issues"])
    assert any(i["rule"] == "no_invented_clients" for i in qc.review(spec=with_bad_title("Trusted by Petronas"))["issues"])

    # Stripping `device_screen_insert` fails `product_shown`
    no_prod = copy.deepcopy(good)
    for s in no_prod["scenes"]:
        if s["template"] == "device_screen_insert":
            s["template"] = "footage_shot"
            s.pop("device_insert", None)
    assert any(i["rule"] == "product_shown" for i in qc.review(spec=no_prod)["issues"])

    # Social cut ending on `end_card` fails `no_social_logo_card`
    social_logo = copy.deepcopy(good)
    social_logo["scenes"][-1]["template"] = "end_card"
    assert any(i["rule"] == "no_social_logo_card" for i in qc.review(spec=social_logo)["issues"])

    qr_img = _make_qr_png(tmp_path / "qr.png")
    assert qc.detect_qr_in_image(qr_img) is not None


def test_natural_language_edits_and_single_shot_storybook_ops():
    plan = planner.plan_film({"brief": "Pottery studio Tanah & Kiln Workshop", "tone": "warm", "target_s": 48.0})
    sp = planner.plan_to_film_spec(plan, aspect="16:9")
    orig_s4 = sp["scenes"][3]["dur"]

    sp1, msg1 = nl_edit.apply_instruction(sp, "make shot 4 slower")
    assert sp1["scenes"][3]["dur"] > orig_s4 and "Slowed shot #4" in msg1

    sp2, _ = nl_edit.apply_instruction(sp1, "swap the music to upbeat and use a stinger")
    assert sp2["music"]["cues"][1]["track"] == "upbeat-pluck"
    assert sp2["music"]["cues"][1]["transition_in"] == "stinger"

    sp3, _ = nl_edit.apply_instruction(sp2, "add footsteps on shot 3")
    assert any(x["cue"] == "footsteps" and x["shot"] == "SH03" for x in sp3["sfx"])

    sp4, _ = nl_edit.reorder_shot(sp3, 2, 3)
    assert sp4["scenes"][2]["id"] == "SH04" and sp4["scenes"][3]["id"] == "SH03"
    assert qc.review(spec=sp4)["ok"] is True


def test_examples_and_estate_docs_are_clean_and_laptop_ascii():
    for ex_file in (
        EXAMPLE_R1 / "film.json",
        EXAMPLE_R2 / "film-4x5.json",
        EXAMPLE_R2 / "film-16x9.json",
        EXAMPLE_VF / "film-4x5.json",
        EXAMPLE_VF / "film-16x9.json",
    ):
        if ex_file.is_file():
            sp = json.loads(ex_file.read_text(encoding="utf-8"))
            assert spec_mod.validate(sp) == [], ex_file

    bad_glyphs = re.compile(r"[\u2013\u2014\u2018\u2019\u201c\u201d\u2190\u2192]")
    doc_paths = [
        ROOT / "vid_engine" / "director.md",
        ROOT / "vid_engine" / "docs" / "pacing-research.md",
        ROOT / "docs" / "VID-ENGINE.md",
        ROOT / "docs" / "VIDEO-LEARNING-LOG.md",
        ROOT / "CLAUDE.md",
        ROOT / "README.md",
        ROOT / "LICENCES.md",
        EXAMPLE_R2 / "director.md",
        EXAMPLE_VF / "director.md",
    ]
    for p in doc_paths:
        assert p.is_file(), f"expected estate doc {p}"
        txt = p.read_text(encoding="utf-8")
        m = bad_glyphs.search(txt)
        assert m is None, f"{p} contains non-ASCII punctuation {m.group(0)!r} at pos {m.start()}"
