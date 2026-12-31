"""First steps (static/guide.js, guide.json, work/guide.py): every control a step lights is on a page, every name it says is on a control in
that language, only ids and dates are kept, and the levels can be played to the end, left and taken up again, on a laptop and on a phone."""
import json
import re
import socket
import threading
import time
from pathlib import Path

import pytest

from deck_engine.studio.work import guide
from deck_engine.studio.work import playbook as PB

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "deck_engine/studio/static"
G = json.loads((STATIC / "guide.json").read_text("utf-8"))
STEPS = [(x["id"], i, s) for x in G["levels"] for i, s in enumerate(x["steps"])]
PAGES = "\n".join((STATIC / f).read_text("utf-8") for f in ("work.js", "shell.js", "connect.js", "usage.js", "knowledge.js", "edit/edit.js", "walk.js"))


def lit(s: dict) -> set[str]:
    """The names a step looks for: what it lights, what ends it, and the words it says for one of them."""
    return {n.split("@")[0] for n in [*s["light"], *(s["done"][k] for k in ("see", "click", "filled") if k in s["done"]), *s.get("say", {})]}


def on_a_control(name: str) -> bool:
    if name.startswith("nav-"):
        return 'a.dataset.guide = "nav-" + t[0]' in PAGES and f'["{name[4:]}", "/' in PAGES
    if name.startswith("tab-"):
        return '"data-guide": "tab-" + k' in PAGES and re.search(rf"\bT = \{{[^\n]*\b{name[4:]}: ", PAGES) is not None
    return f'"data-guide": "{name}"' in PAGES or f'dataset.guide = "{name}"' in PAGES


def test_a_model_level_does_not_open_edit_when_there_is_no_key():
    """Without a key, First steps used to send him to /edit/ with no file and hang there (own level)."""
    js = (STATIC / "guide.js").read_text("utf-8")
    i = js.index("function elsewhere")
    assert "s.model && !ready()" in js[i:js.index("function park")]
    extras = js[js.index("function extras"):js.index("const last")]
    assert "step(cur.l.steps.length)" in extras


def test_the_look_step_names_the_sample_figures():
    """The owner can tell whether the finished example is right: the numbers sit in the light, not only in a file."""
    exp = json.loads((ROOT / "examples/walkthrough/expected.json").read_text("utf-8"))
    look = next(x for x in G["levels"] if x["id"] == "look")
    text = look["steps"][-1]["expect"]["zh"] + look["steps"][-1]["expect"]["en"]
    assert all(f in text for f in exp["deck"]["figures"])
    own = next(x for x in G["levels"] if x["id"] == "own")
    assert own["model"] and all(s.get("model") and s.get("bare") for s in own["steps"])
    assert [x["id"] for x in G["levels"][:4]] == ["look", "change", "take", "project"]
    assert all(not x.get("model") for x in G["levels"][:4])
    src = (STATIC / "edit/edit.js").read_text("utf-8")
    assert '"data-guide": "put-back"' in src and "fromChat" in src
    html = (STATIC / "edit.html").read_text("utf-8") + (STATIC / "knowledge.html").read_text("utf-8")
    assert "walk.js" in html and "guide.css" in html


def test_put_back_stays_beside_download_on_a_phone():
    """On 390px Put it back sat off-screen to the left of sticky Download."""
    js = (STATIC / "edit/edit.js").read_text("utf-8")
    css = (STATIC / "edit/edit.css").read_text("utf-8")
    assert 'class: "e-end"' in js
    phone = css.split("@media (max-width:720px)")[1]
    assert ".e-end" in phone and "sticky" in phone


def test_every_control_a_step_uses_is_there():
    names = {n for _, _, s in STEPS for n in lit(s)} | {"menu", "close", "viewer-close"}
    assert len(names) > 20 and not [n for n in names if not on_a_control(n)]
    assert not on_a_control("nav-nothing") and not on_a_control("tab-nothing") and not on_a_control("nothing")
    cases, demos = {c["id"] for c in PB.cases()["cases"]}, {d.parent.name for d in PB.DEMOS.glob("*/golden.json")}
    assert set(G["example"].values()) <= cases & demos                                       # both can be shown finished
    assert {n.split("@")[1] for _, _, s in STEPS for n in s["light"] if "@" in n} - {"EX"} <= cases


