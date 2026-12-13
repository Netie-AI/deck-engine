"""End-to-end render, green-screen keying, frame-level QC probes, API and Studio router tests for `vid_engine`."""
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
from vid_engine import api as vid_api, compile as compile_mod, floor, qc, render as render_mod, work
from test_vid_fast import _make_qr_png


def _short_spec(aspect: str = "16:9", dur_s: float = 5.0) -> dict:
    return floor.build_spec({
        "brief": "Short smoke film for Northgate Pharmacy (fictional example data, not real).",
        "audience": "Customers on mobile",
        "story": "S6",
        "style": "apple-reveal",
        "length": str(dur_s),
        "aspect": aspect,
        "assets": "Phone chat + product stage + bf_emma + warm-piano",
        "claims": [
            "Ready in 3 minutes",
            "Every refill checked",
            "Live status on screen",
        ],
    })


def test_5s_smoke_render_passes_qc_gate_and_builds_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    spec = _short_spec("16:9", 5.0)
    out = tmp_path / "smoke"
    res = render_mod.render(spec, out, strict=True, quality="draft")
    rep = res["report"]
    assert rep["ok"] is True and rep["score"] == 100 and rep["fails"] == 0, rep["issues"]
    assert res["video"].is_file() and 0 < res["video"].stat().st_size < 15_000_000
    assert res["poster"].is_file() and res["contact"].is_file()
    assert (rep["width"], rep["height"]) == (1920, 1080)


def test_playwright_fallback_renderer_and_4x5_aspect(tmp_path, monkeypatch):
    monkeypatch.setenv("VID_ENGINE_RENDERER", "playwright")
    monkeypatch.setenv("VID_ENGINE_TTS", "synth")
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    spec = _short_spec("4:5", 4.0)
    out = tmp_path / "pw_4x5"
    res = render_mod.render(spec, out, strict=True)
    rep = res["report"]
    assert rep["renderer"] == "playwright-fallback"
    assert (rep["width"], rep["height"]) == (1080, 1350)
    assert rep["ok"] is True and rep["fails"] == 0, rep["issues"]


def test_greenscreen_keying_eliminates_chroma_green_and_qc_catches_unkeyed_or_qr_frames(tmp_path):
    # Create a synthetic 1.2s clip with a bright #00FF00 green screen box
    raw_green = tmp_path / "green_plate.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", "color=c=#141824:s=1280x720:r=24:d=1.2",
        "-vf", "drawbox=x=320:y=120:w=640:h=440:color=#00FF00:t=fill",
        "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv444p", str(raw_green),
    ], check=True)

    # Unkeyed green video must fail `chroma_green`
    unkeyed_issues = qc.check_video_file(raw_green, max_mb=15.0)
    assert any(i["rule"] == "chroma_green" and i["severity"] == "fail" for i in unkeyed_issues)

    # Keying a real capture over the green screen removes all #00FF00 pixels
    capture = tmp_path / "screen.png"
    Image.new("RGB", (640, 440), (30, 58, 138)).save(capture)
    keyed = tmp_path / "keyed.mp4"
    compile_mod.key_greenscreen_clip(
        raw_green, capture, [480, 180, 960, 660],
        dur=1.2, width=1920, height=1080, fps=24, out_mp4=keyed,
    )
    keyed_issues = qc.check_video_file(keyed, max_mb=15.0)
    assert not any(i["rule"] == "chroma_green" for i in keyed_issues), keyed_issues

    # Over-budget check (`max_mb=0.0001`) must fail `file_size`
    size_issues = qc.check_video_file(keyed, max_mb=0.0001)
    assert any(i["rule"] == "file_size" and i["severity"] == "fail" for i in size_issues)

    # Frame containing a QR code (both padded square QR and stretched QR) must fail `no_qr_codes`
    qr_png = _make_qr_png(tmp_path / "qr_frame.png", size=360)
    qr_vid = tmp_path / "qr_vid.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", "2.2", "-i", str(qr_png),
        "-vf", "scale=540:540:flags=neighbor,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:white", "-r", "24",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(qr_vid),
    ], check=True)
    qr_issues = qc.check_video_file(qr_vid, max_mb=15.0)
    assert any(i["rule"] == "no_qr_codes" and i["severity"] == "fail" for i in qr_issues)


