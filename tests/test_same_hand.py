"""Changes to a deck in the format of a sample are made in the file: rows, sub rows, cards, lanes, lines. The rest stays as it is.
The deck is invented (a flower shop)."""
from __future__ import annotations

import io
import json
import re
import time

import pytest
from pptx import Presentation
from pptx.util import Pt

from deck_engine.studio import same_hand as H
from deck_engine.studio.work import desk
from tests.test_same_map import _sample
from tests.test_work import web  # noqa: F401


@pytest.fixture(scope="module")
def deck():
    prs = Presentation(io.BytesIO(_sample()))
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    t = sl.shapes.add_table(5, 4, Pt(40), Pt(100), Pt(860), Pt(250)).table
    for i, row in enumerate((("类别", "事情", "目标", "时间"), ("进货", "选花", "每天 5 种", "Q1"), ("", "养护", "每天 2 次", "Q2"), ("销售", "橱窗", "每周 1 次", "Q1"), ("", "花束", "每天 9 束", "Q2"))):
        for k, c in enumerate(row):
            t.cell(i, k).text = c
            for p in t.cell(i, k).text_frame.paragraphs:
                p.font.size = Pt(12)
                for r in p.runs:
                    r.font.size = Pt(12)
    for a, b in ((1, 2), (3, 4)):
        t.cell(a, 0).merge(t.cell(b, 0))
    s = sl.shapes.add_textbox(Pt(40), Pt(30), Pt(800), Pt(40))
    s.text_frame.text = "花店四件事"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _words(blob):
    out = []
    for s in Presentation(io.BytesIO(blob)).slides:
        for x in s.shapes:
            if x.has_text_frame:
                out.append(x.text_frame.text)
            elif x.has_table:
                out += [c.text for r in x.table.rows for c in r.cells if not c.is_spanned]
    return out


def _rows(blob):
    t = next(x for x in Presentation(io.BytesIO(blob)).slides[1].shapes if x.has_table).table
    return [[("^" if c.is_spanned else c.text) for c in r.cells] for r in t.rows], [t.cell(i, 0).span_height for i in range(len(t.rows)) if t.cell(i, 0).is_merge_origin]


def test_a_card_is_added_and_nothing_else_changes(deck):
    d = H.Hand(deck, wish="加一张卡片：配送，每天 3 单")
    H.call(d, "card", {"page": 1, "do": "add", "name": "配送", "lane": "布置与销售", "lines": ["每天 3 单"]})
    was, now = _words(deck), _words(d.blob)
    assert sorted(now) == sorted([*was, "配送", "每天 3 单"])
    lanes = d.lanes(1)
    assert [len(q["cards"]) for q in lanes] == [2, 3]
    wide = {round(c["name"].rect[2]) for q in lanes for c in q["cards"]}
    assert len(wide) == 1, "every card is as wide as the others"
    assert abs(max(q["x"] + q["w"] for q in lanes) - 910) < 2 and not d.harm()


def test_a_card_moves_and_a_lane_left_with_one_card_is_still_a_lane(deck):
    d = H.Hand(deck)
    H.call(d, "card", {"page": 1, "do": "move", "name": "橱窗", "lane": "进货与养护"})
    assert [["".join(c["name"].was) for c in q["cards"]] for q in d.lanes(1)] == [["选花", "养护", "橱窗"], ["花束"]]
    with pytest.raises(H.HandError, match="no card left"):
        H.call(d, "card", {"page": 1, "do": "drop", "name": "花束"})


def test_a_lane_takes_cards_and_brings_its_boxes(deck):
    d = H.Hand(deck)
    H.call(d, "card", {"page": 1, "do": "add", "name": "包装", "lane": "布置与销售", "lines": ["每天 9 束"]})
    H.call(d, "lane", {"page": 1, "do": "add", "name": "老客户", "after": "进货与养护", "take": ["包装", "养护"], "below": ["常常回来"]})
    lanes = d.lanes(1)
    assert [q["head"].was[0] for q in lanes] == ["进货与养护", "老客户", "布置与销售"] and [len(q["cards"]) for q in lanes] == [1, 2, 2]
    assert [q["under"][0].was[0] for q in lanes] == ["鲜花不缺货", "常常回来", "客人愿意来"]
    ids = [x.get("id") for x in d.s.prs.slides[0].shapes._spTree.iter(H.P + "cNvPr")]
    assert len(ids) == len(set(ids)), "PowerPoint repairs a file with double ids"
    with pytest.raises(H.HandError, match="1 boxes below"):
        H.call(d, "lane", {"page": 1, "do": "add", "name": "x", "take": ["选花"]})


