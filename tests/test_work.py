"""The front page: a clumsy line and some papers become a plan card, a file, a changed file; talks, projects and what is remembered."""
import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deck_engine.studio import same
from deck_engine.studio.work import brief as B, desk, memory as M, router

PAPER = """# 变更管理 周报（虚构）
12 月共提了 48 单变更，其中 6 单没有回退方案。
提交变更要写清楚影响范围，评审两天内给结论。
执行在每周三 22:00 到 24:00 的窗口做，由值班工程师操作。
张示例负责评审，李示例负责执行，王示例负责关闭。
下一步：1 月 15 日前把模板放到门户。
"""


def model(system, prompt, _n, need):
    if need == "make":
        return {"make": "deck", "title": "变更管理汇报", "about": "变更管理 12 月情况", "request": "做一份变更管理汇报胶片", "kind": "", "way": "new", "sample": "", "project": "", "why": "", "lang": "zh", "questions": [{"q": "给谁看？", "options": ["主管"]}]}
    if need == "items":
        ln = [x.split(" ")[0] for x in prompt.splitlines() if x.startswith("L")]
        return {"items": [{"type": "info", "text": x.split(" ", 1)[1], "when": "", "src": [x.split(" ")[0]]} for x in prompt.splitlines() if x.startswith("L")]} if "facts a presentation" in system and ln else {"items": []}
    if need == "pages" and "content pages" in system:
        return {"title": "变更管理 12 月", "subtitle": "虚构", "meta": [], "asks": [], "pages": [{"chapter": "结论", "title": "48 单变更里 6 单没有回退方案", "point": "先补回退", "facts": ["H2", "H3", "H4", "H5", "H6", "H7"], "shows": ["process"], "pics": []}]}
    if need == "blocks":
        src = ["H2", "H3", "H4", "H5", "H6", "H7"]
        return {"title": "48 单变更里 6 单没有回退方案", "subtitle": "12 月", "message": "先补回退方案", "takeaway": "模板 1 月 15 日前放到门户", "notes": "", "blocks": [
            {"type": "diagram", "diagram": "process", "title": "三步", "src": src, "steps": [{"label": "提交", "items": ["写清楚影响范围"]}, {"label": "评审", "items": ["两天内给结论"]}, {"label": "执行", "items": ["每周三 22:00 到 24:00"]}]},
            {"type": "table", "title": "谁负责", "src": src, "columns": [{"key": "a", "label": "谁"}, {"key": "b", "label": "做什么"}], "rows": [{"a": "张示例", "b": "评审，两天内给结论"}, {"a": "李示例", "b": "在窗口内执行变更"}, {"a": "王示例", "b": "核对结果，关闭变更单"}]},
            {"type": "cards", "title": "要看的", "src": src, "items": [{"title": "回退", "text": "6 单没有回退方案，提交时要拦住，不能进评审"}, {"title": "模板", "text": "1 月 15 日前放到门户，所有人用同一份模板提交"}]}]}
    if need == "do":
        return {"do": "pages", "pages": [2], "say": "改第 2 页"}
    if need == "answer":
        return {"answer": "6 单没有回退方案。", "src": ["H2"]}
    return {need: []}


@pytest.fixture
def web(tmp_path, monkeypatch):
    class Now:
        def submit(self, fn):
            fn()
    app = FastAPI()
    app.include_router(same.build(lambda: tmp_path, Now(), None, __import__("pathlib").Path(same.__file__).parent / "static"))
    app.include_router(router.build(lambda: tmp_path, Now(), None))
    monkeypatch.setattr(same.ai, "ready", lambda: (True, "ascend"))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", model)
    return TestClient(app)


@pytest.fixture
def whole(tmp_path, monkeypatch):
    """The studio as a person opens it: every page and every maker, no model."""
    from deck_engine.studio import app as studio
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    monkeypatch.setattr("deck_engine.studio.model.available", lambda *_a, **_k: False)
    return TestClient(studio.create_app(), base_url="http://127.0.0.1:8795")


