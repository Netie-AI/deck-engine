"""One design for the whole deck, depth behind dense pages, and a deck as a way of working for other people. All data is invented."""
import copy
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from deck_engine import engine, schema, stage
from deck_engine.studio import recipe as RC
from deck_engine.studio import suite as SU
from tests.test_work import PAPER, done, model, web  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
DECK = json.loads((ROOT / "examples" / "hw-iron-triangle.json").read_text("utf-8"))


def page(n, **k):
    s = copy.deepcopy(DECK["slides"][n])
    return {**s, **k}


def fails(rep):
    return [x for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]


# ------------------------------------------------------------------ the ground

@pytest.mark.parametrize("accent", ["#C7000B", "#0B4F9E", "#F0B400"])
def test_a_dense_page_holds_on_every_ground_and_in_any_colour(accent):
    spec = {**DECK, "slides": [page(n, stage={"kind": k, "flip": bool(f)}) for k in stage.KINDS for f, n in enumerate((2, 4))]}
    spec = {**spec, "style": {**DECK["style"], "brand": {"accent": accent}}}
    assert not schema.validate(spec)
    rep = engine.preview(spec, shots=[])["report"]
    assert not fails(rep), fails(rep)[:3]


def test_a_figure_that_cannot_be_read_on_a_deep_head_is_a_fault(monkeypatch):
    monkeypatch.setattr(stage, "CSS", stage.CSS.replace(".slide .stg-head .hd-title,.slide .stg-head .hd-title *{color:#FFFFFF}", ".slide .stg-head .hd-title{color:#FFFFFF}"))
    rep = engine.preview({**DECK, "slides": [page(2, stage="mast")]}, shots=[])["report"]
    assert any(x["rule"] == "contrast" and "62%" in x["msg"] for x in fails(rep))


def test_the_ground_is_native_and_stands_behind_the_words():
    from pptx import Presentation
    spec = {**DECK, "slides": [page(2, stage="mast")]}
    got = engine.render(spec, formats=("pptx",))
    s = Presentation(io.BytesIO(got["files"]["deck.pptx"])).slides[0]
    names = [(x.shape_type, x.width, bool(x.has_text_frame and x.text_frame.text.strip())) for x in s.shapes]
    first = next(i for i, x in enumerate(names) if x[2])
    assert any(w > 12_000_000 for _, w, said in names[:first] if not said)
    assert not schema.validate({**DECK, "slides": [page(2, stage="none")]}) and schema.validate({**DECK, "slides": [page(2, stage="glow")]})


def test_an_old_deck_has_no_ground():
    assert 'class="abs stg' not in __import__("deck_engine.html", fromlist=["build"]).build(DECK)[0]


# ------------------------------------------------------------------ the suite

def test_the_same_seed_deals_the_same_designs_and_red_leads():
    a, b = SU.draw(4, 7, "客户技术方案"), SU.draw(4, 7, "客户技术方案")
    assert a == b and a != SU.draw(4, 8, "客户技术方案")
    for seed in range(40):
        got = SU.draw(4, seed, "周报")
        # A weekly report that does not ask for Huawei stays brand-neutral: house red does not lead.
        assert got[0]["accent"] != SU.RED and len({x["ground"] for x in got}) == 4 and len({x["accent"] for x in got}) >= 3
        assert all(x["style"]["pack"] in SU.NEUTRAL_PACKS for x in got)
        assert not [w for x in got for w in SU.check(x["style"])]
    for seed in range(8):
        hw = SU.draw(4, seed, "华为周报")
        assert hw[0]["accent"] == SU.RED
        assert not [w for x in hw for w in SU.check(x["style"])]
    assert len({x["id"] for s in range(200) for x in SU.draw(4, s)}) > 120


def test_a_model_may_design_and_a_bad_design_is_dropped():
    said = {"looks": [{"zh": "晨雾", "en": "Morning fog", "accent": "#1F5C7A", "ground": "scene", "cover": "page:window", "pack": "hw-report", "scene": "a harbour at dawn"},
                      {"zh": "黄", "accent": "#FFF799", "ground": "mast", "cover": "split", "pack": "huawei-red"}, {"zh": "x", "accent": "#0B4F9E", "ground": "lasers", "cover": "split", "pack": "huawei-red"}, "no"]}
    got = SU.ask_for(lambda *_a: said, "港口项目汇报")
    assert [x["zh"] for x in got] == ["晨雾"] and got[0]["style"]["brand"]["accent"] == "#1F5C7A" and not SU.check(got[0]["style"])
    assert SU.check({"pack": "huawei-red", "logo": "x"}) and SU.check({"stage": {"kind": "scene", "image": {"src": "x"}}}) and SU.check({"brand": {"accent": "#C7000B", "logo": "x"}})


def test_a_picked_page_gives_its_colour_and_depth_to_the_whole_deck():
    from deck_engine.studio import bloom
    c = {"claim": "每户一张借书卡", "lang": "zh", "accent": "blue"}
    x = SU.of_page({"id": "poster", "zh": "满版大字", "spec": bloom.deck({**c, "accent": "#0B4F9E"}, ["poster"], 2)})
    assert x["ground"] == "mast" and x["style"]["cover"] == "page:poster" and not SU.check(x["style"])


