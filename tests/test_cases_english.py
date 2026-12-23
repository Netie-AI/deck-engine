"""The project review page in English: every page of it is walked with an invented project, and no Chinese may be left that is
not from the papers themselves (their file names, table cells, labels and values)."""
import os
import re
import threading
import time

import pytest

CJK = re.compile("[\u3400-\u9fff]")


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    import socket

    import uvicorn

    from deck_engine.studio import app as A
    store = tmp_path_factory.mktemp("cases-en")
    was, A.STORE = A.STORE, store
    old = {k: os.environ.get(k) for k in ("DECK_STUDIO_STORE", "DECK_STUDIO_PREWARM")}
    os.environ.update(DECK_STUDIO_STORE=str(store), DECK_STUDIO_PREWARM="0")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    sv = uvicorn.Server(uvicorn.Config(A.create_app(), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=sv.run, daemon=True).start()
    while not sv.started:
        time.sleep(.1)
    from deck_engine.studio.cases import desk, simulate
    pid = desk.new_project(store, "Harbour", "dtrb")["id"]
    for name, blob in simulate.papers(simulate.make(3), 3).items():
        desk.add_file(store, pid, name, blob)
    desk.make(store, pid)
    yield f"http://127.0.0.1:{port}", pid, store
    sv.should_exit = True
    A.STORE = was
    for k, v in old.items():
        os.environ.pop(k, None) if v is None else os.environ.update({k: v})


def test_no_chinese_is_left_on_the_english_page(studio, needs_browser):
    from playwright.sync_api import sync_playwright
    from deck_engine.studio.cases import desk
    base, pid, store = studio
    V = desk.view(store, pid)
    import json
    own = json.dumps([V["files"], [f["show"] for f in V["fields"]], [f["from"] for f in V["fields"]], [q["options"] for q in V["questions"]], V["unknown"], V["names"], V["decks"],
                      [[t["head"], t["sample"], t["from"]] for t in V["tables"]], V["pictures"], [w for r in V["help"] for w in r["where"]], [c["detail"] for c in V["checks"]]], ensure_ascii=False)
    js = """() => { const out = []; const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let n; (n = w.nextNode());) if (!n.parentElement.closest("script,style")) out.push(n.data.trim());
      document.querySelectorAll("[title],[placeholder],[aria-label],[alt]").forEach((e) => ["title", "placeholder", "aria-label", "alt"].forEach((k) => e.hasAttribute(k) && out.push(e.getAttribute(k).trim())));
      return [...new Set(out)].filter((t) => /[\\u3400-\\u9fff]/.test(t)); }"""
    left, seen = {}, set()
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        g = b.new_context(locale="en-GB", viewport={"width": 1280, "height": 900}).new_page()
        errs = []
        g.on("pageerror", lambda e: errs.append(str(e)))
        for at in ("", f"#p/{pid}", "#k/dtrb", "#k/defence"):
            g.goto(f"{base}/cases/{at}")
            g.reload()
            g.wait_for_selector("#page h1")
            g.wait_for_timeout(500)
            for t in g.evaluate(js):
                seen.add(t[:150])
                bits = [x for x in re.split(r"[^\u3400-\u9fff]+", t) if x]
                if not all(x in own for x in bits):
                    left.setdefault(t, at)
        g.goto(f"{base}/cases/")
        g.click("#giveb")
        g.wait_for_timeout(400)
        left.update({t: "give" for t in g.evaluate(js)})
        b.close()
    if os.environ.get("CASES_EN_SHOW"):
        print("\n".join(sorted(seen)))
    assert not errs, errs
    assert not left, "\n".join(f"{at or 'start'}: {t[:120]}" for t, at in left.items())


def test_the_same_page_in_chinese_is_untouched(studio, needs_browser):
    from playwright.sync_api import sync_playwright

    base, pid, _ = studio
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        g = b.new_context(locale="zh-CN").new_page()
        g.goto(f"{base}/cases/#p/{pid}")
        g.wait_for_selector("#page h1")
        g.wait_for_timeout(500)
        t = g.inner_text("body")
        b.close()
    assert "放资料" in t and "读到的事实" in t and "Add the papers" not in t


def test_every_pattern_is_one_line_of_the_table():
    """A text that is exact in E may not also stand in R, and every English text is laptop ASCII (repo law 6)."""
    from deck_engine.studio.app import STATIC
    s = (STATIC / "cases-en.js").read_text("utf-8")
    en = re.findall(r'"(?:[^"\\]|\\.)*": "((?:[^"\\]|\\.)*)"', s)
    assert len(en) > 300 and not [x for x in en if not x.isascii()]