def test_a_sub_row_joins_the_group_and_a_new_group_stands_alone(deck):
    d = H.Hand(deck, wish="每天 5 种")
    H.call(d, "row", {"page": 2, "do": "add", "at": "养护", "cells": {"事情": "换水", "目标": "每天 2 次", "时间": "Q2"}})
    rows, spans = _rows(d.blob)
    assert rows[3] == ["^", "换水", "每天 2 次", "Q2"] and spans == [3, 2]
    H.call(d, "row", {"page": 2, "do": "add", "at": "花束", "cells": {"类别": "配送", "事情": "送货", "目标": "每天 5 种", "时间": "Q2"}})
    rows, spans = _rows(d.blob)
    assert rows[-1] == ["配送", "送货", "每天 5 种", "Q2"] and spans == [3, 2]
    with pytest.raises(H.HandError, match="last row of"):
        H.call(d, "row", {"page": 2, "do": "add", "at": "选花", "cells": {"类别": "插队"}})


def test_the_first_row_of_a_group_goes_and_the_group_keeps_its_name(deck):
    d = H.Hand(deck)
    H.call(d, "row", {"page": 2, "do": "drop", "at": "橱窗"})
    rows, spans = _rows(d.blob)
    assert rows[-1] == ["销售", "花束", "每天 9 束", "Q2"] and spans == [2]
    H.call(d, "row", {"page": 2, "do": "add", "at": "养护", "cells": {"事情": "换水", "时间": "Q2"}})
    H.call(d, "row", {"page": 2, "do": "drop", "at": "选花"})
    rows, spans = _rows(d.blob)
    assert [r[0] for r in rows] == ["类别", "进货", "^", "销售"] and spans == [2]


def test_a_sub_line_stands_under_its_line_and_is_smaller(deck):
    d = H.Hand(deck, known="玫瑰、百合")
    H.call(d, "line", {"page": 1, "in": "选花", "do": "add", "text": "玫瑰、百合", "at": "每天 5 种", "sub": True})
    body = d.card(1, "选花")[1]["body"].shape.text_frame
    assert [p.text for p in body.paragraphs] == ["每天 5 种", "玫瑰、百合"]
    assert body.paragraphs[1].level == 1 and body.paragraphs[1].runs[0].font.size < body.paragraphs[0].runs[0].font.size


def test_a_step_that_breaks_the_page_is_taken_back(deck):
    d = H.Hand(deck, known=" ".join(map(str, range(40))))
    for i in range(12):
        try:
            H.call(d, "row", {"page": 2, "do": "add", "at": "花束", "cells": {"事情": f"事情 {i + 10}", "目标": "一行\n两行\n三行", "时间": "Q2"}})
        except H.HandError as e:
            assert "past the page" in str(e)
            break
    else:
        raise AssertionError("twelve tall rows do not fit on a page")
    assert not d.harm() and len(_rows(d.blob)[0]) == 5 + i
    before = d.blob
    with pytest.raises(H.HandError, match="too narrow|would break"):
        for i in range(12):
            H.call(d, "card", {"page": 1, "do": "add", "name": f"卡 {i + 10}", "lane": "进货与养护", "lines": ["每天 5 种"]})
    assert before is not None and not d.harm()


def test_a_figure_nobody_gave_is_refused(deck):
    d = H.Hand(deck, known="每天 7 单", wish="改成 12 束")
    H.call(d, "words", {"page": 1, "old": "每天 9 束", "new": "每天 12 束"})
    with pytest.raises(H.HandError, match="99 stands neither"):
        H.call(d, "words", {"page": 1, "old": "每天 12 束", "new": "每天 99 束"})


def test_words_that_stand_twice_are_asked_back(deck):
    d = H.Hand(deck)
    with pytest.raises(H.HandError, match="2 rows"):
        H.call(d, "row", {"page": 2, "do": "drop", "at": "Q2"})
    with pytest.raises(H.HandError, match="is not on page 1"):
        H.call(d, "words", {"page": 1, "old": "没有这句", "new": "x"})


# ------------------------------------------------------------------ in the chat

def _run_with(c, tmp_path, deck):
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    rd = tmp_path / "same" / "projects" / pid / "runs" / "aaaaaaaaaaaa"
    rd.mkdir(parents=True)
    (rd / "out.pptx").write_bytes(deck)
    desk._write(rd / "run.json", {"at": time.time(), "sample": "样例", "kind": "deck", "ext": "pptx", "request": "花店计划", "seconds": 1, "calls": 1, "previews": 0, "report": {"ok": True}, "lang": "zh"})
    desk._say(tmp_path, pid, cid, role="desk", kind="run", run="aaaaaaaaaaaa", text="做好了。")
    return pid, cid


def _said(c, pid, cid, text):
    r = c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": text, "files": []})
    j = c.get(f"/api/work/jobs/{r.json()['job']}").json()
    assert j["state"] == "done", j.get("error")
    return j["result"]