def test_stand_in_model_repairs_bad_spec_through_shared_harness(tmp_path, monkeypatch):
    good = _short_spec("16:9", 5.0)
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
         "aspect": "16:9", "claims": ["Ready in 3 minutes", "Every refill checked"]},
        tmp_path / "repaired",
        do_render=False,
    )
    assert res["rounds"] == 1
    assert res["report"]["ok"] is True and res["report"]["fails"] == 0
    assert len(prompts_seen) == 2
    assert "no_dashes" in prompts_seen[1] and "no_urls" in prompts_seen[1] and "no_vendor_models" in prompts_seen[1]


def test_standalone_api_and_studio_video_router_http_flow(tmp_path, monkeypatch, policy):
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setenv("VID_ENGINE_TTS", "synth")
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    monkeypatch.setattr(studio_model, "available", lambda: False)

    # 1. Standalone engine HTTP API (`vid_engine.api`, no keys)
    core = TestClient(vid_api.create_app())
    assert core.get("/health").json()["ok"] is True
    cat = core.get("/catalog").json()
    assert len(cat["export_presets"]) == 3 and len(cat["structures"]) == 8

    comp = core.post("/compose", json={"intake": {"brief": "Demo", "story": "S1", "length": "5"}}).json()
    assert comp["spec"]["kind"] == "film"
    prev = core.post("/preview", json={"spec": comp["spec"]})
    assert prev.status_code == 200 and "window.__vidSeek" in prev.json()["preview_html"]

    # Strict render refuses a spec with a secret leak (422)
    leaked = copy.deepcopy(comp["spec"])
    leaked["scenes"][0]["headline"] = "sk-secretkey1234567890"
    leaked["onscreen_copy"].append("sk-secretkey1234567890")
    r_bad = core.post("/render", json={"spec": leaked, "strict": True})
    assert r_bad.status_code == 422 and r_bad.json()["error"] == "governance"

    # 2. Studio Video tab router (`/video/` and `/api/video/...`)
    from deck_engine.studio import app as studio_app
    monkeypatch.setattr(studio_app, "STORE", tmp_path / "store")
    c = TestClient(studio_app.create_app())

    html_res = c.get("/video/")
    assert html_res.status_code == 200 and "Video Studio" in html_res.text

    proj = c.post("/api/video/projects").json()
    pid = proj["id"]

    # Chat turn 1 -> asks questions
    t1 = c.post(f"/api/video/projects/{pid}/chat", json={"message": "Promo for Fictional Bakery"}).json()
    assert t1["intake"]["ready"] is False and len(t1["intake"]["questions"]) == 6

    # Chat turn 2 -> settles and produces storyboard
    t2 = c.post(f"/api/video/projects/{pid}/chat", json={
        "message": "Audience: mobile social. Story: S2 warm. Style: heartwarming. Length: 5s 9:16. "
                   "Assets: phone chat + bf_emma + warm-piano. Claims: Warm sourdough at 7 AM | Baked every morning",
    }).json()
    assert t2["intake"]["ready"] is True and t2["storyboard"]["structure"] == "S2"

    # Build draft job -> poll until done
    jid = c.post(f"/api/video/projects/{pid}/build", json={}).json()["job"]
    deadline = time.time() + 90
    job = None
    while time.time() < deadline:
        job = c.get(f"/api/jobs/{jid}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.25)
    assert job and job["status"] == "done", job
    vid = job["result"]["version"]

    ver = c.get(f"/api/video/versions/{vid}").json()
    assert ver["ok"] is True and ver["aspect"] == "9:16" and ver["has_mp4"] is True

    # Timeline edit live preview (switch aspect to 4:5)
    edited_spec = copy.deepcopy(ver["spec"])
    edited_spec["meta"]["aspect"] = "4:5"
    p_edit = c.post(f"/api/video/versions/{vid}/preview", json={"spec": edited_spec, "save": True}).json()
    assert (p_edit["width"], p_edit["height"]) == (1080, 1350)

    # Panel review & MP4 file download
    pj = c.post(f"/api/video/versions/{vid}/panel").json()["job"]
    while c.get(f"/api/jobs/{pj}").json()["status"] == "running":
        time.sleep(0.1)
    pj_res = c.get(f"/api/jobs/{pj}").json()
    assert pj_res["status"] == "done", pj_res
    assert pj_res["result"]["verdict"] == "pass"

    mp4_bytes = c.get(f"/api/video/versions/{vid}/file/film.mp4").content
    assert len(mp4_bytes) > 1000
