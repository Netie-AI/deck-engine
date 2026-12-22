"""media_engine: the words are exact, money is spent once and only when allowed, and each gate can fail."""
from __future__ import annotations

import io
import json
import time

import pytest

from fake_plaza import Plaza, clip, scene
from media_engine import check, film, plan, plaza, prompts, refer, render, tools, work

IMG, VID, TTS = plaza.IMAGE_MODEL, plaza.VIDEO_MODEL, plaza.VOICE_MODEL
ZH = "帮我做一张AI课堂的培训海报，12月24日（周四）下午3点到4点，在5楼会议室，主讲：示例\n十五分钟看懂一个工具\nhttps://example.com/class"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ("ASCEND_API_FREE", "ASCEND_API_DEF", "ASCEND_API_KEY", "ASCEND_API_MAX", "ASCEND_API_TIER", "DECK_STUDIO_KEY_REACH", "MEDIA_PRICE_IMAGE", "MEDIA_PRICE_VIDEO", "PEXELS_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MEDIA_BACKOFF", "0.01")
    plaza._PRICES.clear()
    real = plaza.wait
    monkeypatch.setattr(plaza, "wait", lambda t, every=5, **kw: real(t, every=.01, **kw))
    from deck_engine.studio import model
    monkeypatch.setattr(model, "available", lambda: False)


@pytest.fixture
def server(monkeypatch):
    p = Plaza({"free-key-1": {IMG, VID, TTS}, "paid-key-2": {IMG, VID, TTS}}, {IMG: .5, VID: 2.0})
    monkeypatch.setenv("MEDIA_BASE_URL", p.url)
    yield p
    p.close()


def no_photos(monkeypatch):
    from deck_engine.studio import photos

    def off(*_a, **_k):
        raise photos.PhotoError("photo search is offline")
    monkeypatch.setattr(photos, "search", off)


# ---------------------------------------------------------------- the brief

def test_brief_is_read_without_a_model():
    s = plan.by_rules(ZH)
    t = s["text"]
    assert (s["use"], t["title"], s["link"]) == ("training", "AI课堂", "https://example.com/class")
    assert {f["icon"]: f["v"] for f in t["facts"]} == {"clock": "12月24日（周四）下午3点到4点", "map-pin": "5楼会议室", "user": "示例"}
    assert plan.untraced(s, ZH) == []
    e = plan.by_rules("Make a poster for the safety week. Tue 23 Dec 2026, 3:00 pm. at Level 5 Atrium. Wear your badge")
    assert e["lang"] == "en" and e["text"]["title"] == "Safety week" and e["text"]["facts"][0]["v"] == "Tue 23 Dec 2026, 3:00 pm"
    assert plan.by_rules("Day\n09:00 Welcome | \n10:00 Lunch")["text"]["rows"][0]["what"] == "Welcome"
    r = plan.by_rules("Workshop day\n09:00 Welcome | Mei\n09:30-10:30 Prompt basics | Arun")
    assert r["layout"] == "agenda" and r["text"]["rows"][1] == {"at": "09:30-10:30", "what": "Prompt basics", "who": "Arun"}


def test_the_order_itself_is_not_printed():
    for first in ("做一张海报", "帮我做一张手机海报", "Make a poster", "请帮我生成一张 A4 海报。"):
        s = plan.by_rules(first + "\nAI小课「十分钟做周报」\n时间：周四 12:30\n带上自己的电脑")
        assert s["text"]["title"] == "十分钟做周报" and s["text"]["subtitle"] == "带上自己的电脑", (first, s["text"])
        assert "海报" not in str(s["text"]) and "poster" not in str(s["text"]).lower()
    assert plan.by_rules("喜报\n祝贺项目组")["text"]["title"]


def test_an_empty_label_is_not_printed():
    s = plan.by_rules("喜报「交付之星」\n祝贺项目组\n落款：\n报名：")
    assert "落款" not in json.dumps(s, ensure_ascii=False) and s["text"]["kicker"] == "喜报"


