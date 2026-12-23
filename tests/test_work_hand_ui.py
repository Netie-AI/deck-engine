"""The viewer of the front page in a real browser: type a figure, save, another layout, move, undo. No page errors."""
import json
import os
import socket
import threading
import time

from deck_engine.studio.work import desk


def test_a_finished_deck_is_changed_on_the_screen(tmp_path, monkeypatch):
    import uvicorn
    from playwright.sync_api import sync_playwright

    from deck_engine.studio import app as studio, same
    from pathlib import Path
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    app = studio.create_app()
    spec = json.loads((Path(__file__).parents[1] / "examples" / "hw-business-review.json").read_text("utf-8"))
    spec["slides"] = spec["slides"][:5]
    ch = desk.new_chat(tmp_path)
    pid, cid = ch["pid"], ch["cid"]
    desk.finished(tmp_path, pid, cid, spec, Path(__file__).parents[1] / "examples", "show me")
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    shot = os.environ.get("HAND_SHOTS")
    runs = lambda: same.view(tmp_path, pid)["runs"]      # noqa: E731
    try:
        while not server.started:
            time.sleep(.1)
        with sync_playwright() as p:
            b = next(x for x in (_try(p, c) for c in ("chrome", "msedge", None)) if x)
            page = b.new_page(viewport={"width": 1440, "height": 860})
            wrong = []
            page.on("pageerror", lambda e: wrong.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/#/c/{pid}/{cid}")
            page.locator(".thumbs button").nth(2).click()
            page.locator(".tools button").first.wait_for()
            if shot:
                page.screenshot(path=f"{shot}/1-tools.png")

            def act(click):
                n = len(runs())
                click()
                for _ in range(600):
                    if len(runs()) > n:
                        break
                    page.wait_for_timeout(100)
                assert len(runs()) == n + 1
                page.locator(".tools button").first.wait_for(timeout=60000)
            page.locator(".tools button").nth(0).click()
            page.locator(".savebar").wait_for()
            if shot:
                page.screenshot(path=f"{shot}/2-edit.png")
            line = page.locator(".lines .field").first
            line.fill("Typed on the screen 4321")
            act(lambda: page.locator(".savebar .primary").click())
            if shot:
                page.screenshot(path=f"{shot}/3-saved.png")
            new = max(runs(), key=lambda r: r["at"])
            got = (tmp_path / "same" / "projects" / pid / "runs" / new["id"] / "spec.json").read_text("utf-8")
            assert "Typed on the screen 4321" in got
            act(lambda: page.locator(".tools button").nth(1).click())            # another layout
            assert page.locator(".vlist button.on .no").inner_text() == "3"
            act(lambda: page.locator(".tools button").nth(3).click())            # up
            assert page.locator(".vlist button.on .no").inner_text() == "2"
            n = len(runs())
            page.locator(".viewer .head2 button").first.click()                  # undo
            page.wait_for_timeout(1500)
            assert len(runs()) == n and page.locator(".tools").count() == 1
            if shot:
                page.screenshot(path=f"{shot}/4-undone.png")
            page.set_viewport_size({"width": 420, "height": 860})
            assert page.evaluate("document.documentElement.scrollWidth") <= 421
            assert not wrong, wrong
            b.close()
    finally:
        server.should_exit = True


def _try(p, channel):
    try:
        return p.chromium.launch(channel=channel) if channel else p.chromium.launch()
    except Exception:
        return None
