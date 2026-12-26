"""The menu of the Netie apps at the top left of Deck Studio (/studio), and the one Netie look of that page.

The element and the reader of the list come from Netie Crew (packages/netie_bar, contract docs/SUITE.md there). Here: the copies are
the ones that were taken, the list is DECK_SUITE_FILE and nothing unclean leaves the server, and the page in a real browser: nothing
to switch to shows nothing, a keyboard and a thumb are enough, and every colour, size and weight is one of the look."""
import hashlib
import json
import re
import threading
import time

import pytest
from fastapi.testclient import TestClient

from conftest import ROOT

STUDIO = ROOT / "deck_engine" / "studio"
BAR = STUDIO / "netie-bar"
SECRET = "hunter2-very-secret"
APPS = [
    {"id": "crew", "name": "Crew", "url": "https://apps.example:8443/app", "about": "Helpers, jobs, mail, tasks"},
    {"id": "deck", "url": "https://apps.example:8450"},
    {"id": "dms", "url": "http://10.0.0.9:8090", "health": "http://10.0.0.9:8090/health"},
    {"id": "vault", "url": "https://keys.example"},
]


@pytest.fixture
def asked(monkeypatch):
    from deck_engine import api, suite_list
    seen = []
    monkeypatch.setattr(api, "SUITE", suite_list.Health(ask=lambda address: (seen.append(address), "keys" not in address)[1]))
    monkeypatch.delenv("DECK_SUITE_FILE", raising=False)
    return seen


@pytest.fixture
def client(policy, asked):
    from deck_engine.api import create_app
    return TestClient(create_app())


@pytest.fixture
def listed(tmp_path, monkeypatch):
    """listed(content) writes the file and names it to the engine."""
    def put(content):
        f = tmp_path / "suite.json"
        f.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        monkeypatch.setenv("DECK_SUITE_FILE", str(f))
        return f
    return put


def test_the_copies_are_the_ones_that_were_taken_from_netie_crew():
    """Never edit a copy. Change it in Netie Crew and take the files again."""
    want = {name: digest for digest, name in (line.split() for line in (BAR / "netie-bar.js.sha256").read_text(encoding="utf-8").splitlines())}
    copies = {"netie-bar.js": BAR / "netie-bar.js", "suite_list.py": ROOT / "deck_engine" / "suite_list.py"}
    assert {n: hashlib.sha256(p.read_bytes()).hexdigest() for n, p in copies.items()} == want
    version = (BAR / "VERSION").read_text(encoding="utf-8").strip()
    assert f"Netie bar {version} " in copies["netie-bar.js"].read_text(encoding="utf-8").splitlines()[0]


def test_the_page_brings_its_own_bar_and_letters(client):
    page = client.get("/studio").text
    assert '<netie-switch here="deck" src="/studio/suite.json"' in page and "Deck Studio</netie-switch>" not in page
    bar, letters = client.get("/studio/netie-bar.js"), client.get("/studio/inter.woff2")
    assert bar.status_code == 200 and bar.headers["content-type"].startswith("text/javascript") and bar.content == (BAR / "netie-bar.js").read_bytes()
    assert letters.status_code == 200 and letters.headers["content-type"] == "font/woff2" and letters.content[:4] == b"wOF2"
    assert not re.search(r"(?:src|href)=\"https?:|url\(\s*['\"]?https?:", page), "nothing from another server"


def test_without_a_file_there_is_no_list(client, asked, monkeypatch):
    assert client.get("/studio/suite.json").json() == {"here": "deck", "apps": []}
    monkeypatch.setenv("DECK_SUITE_FILE", "/nowhere/suite.json")
    assert client.get("/studio/suite.json").json() == {"here": "deck", "apps": []}
    assert asked == []


def test_the_list_and_who_answers(client, asked, listed):
    listed({"apps": APPS})
    got = client.get("/studio/suite.json")
    assert [(a["id"], a["name"], a["url"], a["up"], a["needs"]) for a in got.json()["apps"]] == [
        ("crew", "Crew", "https://apps.example:8443/app", True, None), ("deck", "Deck Studio", "https://apps.example:8450", True, None),
        ("dms", "DMS", "http://10.0.0.9:8090", True, None), ("vault", "OpenVault", "https://keys.example", False, None)]
    assert "health" not in got.text, "where the server asks stays on the server"
    assert sorted(asked) == ["http://10.0.0.9:8090/health", "https://apps.example:8443/app", "https://keys.example"], "it does not ask itself"
    listed({"apps": APPS[:2]})
    assert [a["id"] for a in client.get("/studio/suite.json").json()["apps"]] == ["crew", "deck"], "a change needs no restart"
    assert len(asked) == 3, "once a minute"