def test_a_fact_nobody_wrote_is_caught():
    s = plan.by_rules(ZH)
    s["text"]["facts"][0]["v"] = "12月25日下午3点"
    s["text"]["foot"] = "报名 help@example.org"
    s["text"]["subtitle"] = "八分钟看懂一个工具"         # Chinese numerals count too
    s["link"] = "https://example.com/other"
    bad = " ".join(plan.untraced(s, ZH))
    assert "25" in bad and "八" in bad and "help@example.org" in bad and "example.com/other" in bad


def test_a_model_that_invents_a_date_is_sent_back_then_dropped(monkeypatch):
    from deck_engine.studio import model
    asked = []

    def ask(system, user, **kw):
        asked.append(user)
        return json.dumps({"use": "training", "layout": "split", "palette": "red", "scene": "a room", "text": {"title": "AI课堂 2027 特别版"}}), {"model": "m"}
    monkeypatch.setattr(model, "ask", ask)
    s, usage = plan.by_model(ZH)
    assert len(asked) == 2 and "2027" in asked[1] and "refused" in asked[1]
    assert s["text"]["title"] == "AI课堂" and "2027" in usage["fallback"]


def test_changes_in_words():
    s, did = plan.change(plan.by_rules(ZH), "标题改成 周四见；换成蓝色；手机长图；地点改成 3楼报告厅")
    assert s["text"]["title"] == "周四见" and s["palette"] == "blue" and s["size"] == "phone" and "3楼报告厅" in json.dumps(s, ensure_ascii=False)
    assert plan.change(s, "随便弄好看一点")[1] == []


def test_the_scene_never_asks_for_words():
    p = prompts.picture('工程师检查机柜，8K，横幅写着"欢迎客户"，不要水印', quiet="left")
    assert "欢迎客户" not in p and "8K" not in p and "水印" not in p and "素面" in p
    assert prompts.lint("a cat")["score"] < 40 < prompts.lint("engineer in a server hall, cool side light, 35 mm medium shot, brushed metal racks, calm working mood")["score"]
    assert [prompts.beats(x) for x in (3, 5, 9, 15)] == [1, 2, 3, 4]


# ---------------------------------------------------------------- keys and money

def test_free_key_first_and_a_paid_key_only_when_allowed(server, monkeypatch):
    monkeypatch.setenv("ASCEND_API_MAX", "paid-key-2")
    with pytest.raises(plaza.PlazaError) as e:
        plaza.submit({"model": IMG, "prompt": "x"}, paid=False)
    assert e.value.kind == "money" and server.orders == []
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    assert plaza.submit({"model": IMG, "prompt": "x"}).key == "ASCEND_API_FREE"
    server.keys["free-key-1"] = set()           # its group has no such model: the next key is used, and that is said
    t = plaza.submit({"model": IMG, "prompt": "x"})
    assert t.key == "ASCEND_API_MAX" and t.passed and "free" in t.passed[0]
    assert "paid-key-2" not in json.dumps(t.public())


def test_an_order_that_may_have_been_taken_is_never_sent_twice(server, monkeypatch):
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    for how in (504, 502, "drop"):
        server.seen.clear()
        server.behave = [how]
        with pytest.raises(plaza.PlazaError) as e:
            plaza.submit({"model": IMG, "prompt": "x"})
        assert e.value.kind == "unsure" and len(server.seen) == 1, how
    server.behave = [429, 503]                  # certainly not taken: tried again
    assert plaza.submit({"model": IMG, "prompt": "x"}).id


def test_key_never_leaves_in_an_error(server, monkeypatch):
    monkeypatch.setenv("ASCEND_API_FREE", "wrong-key-9")
    with pytest.raises(plaza.PlazaError) as e:
        plaza.submit({"model": IMG, "prompt": "x"})
    assert "wrong-key-9" not in str(e.value) and "***" in str(e.value)


def test_limit_and_price(server, monkeypatch, tmp_path):
    monkeypatch.setenv("ASCEND_API_MAX", "paid-key-2")
    it = work.new(tmp_path, "clip", "a boat on a calm sea at dawn")
    assert plaza.estimate("video", 5)["cost"] == 10.0
    with pytest.raises(work.MediaError, match="more than the 3.00"):
        work.make_clip(tmp_path, it["id"], {"seconds": 5}, paid=True, limit=3)
    assert server.orders == []
    server.prices.clear()
    plaza._PRICES.clear()
    assert plaza.estimate("video", 5)["cost"] is None
    with pytest.raises(work.MediaError, match="not known"):
        work.make_clip(tmp_path, it["id"], {"seconds": 5}, paid=True, limit=30)


