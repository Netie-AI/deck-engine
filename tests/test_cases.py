"""Project decks: papers to facts, facts to a deck, a team's own deck learned and refilled, and what travels between computers. Invented data only."""
import io
import json
import random
import re
import zipfile
from pathlib import Path

import pytest

from deck_engine import engine
from deck_engine.studio.cases import agree, ai, desk, foreign, share, simulate as S, teach
from deck_engine.studio.cases import papers as P

K = P.kind("dtrb")


def read(t, photos=0):
    return [P.digest(K, n, b) for n, b in S.papers(t, photos).items()]


def test_values():
    assert P.date_of("22/03/2027") == P.date_of("2027年3月22日") == P.date_of("March 22, 2027") == "2027-03-22"
    assert P.date_of("2027-13-45") is None
    assert P.money_of("S$ 1.2 million") == (1200000.0, "SGD") and P.money_of("376.4万 新元") == (3764000.0, "SGD")
    assert P.typed("number", "待定") is None


def test_reader_on_projects_with_known_answers():
    c = S.measure(range(700, 730), show=False)["counts"]
    assert (c["wrong"], c["missing"], c["rows_extra"], c["false_alarm"]) == (0, 0, 0, 0)
    assert c["fields"] >= 700 and c["rows_right"] == c["rows"] and c["found"] == c["problems"]


def test_papers_that_disagree_are_never_settled_in_silence():
    t = next(S.make(s) for s in range(1, 200) if "arrival_clash" in S.make(s)["problems"])
    s = agree.settle(K, read(t))
    assert s["fields"]["arrival"]["state"] == "conflict" and s["fields"]["arrival"]["value"] == t["arrival"].isoformat()      # the plan wins over the minutes
    q = next(q for q in s["questions"] if q["id"] == "arrival")
    assert len(q["options"]) == 2 and any(c["id"] == "clash:arrival" and c["state"] == "fail" for c in s["checks"])
    a = agree.settle(K, read(t), {"arrival": "2027-12-01"})
    assert a["fields"]["arrival"]["state"] == "answered" and a["fields"]["arrival"]["value"] == "2027-12-01" and "arrival" not in a["conflicts"]


def test_a_number_of_something_else_is_not_the_field():
    p = {"name": "x.docx", "role": "design", "rows": [{"loc": "1", "cells": ["Eight racks at 13.8 kW each, rack weighs 630 kg"], "t": None, "head": False}], "pictures": []}
    assert "racks" not in P.fields_in(K, p)


def team_deck(t):
    """A deck of another team, with its own headers and one table nobody described."""
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()

    def slide(title, rows=None):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = title
        if rows:
            g = s.shapes.add_table(len(rows), len(rows[0]), Inches(.5), Inches(1.6), Inches(9), Inches(.4 * len(rows))).table
            for i, r in enumerate(rows):
                for j, c in enumerate(r):
                    g.cell(i, j).text = str(c)
        return s
    slide(t["project"][0] + " 云服务上线评审")
    slide("1.1 项目信息", [["客户名称", t["customer"][0], "合同编号", t["po_no"]], ["合同金额", f"{t['cur']} {t['amount']:,}", "上线日期", t["accept_date"].isoformat()]])
    d = t["accept_date"]
    s = slide("1.2 本次变更")
    s.shapes.add_textbox(Inches(.5), Inches(2), Inches(9), Inches(1)).text_frame.text = f"{t['customer'][0]}计划在{d.year}年{d.month}月{d.day}日前完成切换，中断超过十分钟立即回退。"
    slide("2.1 云资源清单", [["序号", "资源", "规格编码", "数量"]] + [[i, b["name"][0], b["model"], b["qty"]] for i, b in enumerate(t["boq"], 1)])
    slide("2.2 容量与配额", [["配额名称", "当前用量", "申请上限", "审批人"]] + [list(x) for x in quota(t)])
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


def quota(t):
    r = random.Random(t["seed"])
    return [(n, r.randint(10, 400), r.randint(500, 2000), r.choice(S.PEOPLE)) for n in ("弹性 IP", "云硬盘容量", "专线带宽")]


def quota_paper(t):
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["云资源配额表（虚构示例）"])
    wb.active.append(["配额名称", "已用", "上限", "审批"])
    for x in quota(t):
        wb.active.append(list(x))
    return S._save(wb)


