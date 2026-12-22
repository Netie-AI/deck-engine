"""Film as a part of Media: the person's own words, the voice from the plaza, a computer without ffmpeg, and what a
request or a brief may not reach."""
from __future__ import annotations

import http.client
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fake_plaza import Plaza
from media_engine import plaza
from vid_engine import nl_edit, plain, qc, spec as spec_mod, tools, voices, work

ROOT = Path(__file__).resolve().parents[1]
ZH = "安全周从周一开始\n戴好头盔再进门 | 请先戴好头盔，再走进大门。\n周二 14:00 消防演练\n每组最多 30 人\n有问题找安全员"


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    for k in ("ASCEND_API_KEY", "ASCEND_API_FREE", "ASCEND_API_DEF", "ASCEND_API_MAX", "ASCEND_API_TIER", "DECK_STUDIO_KEY_REACH", "VID_ENGINE_TTS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MEDIA_BACKOFF", "0.01")
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    monkeypatch.setenv("VID_ENGINE_SFX", "synth")
    monkeypatch.setenv("VID_ENGINE_FOOTAGE", "offline")


@pytest.fixture
def studio(tmp_path, monkeypatch, policy):
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    from deck_engine.studio import app, model
    monkeypatch.setattr(app, "STORE", tmp_path / "store")
    monkeypatch.setattr(model, "available", lambda: False)
    return TestClient(app.create_app(), base_url="http://127.0.0.1")


def _wait(c, jid, secs=300):
    end = time.time() + secs
    while time.time() < end:
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] != "running":
            return j
        time.sleep(.2)
    raise AssertionError("the job did not end")


def _film(c, brief=ZH, **kw):
    pid = c.post("/api/video/projects").json()["id"]
    j = _wait(c, c.post(f"/api/video/projects/{pid}/script", json={"brief": brief, **kw}).json()["job"])
    assert j["status"] == "done", j
    return pid, j["result"]["version"]


def _no_ffmpeg(monkeypatch):
    from media_engine import film
    monkeypatch.setattr(film, "ffmpeg", lambda: None)


# ---------------------------------------------------------------- own words

def test_one_line_is_one_shot_and_nothing_is_added():
    got = plain.read(ZH)
    assert [s["show"] for s in got["shots"]] == ["安全周从周一开始", "戴好头盔再进门", "周二 14:00 消防演练", "每组最多 30 人", "有问题找安全员"]
    assert got["shots"][1]["say"] == "请先戴好头盔，再走进大门。" and got["lang"] == "zh"
    sp = plain.build(got)
    assert spec_mod.validate(sp) == []
    shown = " ".join(t for _p, t in spec_mod.onscreen_entries(sp))
    assert set(re.findall(r"[A-Za-z]{3,}", shown)) == set(), "no slogan, brand or concept label may appear in a colleague's film"
    assert [s["no_caption"] for s in sp["scenes"]] == [True, False, True, True, True]


def test_a_request_becomes_a_title_and_up_to_stays():
    got = plain.read("Make a 20s vertical video about safety week. Helmets on before the gate. Up to 30 people per group.")
    assert got["title"] == "Safety week" and got["aspect"] == "9:16"
    assert got["shots"][2]["show"] == "Up to 30 people per group"
    assert plain.read("做一个30秒的安全周宣传片，周一戴头盔检查，周二消防演练")["title"] == "安全周"
    from vid_engine import floor, planner
    assert planner.clean_line("up to 30% off") == floor.clean_copy("up to 30% off") == "up to 30% off"


@pytest.mark.parametrize("bad", ["", "  \n ", "x" * 400, "\n".join(f"line {i}" for i in range(30))])
def test_a_brief_that_cannot_be_a_film_says_why(bad):
    with pytest.raises(plain.PlainError):
        plain.build(plain.read(bad))


def test_figures_and_links_not_in_the_brief_are_found():
    assert plain.unwritten([{"show": "98% done", "say": "see https://x.example"}], "done") == ["98", "https://x.example"]
    assert plain.unwritten([{"show": "周二 14:00", "say": "周二 14:00"}], ZH) == []


def test_a_model_that_adds_facts_is_sent_back_then_the_own_lines_win(tmp_path, monkeypatch):
    from deck_engine.studio import model
    said = []
    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", lambda s, u, **k: (said.append(u) or json.dumps({"shots": [{"show": "Safety week", "say": "Safety week"}, {"show": "Saves 40 lives", "say": "It saves 40 lives."}]}), {}))
    _no_ffmpeg(monkeypatch)
    r = work.write_own("Safety week. Helmets on before the gate.", tmp_path, write_with_model=True)
    assert len(said) == 2 and "40" in said[1]
    assert r["by"] == "your lines" and "40" in r["note"] and "40" not in json.dumps(r["spec"]["scenes"])


