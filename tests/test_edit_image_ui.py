"""The picture editor in a real browser, worked like a person would. The page and the download are drawn by two programs: here they are held against each other."""
import base64
import io
import os
import random
import re
import socket
import threading
import time
from pathlib import Path

import image_pics as P
import numpy as np
import pytest
from PIL import Image, ImageDraw

from deck_engine.studio import edit
from deck_engine.studio.edit import image as I
from deck_engine.studio.edit import image_ai, router

SHOTS = os.environ.get("IMAGE_SHOTS")            # a folder: the pages are kept there to look at


@pytest.fixture(scope="module")
def serve(tmp_path_factory):
    import uvicorn
    from fastapi import FastAPI
    from fastapi.staticfiles import StaticFiles
    store, static = tmp_path_factory.mktemp("store"), Path(edit.__file__).resolve().parents[1] / "static"
    app = FastAPI()
    app.include_router(router.build(lambda: store, static))
    app.mount("/static", StaticFiles(directory=static))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    while not server.started:
        time.sleep(.05)
    yield store, f"http://127.0.0.1:{port}"
    server.should_exit = True
    th.join(5)


@pytest.fixture(scope="module")
def chrome():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        for ch in ("chrome", "msedge", None):
            try:
                b = p.chromium.launch(channel=ch, args=["--no-sandbox"]) if ch else p.chromium.launch(args=["--no-sandbox"])
                break
            except Exception:
                b = None
        if b is None:
            if os.environ.get("CI"):
                pytest.fail("no Chrome, Edge or Playwright Chromium")
            pytest.skip("no Chrome, Edge or Playwright Chromium on this computer")
        yield b
        b.close()


class Page:
    def __init__(self, serve, chrome, im=None, steps=(), name="机房照片.png", **o):
        self.store, self.url = serve
        self.im = im or P.room()[0]
        self.m = edit.open_file(self.store, name, im if isinstance(im, bytes) else P.blob(self.im))
        for s in steps(self) if callable(steps) else steps:
            edit.step(self.store, self.m["id"], s)
        self.c = chrome.new_context(**{"viewport": {"width": 1366, "height": 768}, "locale": "zh-CN", **o})
        self.c.grant_permissions(["clipboard-read", "clipboard-write"])
        self.g, self.errs = self.c.new_page(), []
        self.g.on("pageerror", lambda e: self.errs.append(str(e)))
        self.g.goto(f"{self.url}/edit/#/{self.m['id']}")
        self.ready()
        self.key, self.type = self.g.keyboard.press, self.g.keyboard.type

    def ready(self):
        self.g.wait_for_function("() => typeof ed !== 'undefined' && ed.on && ed.on.now && document.querySelector('.im-foot .pc') && (ed.on.now.view.x || ed.on.now.view.y)", timeout=60000)
        self.g.wait_for_function("() => { const c = ed.on.shot(.05), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; for (let i = 3; i < d.length; i += 4) if (d[i]) return true; return false; }", timeout=60000)
        self.g.evaluate("() => document.fonts.ready")

    @property
    def now(self):
        return self.g.evaluate("() => { const n = ed.on.now; return { S: n.S, view: n.view, sel: n.sel, tool: n.tool, crop: n.crop && { ...n.crop, from: null }, area: n.area, trial: !!n.trial }; }")

    def path(self):
        return edit.path(self.store, self.m["id"])

    def file(self):
        return I.read(self.path()[0])

    def at(self, x, y):
        """A place of the picture (its pixels) on the screen."""
        v, b = self.now["view"], self.g.locator(".im-stage").bounding_box()
        return b["x"] + v["x"] + x * v["k"], b["y"] + v["y"] + y * v["k"]

    def drag(self, a, b, steps=6, up=True):
        m = self.g.mouse
        m.move(*self.at(*a))
        m.down()
        m.move(*self.at(*b), steps=steps)
        if up:
            m.up()

    def click(self, x, y, **k):
        self.g.mouse.click(*self.at(x, y), **k)

    def tool(self, name):
        self.g.click(f'.im-t[data-tool="{name}"]')

    def saved(self):
        """Everything is on disk, and the page shows the list of the disk."""
        self.g.evaluate("() => ed.on.flush()")
        near = lambda a, b: a == b if not isinstance(a, (int, float)) or isinstance(a, bool) or not isinstance(b, (int, float)) else abs(a - b) < .02
        same = lambda a, b: a.keys() == b.keys() and all(same(a[k], b[k]) for k in a) if isinstance(a, dict) and isinstance(b, dict) else len(a) == len(b) and all(map(same, a, b)) if isinstance(a, list) and isinstance(b, list) else near(a, b)
        for _ in range(120):
            self.g.wait_for_timeout(50)
            if not self.g.evaluate("() => ed.busy"):
                f, p = self.file(), self.now["S"]
                if same(f, p):
                    break
        assert same(self.file(), self.now["S"]), (self.file(), self.now["S"])
        assert not self.errs, self.errs
        assert not self.g.locator(".e-toast.bad").count(), self.g.locator(".e-toast.bad").inner_text()
        return self.file()

    def shot(self, name):
        if SHOTS:
            self.g.wait_for_timeout(250)
            self.g.screenshot(path=f"{SHOTS}/{name}.png")

    def pixels(self, k=0):
        d = self.g.evaluate("(k) => ed.on.shot(k).toDataURL('image/png')", k)
        return Image.open(io.BytesIO(base64.b64decode(d.split(",")[1])))


