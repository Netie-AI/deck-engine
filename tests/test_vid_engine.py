"""End-to-end director render, footage swap, green-screen, QR, NL chat edit, and Studio HTTP tests."""
from __future__ import annotations

import copy
import json
import subprocess
import time
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from deck_engine.studio import model as studio_model
from vid_engine import api as vid_api, compile as compile_mod, floor, footage, planner, qc, render as render_mod, work
from test_vid_fast import _make_qr_png


def _short_director_spec(tmp_path: Path, aspect: str = "4:5", dur_s: float = 18.0) -> tuple[dict, Path]:
    plan = planner.plan_film(
        {"brief": "Short warm SEA tuition workshop story for Pelita Maths Studio", "tone": "warm", "target_s": dur_s},
    )
    work_dir = tmp_path / f"dir_{aspect.replace(':', 'x')}"
    fmap = footage.resolve_plan_footage(plan, work_dir, aspect=aspect, allow_network=False)
    sp = planner.plan_to_film_spec(plan, aspect=aspect, footage_map=fmap)
    return sp, work_dir


def test_director_smoke_render_with_footage_sfx_multicue_and_edit_md(tmp_path, monkeypatch):
    monkeypatch.setenv("VID_ENGINE_FOOTAGE", "offline")
    monkeypatch.setenv("VID_ENGINE_TTS", "synth")
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    monkeypatch.setenv("VID_ENGINE_SFX", "synth")

    spec, work_dir = _short_director_spec(tmp_path, "4:5")
    res = render_mod.render(spec, work_dir, strict=True, quality="draft", base_dir=work_dir, snap_beats=True)
    rep = res["report"]
    assert rep["ok"] is True and rep["score"] == 100 and rep["fails"] == 0, rep["issues"]
    assert (rep["width"], rep["height"]) == (1080, 1350)
    assert rep["music_cues"] == 2 and rep["sfx_events"] >= 3
    assert res["video"].is_file() and 0 < res["video"].stat().st_size < 15_000_000
    assert res["edit_md"].is_file() and "Footage Trims, Casting, Licences & Credits" in res["edit_md"].read_text(encoding="utf-8")


def test_playwright_fallback_renderer_and_16x9_aspect(tmp_path, monkeypatch):
    monkeypatch.setenv("VID_ENGINE_RENDERER", "playwright")
    monkeypatch.setenv("VID_ENGINE_FOOTAGE", "offline")
    monkeypatch.setenv("VID_ENGINE_TTS", "synth")
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    monkeypatch.setenv("VID_ENGINE_SFX", "synth")

    spec = floor.build_spec({
        "brief": "Short smoke film for Harbor Tea Studio (fictional example data, not real).",
        "story": "S6", "style": "apple-reveal", "length": "4.5", "aspect": "16:9",
        "claims": ["Steeped fresh in 4 minutes", "Checked before pickup"],
    })
    out = tmp_path / "pw_16x9"
    res = render_mod.render(spec, out, strict=True)
    rep = res["report"]
    assert rep["renderer"] == "playwright-fallback"
    assert (rep["width"], rep["height"]) == (1920, 1080)
    assert rep["ok"] is True and rep["fails"] == 0, rep["issues"]


def test_greenscreen_keying_and_frame_qc_probes(tmp_path):
    raw_green = tmp_path / "green_plate.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", "color=c=#141824:s=1280x720:r=24:d=1.2",
        "-vf", "drawbox=x=320:y=120:w=640:h=440:color=#00FF00:t=fill",
        "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv444p", str(raw_green),
    ], check=True)
    assert any(i["rule"] == "chroma_green" for i in qc.check_video_file(raw_green, max_mb=15.0))

    capture = tmp_path / "screen.png"
    Image.new("RGB", (640, 440), (30, 58, 138)).save(capture)
    keyed = tmp_path / "keyed.mp4"
    compile_mod.key_greenscreen_clip(
        raw_green, capture, [480, 180, 960, 660], dur=1.2, width=1920, height=1080, fps=24, out_mp4=keyed,
    )
    assert not any(i["rule"] == "chroma_green" for i in qc.check_video_file(keyed, max_mb=15.0))
    assert any(i["rule"] == "file_size" for i in qc.check_video_file(keyed, max_mb=0.0001))

    qr_png = _make_qr_png(tmp_path / "qr_frame.png", size=360)
    qr_vid = tmp_path / "qr_vid.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", "2.2", "-i", str(qr_png),
        "-vf", "scale=540:540:flags=neighbor,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:white", "-r", "24",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(qr_vid),
    ], check=True)
    assert any(i["rule"] == "no_qr_codes" for i in qc.check_video_file(qr_vid, max_mb=15.0))

    # Real screen-recording auto-crop (`auto_crop_demo_panel`): strips outer letterbox/chrome & crops active UI panel
    raw_demo = tmp_path / "screen_rec.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", "color=c=#080A0F:s=1920x1080:r=24:d=1.5",
        "-vf", "drawbox=x=260:y=140:w=1400:h=820:color=#1E293B:t=fill,drawbox=x='320+t*90':y=260:w=520:h=160:color=#38BDF8:t=fill",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(raw_demo),
    ], check=True)
    cropped_demo = tmp_path / "demo_cropped.mp4"
    cinfo = compile_mod.auto_crop_demo_panel(raw_demo, dst_w=960, dst_h=600, dur=1.2, fps=24, out_mp4=cropped_demo)
    assert cropped_demo.is_file() and cinfo["crop_rect"][2] < 1920 and cinfo["crop_rect"][0] > 0