def test_a_waiting_order_is_picked_up_not_bought_again(server, monkeypatch, tmp_path):
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    it = work.new(tmp_path, "picture", "ridges at dawn")
    body = {"model": IMG, "prompt": "p", "size": "640x640", "n": 1}
    monkeypatch.setattr(plaza, "wait", lambda *a, **k: (_ for _ in ()).throw(plaza.PlazaError("lost", "slow")))
    with pytest.raises(plaza.PlazaError):
        work.order(tmp_path, it, "image", body, 1, False, None, 5)
    again = work.load(tmp_path, it["id"])       # the laptop was closed: read back from disk
    monkeypatch.setattr(plaza, "wait", lambda *a, **k: {"status": "completed"})
    work.order(tmp_path, again, "image", body, 1, False, None, 5)
    assert len(server.orders) == 1 and again["orders"][0]["state"] == "done"


def test_a_failed_task_costs_nothing(server, monkeypatch, tmp_path):
    monkeypatch.setenv("ASCEND_API_MAX", "paid-key-2")
    server.fail = ["content refused"]
    it = work.new(tmp_path, "picture", "ridges at dawn")
    with pytest.raises(plaza.PlazaError, match="content refused"):
        work.order(tmp_path, it, "image", {"model": IMG, "prompt": "p", "size": "640x640", "n": 1}, 1, True, 1, 5)
    assert it["spent"] == [] and it["orders"][0]["state"] == "failed"


def test_a_login_page_is_not_a_picture(server, monkeypatch, tmp_path):
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    import fake_plaza
    monkeypatch.setattr(fake_plaza, "scene", lambda *a, **k: b"<html>please sign in</html>")
    t = plaza.submit({"model": IMG, "prompt": "p", "size": "640x640", "n": 1})
    plaza.wait(t)
    with pytest.raises(plaza.PlazaError, match="not a picture"):
        plaza.fetch(t, tmp_path, "x")
    assert not list(tmp_path.iterdir())


# ---------------------------------------------------------------- the judge

def reader():
    if check.read(scene(400, 300))[0] is None:
        pytest.skip("no RapidOCR on this machine")


def test_picture_with_letters_is_refused():
    reader()
    s = plan.by_rules(ZH)
    good, bad = check.art(scene(), s), check.art(scene(letters="AI KLASS 2O26"), s)
    assert good["score"] >= 80 and good["letters"] == []
    assert bad["score"] <= 55 and bad["letters"] and any(i["severity"] == "fail" for i in bad["issues"])


def test_blank_picture_is_refused():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (900, 900), (120, 120, 124)).save(b, "PNG")
    assert not work._good({"judged": check.art(b.getvalue(), plan.by_rules(ZH), ocr_on=False)})


def _finished(monkeypatch, tmp_path, spec, html_edit=None, **kw):
    from media_engine import poster
    if html_edit:
        real = poster.html
        monkeypatch.setattr(poster, "html", lambda *a, **k: html_edit(real(*a, **k)))
    r = render.make(spec, tmp_path / "p", ocr_on=False, repair=False, **kw)
    return {c["rule"]: c for c in r["report"]["checks"]}


