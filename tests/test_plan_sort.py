"""A plan pack holds these for any answer of the model. Two stand-ins (one tidy, one clumsy) on three invented plans with three layouts."""
from __future__ import annotations

import io
import re

import openpyxl
import plan_live7_fixture as C
import plan_live_fixture as B
import plan_pack_fixture as A
import pytest
from plan_writer import LONG, Clumsy, Tidy
from pptx import Presentation

from deck_engine.studio import ask_schema, deck_like, plan_book, plan_pages, plan_sort, plan_stage
from deck_engine.studio import plan_pack as P
from deck_engine.studio import require as RQ

PLANS = {"a": (A.plan_docx, A.template_pptx, "整理这份计划，两页，再给一个 Excel。客户和项目的名字要保留"), "b": (B.plan_docx, B.template_pptx, B.REQUEST), "c": (C.plan_docx, C.template_pptx, C.REQUEST)}
WRITERS = {"tidy": Tidy, "clumsy": Clumsy, "stubborn": lambda: Clumsy(True)}
_done: dict = {}


@pytest.fixture(autouse=True, scope="module")
def no_pictures():
    """The pictures of the pages cost a minute each and no property here looks at them."""
    was, P.raster_pptx = P.raster_pptx, lambda blob: []
    yield
    P.raster_pptx = was


def made(plan: str, who: str):
    if (plan, who) not in _done:
        doc, tpl, req = PLANS[plan]
        w = WRITERS[who]()
        _done[plan, who] = (w, P.run(doc(), tpl(), req, w, "zh"))
    return _done[plan, who]


every = pytest.mark.parametrize(("plan", "who"), [(p, w) for p in PLANS for w in WRITERS])


def flat(t: str) -> str:
    return re.sub(r"\s|\*\*", "", str(t))


def words(pptx: bytes) -> str:
    return flat("\n".join(deck_like._words(pptx)))


def boxes(pptx: bytes) -> list[tuple[str, float | None]]:
    return [(x.text_frame.text, next((r.font.size.pt for p in x.text_frame.paragraphs for r in p.runs if r.font.size), None))
            for s in Presentation(io.BytesIO(pptx)).slides for x, _ in deck_like._all(s.shapes) if x.has_text_frame]


def said(answer) -> list[str]:
    rows = [answer["name"], *answer["lines"]] if isinstance(answer, dict) else [t for q in answer for t in ([q["text"]] if "text" in q else [c for c in q.get("c") or [] if c])]
    return [ln for t in rows for ln in str(t).split("\n")]


@every
def test_what_the_model_wrote_and_what_passed_stands_on_the_page_unchanged(plan, who):
    w, got = made(plan, who)
    page, checked = words(got["pptx"]), 0
    for box, answer in w.last.items():
        for t in said(answer):
            if t == LONG:                                   # what did not fit is named, see below
                continue
            assert flat(t) in page, (box, t)
            checked += 1
    assert checked > 10


@every
def test_every_row_of_the_plan_is_in_the_book_or_named(plan, who):
    _, got = made(plan, who)
    lines = plan_sort.lines_of(PLANS[plan][0]())
    used = {i for t in got["plan"]["things"] for s in t["steps"] for i in s["src"]} | {i for g in got["plan"]["gaps"] for i in g["src"]}
    told = " ".join(got["report"]["open"] + got["report"]["skipped"])
    for i, x in lines.items():
        assert not x["row"] or i in used or x["text"][:40] in told, x["text"]
    assert plan_book.check(got["xlsx"], got["plan"]) == []
    assert got["report"]["items"] == sum(len(t["steps"]) for t in got["plan"]["things"])


@every
def test_every_thing_is_on_a_page_or_named_as_left_out(plan, who):
    _, got = made(plan, who)
    page, told = words(got["pptx"]), " ".join(got["report"]["skipped"])
    for t in got["plan"]["things"]:
        assert flat(t["name"]) in page or t["name"] in told, t["name"]


@every
def test_no_code_stands_on_a_page_and_no_visible_code_in_the_book(plan, who):
    _, got = made(plan, who)
    assert not re.search(r"(?<![A-Za-z0-9])[PHL]\d{1,3}(?!\d)", "\n".join(deck_like._words(got["pptx"])))
    wb = openpyxl.load_workbook(io.BytesIO(got["xlsx"]))
    assert not [c.value for ws in wb for row in ws.iter_rows() for c in row if re.fullmatch(r"[PHL]\d{1,3}", str(c.value or ""))]


@every
def test_no_question_is_asked_twice_and_they_are_few(plan, who):
    w, _ = made(plan, who)
    asked = [q for _, q in w.asked]
    assert len(set(asked)) == len(asked)
    assert len(asked) <= {"tidy": 9, "clumsy": 10, "stubborn": 12}[who]


def test_a_box_that_came_back_no_better_is_not_asked_again_while_another_page_goes_on():
    class Both(Clumsy):
        def page(self, prompt):
            got = super().page(prompt)
            for q in [q for v in got["slots"].values() for q in v if q.get("c")] if "Return ONLY" not in prompt else []:
                q["c"] = [c and "\n".join("跟进" if "账号开通" in ln else ln for ln in c.split("\n")) for c in q["c"]]
            return got
    w = Both(True)
    got = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    again = [q.split("Return ONLY")[1] for _, q in w.asked if "Return ONLY" in q]
    assert sum(f"\n{w.long}\n" in q for q in again) == 1 and got["report"]["off_pages"] == []


@pytest.mark.parametrize("plan", PLANS)
def test_a_box_that_is_too_long_never_changes_another_box_and_never_spills(plan):
    w, bad = made(plan, "stubborn")
    _, good = made(plan, "clumsy")
    a, b = boxes(bad["pptx"]), boxes(good["pptx"])
    other = [(x, y) for x, y in zip(a, b, strict=True) if LONG not in x[0]]
    assert len(other) == len(a) - 1 and all(x == y for x, y in other)
    assert good["report"]["ok"] and good["report"]["cut"] == []
    assert plan_pages.spills(bad["pptx"], {f["at"]: f["by"] for f in plan_pages.spills(PLANS[plan][1]())}) == []      # the file handed over has no words outside a box
    left = sum(x[0].count(LONG) for x in a)
    assert 0 < left < 9 and len(bad["report"]["cut"]) >= 9 - left      # whole lines came off, each one is told, none is cut inside
    small = min(z for t, z in boxes(PLANS[plan][1]()) if z)
    assert all(z is None or z >= small for _, z in a)
    assert any("does not fit" in q or "Words that do not fit" in q for need, q in w.asked if need == "calls")