def settled(c, r):
    import time
    j = {"state": "running"}
    for _ in range(600):
        j = c.get(f"/api/work/jobs/{r.json()['job']}").json()
        if j["state"] != "running":
            break
        time.sleep(.1)
    assert j["state"] == "done", j
    return j["result"]


def done(c, r):
    j = c.get(f"/api/work/jobs/{r.json()['job']}").json()
    assert j["state"] == "done", j
    return j["result"]


def test_a_clumsy_line_becomes_a_deck_that_can_be_changed_by_words_and_by_click(web):
    c = web
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    f = c.post(f"/api/same/projects/{pid}/files?filename=周报.md", content=PAPER.encode()).json()["added"][0]
    base = f"/api/work/projects/{pid}"
    plan = done(c, c.post(f"{base}/chats/{cid}/say", json={"text": "帮我弄个ppt", "files": [f["id"]]}))
    assert plan["kind"] == "plan" and plan["brief"]["make"] == "deck" and plan["brief"]["title"] == "变更管理汇报"
    out = done(c, c.post(f"{base}/chats/{cid}/go", json={"message": plan["id"], "change": {"answers": [{"q": "给谁看？", "a": "主管"}]}}))
    rid = out["run"]
    v = c.get(f"{base}/chats/{cid}").json()
    r = next(x for x in v["runs"] if x["id"] == rid)
    assert r["report"]["ok"], r["report"]
    parts = c.get(f"{base}/runs/{rid}/parts").json()
    page = next(p for p in parts["pages"] if p["parts"])
    b = next(b for b in page["parts"] if len(b["options"]) > 2)
    form = next(x["form"] for x in b["options"] if not x["now"])
    pic = c.get(f"{base}/runs/{rid}/swap/{page['page']}/{b['block']}/{form}.jpg")
    assert pic.status_code == 200 and pic.content[:2] == b"\xff\xd8"
    new = done(c, c.post(f"{base}/runs/{rid}/swap", json={"page": page["page"], "block": b["block"], "form": form, "chat": cid}))
    assert new["run"] != rid
    from pptx import Presentation
    got = c.get(f"/api/same/projects/{pid}/runs/{new['run']}/file")
    assert "回退" in " ".join(s.text_frame.text for sl in Presentation(io.BytesIO(got.content)).slides for s in sl.shapes if s.has_text_frame)
    ans = done(c, c.post(f"{base}/chats/{cid}/say", json={"text": "有几单没有回退方案？", "files": []}))
    assert "6 单" in ans["text"] and ans["src"]


def test_a_talk_moves_into_a_project_with_everything_it_has(web, tmp_path):
    c = web
    ch = c.post("/api/work/chats").json()
    c.post(f"/api/same/projects/{ch['pid']}/files?filename=周报.md", content=PAPER.encode())
    M.add(tmp_path, same._dir(tmp_path, "projects", ch["pid"]), "habit", "标题写结论")
    into = c.post(f"/api/work/projects/{ch['pid']}/move?name=变更管理").json()["pid"]
    v = c.get(f"/api/work/projects/{into}").json()
    assert v["name"] == "变更管理" and [f["name"] for f in v["files"]] == ["周报.md"] and v["chats"][0]["id"] == ch["cid"] and v["memory"]
    assert c.get(f"/api/work/projects/{ch['pid']}").status_code == 404


@pytest.mark.parametrize("text,run,files,want", [("第 3 页换成条形图", "deck", False, "change"), ("换个样子", "deck", False, "change"), ("把风险和责任人做成 Excel 台账", "deck", False, "make"), ("这个项目最大的风险是什么？", "deck", False, "ask"), ("帮我做dtrb", "", True, "make"), ("再写一份 Word 自评报告", "deck", False, "make")])
def test_what_a_message_wants(text, run, files, want):
    assert B.intent(text, run, files) == want


