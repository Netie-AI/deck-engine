"""Same format for slides, workbooks and big tables (docs/SAME-FORMAT.md). Everything is invented; the model is a function that answers by the rules of the prompt."""
import io
import json
import re
import sqlite3

import openpyxl
import pytest
from openpyxl.styles import Border, Font, PatternFill, Side
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt

from deck_engine.studio import crunch, deck_like, sheet_like

PAPERS = [("周报.md", "2026-10-21 林示例入职示例公司，岗位是测试工程师，工号 E2047\n第 3 周完成 14 个用例，发现 5 个缺陷\n11 月通过率从 81.5% 升到 96.2%\n12-09 计划去港口站点做 2 天验收，还没有开始\n导师是周示例，每周五复盘")]
FACTS = [{"type": "person", "text": "林示例 2026-10-21 入职示例公司，岗位是测试工程师，工号 E2047", "when": "2026-10-21", "src": ["L1"]},
         {"type": "result", "text": "第 3 周完成 14 个用例，发现 5 个缺陷", "when": "第 3 周", "src": ["L2"]},
         {"type": "result", "text": "11 月通过率从 81.5% 升到 96.2%", "when": "11 月", "src": ["L3"]},
         {"type": "plan", "text": "12-09 计划去港口站点做 2 天验收，还没有开始", "when": "12-09", "src": ["L4"]}]


def photo(c, size=(300, 200)):
    b = io.BytesIO()
    im = Image.effect_noise(size, 60).convert("RGB")
    Image.blend(im, Image.new("RGB", size, c), .5).save(b, "JPEG")
    return b.getvalue()


def box(s, x, y, w, h, t, size=14):
    b = s.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
    b.text_frame.word_wrap = True
    for i, line in enumerate(t.split("\n")):
        p = b.text_frame.paragraphs[0] if not i else b.text_frame.add_paragraph()
        r = p.add_run()
        r.text, r.font.size = line, Pt(size)
    return b