def test_an_answer_that_is_worse_than_the_one_before_is_not_taken():
    class Worse(Tidy):
        def box(self, key, answer, prompt):
            if "Return ONLY" in prompt and "+" in key:
                return {**answer, "lines": ["第二次写得又长又乱" * 6] * 9}
            return super().box(key, answer, prompt)
    w = Worse()
    got = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    assert any("Return ONLY" in q for _, q in w.asked)
    assert "又长又乱" not in words(got["pptx"]) and got["report"]["ok"]


def merged_sample() -> bytes:
    """The sample with groups over two rows, as finished decks have them."""
    prs = Presentation(io.BytesIO(A.template_pptx()))
    t = next(x.table for x in prs.slides[1].shapes if x.has_table)
    for r in range(1, len(t.rows) - 1, 2):
        t.cell(r, 0).merge(t.cell(r + 1, 0))
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


@pytest.mark.parametrize("who", ["tidy", "clumsy"])
def test_nothing_is_written_into_a_covered_cell_and_spans_add_up(who):
    class Shuffled(WRITERS[who]):                           # leaves a row of a group out, so the groups are not those of the sample
        def page(self, prompt):
            got = super().page(prompt)
            for v in got["slots"].values():
                if any("c" in q for q in v):
                    del v[2]
            return got
    got = P.run(A.plan_docx(), merged_sample(), PLANS["a"][2], Shuffled(), "zh")
    for s in Presentation(io.BytesIO(got["pptx"])).slides:
        for x in s.shapes:
            for c in range(len(x.table.columns)) if x.has_table else []:
                cells, left = [r.cells[c] for r in x.table.rows], 0
                for cell in cells:
                    tc = cell._tc
                    assert bool(tc.vMerge) == (left > 0)
                    assert not (left and cell.text.strip())
                    left = left - 1 if left else tc.rowSpan - 1
                assert left == 0


def test_question_reader_and_workbook_use_one_field_list():
    w, got = made("a", "tidy")
    asked = [q for need, q in w.asked if need == "sort"]
    assert asked and all(ask_schema.prompt_of("sort") in q for q in asked)
    want = ask_schema.SCHEMAS["sort"]["example"]
    assert set(got["plan"]) == {*want, "items", "where"} and set(got["plan"]["things"][0]["steps"][0]) == set(want["things"][0]["steps"][0]) == set(plan_sort.STEP)


# ---- the request decides, not the code

@pytest.mark.parametrize(("ask", "ban"), [("只留重点，不要散。客户和项目的名字要保留", False), ("不要去掉客户的名字", False), ("不要出现人名", True), ("不写姓名", True), ("no names please", True)])
def test_keep_the_names_is_not_read_as_no_names(ask, ban):
    assert RQ.parse(ask)["no_names"] is ban


def test_every_step_is_not_a_number_of_steps():
    assert RQ.parse("看清楚每一步的行动")["n_steps"] is None and RQ.parse("分三步")["n_steps"] == 3


@pytest.mark.parametrize(("known", "days"), [("", True), ("- 日期用季度写", False)])
def test_quarters_only_when_the_request_or_the_memory_wants_them(known, days):
    got = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], Tidy(), "zh", known=known)
    assert bool(RQ.DATE.search("\n".join(deck_like._words(got["pptx"])))) is days


def test_the_steps_the_request_names_stand_on_a_page_or_are_named_as_a_fault():
    class Forgets(Tidy):
        heeds = True

        def page(self, prompt):
            self.told = "names the steps" in prompt
            return super().page(prompt)

        def label(self, kind, mine):
            return super().label(kind, mine) if self.told and self.heeds else mine[0][1]

        def layout(self, system, prompt):                   # a model without a layout: the pages keep the parts of the sample
            return {}

    class Deaf(Forgets):
        heeds = False
    good, bad = (P.run(B.plan_docx(), B.template_pptx(), B.REQUEST, w(), "zh") for w in (Forgets, Deaf))
    assert all(flat(s) in words(good["pptx"]) for s in B.STEPS) and good["report"]["ok"]
    assert not bad["report"]["ok"] and "没有写" in " ".join(bad["report"]["fails"])


# ---- dates, states and figures are proved, never put right by the code

LINES = {"L1": {"text": "# 已经做的", "head": "已经做的", "row": False}, "L2": {"text": "| 时间: 10-21 | 做了什么: 上岗考试 | 状态: 已通过", "head": "", "row": True},
         "L3": {"text": "| 课程: 甲、乙、丙、丁 | 截止: 2027-02 | 状态: 计划中", "head": "", "row": True}}
SPAN = plan_sort.span_of({"a": {"text": "2026-10 至 2027-04-20"}})


@pytest.mark.parametrize(("step", "why"), [
    ({"what": "上岗考试", "due": "10-21", "date": "2026-10-21", "status": "done", "src": ["L2"]}, ""),
    ({"what": "上岗考试", "due": "10-21", "date": "2027-10-21", "status": "done", "src": ["L2"]}, "outside the plan"),
    ({"what": "上岗考试", "due": "10-21", "date": "2026-10-22", "status": "done", "src": ["L2"]}, "does not stand"),
    ({"what": "上岗考试", "due": "10-21", "date": "2026-10-21", "status": "todo", "src": ["L2"]}, "say it is done"),
    ({"what": "4 门课学完", "due": "2027-02", "date": "2027-02-28", "status": "todo", "src": ["L3"]}, ""),
    ({"what": "9 门课学完", "due": "2027-02", "date": "2027-02-28", "status": "todo", "src": ["L3"]}, "9 does not stand"),
    ({"what": "4 门课学完", "due": "2027-02", "date": "2027-02-28", "status": "done", "src": ["L3"]}, "still open"),
    ({"what": "课学完", "due": "", "date": "", "status": "todo", "src": []}, "names no line")])