@pytest.mark.parametrize("text,names,make,way", [("帮我做dtrb", ["SOW.docx"], "deck", "new"), ("照着这个样例，做我的", ["样例 述职.pptx", "我的周报.md"], "deck", "same"), ("写个纪要", ["录音.txt"], "doc", "new"), ("做个excel台账", ["风险.docx"], "sheet", "new"), ("minutes pls", ["notes.txt"], "doc", "new")])
def test_the_format_is_read_off_the_words_and_the_files(tmp_path, text, names, make, way):
    b = B.rules(text, [{"id": str(i), "name": n} for i, n in enumerate(names)], [], tmp_path)
    assert (b["make"], b["way"]) == (make, way)


def test_a_project_is_offered_where_the_names_agree(tmp_path):
    b = B.rules("帮我做dtrb 滨海港", [], [{"id": "p1", "name": "滨海港 调度云"}, {"id": "p2", "name": "人力月报"}], tmp_path)
    assert b["project"] == "p1" and b["wants_project"]


def test_a_secret_is_never_remembered(tmp_path):
    assert M.add(tmp_path, None, "habit", "我的密码是 abc12345") is None
    assert M.add(tmp_path, None, "habit", "key sk-abcdefghijklmnop1234") is None
    assert M.add(tmp_path, None, "habit", "领导只看第一页") and "领导只看第一页" in M.told(tmp_path, None)


def test_the_examples_are_complete(web):
    got = web.get("/api/work").json()["demos"]
    assert len(got) == 11 and {d["make"] for d in got} >= {"deck", "doc", "sheet", "poster", "app", "film"}
    for d in got:
        assert d["say"] and d["title"] and (d["files"] or d["make"] in ("poster", "app", "film")), json.dumps(d, ensure_ascii=False)


def test_a_full_page_becomes_two(web):
    c = web
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    f = c.post(f"/api/same/projects/{pid}/files?filename=周报.md", content=PAPER.encode()).json()["added"][0]
    base = f"/api/work/projects/{pid}"
    plan = done(c, c.post(f"{base}/chats/{cid}/say", json={"text": "帮我弄个ppt", "files": [f["id"]]}))
    one = done(c, c.post(f"{base}/chats/{cid}/go", json={"message": plan["id"], "change": {}}))
    two = done(c, c.post(f"{base}/chats/{cid}/say", json={"text": "第 2 页太满，拆成两页", "files": []}))
    n = {r["id"]: r["report"]["pages"] for r in c.get(base).json()["runs"]}
    assert n[two["run"]] == n[one["run"]] + 1 and two["pages"] == [2, 3]


def test_the_page_tells_its_projects_from_old_editor_addresses():
    """#/p/<id> and #/p/<id>/memory are projects of this page; #/p/<id>/deck was the editor, which lives under /deck/ now."""
    import re
    js = (__import__("pathlib").Path(same.__file__).parent / "static" / "work.js").read_text("utf-8")
    rx = re.compile(re.search(r"if \(/(\^#.*?)/\.test\(location\.hash\)\)", js)[1].replace("\\/", "/"))
    assert not rx.search("#/p/abc") and not rx.search("#/p/abc/memory") and rx.search("#/p/abc/deck")


# ---- posters and proven workbooks, made from a talk

def _talk(c, text, files=()):
    ch = c.post("/api/work/chats").json()
    base = f"/api/work/projects/{ch['pid']}"
    ids = [c.post(f"/api/same/projects/{ch['pid']}/files?filename={n}", content=b).json()["added"][0]["id"] for n, b in files]
    return ch, base, settled(c, c.post(f"{base}/chats/{ch['cid']}/say", json={"text": text, "files": ids}))