def test_every_layout_passes_with_real_words(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(scene())
    briefs = {"agenda": "Workshop day\n09:00 Welcome | Mei\n09:30 Prompt basics | Arun\n10:30 Lunch", "figure": "战报「十二月交付」\n本月交付 128 台\n比计划提前 6 天"}
    for lay in plan.LAYOUTS:
        for size in ("a4", "phone", "wide", "banner"):
            s = plan.by_rules(briefs.get(lay, ZH), {"layout": lay, "size": size})
            assert s["layout"] == lay
            r = render.make(s, tmp_path / f"{lay}-{size}", f if plan.LAYOUTS[lay]["pic"] else None, look=check.art(f, s, ocr_on=False), ocr_on=False)
            assert r["report"]["ok"], (lay, size, r["repairs"], [c for c in r["report"]["checks"] if c["severity"] == "fail"])


def test_gates_can_fail(monkeypatch, tmp_path):
    s = plan.by_rules(ZH, {"layout": "type"})
    with monkeypatch.context() as m:
        assert _finished(m, tmp_path, s, lambda h: h.replace("AI课堂</h1>", "AI课掌</h1>"))["words"]["severity"] == "fail"
    with monkeypatch.context() as m:
        assert _finished(m, tmp_path, s, lambda h: h.replace("</style>", ".fk{font-size:9px!important}</style>"))["size"]["severity"] == "fail"
    with monkeypatch.context() as m:
        assert _finished(m, tmp_path, s, lambda h: h.replace("</style>", ".down .t{color:#c04850!important}</style>"))["contrast"]["severity"] == "fail"
    with monkeypatch.context() as m:
        c = _finished(m, tmp_path, s, lambda h: h.replace("</style>", ".subtitle{position:relative;top:-120px}</style>"))
        assert c["overlap"]["severity"] == "fail"
    with monkeypatch.context() as m:
        assert _finished(m, tmp_path, s, lambda h: h.replace("</style>", ".title{position:relative;left:-300px}</style>"))["inside"]["severity"] == "fail"


def test_letters_added_after_the_fact_are_seen(monkeypatch, tmp_path):
    reader()
    from media_engine import poster
    s = plan.by_rules(ZH, {"layout": "type"})
    real = poster.html
    monkeypatch.setattr(poster, "html", lambda *a, **k: real(*a, **k).replace("</body>", '<div style="position:absolute;top:90px;left:600px;font:700 60px Arial">SALE ENDS NOW</div></body>'))
    c = {x["rule"]: x for x in render.make(s, tmp_path / "p", repair=False)["report"]["checks"]}
    assert c["stray"]["severity"] == "fail" and "SALE" in c["stray"]["msg"] and c["read_back"]["severity"] == "pass"


def test_weak_veil_is_repaired_without_touching_a_word(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(scene(tone="light"))
    s = plan.by_rules(ZH, {"layout": "cover"})
    r = render.make(s, tmp_path / "p", f, look={"tone": "dark", "scrim": .02}, ocr_on=False)
    assert r["repairs"] and r["report"]["ok"] and r["spec"]["text"] == s["text"]


def test_files_are_real_text(tmp_path):
    from pptx import Presentation
    s = plan.by_rules(ZH, {"layout": "split"})
    render.make(s, tmp_path, ocr_on=False)
    sh = {x.name: x for x in Presentation(tmp_path / "poster.pptx").slides[0].shapes}
    assert sh["title"].text_frame.text == "AI课堂" and "Picture layer" in sh
    assert sh["title"].text_frame.word_wrap and sh["title"].left == sh["subtitle"].left     # no wrap: some readers centre the text on its box
    from PIL import Image
    assert Image.open(tmp_path / "poster.png").size == (2480, 3508)


# ---------------------------------------------------------------- the harness

def test_best_picture_is_kept_and_a_bad_round_is_asked_again(server, monkeypatch, tmp_path):
    reader()
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    no_photos(monkeypatch)
    server.letters = ["WELC0ME TEAM", ""]
    it = work.new(tmp_path, "poster", ZH)
    r = work.make_poster(tmp_path, it["id"], want={"layout": "split"}, n=2)
    it = work.load(tmp_path, it["id"])
    assert r["ok"] and len(server.orders) == 2 and len(it["pictures"]) == 4
    kept = next(p for p in it["pictures"] if p["id"] == it["picked"])
    assert kept["order"] == "task_0002" and kept["judged"]["letters"] == []
    assert all("AI课堂" not in o["prompt"] and "12月" not in o["prompt"] for o in server.orders)      # the words never go to the picture model
    again = work.new(tmp_path, "poster", ZH)    # same scene again: nothing is ordered
    work.make_poster(tmp_path, again["id"], want={"layout": "split"})
    assert len(server.orders) == 2


def test_no_key_no_network_still_gives_a_checked_poster(monkeypatch, tmp_path):
    no_photos(monkeypatch)
    it = work.new(tmp_path, "poster", ZH)
    r = work.make_poster(tmp_path, it["id"], want={"layout": "cover"})
    it = work.load(tmp_path, it["id"])
    assert r["ok"] and it["picked"] is None and any("own drawing" in x["msg"] for x in it["log"])
    d = tmp_path / "media" / it["id"] / "v1"
    assert all((d / f).stat().st_size > 5000 for f in ("poster.png", "poster.pdf", "poster.pptx", "poster.jpg"))


def test_changes_are_remembered_for_the_next_one(tmp_path):
    a = plan.by_rules(ZH)
    b = {**a, "palette": "green", "layout": "frame"}
    work.remember(tmp_path, a, b)
    assert work.memory(tmp_path)["training"] == {"layout": "frame", "palette": "green"}
    work.forget(tmp_path)
    assert work.memory(tmp_path) == {}


def test_personal_data_does_not_reach_the_picture_model(server, monkeypatch, tmp_path):
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    it = work.new(tmp_path, "picture", "portrait of the owner of 900101-14-5566 at a desk")
    with pytest.raises(work.MediaError, match="person"):
        work.make_pictures(tmp_path, it["id"], {"n": 1})
    assert server.orders == []


# ---------------------------------------------------------------- clips and voice

needs_ffmpeg = pytest.mark.skipif(not film.ffmpeg(), reason="no ffmpeg on this machine")


@needs_ffmpeg
def test_clip_with_real_type(server, monkeypatch, tmp_path):
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    it = work.new(tmp_path, "clip", "an engineer walks through a server hall, cool side light")
    r = work.make_clip(tmp_path, it["id"], {"seconds": 4, "size": "480p-16:9", "steps": ["opens the door", "looks at the lights"], "words": {"title": "巡检三步", "captions": [{"text": "先看指示灯"}, {"text": "再听风扇声"}]}})
    v = work.load(tmp_path, it["id"])["versions"][0]
    rules = {c["rule"]: c["severity"] for c in v["report"]["checks"]}
    assert rules["length"] == rules["sharpness"] == "pass" and rules["clip"] == "pass" and "clip.srt" in v["files"]
    assert "巡检" not in server.orders[0]["prompt"] and "n" not in server.orders[0]
    n = len(server.orders)
    work.reword_clip(tmp_path, it["id"], {"title": "每天三步"})
    assert len(server.orders) == n              # new words, same clip
    assert r["item"] == it["id"]


def test_caption_too_short_is_refused_before_paying(server, monkeypatch, tmp_path):
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    it = work.new(tmp_path, "clip", "a boat on the sea")
    with pytest.raises(film.FilmError, match="nobody can read"):
        work.make_clip(tmp_path, it["id"], {"seconds": 2, "words": {"captions": [{"text": str(i)} for i in range(5)]}})
    assert server.orders == []


@needs_ffmpeg
def test_moving_poster(monkeypatch, tmp_path):
    no_photos(monkeypatch)
    it = work.new(tmp_path, "poster", "做一张海报「冬至快乐」\n一碗汤圆，一屋子人")
    work.make_poster(tmp_path, it["id"], want={"size": "square"})
    r = work.make_motion(tmp_path, it["id"], 3)
    f = tmp_path / "media" / it["id"] / "v2" / "motion.mp4"
    assert r["ok"] and film.probe(f)["seconds"] == 3.0 and film.probe(f)["w"] == 1080


@needs_ffmpeg
def test_probe_and_a_frozen_clip(tmp_path):
    f = tmp_path / "c.mp4"
    f.write_bytes(clip(3))
    p = film.probe(f)
    assert p == {"seconds": pytest.approx(3, abs=.1), "w": 640, "h": 360, "sound": True}
    assert next(c for c in film.judge(f, 9, ocr_on=False) if c["rule"] == "length")["severity"] == "fail"


def test_voice_lines(server, monkeypatch, tmp_path):
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    it = work.new(tmp_path, "voice", "先看指示灯\n再听风扇声")
    work.make_voice(tmp_path, it["id"], {"voice": "沉稳男声"})
    v = work.load(tmp_path, it["id"])["versions"][0]
    assert [(x["from"], x["to"]) for x in v["lines"]] == [(0.0, 1.0), (1.3, 2.3)] and server.orders[0]["voice"] == "沉稳男声"


# ---------------------------------------------------------------- over HTTP, as the page and an agent use it

@pytest.fixture
def web(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient
    from deck_engine.studio import app as deck
    monkeypatch.setattr(deck, "STORE", tmp_path)
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    no_photos(monkeypatch)
    with TestClient(deck.create_app()) as c:
        yield c


def done(web, r, secs=90):
    assert r.status_code == 200, r.text
    j = r.json()["job"]
    for _ in range(secs * 5):
        s = web.get(f"/api/jobs/{j}").json()
        if s["status"] != "running":
            return s
        time.sleep(.2)
    raise AssertionError("job did not finish")


def test_page_live_preview_and_poster(web):
    page = web.get("/media/").text
    assert "/media/static/media.js" in page and "/static/shell.js" in page
    assert "window.mediaFit" in web.get("/media/static/fit.js").text
    s = web.post("/api/media/read", json={"brief": ZH}).json()["spec"]
    html = web.post("/api/media/html", json={"spec": s}).text
    assert 'data-f="title">AI课堂</h1>' in html
    r = web.post("/api/media/posters", json={"brief": ZH, "spec": {**s, "layout": "type"}})
    j = done(web, r)
    assert j["status"] == "done", j["error"]
    it = web.get(f"/api/media/items/{r.json()['item']}").json()
    f = web.get(f"/api/media/items/{it['id']}/files/v1/poster.pptx?download=1")
    assert f.status_code == 200 and f.content[:2] == b"PK" and "attachment" in f.headers["content-disposition"]
    assert web.get(f"/api/media/items/{it['id']}/files/v1/..%2fitem.json").status_code == 404
    assert any(a["engine"] == "media" for a in web.get("/api/activity").json())
    assert web.get("/api/media/items").json()[0]["id"] == it["id"]
    web.delete(f"/api/media/items/{it['id']}")
    assert web.get("/api/media/items").json() == []
    web.post(f"/api/media/items/{it['id']}/restore")
    assert len(web.get("/api/media/items").json()) == 1


def test_words_with_markup_stay_words(web):
    s = web.post("/api/media/read", json={"brief": "Title: <img src=x onerror=alert(1)>\nTime: 3:00 pm"}).json()["spec"]
    html = web.post("/api/media/html", json={"spec": s}).text
    assert "<img src=x" not in html and "&lt;img" in html


def test_agent_tools(web):
    names = {t["name"] for t in web.get("/api/media/tools").json()["tools"]}
    assert names == set(tools.NAMES)
    assert web.post("/api/media/tools/media_poster", json={"size": "a4"}).status_code == 422
    assert "must be one of" in web.post("/api/media/tools/media_poster", json={"brief": "x", "size": "huge"}).text
    r = web.post("/api/media/tools/media_poster", json={"brief": "通知：周五停电\n时间：12月25日 18:00\n落款：设施组", "wait": 100}).json()
    assert r["ok"] and r["status"] == "done" and any(f.endswith("poster.png") for f in r["files"]) and "周五停电" in "".join(r["words"])
    c = web.post("/api/media/tools/media_change", json={"item": r["item"], "say": "时间改成 12月26日 18:00", "wait": 100}).json()
    assert c["ok"] and c["version"] == 2 and "12月26日 18:00" in c["words"]


def test_picture_goes_to_a_deck_cover(web, server, monkeypatch):
    monkeypatch.setenv("ASCEND_API_FREE", "free-key-1")
    r = web.post("/api/media/pictures", json={"brief": "layered ridges at dawn, warm light", "opts": {"n": 1}})
    assert done(web, r)["status"] == "done"
    pid = web.post("/api/projects", json={"title": "x"}).json()["id"]
    web.post(f"/api/media/items/{r.json()['item']}/to-deck", json={"project": pid}).raise_for_status()
    ph = web.get(f"/api/projects/{pid}").json()["photo"]
    assert ph["mode"] == "chosen" and ph["licence"] == "ai" and ph["credit"]
    from deck_engine.studio import app as deck
    assert deck._photo_path(pid, ph).is_file()


def test_a_layout_change_never_loses_a_word():
    s = plan.by_rules("战报「十二月交付」\n本月交付 128 台\n比计划提前 6 天")
    r = plan.by_rules("Workshop day\n09:00 Welcome | Mei\n09:30 Prompt basics | Arun")
    for lay in plan.LAYOUTS:
        assert "128" in "".join(w for _f, w in plan.words({**s, "layout": lay})), lay
        assert "09:30" in "".join(w for _f, w in plan.words({**r, "layout": lay})), lay


def test_claw_gets_the_media_skill(tmp_path, monkeypatch):
    from deck_engine.studio.gdeclaw_plugin import plugin
    monkeypatch.setattr(plugin, "hook_console", lambda: [])
    dest = plugin.install(home=tmp_path)
    assert (dest / "skills" / "media-studio" / "SKILL.md").is_file()
    assert json.loads((dest / ".gdeclaw-plugin" / "plugin.json").read_text("utf-8"))["meta"]["skills"][:2] == ["deck-studio", "media-studio"]


def test_every_tab_has_the_shell_and_the_media_link(web):
    for path in ("/deck/", "/doc/", "/app/", "/cases/", "/media/"):
        t = web.get(path).text
        assert "/static/shell.js" in t and 'href="/media/"' in t, path
    from pathlib import Path
    root = Path(plan.__file__).resolve().parent.parent
    pages = [f for d in ("deck_engine", "doc_studio", "app_studio", "media_engine", "vid_engine") for f in (root / d).rglob("static/*.html") if "/static/shell.js" in f.read_text("utf-8")]
    assert len(pages) >= 6
    for f in pages:                                     # shell.js asks lang.js for the language: without it the page stays blank
        t = f.read_text("utf-8")
        assert 0 < t.find("/static/lang.js") < t.find("/static/shell.js"), f


def test_very_large_figures_are_read_back(tmp_path):
    reader()
    s = plan.by_rules("战报「十二月交付」\n本月交付 128 台服务器\n比计划提前 6 天")
    c = {x["rule"]: x for x in render.make(s, tmp_path)["report"]["checks"]}
    assert s["layout"] == "figure" and c["read_back"]["severity"] == "pass", c["read_back"]["msg"]


def test_a_reference_gives_its_look_and_none_of_its_words(web, tmp_path):
    reader()
    for lay, pal, size, brief in (("notice", "blue", "a4", "Notice: car park closed\nWhen: 2 March 08:00\nWhere: Level B2\nPlease use the north car park.\nThe lift stays open.\nSigned: Example Facilities"),
                                  ("agenda", "green", "wide", "Open day\n09:30 Doors | \n10:00 Talk | Ann\n11:15 Tour | Ben\n13:00 Lunch | "),
                                  ("honour", "red", "square", "表彰「年度新人」\n示例一 示例二\n落款：示例团队")):
        d = tmp_path / lay
        render.make(plan.by_rules(brief, {"layout": lay, "palette": pal, "size": size}), d)
        r = web.post("/api/media/reference", content=(d / "poster.jpg").read_bytes()).json()
        assert (r["look"]["layout"], r["look"]["size"], r["look"]["palette"]) == (lay, size, pal), r
        assert set(r["look"]) <= {"size", "layout", "palette", "accent", "align"} and not any(w in json.dumps(r) for w in ("car park", "Ann", "示例"))
        plan.clean({**plan.by_rules("Any title"), **r["look"]})
    assert web.post("/api/media/reference", content=b"not a picture").status_code == 422
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (900, 100), "white").save(b, "PNG")
    assert web.post("/api/media/reference", content=b.getvalue()).status_code == 422


def test_a_time_range_stays_on_one_line():
    from deck_engine import browser
    from media_engine import poster
    s = plan.by_rules("AI小课「十分钟做周报」\n时间：周四 12:30-13:00\n地点：5楼会议室\n主讲：示例同事\n带上自己的电脑\nhttps://example.com/class")
    s["layout"] = "cover"
    with browser.session(scale=1) as pg:
        pg.set_viewport_size({"width": 1240, "height": 1754})
        browser.load(pg, poster.html(s))
        pg.add_script_tag(content=poster.fit_script())
        pg.evaluate("mediaFit(document)")
        lines = next(t["lines"] for t in pg.evaluate(check.MEASURE_JS)["texts"] if t["f"] == "facts.0.v")
    assert any("12:30-13:00" in x for x in lines), lines