def test_own_words_keep_the_secret_and_placeholder_rules():
    ok = plain.build(plain.read("AI class\nClaude and search, see www.example.com"))
    assert qc.review(spec=ok)["fails"] == 0
    bad = plain.build(plain.read("AI class\nkey is sk-abcdefghijklmnop1234\nTBD"))
    assert {"no_secrets", "placeholder"} <= {i["rule"] for i in qc.review(spec=bad)["issues"]}


def test_edits_said_in_chinese():
    sp = plain.build(plain.read(ZH))
    assert nl_edit.apply_instruction(sp, "第2镜慢一点")[0]["scenes"][1]["dur"] > sp["scenes"][1]["dur"]
    got = nl_edit.apply_instruction(sp, "第 3 镜旁白改成：最多 30 人，不要迟到")[0]["scenes"][2]
    assert got["vo_line"] == "最多 30 人，不要迟到" and got["no_caption"] is False
    assert nl_edit.apply_instruction(sp, "你好")[1].startswith("Nothing was changed")


# ---------------------------------------------------------------- voice

def test_the_free_key_reads_and_a_paid_key_only_when_allowed(tmp_path, monkeypatch):
    from vid_engine import audio
    p = Plaza({"free-key-1": {plaza.VOICE_MODEL}, "paid-key-2": {plaza.VOICE_MODEL}})
    try:
        monkeypatch.setenv("MEDIA_BASE_URL", p.url)
        monkeypatch.setenv("ASCEND_API_MAX", "paid-key-2")
        v = voices.PREFIX + plaza.VOICES[0]
        assert voices.state()["voices"][0]["paid"] is True
        with voices.allow_paid(False):
            pcm, how = audio.synthesize_utterance("戴好头盔", voice_id=v)
            assert how == "silent" and not pcm.any() and "free key" in voices.notes()[0] and not p.orders
        with voices.allow_paid(True):
            pcm, how = audio.synthesize_utterance("戴好头盔", voice_id=v)
        assert how == "plaza" and pcm.size == 19200 and p.orders[-1]["_key"] == "paid-key-2"
        monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
        with voices.allow_paid(False):
            audio.synthesize_utterance("戴好头盔", voice_id=v)
        assert p.orders[-1]["_key"] == "free-key-1" and voices.state()["voices"][0]["paid"] is False
    finally:
        p.close()


def test_no_voice_is_silence_and_said_never_a_hum():
    from vid_engine import audio
    pcm, how = audio.synthesize_utterance("Helmets on before the gate.", voice_id="bf_emma")
    if not audio.kokoro_ready():
        assert how == "silent" and not pcm.any()
    sp = plain.build(plain.read(ZH), voice="plaza:x")
    rep = qc.review(spec=sp, extra={"vo_method": "partial", "voice_notes": ["the plaza said no"]})
    assert any(i["rule"] == "voice" and i["severity"] == "fail" and "the plaza said no" in i["msg"] for i in rep["issues"])
    assert any(i["rule"] == "voice" and i["severity"] == "warn" for i in qc.review(spec=sp, extra={"vo_method": "silent"})["issues"])


# ---------------------------------------------------------------- without the optional parts

def test_the_studio_starts_without_loading_any_heavy_part():
    code = ("import sys, vid_engine.router as r; from vid_engine import tools; r.video_catalog(); tools.missing();"
            "print([m for m in ('kokoro_onnx','faster_whisper','torch','chatterbox','cv2') if m in sys.modules])")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert out.stdout.strip().endswith("[]"), out.stdout + out.stderr[-800:]


def test_hyperframes_is_never_installed_unasked(monkeypatch, tmp_path):
    from vid_engine import render
    monkeypatch.setenv("VID_ENGINE_CACHE", str(tmp_path))
    monkeypatch.delenv("VID_ENGINE_BOOTSTRAP_HF", raising=False)
    monkeypatch.setattr(render.shutil, "which", lambda n: None if n == "hyperframes" else f"/x/{n}")
    monkeypatch.setattr(render.subprocess, "run", lambda *a, **k: pytest.fail("npm was run"))
    assert render.hyperframes_bin() is None


def test_without_ffmpeg_there_is_a_preview_and_a_plain_reason(studio, monkeypatch):
    _no_ffmpeg(monkeypatch)
    pid, vid = _film(studio)
    v = studio.get(f"/api/video/versions/{vid}").json()
    assert v["has_mp4"] is False and v["fails"] == 0 and v["report"]["skipped"][0]["rule"] == "video"
    assert "安全周从周一开始" in studio.get(f"/api/video/versions/{vid}/file/preview.html").text
    r = studio.post(f"/api/video/versions/{vid}/shot", json={"action": "rewrite", "shot_index": 0, "headline": "安全月"}).json()
    assert r["spec"]["scenes"][0]["headline"] == r["spec"]["scenes"][0]["vo_line"] == "安全月"
    j = _wait(studio, studio.post(f"/api/video/versions/{vid}/render", json={}).json()["job"])
    assert j["status"] == "error" and "MEDIA_FFMPEG" in j["error"]
    can = {c["id"]: c for c in studio.get("/api/video/info").json()["can"]}
    assert can["mp4"]["on"] is False and "ffmpeg" in can["mp4"]["zh"]