def test_a_poster_needs_no_papers_and_changes_in_words(whole):
    ch, base, plan = _talk(whole, "做张海报「十分钟写好周报」\n时间：周四 12:30-13:00\n地点：5 楼会议室")
    assert plan["brief"]["make"] == "poster" and plan["brief"]["title"] == "十分钟写好周报" and not plan["brief"]["questions"] and not plan["brief"]["kind"]
    one = settled(whole, whole.post(f"{base}/chats/{ch['cid']}/go", json={"message": plan["id"], "change": {}}))
    r = next(r for r in whole.get(base).json()["runs"] if r["id"] == one["run"])
    assert r["kind"] == "poster" and r["ext"] == "png" and r["previews"] == 1 and r["report"]["edit"].startswith("/media/#/i/")
    f = whole.get(f"/api/same/projects/{ch['pid']}/runs/{r['id']}/file")
    assert f.status_code == 200 and f.content[:4] == b"\x89PNG"
    for m in r["report"]["more"]:
        assert whole.get(m["url"]).status_code == 200, m
    two = settled(whole, whole.post(f"{base}/chats/{ch['cid']}/say", json={"text": "标题改成「周报这样写」", "files": []}))
    q = next(r for r in whole.get(base).json()["runs"] if r["id"] == two["run"])
    assert q["title"] == "周报这样写" and q["parent"] == r["id"] and q["report"]["item"] == r["report"]["item"]


def test_a_table_becomes_a_proven_workbook_with_its_questions_on_the_card(whole):
    rows = "月份,部门,金额\n" + "".join(f"2026-{m:02d},{d},{100 * m + 10 * i}\n" for m in range(1, 11) for i, d in enumerate("甲乙丙丁戊己庚"))
    ch, base, plan = _talk(whole, "按部门分析金额，做成表格", [("明细.csv", rows.encode("utf-8-sig"))])
    b = plan["brief"]
    assert b["make"] == "sheet" and b["book"] and b["questions"] and all(q["default"] for q in b["questions"])
    red = next(q for q in b["questions"] if q["id"] == "red")
    one = settled(whole, whole.post(f"{base}/chats/{ch['cid']}/go", json={"message": plan["id"], "change": {"answers": [{"q": red["q"], "a": "30%"}]}}))
    r = next(r for r in whole.get(base).json()["runs"] if r["id"] == one["run"])
    assert r["report"]["ok"] and r["report"]["proved"] > 5 and r["report"]["edit"] == f"/doc/workbook/#{b['book']}"
    assert whole.get(f"/api/workbook/projects/{b['book']}").json()["answers"] == {"red": "30%"}
    assert "sandbox" in whole.get(r["report"]["more"][0]["url"]).headers["content-security-policy"]


def test_a_dead_model_does_not_lose_the_message(tmp_path):
    def dead(*_a):
        raise RuntimeError("cannot reach it")
    b = B.understand("帮我写个纪要", [], [], tmp_path, ask=dead)
    assert b["make"] == "doc" and "cannot reach" in b["no_model"]


def test_every_page_has_the_one_shell_and_no_numbers(whole):
    import re
    from pathlib import Path
    js = (Path(same.__file__).parent / "static" / "shell.js").read_text("utf-8")
    assert "Alt+" not in js and "kbd" not in js
    for u in ("/", "/deck/", "/doc/", "/doc/workbook/", "/app/", "/media/", "/cases/"):
        t = whole.get(u).text
        assert "/static/shell.js" in t, u
        assert u == "/" or '<nav class="engines"></nav>' in t, u
    assert "/#/connect" in js and "Model connected" in js                    # whether a model is connected stands once, in the shell
    for u in ("/deck/", "/doc/", "/doc/workbook/", "/app/", "/media/", "/video/"):          # the button for a new one: the shell draws the plus
        assert re.search(r'class="btn new"', whole.get(u).text), u
    for u in re.findall(r'^    \["\w+", "(/[\w/]*)', js, re.M):
        assert whole.get(u).status_code == 200, u


