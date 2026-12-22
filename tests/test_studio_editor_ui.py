"""The editor in a real browser: the studio served on a free port, a template deck (fictional data),
then the page driven like a person: free layout, drag with guides, undo, animate, save. No page errors."""
import socket
import threading
import time

import pytest

from deck_engine import sources
from deck_engine.studio import model


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_editor_in_the_browser(tmp_path, monkeypatch, policy):
    import uvicorn
    from fastapi.testclient import TestClient
    from playwright.sync_api import sync_playwright

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    saved = dict(sources.POLICY)
    app = studio.create_app()
    port = _port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    try:
        c = TestClient(app)
        r = c.post("/api/templates/hr-attrition", json={"generate": True}).json()
        for _ in range(300):
            j = c.get(f"/api/jobs/{r['job']}").json()
            if j["status"] != "running":
                break
            time.sleep(0.4)
        assert j["status"] == "done", j
        first = j["result"]["deck"]
        while not server.started:
            time.sleep(0.05)
        with sync_playwright() as p:
            browser = None
            for ch in ("chrome", "msedge", None):
                try:
                    browser = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                    break
                except Exception:
                    continue
            assert browser is not None, "no Chrome, Edge or Playwright Chromium"
            pg = browser.new_page(viewport={"width": 1500, "height": 900})
            pg.route("**/fonts.googleapis.com/**", lambda route: route.abort())
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"http://127.0.0.1:{port}/deck/#/p/{r['id']}/deck", wait_until="domcontentloaded")
            pg.wait_for_selector(".ed-stage:not(.sk) .ed-bg", timeout=30000)
            pg.evaluate("ED.autosave = false")
            pg.keyboard.press("PageDown")
            pg.wait_for_function("S.slide === 1")
            pg.wait_for_selector(".ed-stage .eo")
            # the laid-out slide: title, message and blocks are selectable
            targets = pg.eval_on_selector_all(".ed-stage .eo", "els => els.map(e => e.dataset.t)")
            assert "title" in targets and any(t.startswith("blocks[") for t in targets)
            # free layout: one box per part, at the places they render
            pg.click(".rbody .rb:has-text('Free layout')")
            pg.wait_for_selector(".ed-stage .eb")
            n = pg.evaluate("edSlide().boxes.length")
            assert pg.evaluate("edSlide().layout") == "canvas" and n == len(targets) + 1   # + the source line
            # drag a box: it moves, snapping draws a guide, undo puts it back
            y0 = pg.evaluate("edSlide().boxes[1].y")
            bb = pg.query_selector(".ed-stage .eb[data-t='boxes[1]']").bounding_box()
            pg.mouse.move(bb["x"] + 30, bb["y"] + 10)
            pg.mouse.down()
            for k in range(1, 10):
                pg.mouse.move(bb["x"] + 30, bb["y"] + 10 + k * 2)
                time.sleep(0.02)
            pg.mouse.up()
            pg.wait_for_function(f"edSlide().boxes[1].y !== {y0}")
            pg.keyboard.press("Control+z")
            assert pg.evaluate("edSlide().boxes[1].y") == y0
            pg.keyboard.press("Control+y")
            assert pg.evaluate("edSlide().boxes[1].y") != y0
            pg.keyboard.press("Control+z")   # leave it where it was: the moved message box sits on the KPI row (text_overlap)
            assert pg.evaluate("edSlide().boxes[1].y") == y0
            # select the title box, animate it, add a transition; both are in the spec
            pg.click(".ed-stage .eb[data-t='boxes[0]']")
            pg.click(".rtabs button:has-text('Animations')")
            pg.click(".rbody .rb:has-text('Fly in')")
            pg.click(".rtabs button:has-text('Transitions')")
            pg.click(".rbody .rb:has-text('Push')")
            assert pg.evaluate("edSlide().animations[0].target") == "boxes[0]"
            assert pg.evaluate("edSlide().transition.kind") == "push"
            # save: one patch, a new checked version that carries all of it
            pg.keyboard.press("Escape")
            pg.keyboard.press("Control+s")
            pg.wait_for_function(f"ED.did !== '{first}' && !ED.saving && !ED.pending.length", timeout=120000)
            did = pg.evaluate("ED.did")
            browser.close()
        spec = c.get(f"/api/decks/{did}/spec").json()["spec"]["slides"][1]
        assert spec["layout"] == "canvas" and spec["animations"][0]["effect"] == "fly" and spec["transition"]["kind"] == "push"
        d = c.get(f"/api/decks/{did}").json()
        assert d["parent"] == first and d["fails"] == 0, d["slides"][1]["issues"]
        assert errs == [], errs
    finally:
        server.should_exit = True
        th.join(timeout=10)
        sources.POLICY.clear()
        sources.POLICY.update(saved)
