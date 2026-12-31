"""The document editor in a real browser, worked like a person would. After every part the page and the file must hold the same text."""
import os
import re
import socket
import threading
import time

import pytest
import word_docs as W

from deck_engine.studio import edit
from deck_engine.studio.edit import router
from deck_engine.studio.edit import word_flat as F

TEXT = """() => [...document.querySelectorAll('.wd p[data-p]')].map((p) => { let s = ''; (function w(n) { for (const c of n.childNodes) {
  if (c.nodeType === 3) s += c.data.replaceAll('\\u200b', ''); else if (c.hasAttribute('data-z') || c.classList.contains('e')) continue; else if (c.dataset.c) s += String.fromCharCode(+c.dataset.c); else w(c); } })(p); return s; })"""
AT = """([i, o, j, o2]) => { const ps = document.querySelectorAll('.wd p[data-p]'), pt = (p, off) => { let n = 0, hit = null; (function w(x) { for (const c of x.childNodes) { if (hit) return;
  if (c.nodeType === 3) { const l = c.data.replaceAll('\\u200b', '').length; if (n + l >= off && l) { hit = [c, Math.max(0, off - n)]; return; } n += l; } else if (c.hasAttribute('data-z') || c.classList.contains('e')) continue; else if (c.dataset.c) n++; else w(c); } })(p); return hit || [p, off ? p.childNodes.length : 0]; };
  document.querySelector('.wd').focus({ preventScroll: true }); const a = pt(ps[i], o), b = j == null ? a : pt(ps[j], o2); ps[j == null ? i : j].scrollIntoView({ block: 'center' }); getSelection().setBaseAndExtent(a[0], a[1], b[0], b[1]); }"""


@pytest.fixture(scope="module")
def serve(tmp_path_factory):
    import uvicorn
    from fastapi import FastAPI
    from fastapi.staticfiles import StaticFiles
    store = tmp_path_factory.mktemp("store")
    static = os.path.join(os.path.dirname(edit.__file__), "..", "static")
    app = FastAPI()
    from pathlib import Path
    app.include_router(router.build(lambda: store, Path(static).resolve()))
    app.mount("/static", StaticFiles(directory=Path(static).resolve()))
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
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
    def __init__(self, serve, chrome, blob, **o):
        self.store, self.url = serve
        self.m = edit.open_file(self.store, "t.docx", blob)
        self.c = chrome.new_context(viewport={"width": 1366, "height": 900}, locale="zh-CN", **o)
        self.c.grant_permissions(["clipboard-read", "clipboard-write"])
        self.g, self.errs = self.c.new_page(), []
        self.g.on("pageerror", lambda e: self.errs.append(str(e)))
        self.g.goto(f"{self.url}/edit/#/{self.m['id']}")
        self.g.wait_for_selector(".wd p[data-p]", timeout=20000)
        self.key = self.g.keyboard.press
        self.type = self.g.keyboard.type

    def dom(self):
        return self.g.evaluate(TEXT)

    def path(self):
        return edit.path(self.store, self.m["id"])[0]

    def file(self):
        with F.Doc(self.path()) as d:
            return [F.text_of(p) for p in F.paragraphs(d.body)]

    def xml(self):
        with F.Doc(self.path()) as d:
            return d.body

    def at(self, i, o, j=None, o2=None):
        self.g.evaluate(AT, [i, o, j, o2])
        self.g.wait_for_timeout(40)

    def same(self):
        """Everything typed is in the file and the page shows what the file has."""
        self.g.evaluate("() => ed.on.flush()")
        for _ in range(100):
            self.g.wait_for_timeout(60)
            if not self.g.evaluate("() => ed.busy") and self.dom() == self.file():
                break
        assert self.dom() == self.file()
        self.g.wait_for_timeout(250)
        assert self.dom() == self.file(), "still the same after the page read the file again"
        assert not self.errs, self.errs
        assert not self.g.locator(".e-toast.bad").count(), self.g.locator(".e-toast.bad").inner_text()
        return self.file()

    def find(self, words):
        return next(i for i, t in enumerate(self.dom()) if words in t)


