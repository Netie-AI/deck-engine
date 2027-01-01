"""The harness: tools on a deck, each step measured, figures proved, harm taken back; and forms that grow with the data. Invented data."""
import copy
import json
import sqlite3
from pathlib import Path

import pytest

from deck_engine import visuals as V
from deck_engine.studio import agent as A
from deck_engine.studio import fit, formbank as FB
from tests.test_work import PAPER, done, model, web  # noqa: F401

FACTS = [{"id": "H1", "type": "data", "text": "六个站点 11 月完成数：北区 42，东区 38，南区 35，西区 31，中区 27，港区 12", "when": "", "src": []},
         {"id": "H2", "type": "info", "text": "港区 12 月 3 日进场，缺 2 台吊车", "when": "", "src": []},
         {"id": "H3", "type": "data", "text": "合格率：8 月 96.1%，9 月 96.8%，10 月 97.2%，11 月 97.9%", "when": "", "src": []}]


def deck(**k):
    ring = {"type": "kpis", "style": "ring", "items": [{"label": n, "value": v, "rate": v, "unit": ""} for n, v in (("北区", 42), ("东区", 38), ("南区", 35), ("西区", 31), ("中区", 27))], "facts": ["H1"]}
    bars = {"type": "chart", "chart": "column", "title": "各站点完成数", "categories": ["南区", "北区", "东区"], "values": [35, 42, 38], "unit": "台", "facts": ["H1"]}
    line = {"type": "chart", "chart": "line", "title": "合格率", "categories": ["8月", "9月", "10月", "11月"], "values": [96.1, 96.8, 97.2, 97.9], "unit": "%", "facts": ["H3"]}
    page = lambda t, bs, n: {"title": t, "subtitle": "", "message": "", "takeaway": "", "notes": "", "chapter": "", "facts": ["H1"], "k": n, "blocks": bs}      # noqa: E731
    return A.Deck([page("北区完成 42 台，排第一", [ring], 0), page("南区 35 台，落后北区", [bars, line], 1)], {"title": "站点进度", "subtitle": "虚构", "meta": []}, "zh", {"pack": "huawei-red"}, 1, "虚构数据", copy.deepcopy(FACTS), {}, 1, **k)


# ------------------------------------------------------------------ tools

def test_a_sixth_part_makes_the_sixth_circle_or_a_better_shape():
    d = deck()
    said = A.call(d, "parts", {"page": 2, "block": 0, "do": "add", "part": {"label": "港区", "value": 12, "rate": 12}})
    b = d.pages[0]["blocks"][0]
    names = json.dumps(b, ensure_ascii=False)
    assert all(x in names for x in ("北区", "东区", "南区", "西区", "中区", "港区")), names
    assert fit.count(b) == 6 and V.form(b) != "rings" and "carries 5" in said            # five rings are the most a row of rings carries
    assert not [x for x in d.measure([2])[2]["issues"] if x["severity"] == "fail"]
    assert A.undo(d).startswith("took back") and fit.count(d.pages[0]["blocks"][0]) == 5


def test_figures_nobody_gave_and_axes_that_lie_are_refused():
    d = deck()
    was = d.state()
    for name, args, why in (("parts", {"page": 2, "block": 0, "do": "add", "part": {"label": "岛区", "value": 99}}, "not in the facts"),
                            ("words", {"page": 2, "title": "完成率提升 45%"}, "not in the facts"),
                            ("chart", {"page": 3, "block": 0, "start": 30}, "starts at 0"),
                            ("chart", {"page": 3, "block": 0, "end": 40}, "largest value is 42"),
                            ("chart", {"page": 3, "block": 1, "sort": "big_first"}, "time keeps its order"),
                            ("chart", {"page": 3, "block": 1, "decimals": 0}, "rounding"),
                            ("show_as", {"page": 3, "block": 1, "form": "donut"}, "can become"),
                            ("nothing", {}, "no tool"), ("chart", {"page": 9, "block": 0, "gap": 60}, "no content page"), ("points", {"page": 3, "block": 0}, "needs categories"),
                            ("web", {"query": "crane"}, "switched off"), ("table", {"sql": "select 1"}, "no tables")):
        with pytest.raises(A.ToolError, match=why):
            A.call(d, name, args)
    assert d.state() == was and not d.steps