def test_stand_in_model_repairs_bad_spec_through_shared_harness(tmp_path, monkeypatch):
    good = floor.build_spec({
        "brief": "Short test", "story": "S6", "style": "apple-reveal", "length": "5",
        "aspect": "16:9", "claims": ["Ready in 4 minutes", "Checked twice"],
    })
    bad = copy.deepcopy(good)
    bad["scenes"][0]["headline"] = "Built with Sora \u2014 visit https://bad.example"
    replies = [json.dumps(bad), json.dumps(good)]
    prompts_seen = []

    def fake_ask(sys_p, user_p, **kw):
        prompts_seen.append(user_p)
        return replies.pop(0), {"model": "reason", "input_tokens": 100, "output_tokens": 100}

    monkeypatch.setattr(studio_model, "available", lambda: True)
    monkeypatch.setattr(studio_model, "ask", fake_ask)

    res = work.write(
        {"brief": "Short test", "story": "S6", "style": "apple-reveal", "length": "5s",
         "aspect": "16:9", "claims": ["Ready in 4 minutes", "Checked twice"]},
        tmp_path / "repaired",
        do_render=False,
    )
    assert res["rounds"] == 1 and res["report"]["ok"] is True
    assert "no_dashes" in prompts_seen[1] and "no_urls" in prompts_seen[1]


def test_studio_storybook_single_shot_actions_and_nl_chat_edits(tmp_path, monkeypatch, policy):
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setenv("VID_ENGINE_FOOTAGE", "offline")
    monkeypatch.setenv("VID_ENGINE_TTS", "synth")
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    monkeypatch.setenv("VID_ENGINE_SFX", "synth")
    monkeypatch.setattr(studio_model, "available", lambda: False)

    core = TestClient(vid_api.create_app())
    cat = core.get("/catalog").json()
    assert len(cat["tones"]) == 4 and len(cat["sfx_cues"]) >= 6 and cat["slogan"] == "Do more. Hire less."

    from deck_engine.studio import app as studio_app
    monkeypatch.setattr(studio_app, "STORE", tmp_path / "store")
    c = TestClient(studio_app.create_app())

    assert 'data-mode="storybook"' in c.get("/video/").text       # the page names it in Chinese or English

    # Create project and run fast build
    proj = c.post("/api/video/projects").json()
    pid = proj["id"]
    c.post(f"/api/video/projects/{pid}/chat", json={
        "message": "Audience: mobile social. Story: S1 twist. Style: heartwarming. Length: 16s 4:5. "
                   "Assets: phone chat + bf_emma + warm-piano. Claims: Fresh batch at 6 AM | Sorted at closing",
    })
    jid = c.post(f"/api/video/projects/{pid}/build", json={"director": True}).json()["job"]
    deadline = time.time() + 180
    job = None
    while time.time() < deadline:
        job = c.get(f"/api/jobs/{jid}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.25)
    assert job and job["status"] == "done", job
    vid = job["result"]["version"]

    ver = c.get(f"/api/video/versions/{vid}").json()
    assert ver["ok"] is True and ver["has_director_md"] is True and ver["has_edit_md"] is True
    assert c.get(f"/api/video/versions/{vid}/thumb/SH01.jpg").status_code == 200
    assert "Character Bible" in c.get(f"/api/video/versions/{vid}/file/director.md").text
    assert "Footage Trims, Casting, Licences & Credits" in c.get(f"/api/video/versions/{vid}/file/edit.md").text

    # Natural-language edit through chat ('make shot 4 slower')
    orig_d4 = ver["spec"]["scenes"][3]["dur"]
    nl_res = c.post(f"/api/video/projects/{pid}/chat", json={"message": "make shot 4 slower"}).json()
    assert nl_res["patched_version"] == vid
    assert nl_res["spec"]["scenes"][3]["dur"] > orig_d4

    # Single-shot Storybook actions: swap footage & reorder without re-planning whole film
    sw_res = c.post(f"/api/video/versions/{vid}/shot", json={"action": "swap_footage", "shot_index": 1}).json()
    assert sw_res["report"]["ok"] is True
    ro_res = c.post(f"/api/video/versions/{vid}/shot", json={"action": "reorder", "shot_index": 1, "to_index": 2}).json()
    assert ro_res["spec"]["scenes"][2]["id"] == "SH02"

    # Panel review
    pj = c.post(f"/api/video/versions/{vid}/panel").json()["job"]
    while c.get(f"/api/jobs/{pj}").json()["status"] == "running":
        time.sleep(0.1)
    pj_res = c.get(f"/api/jobs/{pj}").json()
    assert pj_res["status"] == "done" and pj_res["result"]["verdict"] == "pass"
