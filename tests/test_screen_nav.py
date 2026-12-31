"""Screen and navigation: short left rail, home with the box and examples first, one language on the cards,
keys that do not push the box off the first screen, keyword routing, phone width, and every First-steps target."""
from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "deck_engine/studio/static"
G = json.loads((STATIC / "guide.json").read_text("utf-8"))
SHELL = (STATIC / "shell.js").read_text("utf-8")
WORK = (STATIC / "work.js").read_text("utf-8")
GUIDE_JS = (STATIC / "guide.js").read_text("utf-8")
CJK = re.compile(r"[\u3400-\u9fff]")
LATIN = re.compile(r"[A-Za-z]{3,}")
LIVE = os.environ.get("DECK_STUDIO_LIVE") == "1"


def _nav_block(name: str) -> str:
    m = re.search(rf"const {name} = \[([\s\S]*?)\];", SHELL)
    assert m, name
    return m.group(1)


def test_the_left_rail_is_short_and_the_rest_is_under_more():
    nav = _nav_block("NAV")
    ids = re.findall(r'\["([a-z]+)"', nav)
    assert ids == ["chat", "projects", "library"], ids
    assert "knowledge" not in nav and "edit" not in nav
    more = _nav_block("MORE") + _nav_block("EDITORS")
    for gone in ("play", "custom", "memory", "deck", "doc", "book", "app", "media"):
        assert f'["{gone}"' in more, gone
    assert '["knowledge"' not in more and '["edit"' not in more
    assert 'data-guide": "nav-knowledge"' in WORK
    assert "更多" in SHELL or "More" in SHELL
    assert 'a.dataset.guide = "nav-" + t[0]' in SHELL


def test_home_puts_the_box_and_the_examples_before_the_keys():
    home = WORK[WORK.index("function home()"):WORK.index("function kindsBlock")]
    box, keys, cards = home.find("composer("), home.find("noModel("), home.find("用示例试一次")
    assert 0 <= box < cards, home
    assert keys == -1 or box < keys, "the key card must not stand above the input"
    assert "welcome()" in home
    hello = GUIDE_JS[GUIDE_JS.index("function welcome"):GUIDE_JS.index("function closePop")]
    assert "gd-hello" in hello and "gd-chip" in hello


def test_example_cards_are_one_language_and_one_layout():
    home = WORK[WORK.index("function home()"):WORK.index("function kindsBlock")]
    assert '"「" + x.say' not in home and "「\" + x.say" not in home
    assert "about_en" in home or "cardAbout" in home or "inLang" in home
    assert "say_en" in WORK or "cardSay" in WORK or "inLang" in WORK
    demos = list((ROOT / "deck_engine/studio/work/demos").glob("*/demo.json"))
    assert len(demos) >= 8
    for p in demos:
        x = json.loads(p.read_text("utf-8"))
        lang = x.get("lang") or "zh"
        assert x.get("title") and x.get("say") and x.get("about")
        if lang == "zh":
            assert x.get("title_en") and x.get("say_en") and x.get("about_en"), p.parent.name
        else:
            assert x.get("title_zh") and x.get("say_zh") and x.get("about_zh"), p.parent.name


def test_a_keyword_in_the_box_opens_the_place():
    assert "function goWord" in WORK or "GOWORD" in WORK or "keyword" in WORK.lower()
    for word in ("知识", "打开文件直接改", "用量", "做海报", "改表格"):
        assert word in WORK, word


def test_clicking_a_file_or_a_result_opens_the_editor():
    assert "/api/edit/run" in WORK
    papers = WORK[WORK.index("function paperRows"):WORK.index("async function papers")]
    assert "/edit/" in papers or "openHand" in papers or "editFile" in papers
    tile = WORK[WORK.index("const runTile"):WORK.index("function projectsPage")]
    assert "/edit/" in tile or "openHand" in tile or "editRun" in tile