@pytest.fixture
def pg(serve, chrome):
    p = Page(serve, chrome, W.rich())
    yield p
    p.c.close()


def test_typing_deleting_splitting_joining(pg):
    assert pg.dom() == pg.file()
    i = pg.find("占计划的")
    was = pg.dom()[i]
    pg.at(i, 4)
    pg.type("abc 好")
    pg.key("Backspace")
    pg.key("Delete")
    pg.type("X")
    now = was[:4] + "abc X" + was[5:]
    assert pg.dom()[i] == now
    pg.key("Enter")
    pg.type("新段")
    t = pg.same()
    assert t[i:i + 2] == [now[:9], "新段" + now[9:]]
    pg.key("Home")
    pg.key("Backspace")
    assert pg.same()[i] == now[:9] + "新段" + now[9:]
    pg.key("End")
    pg.key("Enter")
    pg.key("Enter")
    pg.type("第三")
    t = pg.same()
    assert t[i + 1:i + 3] == ["", "第三"]
    pg.at(i, 2, i + 2, 1)
    pg.type("合")
    assert pg.same()[i] == now[:2] + "合三"
    pg.key("Shift+Enter")
    pg.type("行")
    pg.key("Tab")
    pg.type("后")
    assert pg.same()[i] == now[:2] + "合\n行\t后三"


def test_chinese_input_is_written_when_the_word_is_chosen(pg):
    i = pg.find("占计划的")
    was, n = pg.dom()[i], len(edit.path(pg.store, pg.m["id"])[1]["steps"])
    cdp = pg.c.new_cdp_session(pg.g)

    def ime(*states, end):
        for s in states:
            cdp.send("Input.imeSetComposition", {"text": s, "selectionStart": len(s), "selectionEnd": len(s)})
            pg.g.wait_for_timeout(500)
        cdp.send("Input.insertText", {"text": end})
        pg.g.wait_for_timeout(60)
    pg.at(i, 2)
    ime("n", "ni", "ni'h", "ni'hao", end="你好")
    assert len(edit.path(pg.store, pg.m["id"])[1]["steps"]) == n, "half a word is never sent"
    pg.type("a")
    assert pg.same()[i] == was[:2] + "你好a" + was[2:]
    pg.key("Enter")
    pg.key("Enter")
    pg.key("ArrowUp")
    ime("z", "zhong", end="中")
    ime("w", "wen", end="文")
    t = pg.same()
    assert t[i + 1] == "中文"
    pg.type("x")
    cdp.send("Input.imeSetComposition", {"text": "sh", "selectionStart": 2, "selectionEnd": 2})
    pg.g.evaluate("() => ed.on.flush()")                    # the window is left in the middle of a word
    pg.g.wait_for_timeout(300)
    assert not any("sh" in t for t in pg.file())
    cdp.send("Input.insertText", {"text": "是"})
    pg.g.wait_for_timeout(60)
    assert pg.same()[i + 1] == "中文x是"
    pg.at(i, 1, i + 1, 1)                                   # an input method over a selection of two paragraphs
    ime("h", "he", end="合")
    pg.same()
    assert any("合" in x for x in pg.file())


def test_format_undo_and_redo(pg):
    i = pg.find("书签")
    pg.at(i, 0, i, 3)
    pg.key("Control+b")
    pg.same()
    assert pg.g.locator(".wd p[data-p]").nth(i).locator("span").first.evaluate("e => getComputedStyle(e).fontWeight") == "700"
    assert pg.g.get_by_role("button", name=re.compile("^加粗")).get_attribute("aria-pressed") == "true"
    pg.key("End")
    pg.key("Control+i")
    pg.type("斜")
    pg.same()
    r = [r for r in F.paragraphs(pg.xml())[i].iter(F.R) if "斜" in "".join(r.itertext())]
    assert r[0].find(f"{F.RPR}/{F.q('w:i')}") is not None
    t = pg.file()[i]
    pg.key("Control+z")
    pg.g.wait_for_timeout(300)
    assert pg.same()[i] == t[:-1]
    pg.key("Control+z")
    pg.g.wait_for_timeout(300)
    pg.key("Control+y")
    pg.g.wait_for_timeout(300)
    pg.key("Control+y")
    pg.g.wait_for_timeout(300)
    assert pg.same()[i] == t
    pg.type("没存的")                                         # typed and not sent yet: one undo takes back this, not the step before it
    pg.g.get_by_role("button", name=re.compile("^撤销")).click()
    pg.g.wait_for_timeout(300)
    assert pg.same()[i] == t