@pytest.mark.parametrize("content", ["", "{", "[]", '{"apps": 3}', '{"apps": [{"id": "crew", "url": "' + SECRET + '"}]}', "[" * 20000])
def test_no_file_breaks_it_or_is_repeated(client, listed, content):
    listed(content)
    got = client.get("/studio/suite.json")
    assert got.status_code == 200 and got.json() == {"here": "deck", "apps": []} and SECRET not in got.text


def test_only_clean_apps_leave_the_server(client, listed):
    listed({"apps": [{"id": "crew", "url": f"https://olga:{SECRET}@apps.example/app"}, {"id": "dms", "url": "javascript:alert(1)"},
                     {"id": "vault", "url": f"https://keys.example/?token={SECRET}"}, {"id": "shell", "url": "https://apps.example/shell"},
                     {"id": "deck", "name": "<b>Deck</b>", "url": "https://apps.example", "health": "http://169.254.169.254/latest", "more": SECRET}]})
    got = client.get("/studio/suite.json")
    assert [(a["id"], a["name"]) for a in got.json()["apps"]] == [("deck", "<b>Deck</b>")]
    assert SECRET not in got.text and "169.254" not in got.text and "javascript" not in got.text


# -- the look: only what stands in Netie Crew's ui/look.css ------------------------------------------------------------------------

def _styles():
    page = (STUDIO / "index.html").read_text(encoding="utf-8")
    return re.sub(r"/\*.*?\*/", "", re.search(r"<style>(.*?)</style>", page, re.S)[1], flags=re.S), page


def test_the_page_has_the_colours_sizes_and_weights_of_the_look():
    css, page = _styles()
    tokens = re.findall(r"--[\w-]+\s*:\s*([^;}]+)", css)
    rest = re.sub(r"--[\w-]+\s*:\s*[^;}]+", "", css)
    # white is the paper of a slide, black the wall behind a presentation: those two are no part of the look
    loose = set(re.findall(r"#[0-9A-Fa-f]{3,8}\b|\b(?:rgba?|hsla?)\([^)]*\)", rest)) - {"#fff", "#000"}
    assert loose == set(), "a colour that is no token"
    assert not re.search(r"C7000B|2457C5", css, re.I), "the red and the blue of before"
    sizes = {float(x) for x in re.findall(r"(?:font-size:|font:[^;}]*?)(\d+(?:\.\d+)?)px", css)}
    assert sizes <= {12, 13, 14, 15, 16, 20}, "12 small, 13 table, 14 body, 15 phone, 20 title, 16 only in a field on a phone"
    weights = {x for x in re.findall(r"font-weight:\s*(\w+)", css)} | set(re.findall(r"font:\s*(\d{3})\b", css))
    assert weights <= {"400", "500", "600", "100"}, "100 900 is the range of the font file"
    assert "uppercase" not in css, "no capitals"
    dark = css[css.index("prefers-color-scheme:dark"):]
    names = lambda s: set(re.findall(r"(--[\w-]+)\s*:", s))  # noqa: E731
    light = css[css.index(":root{"):css.index("@media (prefers-color-scheme:dark)")]
    assert names(light) - names(dark[:dark.index("}}")]) <= {"--f", "--mono", "--pick"}, "each colour has a dark one"
    assert tokens and '<meta name="color-scheme" content="light dark">' in page


# -- the page in a browser ---------------------------------------------------------------------------------------------------------

@pytest.fixture
def studio(policy, asked, listed, needs_browser):
    import uvicorn
    from playwright.sync_api import sync_playwright

    from deck_engine.api import create_app
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=0, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    base = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                browser = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                break
            except Exception:
                continue

        def go(phone=False, scheme="light"):
            size = {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True} if phone else {"viewport": {"width": 1440, "height": 900}}
            page = browser.new_context(color_scheme=scheme, **size).new_page()
            page.errors = []
            page.on("pageerror", lambda e: page.errors.append(str(e)))
            page.route("**/preview", lambda route: route.fulfill(status=503, json={"error": "not in this test"}))  # no slide is drawn here
            page.goto(base + "/studio")
            page.wait_for_load_state("networkidle")
            return page

        go.base = base
        yield go
        browser.close()
    server.should_exit = True


def _put(listed, base):
    listed({"apps": [APPS[0], {"id": "deck", "url": base}, *APPS[2:]]})


def test_with_fewer_than_two_apps_its_own_name_stands_there(studio, listed):
    for apps in (None, [], [APPS[1]], [APPS[1], {"id": "crew", "url": "javascript:alert(1)"}]):
        if apps is not None:
            listed({"apps": apps})
        page = studio()
        assert page.get_by_role("button", name="Netie apps").count() == 0
        assert page.locator("netie-switch .own").is_visible() and page.locator("netie-switch .own").inner_text() == "Deck Studio"
        assert not page.errors


