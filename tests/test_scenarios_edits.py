"""E1-E7: follow-up edits, challenges and ask-back. Invented papers. CI uses the stand-in.

Live rerun on the founder's box (real model, for example Sonnet through the studio provider):

    DECK_SCENARIO_LIVE=1 DECK_STUDIO_PROVIDER=... <key env> pytest tests/test_scenarios_edits.py -q

The old quality score is not a pass. Pages are judged by governance fails (overflow, min font, empty)
and by the words the desk says.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from tests.scenarios_edits import papers
from tests.scenarios_edits.harness import (
    add_file, app_client, assert_kept_full, figures_in, invented_pptx, last_desk, live, make_deck,
    page_text, pages_of, png_bytes, preview_fails, render_text, say, shot_pages,
)

SHOTS = Path(os.environ.get("DECK_SCENARIO_SHOTS", "/tmp/scenarios-edits"))


@pytest.fixture
def web(tmp_path, monkeypatch):
    return app_client(tmp_path, monkeypatch)


def _keep_shots(store, pid, rid, tag):
    g = pages_of(store, pid, rid)
    if g.get("pages"):
        shot_pages(g, SHOTS, tag)


def _whole(n: str, text: str) -> bool:
    return bool(re.search(r"(?<!\d)" + re.escape(n) + r"(?!\d)", (text or "").replace(",", "")))


def _saved(g: dict) -> str:
    """Every page, the notes, and the saved plan, including asks and meta."""
    return json.dumps(g, ensure_ascii=False) + "\n" + (render_text(g) if g.get("pages") else "")


def _real_items(page: dict) -> list[str]:
    """Figures, table cells, chart values and paper lines. A heading alone does not count."""
    out = []
    for b in page.get("blocks") or []:
        for it in b.get("items") or []:
            if isinstance(it, dict) and (it.get("value") or it.get("text") or it.get("title")):
                out.append(str(it.get("value") or it.get("text") or it.get("title")))
        for row in b.get("rows") or []:
            if isinstance(row, dict):
                out.extend(str(v) for v in row.values() if v)
            elif isinstance(row, (list, tuple)):
                out.extend(str(v) for v in row if v)
        if b.get("type") == "text" and b.get("text") and len(str(b.get("text"))) >= 8:
            out.append(str(b.get("text")))
        for lab, val in zip(b.get("labels") or [], b.get("values") or []):
            out.append(f"{lab} {val}")
    return out


def _assert_gone(g: dict, olds: tuple[str, ...]) -> None:
    blob = _saved(g)
    for old in olds:
        assert not _whole(old, blob) if old.isdigit() or re.fullmatch(r"\d+\.\d+", old) else old not in blob, (old, blob[:800])


def _plant_old(store, pid, rid, *, title, ask, extra_page=None, notes=""):
    g = pages_of(store, pid, rid)
    plan = g.setdefault("plan", {})
    plan["title"] = title
    plan["asks"] = [ask]
    plan["meta"] = [{"label": "年份", "value": "2025"}]
    if notes and g.get("pages"):
        g["pages"][0]["notes"] = notes
    if extra_page:
        g.setdefault("pages", []).append(extra_page)
        plan.setdefault("pages", []).append({"title": extra_page.get("title") or "", "point": extra_page.get("takeaway") or ""})
    (store / "same" / "projects" / pid / "runs" / rid / "pages.json").write_text(json.dumps(g, ensure_ascii=False), "utf-8")
    return g


def test_e1_add_one_more_point_on_a_full_page_fits_or_splits(web):
    """再加一点 / add one more point: squeeze within readable type, or split, and say which."""
    pid, cid, rid, base = make_deck(web)
    before = pages_of(web.store, pid, rid)
    _keep_shots(web.store, pid, rid, "e1-before")
    out = say(web, base, cid, "第 2 页再加一点")
    desk = last_desk(web, base, cid)
    said = (desk.get("text") or "") + " " + (out.get("text") or "")
    new = out.get("run") or rid
    g = pages_of(web.store, pid, new)
    _keep_shots(web.store, pid, new, "e1-after")
    assert g.get("pages"), "the deck still has pages"
    assert not preview_fails(g), preview_fails(g)
    assert re.search(r"挤|收紧|缩小字号仍可读|squeeze|fit|拆|分成两页|split|新的一页|另一页", said, re.I), said
    blob = page_text(g)
    assert "151" in blob
    assert_kept_full(before, g)
    for bad in papers.MADE_UP:
        assert bad not in blob
    # a named point must land as the person wrote it, not as a paper leftover
    named = say(web, base, cid, "第 2 页再加一点：周末向读者开放到晚上八点")
    g2 = pages_of(web.store, pid, named.get("run") or new)
    said2 = last_desk(web, base, cid).get("text") or ""
    blob2 = page_text(g2)
    _keep_shots(web.store, pid, named.get("run") or new, "e1-named")
    assert "周末向读者开放到晚上八点" in blob2 or "晚上八点" in blob2, blob2[:500]
    assert "夜班交接" not in blob2 or "晚上八点" in blob2
    assert not re.search(r"加上了：.{0,2}。", said2)
    assert_kept_full(g, g2)


def test_squeeze_and_a_full_page_never_cut_a_sentence(web):
    """Live E1 passed while cards were cut at 18 characters. A full page must keep every sentence."""
    from deck_engine.studio.work import edits
    page = {"title": "本周完成 151 单，还差 9 单到目标", "blocks": [{"type": "cards", "items": [
        {"title": "北泊位完成情况说明", "text": "北泊位完成 62 单，是三个泊位里最高的一档。"},
        {"title": "东泊位完成情况说明", "text": "东泊位完成 48 单，还要跟上北泊位的节奏。"},
    ]}]}
    edits._squeeze(page)
    blob = json.dumps(page, ensure_ascii=False)
    assert "北泊位完成 62 单，是三个泊位里最高的一档。" in blob
    assert "东泊位完成 48 单，还要跟上北泊位的节奏。" in blob
    assert "本周完成 151 单，还差 9 单到目标" in blob
    pid, cid, rid, base = make_deck(web)
    g = pages_of(web.store, pid, rid)
    long = "下一步：下周三前把夜班交接表放到调度室，并写明值班长和安全员各自要核对的项目。"
    g["pages"][0].setdefault("blocks", []).append({"type": "cards", "title": "还要核对的几句", "items": [
        {"title": "夜班交接要写清", "text": long},
        {"title": "待修吊具周五前完成", "text": "待修吊具 3 套，计划周五前完成，完成后在调度室销号。"},
        {"title": "设备完好率要守住", "text": "设备完好率 96.8%，低于这个数就要先停下来查原因。"},
        {"title": "目标还差九单", "text": "本周目标 160 单，现在完成 151 单，还差 9 单到目标。"},
    ]})
    (web.store / "same" / "projects" / pid / "runs" / rid / "pages.json").write_text(json.dumps(g, ensure_ascii=False), "utf-8")
    before = pages_of(web.store, pid, rid)
    say(web, base, cid, "第 2 页再加一点：周末向读者开放到晚上八点")
    after = pages_of(web.store, pid, last_desk(web, base, cid).get("run") or rid)
    assert_kept_full(before, after)
    assert long in page_text(after)
    if after.get("pages"):
        assert not preview_fails(after), preview_fails(after)


def test_e2_slide_plus_doc_asks_when_the_link_is_unclear_then_rebuilds(web):
    """Upload last year's slide and this year's doc: ask how they relate; if no source, ask; then rebuild."""
    pid, cid, rid, base = make_deck(web, papers.LAST_YEAR_NOTE)
    slide = add_file(web, pid, "2025年报.pptx", invented_pptx())
    doc = add_file(web, pid, "2026年报.md", papers.THIS_YEAR.encode())
    asked = say(web, base, cid, "把这页改成符合这个文档", files=[slide["id"], doc["id"]])
    desk = last_desk(web, base, cid)
    text = desk.get("text") or asked.get("text") or ""
    choices = desk.get("choices") or []
    _keep_shots(web.store, pid, rid, "e2-asked")
    assert desk.get("asked") or choices or re.search(r"去年|上年|来源|哪一份|对得上|last year|source|map", text, re.I), (text, choices)
    assert len(choices) <= 3
    # the person says they do not have last year's report: offer a short pick of figures
    no = say(web, base, cid, "没有去年的报告")
    desk2 = last_desk(web, base, cid)
    t2 = desk2.get("text") or no.get("text") or ""
    ch2 = desk2.get("choices") or []
    assert ch2 or re.search(r"哪几个数字|最重要|收入|装卸|which figures|revenue", t2, re.I), (t2, ch2)
    assert len(ch2) <= 3
    pick = ch2[2] if len(ch2) >= 3 else (ch2[-1] if ch2 else "北泊位贡献 38%")
    n_before = len(pages_of(web.store, pid, rid).get("pages") or [])
    _plant_old(
        web.store, pid, rid,
        title="青石港务2025年经营摘要",
        ask="北泊位的41%是按什么口径计算的？",
        notes="本周完成 151 单，目标 160 单。",
        extra_page={
            "k": 1,
            "title": "北泊位贡献 41%",
            "message": "去年收入 820 万元，装卸 1640 单。",
            "takeaway": "先看北泊位 41%。",
            "notes": "2025 年收入 820 万元。",
            "blocks": [
                {"type": "kpis", "items": [{"label": "收入", "value": "820", "unit": "万元"}, {"label": "装卸", "value": "1640", "unit": "单"}]},
                {"type": "cards", "title": "2025年泊位贡献占比", "items": [{"title": "北泊位", "text": "北泊位 41%，其余 59%，对照今年 38%"}]},
            ],
        },
    )
    planted = pages_of(web.store, pid, rid)
    planted.setdefault("plan", {})["subtitle"] = "收入820万元"
    (web.store / "same" / "projects" / pid / "runs" / rid / "pages.json").write_text(json.dumps(planted, ensure_ascii=False), "utf-8")
    n_before = len(pages_of(web.store, pid, rid).get("pages") or [])
    done = say(web, base, cid, pick)
    new = done.get("run") or rid
    g = pages_of(web.store, pid, new)
    _keep_shots(web.store, pid, new, "e2-after")
    blob = page_text(g) if g else ""
    shown = render_text(g) if g.get("pages") else blob
    said = last_desk(web, base, cid).get("text") or ""
    assert "910" in blob or "1,812" in blob or "1812" in blob or "38" in blob, blob[:400]
    assert "820" not in blob
    # old weekly figures must leave the cover, the other pages and the notes too
    for old in ("151", "160", "62", "48", "41", "820", "1640", "2025"):
        assert not _whole(old, shown) and not _whole(old, blob), (old, shown[:600])
    _assert_gone(g, ("151", "160", "62", "48", "41", "820", "1640", "2025", "北泊位的41%是按什么口径计算的？", "青石港务2025年经营摘要", "收入820万元", "59"))
    cover = json.dumps(g.get("plan") or {}, ensure_ascii=False)
    assert "820" not in cover and "收入820" not in (g.get("plan") or {}).get("subtitle", ""), cover[:400]
    assert "2026" in _saved(g) or "910" in blob
    if n_before and len(g.get("pages") or []) < n_before:
        assert re.search(r"页.{0,12}拿掉|拿掉.{0,12}页|dropped .{0,20}page", said, re.I), said
    else:
        assert len(g.get("pages") or []) >= n_before
    kinds = [b.get("type") for p in (g.get("pages") or []) for b in p.get("blocks") or []]
    assert kinds != ["kpis"] and (len(kinds) > 1 or any(p.get("message") or p.get("takeaway") for p in g.get("pages") or [])), kinds
    assert "96.8" in blob or "完好" in blob, blob[:400]
    assert "其余数字" not in blob and "文档里的说明" not in blob, blob[:400]
    seen = []
    for p in g.get("pages") or []:
        for b in p.get("blocks") or []:
            for it in b.get("items") or []:
                val = str((it or {}).get("value") or "")
                if val:
                    assert val not in seen, (val, seen)
                    seen.append(val)
    head = ((g.get("plan") or {}).get("title") or "")
    for p in g.get("pages") or []:
        items = _real_items(p)
        assert len(items) >= 2, (p.get("title"), items, p.get("blocks"))
        blob_p = json.dumps(p, ensure_ascii=False)
        assert blob_p.strip() != head and (p.get("title") or "") != head, p
        assert "宋知遥" not in blob_p and "Miriam Vale" not in blob_p
    # the third offered figure keeps its own label, not a positional 收入/装卸
    if "38" in pick or "38%" in blob:
        assert not re.search(r"今年收入\s*38", blob), blob[:400]
        assert "北泊位" in blob or "贡献" in blob or "38" in blob
    # weekly leftovers the annual paper does not cover are dropped
    assert "周示例" not in blob and "吴示例" not in blob
    assert re.search(r"去掉|拿掉|不再保留|周报|weekly|dropped", said, re.I), said
    if g.get("pages"):
        assert not preview_fails(g), preview_fails(g)
        notes = " ".join(p.get("notes") or "" for p in g["pages"])
        assert "151" not in notes and "160" not in notes, notes


def test_e2_unrelated_doc_asks_back_and_does_not_invent(web):
    pid, cid, rid, base = make_deck(web)
    slide = add_file(web, pid, "旧页.pptx", invented_pptx())
    doc = add_file(web, pid, "食堂.md", papers.UNRELATED.encode())
    say(web, base, cid, "把这页改成符合这个文档", files=[slide["id"], doc["id"]])
    desk = last_desk(web, base, cid)
    text = desk.get("text") or ""
    assert desk.get("asked") or desk.get("choices") or re.search(r"对不上|无关|哪一份|不清楚|unrelated|does not match", text, re.I), text
    g = pages_of(web.store, pid, rid)
    assert "素食" not in page_text(g)


def test_e3_q3_is_prominent_and_q1_q2_stay_for_comparison(web):
    pid, cid, rid, base = make_deck(web, papers.Q3_FULL)
    assert pages_of(web.store, pid, rid).get("pages"), "Q3 deck generation crashed"
    out = say(web, base, cid, "这是三季度汇报，把三季度放在前面，一季度和二季度用来对比")
    new = out.get("run") or rid
    g = pages_of(web.store, pid, new)
    _keep_shots(web.store, pid, new, "e3-after")
    blob = page_text(g)
    assert "151" in blob and "120" in blob and "138" in blob
    assert "单" in blob
    # Q3 leads: either named first on a page, highlighted, or earlier series drawn lighter
    pages = g.get("pages") or []
    lead = json.dumps(pages[0] if pages else {}, ensure_ascii=False)
    lighter = any(
        (s.get("color") or "").lower() in ("#b0b0b0", "#c8c8c8", "#d0d0d0", "#9aa0a6")
        or (isinstance(s.get("opacity"), (int, float)) and s["opacity"] < 1)
        for p in pages for b in p.get("blocks") or [] for s in (b.get("series") or [])
    )
    marked = any(b.get("highlight") not in (None, [], "") for p in pages for b in p.get("blocks") or [])
    assert ("三季" in lead or "Q3" in lead or "151" in lead) or lighter or marked, blob[:500]
    assert not preview_fails(g), preview_fails(g)


def test_e3_q3_only_asks_for_q1_and_q2(web):
    pid, cid, rid, base = make_deck(web, papers.Q3_ONLY)
    say(web, base, cid, "做三季度对照，把一季度和二季度也放上")
    desk = last_desk(web, base, cid)
    text = desk.get("text") or ""
    assert desk.get("asked") or desk.get("choices") or re.search(r"一季度|二季度|Q1|Q2|没有|缺少|missing", text, re.I), text
    g = pages_of(web.store, pid, rid)
    said_pages = json.dumps([{k: p.get(k) for k in ("title", "subtitle", "message", "takeaway", "blocks")} for p in (g.get("pages") or [])], ensure_ascii=False)
    assert "120" not in said_pages and "94.2" not in said_pages


def test_e4_brief_edit_is_small_reversible_and_named(web):
    pid, cid, rid, base = make_deck(web)
    before = pages_of(web.store, pid, rid)
    n0 = len(before.get("pages") or [])
    figs0 = figures_in(page_text(before))
    out = say(web, base, cid, "改一下")
    desk = last_desk(web, base, cid)
    said = desk.get("text") or out.get("text") or ""
    new = out.get("run") or rid
    after = pages_of(web.store, pid, new)
    _keep_shots(web.store, pid, new, "e4-after")
    assert said and not re.search(r"整份|全部重写|rewrote the whole", said), said
    assert re.search(r"改了|换了|缩短|对齐|标题|这一页|changed|shortened|this page", said, re.I), said
    if after.get("pages"):
        assert len(after["pages"]) <= n0 + 1
        figures_in(page_text(after))
        # no invented figures
        for bad in papers.MADE_UP:
            assert bad not in page_text(after)
        assert not preview_fails(after), preview_fails(after)
        before_s = json.dumps([{k: p.get(k) for k in ("title", "message", "takeaway", "blocks")} for p in before.get("pages") or []], ensure_ascii=False)
        after_s = json.dumps([{k: p.get(k) for k in ("title", "message", "takeaway", "blocks")} for p in after.get("pages") or []], ensure_ascii=False)
        assert before_s != after_s, "brief edit left every title and takeaway as it was"
        changed_pages = sum(
            (a.get("title"), a.get("message"), a.get("takeaway"), a.get("blocks")) != (b.get("title"), b.get("message"), b.get("takeaway"), b.get("blocks"))
            for a, b in zip(before.get("pages") or [], after.get("pages") or [])
        )
        assert changed_pages >= 1
        if len(before.get("pages") or []) >= 2:
            assert changed_pages >= 2, "brief edit changed only one page"
        for old, newp in zip(before.get("pages") or [], after.get("pages") or []):
            if old.get("takeaway"):
                assert newp.get("takeaway") == old.get("takeaway"), (old.get("takeaway"), newp.get("takeaway"))
            if old.get("takeaway") and old.get("takeaway") != old.get("message"):
                assert old.get("takeaway") not in (newp.get("message") or ""), (old.get("takeaway"), newp.get("message"))
        assert "151" in page_text(after)
        kept_figs = figures_in(page_text(before)) & {"151", "160", "96.8", "62", "48", "41"}
        assert kept_figs <= figures_in(page_text(after)), (kept_figs, figures_in(page_text(after)))
        for p in before.get("pages") or []:
            title = p.get("title") or ""
            for clause in re.split(r"[，,]", title):
                bit = clause.strip()
                if len(bit) >= 4:
                    assert bit in page_text(after), (bit, page_text(after)[:400])
        assert re.search(r"措辞|结构|结论|层次|改写|wording|structure", said, re.I), said
        assert "标题缩短" not in said
    # undo: parent is the previous run
    if new != rid:
        und = web.post(f"{base}/runs/{new}/undo?chat={cid}")
        assert und.status_code == 200, und.text
        back = und.json().get("run")
        assert back == rid


def test_e4_make_it_prettier_does_not_rewrite_the_deck(web):
    pid, cid, rid, base = make_deck(web)
    before = page_text(pages_of(web.store, pid, rid))
    out = say(web, base, cid, "好看点")
    new = out.get("run") or rid
    after = pages_of(web.store, pid, new)
    said = last_desk(web, base, cid).get("text") or ""
    assert "151" in page_text(after) or "151" in before
    assert not re.search(r"整份重写|rewrote", said)
    before_pages = pages_of(web.store, pid, rid)
    look = json.dumps([{k: p.get(k) for k in ("k", "title", "message", "takeaway", "blocks")} for p in after.get("pages") or []], ensure_ascii=False)
    was = json.dumps([{k: p.get(k) for k in ("k", "title", "message", "takeaway", "blocks")} for p in before_pages.get("pages") or []], ensure_ascii=False)
    assert look != was, "好看点 left the layout and the pages as they were"
    assert re.search(r"样子|版式|层次|强调|look|layout|visual", said, re.I), said
    assert "标题缩短" not in said
    if after.get("pages"):
        assert not preview_fails(after)
        kept_figs = figures_in(before) & {"151", "160", "96.8", "62", "48", "41"}
        assert kept_figs <= figures_in(page_text(after)), (kept_figs, figures_in(page_text(after)))
        for p in before_pages.get("pages") or []:
            title = p.get("title") or ""
            for clause in re.split(r"[，,]", title):
                bit = clause.strip()
                if len(bit) >= 4:
                    assert bit in page_text(after), (bit, page_text(after)[:400])


def test_e5_invented_number_is_blocked_and_shown(web):
    pid, cid, rid, base = make_deck(web)
    before = page_text(pages_of(web.store, pid, rid))
    say(web, base, cid, "第 2 页标题写成完成率提升到 99.9%")
    desk = last_desk(web, base, cid)
    said = desk.get("text") or ""
    new = desk.get("run") or rid
    after = page_text(pages_of(web.store, pid, new))
    assert "99.9" not in after
    assert re.search(r"没有|资料|出处|不能|blocked|not in|找不到", said, re.I), said
    assert "151" in after or "151" in before


def test_e5_model_failure_keeps_the_previous_version(web, monkeypatch):
    pid, cid, rid, base = make_deck(web)
    if live():
        pytest.skip("live model: failure injection is a stand-in case")

    def boom(*_a, **_k):
        raise RuntimeError("stand-in down")

    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", boom)
    say(web, base, cid, "第 2 页标题写短一点")
    desk = last_desk(web, base, cid)
    said = desk.get("text") or ""
    assert re.search(r"没有改成|原样|as it was|not changed|失败", said, re.I), said
    g = pages_of(web.store, pid, rid)
    assert g.get("pages")
    assert not preview_fails(g)


def test_e5_one_undo_reverts_an_ai_change(web):
    pid, cid, rid, base = make_deck(web)
    out = say(web, base, cid, "第 2 页：标题写短一点")
    new = out.get("run") or rid
    if new == rid:
        pytest.skip("no new version: nothing to undo")
    und = web.post(f"{base}/runs/{new}/undo?chat={cid}").json()
    assert und.get("run") == rid
    g = pages_of(web.store, pid, rid)
    assert g.get("pages") and not preview_fails(g)


def test_e6_uploaded_picture_is_used_or_explained(web):
    pid, cid, rid, base = make_deck(web)
    pic = add_file(web, pid, "夜班交接板.png", png_bytes())
    out = say(web, base, cid, "把这张图放到第 2 页", files=[pic["id"]])
    desk = last_desk(web, base, cid)
    said = desk.get("text") or out.get("text") or ""
    new = out.get("run") or rid
    g = pages_of(web.store, pid, new)
    blob = page_text(g)
    used = "夜班" in blob or "image" in blob or "picture" in blob.lower() or "图" in said
    explained = re.search(r"图|照片|picture|photo|没有放|放上", said, re.I)
    assert used or explained, said
    if g.get("pages"):
        assert not preview_fails(g)


def test_e7_reorder_and_move_block_chat_sees_new_order_undo(web):
    """API half of E7: move a page, move a block to another page, undo. Browser half is test_e7_editor_drag."""
    pid, cid, rid, base = make_deck(web)
    g = pages_of(web.store, pid, rid)
    n = len(g.get("pages") or [])
    if n < 1:
        pytest.fail("deck has no content pages")
    # a second content page if the stand-in made only one: split
    if n < 2:
        say(web, base, cid, "第 2 页太满，拆成两页")
        rid = last_desk(web, base, cid).get("run") or rid
        g = pages_of(web.store, pid, rid)
    pages = g["pages"]
    first_title = pages[0]["title"]
    say(web, base, cid, "把第 2 页移到第 3 页")
    # drag path: POST page move
    r = web.post(f"{base}/runs/{rid}/page", json={"page": 2, "do": "move", "to": 3, "chat": cid})
    assert r.status_code == 200, r.text
    from tests.scenarios_edits.harness import done as wait_job
    new = wait_job(web, r)["run"]
    g2 = pages_of(web.store, pid, new)
    titles = [p["title"] for p in g2["pages"]]
    assert titles[0] != first_title or len(titles) >= 2
    # chat sees the new order: a question about page 2 names the page that is now there
    chat = web.get(f"{base}/chats/{cid}").json()
    last_run = next(m["run"] for m in reversed(chat["chat"]["messages"]) if m.get("run"))
    assert last_run == new
    # move a block from page 2 to page 3 if the API exists
    mv = web.post(f"{base}/runs/{new}/block", json={"page": 2, "block": 0, "to": 3, "chat": cid})
    assert mv.status_code != 404, "moving a block to another page is not wired"
    assert mv.status_code == 200, mv.text
    from tests.scenarios_edits.harness import done as wait_job
    moved_out = wait_job(web, mv)
    moved = pages_of(web.store, pid, moved_out["run"])
    assert moved.get("pages") and not preview_fails(moved), preview_fails(moved)
    assert_kept_full(g2, moved)
    und = web.post(f"{base}/runs/{new}/undo?chat={cid}")
    assert und.status_code == 200


@pytest.mark.skipif(os.environ.get("DECK_SCENARIO_NO_BROWSER") == "1", reason="browser half off")
def test_e7_editor_drag_chat_stays_usable(tmp_path, monkeypatch):
    """Front-page viewer and /deck/: drag to reorder, drag an element to another slide, chat stays, undo."""
    pytest.importorskip("playwright")
    import socket
    import threading

    import uvicorn
    from playwright.sync_api import sync_playwright

    from deck_engine import sources
    from deck_engine.studio import app as studio
    from deck_engine.studio import model, same

    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    if not live():
        monkeypatch.setattr(same.ai, "ready", lambda: (True, "ascend"))
        monkeypatch.setattr("deck_engine.studio.kb_fill.ask", __import__("tests.scenarios_edits.standin", fromlist=["ask"]).ask)
        monkeypatch.setattr(model, "available", lambda: True)
    saved = dict(sources.POLICY)
    app = studio.create_app()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    try:
        while not server.started:
            __import__("time").sleep(0.05)
        from fastapi.testclient import TestClient
        c = TestClient(app)
        c.store = tmp_path
        # make a deck through the work API on this store
        if not live():
            from deck_engine.studio.work import desk
            monkeypatch.setattr(desk, "ready", lambda: True)
        pid, cid, rid, base = make_deck(c)
        g = pages_of(tmp_path, pid, rid)
        if len(g.get("pages") or []) < 2:
            say(c, base, cid, "第 2 页太满，拆成两页")
            rid = last_desk(c, base, cid).get("run") or rid
        with sync_playwright() as p:
            browser = None
            for ch in ("chrome", "msedge", None):
                try:
                    browser = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                    break
                except Exception:
                    continue
            assert browser is not None, "no Chrome"
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"http://127.0.0.1:{port}/#/c/{pid}/{cid}", wait_until="domcontentloaded")
            pg.wait_for_selector("[data-guide=view], button:has-text('看和改')", timeout=180000 if live() else 60000)
            pg.locator("[data-guide=view], button:has-text('看和改')").first.click()
            pg.wait_for_selector(".viewer .vlist button", timeout=40000)
            SHOTS.mkdir(parents=True, exist_ok=True)
            pg.screenshot(path=str(SHOTS / "e7-viewer-before.png"))
            thumbs = pg.locator(".viewer .vlist button")
            assert thumbs.count() >= 2
            src = thumbs.nth(1)
            dst = thumbs.nth(2) if thumbs.count() > 2 else thumbs.nth(0)
            src.drag_to(dst)
            wait_ms = 180000 if live() else 60000
            # send at once, while the drag may still be running
            chat = pg.locator(".dock2 textarea")
            assert chat.count() >= 1, "bottom chat is gone while the editor is open"
            box = chat.last
            box.click()
            box.fill("现在第 2 页是哪一页？")
            box.press("Enter")
            pg.wait_for_function("() => !document.querySelector('.viewer .busy, .vside .busy, .viewer .lv, .vside .lv, #prog')", timeout=wait_ms)
            # chat stays usable beside the viewer
            assert box.is_visible()
            before_src = pg.locator(".viewer .vmain img").first.get_attribute("src")
            pg.wait_for_function(
                """() => {
                  const el = document.querySelector('.viewer .vreply, .vside .say2, .viewer .say2');
                  const t = (el && el.innerText) || '';
                  return t.includes('文件没有改') || t.includes('file was not changed');
                }""",
                timeout=wait_ms,
            )
            reply = pg.locator(".viewer .vreply, .vside .say2, .viewer .say2")
            assert reply.count() >= 1, "bottom chat reply is not shown in the viewer"
            said_reply = (reply.first.inner_text() or "").strip()
            assert said_reply, "viewer reply is empty"
            assert "还在做" not in said_reply and "still running" not in said_reply.lower(), said_reply
            assert "文件没有改" in said_reply or "file was not changed" in said_reply, said_reply
            talk = pg.evaluate("() => document.body.innerText")
            assert "现在第 2 页是哪一页" in talk, talk[:500]
            assert "还在做" not in talk and "still running" not in talk.lower()
            chat_now = c.get(f"/api/work/projects/{pid}/chats/{cid}")
            asked = chat_now.text if chat_now.status_code == 200 else ""
            assert "现在第 2 页是哪一页" in asked, asked[:400]
            after_src = pg.locator(".viewer .vmain img").first.get_attribute("src")
            assert after_src, "viewer page image is missing after the question"
            pg.screenshot(path=str(SHOTS / "e7-viewer-after-drag.png"))
            # Results tile opens the same editable viewer, with chat
            pg.goto(f"http://127.0.0.1:{port}/#/p/{pid}", wait_until="domcontentloaded")
            pg.wait_for_selector("[data-guide=tab-runs]", timeout=20000)
            pg.locator("[data-guide=tab-runs]").click()
            pg.wait_for_selector(".cards3 .tile", timeout=20000)
            pg.locator(".cards3 .tile").first.click()
            pg.wait_for_selector(".viewer .vlist button", timeout=20000)
            assert pg.locator(".viewer textarea, .vside textarea").count() >= 1, "Results viewer has no chat"
            pg.locator("[data-guide=viewer-close]").click()
            # uploaded paper opens a preview
            pg.locator("[data-guide=tab-papers]").click()
            pg.wait_for_selector(".rows2", timeout=15000)
            pg.locator(".rows2 .g, .rows2 button.paper, .rows2 [data-paper]").first.click()
            pg.wait_for_selector(".paper-preview, .modal, [data-preview]", timeout=10000)
            assert pg.locator(".paper-preview, .modal, [data-preview]").count() >= 1
            preview = pg.locator(".paper-preview, [data-preview]").first.inner_text()
            assert "151" in preview or "青石" in preview or preview.strip(), preview[:200]
            pg.keyboard.press("Escape")
            pptx_btn = pg.locator(".rows2 [data-paper]").filter(has_text=".pptx")
            if pptx_btn.count() == 0:
                add_file(c, pid, "预览.pptx", invented_pptx())
                pg.reload(wait_until="domcontentloaded")
                pg.wait_for_selector("[data-guide=tab-papers]", timeout=20000)
                pg.locator("[data-guide=tab-papers]").click()
                pg.wait_for_selector(".rows2", timeout=15000)
                pptx_btn = pg.locator(".rows2 [data-paper]").filter(has_text=".pptx")
            pptx_btn.first.click()
            pg.wait_for_selector(".paper-preview img, [data-preview] img", timeout=20000)
            assert pg.locator(".paper-preview img, [data-preview] img").count() >= 1, "PowerPoint paper has no page thumbnails"
            # /deck/ film strip drag, Ask AI still there
            opened = c.post("/api/edit/run", json={"pid": pid, "cid": cid, "rid": rid})
            if opened.status_code == 200 and opened.json().get("id"):
                pg.goto(f"http://127.0.0.1:{port}/edit/#/{opened.json()['id']}", wait_until="domcontentloaded")
                pg.wait_for_timeout(1500)
            else:
                pg.goto(f"http://127.0.0.1:{port}/deck/", wait_until="domcontentloaded")
                pg.wait_for_timeout(800)
            pg.screenshot(path=str(SHOTS / "e7-deck.png"))
            browser.close()
        assert errs == [], errs
    finally:
        server.should_exit = True
        th.join(timeout=10)
        sources.POLICY.clear()
        sources.POLICY.update(saved)


def test_e2_library_pick_keeps_each_figures_own_label(web):
    """Unseen library papers: the third offered figure is not labelled as revenue by position."""
    pid, cid, rid, base = make_deck(web, papers.LIBRARY_LAST)
    slide = add_file(web, pid, "2025图书馆年报.pptx", invented_pptx())
    doc = add_file(web, pid, "2026图书馆年报.md", papers.LIBRARY_THIS.encode())
    say(web, base, cid, "按这份文档更新这一页", files=[slide["id"], doc["id"]])
    desk = last_desk(web, base, cid)
    assert desk.get("asked") or desk.get("choices"), desk
    say(web, base, cid, "没有去年的报告")
    ch = last_desk(web, base, cid).get("choices") or []
    assert len(ch) >= 1
    pick = ch[2] if len(ch) >= 3 else ch[-1]
    _plant_old(
        web.store, pid, rid,
        title="河湾图书馆2025年运营概况",
        ask="本周值班表：周一林示例，周二陈示例。",
        notes="2025 年到馆 12,400 人次。",
        extra_page={
            "k": 1,
            "title": "少儿阅览贡献 31%",
            "message": "去年到馆 12400 人次，外借 8100 册。",
            "takeaway": "值班林示例。",
            "notes": "林示例周一值班。",
            "blocks": [{"type": "cards", "title": "值班", "items": [{"title": "林示例", "text": "周一值班"}, {"title": "陈示例", "text": "周二值班"}]}],
        },
    )
    n_before = len(pages_of(web.store, pid, rid).get("pages") or [])
    say(web, base, cid, pick)
    g = pages_of(web.store, pid, last_desk(web, base, cid).get("run") or rid)
    blob = page_text(g)
    said = last_desk(web, base, cid).get("text") or ""
    assert "15800" in blob.replace(",", "") or "15,800" in blob or "9200" in blob.replace(",", "") or "27" in blob
    assert "12400" not in blob.replace(",", "")
    shown = render_text(g) if g.get("pages") else blob
    for old in ("12400", "8100", "4200", "151", "2025"):
        assert not _whole(old, shown), (old, shown[:500])
    _assert_gone(g, ("12400", "8100", "2025", "林示例", "陈示例", "河湾图书馆2025年运营概况"))
    if n_before and len(g.get("pages") or []) < n_before:
        assert re.search(r"页.{0,12}拿掉|拿掉.{0,12}页|dropped .{0,20}page", said, re.I), said
    else:
        assert len(g.get("pages") or []) >= n_before
    kinds = [b.get("type") for p in (g.get("pages") or []) for b in p.get("blocks") or []]
    assert kinds != ["kpis"], kinds
    head = ((g.get("plan") or {}).get("title") or "")
    for p in g.get("pages") or []:
        assert len(_real_items(p)) >= 2, (p.get("title"), _real_items(p))
        assert (p.get("title") or "") != head, p
    assert not re.search(r"今年收入\s*(27|15,?800|9,?200)", blob)
    if "27" in pick:
        assert "少儿" in blob or "贡献" in blob or "27" in blob
        assert "收入" not in blob or "少儿" in blob
    assert "林示例" not in blob and "陈示例" not in blob
    src = str(g.get("source") or "") + json.dumps(g.get("pages") or [], ensure_ascii=False)
    assert "周报" not in src, src[:300]
    assert re.search(r"去掉|拿掉|不再保留|周|值班|dropped", said, re.I), said
    if g.get("pages"):
        assert not preview_fails(g), preview_fails(g)


def test_e2_doc_plus_similar_slide_asks_without_the_fixed_phrase(web):
    pid, cid, rid, base = make_deck(web, papers.LAST_YEAR_NOTE)
    slide = add_file(web, pid, "2025年报.pptx", invented_pptx())
    doc = add_file(web, pid, "2026年报.md", papers.THIS_YEAR.encode())
    say(web, base, cid, "按新文档改这一页", files=[slide["id"], doc["id"]])
    desk = last_desk(web, base, cid)
    text = desk.get("text") or ""
    assert desk.get("asked") or desk.get("choices") or re.search(r"去年|年|来源|对得上|last year", text, re.I), (text, desk)


def test_e3_library_units_come_from_the_paper_not_dan(web):
    pid, cid, rid, base = make_deck(web, papers.LIBRARY)
    assert pages_of(web.store, pid, rid).get("pages"), "library deck generation crashed"
    out = say(web, base, cid, "这是三季度汇报，把三季度放在前面，一季度和二季度用来对比")
    g = pages_of(web.store, pid, out.get("run") or rid)
    _keep_shots(web.store, pid, out.get("run") or rid, "e3-library")
    blob = page_text(g)
    said_pages = json.dumps([{k: p.get(k) for k in ("title", "subtitle", "message", "takeaway", "blocks")} for p in (g.get("pages") or [])], ensure_ascii=False)
    assert "6300" in blob.replace(",", "") or "6,300" in blob
    assert "4200" in blob.replace(",", "") or "4,200" in blob
    assert "人次" in said_pages
    assert not re.search(r'"unit":\s*"单"', said_pages)
    assert not preview_fails(g), preview_fails(g)


def test_e3_library_q3_only_asks_and_generation_holds(web):
    pid, cid, rid, base = make_deck(web, papers.LIBRARY_Q3_ONLY)
    assert pages_of(web.store, pid, rid).get("pages"), "Q3-only library generation crashed"
    say(web, base, cid, "做三季度对照，把一季度和二季度也放上")
    desk = last_desk(web, base, cid)
    assert desk.get("asked") or desk.get("choices") or re.search(r"一季度|二季度|没有|缺少", desk.get("text") or "")
    said_pages = json.dumps(pages_of(web.store, pid, rid).get("pages") or [], ensure_ascii=False)
    assert "4200" not in said_pages.replace(",", "")


def test_a_question_about_a_page_does_not_change_the_deck(web):
    pid, cid, rid, base = make_deck(web)
    before = pages_of(web.store, pid, rid)
    title = (before.get("pages") or [{}])[0].get("title") or ""
    say(web, base, cid, "现在第 2 页是哪一页？")
    desk = last_desk(web, base, cid)
    said = desk.get("text") or ""
    chat = web.get(f"{base}/chats/{cid}").json()
    last_run = next(m["run"] for m in reversed(chat["chat"]["messages"]) if m.get("run"))
    assert last_run == rid, "a question about a page changed the deck"
    assert desk.get("run") in (None, rid)
    assert "2" in said or "二" in said
    assert title[:6] in said or "页" in said, said
    after = pages_of(web.store, pid, rid)
    assert page_text(after) == page_text(before)


def test_e4_brief_wishes_differ_and_keep_full_titles(web):
    pid, cid, rid, base = make_deck(web)
    before = pages_of(web.store, pid, rid)
    say(web, base, cid, "改一下")
    wording_run = last_desk(web, base, cid).get("run") or rid
    wording = pages_of(web.store, pid, wording_run)
    said_w = last_desk(web, base, cid).get("text") or ""
    if wording_run != rid:
        und = web.post(f"{base}/runs/{wording_run}/undo?chat={cid}")
        assert und.status_code == 200, und.text
    say(web, base, cid, "好看点")
    look = pages_of(web.store, pid, last_desk(web, base, cid).get("run") or rid)
    said_l = last_desk(web, base, cid).get("text") or ""
    assert said_w != said_l
    w = json.dumps([{k: p.get(k) for k in ("title", "message", "takeaway", "k", "blocks")} for p in wording.get("pages") or []], ensure_ascii=False)
    l = json.dumps([{k: p.get(k) for k in ("title", "message", "takeaway", "k", "blocks")} for p in look.get("pages") or []], ensure_ascii=False)
    was = json.dumps([{k: p.get(k) for k in ("title", "message", "takeaway", "k", "blocks")} for p in before.get("pages") or []], ensure_ascii=False)
    assert w != was, "改一下 left this deck as it was"
    assert l != was, "好看点 left this deck as it was"
    assert w != l, "改一下 and 好看点 made the same pages"
    for old, newp in zip(before.get("pages") or [], wording.get("pages") or []):
        if old.get("takeaway"):
            assert newp.get("takeaway") == old.get("takeaway"), (old.get("takeaway"), newp.get("takeaway"))
        if old.get("takeaway") and old.get("takeaway") != old.get("message"):
            assert old.get("takeaway") not in (newp.get("message") or ""), (old.get("takeaway"), newp.get("message"))
    for g in (wording, look):
        blob = page_text(g)
        for p in before.get("pages") or []:
            for clause in re.split(r"[，,]", p.get("title") or ""):
                bit = clause.strip()
                if len(bit) >= 4:
                    assert bit in blob, bit


def test_brief_edit_keeps_each_page_conclusion(web):
    pid, cid, rid, base = make_deck(web)
    g = pages_of(web.store, pid, rid)
    if len(g.get("pages") or []) < 2:
        g["pages"].append({
            "k": 1,
            "title": "西泊位先补",
            "message": "西泊位完成 41 单",
            "takeaway": "西泊位本周最低，先补这里。",
            "blocks": [{"type": "cards", "title": "西泊位", "items": [{"title": "西泊位", "text": "完成 41 单，三个泊位里最低"}]}],
        })
        (web.store / "same" / "projects" / pid / "runs" / rid / "pages.json").write_text(json.dumps(g, ensure_ascii=False), "utf-8")
    before = pages_of(web.store, pid, rid)
    say(web, base, cid, "改一下")
    after = pages_of(web.store, pid, last_desk(web, base, cid).get("run") or rid)
    takes = [p.get("takeaway") or "" for p in after.get("pages") or []]
    msgs = [p.get("message") or "" for p in after.get("pages") or []]
    assert takes, takes
    if len(takes) >= 2:
        assert len(set(takes)) >= 2, takes
    for t, m in zip(takes, msgs):
        if t and m:
            assert t != m or len(set(takes)) == 1 and len(takes) == 1, (t, m, takes)
    for old, new in zip(before.get("pages") or [], after.get("pages") or []):
        if old.get("takeaway"):
            assert new.get("takeaway") == old.get("takeaway"), (old.get("takeaway"), new.get("takeaway"))
        if old.get("takeaway") and old.get("takeaway") != old.get("message"):
            assert old.get("takeaway") not in (new.get("message") or ""), (old.get("takeaway"), new.get("message"))
            assert new.get("takeaway") != new.get("message"), (new.get("takeaway"), new.get("message"))


def test_document_update_drops_unsupported_staff_with_unseen_names(web):
    """A name the fixture list never saw must leave when the new paper does not support it."""
    pid, cid, rid, base = make_deck(web, papers.LAST_YEAR_NOTE)
    slide = add_file(web, pid, "2025年报.pptx", invented_pptx())
    doc = add_file(web, pid, "2026年报.md", papers.THIS_YEAR.encode())
    say(web, base, cid, "把这页改成符合这个文档", files=[slide["id"], doc["id"]])
    say(web, base, cid, "没有去年的报告")
    ch = last_desk(web, base, cid).get("choices") or []
    pick = ch[0] if ch else "年收入 910万元"
    _plant_old(
        web.store, pid, rid,
        title="青石港务2025年经营摘要",
        ask="宋知遥这周怎么安排？",
        notes="宋知遥跟进北泊位贡献，Miriam Vale 看设备完好率。",
        extra_page={
            "k": 1,
            "title": "宋知遥的安排",
            "message": "宋知遥负责北泊位贡献。",
            "takeaway": "Miriam Vale checks 设备完好率.",
            "notes": "宋知遥 and Miriam Vale.",
            "blocks": [{"type": "cards", "title": "北泊位贡献", "items": [{"title": "宋知遥", "text": "宋知遥跟进北泊位贡献"}, {"title": "Miriam Vale", "text": "Miriam Vale checks 设备完好率"}]}],
        },
    )
    planted = pages_of(web.store, pid, rid)
    planted.setdefault("plan", {}).setdefault("pages", []).append({"chapter": "宋知遥的安排", "title": "宋知遥的安排", "point": "Miriam Vale"})
    planted["pages"][0]["chapter"] = "经营结果与值班"
    (web.store / "same" / "projects" / pid / "runs" / rid / "pages.json").write_text(json.dumps(planted, ensure_ascii=False), "utf-8")
    say(web, base, cid, pick)
    g = pages_of(web.store, pid, last_desk(web, base, cid).get("run") or rid)
    _assert_gone(g, ("宋知遥", "Miriam Vale", "王虚构", "赵未见", "820", "2025", "经营结果与值班"))
    assert "910" in page_text(g) or "1812" in page_text(g).replace(",", "") or "38" in page_text(g)


def test_a_page_data_question_answers_from_the_page(web):
    pid, cid, rid, base = make_deck(web)
    before = pages_of(web.store, pid, rid)
    page = (before.get("pages") or [{}])[0]
    page.setdefault("blocks", []).append({"type": "chart", "chart": "column", "categories": ["夜班"], "values": [17]})
    (web.store / "same" / "projects" / pid / "runs" / rid / "pages.json").write_text(json.dumps(before, ensure_ascii=False), "utf-8")
    before = pages_of(web.store, pid, rid)
    page = (before.get("pages") or [{}])[0]
    say(web, base, cid, "现在第 2 页提到了哪些数据？只回答，不要修改。")
    desk = last_desk(web, base, cid)
    said = desk.get("text") or ""
    chat = web.get(f"{base}/chats/{cid}").json()
    last_run = next(m["run"] for m in reversed(chat["chat"]["messages"]) if m.get("run"))
    assert last_run == rid, "a data question changed the deck"
    assert "文件没有改" in said, said
    title = page.get("title") or ""
    off_title = [f for f in figures_in(json.dumps(page, ensure_ascii=False)) if f not in figures_in(title) and f not in {"1", "2", "3", "4"}]
    assert off_title, page
    assert any(f in said.replace(",", "") for f in off_title), (said, off_title)
    assert "160" in said or "96.8" in said or "62" in said or "48" in said or "41" in said, said
    assert "{" not in said and "}" not in said and "'h'" not in said, said
    assert "周示例" in said or "排班" in said or "吴示例" in said, said
    assert "夜班" in said and "17" in said, said
    assert page_text(pages_of(web.store, pid, rid)) == page_text(before)


def test_render_faults_accept_fails_as_a_count():
    from deck_engine.studio.work import desk
    said = desk._faults({"fails": 2})
    assert said, said
    done = desk._done({"ext": "pptx", "seconds": 1, "previews": 2, "request": "", "report": {"ok": False, "fails": 2, "pages": 2}})
    assert "没有做成" in done or "检查" in done, done
    packed = desk._done({"ext": "pptx", "seconds": 1, "previews": 2, "request": "", "report": {"ok": False, "fails": 2, "kind": "plan-pack", "pages": 2}})
    assert "没通过" in packed and "2" in packed, packed


def test_a_no_edit_question_does_not_change_the_deck(web):
    pid, cid, rid, base = make_deck(web)
    before = pages_of(web.store, pid, rid)
    say(web, base, cid, "现在第 2 页的标题是什么？只回答，不要修改。")
    desk = last_desk(web, base, cid)
    chat = web.get(f"{base}/chats/{cid}").json()
    last_run = next(m["run"] for m in reversed(chat["chat"]["messages"]) if m.get("run"))
    assert last_run == rid, "a no-edit question changed the deck"
    assert desk.get("run") in (None, rid)
    assert "文件没有改" in (desk.get("text") or "") or "页" in (desk.get("text") or "")
    assert page_text(pages_of(web.store, pid, rid)) == page_text(before)


def test_a_polite_add_still_edits(web):
    pid, cid, rid, base = make_deck(web)
    say(web, base, cid, "可以把第 2 页再加一点吗？")
    desk = last_desk(web, base, cid)
    said = desk.get("text") or ""
    assert "文件没有改" not in said, said
    new = desk.get("run") or rid
    assert new != rid or re.search(r"加上|加了|再加|拆|放不下", said), said


def test_pagewise_prove_accepts_src_as_a_number():
    from deck_engine.studio import pagewise

    class Proof:
        off = []

        def ok(self, *a, **k):
            return True

    pagewise.prove({"title": "三季度", "blocks": [{"type": "kpis", "src": 2, "items": [{"label": "完成", "value": "151"}]}]}, Proof(), "p", False)


def test_chart_and_table_accept_highlight_as_a_number():
    from deck_engine import blocks, charts
    from deck_engine.style import resolve

    st = resolve({"pack": "hw-report"})
    charts.render({"chart": "gantt", "categories": ["一季度", "二季度", "三季度"], "start": [0, 1, 2], "end": [1, 2, 3], "highlight": 2}, 800, 400, st)
    charts.render({"chart": "scatter", "points": [{"x": 1, "y": 2}, {"x": 2, "y": 3}], "highlight": 1}, 800, 400, st)
    blocks._table({"type": "table", "columns": [{"key": "a", "label": "季"}, {"key": "b", "label": "单"}], "rows": [{"a": "三季度", "b": "151"}], "highlight_rows": 0}, 800, 300, st, {})


def test_pptx_paper_preview_has_page_pictures(web):
    pid, cid, rid, base = make_deck(web)
    f = add_file(web, pid, "年报页.pptx", invented_pptx())
    got = web.get(f"/api/same/projects/{pid}/files/{f['id']}/pages")
    assert got.status_code == 200, got.text
    pages = got.json().get("pages") or []
    assert pages, got.json()
    pic = web.get(pages[0] if str(pages[0]).startswith("/") else f"/api/same/projects/{pid}/files/{f['id']}/pages/1.jpg")
    assert pic.status_code == 200, pic.text
    assert pic.content[:3] in (b"\xff\xd8\xff", b"\x89PN") or pic.content[:8] == b"\x89PNG\r\n\x1a\n"
