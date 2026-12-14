"""Fast unit tests for `vid_engine` Voice-First Pipeline, 6-Point Strict QC Gate & `deck_engine.studio.harness`."""
from __future__ import annotations

import copy
import json
import re
import wave
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from deck_engine.studio import harness
from vid_engine import (
    audio,
    footage,
    lipsync,
    nl_edit,
    pacing,
    planner,
    qc,
    spec as spec_mod,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_R1 = ROOT / "vid_engine" / "examples" / "northgate-refill"
EXAMPLE_R2 = ROOT / "vid_engine" / "examples" / "bunga-pagi-roasters"
EXAMPLE_VF = ROOT / "vid_engine" / "examples" / "pelita-maths-studio"


def _make_qr_png(path: Path, size: int = 240) -> Path:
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


def test_pacing_corpus_distributions_chat_formula_and_subtitles():
    corpus = pacing.load_corpus()
    assert len(corpus["films"]) == 20
    brands = {f["brand"] for f in corpus["films"]}
    assert {"Tokyo Gas", "Thai Life Insurance", "Petronas", "Gov.sg / MCI Singapore", "Apple", "Google", "Nike"} <= brands
    assert 130.0 <= pacing.VO_WPM_TARGET <= 148.0
    assert pacing.MEDIAN_UTTERANCE_GAP_MIN_S >= 0.50

    assert pacing.pause_for_transition("quick_turn", 0) >= 0.45
    assert pacing.pause_for_transition("quick_turn", 0) < pacing.pause_for_transition("sentence", 0)
    assert pacing.pause_for_transition("sentence", 0) < pacing.pause_for_transition("reflective_turn", 0)
    assert pacing.pause_for_transition("reflective_turn", 0) < pacing.pause_for_transition("reveal_pause", 0)

    # Crisp chat reading formula: words / 3.5 + 0.65s (9 words -> 3.22s, never dragging 5.5s!)
    msgs = [{"text": "7:54 PM: Saturday make-up seat free?"}, {"text": "Booked. Worksheet ready."}]
    chat_s = pacing.chat_reading_duration_s(msgs)
    assert 3.0 <= chat_s <= 3.6

    words = [
        {"w": "Wait,", "s": 0.25, "e": 0.45, "speaker": "@Harun"},
        {"w": "look", "s": 0.50, "e": 0.72, "speaker": "@Harun"},
        {"w": "at", "s": 0.74, "e": 0.88, "speaker": "@Harun"},
        {"w": "line", "s": 0.90, "e": 1.15, "speaker": "@Harun"},
        {"w": "four.", "s": 1.18, "e": 1.55, "speaker": "@Harun"},
        {"w": "Yes.", "s": 2.30, "e": 2.52, "speaker": "@Danish"},
    ]
    subs = pacing.build_subtitles_from_words(words, total_dur=8.0, aspect="4:5", forbidden_windows=[(6.0, 8.0)])
    assert len(subs) == 2
    for i, ev in enumerate(subs):
        assert ev["dur"] >= 1.0
        assert len(ev["lines"]) <= 2
        assert ev["cps"] <= 17.0
        assert ev["e"] <= 6.0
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


def test_voice_first_planner_mouth_free_default_and_escalation(tmp_path):
    hist = tmp_path / "tone_history.json"
    seen_tones = []
    for _ in range(4):
        p = planner.plan_film("A warm SEA pottery studio film for Tanah & Kiln Workshop", history_path=hist)
        seen_tones.append(p["tone"]["picked"])
    assert len(set(seen_tones)) == 4
    assert all(seen_tones[i] != seen_tones[i + 1] for i in range(3))

    plan = planner.plan_film({"tone": "warm", "target_s": 48.0})
    assert plan["voice_first"] is True
    assert plan["research"]["domain_world"] == "tuition_workshop"
    assert "coffee" not in plan["title"].lower()
    # Default staging disables 2D lip warp (`sync_mode == "none"`) and keeps mouths unreadable
    assert all(s["sync_mode"] == "none" and s["lip_sync"] is False for s in plan["shots"])
    assert {"dialogue", "vo", "ambient", "chat"} <= {s["speech_mode"] for s in plan["shots"]}
    assert [s.get("ending_role") for s in plan["shots"][-3:]] == ["calm_payoff", "clean_slogan", "label_frame"]

    setup_e = np.mean([s["energy"] for s in plan["shots"] if s["act"] in ("hook", "setup")])
    twist_e = np.mean([s["energy"] for s in plan["shots"] if s["act"] == "layered_twist"])
    peak_payoff_e = max(s["energy"] for s in plan["shots"] if s["act"] == "payoff")
    assert setup_e < twist_e < peak_payoff_e

    for aspect in ("4:5", "16:9", "9:16"):
        sp = planner.plan_to_film_spec(plan, aspect=aspect)
        assert spec_mod.validate(sp) == [], aspect
        assert spec_mod.check_fields(sp) == [], aspect
        rep = qc.review(spec=sp)
        assert rep["ok"] is True and rep["fails"] == 0 and rep["score"] == 100, (aspect, rep["issues"])


def test_viseme_warp_disabled_presynced_hook_and_mouth_visibility_qc(tmp_path):
    # 1. Both `viseme-articulator` (2D jaw warp) AND `wav2lip` (non-commercial) are refused!
    with pytest.raises(ValueError, match="disabled and never shipped"):
        lipsync.validate_lipsync_model("viseme-articulator")
    with pytest.raises(ValueError, match="prohibited for commercial use"):
        lipsync.validate_lipsync_model("wav2lip-gan")

    # 2. Clean per-shot hook for pre-synced clips (e.g. Google Veo / Flow native dialogue clips)
    lipsync.validate_lipsync_model("native-synced")
    lipsync.validate_lipsync_model("latentsync")
    lipsync.validate_lipsync_model("musetalk")

    # 3. Without real sync, BOTH dialogue AND VO shots must reject `mouth_visible=True` clips!
    plan = planner.plan_film({"brief": "Pelita Maths Studio", "tone": "warm"})
    dial_shot = next(s for s in plan["shots"] if s["speech_mode"] == "dialogue")
    talking_clip = next(c for c in footage.CURATED_FREE_STOCK if c["id"] == "mk-50117")
    ots_behind_clip = next(c for c in footage.CURATED_FREE_STOCK if c["id"] == "mk-50114")
    pottery_ots_clip = next(c for c in footage.CURATED_FREE_STOCK if c["id"] == "mk-1974")
    dial_shot["domain_world"] = "tuition_workshop"
    assert footage.score_candidate(talking_clip, dial_shot) < 0
    assert footage.score_candidate(pottery_ots_clip, dial_shot) < 0  # wrong setting rejected!
    assert footage.score_candidate(ots_behind_clip, dial_shot) >= 60.0

    # 4. QC fails `lip_sync_integrity` if `viseme-articulator` is set OR an unsynced speaking mouth is used
    sp = planner.plan_to_film_spec(plan, aspect="4:5")
    bad_warp = copy.deepcopy(sp)
    bad_warp["scenes"][0]["sync_mode"] = "viseme-articulator"
    assert any(i["rule"] == "lip_sync_integrity" and i["severity"] == "fail" for i in qc.review(spec=bad_warp)["issues"])

    bad_mouth = copy.deepcopy(sp)
    bad_mouth["assets"].append({
        "id": "unsynced_face", "kind": "video", "src": "clips/talk.mp4",
        "mouth_visible": True, "licence": "mixkit", "provider": "mixkit-video",
    })
    bad_mouth["scenes"][0]["asset"] = "unsynced_face"
    assert any(i["rule"] == "lip_sync_integrity" and i["severity"] == "fail" for i in qc.review(spec=bad_mouth)["issues"])

    # Pre-synced (`native-synced`) shot with `mouth_visible=True` passes `lip_sync_integrity` cleanly!
    good_presync = copy.deepcopy(bad_mouth)
    good_presync["scenes"][0]["sync_mode"] = "native-synced"
    good_presync["scenes"][0]["lip_sync"] = True
    assert not any(i["rule"] == "lip_sync_integrity" for i in qc.review(spec=good_presync)["issues"])


def test_simultaneous_title_caption_overlap_story_contradiction_and_two_line_labels_qc(tmp_path):
    plan = planner.plan_film({"brief": "Pelita Maths Studio", "tone": "warm", "target_s": 48.0})
    good = planner.plan_to_film_spec(plan, aspect="4:5")
    assert qc.review(spec=good)["ok"] is True

    # 1. ANY title appearing at the same time as a spoken scene's subtitle MUST fail `no_text_overlap` (even at top-center!)
    sim_overlap = copy.deepcopy(good)
    sim_overlap["titles"].append({
        "id": "t_over_sub", "text": "8:00 PM. Ledger closed.",
        "at": 0.4, "dur": 2.5, "place": "top-center", "motion": "blur_reveal",
    })
    assert any(i["rule"] == "no_text_overlap" and i["severity"] == "fail" for i in qc.review(spec=sim_overlap)["issues"])

    # 2. Multi-zone OCR detector fails when BOTH an upper title and a lower subtitle appear on one frame!
    sim_tsv = "\n".join([
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
        "5\t1\t1\t1\t1\t1\t220\t160\t420\t46\t95.0\t8:00",
        "5\t1\t1\t1\t1\t2\t340\t160\t320\t46\t95.0\tLedger",
        "5\t1\t2\t1\t1\t1\t240\t1080\t460\t42\t94.0\tLeave",
        "5\t1\t2\t1\t1\t2\t380\t1080\t320\t42\t94.0\tsupper",
    ])
    assert "simultaneously" in (qc.detect_ocr_tsv_overlap(sim_tsv, frame_h=1350, allow_multi_zone_ui=False) or "")

    # 3. Story contradiction: showing someone writing at a desk (`mk-50111`) in payoff after 'Ledger closed' fails `story_footage_match`!
    bad_payoff = copy.deepcopy(good)
    bad_payoff["assets"].append({
        "id": "still_writing_desk", "kind": "video", "src": "clips/desk.mp4",
        "activity_state": "working_desk", "mouth_visible": False,
        "credit": "Mixkit #50111 'Student writing notes on wooden desk'",
        "licence": "mixkit", "provider": "mixkit-video",
    })
    bad_payoff["scenes"][-2]["asset"] = "still_writing_desk"
    assert any(i["rule"] == "story_footage_match" and i["severity"] == "fail" for i in qc.review(spec=bad_payoff)["issues"])

    # 4. Dragging silent chat card (5.5s vs ~3.22s formula) fails `chat_duration`!
    drag_chat = copy.deepcopy(good)
    chat_sc = next(s for s in drag_chat["scenes"] if s["template"] == "chat_conversation")
    chat_sc["dur"] = 5.5
    assert any(i["rule"] == "chat_duration" and i["severity"] == "fail" for i in qc.review(spec=drag_chat)["issues"])

    # 5. Stray spaced dot / pipe in closing label ('sample data . Concept film') fails `clean_labels`!
    bad_dot = copy.deepcopy(good)
    bad_dot["scenes"][-1]["subline"] = "Dramatised story with sample data . Concept film, not affiliated"
    bad_dot["onscreen_copy"].append(bad_dot["scenes"][-1]["subline"])
    assert any(i["rule"] == "clean_labels" and i["severity"] == "fail" for i in qc.review(spec=bad_dot)["issues"])


def test_zero_swim_product_cutaway_pin_jitter_qc_and_demo_hook(tmp_path):
    from vid_engine import compile as compile_mod

    plan = planner.plan_film({"brief": "Pelita Maths Studio", "tone": "warm", "target_s": 48.0})
    sp = planner.plan_to_film_spec(plan, aspect="4:5")
    dev_sc = next(s for s in sp["scenes"] if s["template"] == "device_screen_insert")
    # Default mode is now zero-swim full-frame flat-bezel `cutaway` (never `tracked_screen`)
    assert dev_sc["device_insert"]["mode"] == "cutaway"

    # Un-opted `tracked_screen` on a voice-first film fails `device_pin_stability`
    bad_unopted = copy.deepcopy(sp)
    for s in bad_unopted["scenes"]:
        if s["template"] == "device_screen_insert":
            s["device_insert"]["mode"] = "tracked_screen"
    assert any(i["rule"] == "device_pin_stability" and i["severity"] == "fail" for i in qc.review(spec=bad_unopted)["issues"])

    # Opted-in `tracked_screen` with high corner residual (> 0.65 px/frame) fails `device_pin_stability`
    bad_swim = copy.deepcopy(sp)
    dev_id = dev_sc["id"]
    for s in bad_swim["scenes"]:
        if s["id"] == dev_id:
            s["device_insert"]["mode"] = "tracked_screen"
            s["device_insert"]["opt_in_tracking"] = True
    rep_swim = qc.review(spec=bad_swim, device_pin_metrics={dev_id: {"corner_residual_px": 2.24, "bg_motion_px": 0.62}})
    assert any(i["rule"] == "device_pin_stability" and i["severity"] == "fail" for i in rep_swim["issues"])

    # `locked_pin` on a moving camera (> 0.50 px/frame) fails `device_pin_stability`; <= 0.50 px/frame passes!
    bad_lock = copy.deepcopy(sp)
    for s in bad_lock["scenes"]:
        if s["id"] == dev_id:
            s["device_insert"]["mode"] = "locked_pin"
    rep_lock_fail = qc.review(spec=bad_lock, device_pin_metrics={dev_id: {"bg_motion_px": 1.15, "applied": False}})
    assert any(i["rule"] == "device_pin_stability" and i["severity"] == "fail" for i in rep_lock_fail["issues"])
    rep_lock_ok = qc.review(spec=bad_lock, device_pin_metrics={dev_id: {"bg_motion_px": 0.18, "applied": True}})
    assert not any(i["rule"] == "device_pin_stability" for i in rep_lock_ok["issues"])

    # Sub-pixel phase correlation verifies exact translation recovery
    base_img = np.zeros((120, 160), dtype=np.float32)
    base_img[30:70, 45:105] = 180.0
    shifted = np.roll(np.roll(base_img, 4, axis=1), -3, axis=0)
    dx, dy = compile_mod._phase_corr_shift(base_img, shifted)
    assert abs(dx - 4.0) < 0.35 and abs(dy - (-3.0)) < 0.35

    # Real demo screen-recording hook (`demo_video`) wires `demo_src` cleanly into `device_insert`
    plan_demo = planner.plan_film({"brief": "Pelita Maths Studio", "demo_video": "clips/live_demo.mp4"})
    sp_demo = planner.plan_to_film_spec(plan_demo, aspect="16:9")
    dev_demo = next(s for s in sp_demo["scenes"] if s["template"] == "device_screen_insert")
    assert dev_demo["device_insert"]["demo_src"] == "clips/live_demo.mp4"
    assert dev_demo["device_insert"]["mode"] == "cutaway"
    assert qc.review(spec=sp_demo)["ok"] is True


def test_vo_silence_gap_detector_catches_rushed_audio_and_passes_corpus_gaps(tmp_path, monkeypatch):
    monkeypatch.setenv("VID_ENGINE_TTS", "synth")
    sr = 24000
    # Build rushed WAV with 0.25s gaps between 4 sentences -> median_gap_s < 0.50s!
    rushed = np.zeros(sr * 8, dtype=np.float32)
    t_seg = np.arange(sr, dtype=np.float32) / float(sr)
    tone = 0.25 * np.sin(2.0 * np.pi * 200.0 * t_seg)
    cur = int(0.3 * sr)
    for _ in range(4):
        rushed[cur:cur + sr] = tone
        cur += sr + int(0.40 * sr)  # 0.40s gap < 0.50s minimum!
    rushed_wav = tmp_path / "rushed.wav"
    with wave.open(str(rushed_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((rushed * 32767.0).astype("<i2").tobytes())
    g_rushed = qc.measure_vo_utterance_gaps(rushed_wav)
    assert g_rushed["median_gap_s"] < pacing.MEDIAN_UTTERANCE_GAP_MIN_S

    # Voice-first synthesis on Pelita Maths Studio produces median gap >= 0.50s and 0 mid-word cuts!
    plan = planner.plan_film({"brief": "Pelita Maths Studio", "tone": "warm", "target_s": 48.0})
    sp = planner.plan_to_film_spec(plan, aspect="4:5")
    stretched, vo_res = audio.build_voice_first_timeline(sp, tmp_path / "vf")
    g_good = qc.measure_vo_utterance_gaps(vo_res["wav"])
    assert g_good["median_gap_s"] >= pacing.MEDIAN_UTTERANCE_GAP_MIN_S
    assert qc.check_word_and_caption_timing(stretched, vo_words=vo_res["words"]) == []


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

    qr_img = _make_qr_png(tmp_path / "qr.png")
    assert qc.detect_qr_in_image(qr_img) is not None


def test_natural_language_edits_and_single_shot_storybook_ops():
    plan = planner.plan_film({"brief": "Pottery studio Tanah & Kiln Workshop", "tone": "warm", "target_s": 48.0})
    sp = planner.plan_to_film_spec(plan, aspect="16:9")
    orig_s3 = sp["scenes"][2]["dur"]

    sp1, msg1 = nl_edit.apply_instruction(sp, "make shot 3 slower")
    assert sp1["scenes"][2]["dur"] > orig_s3 and "Slowed shot #3" in msg1

    sp2, _ = nl_edit.apply_instruction(sp1, "swap the music to upbeat and use a stinger")
    assert sp2["music"]["cues"][1]["track"] == "upbeat-pluck"
    assert sp2["music"]["cues"][1]["transition_in"] == "stinger"

    sp3, _ = nl_edit.apply_instruction(sp2, "add footsteps on shot 3")
    assert any(x["cue"] == "footsteps" and x["shot"] == "SH03" for x in sp3["sfx"])

    sp4, _ = nl_edit.reorder_shot(sp3, 1, 2)
    assert sp4["scenes"][1]["id"] == "SH03" and sp4["scenes"][2]["id"] == "SH02"
    assert qc.review(spec=sp4)["ok"] is True


def test_examples_and_estate_docs_are_clean_and_laptop_ascii():
    for ex_file in (
        EXAMPLE_R1 / "film.json",
        EXAMPLE_R2 / "film-4x5.json",
        EXAMPLE_R2 / "film-16x9.json",
        EXAMPLE_VF / "film-4x5.json",
        EXAMPLE_VF / "film-16x9.json",
        ROOT / "vid_engine" / "examples" / "netie-workers" / "launch-vo-kinetic-16x9.json",
        ROOT / "vid_engine" / "examples" / "netie-workers" / "explode-demo-16x9.json",
        ROOT / "vid_engine" / "examples" / "netie-workers" / "agent-ui-showcase-16x9.json",
    ):
        if ex_file.is_file():
            sp = json.loads(ex_file.read_text(encoding="utf-8"))
            assert spec_mod.validate(sp) == [], ex_file

    bad_glyphs = re.compile(r"[\u2013\u2014\u2018\u2019\u201c\u201d\u2190\u2192]")
    doc_paths = [
        ROOT / "vid_engine" / "director.md",
        ROOT / "vid_engine" / "docs" / "pacing-research.md",
        ROOT / "vid_engine" / "docs" / "motion-tools.md",
        ROOT / "vid_engine" / "docs" / "recreate-a-reel.md",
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
