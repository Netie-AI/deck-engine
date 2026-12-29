"""Annotated pictures of the front page, the results, the editors and the ready-made apps, for the playbook.
    python docs/guide/studio_shots.py [--only home,plan] [--lang zh]     -> docs/guide/pics/play/<name>-zh.jpg and -en.jpg
The real pages, run here with the examples that come with the app; no model is asked. The marks and their rules: annotate.py."""
import argparse
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request as u
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(HERE)]

from annotate import Walk, m  # noqa: E402
from media_shots import serve  # noqa: E402

OUT = HERE / "pics" / "play"
X = 264                                    # the menu on the left of the front page
PHOTO = ROOT / "deck_engine/studio/work/demos/c-review/files/现场照片_机柜列0.jpg"


class Studio(Walk):
    def api(self, path, body=None):
        r = u.Request(self.base + path, data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"}, method="POST")
        return json.load(u.urlopen(r))

    def at(self, path, sel, wait=1.0):
        self.pg.goto("about:blank")
        self.pg.goto(self.base + path)
        self.pg.wait_for_selector(sel, timeout=60000)
        time.sleep(wait)

    def finished(self, demo):
        if demo not in self.item:
            r = self.api(f"/api/work/demos/{demo}/finished")
            while json.load(u.urlopen(f"{self.base}/api/work/jobs/{r['job']}"))["state"] == "running":
                time.sleep(.5)
            self.item[demo] = f"/#/c/{r['pid']}/{r['cid']}"
        self.at(self.item[demo], ".res .thumbs img", 2)

    def app(self, name):
        """A ready-made app on its own server, as it runs when it is downloaded."""
        from app_studio import ready
        d = Path(tempfile.mkdtemp()) / name
        ready.make(name, self.lang, d, browser=False)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        p = subprocess.Popen([sys.executable, str(d / "server.py"), "--port", str(port), "--no-browser"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.item.setdefault("procs", []).append(p)
        time.sleep(1.6)
        self.pg.goto(f"http://127.0.0.1:{port}/")
        self.pg.wait_for_selector("nav.tabs a")
        time.sleep(1.5)
        return d, f"http://127.0.0.1:{port}/"


def home(w):
    w.size(860)
    w.at("/#/", ".tile")
    z = w.z
    w.shot("home", [m(1, ".composer2 textarea", z("用自己的话写要做什么", "say what you need, any words"), area=z("输入框", "Message box")), m(2, ".composer2 .bar .btn:first-child", z("放文件，几份都行", "add files, as many as you have"), "circle", pad=0),
                    m(3, ".send", z("写好了按这里", "press when ready"), "circle", pad=-1), m(4, ".composer2 select", z("不选也行，它会判断", "leave it, it works it out"), "circle", pad=0), m(5, ".tile", z("点一下，资料已备好", "one click, papers included"), name=z("表格变汇报胶片", "Rollout status for a sponsor")),
                    m(6, ".engines a[href='/#/play']", z("全部例子在这里", "every example is here"))], (0, 0, 1200, 860))


def play(w):
    w.size(980)
    w.at("/#/play/slides", ".play img", 2)
    w.pg.wait_for_function("[...document.querySelectorAll('.play img')].slice(0,3).every(i => i.complete && i.naturalWidth)")
    z = w.z
    w.shot("play", [m(1, ".tabs2", z("按要做的东西选", "pick what you want to make"), area=z("分类", "Kinds")), m(2, ".play .sayit .btn", z("复制要打的话", "copies the line to type"), "circle", pad=0), m(3, ".play ol", z("每一步按哪里", "what to press at each step"), "brace", side="right", pad=0, area=z("步骤", "Steps")),
                    m(4, ".play .acts .btn:first-child", z("资料放好，你来发送", "papers in, you press send"), "circle", pad=0), m(5, ".play .acts .btn:nth-child(2)", z("不用模型，几秒就有", "no model, ready in seconds"), "circle", pad=0),
                    m(6, "a[href$='pack.zip']", z("资料、提示词、成品", "papers, prompts, finished files"), name=z("下载示例包", "Download the pack"))], (0, 0, 1200, 980))


def plan(w):
    w.size(1060)
    w.at("/#/", ".tile")
    d = w.api("/api/work/demos/" + w.z("a-analysis", "g-rollout"))
    w.at(f"/#/c/{d['pid']}/{d['cid']}", ".composer2 textarea")
    w.api(f"/api/work/projects/{d['pid']}/chats/{d['cid']}/say", {"text": d["say"], "files": d["files"]})
    w.at(f"/#/c/{d['pid']}/{d['cid']}", ".plan .btn.accent", 1.5)
    w.pg.evaluate("document.querySelectorAll('.plan .note.warn').forEach(x => x.remove()); document.querySelector('.thread2').scrollTop = 0")
    time.sleep(.5)
    z = w.z
    asks = [m(3, ".ask2", z("最多三个，不答也能做", "three at most, skip if you like"), area=z("它的问题", "Its questions"))] if w.pg.query_selector(".ask2") else []
    w.shot("plan", asks + [m(1, ".me2", z("和你打的一样", "just as you typed it"), area=z("你打的话", "Your words")), m(2, ".plan .kv > .choice2", z("不对就点一下换", "wrong? click another"), area=z("做成什么", "What it makes")),
                    m(4, ".plan .go .accent", z("看清楚了按这里", "press when it is right"), "circle", pad=0), m(5, ".plan .go .ghost", z("改页数、标题、要求", "pages, title, request"), "circle", pad=0)], (X, 0, 1200 - X, 1060))


def result(w):
    w.size(840)
    w.finished("c-review")
    w.pg.evaluate("document.querySelector('.thread2').scrollTop = 0")
    time.sleep(.6)
    z = w.z
    w.shot("result", [m(1, ".res .rh button:nth-of-type(1)", z("一页一页看，点图能换", "page by page, click to change"), "circle", pad=0), m(2, ".res .rh button:nth-of-type(2)", z("内容不变，换一套样子", "same content, new look"), "circle", pad=0), m(3, ".res .rh a.accent", z("PowerPoint 文件", "the PowerPoint file"), "circle", pad=0),
                      m(4, ".res .thumbs", z("点一页放大", "click a page to open it"), area=z("所有页", "All pages")), m(5, ".composer2 textarea", z("说第几页怎么改", "say which page and what"), area=z("对话框", "Message box"))], (X, 0, 1200 - X, 840))


def swap(w):
    w.size(1080)
    w.finished("a-analysis")
    w.pg.click(".res .rh button:nth-of-type(1)")
    w.pg.wait_for_selector(".vlist button")
    w.pg.click(".vlist button:nth-child(3)")
    time.sleep(1)
    w.pg.click(".spot >> nth=0")
    w.pg.wait_for_function("[...document.querySelectorAll('.forms2 img')].length > 1 && [...document.querySelectorAll('.forms2 .ph2')].every(x => x.querySelector('img') || !x.textContent.includes('…'))", timeout=90000)
    time.sleep(1)
    z = w.z
    w.shot("swap", [m(1, ".vlist", z("点一页", "pick a page"), "brace", side="right", pad=0, area=z("页", "Pages")), m(2, ".spot.on", z("点要换的图", "click what should change"), area=z("选中的图", "Picked chart")), m(3, ".forms2", z("数字不变，几秒换好", "figures stay, seconds"), area=z("换一种画法", "Show it another way")),
                    m(4, ".vside textarea", z("只改这一页", "only this page changes"), area=z("这一页怎么改", "What to change")), m(5, ".vside .btn.primary", z("写好按这里", "press when written"), "circle", pad=0)], (0, 0, 1200, 1080))


def apps(w):
    w.size(900)
    w.at("/app/", ".akind.ready img", 1.5)
    w.pg.evaluate("document.querySelector('.akind.ready').closest('.sect, .akinds, div').scrollIntoView({block: 'start'})")
    w.pg.evaluate("(() => { let e = document.querySelector('.akind.ready'); while (e && e.scrollHeight <= e.clientHeight + 4) e = e.parentElement; e.scrollTop += document.querySelector('.akind.ready').getBoundingClientRect().top - 150; })()")
    w.pg.wait_for_function("[...document.querySelectorAll('.akind.ready img')].slice(0, 6).every(i => i.complete && i.naturalWidth)")
    time.sleep(1)
    z = w.z
    w.shot("apps", [m(1, "#ready-erp", z("一套完整的系统", "a whole system"), name="ERP"), m(2, "#ready-erp .ract .btn:first-child", z("先看效果", "see how it works"), "circle", pad=0), m(3, "#ready-crm360 .ract .btn:nth-child(2)", z("直接开始用", "start using it"), "circle", pad=0),
                    m(4, "#ready-erp .ract a", z("照列名填，再导入", "fill in and import"), "circle", pad=0)], (222, 0, 978, 900))


def erp(w):
    w.size(840)
    d, base = w.app("erp")
    z = w.z
    w.shot("erp", [m(1, "nav.tabs", z("一项业务一页", "one page per kind of work"), "brace", side="right", pad=-4, area=z("菜单", "Menu")), m(2, ".kpis, .grid .w", z("当天算出来的", "worked out today"), area=z("关键数", "Key figures")), m(3, "button.find", z("客户、订单一起搜", "customers and orders at once"), "circle", pad=0, name=z("搜索全部", "Search")),
                   m(4, "button.who", z("修改会记在你名下", "changes carry your name"), "circle", pad=0), m(5, "#filters select", z("只看一个人的", "one person only"), "circle", pad=0, area=z("筛选", "Filter"))], (0, 0, 1200, 840))
    c = sqlite3.connect(d / "app.db")
    t = json.loads((d / "app.json").read_text("utf-8"))["tables"]["orders"]
    status = next(k for k, v in t["columns"].items() if v.get("options"))
    key = c.execute(f"SELECT {t.get('key', 'id')} FROM orders WHERE {status} = ? ORDER BY 1 DESC", (z("已确认", "Confirmed"),)).fetchone()[0]
    w.pg.goto(base + f"#/r/orders/{key}")
    w.pg.wait_for_selector("#drawer .acts.do button")
    time.sleep(1.2)
    w.shot("order", [m(1, "#drawer .acts.do button:nth-child(1)", z("库存自动扣", "stock goes down by itself"), "circle", pad=0), m(2, "#drawer .acts.do button:nth-child(2)", z("发票和明细自动写好", "invoice and lines are written"), "circle", pad=0), m(3, "#drawer .acts.do > *:last-child", z("一张 A4 单据", "one A4 page"), "circle", pad=0),
                     m(4, "#drawer .notes textarea, #drawer .rel", z("明细都连着", "everything linked to it"), area=z("相关记录", "Linked records"))], (300, 0, 900, 840))


def room(w):
    w.size(840)
    w.app("dcroom")
    z = w.z
    w.shot("room", [m(1, ".space-host svg", z("拖动转，点机柜看设备", "drag to turn, click a rack"), area=z("3D 机房", "3D room"), pad=-4), m(2, ".space-bar", z("转、放大、从上往下看", "turn, zoom, look from above"), area=z("视角", "View")), m(3, "#tab-load", z("每个机柜用了多少", "what each rack draws"), "circle", pad=-2)], (0, 0, 1200, 840))


def part(w):
    w.size(840)
    w.app("parts3d")
    z = w.z
    w.shot("part", [m(1, ".space-host svg", z("改尺寸，图跟着变", "change a size, it follows"), area=z("3D 模型", "3D model"), pad=-4), m(2, ".space-bar .primary", z("交给打印机的文件", "the file for the printer"), "circle", pad=0), m(3, "#filters select", z("换一个产品看", "look at another product"), "circle", pad=0, area=z("产品", "Product")), m(4, "#tab-plan", z("要多少料、多少时间", "material and time"), "circle", pad=-2)], (0, 0, 1200, 840))


def mark(w):
    w.size(960)
    w.at("/annotate/", ".drop")
    with w.pg.expect_file_chooser() as f:
        w.pg.click(".drop")
    f.value.set_files(str(PHOTO))
    w.pg.wait_for_selector(".stage .in img")
    time.sleep(.6)
    z = w.z
    b = w.pg.query_selector(".stage .in").bounding_box()
    for shape, x, y, a, h, name in (("box", .07, .22, .133, .585, z("机柜 A01", "Rack A01")), ("circle", .36, .235, .12, .055, z("A03 第 1 台服务器", "Server 1 in A03")), ("arrow", .7, .15, 0, 0, "")):
        w.pg.click(f"[data-shape={shape}]")
        w.pg.mouse.move(b["x"] + x * b["width"], b["y"] + y * b["height"])
        w.pg.mouse.down()
        w.pg.mouse.move(b["x"] + (x + a) * b["width"], b["y"] + (y + h) * b["height"], steps=5)
        w.pg.mouse.up()
        time.sleep(.3)
        w.pg.keyboard.type(name)
    w.pg.evaluate("document.querySelector('.main').scrollTop = 0; document.activeElement.blur()")
    time.sleep(.5)
    w.shot("mark", [m(1, ".tools .btn:first-child", z("照片、截图、图纸", "photo, screenshot, drawing"), "circle", pad=0), m(2, "[data-shape=box]", z("四种形状，选一种", "four shapes, pick one"), "circle", pad=0), m(3, ".stage .in", z("在图上拖一下", "drag on it"), area=z("你的图", "Your picture")), m(4, "#mk0 input.name", z("照铭牌写，必填", "as on the plate, required"), area=z("名字", "Name")),
                    m(5, "[data-get=pptx]", z("标注还能再改", "marks stay editable"), "circle", pad=0), m(6, "[data-get=png]", z("发消息用", "for a message"), "circle", pad=0)],
           (X, 0, 1200 - X, 960), room={".tools": "84px 0 92px", "#mk0": "78px 0 10px"})


def book(w):
    w.size(980)                             # one height from start to end: the board is drawn once
    w.at("/doc/workbook/", "#exl button", 1.5)
    w.pg.click("#exl button:first-child")
    w.pg.wait_for_selector("#rerun")
    time.sleep(1.5)
    z = w.z
    w.shot("book", [m(1, "#prompt", z("写清给谁看、看哪几个数", "who reads it, which figures"), area=z("要求", "Request")), m(2, "#pick", z("Excel、CSV、SQLite", "Excel, CSV, SQLite"), "circle", pad=0), m(3, "#files", z("可以一次放很多份", "many at once"), area=z("已放的文件", "Files added")),
                    m(4, "#look", z("看不出来的它会问", "it asks what it cannot see"), "circle", pad=0), m(5, "#rerun", z("示例不用回答问题", "an example needs no answers"), "circle", pad=0)], (222, 0, 978, 560))
    w.pg.click("#rerun")
    w.pg.wait_for_selector("a[href*='xlsx'], a[download]", timeout=240000)
    time.sleep(3)
    w.pg.evaluate("document.querySelector(\"a[href*='xlsx'], a[download]\").scrollIntoView({block: 'center'})")
    time.sleep(1.5)
    w.pg.evaluate("(() => { let e = document.querySelector('#dx'); const y = e.getBoundingClientRect().top; while (e && e.scrollHeight <= e.clientHeight + 4) e = e.parentElement; (e || document.scrollingElement).scrollTop += y - 90; })()")
    time.sleep(1.5)
    w.shot("dash", [m(1, "#dx", z("公式都在格子里", "live formulas in the cells"), "circle", pad=0), m(2, "#dh", z("一个网页，断网能看", "one web file, works offline"), "circle", pad=0), m(3, "#ds", z("换文件照样能重出", "make it again with new files"), "circle", pad=0), m(4, "iframe", z("点一下就筛选", "click to filter"), area=z("看板", "Board"))], (222, 0, 978, 980))


def skills(w):
    w.size(760)
    w.at("/#/skills", ".cards3 .tile", 1.2)
    z = w.z
    w.shot("skills", [m(1, ".tabs2", z("教它、记住、接资料", "teach, remember, connect"), area=z("三页", "Three pages")), m(2, ".cards3 .tile .primary", z("写一句，它写出技能", "one line, it writes the skill"), "circle", pad=0), m(3, ".cards3 .tile:nth-child(2) .btn", z("装别人给的技能", "install one you were given"), "circle", pad=0),
                      m(4, ".tile:has(.acts)", z("点「看和改」改成你们的做法", "open it, make it yours"), area=z("一个技能", "One skill"))], (X, 0, 1200 - X, 760))


def connect(w):
    w.size(760)
    w.at("/#/connect", ".res .go .accent", 1.5)
    w.pg.evaluate("document.querySelectorAll('.lines2 input').forEach(x => { x.value = '' }); [...document.querySelectorAll('.res .small, .res p, .lines2 + *')].filter(x => /https?:|\\.com/.test(x.textContent) && !x.querySelector('input')).forEach(x => { x.style.visibility = 'hidden' })")            # an address is the reader's own
    z = w.z
    w.shot("connect", [m(1, ".lines2 .choice2", z("公司内容只用昇腾", "company content: Ascend only"), area=z("用哪一家", "Provider")), m(2, ".lines2 .fl:nth-child(3) input", z("自己的 key，别给别人", "your own key, never shared"), area=z("免费 key", "Free key")), m(3, ".res .go .accent", z("约 30 秒，看到已连上", "30 seconds, then connected"), "circle", pad=0),
                       m(4, ".cards3 .tile", z("只读，不会改你的文件", "reads only, changes nothing"), name=z("本机文件夹", "Local folder"))], (X, 0, 1200 - X, 760))


def wait(w):
    """Work in progress: the same card on every page. The first run teaches the time, the second shows it."""
    w.size(700)
    w.finished("c-review")
    r = w.api("/api/work/demos/c-review/finished")
    w.pg.goto("about:blank")
    w.pg.goto(f"{w.base}/#/c/{r['pid']}/{r['cid']}")
    w.pg.wait_for_function("document.querySelectorAll('.lv-steps li').length >= 2 && document.querySelector('.lv-left').textContent")
    # the card is held still for the picture: its own timer goes on behind it
    w.pg.evaluate("() => { const a = document.querySelector('.lv'), b = a.cloneNode(true), css = document.createElement('style'); css.textContent = '.lv *, .lv *::after { animation-play-state: paused !important; transition: none !important }'; document.head.append(css); window.fetch = () => new Promise(() => {}); a.replaceWith(b); }")
    z = w.z
    w.shot("wait", [m(1, ".lv-bar", z("量出来的，不会倒退", "measured, never goes back"), area=z("进度条", "Progress bar"), pad=4), m(2, ".lv-left", z("按这台电脑之前几次算", "from earlier runs on this computer"), "circle", pad=0, area=z("剩余时间", "Time left")), m(3, ".lv-steps", z("做到哪一步，每步多久", "which step, and how long each took"), area=z("步骤", "Steps")),
                    m(4, ".sh-act", z("在哪一页都看得到", "seen from every page"), "circle", pad=-2, area=z("正在做的事", "What runs"))], (0, 0, 1200, 700))


def cases(w):
    w.size(620)
    w.at("/cases/", ".box .btn", 1.5)
    z = w.z
    w.shot("cases", [m(1, ".two .box:nth-child(1) .btn:nth-of-type(2)", z("放这个项目的资料", "then add the project's papers"), "circle", pad=0), m(2, ".two .box:nth-child(2) .btn", z("一份历史胶片加它的资料", "one past deck and its papers"), "circle", pad=0), m(3, "#klist", z("教过的都在这里", "the types it knows"), area=z("胶片类型", "Deck types"))], (0, 0, 1200, 620))


SHOTS = {f.__name__: f for f in (home, play, plan, result, swap, apps, erp, room, part, mark, book, skills, connect, wait, cases)}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--only", default="")
    a.add_argument("--lang", default="zh,en")
    a = a.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as tmp:
        base = f"http://127.0.0.1:{serve(tmp)}"
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome", args=["--disable-site-isolation-trials", "--disable-features=IsolateSandboxedIframes"])       # a frame of its own process is drawn at the wrong scale
            for lang in a.lang.split(","):
                cx = b.new_context(viewport={"width": 1200, "height": 840}, device_scale_factor=1.7, locale="zh-CN" if lang == "zh" else "en-US")
                cx.route("**/fonts.g*", lambda r: r.abort())
                cx.add_init_script(f"try {{ localStorage.setItem('ds-lang', '{lang}') }} catch (e) {{}}")
                w = Studio(cx.new_page(), base, lang, OUT)
                try:
                    for k, f in SHOTS.items():
                        if not a.only or k in a.only.split(","):
                            f(w)
                finally:
                    for q in w.item.get("procs", []):
                        q.terminate()
                cx.close()
            b.close()
    os._exit(0)                             # the server threads have nothing left to say


if __name__ == "__main__":
    main()
