"""Fast unit tests for `vid_engine` Round 2 Director Pipeline and `deck_engine.studio.harness` (no browser)."""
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
    intake,
    nl_edit,
    planner,
    presets,
    qc,
    sfx as sfx_mod,
    spec as spec_mod,
    structures,
    style as style_mod,
    tempo,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_R1 = ROOT / "vid_engine" / "examples" / "northgate-refill"
EXAMPLE_R2 = ROOT / "vid_engine" / "examples" / "bunga-pagi-roasters"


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


def test_no_remotion_no_hunyuan_and_core_holds_no_studio_imports():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "remotion" not in req and "hunyuan" not in req
    core_files = ("__init__.py", "presets.py", "structures.py", "style.py", "spec.py",
                  "planner.py", "footage.py", "sfx.py", "tempo.py", "nl_edit.py",
                  "audio.py", "floor.py", "compile.py", "render.py", "qc.py", "api.py")
    for name in core_files:
        src = (ROOT / "vid_engine" / name).read_text(encoding="utf-8")
        assert "import remotion" not in src.lower() and "@remotion" not in src.lower(), name
        assert "deck_engine.studio" not in src, f"core module {name} must not import deck_engine.studio (Law 3)"
        assert "OPENVAULT_KEY" not in src or name == "qc.py", f"core module {name} must hold no keys (Law 3)"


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


def test_director_planner_stages_tone_rotation_and_character_bible(tmp_path):
    hist = tmp_path / "tone_history.json"
    seen_tones = []
    for _ in range(4):
        p = planner.plan_film("A warm SEA bakery film for Kampung Loaf House", history_path=hist)
        seen_tones.append(p["tone"]["picked"])
    # Four consecutive unforced films must rotate across all four distinct tones without repeating back-to-back
    assert len(set(seen_tones)) == 4
    assert all(seen_tones[i] != seen_tones[i + 1] for i in range(3))

    plan = planner.plan_film(
        {"brief": "Warm 40s SEA roastery film for Bunga Pagi Roasters", "tone": "warm", "target_s": 40.0},
    )
    assert plan["slogan"] == "Do more. Hire less."
    assert plan["disclaimers"]["concept_label"] == "Concept film, not affiliated"
    assert plan["disclaimers"]["dramatised_label"] == "Dramatised story with sample data"
    assert len(plan["character_bible"]) == 2
    assert len(plan["shots"]) == 8
    # Verify act pace curve: setup shots average longer than fast layered_twist shots, payoff ends held
    setup_avg = np.mean([s["dur_s"] for s in plan["shots"] if s["act"] == "setup"])
    twist_avg = np.mean([s["dur_s"] for s in plan["shots"] if s["act"] == "layered_twist"])
    payoff_last = plan["shots"][-1]["dur_s"]
    assert setup_avg > twist_avg and payoff_last > twist_avg

    md = planner.render_director_md(plan)
    assert "## 1. Research Notes" in md and "## 3. Character Bible" in md and "## 5. Shot List" in md

    for aspect in ("4:5", "16:9", "9:16"):
        sp = planner.plan_to_film_spec(plan, aspect=aspect)
        assert spec_mod.validate(sp) == [], aspect
        assert spec_mod.check_fields(sp) == [], aspect
        rep = qc.review(spec=sp)
        assert rep["ok"] is True and rep["fails"] == 0 and rep["score"] == 100, (aspect, rep["issues"])