def test_a_step_is_measured_against_its_lines(step, why):
    was = dict(step)
    got = "; ".join(plan_sort.step_faults(step, LINES, SPAN))
    assert (why in got) if why else not got
    assert step == was


def test_wrong_year_and_wrong_figure_are_asked_again_and_come_back_right():
    w, got = made("a", "clumsy")
    again = [q for need, q in w.asked if need == "sort"][1]
    assert "outside the plan" in again and "977" in again and "used nowhere" in again
    days = [s["date"] for t in got["plan"]["things"] for s in t["steps"] if s["date"]]
    assert days and all(d.startswith("2026-") for d in days) and "977" not in str(got["plan"]) and got["report"]["open"] == []


def test_a_date_that_stays_wrong_is_asked_once_more_then_left_out_and_named():
    class Stuck(Tidy):
        def spoil(self, got, again):
            for t in got["things"]:
                for x in t["steps"] if t["name"] == "独立巡检" else []:
                    x["date"] = "2031-04-10" if x["date"] else ""
            return got
    w = Stuck()
    got = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    assert sum(need == "sort" for need, _ in w.asked) == 2                      # the same question gets the same answer
    assert "2031" not in RQ.xlsx_text(got["xlsx"]) and any("独立巡检" in t and "2031" in t for t in got["report"]["open"])


# ---- what stays out is said, what fails is said, nothing is made up

def test_the_writer_is_asked_once_where_a_missing_thing_belongs_and_the_answer_is_told():
    class Keeps(Tidy):
        def page(self, prompt):
            got = super().page(prompt)
            for v in got["slots"].values():
                for q in v:
                    q["c"] = [c and "\n".join("跟进" if "账号开通" in ln else ln for ln in c.split("\n")) for c in q["c"]] if q.get("c") else q.get("c")
            return {**got, "left_out": [{"name": "账号开通", "why": "早就做完了"}]} if "stand on neither page" in prompt else got
    w = Keeps()
    got = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    assert sum("stand on neither page: 账号开通" in q for _, q in w.asked) == 1
    assert got["report"]["off_pages"] == ["账号开通"] and got["report"]["skipped"] == ["账号开通（只在 Excel 里：早就做完了）"]


