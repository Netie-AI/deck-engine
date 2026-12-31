"""A plan pack holds these for any answer of the model. Two stand-ins (one tidy, one clumsy) on three invented plans with three layouts."""
from __future__ import annotations

import io
import re

import openpyxl
import plan_live7_fixture as C
import plan_live_fixture as B
import plan_pack_fixture as A
import pytest
from plan_writer import Clumsy, Tidy
from pptx import Presentation

from deck_engine.studio import ask_schema, deck_like, plan_book, plan_sort
from deck_engine.studio import plan_pack as P
from deck_engine.studio import require as RQ

PLANS = {"a": (A.plan_docx, A.template_pptx, "整理这份计划，两页，再给一个 Excel。客户和项目的名字要保留"), "b": (B.plan_docx, B.template_pptx, B.REQUEST), "c": (C.plan_docx, C.template_pptx, C.REQUEST)}
WRITERS = {"tidy": Tidy, "clumsy": Clumsy, "stubborn": lambda: Clumsy(True)}
_done: dict = {}


def made(plan: str, who: str):
    if (plan, who) not in _done:
        doc, tpl, req = PLANS[plan]
        w = WRITERS[who]()
        _done[plan, who] = (w, plan_sort.run(doc(), tpl(), req, w, "zh"))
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
    page, bad = words(got["pptx"]), " ".join(got["report"]["faults"])
    checked = 0
    for box, answer in w.last.items():
        if f" {box}:" in bad:
            continue
        for t in said(answer):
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
    assert len(asked) <= {"tidy": 5, "clumsy": 7, "stubborn": 9}[who]


def test_a_box_that_came_back_no_better_is_not_asked_again_while_another_page_goes_on():
    class Both(Clumsy):
        def page(self, prompt):
            got = super().page(prompt)
            for q in [q for v in got["slots"].values() for q in v if q.get("c")] if "Return ONLY" not in prompt else []:
                q["c"] = [c and "\n".join("跟进" if "账号开通" in ln else ln for ln in c.split("\n")) for c in q["c"]]
            return got
    w = Both(True)
    got = plan_sort.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    again = [q.split("Return ONLY")[1] for _, q in w.asked if "Return ONLY" in q]
    assert sum(f"\n{w.long}\n" in q for q in again) == 1 and got["report"]["off_pages"] == []


@pytest.mark.parametrize("plan", PLANS)
def test_a_box_that_is_too_long_never_changes_another_box(plan):
    w, bad = made(plan, "stubborn")
    _, good = made(plan, "clumsy")
    a, b = boxes(bad["pptx"]), boxes(good["pptx"])
    other = [(x, y) for x, y in zip(a, b, strict=True) if "太长太长" not in x[0]]
    assert len(other) == len(a) - 1
    assert all(x == y for x, y in other)
    assert bad["report"]["ok"] is False and good["report"]["ok"], good["report"]["fails"]
    assert w.long in " ".join(bad["report"]["faults"]) and "太多" in " ".join(bad["report"]["fails"])


def test_an_answer_that_is_worse_than_the_one_before_is_not_taken():
    class Worse(Tidy):
        def box(self, key, answer, prompt):
            if "Return ONLY" in prompt and "+" in key:
                return {**answer, "lines": ["第二次写得又长又乱" * 6] * 9}
            return super().box(key, answer, prompt)
    w = Worse()
    got = plan_sort.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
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
    got = plan_sort.run(A.plan_docx(), merged_sample(), PLANS["a"][2], Shuffled(), "zh")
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
    assert set(got["plan"]) == set(want) and set(got["plan"]["things"][0]["steps"][0]) == set(want["things"][0]["steps"][0]) == set(plan_sort.STEP)


# ---- the request decides, not the code

@pytest.mark.parametrize(("ask", "ban"), [("只留重点，不要散。客户和项目的名字要保留", False), ("不要去掉客户的名字", False), ("不要出现人名", True), ("不写姓名", True), ("no names please", True)])
def test_keep_the_names_is_not_read_as_no_names(ask, ban):
    assert RQ._parse_rules(ask)["no_names"] is ban


def test_every_step_is_not_a_number_of_steps():
    assert RQ._parse_rules("看清楚每一步的行动")["n_steps"] is None and RQ._parse_rules("分三步")["n_steps"] == 3


@pytest.mark.parametrize(("known", "days"), [("", True), ("- 日期用季度写", False)])
def test_quarters_only_when_the_request_or_the_memory_wants_them(known, days):
    got = plan_sort.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], Tidy(), "zh", known=known)
    assert bool(RQ.DATE.search("\n".join(deck_like._words(got["pptx"])))) is days


def test_the_steps_the_request_names_stand_on_a_page_or_are_named_as_a_fault():
    class Forgets(Tidy):
        heeds = True

        def page(self, prompt):
            self.told = "names the steps" in prompt
            return super().page(prompt)

        def label(self, kind, mine):
            return super().label(kind, mine) if self.told and self.heeds else mine[0][1]

    class Deaf(Forgets):
        heeds = False
    good, bad = (plan_sort.run(B.plan_docx(), B.template_pptx(), B.REQUEST, w(), "zh") for w in (Forgets, Deaf))
    assert all(flat(s) in words(good["pptx"]) for s in B.STEPS) and good["report"]["ok"]
    assert not bad["report"]["ok"] and "都没有写" in " ".join(bad["report"]["fails"])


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
    got = plan_sort.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    assert sum(need == "sort" for need, _ in w.asked) == 2                      # the same question gets the same answer
    assert "2031" not in P._xlsx_all_text(got["xlsx"]) and any("独立巡检" in t and "2031" in t for t in got["report"]["open"])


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
    got = plan_sort.run(A.plan_docx(), A.template_pptx(), PLANS["a"][2], w, "zh")
    assert sum("stand on neither page: 账号开通" in q for _, q in w.asked) == 1
    assert got["report"]["off_pages"] == ["账号开通"] and got["report"]["skipped"] == ["账号开通（只在 Excel 里：早就做完了）"]


def test_a_silent_model_is_a_failed_run_never_the_rules_words():
    writes_no_page = lambda s, p, need: Tidy()(s, p, need) if need == "sort" else "sorry"      # noqa: E731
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
    got = plan_sort.run(C.plan_docx(), C.template_pptx(), C.REQUEST, w, "zh")
    assert got["plan"]["title"] == "培养计划" and C.PERSON not in words(got["pptx"]) + P._xlsx_all_text(got["xlsx"])


def test_what_a_run_says_to_the_person():
    from deck_engine.studio.work.desk import _done
    run = {"ext": "pptx", "seconds": 90, "previews": 2, "request": "两页，再给一个 Excel", "report": {"ok": True, "kind": "plan-pack", "things": 9, "formats": ["pptx", "xlsx"], "off_pages": ["账号开通"]}}
    assert "做好了" in _done(run) and "没上胶片的 1 件：账号开通" in _done(run)
    bad = {**run, "report": {**run["report"], "ok": False, "fails": ["第 2 页「表格」：表格太高"]}}
    assert "做好了" not in _done(bad) and "表格太高" in _done(bad)