def test_size_font_and_colour_from_the_bar_with_and_without_a_selection(pg):
    i = pg.find("书签")
    pg.at(i, 0, i, 3)
    pg.g.get_by_label("字号").fill("18")
    pg.key("Enter")
    pg.g.wait_for_timeout(200)
    pg.at(i, 0, i, 3)
    pg.g.get_by_label("字体", exact=True).select_option("黑体")
    pg.at(i, 0, i, 3)
    pg.g.get_by_role("button", name="文字颜色").click()
    pg.g.get_by_role("button", name="#1F5FAE").click()
    pg.same()
    pr = next(r for r in F.paragraphs(pg.xml())[i].iter(F.R) if "书签里" in "".join(r.itertext())).find(F.RPR)
    assert (pr.find(F.q("w:sz")).get(F.VAL), pr.find(F.q("w:rFonts")).get(F.q("w:eastAsia")), pr.find(F.q("w:color")).get(F.VAL)) == ("36", "黑体", "1F5FAE")
    pg.at(i, 4)
    pg.g.get_by_label("字号").fill("30")
    pg.key("Enter")
    pg.type("大")
    pg.same()
    assert [r.find(f"{F.RPR}/{F.q('w:sz')}").get(F.VAL) for r in F.paragraphs(pg.xml())[i].iter(F.R) if "".join(r.itertext()) == "大"] == ["60"]


def test_the_style_box_lists_and_the_outline(pg):
    i = pg.find("负责人")
    pg.at(i, 2)
    pg.g.get_by_label("样式").select_option(label="标题 2")
    pg.g.wait_for_timeout(300)
    pg.same()
    assert "负责人" in pg.g.locator(".wd-toc").inner_text()
    pg.at(i + 3, 1)
    pg.key("End")
    pg.key("Enter")
    pg.type("新的一项")
    pg.same()
    assert pg.g.locator(".wd p[data-p]").nth(i + 4).get_attribute("data-n")
    pg.key("Enter")
    pg.g.wait_for_timeout(300)
    pg.key("Enter")
    pg.g.wait_for_timeout(400)
    pg.same()
    assert not pg.g.locator(".wd p[data-p]").nth(i + 5).get_attribute("data-n"), "Enter in an empty point ends the list"


def test_the_table_by_keyboard_and_buttons(pg):
    i = pg.find("东区")
    pg.at(i, 0)
    pg.key("Tab")
    pg.type("41")
    pg.key("Tab")
    pg.type("30")
    t = pg.same()
    assert t[i:i + 3] == ["东区", "41", "30"]
    n = len(t)
    pg.g.get_by_role("button", name="下面加行").click()
    pg.g.wait_for_timeout(300)
    assert len(pg.same()) == n + 4
    j = pg.find("66")
    pg.at(j, 2)
    pg.key("Tab")
    pg.key("Tab")
    pg.g.wait_for_timeout(400)
    pg.type("新行")
    t = pg.same()
    assert "新行" in t and F.TC in [a.tag for a in F.paragraphs(pg.xml())[t.index("新行")].iterancestors()]
    pg.at(pg.find("41"), 0, pg.find("30"), 2)
    pg.g.get_by_role("button", name="合并格子").click()
    pg.g.wait_for_timeout(300)
    pg.same()
    assert pg.xml().xpath("count(//w:gridSpan)", namespaces=F.NS) >= 2