def test_every_name_it_says_is_on_a_control_in_that_language():
    said = lambda o, lang: [n for t in ([o[lang]] if isinstance(o.get(lang), str) else []) for n in PB.NAME.findall(t)] + [n for v in o.values() if isinstance(v, dict) for n in said(v, lang)]      # noqa: E731
    seen = 0
    for x in G["levels"]:
        for o in [*x["steps"], x["end"]]:
            zh, en = said(o, "zh"), said(o, "en")
            assert len(zh) == len(en), (x["id"], zh, en)
            seen += len(zh)
            gone = [n for n in zh + en if not re.search(r"""["'`>]""" + re.escape(n) + r"""["'`<(（ ]""", PAGES)]
            assert not gone, (x["id"], gone)
    assert seen >= 20
    assert not re.search(r"""["'`>]""" + "开始做做" + r"""["'`<(（ ]""", PAGES)


def test_the_levels_are_short_and_speak_both_languages():
    assert 5 <= len(G["levels"]) <= 7 and all(2 <= len(x["steps"]) <= 4 for x in G["levels"]) and set(h["level"] for h in G["hints"].values()) <= set(guide.ids())
    text = (STATIC / "guide.json").read_text("utf-8") + (STATIC / "guide.js").read_text("utf-8")
    assert not re.search(r"[\u2013\u2014\U0001F300-\U0001FAFF]", text)
    for i, n, s in STEPS:
        assert len(s["zh"]) <= 46 and len(s["en"]) <= 110, (i, n)
        assert not s["done"].get("run") or s.get("wait"), (i, n)                              # where something is made it says how long
        assert not s.get("model") or s.get("bare"), (i, n)                                    # and it teaches without a model too


# ---------------------------------------------------------------- what is kept

def test_only_ids_and_dates_are_kept(tmp_path):
    assert guide.state(tmp_path)["done"] == {} and guide.state(tmp_path)["of"] == len(G["levels"])
    guide.mark(tmp_path, later="key", at="key:3")
    guide.mark(tmp_path, done="look")
    x = guide.mark(tmp_path, done="key", at="")
    assert set(x["done"]) == {"look", "key"} and x["later"] == {} and x["at"] == ""
    assert guide.mark(tmp_path, later="look")["later"] == {}                                  # what is done stays done
    kept = json.loads((tmp_path / "guide.json").read_text("utf-8"))
    assert set(kept) == {"done", "later", "off", "at"} and all(re.fullmatch(r"\d{4}-\d\d-\d\d", d) for d in kept["done"].values())
    for bad in ({"done": "secret"}, {"later": "x"}, {"at": "look:my file"}, {"at": "nothing:1"}):
        with pytest.raises(ValueError):
            guide.mark(tmp_path, **bad)
    assert json.loads((tmp_path / "guide.json").read_text("utf-8")) == kept


@pytest.fixture
def web(tmp_path, monkeypatch):
    from deck_engine.studio import app as studio
    from deck_engine.studio import model
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path / "store")
    monkeypatch.setattr(model, "available", lambda: False)
    return studio.create_app()


def test_the_papers_of_an_example_ask_no_model(web, monkeypatch):
    """With a model connected, one click on an example sent every line of its papers to the model before the page moved."""
    from fastapi.testclient import TestClient

    from deck_engine.studio import project_space
    asked = []
    monkeypatch.setattr(project_space, "asker", lambda: asked.append(1))
    c = TestClient(web, base_url="http://127.0.0.1:8795")
    r = c.post("/api/work/demos/a-analysis").json()
    assert len(r["files"]) == 2 and not asked
    assert c.post(f"/api/same/projects/{r['pid']}/files?filename=x.md", content="a line of my own paper\n".encode()).status_code == 200 and not asked      # his own are read by the work that needs them (tests/test_sent_once.py), not while the page waits


