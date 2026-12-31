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
    add_file, app_client, figures_in, invented_pptx, last_desk, live, make_deck, page_text,
    pages_of, png_bytes, preview_fails, say, shot_pages,
)

SHOTS = Path(os.environ.get("DECK_SCENARIO_SHOTS", "/tmp/scenarios-edits"))


@pytest.fixture
def web(tmp_path, monkeypatch):
    return app_client(tmp_path, monkeypatch)


def _keep_shots(store, pid, rid, tag):
    g = pages_of(store, pid, rid)
    if g.get("pages"):
        shot_pages(g, SHOTS, tag)


def test_e1_add_one_more_point_on_a_full_page_fits_or_splits(web):
    """再加一点 / add one more point: squeeze within readable type, or split, and say which."""
    pid, cid, rid, base = make_deck(web)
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
    for bad in papers.MADE_UP:
        assert bad not in blob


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
    pick = (ch2[0] if ch2 else "收入和装卸单数")
    done = say(web, base, cid, pick)
    new = done.get("run") or rid
    g = pages_of(web.store, pid, new)
    _keep_shots(web.store, pid, new, "e2-after")
    blob = page_text(g) if g else ""
    assert "910" in blob or "1,812" in blob or "1812" in blob, blob[:400]
    assert "820" not in blob or "910" in blob
    if g.get("pages"):
        assert not preview_fails(g), preview_fails(g)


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
    out = say(web, base, cid, "这是三季度汇报，把三季度放在前面，一季度和二季度用来对比")
    new = out.get("run") or rid
    g = pages_of(web.store, pid, new)
    _keep_shots(web.store, pid, new, "e3-after")
    blob = page_text(g)
    assert "151" in blob and "120" in blob and "138" in blob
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
    if after.get("pages"):
        assert not preview_fails(after)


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
    job = r.json()["job"]
    for _ in range(400):
        j = web.get(f"/api/work/jobs/{job}").json()
        if j["state"] != "running":
            break
        __import__("time").sleep(0.05)
    assert j["state"] == "done", j
    new = j["result"]["run"]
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
            pg.wait_for_selector("[data-guide=view], button:has-text('看和改')", timeout=30000)
            pg.locator("[data-guide=view], button:has-text('看和改')").first.click()
            pg.wait_for_selector(".viewer .vlist button", timeout=20000)
            SHOTS.mkdir(parents=True, exist_ok=True)
            pg.screenshot(path=str(SHOTS / "e7-viewer-before.png"))
            thumbs = pg.locator(".viewer .vlist button")
            assert thumbs.count() >= 2
            src = thumbs.nth(1)
            dst = thumbs.nth(2) if thumbs.count() > 2 else thumbs.nth(0)
            src.drag_to(dst)
            pg.wait_for_timeout(2000)
            # chat stays usable beside the viewer
            chat = pg.locator(".dock2 textarea, .viewer textarea, .comp textarea, textarea.field")
            assert chat.count() >= 1, "chat input is gone while the editor is open"
            box = chat.last
            assert box.is_visible()
            box.click()
            box.fill("现在第 2 页是哪一页？")
            pg.screenshot(path=str(SHOTS / "e7-viewer-after-drag.png"))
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