def test_a_silent_model_is_a_failed_run_never_the_rules_words():
    writes_no_page = lambda s, p, need: Tidy()(s, p, need) if need in ("sort", "layout") else "sorry"      # noqa: E731
    for ask in (writes_no_page, lambda *a, **k: {}, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no answer"))):
        with pytest.raises(P.PlanPackError):
            P.run(A.plan_docx(), A.template_pptx(), "整理", ask=ask)


def test_a_head_in_new_words_is_not_a_lost_row():
    s = deck_like.Sample(A.template_pptx())
    page = s.pages[1]
    x = next(q for q in page["slots"] if q.kind == "table")
    n = len(x.was[0]["c"])
    rows = [{"like": 0, "c": [f"新列{k}" for k in "甲乙丙丁戊己"[:n]], "src": ["H1"]}, {"like": 1, "c": ["巡检"] * n, "src": ["H1"]}]
    pr = deck_like.Proof([{"id": "H1", "type": "plan", "text": "巡检", "when": "", "src": []}], {}, "zh")
    _, fix = deck_like.prove(s, page, {"slots": {x.id: rows}}, pr, {}, False)
    assert not [f for f in fix if "dropped rows" in f]


def test_every_line_of_a_cell_has_the_look_of_the_first():
    _, got = made("b", "tidy")
    seen = 0
    for s in Presentation(io.BytesIO(got["pptx"])).slides:
        for c in [c for x in s.shapes if x.has_table for r in x.table.rows for c in r.cells if len(c.text_frame.paragraphs) > 1]:
            looks = {(r.font.name, r.font.size, r.font.bold) for p in c.text_frame.paragraphs for r in p.runs}
            assert len(looks) == 1
            seen += 1
    assert seen


def test_the_formulas_of_the_book_follow_the_name():
    _, got = made("a", "tidy")
    wb = openpyxl.load_workbook(io.BytesIO(got["xlsx"]))
    a, t = wb.worksheets
    assert t.column_dimensions["K"].hidden and any(str(m).startswith("B") for m in t.merged_cells.ranges)
    assert "$B5" in a["E5"].value and "跟踪" in a["E5"].value and a["B5"].hyperlink.location.startswith("'跟踪'!B")


# ---- the page is measured as a person sees it

def changed(edit) -> bytes:
    prs = Presentation(io.BytesIO(A.template_pptx()))
    edit(prs)
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


def test_cards_side_by_side_have_the_same_room_and_a_title_with_a_placeholder_has_its_box():
    s = deck_like.Sample(A.template_pptx())
    a, b = s.pages[0]["map"]["cards"][:2]
    at = s.slots[b[1]].at

    def edit(prs):
        x = [q for q, _ in deck_like._all(prs.slides[0].shapes)][at]
        x.text_frame.paragraphs[0].runs[0].text = "短句"      # the sample said little here; the box is as tall as the others
        for p in x.text_frame.paragraphs[1:]:
            p._p.getparent().remove(p._p)
        prs.slides[1].shapes[0].text_frame.paragraphs[0].runs[0].text = "xx专项："
    s = deck_like.Sample(changed(edit))
    a, b = s.pages[0]["map"]["cards"][:2]
    assert abs(s.slots[a[1]].room - s.slots[b[1]].room) < s.slots[b[1]].room * .1
    assert s.slots[s.pages[1]["title"]].cap > 20


def test_what_the_sample_does_itself_is_no_fault_of_the_new_page():
    from deck_engine.studio import same_fidelity as F
    page = lambda y: {"size": [100, 100], "texts": [{"text": "甲", "box": [0, 0, 50, 10], "size": 10}, {"text": "乙", "box": [0, y, 50, y + 10], "size": 10}]}      # noqa: E731
    over, clean = page(1), page(40)
    assert "overlap" not in F.layout_faults(over, over) and "overlap" in F.layout_faults(clean, over)


def test_a_person_name_the_request_bans_is_asked_again_and_never_cut_by_the_code():
    class Names(Tidy):
        def sort(self, system, prompt):
            got = super().sort(system, prompt)
            if "wants no names" not in prompt and "is a person's name" not in prompt:
                got["title"] = f"{C.PERSON}的计划"
                got["things"][0]["steps"][0]["what"] += f"，{C.PERSON}负责"
            return got
    w = Names()
    got = P.run(C.plan_docx(), C.template_pptx(), C.REQUEST, w, "zh")
    assert got["plan"]["title"] and C.PERSON not in got["plan"]["title"] and C.PERSON not in words(got["pptx"]) + RQ.xlsx_text(got["xlsx"])


def test_what_a_run_says_to_the_person():
    from deck_engine.studio.work.desk import _done
    run = {"ext": "pptx", "seconds": 90, "previews": 2, "request": "两页，再给一个 Excel", "report": {"ok": True, "kind": "plan-pack", "things": 9, "formats": ["pptx", "xlsx"], "off_pages": ["账号开通"]}}
    assert "做好了" in _done(run) and "没上胶片的 1 件：账号开通" in _done(run)
    bad = {**run, "report": {**run["report"], "ok": False, "fails": ["第 2 页「表格」：表格太高"]}}
    assert "做好了" not in _done(bad) and "表格太高" in _done(bad)


# ---- what stands where is decided before a word is written

def lanes_sample(counts=(3, 5, 3)) -> bytes:
    """An invented page with lanes of cards, two boxes below each lane, labels on the left, and a second page with a table."""
    from pptx.util import Pt
    prs = Presentation(io.BytesIO(A.template_pptx()))
    sl = prs.slides[0]
    for x in list(sl.shapes):
        x._element.getparent().remove(x._element)

    def box(x, y, w, h, text, z=11):
        q = sl.shapes.add_shape(1, Pt(x), Pt(y), Pt(w), Pt(h))
        q.text_frame.text = text
        q.text_frame.word_wrap = True
        for p in q.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(z)
        return q
    box(30, 10, 700, 34, "花店夏季全景", 24)
    unit = (900 - 8 * (len(counts) - 1)) / sum(counts)
    left = 50.0
    for i, (y, h, t) in enumerate(((60, 200, "花材"), (264, 60, "人手"), (328, 60, "手艺"))):
        box(4, y, 40, h, t)
    for k, n in enumerate(counts):
        w = unit * n
        box(left, 60, w, 200, f"第{k + 1}种花的安排").text_frame.vertical_anchor = 1
        for c in range(n):
            cw = (w - 12) / n
            box(left + 6 + c * cw, 90, cw - 4, 160, f"花{k}{c}").text_frame.vertical_anchor = 1
            box(left + 8 + c * cw, 120, cw - 8, 110, "三月进货\n四月上架", 9)
        box(left, 264, w, 60, "店员两人一起")
        box(left, 328, w, 60, "会包花会配色")
        left += w + 8
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


@pytest.mark.parametrize("counts", [[2, 4, 4, 2], [3, 3], [5, 5], [1, 2, 3, 2]])
def test_a_page_takes_as_many_lanes_and_cards_as_the_matter_has(counts):
    from deck_engine.studio import same_hand
    d = same_hand.Hand(lanes_sample())
    assert [len(q["cards"]) for q in d.lanes(1)] == [3, 5, 3]
    x0, x1 = min(q["x"] for q in d.lanes(1)), max(q["x"] + q["w"] for q in d.lanes(1))
    same_hand.relane(d, 1, counts)
    lanes = d.lanes(1)
    assert [len(q["cards"]) for q in lanes] == counts and all(len(q["under"]) == 2 for q in lanes)
    assert abs(min(q["x"] for q in lanes) - x0) < 1 and abs(max(q["x"] + q["w"] for q in lanes) - x1) < 1
    wide = {round(c["name"].rect[2]) for q in lanes for c in q["cards"]}
    assert max(wide) - min(wide) <= 1                       # every card as wide as the others
    ids = [e.get("id") for e in d.s.prs.slides[0]._element.iter("{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr")]
    assert len(ids) == len(set(ids))


def test_a_box_that_begins_below_a_lane_by_chance_is_no_row_of_it():
    from pptx.util import Pt

    from deck_engine.studio import same_hand
    prs = Presentation(io.BytesIO(lanes_sample((5, 3, 4, 1))))
    last = same_hand.Hand(lanes_sample((5, 3, 4, 1))).lanes(1)[-1]
    q = prs.slides[0].shapes.add_shape(1, Pt(last["x"]), Pt(440), Pt(last["w"]), Pt(60))
    q.text_frame.text = "别的事"
    b = io.BytesIO()
    prs.save(b)
    assert [len(q["under"]) for q in same_hand.Hand(b.getvalue()).lanes(1)] == [2, 2, 2, 2]


def test_the_layout_is_kept_and_a_layout_that_does_not_hold_is_not_used():
    class Lays(Tidy):
        def layout(self, system, prompt):
            got = super().layout(system, prompt)
            n = sum(need == "layout" for need, _ in self.asked)
            if n == 1:
                got["lanes"][0]["things"].append("没有这件事")
            return got
    w = Lays()
    got = P.run(A.plan_docx(), lanes_sample(), PLANS["a"][2], w, "zh")
    assert sum(need == "layout" for need, _ in w.asked) == 2 and "没有这件事 is no name of the list" in [q for need, q in w.asked if need == "layout"][1]
    from deck_engine.studio import same_hand
    lanes = same_hand.Hand(got["pptx"]).lanes(1)
    assert [len(q["cards"]) for q in lanes] == [n for _, n in got["report"]["lanes"]] != [3, 5, 3]
    first = [q for need, q in w.asked if need == "slots"][0]
    assert "What stands where is decided" in first and "answer for their own lane" in first


@pytest.mark.parametrize(("change", "why"), [
    (lambda y: y["lanes"][0]["things"].append(y["lanes"][1]["things"][0]), "stands there twice"), (lambda y: y["lanes"][0].update(things=[]), "2 to 5 lanes"), (lambda y: y["rows"].pop(), "the page has 3"),
    (lambda y: y["table"].clear() or y["lanes"][0]["things"].pop(), "on neither page"), (lambda y: y["main"].append("不存在"), "no name of the list")])
def test_a_layout_is_measured_against_the_plan_and_the_page(change, why):
    shape = plan_pages.shape_of(lanes_sample())
    things = [{"name": n, "steps": [{"status": "todo"}]} for n in "甲乙丙丁戊己"]
    y = {"lanes": [{"name": "一", "things": ["甲", "乙", "丙"]}, {"name": "二", "things": ["丁", "戊", "己"]}], "rows": [{"label": "做", "says": "?"}] * 3, "boxes": [], "main": ["甲"], "columns": [],
         "table": [{"group": "组", "rows": [{"kind": "类", "things": ["甲", "乙"]}]}]}
    assert plan_pages.layout_faults(y, shape, things) == []
    assert "a word of the sample" in "; ".join(plan_pages.layout_faults(y, shape, things, [lambda t: "a word of the sample" if t == "二" else ""]))
    change(y)
    assert why in "; ".join(plan_pages.layout_faults(y, shape, things))


def test_the_main_things_keep_the_colour_and_the_others_do_not():
    got = P.run(A.plan_docx(), lanes_sample(), PLANS["a"][2], Tidy(), "zh")
    from deck_engine.studio import same_hand
    assert got["report"]["main"]
    cards = [c for q in same_hand.Hand(got["pptx"]).lanes(1) for c in q["cards"]]
    assert {"".join(c["name"].was) for c in cards} >= set(got["report"]["main"])
    blob = plan_pages.stand_out(_coloured(lanes_sample()), ["花00"])
    fill = {"".join(c["name"].was): [e.get("val") for e in c["name"].shape._element.iter(deck_like.A + "srgbClr")] for q in same_hand.Hand(blob).lanes(1) for c in q["cards"]}
    assert "0070C0" in fill["花00"] and all("0070C0" not in v for k, v in fill.items() if k != "花00")


def _coloured(blob: bytes) -> bytes:
    from pptx.dml.color import RGBColor
    prs = Presentation(io.BytesIO(blob))
    for x in prs.slides[0].shapes:
        for r in x.text_frame.paragraphs[0].runs if x.has_text_frame and re.fullmatch(r"花\d\d", x.text_frame.text) else []:
            r.font.color.rgb = RGBColor(0, 0x70, 0xC0)
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


# ---- the editor

def editor(*answers):
    class Edits(Tidy):
        def edit(self, prompt):
            n = sum(need == "calls" for need, _ in self.asked) - 1
            return answers[n] if n < len(answers) else {"calls": [], "open": [], "done": True}
    w = Edits()
    return w, P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")


def test_the_editor_reads_the_finished_pages_and_changes_one_box():
    plain = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], Tidy(), "zh")
    w, got = editor({"calls": [{"tool": "line", "args": {"page": 1, "in": "安全考试", "do": "add", "text": "考完当天告诉导师"}}], "open": ["第 2 页：没有写谁来验收"], "done": False})
    asked = [q for need, q in w.asked if need == "calls"]
    assert "安全考试" in asked[0] and "PAGE 2" in asked[0] and len(asked) == 2 and "done, " in asked[1]
    a, b = boxes(plain["pptx"]), boxes(got["pptx"])
    assert sum(x != y for x, y in zip(a, b, strict=True)) == 1 and "考完当天告诉导师" in words(got["pptx"])