def test_footage_ranking_casting_and_character_consistency_qc(tmp_path):
    shot = {
        "dur_s": 4.5,
        "character": "",
        "framing": "Close-Up Hands",
        "action": "Smooth fingertips pouring cappuccino latte rosette",
        "footage_query": "serving cappuccino latte milk pouring cup coffee rosette",
        "footage_tags": ["cappuccino", "coffee", "latte"],
    }
    ranked = footage.search_for_shot(shot, aspect="16:9", allow_network=False, top_k=5)
    assert ranked and ranked[0]["id"] == "mk-41859" and ranked[0]["score"] >= 70.0

    # Banned Hunyuan3D / cosmic candidates must score negative
    bad_cand = {"id": "bad-1", "title": "Hunyuan3D cosmic galaxy orb", "tags": ["hunyuan3d", "coffee"], "width": 1920, "height": 1080}
    assert footage.score_candidate(bad_cand, shot) < 0

    # Casting step: locks one female actor (`founder_woman_426`) across all `@Lin` shots and rejects male barista (`mk-41856`)
    plan = planner.plan_film({"brief": "Warm SEA roastery story for Bunga Pagi Roasters", "tone": "warm", "target_s": 40.0})
    cast_map = footage.cast_characters(plan, list(footage.CURATED_FREE_STOCK))
    assert cast_map["@Lin"]["actor_id"] == "founder_woman_426"
    lin_shot = next(s for s in plan["shots"] if s["character"] == "@Lin")
    male_clip = next(c for c in footage.CURATED_FREE_STOCK if c["id"] == "mk-41856")
    assert footage.score_candidate(male_clip, lin_shot, cast_info=cast_map["@Lin"]) < 0

    # Character consistency keyframe QC: matching wardrobe/appearance passes; dark-apron mismatch fails!
    f_lin_a = tmp_path / "lin_a.png"
    f_lin_b = tmp_path / "lin_b.png"
    f_wrong = tmp_path / "wrong_actor.png"
    arr_a = np.full((160, 160, 3), (232, 230, 226), dtype=np.uint8)
    arr_a[40:90, 60:100] = (198, 152, 126)  # consistent tan skin region
    arr_b = arr_a.copy()
    arr_b[42:88, 62:98] = (195, 149, 124)
    arr_wrong = np.full((160, 160, 3), (22, 24, 30), dtype=np.uint8)  # dark leather apron + hairy high-freq arm
    rng = np.random.default_rng(7)
    arr_wrong[40:120, 20:140] = np.clip(120 + rng.integers(-45, 45, size=(80, 120, 3)), 0, 255).astype(np.uint8)
    Image.fromarray(arr_a).save(f_lin_a)
    Image.fromarray(arr_b).save(f_lin_b)
    Image.fromarray(arr_wrong).save(f_wrong)

    assert qc.compare_character_keyframes("@Lin", [("SH02", f_lin_a), ("SH06", f_lin_b)]) == []
    bad_issues = qc.compare_character_keyframes("@Lin", [("SH02", f_lin_a), ("SH06", f_wrong)])
    assert any(i["rule"] == "character_consistency" and i["severity"] == "fail" for i in bad_issues)


def test_device_screen_insert_planted_clue_and_silent_chat_vo(tmp_path):
    plan = planner.plan_film({"brief": "Warm 40s SEA roastery film for Bunga Pagi Roasters", "tone": "warm", "target_s": 40.0})
    sp = planner.plan_to_film_spec(plan, aspect="4:5")

    # 1. Shot 1 plants the sealed parcels clue on screen
    assert "parcel" in sp["scenes"][0]["action"].lower() or "parcel" in sp["scenes"][0]["footage_query"].lower()
    # 2. Chat scene stays captions-only with NO VO
    chat_sc = next(s for s in sp["scenes"] if s["template"] == "chat_conversation")
    assert chat_sc["captions_only"] is True and not chat_sc.get("vo_line")
    # 3. Twist beat shows actual Netie UI on a real device (`device_screen_insert`) + mid-film Netie brand_tag
    dev_sc = next(s for s in sp["scenes"] if s["template"] == "device_screen_insert")
    assert dev_sc["beat"] == "layered_twist"
    assert dev_sc["device_insert"]["app_brand"] == "Netie"
    assert len(dev_sc["device_insert"]["rows"]) == 3
    assert any(s.get("brand_tag") == "Netie" for s in sp["scenes"])

    comp = compile_mod.compile_composition(sp, tmp_path / "comp_4x5")
    assert "Netie" in comp["preview_html"] and "30 Morning Bags Sorted" in comp["preview_html"]

    # Stripping `device_screen_insert` from a director film must fail `product_shown` in QC
    no_prod = copy.deepcopy(sp)
    for s in no_prod["scenes"]:
        if s["template"] == "device_screen_insert":
            s["template"] = "footage_shot"
            s.pop("device_insert", None)
    rep_np = qc.review(spec=no_prod)
    assert any(i["rule"] == "product_shown" and i["severity"] == "fail" for i in rep_np["issues"])