@pytest.fixture
def zh(monkeypatch):
    init = S.W.__init__
    monkeypatch.setattr(S.W, "__init__", lambda self, r, lang: init(self, r, "zh"))


def files_of(t):
    return {**S.papers(t, 1), "配额申请.xlsx": quota_paper(t)}


def cells(blob):
    return [[P.norm(c) for t in s["tables"] for r in t["rows"] for c in r] + [P.norm(p) for t in s["texts"] for p in t["paras"]] for s in teach.open_deck(blob)["slides"]]


def test_teach_once_then_refill_with_a_new_project(zh, tmp_path):
    a, b = S.make(12), S.make(45)
    tid = desk.new_lesson(tmp_path)["id"]
    for n, x in files_of(a).items():
        desk.lesson_file(tmp_path, tid, n, x)
    for v in ("v1.0", "v1.2"):
        desk.lesson_file(tmp_path, tid, f"云服务上线评审 {v}.pptx", team_deck(a))
    les = desk.lesson(tmp_path, tid)
    assert les["decks"] == 2 and les["different_decks"] == 1 and les["name"] == "云服务上线评审" and les["example"].endswith("v1.2.pptx")
    kid = desk.learn(tmp_path, tid, {"zh": "云服务上线评审", "team": "云服务"})["kind"]
    v = desk.kind_view(tmp_path, kid)
    assert "容量与配额" in v["report"]["new_tables"] and v["report"]["facts_from_papers"] >= 4
    pid = desk.new_project(tmp_path, "新项目", kid)["id"]
    for n, x in files_of(b).items():
        desk.add_file(tmp_path, pid, n, x)
    p, k, digs, s = desk.facts(tmp_path, pid)
    old = json.loads((tmp_path / "cases/kinds" / kid / "old.json").read_text("utf-8"))
    out = teach.refill(k, team_deck(a), old, s)
    want = cells(team_deck(b))
    for i, (g, w) in enumerate(zip(cells(out["pptx"]), want)):
        assert not [c for c in w if c and c not in g and not P.date_of(c)], f"slide {i + 1}"
    assert out["report"]["left"] == [] and out["report"]["missing"] == []


def test_a_missing_fact_is_marked_and_an_old_name_is_found(zh):
    a, b = S.make(12), S.make(45)
    r = teach.learn([("a.pptx", team_deck(a))], [P.digest(K, n, x) for n, x in files_of(a).items()], K, {"zh": "云服务上线评审"})
    s = agree.settle(r["kind"], [])
    out = teach.refill(r["kind"], team_deck(a), r["old"], s)
    text = " ".join(c for x in cells(out["pptx"]) for c in x)
    assert "待填" in text and a["po_no"].lower() not in text
    assert teach.leftovers(team_deck(a), r["old"], {P.norm(b["customer"][0])})          # the check can fail: the old deck itself is full of old names


def test_old_attachments_and_hidden_names_do_not_travel(zh):
    """Found on a real deck: the shape was gone from the slide and the old customer's workbook was still inside the file."""
    from pptx import Presentation
    from pptx.util import Inches
    a, b = S.make(12), S.make(45)
    prs = Presentation(io.BytesIO(team_deck(a)))
    x = prs.slides[1].shapes.add_ole_object(io.BytesIO(S.boq(a, random.Random(1))[1]), "Excel.Sheet.12", Inches(1), Inches(5))
    x._element.xpath(".//p:cNvPr")[0].set("descr", a["customer"][0])
    prs.core_properties.author = a["customer"][0]
    h = io.BytesIO()
    prs.save(h)
    old_deck = h.getvalue()
    assert teach.audit(old_deck, [a["customer"][0]])            # the check sees it in the old file
    r = teach.learn([("a.pptx", old_deck)], [P.digest(K, n, f) for n, f in files_of(a).items()], K, {"zh": "云服务上线评审"})
    out = teach.refill(r["kind"], old_deck, r["old"], agree.settle(r["kind"], [P.digest(r["kind"], n, f) for n, f in files_of(b).items()]))
    with zipfile.ZipFile(io.BytesIO(out["pptx"])) as z:
        assert not [n for n in z.namelist() if "embeddings" in n]
        assert not [n for n in z.namelist() if a["customer"][0] in z.read(n).decode("utf-8", "ignore")]
    assert out["report"]["attachments"] == 1 and out["report"]["left"] == []