def test_copy_paste_and_paste_from_word(pg):
    i = pg.find("占计划的")
    pg.at(i, 0, i + 1, 2)
    pg.key("Control+c")
    pg.key("ArrowRight")
    pg.at(pg.find("最后一页"), 0)
    pg.key("Control+v")
    pg.g.wait_for_timeout(500)
    t = pg.same()
    assert t[-2] == t[i] and t[-1].startswith(t[i + 1][:2] + "最后一页")
    html = """<html xmlns:o="urn:schemas-microsoft-com:office:office"><head><style>p{color:red}</style></head><body><!--StartFragment--><h1><span style='font-family:"等线 Light"'>来自 Word<o:p></o:p></span></h1>
      <p class=MsoListParagraph style='margin-left:21.0pt;text-indent:-21.0pt;mso-list:l0 level1 lfo1'><![if !supportLists]><span style='font-family:Wingdings;mso-list:Ignore'>l<span>&nbsp;&nbsp;</span></span><![endif]><span>第一点</span></p>
      <p class=MsoNormal>普通 <b>粗</b><span style='color:red'>红</span></p><table border=1><tr><td><p>甲</p></td><td><p>乙</p></td></tr></table><!--EndFragment--></body></html>"""
    pg.at(i, 0)
    pg.g.evaluate("""(h) => { const d = new DataTransfer(); d.setData('text/html', h); d.setData('text/plain', 'x'); document.querySelector('.wd').dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); }""", html)
    pg.g.wait_for_timeout(500)
    t = pg.same()
    a = t.index("来自 Word")
    assert t[a:a + 5] == ["来自 Word", "第一点", "普通 粗红", "甲", "乙"]
    ps = F.paragraphs(pg.xml())
    assert ps[a].find(f"{F.PPR}/{F.q('w:pStyle')}").get(F.VAL) == "Heading1" and ps[a + 1].find(f"{F.PPR}/{F.q('w:numPr')}") is not None
    assert not ps[a + 2].xpath(".//w:color", namespaces=F.NS), "the colour of the other document stays there"


def test_find_replace_track_and_comment(pg):
    pg.key("Control+f")
    pg.g.get_by_label("找什么").fill("区")
    assert "找到 3 处" in pg.g.locator("#side").inner_text()
    pg.g.get_by_label("换成").fill("区域")
    pg.g.get_by_role("button", name="全部替换").click()
    pg.g.wait_for_timeout(400)
    assert "东区域" in pg.same()
    pg.g.get_by_role("button", name="修改和批注").click()
    pg.g.get_by_label("记录修改（像 Word 的修订）").check()
    pg.g.wait_for_timeout(400)
    i = pg.find("负责人")
    pg.at(i, 1, i, 3)
    pg.type("改")
    pg.same()
    pg.g.wait_for_timeout(2200)
    assert pg.g.locator(".wd ins", has_text="改").count() == 1 and pg.g.locator(".wd del", has_text="责人").count() == 1
    pg.at(i, 0, i, 2)
    pg.g.get_by_role("button", name="修改和批注").click()
    pg.g.get_by_label("写批注").fill("请看")
    pg.g.get_by_role("button", name="加批注").click()
    pg.g.wait_for_timeout(400)
    assert "请看" in pg.g.locator("#side").inner_text()
    pg.g.get_by_role("button", name="全部接受").click()
    pg.g.wait_for_timeout(400)
    assert pg.same()[i].startswith("负改") and not pg.g.locator(".wd ins, .wd del").count()