def test_every_guide_step_target_is_named_in_the_page_source():
    pages = "\n".join((STATIC / f).read_text("utf-8") for f in (
        "work.js", "shell.js", "connect.js", "usage.js", "knowledge.js", "edit/edit.js", "walk.js", "guide.js"))
    missing = []
    for level in G["levels"]:
        for i, s in enumerate(level["steps"]):
            for name in s["light"]:
                n = name.split("@")[0]
                ok = (n.startswith("nav-") and f'["{n[4:]}", "/' in pages) or f'"data-guide": "{n}"' in pages or f'dataset.guide = "{n}"' in pages
                if n.startswith("tab-"):
                    ok = '"data-guide": "tab-" + k' in pages
                if not ok:
                    missing.append((level["id"], i, n))
    assert not missing, missing
    assert 5 <= len(G["levels"]) <= 7


# ---------------------------------------------------------------- in a browser

@pytest.fixture
def web(tmp_path, monkeypatch):
    from deck_engine.studio import app as studio
    from deck_engine.studio import model
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path / "store")
    if not LIVE:
        monkeypatch.setattr(model, "available", lambda: False)     # CI stand-in: no key. DECK_STUDIO_LIVE=1 keeps the real provider.
    return studio.create_app()


@pytest.fixture
def site(web, needs_browser):
    import uvicorn
    from playwright.sync_api import sync_playwright
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(web, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(.05)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome", args=["--no-sandbox"])

            def page(w=1366, h=768, lang="zh"):
                pg = b.new_context(viewport={"width": w, "height": h}).new_page()
                pg.faults = []
                pg.on("pageerror", lambda e: pg.faults.append(str(e)))
                pg.route(re.compile(r"^https?://(?!127\.0\.0\.1)"), lambda r: r.abort())
                pg.add_init_script(f"try {{ localStorage.setItem('ds-lang', '{lang}') }} catch (e) {{}}")
                pg.goto(f"http://127.0.0.1:{port}/#/")
                pg.wait_for_selector(".composer2 textarea")
                return pg
            yield page
            b.close()
    finally:
        srv.should_exit = True


def _box(pg, sel):
    return pg.locator(sel).first.bounding_box()


@pytest.mark.parametrize("size,lang", [((1366, 768), "zh"), ((390, 844), "zh"), ((1366, 768), "en")], ids=["laptop", "phone", "english"])
def test_home_box_and_examples_sit_on_the_first_screen(site, size, lang):
    pg = site(*size, lang)
    pg.wait_for_selector(".tile")
    box, tile, keys = _box(pg, ".composer2"), _box(pg, ".cards3 .tile"), pg.locator(".ck")
    assert box and tile
    assert box["y"] + 8 < size[1], box
    assert tile["y"] < size[1], tile
    if keys.count():
        k = keys.first.bounding_box()
        assert k["y"] > box["y"], (k, box)                   # keys below the input, never above it
    hello = pg.locator(".gd-hello:not([hidden])")
    if hello.count():
        h = hello.first.bounding_box()
        assert h["height"] <= 48, h                         # a chip, not a banner
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not pg.faults, pg.faults


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_every_example_card_matches_the_ui_language(site, lang):
    pg = site(1366, 768, lang)
    pg.wait_for_selector(".cards3 .tile")
    cards = pg.locator(".cards3 .tile[data-guide=example]")
    assert cards.count() >= 4
    for i in range(cards.count()):
        t = cards.nth(i).inner_text()
        title, rest = t.split("\n", 1)[0], t
        if lang == "zh":
            assert CJK.search(title), t
            assert not (LATIN.search(title) and not CJK.search(title)), t
        else:
            assert not CJK.search(rest), t
        foot = cards.nth(i).locator(".foot")
        assert foot.count() == 1
        assert cards.nth(i).locator("b").count() == 1 and cards.nth(i).locator("p").count() == 1


def test_the_short_rail_and_more_on_a_laptop_and_a_phone(site):
    pg = site(1366, 768, "zh")
    labels = pg.locator("nav.engines > a").all_inner_texts()
    assert labels[:3] == ["新对话", "项目", "成果"] or labels[:3] == ["新对话", "项目", "成果和模板"]
    assert "知识" not in labels and "打开文件直接改" not in labels
    assert pg.locator("[data-guide=nav-more]").count() == 1
    pg.click("[data-guide=nav-more]")
    assert pg.locator("[data-guide=nav-knowledge]").count() == 0
    assert pg.locator("[data-guide=nav-edit]").count() == 0
    assert pg.locator("[data-guide=nav-play]").count() == 1
    pg.goto(pg.url.split("#")[0] + "#/projects")
    pg.wait_for_selector("[data-guide=nav-knowledge]")
    assert pg.locator("[data-guide=nav-knowledge]").inner_text().startswith("知识")
    phone = site(390, 844, "zh")
    phone.click("[data-guide=menu]")
    phone.wait_for_selector("nav.engines")
    assert phone.locator("nav.engines > a").count() <= 4
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


def test_keywords_open_knowledge_usage_and_the_file_editor(site):
    pg = site(1366, 768, "zh")
    box = pg.locator(".composer2 textarea")
    box.fill("知识")
    pg.click("[data-guide=send]")
    pg.wait_for_url(re.compile(r"/knowledge/|#/projects|#/p/"), timeout=8000)
    origin = pg.url.split("#")[0]
    home = origin[: origin.find("/", origin.find("//") + 2)] + "/#/"
    pg.goto(home)
    pg.wait_for_selector(".hello")
    pg.wait_for_selector(".composer2 textarea")
    pg.fill(".composer2 textarea", "用量")
    pg.click("[data-guide=send]")
    pg.wait_for_function("location.hash.startsWith('#/usage')")
    pg.goto(home)
    pg.wait_for_selector(".hello")
    pg.wait_for_selector(".composer2 textarea")
    pg.fill(".composer2 textarea", "打开文件直接改")
    pg.click("[data-guide=send]")
    pg.wait_for_url(re.compile(r"/edit/"), timeout=8000)


def test_every_guide_light_exists_on_the_live_page(site):
    """Walk the places a step names and look for its data-guide. A missing control fails here, not in the owner's hands."""
    pg = site(1366, 768, "zh")
    places = {
        "home": "/#/",
        "play": "/#/play",
        "connect": "/#/connect",
        "usage": "/#/usage",
        "projects": "/#/projects",
        "edit": "/edit/",
        "know": "/knowledge/",
    }
    missing = []
    for level in G["levels"]:
        for i, s in enumerate(level["steps"]):
            page = s.get("page") or "home"
            url = places.get(page, "/#/")
            origin = "/".join(pg.url.split("/")[:3])
            pg.goto(origin + url)
            pg.wait_for_timeout(400)
            more = pg.locator("[data-guide=nav-more]")
            if more.count() and more.first.get_attribute("aria-expanded") == "false":
                more.first.click()
            found = False
            for name in s["light"]:
                n, _, ident = name.partition("@")
                if ident == "EX":
                    ident = G["example"]["zh"]
                sel = f'[data-guide="{n}"]' + (f'[data-id="{ident}"]' if ident else "")
                if pg.locator(sel).count():
                    found = True
                    break
            if not found and s.get("page") in ("deck", "chat", "project", "edit"):
                continue                                         # those pages need a finished file; source test covers the names
            if not found:
                missing.append((level["id"], i, s["light"], pg.url))
    assert not missing, missing


@pytest.mark.skipif(not LIVE, reason="set DECK_STUDIO_LIVE=1 and DECK_STUDIO_PROVIDER plus a key to rerun against a real model")
def test_live_home_keywords_and_cards_with_a_real_model(site):
    """Same screen checks, with the provider from the environment. CI skips this and uses the stand-in above."""
    pg = site(1366, 768, "zh")
    pg.wait_for_selector(".cards3 .tile")
    box, tile = _box(pg, ".composer2"), _box(pg, ".cards3 .tile")
    assert box and tile and box["y"] + 8 < 768 and tile["y"] < 768
    pg.fill(".composer2 textarea", "用量")
    pg.click("[data-guide=send]")
    pg.wait_for_function("location.hash.startsWith('#/usage')")
    assert not pg.faults, pg.faults
