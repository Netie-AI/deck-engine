"""Project decks: papers to facts, facts to a deck, a team's own deck learned and refilled, and what travels between computers. Invented data only."""
import io
import json
import random
import re
import zipfile

import pytest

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
    exe = tmp_path / "NetieDeck.exe"
    exe.write_bytes(b"MZ" + bytes(1_100_000))
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, str(root / "packaging/make_kit.py"), "--exe", str(exe), "-o", str(tmp_path / "kit.zip")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    with zipfile.ZipFile(tmp_path / "kit.zip") as z:
        names = z.namelist()
        assert "NetieDeck/使用说明.txt" in names and sum("示例资料" in n for n in names) >= 10
        pack = next(n for n in names if "cases-pack" in n)
        (tmp_path / "next").mkdir()
        (tmp_path / "next" / Path(pack).name).write_bytes(z.read(pack))
    said = []
    share.install_once(tmp_path / "st", tmp_path / "next", said.append)
    share.install_once(tmp_path / "st", tmp_path / "next", said.append)
    assert len(said) == 1           # taken once, not on every start