def test_a_picture_is_resized_with_the_mouse_and_a_column_too(pg):
    img = pg.g.locator(".wd .ob[data-w]").first
    img.scroll_into_view_if_needed()
    w = float(img.get_attribute("data-w"))
    img.click()
    b = pg.g.locator(".wd-pick b").bounding_box()
    pg.g.mouse.move(b["x"] + 8, b["y"] + 8)
    pg.g.mouse.down()
    pg.g.mouse.move(b["x"] + 68, b["y"] + 20, steps=4)
    pg.g.mouse.up()
    pg.g.wait_for_timeout(500)
    pg.same()
    assert float(pg.g.locator(".wd .ob[data-w]").first.get_attribute("data-w")) > w + 20
    pg.key("Escape")
    td = pg.g.locator(".wd td", has_text="计划").first
    td.scroll_into_view_if_needed()
    b, g = td.bounding_box(), [x.get(F.q("w:w")) for x in pg.xml().iter(F.q("w:gridCol"))]
    pg.g.mouse.move(b["x"] + b["width"], b["y"] + 8)
    pg.g.mouse.down()
    pg.g.mouse.move(b["x"] + b["width"] + 40, b["y"] + 8, steps=4)
    pg.g.mouse.up()
    pg.g.wait_for_timeout(500)
    n = [x.get(F.q("w:w")) for x in pg.xml().iter(F.q("w:gridCol"))]
    assert int(n[1]) > int(g[1]) + 300 and int(n[2]) < int(g[2]) and n[0] == g[0]
    pg.same()