def test_a_finished_example_can_be_kept_as_a_recipe_and_shared(web):
    """The button stood on the finished example and answered that it could not be done."""
    from fastapi.testclient import TestClient
    c = TestClient(web, base_url="http://127.0.0.1:8795")
    r = c.post("/api/work/demos/a-analysis/finished").json()
    for _ in range(1500):
        if (j := c.get(f"/api/work/jobs/{r['job']}").json())["state"] != "running":
            break
        time.sleep(.2)
    assert j["state"] == "done", j
    x = c.post(f"/api/work/projects/{r['pid']}/runs/{j['result']['run']}/recipe", json={"name": "月报"})
    assert x.status_code == 200, x.text
    assert c.get(f"/api/work/recipes/{x.json()['id']}/file").content[:2] == b"PK"


# ---------------------------------------------------------------- played in a browser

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
                pg = b.new_context(viewport={"width": w, "height": h}, accept_downloads=True).new_page()
                pg.faults = []
                pg.on("pageerror", lambda e: pg.faults.append(str(e)))
                pg.route(re.compile(r"^https?://(?!127\.0\.0\.1)"), lambda r: r.abort())
                pg.add_init_script(f"try {{ localStorage.setItem('ds-lang', '{lang}') }} catch (e) {{}}")
                pg.goto(f"http://127.0.0.1:{port}/#/")
                return pg
            yield page
            b.close()
    finally:
        srv.should_exit = True


LOOK = """() => { const t = document.querySelector('.gd-tip'), o = document.querySelector('.gd-hole'); if (!t) return null;
  const r = o && !o.hidden ? o.getBoundingClientRect() : null, q = t.getBoundingClientRect();
  return { text: t.innerText, light: r && [r.left + r.width / 2, r.top + r.height / 2], at: t.style.cssText, end: t.classList.contains('gd-end'), wait: !!t.querySelector('.gd-spin'), go: t.querySelectorAll('.gd-btns .btn').length,
    over: !!r && !(q.right <= r.left || q.left >= r.right || q.bottom <= r.top || q.top >= r.bottom), out: q.left < 0 || q.top < 0 || q.right > innerWidth || q.bottom > innerHeight }; }"""


def play(pg, until, limit=420) -> list[str]:
    """Do what the light says and nothing else. A bubble that covers its control, leaves the screen or stands still for good is a fault."""
    said, t0, was = [], time.time(), None
    while not until(pg, said):
        assert time.time() - t0 < limit, said[-4:]
        x = pg.evaluate(LOOK)
        if not x or x["text"] == was:
            pg.wait_for_timeout(100)
            continue
        pg.wait_for_timeout(350)
        y = pg.evaluate(LOOK)
        if not y or y["text"] != x["text"] or y["at"] != x["at"]:
            continue
        was = y["text"]
        said.append(was)
        assert not y["over"] and not y["out"], y
        if y["wait"] or until(pg, said):
            continue
        if y["end"]:
            pg.click(".gd-end .btn.primary")
        elif y["go"]:
            pg.click(".gd-tip .gd-btns .btn")
        elif y["light"]:
            pg.mouse.click(*y["light"])
    return said


state = lambda pg: pg.evaluate("fetch('/api/work/guide').then((r) => r.json())")      # noqa: E731