def test_probe_reads_a_file_without_ffprobe(tmp_path, monkeypatch):
    if not tools.ffmpeg():
        pytest.skip("no ffmpeg")
    f = tmp_path / "a.mp4"
    subprocess.run([tools.ff(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=2", "-pix_fmt", "yuv420p", str(f)], check=True)
    real = tools.shutil.which
    monkeypatch.setattr(tools.shutil, "which", lambda n: None if n == "ffprobe" else real(n))
    monkeypatch.setattr(tools.Path, "with_name", lambda self, n: tmp_path / "none")
    v = tools.probe(f)["streams"][0]
    assert (v["width"], v["height"], int(v["nb_frames"])) == (320, 180, 50)


# ---------------------------------------------------------------- what may not be reached

@pytest.mark.parametrize("url,addr", [
    ("http://localhost/", "127.0.0.1"), ("http://intranet.example/", "10.1.2.3"), ("https://x.example/", "192.168.0.9"), ("http://meta.example/", "169.254.169.254"),
    ("http://six.example/", "::1"), ("http://map.example/", "::ffff:10.0.0.1"), ("http://zero.example/", "0.0.0.0"), ("http://cgn.example/", "100.64.0.1")])
def test_a_page_on_a_private_address_is_not_read(url, addr, monkeypatch):
    monkeypatch.setattr(tools.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 80)), (0, 0, 0, "", (addr, 80))])
    monkeypatch.setattr(tools.socket, "create_connection", lambda *a, **k: pytest.fail("it connected"))
    with pytest.raises(tools.ToolError):
        tools.fetch(url)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/x", "http://example.com:8080/", "http://user:pw@example.com/", "gopher://x"])
def test_only_plain_web_pages(url):
    with pytest.raises(tools.ToolError):
        tools.fetch(url)


def test_a_redirect_is_checked_again(monkeypatch):
    seen = []

    class Sock:
        def close(self): pass

    class R:
        status = 302
        def getheader(self, _n): return "http://inside.example/secret"

    monkeypatch.setattr(tools.socket, "getaddrinfo", lambda h, *a, **k: [(0, 0, 0, "", ("93.184.216.34" if h == "out.example" else "10.0.0.5", 80))])
    monkeypatch.setattr(tools.socket, "create_connection", lambda a, **k: seen.append(a[0]) or Sock())
    monkeypatch.setattr(http.client.HTTPConnection, "request", lambda *a, **k: None)
    monkeypatch.setattr(http.client.HTTPConnection, "getresponse", lambda self: R())
    with pytest.raises(tools.ToolError, match="not a public address"):
        tools.fetch("http://out.example/")
    assert seen == ["93.184.216.34"], "the connection goes to the address that was checked, and only there"


def test_paths_from_a_request_stay_inside_the_film(studio, monkeypatch, tmp_path):
    _no_ffmpeg(monkeypatch)
    pid, vid = _film(studio)
    (tmp_path / "store" / "secret.json").write_text("{}")
    for p in ("..%2Ffilm.json", "..%2F..%2Freport.json", "%2e%2e%2fmeta.json"):
        assert studio.get(f"/api/video/versions/{vid}/file/composition/assets/{p}").status_code == 404
        assert studio.get(f"/api/video/versions/{vid}/file/{p}").status_code == 404
    sp = studio.get(f"/api/video/versions/{vid}").json()["spec"]
    for scene in ("../../evil", "a/b", "..", "x" * 60):
        assert studio.post(f"/api/video/versions/{vid}/preview", json={"spec": {**sp, "scenes": [{**sp["scenes"][0], "id": scene}]}}).status_code == 422
    for src in ("../../../secret.json", "/etc/passwd", "http://10.0.0.1/a.mp4", "C:\\x.mp4"):
        bad = {**sp, "assets": [{"id": "a", "kind": "video", "src": src, "licence": "own"}]}
        assert studio.post(f"/api/video/versions/{vid}/preview", json={"spec": bad}).status_code == 422
    assert tools.inside(tmp_path / "store", "../x") is None
    (tmp_path / "store2").mkdir()
    (tmp_path / "store2" / "x").write_text("x")
    assert tools.inside(tmp_path / "store", "../store2/x") is None