def timed(serve, chrome, blob, at):
    """Seconds to open, the middle milliseconds a key takes, and the page (the caller closes it)."""
    t = time.perf_counter()
    p = Page(serve, chrome, blob)
    seen = time.perf_counter() - t
    p.at(at, 3)
    p.g.evaluate("() => { window.__t = []; const r = document.querySelector('.wd'); r.addEventListener('keydown', () => { const a = performance.now(); requestAnimationFrame(() => setTimeout(() => __t.push(performance.now() - a))); }, true); }")
    p.type("typing in the middle of a long report " * 2, delay=30)
    lag = sorted(p.g.evaluate("() => __t"))
    return seen, lag[len(lag) // 2], p


def test_eighty_pages_open_and_typing_does_not_lag(serve, chrome):
    """A busy computer is slow at everything, so the long report is also held against a report of two pages on the same computer in the same minute."""
    seen0, lag0, p0 = timed(serve, chrome, W.long(2), 10)
    p0.c.close()
    seen, lag, p = timed(serve, chrome, W.long(), 900)
    try:
        print("opened", round(seen, 2), "against", round(seen0, 2), "key", round(lag), "against", round(lag0))
        assert "typing in the middle" in p.same()[900]
        assert seen < max(6, seen0 * 6) and lag < max(60, lag0 * 4), (seen, seen0, lag, lag0)
    finally:
        p.c.close()


def test_a_wish_is_shown_ticked_used_and_undone(pg, monkeypatch):
    from deck_engine.studio import kb_fill
    from deck_engine.studio.cases import ai
    monkeypatch.setattr(ai, "ready", lambda: (True, "ascend"))
    asked = []

    def model(system, prompt, *a, **k):
        asked.append(prompt)
        if len(asked) == 1:
            return {"ask": "短到什么程度？", "choices": ["一句话", "短一点就行"]}
        n = {m[2]: m[1] for m in re.finditer(r"^(\d+)\. (.*)$", prompt, re.M)}
        a_, b_ = next(v for k, v in n.items() if "占计划的" in k), next(v for k, v in n.items() if "书签" in k)
        return {"lines": {a_: "本周 12 个 站点，累计 86 个，占 71.7%。", b_: "书签，日期 2030-01-01，见脚注[[1]]。"}}
    monkeypatch.setattr(kb_fill, "ask", model)
    i = pg.find("占计划的")
    was = pg.dom()
    pg.at(i, 0, i + 1, len(was[i + 1]))
    pg.g.get_by_role("button", name=re.compile("^让 AI 改")).click()
    pg.g.get_by_role("button", name="更短").click()
    pg.g.get_by_role("button", name="短一点就行").click()
    pg.g.wait_for_selector("text=用上选中的")
    assert "短一点就行" in asked[1]
    side = pg.g.locator("#side")
    assert "数字变了" in side.inner_text() and side.locator("input[type=checkbox]:disabled").count() == 1
    assert pg.dom() == was == pg.file(), "nothing is changed before he says so"
    pg.g.get_by_role("button", name="用上选中的").click()
    pg.g.wait_for_timeout(500)
    t = pg.same()
    assert t[i] == "本周 12 个 站点，累计 86 个，占 71.7%。" and t[i + 1] == was[i + 1]
    pg.g.get_by_role("button", name=re.compile("^撤销")).click()
    pg.g.wait_for_timeout(400)
    assert pg.same() == was


def test_the_phone_layout_and_a_header(serve, chrome):
    p = Page(serve, chrome, W.rich())
    try:
        p.g.locator(".wd .hd").first.dblclick()
        p.g.locator("#side textarea").first.fill("新的页眉")
        p.g.locator("#side h2").click()
        p.g.wait_for_timeout(500)
        assert "新的页眉" in p.g.locator(".wd .hd").first.inner_text()
        p.g.set_viewport_size({"width": 390, "height": 800})
        p.g.reload()
        p.g.wait_for_selector(".wd.flow p[data-p]")
        p.g.wait_for_timeout(300)
        assert p.g.evaluate("() => document.documentElement.scrollWidth") <= 390
        i = p.find("负责人")
        p.at(i, 1)
        p.type("手机")
        assert p.same()[i].startswith("负手机责人")
    finally:
        p.c.close()


@pytest.mark.parametrize("seed", [1, 2])
def test_random_keys_and_the_page_still_shows_the_file(serve, chrome, seed):
    import random
    p, rnd, log = Page(serve, chrome, W.rich()), random.Random(seed), []
    keys = ["Enter", "Enter", "Backspace", "Backspace", "Delete", "Tab", "Shift+Enter", "ArrowUp", "ArrowDown", "ArrowLeft", "Shift+ArrowLeft", "Shift+ArrowRight", "Shift+ArrowDown", "Home", "End",
            "Control+b", "Control+i", "Control+Backspace", "Control+Delete", "Control+z", "Control+y", "Control+Alt+2", "Control+e", "Control+x", "Control+v"]
    try:
        for n in range(120):
            k = rnd.random()
            if k < .12:
                t = p.dom()
                i = rnd.randrange(len(t))
                o = rnd.randint(0, len(t[i].encode("utf-16-le")) // 2)
                log.append(("at", i, o))
                p.at(i, o)
            elif k < .5:
                s = "".join(rnd.choice("甲乙丙 abc12，") for _ in range(rnd.randint(1, 6)))
                log.append(s)
                p.type(s)
            else:
                s = rnd.choice(keys)
                log.append(s)
                p.key(s)
                if s.startswith("Control+") and s[-1] in "zye2v":
                    p.g.wait_for_timeout(200)
            if n % 10 == 9:
                try:
                    p.same()
                except AssertionError:
                    a, b = p.dom(), p.file()
                    raise AssertionError((seed, n, log[-14:], p.errs, p.g.locator(".e-toast").all_inner_texts(), [(x, y) for x, y in zip(a, b) if x != y][:3], len(a), len(b))) from None
        assert len(edit.path(p.store, p.m["id"])[1]["steps"]) > 12, "the keys did something"
        with F.Doc(p.path()) as d:
            assert len(d.body.xpath("//w:fldChar[@w:fldCharType='begin']", namespaces=F.NS)) == len(d.body.xpath("//w:fldChar[@w:fldCharType='end']", namespaces=F.NS))
    finally:
        p.c.close()


@pytest.mark.parametrize("width", [360, 390, 820, 1366])
def test_back_and_download_can_be_pressed_at_every_width(serve, chrome, width):
    """What stands on top at the middle of each control must be that control (the menu button of the shell lay over Back, Download was off the page)."""
    p = Page(serve, chrome, W.rich())
    try:
        p.g.set_viewport_size({"width": width, "height": 800})
        hidden = p.g.evaluate("""() => [...document.querySelectorAll('.e-top > .e-ib:first-child, .e-top > .btn:last-child')].concat(getComputedStyle(document.querySelector('.sh-menu')).display === 'none' ? [] : [document.querySelector('.sh-menu')])
          .filter((n) => { const b = n.getBoundingClientRect(), t = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2); return b.right > innerWidth || !(t && n.contains(t)); }).map((n) => n.className)""")
        assert hidden == []
    finally:
        p.c.close()