@pytest.mark.parametrize(("call", "why"), [
    ({"tool": "card", "args": {"page": 1, "do": "set", "name": "现场安全课", "new_name": "上课"}}, None), ({"tool": "line", "args": {"page": 1, "in": "安全考试", "do": "add", "text": "按 P18 走"}}, "code"),
    ({"tool": "line", "args": {"page": 1, "in": "安全考试", "do": "add", "text": "成绩 987 分"}}, "987"), ({"tool": "page", "args": {"page": 1, "do": "drop"}}, "no tool page")])
def test_the_editor_cannot_take_a_name_invent_a_figure_or_drop_a_page(call, why):
    w, got = editor({"calls": [call], "open": [], "done": True})
    past = [q for need, q in w.asked if need == "calls"][-1]
    assert "NOT done" in past and (why is None or why in past)
    assert all(flat(t["name"]) in words(got["pptx"]) or t["name"] in " ".join(got["report"]["skipped"]) for t in got["plan"]["things"])
    assert "987" not in words(got["pptx"]) and got["report"]["edited"] == []


def test_what_the_editor_could_not_solve_is_told_and_it_stops_when_it_repeats_itself():
    w, got = editor(*[{"calls": [{"tool": "words", "args": {"page": 1, "old": "不在页面上的字", "new": "字"}}], "open": ["第 1 页：看不出先看哪件"], "done": False}] * 9)
    assert sum(need == "calls" for need, _ in w.asked) == 2 and "第 1 页：看不出先看哪件" in got["report"]["open"]


@pytest.mark.parametrize(("likes", "back"), [("old", True), ("new", False), ("first", True)])
def test_a_page_whose_list_does_not_hold_goes_back_when_a_reader_prefers_what_it_was(likes, back):
    add = {"tool": "line", "args": {"page": 1, "in": "安全考试", "do": "add", "text": "考完当天告诉导师"}}

    class Edits(Tidy):
        def edit(self, prompt):
            return {"calls": [] if "done, " in prompt else [add], "open": [{"page": 1, "what": "看不出先看哪件"}], "done": False}

        def which(self, prompt):
            new = "A" if "考完当天告诉导师" in prompt.split("Version A")[1].split("Version B")[0] else "B"
            return {"better": {"new": new, "old": "AB".replace(new, ""), "first": "A"}[likes]}
    w = Edits()
    got = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    plain = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], Tidy(), "zh")
    assert sum(need == "which" for need, _ in w.asked) == 2 and ("考完当天告诉导师" not in words(got["pptx"])) == back
    assert (got["report"]["edited"] == []) == back and (words(got["pptx"]) == words(plain["pptx"])) == back
    assert any(("放回了改之前" if back else "看不出先看哪件") in q for q in got["report"]["open"])