def test_versions_are_one_example_and_two_projects_are_two():
    f = [{"name": n, "role": "deck", "text": t} for n, t in (("评审 v1.0.pptx", "甲" * 300), ("评审 v1.1 (1).pptx", "甲" * 290 + "乙" * 10), ("别的项目.pptx", "丙丁" * 200))]
    got = {x["name"]: x["same_as"] for x in teach.sort_files(f)["files"]}
    assert got["评审 v1.1 (1).pptx"] and not got["别的项目.pptx"]


def test_what_travels_holds_no_names_and_comes_back_for_everyone(zh, tmp_path):
    a = S.make(12)
    for who, name in (("one", "云服务上线评审"), ("two", "云上线评审会")):
        st = tmp_path / who
        tid = desk.new_lesson(st)["id"]
        for n, x in files_of(a).items():
            desk.lesson_file(st, tid, n, x)
        desk.lesson_file(st, tid, "例子.pptx", team_deck(a))
        desk.learn(st, tid, {"zh": name})
        r = share.give(st, tmp_path / "in" / f"{who}.zip", who=who)
        with zipfile.ZipFile(tmp_path / "in" / r["file"]) as z:
            text = " ".join(z.read(n).decode() for n in z.namelist())
            assert not [n for n in z.namelist() if n.endswith(".pptx")]
        for word in (a["customer"][0], a["project"][0], a["po_no"], f"{a['amount']:,}", *[x["owner"] for x in a["risks"] if x["owner"]]):
            assert word not in text, word
    m = share.merge(tmp_path / "in", tmp_path / "pack.zip", log=lambda x: None)
    assert m["files"] == 2 and m["kinds"] == 1 and not m["refused"]          # the same type under two names is one type
    new = tmp_path / "fresh"
    assert share.install(new, (tmp_path / "pack.zip").read_bytes())["installed"]
    assert any(k["learned"] for k in desk.kinds(new))
    assert share.install(tmp_path / "one", (tmp_path / "pack.zip").read_bytes())["kept_yours"]     # what a person taught is not overwritten


def test_a_bad_pack_is_refused(tmp_path):
    k = json.loads(json.dumps(K))
    k["id"] = "evil"
    k["fields"][0]["alias"].append("(a+)+$")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("cases-pack.json", "{}")
        z.writestr("kinds/evil/kind.json", json.dumps(k))
        z.writestr("kinds/../../x/kind.json", "{}")
    r = share.install(tmp_path, b.getvalue())
    assert r["installed"] == [] and r["refused"] and not (tmp_path / "x").exists()
    with pytest.raises(ValueError):
        share.install(tmp_path, b"not a zip")


def test_a_model_counts_only_with_its_quote():
    p = {"name": "a.docx", "role": "minutes", "rows": [{"loc": "p1", "cells": ["The goods land at the site on 5 May 2027."], "t": None, "head": False}]}
    say = lambda facts: lambda *_: {"facts": facts}      # noqa: E731
    ok = {"id": "arrival", "value": "2027-05-05", "paper": "a.docx", "quote": "The goods land at the site on 5 May 2027."}
    assert ai.find_facts(K, [p], ["arrival"], say([ok]))["arrival"]["value"] == "2027-05-05"
    assert ai.find_facts(K, [p], ["arrival"], say([dict(ok, value="2027-06-05")])) == {}
    assert ai.find_facts(K, [p], ["arrival"], say([dict(ok, quote="arrival is 5 May 2027")])) == {}
    s = {"fields": {"racks": {"show": "12"}}, "tables": {}, "lists": {}}
    got = ai.reword(K, s, [{"page": "x", "text": "old 88"}, {"page": "x", "text": "old"}], lambda *_: {"lines": {"1": "12 racks", "2": "99 racks"}})
    assert got == ["12 racks", None]


def test_the_deck_is_the_same_twice_and_names_its_gaps():
    from deck_engine.studio.cases import deck
    t = next(S.make(s) for s in range(1, 200) if S.make(s)["problems"] == ["no_cases"])
    s = agree.settle(K, read(t))
    a, b = (deck.Deck(K, s).build() for _ in range(2))
    assert a["spec"] == b["spec"] and "acceptance" in a["gaps"]
    from deck_engine import schema
    assert schema.validate(a["spec"]) == []