def test_a_chart_is_set_with_care():
    d = deck()
    A.call(d, "chart", {"page": 3, "block": 0, "gap": 40, "sort": "big_first", "highlight": [0]})
    b = d.pages[1]["blocks"][0]
    assert b["categories"] == ["北区", "东区", "南区"] and b["values"] == [42, 38, 35] and b["gap"] == 40
    A.call(d, "chart", {"page": 3, "block": 1, "start": 95, "end": 99})
    assert d.pages[1]["blocks"][1]["y_min"] == 95
    A.call(d, "points", {"page": "3", "block": "0", "categories": ["北区", "东区", "南区", "西区", "中区", "港区"], "series": [{"name": "完成", "values": [42, 38, 35, 31, 27, 12]}]})
    assert fit.count(d.pages[1]["blocks"][0]) == 6 and len(d.steps) == 3


def test_a_range_that_was_set_is_the_range_that_is_drawn():
    import io
    import re
    import zipfile

    from deck_engine import engine
    d = deck()
    A.call(d, "chart", {"page": 3, "block": 1, "start": 95.5, "end": 98.5})
    f = engine.render(d.spec(), formats=("pptx", "html"))["files"]
    assert all(f">{t}<" in f["deck.html"].decode() for t in ("95.5", "96.5", "97.5", "98.5"))
    z = zipfile.ZipFile(io.BytesIO(f["deck.pptx"]))
    ax = [re.findall(r'<c:(?:min|max) val="([\d.]+)"', z.read(n).decode()) for n in z.namelist() if re.search(r"charts/chart[^/]*\.xml$", n)]
    assert any(sorted(map(float, x)) == [95.5, 98.5] for x in ax), ax
    d = deck()
    A.call(d, "chart", {"page": 3, "block": 0, "gap": 40, "end": 60})
    z = zipfile.ZipFile(io.BytesIO(engine.render(d.spec(), formats=("pptx",))["files"]["deck.pptx"]))
    bars = next(x for n in z.namelist() if re.search(r"charts/chart[^/]*\.xml$", n) and "<c:barChart>" in (x := z.read(n).decode()))
    assert re.search(r'gapWidth val="(\d+)"', bars)[1] == "40" and '<c:max val="60' in bars


def test_a_step_that_breaks_the_page_is_taken_back(monkeypatch):
    d = deck()
    real = d.measure
    calls = []

    def bad(self, only=None):
        r = real(only)
        calls.append(1)
        if len(calls) == 2:
            r[2]["issues"] = [*r[2]["issues"], {"severity": "fail", "rule": "overflow", "msg": "words are cut"}]
        return r
    monkeypatch.setattr(A.Deck, "measure", bad)
    with pytest.raises(A.ToolError, match="taken back, page 2 would break: words are cut"):
        A.call(d, "size", {"page": 2, "scale": 1.3})
    assert not d.pages[0].get("text_scale") and not d.steps


def test_excel_brings_a_new_fact_and_the_design_goes_over_the_whole_deck(tmp_path):
    db = tmp_path / "data.db"
    with sqlite3.connect(db) as c:
        c.execute("create table 进度(站点 text, 完成 int)")
        c.executemany("insert into 进度 values(?,?)", [("岛区", 77), ("山区", 15)])
    d = deck(db=db)
    assert "进度(站点, 完成)" in A.call(d, "table", {})
    assert "77" in A.call(d, "table", {"sql": "select 站点, 完成 from 进度 order by 完成 desc"})
    A.call(d, "words", {"page": 2, "takeaway": "岛区完成 77 台"})
    with pytest.raises(A.ToolError):
        A.call(d, "table", {"sql": "drop table 进度"})
    A.call(d, "design", {"accent": "#0B4F9E", "ground": "mast", "cover": "page:window"})
    s = d.spec()
    assert s["style"]["stage"] == "mast" and s["style"]["brand"]["accent"] == "#0B4F9E" and s["slides"][0]["layout"] == "canvas"


def test_design_of_accent_and_ground_keeps_the_title_and_card_the_pages_were_fitted_to():
    d = deck()
    d.style.update(stage="fold", title_style="kicker", card="top", msg_style="rail", cover="page:window")
    A.call(d, "design", {"accent": "#0B4F9E", "ground": "shelf"})
    assert d.style["stage"] == "shelf" and d.style["brand"]["accent"] == "#0B4F9E"
    assert d.style["title_style"] == "kicker" and d.style["card"] == "top" and d.style["msg_style"] == "rail"



# ------------------------------------------------------------------ the loop

def test_the_loop_tells_the_model_what_failed_and_stops_when_it_is_done():
    d, seen = deck(), []
    script = [{"calls": [{"tool": "parts", "args": {"page": 2, "block": 0, "do": "add", "part": {"label": "港区", "value": 99}}}], "say": "", "done": True},
              {"calls": [{"tool": "parts", "args": {"page": 2, "block": 0, "do": "add", "part": {"label": "港区", "value": 12}}}], "say": "补上了港区。", "done": True}, {"calls": [], "done": True}]
    r = A.work(d, "把港区也画上", lambda s, p, n: seen.append((s, p)) or script[len(seen) - 1])
    assert len(seen) == 2 and "NOT done, not in the facts" in seen[1][1] and r["done"] and r["say"] == "补上了港区。" and len(r["steps"]) == 1 and len(r["tried"]) == 1
    assert "can become" in seen[0][1] and "H1 六个站点" in seen[0][1] and "best_form" in seen[0][0]
    r = A.work(deck(), "x", lambda *_a: "rubbish")
    assert r["done"] and not r["steps"]