def edits(rounds, names, likes_old=True):
    """The editor alone on the invented page with lanes, with answers round by round."""
    turn = iter(rounds)

    def ask(system, prompt, need):
        if need == "calls":
            return next(turn, {"calls": [], "open": [{"page": 2, "what": "还没有"}], "done": False})
        old_first = "新的一行" not in prompt.split("Version A")[1].split("Version B")[0]
        return {"better": "A" if old_first == likes_old else "B"}
    return plan_pages.edit(lanes_sample(), names, [], [], "", "", ask, "zh", [])


TITLE = next(x.text_frame.text for x in Presentation(io.BytesIO(lanes_sample())).slides[1].shapes if x.has_text_frame and x.text_frame.text)
RENAME = {"tool": "card", "args": {"page": 1, "do": "set", "name": "花00", "new_name": "草"}}


def test_the_editor_cannot_take_the_last_place_of_a_name():
    got = edits([{"calls": [RENAME], "open": [], "done": True}], ["花00"])
    assert "花00" in words(got["pptx"]) and any("花00 would be gone" in q for q in got["tried"]) and got["steps"] == []


def test_a_page_does_not_go_back_when_a_name_would_be_lost_with_it():
    move = {"tool": "words", "args": {"page": 2, "old": TITLE, "new": "花00，新的一行"}}
    for calls, back in (([move, RENAME], []), ([move], [2])):
        got = edits([{"calls": calls, "open": [{"page": 2, "what": "看不出先看哪件"}], "done": False}], ["花00"])
        assert got["back"] == back and "花00" in words(got["pptx"])


def test_a_page_whose_list_holds_is_not_compared():
    w, _ = editor({"calls": [{"tool": "line", "args": {"page": 1, "in": "安全考试", "do": "add", "text": "考完当天告诉导师"}}], "open": [], "done": True})
    assert not any(need == "which" for need, _ in w.asked)


@pytest.mark.parametrize("step", [{"tool": "words", "args": {"page": 1, "old": "安全考试", "new": "**安全考试**"}}, {"tool": "line", "args": {"page": 1, "in": "安全考试", "do": "add", "text": "**先**考笔试"}}])
def test_stars_of_a_tool_never_reach_the_page(step):
    _, got = editor({"calls": [step], "open": [], "done": True})
    assert "**" not in "".join(t for t, _ in boxes(got["pptx"])) and got["report"]["edited"]


class Insists(Tidy):
    """Makes the same mistake however often it is asked."""
    def __init__(self, what):
        super().__init__()
        self.what, self.at = what, ""

    def box(self, key, answer, prompt):
        if self.what == "code" and "+" in key and self.at in ("", key):
            self.at, answer = key, {**answer, "lines": ["P07 " + answer["lines"][0], *answer["lines"][1:]]}
        return super().box(key, answer, prompt)

    def table(self, q, facts, kind):
        rows = super().table(q, facts, kind)
        return [{**r, "c": [*r["c"][:3], "", *r["c"][4:]]} if self.what == "hole" and "c" in r else r for r in rows]


@pytest.mark.parametrize(("what", "asked", "told"), [("code", "is a code", "编号"), ("hole", "is empty in", "空的")])
def test_a_mistake_that_stays_is_asked_about_and_then_named_never_handed_over_as_done(what, asked, told):
    w = Insists(what)
    got = P.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    assert any("Return ONLY" in q and asked in q for need, q in w.asked if need == "slots")
    assert not got["report"]["ok"] and any(told in f for f in got["report"]["fails"]), got["report"]["fails"]


# ---- told by time

STAGED = "整理这份计划，按阶段一二三，多加一页，再给一个 Excel"


@pytest.mark.parametrize(("ask", "pages", "want"), [("按阶段一二三排", None, (True, False)), ("再多加一页，按时间", None, (True, True)), ("做两页", None, (False, False)), ("two pages", 3, (True, True)), ("one more page by stage", None, (True, True))])
def test_when_it_is_told_by_time(ask, pages, want):
    assert plan_stage.ask_for(ask, pages) == want


def test_a_page_by_time_and_a_book_by_stages_hold_every_thing_and_every_step():
    w = Tidy()
    got = P.run(A.plan_docx(), A.template_pptx(), STAGED, w, "zh")
    prs = Presentation(io.BytesIO(got["pptx"]))
    assert len(prs.slides) == got["report"]["pages"] == 3 and got["report"]["stages"] == ["阶段一", "阶段二"]
    third = flat("\n".join(c.text for x in prs.slides[2].shapes if x.has_table for r in x.table.rows for c in r.cells))
    assert all(flat(t["name"]) in third for t in got["plan"]["things"])
    a, t = openpyxl.load_workbook(io.BytesIO(got["xlsx"])).worksheets
    n = len(got["plan"]["items"])
    rows = [(t.cell(r, 12).value, t.cell(r, 11).value, t.cell(r, 4).value) for r in range(4, 4 + n)]
    assert sorted(q[1:] for q in rows) == sorted((q["name"], q["what"]) for q in got["plan"]["items"]) and {q[0] for q in rows} == {"阶段一", "阶段二"}
    assert a["A4"].value == "阶段" and "阶段一" in a["A5"].value and '"阶段一"' in a["G5"].value
    assert [q[0] for q in rows] == sorted((q[0] for q in rows), key=["阶段一", "阶段二"].index)