def test_what_runs_in_a_talk_shows_on_every_page(whole):
    ch, _, _ = _talk(whole, "做张海报「你好世界」")
    a = whole.get("/api/activity").json()
    assert any(j["engine"] == "chat" and j["chat"] == ch["cid"] and j["project"] == ch["pid"] and j["status"] == "done" for j in a)


def test_a_photo_put_into_the_talk_is_the_picture_of_the_poster(whole, tmp_path):
    from PIL import Image
    b = io.BytesIO()
    im = Image.effect_noise((900, 700), 60).convert("RGB")
    im.paste((30, 90, 160), (100, 100, 800, 600))
    im.save(b, "PNG")
    ch, base, plan = _talk(whole, "做张海报「团队开放日」\n时间：周五 14:00")
    one = settled(whole, whole.post(f"{base}/chats/{ch['cid']}/go", json={"message": plan["id"], "change": {}}))
    f = whole.post(f"/api/same/projects/{ch['pid']}/files?filename=照片.png", content=b.getvalue()).json()["added"][0]["id"]
    two = settled(whole, whole.post(f"{base}/chats/{ch['cid']}/say", json={"text": "用这张照片", "files": [f]}))
    runs = {r["id"]: r for r in whole.get(base).json()["runs"]}
    assert runs[one["run"]]["kind"] == "poster" and runs[two["run"]]["kind"] == "poster"
    assert not runs[two["run"]]["report"]["drawn"]
    item = runs[two["run"]]["report"]["item"]
    it = json.loads((tmp_path / "media" / item / "item.json").read_text("utf-8"))
    picked = next(p for p in it["pictures"] if p["id"] == (it["versions"][-1].get("picked") or it.get("picked")))
    assert picked.get("from") == "upload"


@pytest.mark.parametrize("text,make,title", [
    ("做一条安全宣传短片", "film", "安全宣传"), ("帮我做个视频介绍950", "film", "介绍950"), ("make a 20 second video about helmet safety", "film", "Helmet safety"),
    ("视频会议纪要", "doc", None), ("写一份视频会议系统方案报告", "doc", "视频会议系统方案报告"), ("写个视频脚本", "doc", "视频脚本"), ("招新宣传胶片", "deck", "招新宣传胶片"),
    ("写封邮件", "doc", "邮件"), ("整理这个表", "sheet", None), ("dashboard of the hours", "app", "dashboard of the hours"), ("做个会动的贺卡", "poster", "会动的贺卡")])
def test_a_clumsy_line_is_read_as_what_it_asks_for(tmp_path, text, make, title):
    b = B.understand(text, [], [], tmp_path)
    assert b["make"] == make and (title is None or b["title"] == title), b


def test_a_picture_or_a_voice_goes_to_its_own_page_and_is_not_made_into_slides(whole):
    assert [B.media(t) for t in ("生成一张图片", "帮我画一张图", "给这段话配音", "画一张图表", "带配音的短片", "图片做成海报")] == ["picture", "picture", "voice", "", "", ""]
    _, _, m = _talk(whole, "给这段话配音：大家早上好")
    assert m["kind"] == "text" and m["tool"] == "voice" and m["said"] == "大家早上好"


def test_a_failed_job_is_said_in_the_chat(whole):
    ch = whole.post("/api/work/chats").json()
    base = f"/api/work/projects/{ch['pid']}"
    r = whole.post(f"{base}/chats/{ch['cid']}/go", json={"message": "missing", "change": {}})
    j = {"state": "running"}
    for _ in range(100):
        j = whole.get(f"/api/work/jobs/{r.json()['job']}").json()
        if j["state"] != "running":
            break
        __import__("time").sleep(.05)
    assert j["state"] == "failed", j
    texts = [m.get("text") or "" for m in whole.get(f"{base}/chats/{ch['cid']}").json()["chat"]["messages"]]
    assert j["error"] and any(j["error"] in t for t in texts), texts