def test_repair_sees_the_rendered_page():
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append({"images": bool(images), "prompt": prompt})
        return {"calls": [], "done": True}

    r = A.work(deck(), "改弱的页", ask, only=[2])
    assert r["done"] and seen and seen[0]["images"]
    assert "rendered pages" in seen[0]["prompt"]


def test_other_agents_use_the_same_tools_over_mcp():
    d = deck()
    go = lambda m, p=None: A.answer(d, {"jsonrpc": "2.0", "id": 1, "method": m, "params": p or {}}, lambda _d: "written")      # noqa: E731
    assert go("initialize")["result"]["serverInfo"]["name"] == "deck-engine" and A.answer(d, {"method": "notifications/initialized"}, None) is None
    names = {t["name"] for t in go("tools/list")["result"]["tools"]}
    assert {"look", "undo", "save", *A.TOOLS} == names
    assert {"create", "add_page"} <= names
    r = go("tools/call", {"name": "chart", "arguments": {"page": 3, "block": 0, "start": 30}})["result"]
    assert r["isError"] and "starts at 0" in r["content"][0]["text"]
    assert "PAGE 3" in go("tools/call", {"name": "look", "arguments": {"page": 3}})["result"]["content"][0]["text"]
    assert go("nope")["error"]["code"] == -32601


def test_what_a_person_types_under_a_deck_goes_to_the_tools(web, tmp_path, monkeypatch):  # noqa: F811
    from deck_engine.studio.work import desk
    from tests.test_suite import make
    c = web
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr(desk.random, "randrange", lambda *_a, **_k: 7)
    pid, cid, rid, _ = make(c, PAPER, "变更周报.md")

    def hand(s, p, n, need):
        return {"calls": [{"tool": "design", "args": {"accent": "#0B4F9E", "ground": "shelf"}}], "say": "换成了蓝色长台", "done": True} if need == "calls" else model(s, p, n, need)
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", hand)
    out = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "第2页调整成蓝色的，稳重一点", "files": []}))
    assert out["run"] != rid and "换成了蓝色长台" in out["text"]
    p = json.loads((tmp_path / "same" / "projects" / pid / "project.json").read_text("utf-8"))
    assert p["look"]["stage"] == "shelf" and p["look"]["brand"]["accent"] == "#0B4F9E"


def test_blue_shelf_holds_when_the_weekly_report_was_fitted_to_fold(web, tmp_path, monkeypatch):  # noqa: F811
    """Seed 0 deals the neutral mixed-slate fold. Asking only for blue and shelf must not re-roll the title into a 3px table overflow."""
    import random
    from tests.test_suite import make
    c = web
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    real = random.randrange
    monkeypatch.setattr(random, "randrange", lambda n, *a, **k: 0 if n == 1000 and not a and not k else real(n, *a, **k))
    pid, cid, rid, _ = make(c, PAPER, "变更周报.md", change={"seed": 0})
    g = json.loads((tmp_path / "same" / "projects" / pid / "runs" / rid / "pages.json").read_text("utf-8"))
    assert g["seed"] == 0 and g["style"].get("pack") == "mixed-slate" and g["style"].get("stage") == "fold"

    def hand(s, p, n, need):
        return {"calls": [{"tool": "design", "args": {"accent": "#0B4F9E", "ground": "shelf"}}], "say": "换成了蓝色长台", "done": True} if need == "calls" else model(s, p, n, need)
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", hand)
    out = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "第2页调整成蓝色的，稳重一点", "files": []}))
    assert out["run"] != rid and "换成了蓝色长台" in out["text"]
    p = json.loads((tmp_path / "same" / "projects" / pid / "project.json").read_text("utf-8"))
    assert p["look"]["stage"] == "shelf" and p["look"]["brand"]["accent"] == "#0B4F9E"
    assert p["look"].get("title_style") == g["style"].get("title_style") and p["look"].get("card") == g["style"].get("card")