@pytest.mark.parametrize(("change", "why"), [
    (lambda g: g["stages"][1].update({"from": "2026-03-20"}), "overlap"), (lambda g: g["stages"][1].update(to="2026-04-30"), "its day lies in none"), (lambda g: g["rows"].pop(), "nothing said for"),
    (lambda g: g["rows"][0].update(done="做 978 次"), "978 does not stand"), (lambda g: g["rows"].append({"stage": "阶段二", "thing": "入职手续", "does": "办", "done": "办完"}), "no step for")])
def test_stages_are_measured_and_asked_again(change, why):
    class Wrong(Tidy):
        def stages(self, system, prompt):
            got = super().stages(system, prompt)
            if "put right" not in prompt:
                change(got)
            return got
    w = Wrong()
    got = P.run(A.plan_docx(), A.template_pptx(), STAGED, w, "zh")
    asked = [q for need, q in w.asked if need == "stages"]
    assert len(asked) == 2 and why in asked[1].split("put right")[1]
    assert got["report"]["open"] == [] and got["report"]["stages"]


def test_a_stray_cell_on_the_page_by_time_is_asked_about_once_and_the_page_still_comes():
    things = [{"name": "河东项目", "group": "客户"}, {"name": "河西项目", "group": "客户"}, {"name": "安全课", "group": "学习"}]
    row = lambda *c: {"name": "客户", "cells": list(c)}      # noqa: E731
    last = {"name": "怎么量", "cells": ["安全课", "河东项目", "安全课"]}
    assert "安全课" in plan_stage.stray([row("河东项目：开工", "安全课：考过", "河西项目：验收"), last], things)
    assert not plan_stage.stray([row("河东项目：开工", "河东项目：继续跟，安全课：考过", "河西项目：验收"), last], things)
    assert not plan_stage.stray([row("河东项目：开工", "没有写名字", "河西项目：验收"), last], things)

    class Once(Tidy):
        def timepage(self, system, prompt):
            if "Your last answer" in prompt:
                raise RuntimeError("no answer")
            return super().timepage(system, prompt)
    was, plan_stage.stray = plan_stage.stray, lambda rows, things: "row 工作: one cell is of another kind"
    try:
        got = P.run(A.plan_docx(), A.template_pptx(), STAGED, w := Once(), "zh")
    finally:
        plan_stage.stray = was
    assert got["report"]["pages"] == 3 and sum(need == "timepage" for need, _ in w.asked) == 2


def by_time():
    """An invented plan of two things in two stages: the course goes on into the second, its open step without a date was put into the first."""
    import datetime as dt
    step = lambda what, date="", status="todo", proof="": {"what": what, "due": date, "date": date, "status": status, "proof": proof, "src": []}      # noqa: E731
    things = [{"name": "养花课", "group": "学习", "steps": [step("学完养花课的 40 门课"), step("浇水 6 门学完", "2027-02-10"), step("全部实验课通过", "2027-04-09"), step("每天记一页笔记")]},
              {"name": "河东花园", "group": "客户", "steps": [step("量好土地", "2026-12-20", "done"), step("种完 30 棵树", "2027-04-01")]}]
    day = dt.date.fromisoformat
    got = {"stages": [{"name": "阶段一", "about": "", "from": day("2026-12-01"), "to": day("2027-02-28")}, {"name": "阶段二", "about": "", "from": day("2027-03-01"), "to": day("2027-04-30")}],
           "along": {"name": "全程", "about": "", "things": []}, "undated": [{"thing": "养花课", "what": s, "stage": "阶段一"} for s in ("学完养花课的 40 门课", "每天记一页笔记")], "rows": []}
    return got, things


@pytest.mark.parametrize(("line", "stage", "wrong"), [
    ("养花课：40 门课全部学完", 0, True), ("养花课：全部实验课通过", 0, True), ("河东花园：30 棵树种完，完成", 0, True), ("河东花园：完成", 0, True), ("养花课：浇水 6 门学完", 0, False), ("养花课：40 门课继续学", 0, False),
    ("河东花园：土地量好，完成", 0, False), ("养花课：40 门课全部学完", 1, False), ("河东花园：种完 30 棵树，完成", 1, False), ("考试：全部通过", 0, False)])
def test_nothing_is_called_finished_in_a_stage_before_its_date(line, stage, wrong):
    got, things = by_time()
    rows = [{"name": "工作", "cells": [line, "河东花园：继续"] if not stage else ["河东花园：继续", line]}]
    late = plan_stage.lines_early(rows, got, things)
    assert bool(late) == wrong and all(q[:3] == (0, stage, line) for q in late)


def test_an_open_step_without_a_date_ends_with_its_thing_and_a_habit_ends_nowhere():
    got, things = by_time()
    assert [plan_stage.ends_in(s, things[0], got) for s in things[0]["steps"]] == ["阶段二", "阶段一", "阶段二", "阶段一"]
    assert any("belongs to 阶段二, not to 阶段一" in f for f in plan_stage.faults(got, things, {}))


def test_a_line_that_disagrees_with_its_date_leaves_and_its_thing_keeps_the_state_of_the_plan():
    got, things = by_time()
    rows = [{"name": "学", "cells": ["养花课：40 门课全部学完", "河东花园：继续"]}, {"name": "做", "cells": ["河东花园：土地量好\n养花课：全部实验课通过", "养花课：接着学"]}]
    new, off = plan_stage.without_early(rows, got, things, ["养花课", "河东花园"], "zh")
    assert [r["cells"] for r in new] == [["养花课：未开始", "河东花园：继续"], ["河东花园：土地量好", "养花课：接着学"]] and len(off) == 2


