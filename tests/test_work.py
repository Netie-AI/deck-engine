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
    assert len(got) == 7
    for d in got:
        assert d["say"] and d["title"] and d["files"], json.dumps(d, ensure_ascii=False)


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


def test_a_poster_is_made_from_the_line_alone_and_changed_by_words(web, tmp_path, monkeypatch):
    """No papers, no model answer needed: the words of the message are the source, every one is on the finished picture."""
    from media_engine import plan as MP
    from deck_engine.studio import model as SM, photos
    monkeypatch.setattr(SM, "available", lambda: False)
    monkeypatch.setattr(photos, "search", lambda *a, **k: (_ for _ in ()).throw(photos.PhotoError("offline")))
    for k in ("ASCEND_API_FREE", "ASCEND_API_DEF", "ASCEND_API_KEY", "ASCEND_API_MAX"):
        monkeypatch.delenv(k, raising=False)
    assert B.rules("做一张海报：周四 12:30 在 5 楼讲周报怎么写", [], [], tmp_path)["make"] == "media"
    assert B.rules("把答辩内容做成胶片，封面放那张海报", [], [], tmp_path)["make"] == "deck"
    assert B.intent("做一张喜报", "deck", False) == "make" and B.intent("标题改成 八分钟做周报", "media", False) == "change"
    at = web.post("/api/work/chats").json()
    said = "做一张海报\nAI小课「十分钟做周报」\n时间：周四 12:30-13:00\n地点：5楼会议室"

    def down(*_a, **_k):
        raise AssertionError("the plan of a poster must not wait for a model")
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", down)          # a key is set, the model cannot be reached
    m = done(web, web.post(f"/api/work/projects/{at['pid']}/chats/{at['cid']}/say", json={"text": said, "files": []}))
    assert m["brief"]["make"] == "media"
    out = done(web, web.post(f"/api/work/projects/{at['pid']}/chats/{at['cid']}/go", json={"message": m["id"], "change": {}}))
    run = next(r for r in web.get(f"/api/work/projects/{at['pid']}").json()["runs"] if r["id"] == out["run"])
    assert run["kind"] == "media" and run["report"]["ok"], run["report"]
    pic = web.get(f"/api/same/projects/{at['pid']}/runs/{out['run']}/file")
    assert pic.content.startswith(b"\x89PNG")
    from media_engine import work as MW
    spec = MW.load(tmp_path, run["report"]["item"])["versions"][-1]["spec"]
    assert spec["text"]["title"] == "十分钟做周报" and not MP.untraced(spec, said)
    out = done(web, web.post(f"/api/work/projects/{at['pid']}/chats/{at['cid']}/say", json={"text": "标题改成 八分钟做周报；换成蓝色", "files": []}))
    it = MW.load(tmp_path, run["report"]["item"])
    assert len(it["versions"]) == 2 and it["spec"]["text"]["title"] == "八分钟做周报" and it["spec"]["palette"] == "blue"