def test_routes(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient
    from deck_engine.studio import app as studio
    monkeypatch.setattr(studio, "STORE", tmp_path)
    c = TestClient(studio.create_app())
    assert "教它一种新的胶片" in c.get("/cases/").text
    pid = c.post("/api/cases/projects", json={"name": "x", "kind": "dtrb"}).json()["id"]
    for n, b in S.papers(S.make(3), 0).items():
        assert c.post(f"/api/cases/projects/{pid}/files", params={"filename": n}, content=b).status_code == 200
    assert c.post(f"/api/cases/projects/{pid}/files", params={"filename": "../../evil.docx"}, content=b"junk").status_code == 422
    v = c.get(f"/api/cases/projects/{pid}").json()
    assert sum(bool(f["show"]) for f in v["fields"]) >= 20 and not v["ai"]["ready"]
    assert c.get("/api/cases/projects/../../etc").status_code == 404
    assert c.post(f"/api/cases/projects/{pid}/ask-model").status_code == 200        # says why it cannot, in the job


def test_foreign_paper_becomes_a_file():
    for fmt in ("docx", "xlsx", "pdf"):
        n, b = foreign.to_file({"role": "po", "name": "Order 1", "format": fmt, "parts": [{"h": "Order"}, {"kv": [["PO Number", "PO123456"], ["Total", "SGD 1,000"]]}]}, "en")
        assert P.digest(K, n, b)["fields"]["po_no"][0]["value"] == "PO123456"


def test_no_company_or_customer_words_in_the_kind():
    text = json.dumps(K, ensure_ascii=False)
    assert not re.search(r"\bDBS\b|\bUOB\b|星展|大华", text)


def test_the_kit_for_everyone(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    exe = tmp_path / "DeckStudio.exe"
    exe.write_bytes(b"MZ" + bytes(1_100_000))
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, str(root / "packaging/make_kit.py"), "--exe", str(exe), "-o", str(tmp_path / "kit.zip")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    with zipfile.ZipFile(tmp_path / "kit.zip") as z:
        names = z.namelist()
        assert "DeckStudio/使用说明.txt" in names and sum("示例资料" in n for n in names) >= 10
        pack = next(n for n in names if "cases-pack" in n)
        (tmp_path / "next").mkdir()
        (tmp_path / "next" / Path(pack).name).write_bytes(z.read(pack))
    said = []
    share.install_once(tmp_path / "st", tmp_path / "next", said.append)
    share.install_once(tmp_path / "st", tmp_path / "next", said.append)
    assert len(said) == 1           # taken once, not on every start


# ------------------------------------------------------------------ any file, and the graphs and pictures inside

def _pptx_of(build):
    import io as _io
    from pptx import Presentation
    p = Presentation()
    build(p)
    b = _io.BytesIO()
    p.save(b)
    return b.getvalue()


def _chart_deck(kind, cats, series, title="吞吐测试", say="测试条件：FP16，输入 1024，输出 1024，并发 32。"):
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches

    def go(p):
        s = p.slides.add_slide(p.slide_layouts[5])
        s.shapes.title.text = title
        d = CategoryChartData()
        d.categories = cats
        for n, v in series.items():
            d.add_series(n, v)
        s.shapes.add_chart(kind, Inches(1), Inches(1.6), Inches(6), Inches(4), d)
        s.shapes.add_textbox(Inches(7.2), Inches(2), Inches(2.5), Inches(1)).text_frame.text = say
    return _pptx_of(go)


def _topology(p):
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.util import Inches
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "组网方案"
    for i in range(4):
        b = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(.5 + i * 2.3), Inches(5), Inches(1.8), Inches(.8))
        b.text_frame.text = f"节点 {i + 1}"
        s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(5), Inches(2.5), b.left, b.top)


def test_formats_open_or_say_what_to_do():
    import zipfile
    from deck_engine.studio.cases import formats as F
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("a/说明.txt", "承重上限：1500 kg/m2")
        z.writestr("图.dwg", b"AC1027")
        z.writestr("__MACOSX/x", b"")
    got = F.expand("资料.zip", b.getvalue())
    assert [n for n, _ in got] == ["说明.txt", "__skipped__"] and "PDF" in got[1][1].decode()
    # a Windows zip: names in GBK without the UTF-8 mark
    raw = b.getvalue()
    b2 = io.BytesIO()
    with zipfile.ZipFile(b2, "w") as z:
        z.writestr("ABCD.txt", "x")
    raw = b2.getvalue().replace(b"ABCD.txt", "报告".encode("gb18030") + b".txt")
    assert F.expand("x.zip", raw)[0][0] == "报告.txt"
    assert F.expand("导出.xls", "名称\t数量\nA, B\t3".encode("gb18030"))[0] == ("导出.csv", '名称,数量\r\n"A, B",3\r\n'.encode())
    for n, x in (("a.docx", b"junk"), ("a.pdf", b""), ("a.mp4", b"\0\0"), ("a.rar", b"Rar!\x1a\x07"), ("a.bin", b"\0\1\2")):
        with pytest.raises(F.FormatError):
            F.expand(n, x)