def test_a_writer_who_insists_on_too_early_is_asked_again_and_the_words_do_not_reach_the_file():
    class Early(Tidy):
        def timepage(self, system, prompt):
            got = super().timepage(system, prompt)
            got["rows"][0]["cells"][0] = "转正答辩：答辩完成\n" + got["rows"][0]["cells"][0]
            return got

        def stages(self, system, prompt):
            got = super().stages(system, prompt)
            next(r for r in got["rows"] if r["thing"] == "转正答辩").update(done="答辩完成")
            return got
    w = Early()
    got = P.run(A.plan_docx(), A.template_pptx(), STAGED, w, "zh")
    asked = [q for need, q in w.asked if need == "timepage"]
    assert len(asked) == 2 and "Say what is really reached in 阶段一" in asked[1]
    third = flat("\n".join(c.text for x in Presentation(io.BytesIO(got["pptx"])).slides[2].shapes if x.has_table for r in x.table.rows for c in r.cells))
    assert "答辩完成" not in third and "转正答辩" in third and any("答辩完成" in q for q in got["report"]["open"])


def test_when_the_part_by_stages_fails_the_two_pages_are_there_and_it_is_told():
    class Silent(Tidy):
        def stages(self, system, prompt):
            raise RuntimeError("the line is dead")
    got = P.run(A.plan_docx(), A.template_pptx(), STAGED, Silent(), "zh")
    assert got["report"]["pages"] == 2 and got["report"]["ok"] and any("按阶段的部分没有做完" in q for q in got["report"]["open"])


@pytest.mark.parametrize(("dies_at", "pages"), [("layout", 0), ("calls", 2)])
def test_when_nobody_answers_nobody_is_asked_again(dies_at, pages):
    from deck_engine.studio.provider import NobodyAnswers

    class Dies(Tidy):
        def __call__(self, system, prompt, need, images=None):
            if need == dies_at or any(n == dies_at for n, _ in self.asked):
                self.asked.append((dies_at, prompt))
                raise NobodyAnswers("every key was tried")
            return super().__call__(system, prompt, need, images)
    w = Dies()
    if pages:                                               # the two pages were written before: they are handed over and the rest is told
        got = P.run(A.plan_docx(), A.template_pptx(), STAGED, w, "zh")
        assert got["report"]["pages"] == pages and any("按阶段的部分没有做完" in q for q in got["report"]["open"])
    else:
        with pytest.raises(NobodyAnswers):
            P.run(A.plan_docx(), A.template_pptx(), STAGED, w, "zh")
    assert sum(n == dies_at for n, _ in w.asked) == 1


def test_at_most_two_things_carry_the_accent():
    from deck_engine.studio import same_hand
    blob = plan_pages.stand_out(_coloured(lanes_sample()), ["花10", "花00", "花01", "花02"])
    blue = {"".join(c["name"].was) for q in same_hand.Hand(blob).lanes(1) for c in q["cards"] if "0070C0" in [e.get("val") for e in c["name"].shape._element.iter(deck_like.A + "srgbClr")]}
    assert blue == {"花10", "花00"}


def test_long_names_leave_room_for_fewer_cards():
    assert plan_pages.shape_of(lanes_sample(), 9)["most"] < plan_pages.shape_of(lanes_sample(), 3)["most"]


def test_what_has_to_leave_a_card_is_not_its_last_line():
    prs = Presentation(io.BytesIO(lanes_sample()))
    card = next(x for x in prs.slides[0].shapes if x.has_text_frame and x.text_frame.text.startswith("三月进货"))
    size = card.text_frame.paragraphs[0].runs[0].font.size
    card.text_frame.text = "\n".join([*(f"第{k}种花上架" for k in range(12)), "四月十日前"])
    for p in card.text_frame.paragraphs:
        p.runs[0].font.size = size
    b = io.BytesIO()
    prs.save(b)
    blob, cut = plan_pages.trim(b.getvalue())
    left = next(x.text_frame.text for x in Presentation(io.BytesIO(blob)).slides[0].shapes if x.has_text_frame and x.text_frame.text.startswith("第0种"))
    assert cut and left.endswith("四月十日前") and not any("四月十日前" in q for q in cut)


def test_a_line_that_does_not_wrap_and_touches_both_sides_does_not_fit():
    def one(words):
        prs = Presentation(io.BytesIO(lanes_sample()))
        x = next(x for x in prs.slides[0].shapes if x.has_text_frame and x.text_frame.text == "会包花会配色")
        x.text_frame.paragraphs[0].runs[0].text, x.text_frame.word_wrap = words, False
        b = io.BytesIO()
        prs.save(b)
        return [f["why"] for f in plan_pages.spills(b.getvalue())]
    assert one("会包花") == [] and "one line of 24 characters" in one("会包花会配色" * 4)[0]


@pytest.mark.parametrize(("line", "want"), [("x: left out, not proved: 9 棵", "找不到依据"), ("no words for it", "no words for it")])
def test_open_points_are_told_in_the_words_of_the_person(line, want):
    assert want in P.told(line, "zh") and P.told(line, "en") == line


def test_a_line_full_to_the_last_character_counts_as_two():
    para = lambda t: [(t, 10.0)]      # noqa: E731
    assert plan_pages._tight(para("目标缩短 70%"), 63) > deck_like.height(para("目标缩短 70%"), 63) and plan_pages._tight(para("目标缩短"), 63) == deck_like.height(para("目标缩短"), 63)


# ---- before anything is written, and without a model

def test_questions_have_choices_and_are_three_at_most():
    papers = [("计划.docx", A.plan_docx())]
    assert P.questions(papers, "整理", Tidy()) == [{"q": "谁看这两页？", "options": ["主管", "人事"]}]
    many = lambda s, p, need: {"questions": [{"q": f"问题{k}", "options": ["甲", "乙"]} for k in range(7)]}      # noqa: E731
    assert len(P.questions(papers, "整理", many)) == 3
    assert P.questions([("a.docx", b"no plan")], "整理", Tidy()) == [] and P.questions(papers, "整理", lambda *a: 1 / 0) == []


def test_without_a_model_a_draft_is_laid_out_and_called_one():
    got = P.run(A.plan_docx(), A.template_pptx(), "整理", ask=None)
    assert got["report"]["ok"] and got["report"]["model"]["model"] == "none" and got["report"]["model"]["calls"] == 0
    from deck_engine.studio.work.desk import _done
    assert "草稿" in _done({"ext": "pptx", "seconds": 1, "previews": 2, "request": "", "report": got["report"]})