def test_a_playlist_with_a_video_name_is_refused(studio, monkeypatch):
    if not tools.ffmpeg():
        pytest.skip("no ffmpeg")
    with monkeypatch.context() as m:
        _no_ffmpeg(m)
        _pid, vid = _film(studio)
    r = studio.post(f"/api/video/versions/{vid}/upload-clip?shot_index=0&filename=a.mp4", content=b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n")
    assert r.status_code == 422 and "not a video" in r.json()["error"]


def test_the_preview_runs_in_its_own_box(studio, monkeypatch):
    _no_ffmpeg(monkeypatch)
    _pid, vid = _film(studio, brief="Hello <img src=x onerror=alert(1)>\nSecond line")
    r = studio.get(f"/api/video/versions/{vid}/file/preview.html")
    csp = r.headers["content-security-policy"]
    assert "sandbox allow-scripts;" in csp and "default-src 'none'" in csp and "allow-same-origin" not in csp
    assert "<img src=x" not in r.text
    js = (ROOT / "vid_engine/static/vidstudio.js").read_text("utf-8")
    for line in js.splitlines():
        if "innerHTML = `" in line:
            for v in re.findall(r"\$\{([^}]+)\}", line):
                assert v.startswith("esc(") or v in ("trnBadge", "idx + 1"), f"text goes into the page unescaped: {v}"


# ---------------------------------------------------------------- one Media class

def test_film_is_a_part_of_media_and_not_a_tab_of_its_own(studio):
    page = studio.get("/video/").text
    assert "/static/shell.js" in page and 'href="/media/" class="on"' in page
    shell = studio.get("/static/shell.js").text
    assert re.findall(r'^    \["(\w+)", "/', shell, re.M) == ["home", "deck", "doc", "app", "media", "project"] and 'path.startsWith("/video/") ? "media"' in shell
    assert '"film", "Film", "短片"' in studio.get("/media/static/media.js").text
    assert studio.get("/api/video/media-clips").json() == {"clips": []}


def test_an_own_film_as_a_real_mp4(studio):
    if not tools.ffmpeg():
        pytest.skip("no ffmpeg")
    _pid, vid = _film(studio, brief="安全周\n戴好头盔 | 请先戴好头盔。", aspect="4:5")
    v = studio.get(f"/api/video/versions/{vid}").json()
    assert v["has_mp4"] and v["fails"] == 0, v["report"]["issues"]
    assert (v["report"]["width"], v["report"]["height"], v["report"]["vo_method"]) == (1080, 1350, "silent")
    assert studio.get(f"/api/video/versions/{vid}/thumb/S02.jpg").headers["content-type"] == "image/jpeg"
    assert studio.get("/api/activity").json()[0]["engine"] == "film"


def test_every_frame_waits_for_the_picture_of_its_clip(tmp_path):
    """The Chrome route took a frame before the clip had reached that moment: black or stuck pictures on a busy computer."""
    if not tools.ffmpeg():
        pytest.skip("no ffmpeg")
    import numpy as np
    from playwright.sync_api import sync_playwright
    from vid_engine import compile as compile_mod, render
    src = tmp_path / "clips" / "s02.mp4"
    src.parent.mkdir()
    # red for the first second, then blue
    subprocess.run([tools.ff(), "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=640x360:r=25:d=1", "-f", "lavfi", "-i", "color=c=blue:s=640x360:r=25:d=4",
                    "-filter_complex", "[0][1]concat=n=2", "-pix_fmt", "yuv420p", str(src)], check=True)
    sp = plain.build(plain.read("Title\nSecond"))
    sp["assets"] = [{"id": "c", "kind": "video", "src": "clips/s02.mp4", "licence": "own"}]
    sp["scenes"][1]["asset"] = "c"
    comp = compile_mod.compile_composition(sp, tmp_path, base_dir=tmp_path)
    start = sp["scenes"][0]["dur"]
    with sync_playwright() as p:
        b = render._launch_chromium(p, ["--no-sandbox"])
        page = b.new_page(viewport={"width": comp["width"], "height": comp["height"]})
        page.goto(comp["preview_path"].resolve().as_uri())
        seen = []
        for t in (start + 1.6, start + .4, start + 1.7):        # out of order: nothing may be left over from the last frame
            page.evaluate(f"window.__vidSettle({t})")
            page.screenshot(path=str(tmp_path / "f.png"))
            from PIL import Image
            r, _g, bl = np.asarray(Image.open(tmp_path / "f.png").convert("RGB"))[600:900, 1500:1850].reshape(-1, 3).mean(0)
            seen.append("red" if r > bl + 10 else "blue" if bl > r + 10 else f"neither ({r:.0f}, {bl:.0f})")
        b.close()
    assert seen == ["blue", "red", "blue"]