def test_a_wish_changes_the_file_and_the_deck_is_not_written_again(web, tmp_path, monkeypatch, deck):  # noqa: F811
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    asked = []

    def model(system, prompt, n, need, **k):
        asked.append(need)
        if need != "calls":
            return {need: []}
        return {"calls": [{"tool": "row", "args": {"page": 2, "do": "add", "at": "养护", "cells": {"事情": "换水", "时间": "Q2"}}}], "say": "加好了", "done": True}
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", model)
    monkeypatch.setattr("deck_engine.studio.same.make", lambda *a, **k: pytest.fail("the whole deck was written again"))
    pid, cid = _run_with(web, tmp_path, deck)
    out = _said(web, pid, cid, "养护下面加一行：换水，Q2")
    assert out["run"] != "aaaaaaaaaaaa" and "换水" in out["text"] and "calls" in asked
    blob = (tmp_path / "same" / "projects" / pid / "runs" / out["run"] / "out.pptx").read_bytes()
    assert sorted(_words(blob)) == sorted([*_words(deck), "换水", "", "Q2"])


def test_a_missing_date_is_asked_and_the_answer_finishes_the_wish(web, tmp_path, monkeypatch, deck):  # noqa: F811
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    seen = []

    def model(system, prompt, n, need, **k):
        if need != "calls":
            return {need: []}
        seen.append(prompt)
        if "The person answers" not in prompt:
            return {"calls": [], "ask": {"question": "换水哪个季度做完？", "choices": ["Q1", "Q2"]}, "say": "", "done": False}
        return {"calls": [{"tool": "row", "args": {"page": 2, "do": "add", "at": "养护", "cells": {"事情": "换水", "时间": "Q2"}}}], "say": "", "done": True}
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", model)
    pid, cid = _run_with(web, tmp_path, deck)
    q = _said(web, pid, cid, "养护下面加一行换水")
    assert q["text"] == "换水哪个季度做完？" and q["choices"] == ["Q1", "Q2"] and not q.get("run")
    a = _said(web, pid, cid, "先写 Q2 可以吗？")
    assert "加一行换水" in seen[-1] and "The person answers: 先写 Q2" in seen[-1]
    assert a["run"] != "aaaaaaaaaaaa" and "换水" in a["text"]


def test_a_change_that_cannot_be_made_is_said_and_the_file_stays(web, tmp_path, monkeypatch, deck):  # noqa: F811
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", lambda s, p, n, need, **k: {"calls": [{"tool": "words", "args": {"page": 1, "old": "每天 9 束", "new": "每天 77 束"}}], "done": True} if need == "calls" else {need: []})
    pid, cid = _run_with(web, tmp_path, deck)
    out = _said(web, pid, cid, "把每天 9 束改多一点")
    assert out["run"] == "aaaaaaaaaaaa" and "还是原样" in out["text"] and "77" in out["text"]


def test_the_question_names_the_key_its_answer_must_have():
    keys = set(json.loads(re.search(r"JSON only: (\{.*\})", H.SYSTEM)[1]))
    src = (desk.Path(H.__file__)).read_text("utf-8")
    assert set(re.findall(r'ask\(system, prompt, "(\w+)"\)', src)) <= keys


# ------------------------------------------------------------------ a page more

STAGES = {"title": "花店三个阶段", "columns": [{"name": "阶段一", "when": "Q1"}, {"name": "阶段二", "when": "Q2"}],
          "rows": [{"name": "进货", "cells": ["选花：每天 5 种", "养护：每天 2 次"]}, {"name": "销售", "cells": ["橱窗：每周 1 次", "花束：每天 9 束"]}]}


def _table(blob, n):
    return next(x for x in Presentation(io.BytesIO(blob)).slides[n - 1].shapes if x.has_table)


def test_a_page_sorts_the_deck_by_time_in_the_look_it_has(deck):
    d = H.Hand(deck)
    H.call(d, "page", {"page": 1, "do": "add", "all": True, **STAGES})
    now = Presentation(io.BytesIO(d.blob)).slides
    assert len(now) == 3 and _words(deck) == [t for i, s in enumerate(now) if i != 1 for x in s.shapes for t in ([x.text_frame.text] if x.has_text_frame else [c.text for r in x.table.rows for c in r.cells if not c.is_spanned])]
    t = _table(d.blob, 2)
    assert [[c.text for c in r.cells] for r in t.table.rows][1:] == [["进货", "选花：每天 5 种", "养护：每天 2 次"], ["销售", "橱窗：每周 1 次", "花束：每天 9 束"]]
    assert t.table.cell(0, 1).text == "阶段一\nQ1"
    arrows = [x for x in now[1].shapes if x.has_text_frame and x.name.startswith(("Pentagon", "Chevron", "Arrow"))]
    assert len(arrows) == 2 and all(a.top == t.top for a in arrows), "stages with dates are arrows behind the head"
    ids = [x.get("id") for x in now[1].shapes._spTree.iter(H.P + "cNvPr")]
    assert len(ids) == len(set(ids)) and not [k for k in d.harm() if k[0] == 2]