@pytest.fixture
def page(serve, chrome):
    made = []

    def make(*a, **k):
        made.append(Page(serve, chrome, *a, **k))
        return made[-1]
    yield make
    for p in made:
        p.c.close()


def apart(a, b):
    a, b = (np.asarray(i.convert("RGBA").convert("RGBa").convert("RGBA") if i.mode == "RGBA" else i.convert("RGBA")).astype(int) for i in (a, b))
    assert a.shape == b.shape, (a.shape, b.shape)
    d = np.abs(a * (a[..., 3:] > 8) - b * (b[..., 3:] > 8)).max(2)
    return float(d.mean()), float((d > 80).mean())


def holes():
    a = Image.new("RGBA", (500, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(a)
    d.ellipse([50, 50, 450, 350], fill=(40, 90, 200, 255))
    d.rectangle([200, 150, 300, 250], fill=(255, 200, 0, 120))
    return a


def with_pic(p):
    s = I.keep_pic(p.path()[0].parent, P.blob(P.room(300, 200)[0], "JPEG"))
    return [{"do": "add", "layer": q} for q in P.layers(500, 400)] + [{"do": "add", "layer": {"kind": "pic", "src": s["src"], "x": 60, "y": 200, "w": 150, "h": 100, "rot": 15, "share": .8}}, {"do": "adjust", "set": {"warm": 50}}]


ALL = [{"do": "add", "layer": q} for q in P.layers(1600, 1000)]
CASES = {"marks": (None, ALL, 1.2), "light": (None, [*ALL, {"do": "adjust", "set": {"light": 30, "contrast": 25, "colour": -40, "warm": 30, "sharp": 60}}], 1.2),
         "paper": (None, [{"do": "look", "look": "paper"}, *ALL[:4]], 1.2), "turned": (None, [*ALL, {"do": "turn", "by": 90}, {"do": "flip", "way": "h"}, {"do": "straighten", "angle": 7}], 3),
         "small": (None, [*ALL, {"do": "turn", "by": 180}, {"do": "crop", "ratio": "4:3"}, {"do": "size", "long": 900}], 6), "holes": (holes(), with_pic, 3)}


@pytest.mark.parametrize("case", CASES)
def test_the_page_looks_like_the_download(page, case):
    im, steps, most = CASES[case]
    p = page(im, steps)
    p.g.wait_for_timeout(700)
    mine, theirs = p.pixels(), I.result(p.path()[0])
    mean, wrong = apart(mine, theirs)
    assert mean < most and wrong < .009, (mean, wrong)
    # and what stands on the screen is that picture, made smaller
    p.shot(f"case-{case}")
    v, b = p.now, p.g.locator(".im-stage").bounding_box()
    c, k = v["S"]["crop"], v["view"]["k"]
    x, y, w, h = b["x"] + v["view"]["x"] + c[0] * k, b["y"] + v["view"]["y"] + c[1] * k, c[2] * k, c[3] * k
    seen = Image.open(io.BytesIO(p.g.screenshot())).convert("RGB").crop([round(x), round(y), round(x + w), round(y + h)])
    small = theirs.convert("RGBa").resize(seen.size, Image.Resampling.LANCZOS).convert("RGBA")
    solid = np.asarray(small)[..., 3] > 250
    d = np.abs(np.asarray(seen).astype(int) - np.asarray(small)[..., :3]).max(2)[solid]
    assert d.mean() < 7 and (d > 100).mean() < .012, (d.mean(), (d > 100).mean())


def test_every_tool_puts_its_thing_where_he_draws_it(page):
    p = page()
    for t, a, b in (("box", (200, 300), (500, 600)), ("circle", (600, 300), (800, 500)), ("arrow", (900, 800), (1200, 500)), ("line", (100, 900), (700, 850)), ("bracket", (1000, 200), (1060, 600)), ("shine", (480, 80), (890, 150)), ("hide", (480, 80), (890, 150)), ("tone", (900, 600), (1300, 900))):
        p.tool(t)
        p.drag(a, b)
        q = p.now["S"]["layers"][-1]
        got = (q["x1"], q["y1"], q["x2"], q["y2"]) if "x1" in q else (q["x"], q["y"], q["x"] + q["w"], q["y"] + q["h"])
        assert q["kind"] == t and max(abs(m - n) for m, n in zip(got, (*a, *b))) < 4, (t, got)
        assert p.now["tool"] == "select" and p.now["sel"] == [q["id"]]
    p.tool("num")
    p.click(300, 700)
    p.click(400, 700)
    p.key("Escape")
    s = p.saved()
    assert [q["n"] for q in s["layers"] if q["kind"] == "num"] == [1, 2] and len(s["layers"]) == 10
    p.shot("tools")


def test_text_with_a_chinese_keyboard(page):
    p = page()
    p.tool("text")
    p.click(200, 850)
    cdp = p.c.new_cdp_session(p.g)
    box = p.g.locator(".im-type")
    cdp.send("Input.imeSetComposition", {"text": "ji fang", "selectionStart": 7, "selectionEnd": 7})
    p.g.evaluate("() => document.querySelector('.im-type').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, isComposing: true, bubbles: true }))")
    assert box.count() == 1 and not p.now["S"]["layers"] and p.path()[1]["now"] == 0, "half a word is not written"
    cdp.send("Input.insertText", {"text": "机房"})
    p.type(" 3")
    p.key("Enter")
    cdp.send("Input.insertText", {"text": "请看这里"})
    p.shot("typing")
    p.key("Escape")
    s = p.saved()
    assert [q["text"] for q in s["layers"]] == ["机房 3\n请看这里"] and p.path()[1]["now"] == 1, "one text, one step"
    q = s["layers"][0]
    p.g.mouse.dblclick(*p.at(q["x"] + 60, q["y"] + 40))
    p.key("End")
    p.key("Control+End")
    p.type("!")
    p.click(1500, 900)
    assert p.saved()["layers"][0]["text"] == "机房 3\n请看这里!"
    p.g.mouse.dblclick(*p.at(q["x"] + 60, q["y"] + 40))
    p.key("Control+a")
    p.key("Delete")
    p.key("Escape")
    assert p.saved()["layers"] == [], "a text without letters is gone"


def test_the_words_break_in_the_box_as_on_the_picture(page):
    text = "这里要加一条桥架（宽 300 mm），从 A 柜走到门边。Cable tray 300 mm wide"
    p = page(steps=[{"do": "add", "layer": {"kind": "text", "id": "text1", "x": 200, "y": 300, "w": 420, "size": 44, "text": text}}])
    lines = p.g.evaluate("() => ed.on.lay(ed.on.now.S.layers[0]).lines.length")
    p.g.mouse.dblclick(*p.at(300, 340))
    own = p.g.evaluate("() => { const t = document.querySelector('.im-type'), h = t.style.height; t.style.height = '0'; const n = (t.scrollHeight - 2 * .2 * 44 * ed.on.now.view.k) / parseFloat(getComputedStyle(t).lineHeight); t.style.height = h; return n; }")
    assert abs(own - lines) < .3, (own, lines)
    p.key("Escape")
    assert p.path()[1]["now"] == 1, "nothing was changed, so no step"


def test_move_size_turn_keys_undo(page):
    p = page(steps=[{"do": "add", "layer": {"kind": "box", "id": "boxa", "x": 400, "y": 300, "w": 300, "h": 200, "width": 8}}])
    p.click(550, 300)
    assert p.now["sel"] == ["boxa"]
    p.drag((600, 420), (700, 530))
    q = p.saved()["layers"][0]
    assert abs(q["x"] - 500) < 12 and abs(q["y"] - 410) < 12
    p.drag((q["x"] + 300, q["y"] + 200), (q["x"] + 400, q["y"] + 300))
    r = p.saved()["layers"][0]
    assert abs(r["w"] - 400) < 12 and abs(r["h"] - 300) < 12 and abs(r["x"] - q["x"]) < .1
    k = p.now["view"]["k"]
    top = (r["x"] + r["w"] / 2, r["y"] - 22 / k)
    p.drag(top, (r["x"] + r["w"] + 200, r["y"] + r["h"] / 2))
    t = p.saved()["layers"][0]
    assert abs(t["rot"] - 90) < 1 and abs(t["x"] + t["w"] / 2 - r["x"] - r["w"] / 2) < .1
    n = p.path()[1]["now"]
    for _ in range(3):
        p.key("ArrowRight")
    p.key("Shift+ArrowDown")
    u = p.saved()["layers"][0]
    assert abs(u["x"] - t["x"] - 3) < .01 and abs(u["y"] - t["y"] - 10) < .01 and p.path()[1]["now"] == n + 1, "taps in a row are one step"
    p.key("Control+d")
    assert len(p.saved()["layers"]) == 2
    p.key("Delete")
    assert [x["id"] for x in p.saved()["layers"]] == ["boxa"]
    p.key("Control+z")
    p.g.wait_for_function("() => ed.on.now.S.layers.length === 2")
    end = p.path()[1]["now"] + 1
    for key, to in [("Control+z", n) for n in range(end - 2, 0, -1)] + [("Control+y", n) for n in range(2, end + 1)]:
        p.key(key)
        p.g.wait_for_function("(n) => ed.m.now === n && !ed.busy", arg=to)
    assert [x["id"] for x in p.saved()["layers"]] == ["boxa"] and abs(p.file()["layers"][0]["y"] - u["y"]) < .01


def test_wheel_space_and_fit(page):
    p = page()
    k, (x, y) = p.now["view"]["k"], p.at(1200, 400)
    p.g.mouse.move(x, y)
    p.g.mouse.wheel(0, -240)
    p.g.wait_for_timeout(200)
    assert p.now["view"]["k"] > k * 1.2 and np.hypot(*(np.array(p.at(1200, 400)) - (x, y))) < 1.5, "larger round the pointer"
    p.g.keyboard.down("Space")
    p.g.mouse.down()
    p.g.mouse.move(x - 100, y - 40, steps=3)
    p.g.mouse.up()
    p.g.keyboard.up("Space")
    assert np.hypot(*(np.array(p.at(1200, 400)) - (x - 100, y - 40))) < 1.5 and p.saved()["layers"] == []
    p.key("Control+0")
    assert p.now["view"]["k"] == pytest.approx(k, abs=.001)


def test_it_sticks_to_the_middle_and_shows_the_line(page):
    p = page(steps=[{"do": "add", "layer": {"kind": "box", "id": "boxa", "x": 300, "y": 300, "w": 200, "h": 100, "width": 8, "fill": True}}])
    k = p.now["view"]["k"]
    p.drag((400, 350), (800 + 4 / k, 500 - 4 / k), up=False)
    p.shot("snap")
    p.g.mouse.up()
    q = p.saved()["layers"][0]
    assert q["x"] + 100 == pytest.approx(800, abs=.01) and q["y"] + 50 == pytest.approx(500, abs=.01)
    p.g.click('.im-opt [aria-label="对齐"]')
    p.g.click(".im-pop >> text=靠右")
    assert p.saved()["layers"][0]["x"] == pytest.approx(1400, abs=.01)


def test_cut_turn_and_straighten(page):
    p = page(steps=ALL)
    p.tool("crop")
    p.g.click(".im-opt >> text=16:9")
    p.shot("crop")
    c = p.now["crop"]["crop"]
    assert c[2] / c[3] == pytest.approx(16 / 9, abs=.01)
    p.drag((c[0] + c[2], c[1] + c[3]), (c[0] + c[2] - 300, c[1] + c[3] - 100))
    d = p.now["crop"]["crop"]
    assert d[2] < c[2] - 100 and d[2] / d[3] == pytest.approx(16 / 9, abs=.01) and d[0] == pytest.approx(c[0], abs=.5)
    p.g.click('.im-opt [aria-label="向右转"]')
    p.g.click('.im-opt [aria-label="左右翻"]')
    p.g.locator(".im-opt input[type=range]").evaluate("(e) => { e.value = 6; e.oninput({ target: e }); }")
    p.shot("crop-turned")
    seen = p.now["crop"]
    p.key("Enter")
    s = p.saved()
    assert (s["turn"], s["flip"], abs(s["angle"])) == (seen["turn"], seen["flip"], 6) and p.path()[1]["now"] == len(ALL) + 1, "one step"
    for a, b in zip(seen["layers"], s["layers"]):
        for key in a:
            if isinstance(a[key], (int, float)) and not isinstance(a[key], bool):
                assert abs(a[key] - b[key]) < .02, (a["kind"], key, a[key], b[key])
            else:
                assert a[key] == b[key], (a["kind"], key)
    p.tool("crop")
    p.g.click('.im-opt [aria-label="向左转"]')
    p.key("Escape")
    assert p.saved() == s, "given up: nothing changed"


def test_light_by_slider_and_by_look_and_the_original_while_held(page):
    p = page()
    before = np.asarray(p.pixels(.2).convert("L")).mean()
    p.tool("adjust")
    p.shot("light")
    p.g.locator('.e-side input[aria-label="亮度"]').evaluate("(e) => { e.value = 50; e.oninput(); e.onchange(); }")
    assert p.saved()["adj"] == {"light": 50} and np.asarray(p.pixels(.2).convert("L")).mean() > before + 10
    p.g.click(".im-looks >> text=黑白")
    assert p.saved()["look"] == "grey"
    b = p.g.locator(".im-cmp").bounding_box()
    mid = [round(v) for v in p.at(1300, 600)]
    grey = Image.open(io.BytesIO(p.g.screenshot())).convert("RGB").getpixel(mid)
    p.g.mouse.move(b["x"] + 20, b["y"] + 10)
    p.g.mouse.down()
    p.g.wait_for_timeout(200)
    held = Image.open(io.BytesIO(p.g.screenshot())).convert("RGB").getpixel(mid)
    p.g.mouse.up()
    p.g.wait_for_timeout(200)
    after = Image.open(io.BytesIO(p.g.screenshot())).convert("RGB").getpixel(mid)
    assert max(grey) - min(grey) < 4 and held[0] - held[2] > 30 and after == grey
    p.g.click(".e-side >> text=全部还原")
    s = p.saved()
    assert s["adj"] == {} and s["look"] == "none"


def test_size_by_hand_and_exactly(page):
    p = page()
    p.tool("size")
    p.shot("size")
    p.g.fill('.e-side input[aria-label="宽"]', "800")
    p.key("Enter")
    p.saved()
    assert I.result(p.path()[0]).size == (800, 500) and "800 × 500" in p.g.inner_text(".im-foot")
    p.g.click(".e-side >> text=1920 × 1080")
    p.g.wait_for_function("() => document.querySelector('.im-foot').textContent.includes('1920 × 1080')")
    assert I.result(p.path()[0]).size == (1920, 1080)


PASTE = """async (b) => { const r = await fetch('data:image/png;base64,' + b), f = new File([await r.blob()], 'image.png', { type: 'image/png' }), d = new DataTransfer(); d.items.add(f);
  (document.activeElement || document.body).dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); }"""


def test_a_screenshot_is_pasted_and_layers_and_the_picture_are_copied(page):
    p = page()
    p.click(20, 20)
    p.g.evaluate(PASTE, base64.b64encode(P.blob(holes())).decode())
    p.g.wait_for_function("() => ed.on.now.S.layers.length === 1 && !ed.busy")
    q = p.saved()["layers"][0]
    assert q["kind"] == "pic" and q["w"] / q["h"] == pytest.approx(500 / 400, abs=.01)
    p.shot("pasted")
    p.key("Control+c")
    p.key("Control+v")
    p.g.wait_for_function("() => ed.on.now.S.layers.length === 2")
    s = p.saved()
    assert s["layers"][0]["src"] == s["layers"][1]["src"] and s["layers"][1]["x"] > s["layers"][0]["x"]
    p.key("Control+x")
    p.g.wait_for_function("() => ed.on.now.S.layers.length === 1")
    p.key("Escape")
    p.key("Control+c")
    p.g.wait_for_selector(".e-toast >> text=整张图已复制", timeout=20000)
    got = p.g.evaluate("""async () => { const i = (await navigator.clipboard.read())[0], b = await i.getType('image/png'), m = await createImageBitmap(b); return [m.width, m.height]; }""")
    assert got == [1600, 1000]
    p.saved()


def test_a_screenshot_pasted_on_the_opening_page_is_opened(page):
    p = page()
    p.g.goto(f"{p.url}/edit/")
    p.g.wait_for_selector(".e-drop")
    p.shot("opening")
    p.g.evaluate(PASTE, base64.b64encode(P.blob(holes())).decode())
    p.g.wait_for_selector(".im-stage", timeout=20000)
    p.ready()
    assert re.match(r"截图 \d\d-\d\d \d{4}\.png", p.g.inner_text(".e-top .name"))


def test_the_download_says_how_large_it_is(page):
    p = page(steps=ALL[:3])
    p.g.click(".e-top >> text=下载")
    p.g.wait_for_function("() => /\\d (KB|MB)$/.test(document.querySelector('.im-save .big').textContent)", timeout=30000)
    p.shot("download")
    assert "1600 × 1000" in p.g.inner_text(".im-save .big") and "真的去掉了" in p.g.inner_text(".im-save")
    kb = {}
    for f in ("png", "jpg", "webp", "pdf", "pptx"):
        p.g.click(f'.im-save [data-fmt="{f}"]')
        p.g.wait_for_function("() => /\\d (KB|MB)$/.test(document.querySelector('.im-save .big').textContent)", timeout=30000)
        with p.g.expect_download() as d:
            p.g.click(".im-save .row2 .accent")
        blob = Path(d.value.path()).read_bytes()
        kb[f] = len(blob)
        assert d.value.suggested_filename == f"机房照片.{f}" and blob[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"RIFF", b"%PDF", b"PK\x03\x04")
        p.g.click(".e-top >> text=下载")
        p.g.wait_for_selector(".im-save")
    assert kb["pptx"] > 5000


@pytest.fixture
def model(monkeypatch):
    said, answers = [], []

    def ask(prompt, uri):
        said.append((prompt, uri))
        return answers.pop(0)
    monkeypatch.setattr(image_ai.say, "__defaults__", (ask,))
    return said, answers


def test_a_wish_is_shown_first_and_one_undo_takes_it_back(page, model):
    said, answers = model
    p = page()
    p.tool("ai")
    p.shot("ai")
    answers.append(({"ask": "整张调亮，还是只调门后面？", "choices": ["整张", "只调门后面"]}, True))
    p.g.fill(".e-side textarea", "把背景调亮一点，箭头指着门")
    p.key("Enter")
    p.g.wait_for_selector(".e-side >> text=只调门后面")
    p.shot("ai-asks")
    answers.append(({"steps": [{"do": "light", "light": 25}, {"do": "mark", "shape": "arrow", "at": [.78, .2, .14, .58], "from": [.95, .05]}, {"do": "hide", "at": [.3, .08, .26, .07]}]}, True))
    p.g.click(".e-side .im-card button >> text=整张")
    p.g.wait_for_selector(".e-side >> text=就这样改")
    assert "整张" in said[1][0] and p.now["trial"] and p.path()[1]["now"] == 0 and p.now["S"]["layers"] == []
    p.shot("ai-shows")
    p.g.click(".e-side >> text=就这样改")
    p.g.wait_for_function("() => ed.m.now === 1 && !ed.on.now.trial && ed.on.now.S.layers.length === 2")
    assert p.path()[1]["steps"][0]["by"] == "model" and p.saved()["adj"] == {"light": 25}
    p.g.click('.e-top [aria-label^="撤销"]')
    p.g.wait_for_function("() => ed.on.now.S.layers.length === 0")
    assert p.file()["adj"] == {}


def test_he_marks_a_place_for_the_model_and_says_no(page, model):
    said, answers = model
    p = page()
    p.tool("ai")
    p.g.click(".e-side >> text=圈出一块地方")
    p.drag((480, 80), (890, 150))
    assert p.now["area"] and p.g.locator(".e-side >> text=取消圈出的地方").count() == 1
    answers.append(({"steps": [{"do": "hide", "at": [.3, .08, .26, .07], "how": "cover"}]}, False))
    p.g.fill(".e-side textarea", "这里盖住")
    p.g.click(".e-side >> text=看看效果")
    p.g.wait_for_selector(".e-side >> text=不要")
    assert "AREA the person marked: [0.3" in said[0][0] and "看不到图片" in p.g.inner_text(".e-side")
    p.g.click(".e-side .im-card >> text=不要")
    assert not p.now["trial"] and p.path()[1]["now"] == 0


def test_steps_at_random_the_page_and_the_disk_agree(page):
    p, r = page(), random.Random(11)
    for n in range(45):
        do = r.random()
        a, b = (r.uniform(50, 1500), r.uniform(50, 900)), (r.uniform(50, 1500), r.uniform(50, 900))
        c = p.now["S"]["crop"]
        inside = lambda q: (min(max(q[0], c[0] + 5), c[0] + c[2] - 5), min(max(q[1], c[1] + 5), c[1] + c[3] - 5))
        if do < .3:
            p.tool(r.choice(["box", "circle", "arrow", "line", "shine", "hide", "bracket", "tone"]))
            p.drag(inside(a), inside(b), steps=3)
        elif do < .5:
            p.drag(inside(a), inside(b), steps=3)
        elif do < .6:
            p.key(r.choice(["ArrowLeft", "Shift+ArrowUp", "Delete", "Control+d"]))
        elif do < .8:
            p.key(r.choice(["Control+z", "Control+z", "Control+y"]))
            p.g.wait_for_timeout(60)
        elif do < .9:
            p.tool("crop")
            p.g.click(f'.im-opt [aria-label="{r.choice(["向左转", "向右转", "左右翻", "上下翻"])}"]')
            p.key(r.choice(["Enter", "Escape"]))
        else:
            p.click(*inside(a))
        if n % 5 == 4:
            p.saved()
    p.saved()
    p.g.wait_for_timeout(400)
    mean, wrong = apart(p.pixels(), I.result(p.path()[0]))
    assert mean < 5 and wrong < .012, (mean, wrong)


def test_on_a_phone_with_a_finger(page):
    p = page(steps=[{"do": "add", "layer": {"kind": "box", "id": "boxa", "x": 400, "y": 300, "w": 500, "h": 300, "width": 12, "fill": True}}], viewport={"width": 390, "height": 760}, has_touch=True, is_mobile=True, device_scale_factor=2)
    assert p.g.evaluate("() => document.documentElement.scrollWidth") <= 390
    p.shot("phone")
    p.g.touchscreen.tap(*p.at(650, 450))
    assert p.now["sel"] == ["boxa"]
    p.shot("phone-selected")
    cdp = p.c.new_cdp_session(p.g)

    def touch(kind, *pts):
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(pts)]})
    a, b = p.at(650, 450), p.at(850, 600)
    touch("touchStart", a)
    for i in range(1, 6):
        touch("touchMove", (a[0] + (b[0] - a[0]) * i / 5, a[1] + (b[1] - a[1]) * i / 5))
    touch("touchEnd")
    q = p.saved()["layers"][0]
    assert abs(q["x"] - 600) < 40 and abs(q["y"] - 450) < 40
    k, (x, y) = p.now["view"]["k"], p.at(800, 500)
    touch("touchStart", (x - 30, y), (x + 30, y))
    for i in range(1, 6):
        touch("touchMove", (x - 30 - 12 * i, y), (x + 30 + 12 * i, y))
    touch("touchEnd")
    assert p.now["view"]["k"] == pytest.approx(3 * k, rel=.1) and p.saved()["layers"][0] == q, "two fingers show it larger and move nothing"
    for t in ("text", "crop", "adjust", "ai", "size", "layers"):
        p.tool(t)
        p.shot(f"phone-{t}")
        assert p.g.evaluate("() => document.documentElement.scrollWidth") <= 390, t
    small = p.g.evaluate("() => [...document.querySelectorAll('.im-t, .im-opt button, .e-side button, .im-foot button')].filter((b) => b.offsetParent && b.getBoundingClientRect().height < 32).map((b) => b.textContent)")
    assert not small, small