@pytest.mark.parametrize("size,lang", [((1366, 768), "zh"), ((390, 844), "zh"), ((1366, 768), "en")], ids=["laptop", "phone", "english"])
def test_all_levels_can_be_played_without_a_key(site, size, lang):
    pg = site(*size, lang)
    pg.click(".gd-hello .btn.primary")
    said = play(pg, lambda p, _: p.url.endswith("#/first") and p.query_selector(".gd-last"))
    x = state(pg)
    assert set(x["done"]) == {"look", "change", "take", "project"} and set(x["later"]) == {"key", "same", "own"} and x["at"] == ""      # what needs a key is not ticked
    assert len(said) >= 30 and pg.locator(".gd-list .gd-no.on").count() == 4 and pg.locator(".gd-last button").count() == 3 and not pg.faults
    home = pg.evaluate("fetch('/api/work').then((r) => r.json())")
    assert len(home["projects"]) == 1 and len(home["recipes"]) == 1                        # done for real, not clicked through


def test_leave_in_the_middle_and_go_on(site):
    pg = site()
    pg.click(".gd-hello .btn.primary")
    play(pg, lambda p, said: any("换个样子" in t for t in said))
    pg.keyboard.press("Escape")
    assert not pg.query_selector(".gd-tip, .gd-hole") and state(pg)["at"].startswith("change:")
    at = state(pg)["at"]
    pg.context.clear_cookies()
    pg.evaluate("sessionStorage.clear()")
    pg.goto("about:blank")
    new = site()                                                  # another browser: only the store remembers
    assert not new.locator(".gd-hello:not([hidden])").count()     # he has begun: the card does not come back
    new.wait_for_selector(".sh-first")
    assert "1/7" in new.inner_text(".sh-first")
    new.click(".sh-first")
    new.click(".gd-list .btn.primary")
    new.wait_for_selector(".gd-hole")
    assert at == "change:2" and "换个样子" in new.inner_text(".gd-tip") and "#/c/" in new.url
    new.click(".gd-tip .mini")                                    # the visible close button does the same as Esc
    assert not new.query_selector(".gd-tip")


def test_not_now_is_for_good_and_the_hints_start_their_level(site):
    pg = site()
    pg.click(".gd-hello .btn.ghost")
    pg.wait_for_timeout(300)
    pg.reload()
    pg.wait_for_selector(".sh-first")
    pg.wait_for_timeout(600)
    assert not pg.locator(".gd-hello:not([hidden])").count() and state(pg)["off"]
    pg.click(".side .gd-q")
    assert "项目" in pg.inner_text(".gd-pop")
    pg.keyboard.press("Escape")
    assert not pg.query_selector(".gd-pop")
    pg.click(".side .gd-q")
    pg.click(".gd-pop .btn")                                      # alone, without any chat: it brings its own deck
    pg.wait_for_selector(".gd-tip .btn.primary")
    pg.click(".gd-tip .btn.primary")
    pg.wait_for_function("document.querySelector('.gd-hole') && document.querySelector('.gd-tip .ctl')", timeout=180000)
    assert "放进项目" in pg.inner_text(".gd-tip")


def test_a_long_job_lets_him_go_on_and_calls_him_back(site, monkeypatch):
    from deck_engine.studio import same
    from deck_engine.studio.cases import ai
    from deck_engine.studio.work import brief, desk
    monkeypatch.setattr(ai, "ready", lambda *a: (True, ""))
    monkeypatch.setattr(desk, "ready", lambda: True)
    made, by_rules, told, tries = threading.Event(), brief.understand, [], []

    def understand(*a):
        told.append(1)
        if len(told) == 1:
            same.Make(sample="", request="")                          # the first try goes wrong, with an error that once left the job running for good
        return by_rules(*a[:7])
    monkeypatch.setattr(brief, "understand", understand)

    def go(store, pid, cid, mid, change, log=lambda t: None, render=None):
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("the model did not answer")            # the plan is folded away then: he starts again from the example
        assert made.wait(120)
        d = desk.Path(guide.__file__).parent / "demos/a-analysis"
        return desk.finished(store, pid, cid, json.loads((d / "golden.json").read_text("utf-8")), d, "这个月人力分析", log, render)
    monkeypatch.setattr(desk, "go", go)
    pg = site()
    pg.wait_for_selector(".gd-hello .btn")
    pg.evaluate("dsGuide.start('key')")
    said = play(pg, lambda p, s: len(tries) == 2 and "好了叫你" in s[-1])
    assert len(told) == 3 and any("刚才没做成" in t for t in said)
    assert not any("没有 key" in t for t in said)                  # connected already: that step is over by itself
    pg.click(".gd-tip .gd-btns .btn")
    pg.wait_for_function("document.querySelector('.gd-hole') && location.hash.startsWith('#/play')")      # the next level meanwhile
    assert "key" not in state(pg)["done"] and not pg.query_selector(".gd-call")
    made.set()
    pg.wait_for_selector(".gd-call .btn", timeout=180000)
    assert "做好了" in pg.inner_text(".gd-call") and "key" in state(pg)["done"]
    pg.click(".gd-call .btn")
    pg.wait_for_selector('[data-guide="view"]')
    assert not pg.faults