def test_a_refused_design_is_said_and_the_page_is_kept(web, tmp_path, monkeypatch):  # noqa: F811
    from deck_engine.studio.work import desk
    from tests.test_suite import make
    c = web
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr(desk.random, "randrange", lambda *_a, **_k: 7)
    pid, cid, rid, _ = make(c, PAPER, "变更周报.md")
    pages = json.loads((tmp_path / "same" / "projects" / pid / "runs" / rid / "pages.json").read_text("utf-8"))["pages"]

    def hand(s, p, n, need):
        return {"calls": [{"tool": "design", "args": {"accent": "#FFFFFF", "ground": "shelf"}}], "say": "换成了白色", "done": True} if need == "calls" else model(s, p, n, need)
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", hand)
    out = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "第2页调整成白色的", "files": []}))
    assert out["run"] == rid and "这个改动做不成" in out["text"] and "这一页没有改" in out["text"] and "改好了第" not in out["text"]
    now = json.loads((tmp_path / "same" / "projects" / pid / "runs" / rid / "pages.json").read_text("utf-8"))["pages"]
    assert [p["title"] for p in now] == [p["title"] for p in pages]



# ------------------------------------------------------------------ forms that grow

def box(x, y, w, h, **k):
    return {"x": x, "y": y, "w": w, "h": h, **k}


def ring_page(n0):
    import math
    out = [box(.05, .04, .9, .08, text="字字字字字字", size=40, bold=True, role="title", wrap=True)]
    for i in range(n0):
        a = -math.pi / 2 + 2 * math.pi * i / n0
        cx, cy = 8 + 3.1 * math.cos(a), 5.05 + 3.1 * math.sin(a)
        out += [box((cx - .85) / 16, (cy - .85) / 9, 1.7 / 16, 1.7 / 9, shape="ellipse", fill="#C7000B"), box((cx - .8) / 16, (cy - .4) / 9, .1, .8 / 9, text="字字字字", size=24, color="#FFFFFF", bold=True, align="center", role="text", wrap=True)]
    return {"layout": "canvas", "title": "字", "boxes": out}


@pytest.mark.parametrize("n", [6, 7, 8])
def test_five_circles_become_as_many_as_the_data_has(n):
    f = {"id": "t", "needs": {"points": 5}, "style": {"pack": "huawei-red"}, "slide": ring_page(5)}
    g = fit.fit(f, {"points": n}, 1)
    discs = [b for b in g["slide"]["boxes"] if b.get("shape") == "ellipse"]
    assert len(discs) == n == len([b for b in g["slide"]["boxes"] if b.get("text") == "字字字字"]) and "short" not in g
    assert all(abs(b["w"] * 16 - b["h"] * 9) < .02 for b in discs) and max(b["y"] + b["h"] for b in discs) < .96
    assert min(b["y"] for b in discs) == pytest.approx(min(discs, key=lambda b: abs(b["x"] + b["w"] / 2 - .5) + b["y"])["y"])       # one stays on top, in the middle


def test_steps_and_the_cards_under_them_grow_together_whatever_the_draw():
    f = next(f for f in FB.load(FB.HOUSE) if f["needs"].get("process") == 5 and "stairs" in f["kinds"] and sum(fit.count(b) == 5 for b in f["slide"]["blocks"]) > 1)
    seen = set()
    for seed in range(8):
        g = fit.fit(f, {**f["needs"], "process": 6}, seed)
        if "short" not in g:
            seen.add(g["fitted"] if isinstance(g["fitted"], str) else str(g["fitted"]))
            assert 5 not in [fit.count(b) for b in g["slide"]["blocks"]], (seed, g["fitted"])
    assert seen


def test_house_forms_grow_and_what_does_not_fit_is_said():
    bank = FB.load(FB.HOUSE)
    f = next(f for f in bank if f["needs"].get("process") == 5 and "stairs" in f["kinds"])
    g = fit.fit(f, {**f["needs"], "process": 6}, 3)
    assert "short" not in g and max(fit.count(b) for b in g["slide"]["blocks"] if V.family(b) == "process") == 6
    assert fit.fit(f, f["needs"]) is f
    tight = fit.fit({**f, "needs": {"points": 5}}, {"points": 40})
    assert tight["short"] == {"points": (5, 40)}


def test_the_draw_leans_to_the_project_and_keeps_a_free_place():
    bank = FB.load(FB.HOUSE)
    got = {k: 6 for k in ("compare", "trend", "detail", "points", "figures", "process", "share", "target", "change")}
    ok = [f for f in bank if FB.fits(f, got)]
    own = ok[len(ok) // 2]["parent"]
    many = lambda **k: [f["parent"] for s in range(60) for f in FB.pick(bank, got, 4, s, **k)]      # noqa: E731
    plain, lean = many(), many(prefer=(own,))
    assert lean.count(own) > 1.5 * max(1, plain.count(own)) and len(set(lean)) > .6 * len(set(plain))