def test_everything_has_a_name_and_the_keyboard_gets_there(page):
    p = page(steps=ALL[:4])
    bare = p.g.evaluate("() => [...document.querySelectorAll('button, input, select, textarea')].filter((b) => b.offsetParent && !(b.textContent.trim() || b.getAttribute('aria-label') || b.title)).length")
    assert bare == 0
    p.g.locator(".im-stage").focus()
    p.key("Tab")
    first = p.now["sel"]
    p.key("Tab")
    assert len(first) == 1 and p.now["sel"] != first
    for _ in range(5):
        p.key("Tab")
    assert not p.g.evaluate("() => document.activeElement.classList.contains('im-stage')"), "Tab leaves the picture after the last thing"


def test_a_photo_of_24_million_pixels(page):
    """Held against a small picture, so a busy computer is not a fault."""
    big = P.blob(P.room(6000, 4000)[0], "JPEG", quality=88)
    few = P.blob(P.room(1500, 1000)[0], "JPEG", quality=88)

    def took(blob):
        t = time.time()
        p = page(blob, name="site.jpg")
        opened_ = time.time() - t
        p.tool("box")
        p.drag((p.now["S"]["w"] * .3, p.now["S"]["h"] * .3), (p.now["S"]["w"] * .5, p.now["S"]["h"] * .6))
        ms = p.g.evaluate("""async () => { const s = document.querySelector('.im-stage'), r = s.getBoundingClientRect(), v = ed.on.now.view, q = ed.on.now.S.layers[0], x = r.left + v.x + (q.x) * v.k, y = r.top + v.y + (q.y + q.h / 2) * v.k, go = (t, dx) => s.dispatchEvent(new PointerEvent(t, { clientX: x + dx, clientY: y + dx / 2, pointerId: 5, button: 0, bubbles: true }));
          const frame = () => new Promise(requestAnimationFrame); go('pointerdown', 0); const t = performance.now(); for (let i = 1; i <= 40; i++) { go('pointermove', i * 3); await frame(); } const d = (performance.now() - t) / 40; go('pointerup', 120); return d; }""")
        p.saved()
        return opened_, ms
    small, large = took(few), took(big)
    print("small", small, "24 MP", large)
    assert large[0] < small[0] + 6 and large[1] < max(small[1] * 2.2, 34), (small, large)