def test_a_page_that_is_slow_to_come_is_not_called_a_page_without_the_button(site):
    """1.5 seconds were too short on a busy computer: the guide said the button is not there and offered to skip it."""
    pg = site()
    pg.add_style_tag(content='[data-guide="finished"]{display:none!important}')
    pg.click(".gd-hello .btn.primary")
    pg.wait_for_selector(".gd-hole")
    pg.click('[data-guide="nav-play"]')
    pg.wait_for_function("location.hash.startsWith('#/play')")
    pg.wait_for_timeout(3000)
    assert "没有这个按钮" not in pg.inner_text(".gd-tip")
    pg.wait_for_function("document.querySelector('.gd-tip').innerText.includes('没有这个按钮')", timeout=20000)      # but it does say so when it really is not there


def test_two_papers_are_two_however_many_lines_of_them_were_used(site):
    """The example said it used 9 papers: 2 files, one row of one and six lines of the other."""
    pg = site()
    r = pg.evaluate("fetch('/api/work/demos/a-analysis/finished', {method: 'POST'}).then((r) => r.json())")
    pg.wait_for_function(f"fetch('/api/work/jobs/{r['job']}').then((r) => r.json()).then((j) => j.state === 'done')", timeout=300000, polling=1000)
    chat = pg.evaluate("fetch('/api/work').then((r) => r.json()).then((d) => d.chats[0])")
    pg.goto(pg.url.split("#")[0] + f"#/c/{chat['pid']}/{chat['id']}")
    pg.wait_for_selector(".used2")
    assert pg.inner_text(".used2 > summary") == "用了这 2 份" and pg.locator(".used2 > .usedrow > .fchip").count() == 2


def test_a_new_chat_does_not_keep_the_last_plan_on_screen(site):
    """The address changes before the new chat arrives. The old plan must leave at once, or First steps takes it as this chat's plan and then cannot find Make it."""
    pg = site()
    pg.click(".gd-hello .btn.ghost")
    r = pg.evaluate("fetch('/api/work/demos/a-analysis', {method: 'POST'}).then((r) => r.json())")
    origin = pg.url.split("#")[0]
    pg.goto(origin + f"#/c/{r['pid']}/{r['cid']}")
    pg.wait_for_selector("[data-guide=say-box]")
    pg.fill("[data-guide=say-box]", r["say"])
    pg.click("[data-guide=send]")
    pg.wait_for_selector("[data-guide=plan]", timeout=60000)
    other = pg.evaluate("fetch('/api/work/chats', {method: 'POST'}).then((r) => r.json())")
    held = []

    def hold(route):
        held.append(route)

    pg.route(f"**/api/work/projects/{other['pid']}/chats/{other['cid']}", hold)
    pg.evaluate(f"location.hash = '#/c/{other['pid']}/{other['cid']}'")
    pg.wait_for_timeout(400)
    assert pg.locator("[data-guide=plan]").count() == 0 and pg.locator("[data-guide=start]").count() == 0
    assert held
    held[0].continue_()
    pg.wait_for_selector(".talk")
    assert pg.locator("[data-guide=plan]").count() == 0 and not pg.faults