def test_mail_is_read_and_its_attachment_is_a_paper(tmp_path):
    from email.message import EmailMessage
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = "供电确认", "a@example.com", "b@example.com"
    m.set_content("单柜供电上限：15 kW。")
    m.add_attachment("承重上限：1500 kg/m2".encode(), maintype="text", subtype="plain", filename="承重.txt")
    p = desk.new_project(tmp_path, "x", "dtrb")["id"]
    r = desk.add_file(tmp_path, p, "确认.eml", m.as_bytes())
    assert r["files"] == ["确认.eml", "承重.txt"]
    f = {x["id"]: x["show"] for x in desk.view(tmp_path, p)["fields"]}
    assert f["rack_limit"] == "15" and f["floor"] == "1500"


def test_a_place_in_the_room_is_not_a_count():
    d = P.digest(K, "工勘.txt", "工勘\n图 1 机柜位置，第 3 排\n机柜数量：4".encode())
    assert [x["value"] for x in d["fields"]["racks"]] == [4]


@pytest.mark.parametrize("kind,series", [("COLUMN_CLUSTERED", 1), ("BAR_CLUSTERED", 4), ("LINE", 2), ("COLUMN_STACKED", 3), ("PIE", 1)])
def test_a_graph_comes_back_native_with_every_number(kind, series, tmp_path):
    from pptx import Presentation
    from pptx.enum.chart import XL_CHART_TYPE
    from deck_engine.studio.cases import assets as A, exhibits as X
    cats = [f"{n} 机房" for n in "甲乙丙丁戊己庚辛"]
    data = {f"系列{i + 1}": [round(3.7 * (j + 1) * (i + 2) % 41, 2) for j in range(8)] for i in range(series)}
    a = [x for x in A.of("a.pptx", _chart_deck(getattr(XL_CHART_TYPE, kind), cats, data)) if x["kind"] == "chart"]
    assert len(a) == 1 and "FP16" in a[0]["near"][0]
    r = engine.render({"kind": "deck", "meta": {"title": "x", "lang": "zh"}, "style": {"pack": "hw-report", "density": "dense"}, "slides": [X.slides(a)[0][0]]}, formats=("pptx",))
    assert r["report"]["fails"] == 0
    got = [v for x in Presentation(io.BytesIO(r["files"]["deck.pptx"])).slides[0].shapes if getattr(x, "has_chart", False) and x.has_chart for q in x.chart.plots for s in q.series for v in s.values]
    assert sorted(got) == sorted(v for x in data.values() for v in x)


def test_a_graph_picture_is_shown_and_not_read():
    from PIL import Image, ImageDraw
    from deck_engine.studio.cases import assets as A, exhibits as X
    im = Image.new("RGB", (900, 500), "white")
    ImageDraw.Draw(im).line([(60 + i * 40, 400 - i * 37 % 300) for i in range(20)], fill=(200, 0, 0), width=5)
    b = io.BytesIO()
    im.save(b, "PNG")
    a = A.of("温度.png", b.getvalue())[0]
    sl = X.slides([a])[0][0]
    assert a["kind"] == "figure" and "chart" not in a and sl["blocks"][0]["type"] == "image" and sl["blocks"][0]["fit"] == "contain"


def test_a_drawing_moves_with_its_cables():
    from pptx import Presentation
    from deck_engine.studio.cases import assets as A, deck
    blob = _pptx_of(_topology)
    a = A.of("组网.pptx", blob, "design")
    assert [x["kind"] for x in a] == ["drawing"]
    from deck_engine.studio.cases import exhibits as X
    X.draw_all(a, lambda n: blob)
    t = S.make(3)
    r = deck.make(K, agree.settle(K, read(t)), A.place(K, a), formats=("pptx",))
    i = next(i for i, on in r["shown"].items() if on[0] is a[0])
    x = Presentation(io.BytesIO(r["files"]["deck.pptx"])).slides[i]._element.xml
    assert x.count("<p:cxnSp>") == 4 and all(f"节点 {n}" in x for n in range(1, 5)) and "schemeClr" not in x[x.index('name="Drawing"'):x.index("</p:grpSp>")]