# ------------------------------------------------------------------ the whole way

SECOND = "# 设备巡检 周报（虚构）\n12 月巡检了 32 台设备，其中 5 台要换滤网。\n巡检前先查备件，两天内给结论。\n执行在每周二 20:00 到 22:00 的窗口做。\n赵示例负责备件，钱示例负责执行。\n下一步：1 月 20 日前把清单放到门户。\n"


def words_of(c, pid, rid):
    from pptx import Presentation
    blob = c.get(f"/api/same/projects/{pid}/runs/{rid}/file").content
    return sorted(t for sl in Presentation(io.BytesIO(blob)).slides for s in sl.shapes if s.has_text_frame and (t := s.text_frame.text.strip()))


def make(c, paper, name, text="帮我弄个ppt", change=None):
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    f = c.post(f"/api/same/projects/{pid}/files?filename={name}", content=paper.encode()).json()["added"][0]
    plan = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": text, "files": [f["id"]]}))
    out = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/go", json={"message": plan["id"], "change": change or {}}))
    return pid, cid, out["run"], plan


def run_of(c, pid, cid, rid):
    return next(x for x in c.get(f"/api/work/projects/{pid}/chats/{cid}").json()["runs"] if x["id"] == rid)


def test_one_deck_many_designs_then_a_colleague_uses_it_with_other_papers(web, tmp_path, monkeypatch):  # noqa: F811
    c = web
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pid, cid, rid, _ = make(c, PAPER, "变更周报.md")
    r = run_of(c, pid, cid, rid)
    offers = r["report"]["suites"]
    assert len(offers) >= 2 and len({x["ground"] for x in offers}) == len(offers)
    assert c.get(f"/api/same/projects/{pid}/runs/{rid}/s1-1.jpg").content[:2] == b"\xff\xd8"
    # another design: no word changes, every page changes, the project keeps it
    new = done(c, c.post(f"/api/work/projects/{pid}/runs/{rid}/restyle", json={"i": 1, "chat": cid}))["run"]
    said = lambda ws: sorted(re.sub(r"\s", "", "".join(ws)))
    a, b = words_of(c, pid, rid), words_of(c, pid, new)
    assert {w for w in b if re.search(r"\d", w) and len(w) > 6} <= {re.sub(r"\s", "", w) for w in a} | set(a) or said(a) == said(b)
    look = json.loads((tmp_path / "same" / "projects" / pid / "project.json").read_text("utf-8"))["look"]
    assert look == offers[1]["style"]
    spec = json.loads((tmp_path / "same" / "projects" / pid / "runs" / new / "spec.json").read_text("utf-8"))
    assert spec["style"]["stage"] == offers[1]["ground"] and run_of(c, pid, cid, new)["report"]["ok"] and run_of(c, pid, cid, new)["report"]["suites"] == offers
    # the deck as a way of working, and the part that travels
    card = c.post(f"/api/work/projects/{pid}/runs/{new}/recipe", json={"name": "月度变更汇报"}).json()
    assert card["pages"] == 1 and card["papers"] == ["变更周报.md"]
    blob = c.get(f"/api/work/recipes/{card['id']}/file").content
    text = zipfile.ZipFile(io.BytesIO(blob)).read("recipe.json").decode()
    for w in ("变更周报", "回退", "张示例", "48", "评审", "门户"):
        assert w not in re.sub(r"#[0-9A-F]{6}", "", text.replace("月度变更汇报", "").replace(card["id"], "")), w          # the id is drawn by chance and may hold a 48
    # a colleague: another store would do the same; the installed copy has no titles
    c.delete(f"/api/work/recipes/{card['id']}")
    got = c.post("/api/work/recipes", content=blob).json()
    assert got["shared"] and got["papers"] == ["文字资料"] and got["look"] == offers[1]["zh"]
    seen = []
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", lambda s, p, n, need: seen.append((need, p)) or model(s, p, n, need))
    pid2, cid2, rid2, plan = make(c, SECOND, "巡检.md", "按「月度变更汇报」做这个月的ppt")
    assert plan["brief"]["recipe"] == got["id"]
    asked = next(p for need, p in seen if need == "pages" and "pages of last time" in p)
    assert "take its facts from: H" in asked and "回退" not in asked.split("Facts:")[0]
    spec2 = json.loads((tmp_path / "same" / "projects" / pid2 / "runs" / rid2 / "spec.json").read_text("utf-8"))
    assert spec2["style"]["stage"] == offers[1]["ground"]