def test_an_order_without_words_asks_for_them_and_never_prints_the_order(whole):
    for text, make in (("做个海报", "poster"), ("做个短片", "film")):
        ch, base, plan = _talk(whole, text)
        assert plan["brief"]["make"] == make and not (plan["brief"]["said"] if make == "poster" else plan["brief"]["script"])
        r = whole.post(f"{base}/chats/{ch['cid']}/go", json={"message": plan["id"], "change": {}})
        for _ in range(100):
            j = whole.get(f"/api/work/jobs/{r.json()['job']}").json()
            if j["state"] != "running":
                break
            __import__("time").sleep(.05)
        assert j["state"] == "failed" and "先写" in j["error"], j


def test_what_is_said_under_a_film(tmp_path, monkeypatch):
    from deck_engine.studio.work import lanes
    got = {}
    monkeypatch.setattr(lanes, "film", lambda rd, script, log, pid="", **k: got.update(rows=script.split("\n"), pid=pid, **k) or got)
    r = {"report": {"script": ["安全周", "戴好安全帽", "有问题马上说"], "look": "light", "music": "calm-ambient", "aspect": "16:9", "film": "abc123"}}
    say = lambda t: (got.clear(), lanes.change_film(tmp_path, r, t, None), dict(got))[2]          # noqa: E731
    assert say("第 2 句改成「戴好安全帽再进门」")["rows"] == ["安全周", "戴好安全帽再进门", "有问题马上说"] and got["pid"] == "abc123"
    assert say("标题改成「安全月」")["rows"][0] == "安全月"
    assert say("加一句：下班关电源")["rows"] == ["安全周", "戴好安全帽", "下班关电源", "有问题马上说"]
    assert say("删掉第 3 句")["rows"] == ["安全周", "戴好安全帽"]
    x = say("竖版，换成深色，换成钢琴")
    assert (x["aspect"], x["look"], x["music"]) == ("9:16", "dark", "warm-piano") and x["rows"] == r["report"]["script"]
    assert say("Page 2: vertical")["aspect"] == "9:16" and got["rows"] == r["report"]["script"]
    assert say('line 3 to "Speak up"')["rows"][2] == "Speak up"
    for bad in ("第 9 句改成「x」", "弄好看点"):
        with pytest.raises(Exception, match="只有 3 句|没听懂"):
            lanes.change_film(tmp_path, r, bad, None)


def test_three_lines_become_a_film(whole, monkeypatch):
    from vid_engine import tools
    if not tools.ffmpeg():
        pytest.skip("no ffmpeg on this computer")
    monkeypatch.setenv("VID_ENGINE_MUSIC", "synth")
    monkeypatch.setenv("VID_ENGINE_FOOTAGE", "offline")
    ch, base, plan = _talk(whole, "做条短片：\n安全周从周一开始\n进门先戴好安全帽")
    assert plan["brief"]["script"] == ["安全周从周一开始", "进门先戴好安全帽"] and not plan["brief"]["questions"]
    r = whole.post(f"{base}/chats/{ch['cid']}/go", json={"message": plan["id"], "change": {}})
    for _ in range(1500):
        j = whole.get(f"/api/work/jobs/{r.json()['job']}").json()
        if j["state"] != "running":
            break
        __import__("time").sleep(.2)
    assert j["state"] == "done", j
    run = next(x for x in whole.get(base).json()["runs"] if x["id"] == j["result"]["run"])
    assert run["kind"] == "film" and run["ext"] == "mp4" and run["previews"] == 2 and run["report"]["script"] == plan["brief"]["script"], run
    f = whole.get(f"/api/same/projects/{ch['pid']}/runs/{run['id']}/file")
    assert f.status_code == 200 and b"ftyp" in f.content[:16]
    assert whole.get("/api/video/projects/" + run["report"]["film"]).json()["versions"]          # "Fine-tune" opens it there