def test_a_page_that_shows_everything_may_lose_nothing(deck):
    d = H.Hand(deck)
    less = {**STAGES, "rows": STAGES["rows"][:1]}
    with pytest.raises(H.HandError, match="橱窗"):
        H.call(d, "page", {"page": 1, "do": "add", "all": True, **less})
    assert d.blob == deck
    H.call(d, "page", {"page": 1, "do": "add", **less})      # a page about one part says so by leaving all out
    assert len(d.s.pages) == 3


def test_what_runs_through_all_stages_is_one_cell_and_can_be_changed_later(deck):
    d = H.Hand(deck)
    rows = [{"name": "一直做", "cells": ["选花：每天 5 种\n养护：每天 2 次\n橱窗：每周 1 次\n花束：每天 9 束"]}]
    H.call(d, "page", {"page": 2, "do": "add", "all": True, **{**STAGES, "rows": rows}})
    c = _table(d.blob, 3).table.cell(1, 1)
    assert c.span_width == 2 and [p.text for p in c.text_frame.paragraphs] == ["选花：每天 5 种\t橱窗：每周 1 次", "养护：每天 2 次\t花束：每天 9 束"]
    H.call(d, "row", {"page": 3, "do": "set", "at": "一直做", "cells": {"阶段一": "选花：每天 5 种"}})
    assert _table(d.blob, 3).table.cell(1, 1).text == "选花：每天 5 种"


def test_a_page_with_too_many_words_is_refused_and_one_with_wrong_cells_too(deck):
    d = H.Hand(deck)
    with pytest.raises(H.HandError, match="too many words"):
        H.call(d, "page", {"page": 1, "do": "add", **{**STAGES, "rows": [{"name": f"第{c}行", "cells": ["每天都要做的事情写得很长很长\n" * 5] * 2} for c in "一二三四五六七八九"]}})
    with pytest.raises(H.HandError, match="needs 2 texts"):
        H.call(d, "page", {"page": 1, "do": "add", **{**STAGES, "rows": [{"name": "进货", "cells": ["a", "b", "c"]}]}})
    assert d.blob == deck


def test_a_deck_without_a_table_gets_a_page_in_the_colours_of_its_theme():
    d = H.Hand(_sample())
    H.call(d, "page", {"page": 1, "do": "add", "title": "两步走", "columns": ["先", "后"], "rows": [{"name": "进货", "cells": ["选花", "养护"]}]})
    assert [[c.text for c in r.cells] for r in _table(d.blob, 2).table.rows] == [["", "先", "后"], ["进货", "选花", "养护"]] and not [k for k in d.harm() if k[0] == 2]


def test_a_page_goes_and_the_last_one_stays(deck):
    d = H.Hand(deck)
    H.call(d, "page", {"page": 1, "do": "drop"})
    assert len(d.s.pages) == 1 and "花店四件事" in _words(d.blob)
    with pytest.raises(H.HandError, match="last page"):
        H.call(d, "page", {"page": 1, "do": "drop"})


def test_a_fault_the_deck_had_before_does_not_stop_a_page_in_front_of_it():
    prs = Presentation(io.BytesIO(_sample()))
    s = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(Pt(40), Pt(100), Pt(80), Pt(14))
    s.text_frame.word_wrap = True
    s.text_frame.text = "这里的字从一开始就比它的框要多得多"
    b = io.BytesIO()
    prs.save(b)
    d = H.Hand(b.getvalue())
    assert any(k[0] == 2 for k in d.harm())
    H.call(d, "page", {"page": 1, "do": "add", "title": "两步走", "columns": ["先", "后"], "rows": [{"name": "进货", "cells": ["选花", "养护"]}]})
    assert len(d.s.pages) == 3


def test_one_page_more_is_asked_for_in_the_chat(web, tmp_path, monkeypatch, deck):  # noqa: F811
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", lambda s, p, n, need, **k: {"calls": [{"tool": "page", "args": {"page": 2, "do": "add", "all": True, **STAGES}}], "done": True} if need == "calls" else {need: []})
    monkeypatch.setattr("deck_engine.studio.same.make", lambda *a, **k: pytest.fail("the whole deck was written again"))
    pid, cid = _run_with(web, tmp_path, deck)
    out = _said(web, pid, cid, "多做一页，按时间分阶段一二")
    blob = (tmp_path / "same" / "projects" / pid / "runs" / out["run"] / "out.pptx").read_bytes()
    assert out["run"] != "aaaaaaaaaaaa" and len(Presentation(io.BytesIO(blob)).slides) == 3 and "花店三个阶段" in out["text"]