def test_each_paper_finds_its_page_and_what_is_missing_is_asked_for():
    rows = lambda *h: [dict(zip(h, (f"2026-11-{i:02d}", 100 + i, "完成" if i % 2 else "进行中"))) for i in range(1, 13)]
    old = [{"name": "站点进度 11 月.xlsx", "rows": rows("日期", "数量", "状态")}, {"name": "会议纪要.md", "text": "结论\n风险\n下一步"}, {"name": "费用.csv", "rows": [{"科目": f"科目{i}", "金额": 10 * i, "占比": f"{i}%"} for i in range(1, 9)]}]
    b = lambda: {"type": "bullets", "title": "要点", "items": [{"title": "一"}, {"title": "二"}], "facts": []}
    pages = [{"title": "进度到 80%", "blocks": [{**b(), "facts": ["H1"]}], "facts": ["H1"], "k": 0}, {"title": "费用超 3%", "blocks": [b()], "facts": ["H2"], "k": 1}]
    facts = [{"id": "H1", "text": "x", "src": ["L1"]}, {"id": "H2", "text": "y", "src": ["L2"]}]
    r = RC.learn(pages, {"pack": "huawei-red", "stage": "mast"}, old, facts, {"L1": "站点进度 11 月.xlsx", "L2": "费用.csv"}, "进度汇报")
    assert [p["from"] for p in r["pages"]] == [["S1"], ["S3"]]
    new = [{"name": "十二月纪要.docx", "text": "结论\n风险"}, {"name": "站点进度 12 月.xlsx", "rows": rows("日期", "数量", "状态")}]
    m = RC.match(r, new)
    assert m["by"]["S1"] == "站点进度 12 月.xlsx" and m["by"]["S2"] == "十二月纪要.docx" and m["missing"] == ["S3"]
    assert RC.questions(r, m) == ["还缺一份：费用.csv。第 2 页内容要用它"]
    shared = {**RC.public(r)}
    assert not RC.check(json.loads(json.dumps(shared))) and RC.match(shared, new)["by"]["S1"] == "站点进度 12 月.xlsx"
    assert RC.questions(shared, RC.match(shared, new)) == ["还缺一份：表格（名称、数字、百分比）。第 2 页内容要用它"]


def test_nothing_unknown_gets_in_or_out(tmp_path):
    r = RC.learn([{"title": "机密标题", "blocks": [{"type": "bullets", "title": "客户甲", "items": [{"title": "合同 1234 万"}]}], "facts": [], "k": 0}], {"pack": "huawei-red"}, [], [], {}, "名字")
    good = json.loads(zipfile.ZipFile(io.BytesIO(RC.share(r))).read("recipe.json"))
    assert not RC.check(good) and "客户甲" not in json.dumps(good, ensure_ascii=False)
    for bad in ({**good, "note": "x"}, {**good, "zh": "发给 a@b.com"}, {**good, "style": {**good["style"], "logo": "x"}}, {**good, "pages": [{**good["pages"][0], "blocks": [{"type": "bullets", "items": [{"title": "客户乙"}]}]}]},
                {**good, "slots": [{"id": "S1", "kind": "table", "cols": ["客户"], "marks": []}]}, {**good, "pages": [{**good["pages"][0], "from": ["S9"]}]}):
        assert RC.check(bad), bad
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("recipe.json", json.dumps(bad))
        with pytest.raises(RC.RecipeError):
            RC.install(tmp_path, out.getvalue())
    with pytest.raises(RC.RecipeError):
        RC.share({**r, "zh": "电话 91234567"})
    assert not list(tmp_path.glob("recipes/*.json"))


def test_dense_from_the_chat_wears_the_deck_designs_too(web, tmp_path, monkeypatch):  # noqa: F811
    """The plan card's 密排: template forms are filled, no figure is new, and another whole-deck design keeps every figure."""
    from test_dense_mode import COLD

    from deck_engine.studio import deck_like
    from tests.scenarios_generation.standin import Writer
    c = web
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", Writer())
    pid, cid, rid, _ = make(c, COLD, "冷链季报.md", text="做一份密排汇报", change={"dense": True, "make": "deck", "pages": 6})
    r = run_of(c, pid, cid, rid)
    assert r["report"].get("dense") and "dense_mode" not in r["report"]
    fills = r["report"].get("fills") or r["report"].get("forms") or []
    assert fills, f"dense chat used no template forms: {r['report']}"
    held = deck_like._figs(COLD)
    kept = lambda x: {f for f in deck_like._figs(" ".join(words_of(c, pid, x))) if f in held and len(f) > 2}
    new = done(c, c.post(f"/api/work/projects/{pid}/runs/{rid}/restyle", json={"i": 1, "chat": cid}))["run"]
    assert len(kept(rid)) > 5 and kept(rid) == kept(new)


def test_a_long_title_stays_clear_of_the_chapter_in_the_corner():
    s = json.loads((Path(__file__).resolve().parent.parent / "examples/hw-vivid-showcase.json").read_text("utf-8"))
    s["slides"] = [s["slides"][12]]
    assert len(s["slides"][0]["title"]) > 38 and s["slides"][0]["kicker"]
    assert not [x for x in engine.preview(s, shots=[])["report"]["slides"][0]["issues"] if x["rule"] == "text_overlap"]