def test_beat_detection_and_beat_snapped_cuts(tmp_path):
    bed = audio.write_procedural_music_wav(tmp_path / "beat120.wav", duration_s=48.0, track="beat-drive", bpm=120.0)
    det = tempo.detect_beats(bed, fallback_bpm=100.0, duration_s=48.0)
    assert det["method"] == "onset-autocorr"
    assert 112.0 <= det["bpm"] <= 128.0 and len(det["beats"]) >= 40

    plan = planner.plan_film({"brief": "Coffee shop story", "tone": "warm", "target_s": 36.0})
    sp = planner.plan_to_film_spec(plan, aspect="4:5")
    snapped = tempo.snap_spec_to_beats(sp, det["beats"])
    beat_set = det["beats"]
    acc = 0.0
    for sc in snapped["scenes"][:-1]:
        acc = round(acc + sc["dur"], 2)
        assert min(abs(acc - b) for b in beat_set) <= 0.06


def test_voice_breaths_adapters_multicue_music_and_sfx_library(tmp_path, monkeypatch):
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    monkeypatch.setenv("VID_ENGINE_SFX", "synth")

    br = audio._synth_breath(sr=24000, dur_s=0.13)
    assert not np.isnan(br).any() and float(np.max(np.abs(br))) < 0.1

    providers = {p["id"] for p in audio.available_tts_providers()}
    assert {"kokoro", "chatterbox", "orpheus", "parler", "http-local"} <= providers

    for banned in ("edge-tts", "lessac", "xtts", "f5-tts"):
        with pytest.raises(ValueError, match="banned"):
            audio.validate_voice(banned, "Clean script.")

    # Multi-cue music with crossfade and stinger
    for trn_mode in ("crossfade", "stinger"):
        sp = {
            "music": {
                "track": "warm-piano",
                "cues": [
                    {"id": "cue_1", "track": "classical-piano", "start_s": 0.0, "end_s": 5.0, "transition_in": "fade_in"},
                    {"id": "cue_2", "track": "warm-piano", "start_s": 5.0, "end_s": 10.0, "transition_in": trn_mode},
                ],
            }
        }
        mres = audio.resolve_music(sp, 10.0, tmp_path / trn_mode, allow_fetch=False)
        assert mres["cues"] == 2 and mres["path"].is_file() and mres["path"].stat().st_size > 50_000

    # SFX library covers all 6 required cues + stinger
    assert {"whoosh", "ui_tap", "phone_buzz", "room_tone", "crowd", "impact", "stinger"} <= set(sfx_mod.SFX_LIBRARY)
    events = [
        {"id": f"s_{i}", "cue": cue, "at": i * 0.8, "dur": 0.6, "volume": 0.25}
        for i, cue in enumerate(("room_tone", "phone_buzz", "ui_tap", "whoosh", "crowd", "impact"))
    ]
    sres = sfx_mod.render_sfx_track(events, total_dur_s=6.0, out_wav=tmp_path / "sfx.wav", allow_fetch=False)
    assert sres["wav"].is_file() and sres["events"] == 6


def test_natural_language_edits_and_single_shot_storybook_ops():
    plan = planner.plan_film({"brief": "Roastery story", "tone": "warm", "target_s": 36.0})
    sp = planner.plan_to_film_spec(plan, aspect="16:9")
    orig_s4 = sp["scenes"][3]["dur"]

    sp1, msg1 = nl_edit.apply_instruction(sp, "make shot 4 slower")
    assert sp1["scenes"][3]["dur"] > orig_s4 and "Slowed shot #4" in msg1

    sp2, msg2 = nl_edit.apply_instruction(sp1, "swap the music to upbeat and use a stinger")
    assert sp2["music"]["cues"][1]["track"] == "upbeat-pluck"
    assert sp2["music"]["cues"][1]["transition_in"] == "stinger"

    sp3, msg3 = nl_edit.apply_instruction(sp2, "add whoosh on shot 2")
    assert any(x["cue"] == "whoosh" and x["shot"] == "SH02" for x in sp3["sfx"])

    sp4, _ = nl_edit.reorder_shot(sp3, 1, 2)
    assert sp4["scenes"][1]["id"] == "SH03" and sp4["scenes"][2]["id"] == "SH02"
    assert qc.review(spec=sp4)["ok"] is True