def test_the_keyboard_alone_is_enough(studio, listed):
    _put(listed, studio.base)
    page = studio()
    tile = page.get_by_role("button", name="Deck Studio, Netie apps")
    page.keyboard.press("Tab")
    assert tile.evaluate("(b) => b.getRootNode().activeElement === b"), "the first thing on the page"
    page.keyboard.press("Enter")
    here = page.get_by_role("menuitemradio", name="Deck Studio")
    here.wait_for()
    assert here.is_checked() and page.get_by_role("menuitem", name="Crew").get_attribute("href") == "https://apps.example:8443/app"
    assert page.get_by_role("menuitem", name="OpenVault Not answering").count() == 1
    page.keyboard.press("ArrowDown")
    assert page.get_by_role("menuitem", name="DMS").evaluate("(r) => r.getRootNode().activeElement === r")
    page.keyboard.press("Escape")
    page.get_by_role("menu").wait_for(state="hidden")
    assert tile.evaluate("(b) => b.getRootNode().activeElement === b") and not page.errors


def test_a_phone_has_the_tile_first_and_a_sheet_from_below(studio, listed):
    _put(listed, studio.base)
    page = studio(phone=True)
    tile = page.get_by_role("button", name="Deck Studio, Netie apps")
    at = tile.bounding_box()
    others = page.locator(".top > *:not(netie-switch)").evaluate_all("(all) => all.filter((e) => e.checkVisibility() && e.offsetWidth).map((e) => e.getBoundingClientRect().left)")
    assert at["x"] < 16 and min(others) >= at["x"] + at["width"], "nothing stands before it or on it"
    page.locator(".top").evaluate("(row) => { row.scrollLeft = 400; }")
    assert tile.bounding_box()["x"] == at["x"], "the tools slide past, the tile stays"
    assert page.evaluate("(at) => !!document.elementFromPoint(at.x + 14, at.y + 14)?.closest('netie-switch')", at)
    strip = {"x": 0, "y": at["y"], "width": at["x"], "height": at["height"]}
    slid = page.screenshot(clip=strip)
    page.locator(".top").evaluate("(row) => { row.scrollLeft = 0; }")
    assert page.screenshot(clip=strip) == slid, "nothing shows in the strip before it"
    tile.tap()
    page.get_by_role("menu").wait_for()
    page.wait_for_timeout(350)
    box = page.locator("netie-switch .menu").bounding_box()
    assert box["x"] == 0 and box["width"] == 390 and round(box["y"] + box["height"]) == 844
    assert all(r.bounding_box()["height"] >= 44 for r in page.locator("netie-switch .row").all())
    assert page.evaluate("document.documentElement.scrollWidth") <= 390 and not page.errors


@pytest.mark.parametrize("scheme,ground,ink", [("light", "rgb(246, 247, 246)", "rgb(26, 29, 28)"), ("dark", "rgb(17, 20, 19)", "rgb(236, 238, 237)")])
def test_light_and_dark_as_the_system_says(studio, scheme, ground, ink):
    page = studio(scheme=scheme)
    assert page.evaluate("[getComputedStyle(document.body).backgroundColor, getComputedStyle(document.body).color]") == [ground, ink]
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.fonts.check('14px \"Inter Crew\"')") and page.evaluate("getComputedStyle(document.body).fontFamily").startswith('"Inter Crew"')
    # every word can be read on what stands behind it
    weak = page.evaluate("""() => { const lum = (c) => { const v = c.map((x) => { x /= 255; return x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
      const paint = document.createElement('canvas').getContext('2d', { willReadFrequently: true }), rgb = (c) => { paint.clearRect(0, 0, 1, 1); paint.fillStyle = c; paint.fillRect(0, 0, 1, 1); return [...paint.getImageData(0, 0, 1, 1).data]; };
      const out = []; for (const d of document.querySelectorAll('dialog')) d.show();
      for (const e of document.querySelectorAll('body *')) { if (![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) || !e.checkVisibility() || e.closest('.present, :disabled') || e.tagName === 'OPTION') continue;
        let at = e, ground = null; while (at) { const c = rgb(getComputedStyle(at).backgroundColor); if (c[3] === 255) { ground = c; break; } at = at.parentElement; }
        const a = lum(rgb(getComputedStyle(e).color)), b = lum(ground || rgb(getComputedStyle(document.body).backgroundColor)), r = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
        if (r < 4.5) out.push([e.textContent.trim().slice(0, 24), Math.round(r * 100) / 100]); }
      return out; }""")
    assert weak == []