def sample(charts=True):
    """Somebody else's finished deck: a title page, a page with photos, a table and a chart, a closing page."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(960), Pt(540)
    lay = prs.slide_layouts[6]
    a = prs.slides.add_slide(lay)
    box(a, 60, 160, 600, 60, "优秀员工黄旧例", 36)
    box(a, 60, 260, 600, 90, "部门：旧例仓储部\n入职：2024-03-11", 16)
    b = prs.slides.add_slide(lay)
    box(b, 40, 20, 700, 44, "仓库搬迁做得又快又稳", 28)
    for i, c in enumerate(("red", "blue", "green")):
        b.shapes.add_picture(io.BytesIO(photo(c)), Pt(40 + i * 150), Pt(90), Pt(140), Pt(100))
    t = b.shapes.add_table(3, 3, Pt(40), Pt(220), Pt(440), Pt(90)).table
    for r, row in enumerate([("日期", "事项", "结果"), ("03-18", "搬完 730 箱", "没有破损"), ("04-02", "新叉车上岗", "2 人取证")]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    if charts:
        d = CategoryChartData()
        d.categories = ["一月", "二月", "三月"]
        d.add_series("箱数", [310, 420, 730])
        b.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Pt(520), Pt(90), Pt(400), Pt(260), d)
        box(b, 700, 120, 80, 16, "峰值 730", 10)                  # a note on the old numbers
    box(b, 40, 400, 700, 40, "黄旧例带 6 个人两周搬完旧仓库", 14)
    box(b, 900, 505, 30, 16, "2", 9)
    e = prs.slides.add_slide(lay)
    box(e, 300, 220, 400, 60, "谢谢大家", 40)
    o = io.BytesIO()
    prs.save(o)
    return o.getvalue()


def model(**over):
    """Answers every slot of a page the way the prompt asks for; `over` changes the answer for one kind of slot."""
    seen = []

    def ask(system, prompt, need):
        seen.append((need, system, prompt))
        if need == "items":
            return {"items": FACTS}
        if need == "pages":
            return over.get("plan") or {"story": "从入职到能独立测试", "asks": ["一张本人照片"], "pages": [
                {"like": 1, "title": "优秀员工林示例", "point": "", "facts": ["H1"], "pics": []},
                {"like": 2, "title": "测试", "point": "", "facts": ["H2", "H3", "H4"], "pics": ["P1"]},
                {"like": 2, "title": "通过率", "point": "", "facts": ["H3"], "pics": []},
                {"like": 3, "title": "谢谢大家", "point": "", "facts": [], "pics": []}]}
        slots = [json.loads(x) for x in prompt.split("Slots:\n")[1].split("\n\nFacts:")[0].split("\n")]
        out, second = {}, "This page: 3." in prompt
        for x in slots:
            k = x["kind"]
            if k == "text":
                out[x["id"]] = [{"look": "a", "text": "林示例 11 月通过率 96.2%"[:max(4, x["max_chars"])], "src": ["H1", "H3"]}]
            elif k == "table":
                out[x["id"]] = [{"like": 0, "keep": True}, {"like": 1, "c": ["第 3 周", "完成 14 个用例", "发现 5 个缺陷"], "src": ["H2"]}]
            elif k == "chart":
                out[x["id"]] = {"labels": ["11 月", "升到"], "series": [{"name": "通过率", "values": [81.5, 96.2]}], "title": "用例通过率（%）", "src": ["H3"]} if not second else {"labels": ["用例", "缺陷"], "series": [{"name": "个数", "values": [14, 5]}], "src": ["H2"]}
            elif k == "wall":
                out[x["id"]] = {"items": [{"pic": "P1"} if not second else {"need": "验收现场"}, {"draw": {"type": "numbers", "items": [{"n": "14 个", "t": "第 3 周用例"}, {"n": "5 个", "t": "缺陷"}]}, "src": ["H2"]}]}
            else:
                out[x["id"]] = {"drop": True}
            if k in over:
                out[x["id"]] = over[k]
        return {"slots": out, "add": over.get("add", []), "notes": "讲一分钟"}
    ask.seen = seen
    return ask


def words(blob):
    out = []
    for s in Presentation(io.BytesIO(blob)).slides:
        for x, _ in deck_like._all(s.shapes):
            if getattr(x, "has_table", False) and x.has_table:
                out += [c.text for r in x.table.rows for c in r.cells]
            elif getattr(x, "has_chart", False) and x.has_chart:
                out += [str(c) for c in x.chart.plots[0].categories] + [str(v) for q in x.chart.plots[0].series for v in q.values]
            elif x.has_text_frame:
                out.append(x.text_frame.text)
    return "\n".join(out)


def make(ask, blob=None, pics=True, extra=0):
    return deck_like.write(blob or sample(), PAPERS, [("站点.jpg", photo("orange"), "站点照片")] if pics else [], "优秀员工宣传", ask, extra=extra)


# ------------------------------------------------------------------ slides

def test_the_sample_is_read_as_slots():
    s = deck_like.Sample(sample())
    k = [x.kind for x in s.pages[1]["slots"]]
    assert sorted(k) == ["chart", "table", "text", "text", "wall"]              # three photos are one wall; the note on the chart goes with the chart
    c = next(x for x in s.pages[1]["slots"] if x.kind == "chart")
    assert c.looks["labels"] == ["一月", "二月", "三月"] and len(c.parts) == 1
    assert s.pages[1]["number"] is not None                                     # a page number typed by hand is not a figure
    assert deck_like.learn(sample(), "x.pptx")["counts"]["charts"] == 1


def test_a_new_deck_in_the_old_format():
    r = make(model(), extra=1)
    t, rep = words(r["pptx"]), r["report"]
    assert rep["ok"] and rep["pages"] == 4 and not rep["left"] and not rep["lost"]
    for old in ("黄旧例", "旧例仓储部", "搬迁", "730", "叉车", "一月", "310"):
        assert old not in t, old
    for new in ("林示例", "96.2", "81.5", "完成 14 个用例", "谢谢大家"):
        assert new in t, new
    assert rep["photos_needed"] == ["page 3: 验收现场"] and rep["asks"] == ["一张本人照片"]
    prs = Presentation(io.BytesIO(r["pptx"]))
    charts = [[tuple(x.chart.plots[0].categories) for x in s.shapes if getattr(x, "has_chart", False) and x.has_chart] for s in prs.slides]
    assert charts == [[], [("11 月", "升到")], [("用例", "缺陷")], []]             # two pages from one sample page have a chart each
    assert [next(x.text_frame.text for x in s.shapes if x.has_text_frame and x.text_frame.text in "1234") for s in list(prs.slides)[1:3]] == ["2", "3"]
    parts = [n for n in __import__("zipfile").ZipFile(io.BytesIO(r["pptx"])).namelist()]
    assert sum(n.startswith("ppt/slides/slide") for n in parts) == 4 and not any("notesMaster" in n and "xx" in n for n in parts)


def test_figures_that_are_not_in_the_papers_do_not_get_on_a_slide():
    bad = model(text=[{"look": "a", "text": "通过率达到 99.9%", "src": ["H3"]}], chart={"labels": ["甲", "乙", "丙"], "series": [{"name": "x", "values": [1200, 1300, 1400]}], "src": ["H2"]})
    r = make(bad)
    t = words(r["pptx"])
    assert "99.9" not in t and "1200" not in t and r["report"]["dropped"]
    asked = [p for n, _, p in bad.seen if n == "slots" and "put right" in p]
    assert asked and "99.9 is not in the facts it names" in asked[0]              # the model is told once, then the line is left out


def test_long_text_shrinks_and_stays_inside_its_room():
    r = make(model(text=[{"look": "a", "text": "林示例每周五和周示例一起复盘，" * 9, "src": ["H1"]}]))
    s = deck_like.Sample(sample())
    x = next(x for x in s.pages[1]["slots"] if x.kind == "text" and x.rect[1] > 380)
    p = Presentation(io.BytesIO(r["pptx"])).slides[1]
    sizes = [q.font.size.pt for y in p.shapes if y.has_text_frame and "复盘" in y.text_frame.text for g in y.text_frame.paragraphs for q in g.runs if q.font.size]
    assert sizes and 9 <= min(sizes) < 14 and x.rect[1] + x.room <= 540


def test_a_page_with_nothing_to_say_goes():
    plan = {"story": "x", "pages": [{"like": 1, "title": "a", "facts": ["H1"]}, {"like": 2, "title": "b", "facts": []}]}      # not a closing page
    r = make(model(plan=plan))
    assert r["report"]["pages"] == 1 and "黄旧例" not in words(r["pptx"]) and "730" not in words(r["pptx"])


def test_what_does_not_fit_goes_on_a_page_of_its_own():
    one = {"type": "table", "cols": ["a", "b"], "rows": [["林示例", "周示例"]] * 6, "src": ["H1"], "head": "多出来的表"}
    plan = {"story": "x", "pages": [{"like": 2, "title": "b", "facts": ["H1"]}]}
    r = make(model(add=[one], plan=plan))
    assert r["report"]["pages"] == 1 and (r["report"]["no_room"] or words(r["pptx"]).count("周示例") >= 6)      # one drawing: in an empty corner, or said
    r = make(model(add=[one] * 3, plan=plan))
    assert r["report"]["pages"] == 2 and "（续）" in words(r["pptx"]) and not r["report"]["no_room"]      # several: the page goes on


def test_not_a_deck():
    with pytest.raises(deck_like.DeckLikeError):
        deck_like.learn(b"PK nothing", "x.pptx")


def test_stub_write_keeps_chart_table_rows_and_page_count():
    ask = model(plan={"story": "from hire to test", "asks": [], "pages": [
        {"like": 1, "title": "林示例", "facts": ["H1"], "pics": []},
        {"like": 5, "title": "ghost", "facts": ["H2"], "pics": []},
        {"like": 6, "title": "ghost2", "facts": ["H3"], "pics": []},
        {"like": 3, "title": "谢谢大家", "facts": [], "pics": []},
    ]}, table=[{"c": [["第 3 周", "完成 14 个用例", "发现 5 个缺陷"]], "src": ["H2"]}],
              chart={"labels": ["11 月", "升到"], "series": [{"name": "通过率", "values": [81.5, 96.2]}], "src": ["H3"]})
    r = make(ask)
    t, rep = words(r["pptx"]), r["report"]
    assert rep["pages"] == 3
    assert any("like 5" in x or "like 6" in x for x in rep.get("like_bad") or [])
    assert "14" in t and "5" in t
    assert "81.5" in t or "96.2" in t
    prs = Presentation(io.BytesIO(r["pptx"]))
    charts = [1 for s in prs.slides for x in s.shapes if getattr(x, "has_chart", False) and x.has_chart]
    assert charts, "chart page of the sample must be planned and filled"


# ------------------------------------------------------------------ workbooks

def book():
    wb = openpyxl.Workbook()
    ws, thin = wb.active, Side(style="thin")
    ws.title = "计划"
    ws["A1"] = "旧例仓储部 入职计划"
    ws["A2"], ws["B2"], ws["C2"], ws["D2"] = "姓名", "黄旧例", "工号", "E1001"
    for a in ("A2", "C2"):
        ws[a].fill = PatternFill("solid", fgColor="DDDDDD")
    for c, v in enumerate(("阶段", "活动", "说明", "负责人"), 1):
        ws.cell(4, c, v).font = Font(bold=True)
    for r, row in enumerate([("入门", "认识仓库", "走一遍 12 个货架", "黄旧例"), (None, "安全培训", "2024-03-13 完成叉车安全课", "黄旧例"), ("上岗", "搬迁", "搬完 730 箱", "黄旧例")], 5):
        for c, v in enumerate(row, 1):
            q = ws.cell(r, c, v)
            q.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws.merge_cells("A5:A6")
    wb.create_sheet("空白")
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_a_workbook_in_the_old_format():
    def ask(system, prompt, need):
        if need == "items":
            return {"items": FACTS}
        o = json.loads(prompt.split("This sheet:\n")[1].split("\n\nFacts:")[0])
        assert [c["name"] for c in o["columns"]] == ["阶段", "活动", "说明", "负责人"] and o["columns"][0]["grouped"]
        assert set(o["form"]) == {"B2", "D2"}
        return {"title": "测试部 入职计划", "blocks": [{"form": {"B2": "林示例", "D2": "E2047"}, "rows": [
            {"c": ["入门", "写用例", "1) 第 3 周完成 14 个用例\n2) 发现 5 个缺陷", "林示例"], "src": ["H2"]}, {"c": ["入门", "复盘", "11 月通过率 96.2%", "林示例"], "src": ["H3"]},
            {"c": ["站点", "验收", "12-09 去港口站点（计划）", ""], "src": ["H4"]}, {"c": ["站点", "编的", "提升 300%", ""], "src": ["H4"]}]}]}
    r = sheet_like.write(book(), PAPERS, "我的入职计划", ask)
    wb, rep = openpyxl.load_workbook(io.BytesIO(r["xlsx"])), r["report"]
    ws = wb["计划"]
    t = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert rep["ok"] and wb.sheetnames == ["计划"] and rep["sheets_left_out"] == ["空白: no table found on this sheet"]
    assert ws["A1"].value == "测试部 入职计划" and ws["B2"].value == "林示例" and ws["D2"].value == "E2047"
    assert "黄旧例" not in t and "730" not in t and "300" not in t and "14 个用例" in t
    assert "A5:A6" in {str(m) for m in ws.merged_cells.ranges} and ws["A4"].font.b
    assert ws["C7"].border.left.style == "thin" and ws.row_dimensions[5].height > 25      # two lines need a higher row
    assert any("300" in x for x in rep["open"])


def test_a_sheet_with_other_names_across():
    wb = openpyxl.Workbook()
    ws = wb.active
    for c, v in enumerate(("事项", "黄旧例", "吴旧例"), 1):
        ws.cell(1, c, v).font = Font(bold=True)
    for r in range(2, 5):
        for c in range(1, 4):
            ws.cell(r, c, f"旧内容{r}{c}")
    b = io.BytesIO()
    wb.save(b)
    r = sheet_like.write(b.getvalue(), PAPERS, "分工", lambda s, p, need: {"items": FACTS} if need == "items" else {"cols": ["事项", "林示例", "周示例", "主管"], "blocks": [{"form": {}, "rows": [{"c": ["写用例", "做", "看", ""], "src": ["H2"]}]}]})
    ws = openpyxl.load_workbook(io.BytesIO(r["xlsx"])).active
    assert [c.value for c in ws[1]] == ["事项", "林示例", "周示例", "主管"] and ws["B2"].value == "做"


# ------------------------------------------------------------------ big tables

def table(tmp_path, n=4000):
    f = tmp_path / "工时.csv"
    f.write_text("日期,部门,计划,实际\n" + "\n".join(f"2026/{i % 11 + 1}/{i % 28 + 1},{'甲部 乙部'.split()[i % 2]},8,{8 + i % 3}" for i in range(n)), "gb18030")
    return f


def test_a_big_table_is_asked_with_sql(tmp_path):
    f = table(tmp_path)
    assert crunch.big(f)
    db = tmp_path / "d.db"
    t = crunch.load([("工时.csv", f)], db)
    assert t == [{"table": "工时", "rows": 4000, "file": "工时.csv"}]
    said = []

    def ask(system, prompt, need):
        said.append(prompt)
        if "failed" in prompt:
            return {"queries": [{"title": "各部门实际工时", "sql": 'SELECT "部门" 部门, SUM("实际") 小时 FROM "工时" GROUP BY 1 ORDER BY 1'}]}
        return {"queries": [{"title": "总工时", "sql": 'SELECT SUM("计划") 计划, SUM("实际") 实际 FROM "工时"'}, {"title": "写错的", "sql": 'SELECT "没有这列" FROM "工时"'}, {"title": "删表", "sql": 'DROP TABLE "工时"'}]}
    r = crunch.findings(db, t, "各部门工时", ask)
    assert "values 乙部 / 甲部" in said[0] or "values 甲部 / 乙部" in said[0]
    assert "2026-01-01" in said[0]                              # dates are made sortable
    assert "总工时：计划 = 32000，实际 = 35999" in r["text"] and "各部门实际工时：部门 甲部，小时 = " in r["text"]
    assert len(r["queries"]) == 2 and not r["failed"]
    assert sqlite3.connect(db).execute('SELECT COUNT(*) FROM "工时"').fetchone()[0] == 4000


@pytest.mark.parametrize("sql", ["DELETE FROM 工时", "SELECT 1; DROP TABLE 工时", "ATTACH 'x.db' AS x", "PRAGMA table_info(工时)", "WITH a AS (SELECT 1) INSERT INTO 工时 VALUES (1,2,3,4)", "SELECT load_extension('x')"])
def test_only_reading_is_allowed(tmp_path, sql):
    db = tmp_path / "d.db"
    crunch.load([("工时.csv", table(tmp_path, 100))], db)
    with pytest.raises(crunch.CrunchError):
        crunch.run(db, sql)


def test_a_report_is_not_a_table(tmp_path):
    wb = openpyxl.Workbook()
    for i in range(200):
        wb.active.append([f"第 {i} 天", "写了用例，和导师一起看了结果，下午整理了问题清单并发到群里等待大家确认", "继续"])
    wb.save(tmp_path / "日报.xlsx")
    assert not crunch.big(tmp_path / "日报.xlsx")


# ------------------------------------------------------------------ the page

@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deck_engine.studio import same

    class Now:
        def submit(self, fn):
            fn()
    app = FastAPI()
    static = __import__("pathlib").Path(same.__file__).parent / "static"
    app.include_router(same.build(lambda: tmp_path, Now(), None, static))
    m = model()

    def ask(system, prompt, _n, need):
        if need == "queries":
            return {"queries": [{"title": "总工时", "sql": 'SELECT SUM("实际") 实际 FROM "工时"'}]}
        return m(system, prompt, need)
    monkeypatch.setattr(same.ai, "ready", lambda: (True, "ascend"))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", ask)
    monkeypatch.setattr(same, "_previews", lambda *a, **k: 0)
    c = TestClient(app)
    c.ask = m
    return c


def test_from_papers_to_a_file_over_http(client, tmp_path):
    c = client
    p = c.post("/api/same/projects", json={"name": "林示例", "about": "林示例的试用期"}).json()["id"]
    base = f"/api/same/projects/{p}"
    assert c.post(f"{base}/files?filename=周报.md", content=PAPERS[0][1].encode()).json()["added"][0]["kind"] == "paper"
    assert c.post(f"{base}/files?filename=工时.csv", content=table(tmp_path).read_bytes()).json()["added"][0]["kind"] == "table"
    assert c.post(f"{base}/files?filename=站点照片.jpg", content=photo("orange")).status_code == 200
    again = c.post(f"{base}/files?filename=周报2.md", content=PAPERS[0][1].encode())
    assert again.status_code == 422 and "已经在项目里" in again.json()["detail"]["error"]
    pics = c.get(base).json()["pictures"]
    assert len(pics) == 1 and c.get(f"{base}/pictures/{pics[0]['id']}").status_code == 200
    s = c.post("/api/same/samples?filename=宣传.pptx", content=sample()).json()
    assert s["kind"] == "deck" and "3 页" in s["say"]
    c.post(f"/api/same/samples/{s['id']}/rules", json={"text": "不要写工号"})
    j = c.post(f"{base}/make", json={"sample": s["id"], "request": "优秀员工宣传"}).json()["job"]
    j = c.get(f"/api/same/jobs/{j}").json()
    assert j["state"] == "done", j
    run = j["result"]
    assert run["report"]["ok"] and "林示例" in words(c.get(f"{base}/runs/{run['id']}/file").content)
    rec = c.get(f"{base}/runs/{run['id']}/record.md").text
    assert "不要写工号" in rec and "系统提示词" in rec and "总工时：实际 = 35999" in rec       # what the person said and what the data answered are in the prompts
    assert c.get(base).json()["facts"] == {"n": 3, "fresh": True, "queries": 1}
    n = sum(k == "items" for k, *_ in c.ask.seen)
    j = c.get("/api/same/jobs/" + c.post(f"{base}/make", json={"sample": s["id"], "request": "再做一份"}).json()["job"]).json()
    assert "collect the facts" in c.get(f"{base}/runs/{j['result']['id']}/record.md").text      # and the reading stands in every record
    assert sum(k == "items" for k, *_ in c.ask.seen) == n                       # papers are read once for every file made from them
    assert c.get("/api/same").json()["samples"][0]["requests"] == ["再做一份", "优秀员工宣传"]


def test_no_model_says_so(client, monkeypatch):
    from deck_engine.studio import same
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model set up"))
    p = client.post("/api/same/projects", json={"name": "x"}).json()["id"]
    client.post(f"/api/same/projects/{p}/files?filename=a.md", content="林示例写了 14 个用例，发现 5 个缺陷，每周五复盘".encode())
    j = client.get("/api/same/jobs/" + client.post(f"/api/same/projects/{p}/read").json()["job"]).json()
    assert j["state"] == "failed" and "no model set up" in j["error"]


def test_paths_cannot_leave_the_store(client):
    for u in ("/api/same/projects/..%2F..%2Fx", "/api/same/projects/abc", "/api/same/projects/0123456789ab"):
        assert client.get(u).status_code == 404
    p = client.post("/api/same/projects", json={"name": "x"}).json()["id"]
    assert client.get(f"/api/same/projects/{p}/runs/0123456789ab/..%2f..%2fproject.json").status_code == 404
    assert re.fullmatch(r"[0-9a-f]{12}", p)


def _register():
    """A team's register: title, form line, header, a level column with a colour per value, a formula column, a drop-down, frozen header."""
    from openpyxl.styles import Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "台账"
    ws.merge_cells("A1:F1")
    ws["A1"] = "旧项目 风险台账"
    ws["A1"].font = Font(size=16, bold=True)
    box = Border(*(Side(style="thin"),) * 4)
    for c, v in enumerate(["项目经理", "旧经理", "版本", "V3", "日期", "2025-03-04"], 1):
        ws.cell(2, c, v).border = box
    for c, v in enumerate(["编号", "风险", "等级", "开始", "天数", "责任人"], 1):
        x = ws.cell(3, c, v)
        x.font, x.fill, x.border = Font(bold=True), PatternFill("solid", fgColor="C6E0D9"), box
    for r, (lv, col) in enumerate((("高", "F8CBAD"), ("中", "FFE699"), ("高", "F8CBAD"), ("低", "C6E0B4")), 4):
        for c, v in enumerate([f"R-0{r}", f"旧项目的第 {r} 条风险说明文字", lv, 5, f"=D{r}*2", "旧经理"], 1):
            ws.cell(r, c, v).border = box
        ws.cell(r, 3).fill = PatternFill("solid", fgColor=col)
    dv = DataValidation(type="list", formula1='"高,中,低"')
    ws.add_data_validation(dv)
    dv.add("C4:C7")
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = "A3:F7"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_a_register_keeps_its_header_colours_formulas_lists_and_says_how_alike_it_is():
    from deck_engine.studio import sheet_like as X
    facts = [{"id": "H1", "type": "info", "when": "", "text": "备件延期 王示例 工单积压", "src": ["L1"]}]
    rows = [{"c": [f"Q-{n}", "备件延期", lv, "7", "", "王示例"], "src": ["H1"]} for n, lv in enumerate(["低", "高", "中", "未定", "高", "低"], 1)]
    r = X.write(_register(), [("a", "备件延期 王示例 工单积压 需要换供应商 7 天之内")], "台账", lambda s, p, n: {"title": "新项目 风险台账", "blocks": [{"form": {"B2": "王示例"}, "rows": rows}]}, facts=facts)
    ws = openpyxl.load_workbook(io.BytesIO(r["xlsx"])).active
    assert [c.value for c in ws[3]] == ["编号", "风险", "等级", "开始", "天数", "责任人"] and ws["B2"].value == "王示例"
    assert [ws.cell(n, 3).fill.fgColor.rgb[-6:] if ws.cell(n, 3).fill.fill_type else "" for n in range(4, 10)] == ["C6E0B4", "F8CBAD", "FFE699", "", "F8CBAD", "C6E0B4"]
    assert [ws.cell(n, 5).value for n in (4, 9)] == ["=D4*2", "=D9*2"]
    assert ws.freeze_panes == "A4" and ws.auto_filter.ref == "A3:F9" and str(ws.data_validations.dataValidation[0].sqref) == "C4:C9"
    assert r["report"]["like"] == 100 and r["report"]["ok"]


def test_the_likeness_can_fail():
    from deck_engine.studio import sheet_like as X
    wb = openpyxl.load_workbook(io.BytesIO(_register()))
    ws = wb.active
    ws.delete_rows(3)
    for row in ws.iter_rows():
        for c in row:
            c.fill = openpyxl.styles.PatternFill()
    b = io.BytesIO()
    wb.save(b)
    n, gone = X.likeness(_register(), b.getvalue(), ["台账"])
    assert n < 60 and "台账: 等级" in gone