def test_qc_gate_catches_all_r1_and_r2_violations_and_qr_codes(tmp_path):
    plan = planner.plan_film({"brief": "Roastery story", "tone": "warm", "target_s": 38.0})
    good = planner.plan_to_film_spec(plan, aspect="4:5")
    assert qc.review(spec=good)["ok"] is True

    def with_bad_title(bad_text: str, approve: bool = True) -> dict:
        s = copy.deepcopy(good)
        s["titles"][0]["text"] = bad_text
        if approve:
            s["onscreen_copy"].append(bad_text)
        return s

    # Secrets, Emails, URLs, Editor UI, Vendor models (incl. Hunyuan3D & Remotion), Dashes
    assert any(i["rule"] == "no_secrets" for i in qc.review(spec=with_bad_title("Key sk-live1234567890abcdef"))["issues"])
    assert any(i["rule"] == "no_emails" for i in qc.review(spec=with_bad_title("Contact lin@roasters.org"))["issues"])
    assert any(i["rule"] == "no_urls" for i in qc.review(spec=with_bad_title("Visit https://roasters.com"))["issues"])
    assert any(i["rule"] == "no_editor_ui" for i in qc.review(spec=with_bad_title("Made in After Effects"))["issues"])
    assert any(i["rule"] == "no_vendor_models" for i in qc.review(spec=with_bad_title("Rendered with Hunyuan3D"))["issues"])
    assert any(i["rule"] == "no_vendor_models" for i in qc.review(spec=with_bad_title("Built on Remotion"))["issues"])
    assert any(i["rule"] == "no_dashes" for i in qc.review(spec=with_bad_title("Fresh roast \u2014 daily"))["issues"])

    # Never 'up to' (even without digits)
    assert any(i["rule"] == "verbatim_claims" for i in qc.review(spec=with_bad_title("Save up to half your time"))["issues"])

    # No invented clients
    assert any(i["rule"] == "no_invented_clients" for i in qc.review(spec=with_bad_title("Trusted by Petronas"))["issues"])

    # Concept & Dramatised disclaimers required when flagged
    no_concept = copy.deepcopy(good)
    no_concept["scenes"][0]["badge"] = ""
    no_concept["scenes"][-1]["subline"] = "Dramatised story with sample data"
    assert any(i["rule"] == "concept_disclaimer" for i in qc.review(spec=no_concept)["issues"])

    no_dram = copy.deepcopy(good)
    no_dram["scenes"][-1]["subline"] = "Concept film, not affiliated"
    assert any(i["rule"] == "dramatised_disclaimer" for i in qc.review(spec=no_dram)["issues"])

    # Social cut (4:5 or 9:16) must not start or end on a logo card (`end_card`)
    social_logo = copy.deepcopy(good)
    social_logo["scenes"][-1]["template"] = "end_card"
    assert any(i["rule"] == "no_social_logo_card" for i in qc.review(spec=social_logo)["issues"])

    # Slogan check ('Do more. Hire less.')
    no_slogan = copy.deepcopy(good)
    no_slogan["titles"] = [t for t in no_slogan["titles"] if "Do more" not in t["text"]]
    no_slogan["scenes"][-1]["vo_line"] = "Made for small teams."
    no_slogan["vo"]["script"] = "Made for small teams."
    no_slogan["onscreen_copy"].append("Made for small teams.")
    assert any(i["rule"] == "slogan" for i in qc.review(spec=no_slogan)["issues"])

    # QR code detector
    qr_img = _make_qr_png(tmp_path / "qr.png")
    assert qc.detect_qr_in_image(qr_img) is not None


def test_examples_and_estate_docs_are_clean_and_laptop_ascii():
    for ex_file in (EXAMPLE_R1 / "film.json", EXAMPLE_R2 / "film-4x5.json", EXAMPLE_R2 / "film-16x9.json"):
        if ex_file.is_file():
            sp = json.loads(ex_file.read_text(encoding="utf-8"))
            assert spec_mod.validate(sp) == [], ex_file

    bad_glyphs = re.compile(r"[\u2013\u2014\u2018\u2019\u201c\u201d\u2190\u2192]")
    doc_paths = [
        ROOT / "vid_engine" / "director.md",
        ROOT / "docs" / "VID-ENGINE.md",
        ROOT / "docs" / "VIDEO-LEARNING-LOG.md",
        ROOT / "CLAUDE.md",
        ROOT / "README.md",
        ROOT / "LICENCES.md",
        EXAMPLE_R2 / "director.md",
    ]
    for p in doc_paths:
        if p.is_file():
            txt = p.read_text(encoding="utf-8")
            m = bad_glyphs.search(txt)
            assert m is None, f"{p} contains non-ASCII punctuation {m.group(0)!r} at pos {m.start()}"