def test_the_person_decides_where_a_picture_goes(tmp_path):
    from pptx.enum.chart import XL_CHART_TYPE
    p = desk.new_project(tmp_path, "x", "dtrb")["id"]
    desk.add_file(tmp_path, p, "a.pptx", _chart_deck(XL_CHART_TYPE.LINE, ["1月", "2月", "3月"], {"功耗 (kW)": (1, 2, 3)}))
    v = desk.view(tmp_path, p)
    aid = v["pictures"][0]["id"]
    assert "升到" in v["pictures"][0]["say"]
    for page in ("power", "no"):
        desk.change(tmp_path, p, places={aid: page})
        assert desk.view(tmp_path, p)["pictures"][0]["page"] == page


def test_old_chart_figures_never_travel():
    import zipfile
    from pptx.enum.chart import XL_CHART_TYPE
    from deck_engine.studio.cases import assets as A
    a, b = S.make(12), S.make(45)
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches
    p = Presentation(io.BytesIO(team_deck(a)))
    for title, name in (("性能测试结果", "吞吐"), ("旧成本走势", "成本")):
        s = p.slides.add_slide(p.slides[1].slide_layout)
        s.shapes.title.text = title
        d = CategoryChartData()
        d.categories = ["OLD-A", "OLD-B"]
        d.add_series(name, (918273, 645342))
        s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), d)
    o = io.BytesIO()
    p.save(o)
    r = teach.learn([("a.pptx", o.getvalue())], [P.digest(K, n, x) for n, x in files_of(a).items()], K, {"zh": "云服务上线评审"})
    new = A.of("n.pptx", _chart_deck(XL_CHART_TYPE.COLUMN_CLUSTERED, ["新一", "新二", "新三"], {"吞吐": (11, 22, 33)}))
    page = next(str(x["n"]) for x in r["kind"]["template"]["pages"] if "性能" in x["zh"])
    out = teach.refill(r["kind"], o.getvalue(), r["old"], agree.settle(r["kind"], [P.digest(r["kind"], n, f) for n, f in files_of(b).items()]), {page: new})
    q = Presentation(io.BytesIO(out["pptx"]))
    ch = [list(x.chart.plots[0].series[0].values) for s in q.slides for x in s.shapes if getattr(x, "has_chart", False) and x.has_chart]
    assert ch == [[11, 22, 33]] and any("待填" in x.text_frame.text for s in q.slides for x in s.shapes if x.has_text_frame)

    def dig(blob, at=""):
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for n in z.namelist():
                t = z.read(n)
                yield from dig(t, n) if n.endswith(".xlsx") else [(at + n, t)]
    assert not [n for n, t in dig(out["pptx"]) if b"OLD-" in t or b"918273" in t or b"645342" in t]


def test_a_scan_is_read_and_marked():
    pytest.importorskip("rapidocr")
    from PIL import Image, ImageDraw, ImageFont
    f = next((x for x in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "C:/Windows/Fonts/msyh.ttc", *map(str, Path("/usr/share/fonts").rglob("*CJK*.[ot]t[cf]"))) if Path(x).is_file()), None)
    if not f:
        pytest.skip("no Chinese font to draw the page with")
    im = Image.new("RGB", (1500, 1300), "white")
    d = ImageDraw.Draw(im)
    for i, t in enumerate(["现场勘测记录（虚构）", "机房名称：海岸测试机房", "单柜供电上限：15 kW", "承重上限：1500 kg/m2", "送货电梯可用", "走线架可用", "空调正常运行"]):
        d.text((120, 100 + i * 150), t, fill="black", font=ImageFont.truetype(f, 54))
    b = io.BytesIO()
    im.save(b, "PDF", resolution=150)
    g = P.digest(K, "勘测.pdf", b.getvalue())
    assert g["note"] == "ocr" and g["fields"]["rack_limit"][0]["value"] == 15 and P.SCAN in g["fields"]["rack_limit"][0]["loc"]
