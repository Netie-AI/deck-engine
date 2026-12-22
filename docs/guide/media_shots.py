"""Annotated pictures of the Media page for the guide: the real page, run here, with marks drawn where the buttons are.
    python docs/guide/media_shots.py [--only 02,05]     -> docs/guide/pics/media/<nn>-zh.jpg and <nn>-en.jpg
The picture models are a stand-in (tests/fake_plaza.py), so nothing is ordered and every name on the posters is invented.
A mark names a CSS selector, never a position: when the page moves, run this again. A selector that finds nothing stops the run."""
import argparse
import io
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(Path(__file__).parent)]
OUT = Path(__file__).parent / "pics" / "media"

from annotate import W, Walk, m  # noqa: E402

H, X = 840, 222                      # a small window: the words stay readable at half a page


def serve(store: str) -> int:
    os.environ.update(DECK_STUDIO_STORE=store, DECK_STUDIO_ENV="off", DECK_STUDIO_PREWARM="0", ASCEND_API_FREE="stand-in")
    for k in ("ASCEND_API_DEF", "ASCEND_API_KEY", "ASCEND_API_MAX", "PEXELS_API_KEY"):
        os.environ.pop(k, None)
    import fake_plaza
    from media_engine import plaza
    from PIL import Image
    real, turn = fake_plaza.scene, [0]

    def varied(*a, **k):                    # four candidates that differ, as real ones do
        turn[0] += 1
        im = Image.open(io.BytesIO(real(*a, **k))).convert("RGB")
        h, s, v = im.convert("HSV").split()
        im = Image.merge("HSV", (h.point(lambda x, d=(turn[0] % 4) * 9: (x - d) % 256), s, v)).convert("RGB")
        if turn[0] % 2:
            im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        b = io.BytesIO()
        im.save(b, "PNG")
        return b.getvalue()
    fake_plaza.scene = varied
    p = fake_plaza.Plaza({"stand-in": {plaza.IMAGE_MODEL, plaza.VIDEO_MODEL, plaza.VOICE_MODEL}}, {plaza.IMAGE_MODEL: .2, plaza.VIDEO_MODEL: 1.0})
    os.environ["MEDIA_BASE_URL"] = p.url
    import uvicorn
    from deck_engine.studio.app import create_app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    os.environ["DECK_STUDIO_PORT"] = str(port)
    srv = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(.1)
    return port


BRIEF = {"zh": "AI小课「十分钟做周报」\n时间：周四 12:30-13:00\n地点：5楼会议室\n主讲：示例同事\n带上自己的电脑\nhttps://example.com/class",
         "en": "Lunch class: \"A weekly report in ten minutes\"\nWhen: Thursday 12:30-13:00\nWhere: Level 5 meeting room\nSpeaker: Example Colleague\nBring your laptop\nhttps://example.com/class"}
SCENE = {"zh": "清晨的山谷，层叠的山脊，左侧低角度暖光，远景，薄雾质感", "en": "A valley at dawn, layered ridges, low warm light from the left, wide shot, soft mist texture"}
CLIP = {"zh": ("工程师在机房里核对机柜，左侧冷光，35mm 中景，金属机柜", "巡检三步", "先看指示灯\n再听风扇声", ["打开机柜门", "顺着指示灯看过去"]),
        "en": ("An engineer checks a rack in a server room, cool light from the left, 35mm medium shot, brushed metal", "Three checks", "First the lights\nThen the fan noise", ["opens the rack door", "looks along the lights"])}
LINES = {"zh": "先看指示灯\n再听风扇声\n最后关上柜门", "en": "First look at the lights\nThen listen to the fans\nLast, close the door"}


class Media(Walk):
    def go(self, path=""):
        self.pg.goto(self.base + "/media/#/")
        self.pg.goto(self.base + "/media/" + path)
        self.pg.wait_for_selector("#modes button")
        time.sleep(.8)

    def brief(self):
        self.pg.fill("#brief", BRIEF[self.lang])
        self.pg.evaluate("document.activeElement.blur(); document.querySelector('#brief').style.height = '172px'; document.querySelector('#brief').scrollTop = 0")

    def finish(self):
        for _ in range(400):
            time.sleep(.4)
            if self.pg.evaluate("()=>S.it && !S.job && location.hash.startsWith('#/i/')") and (self.pg.evaluate("()=>S.it.versions.length + S.it.pictures.length")):
                break
        else:
            raise SystemExit("the job did not finish")
        time.sleep(1.5)


def s00(w):
    w.size(900)
    w.pg.goto(w.base + "/#/")
    w.pg.wait_for_selector(".composer2 textarea")
    w.pg.fill(".composer2 textarea", w.z("做一张海报\n", "Make a poster\n") + BRIEF[w.lang])
    w.pg.click(".send")
    w.pg.wait_for_selector(".plan .btn.accent", timeout=60000)
    w.pg.click(".plan .btn.accent")
    w.pg.wait_for_selector(".res img", timeout=180000)
    time.sleep(2)
    w.pg.evaluate("document.querySelector('.thread2').scrollTop = 0")
    time.sleep(.6)
    z = w.z
    w.shot("00", [m(1, ".me2", z("写要什么，一行一件事", "say what you need, one thing per line"), area=z("你打的话", "Your words")), m(2, ".res .btn.accent", z("PNG、PDF、PPTX", "PNG, PDF, PPTX"), "circle", pad=0),
                  m(3, ".res .rh a[href*='/media/#']", z("换图、换版式、做视频", "another picture, layout or video"), "circle", pad=0), m(4, ".composer2 textarea", z("接着说就能改", "keep talking to change it"), area=z("对话框", "Message box"))], (0, 0, 1200, 900))


def s01(w):
    w.go()
    w.brief()
    time.sleep(3)
    z = w.z
    w.shot("01", [m(1, ".engines a[href='/media/']", z("从这里进来", "open this page")), m(2, "#modes", z("选做什么", "pick what to make"), "brace", side="right", area=z("类型", "Kind")),
                  m(3, "#brief", z("写你要的字", "type your words"), area=z("你的话", "Your words")), m(4, ".canvas", z("边写边变", "follows what you type"), area=z("预览", "Preview")), m(5, "#go", z("写好了按这里", "press when the words are right"), "circle"),
                  m(6, ".sh-lang", z("选中文或英文", "Chinese or English"), "circle", pad=1)])


def s02(w):
    w.go()
    w.brief()
    time.sleep(3)
    z = w.z
    w.shot("02", [m(1, ".blk .chips2", z("没头绪先点一个", "stuck? start from one"), area=z("样例", "Samples")), m(2, "#brief", z("一行一件事", "one thing per line"), "high", area=z("你的话", "Your words")),
                  m(3, ".words", z("自动分好，可以改", "sorted for you, edit any"), "brace", side="right", pad=0, area=z("文字，用真字排版", "Words, set as real type")), m(4, ".canvas", z("点图上的字也能改", "click a word here to edit"), area=z("预览", "Preview"))], (X, 56, W - X, 640))


def s03(w):
    w.go()
    w.brief()
    time.sleep(3)
    w.top("#like", 22)
    time.sleep(1.5)
    z = w.z
    w.shot("03", [m(1, ".blk:has(.lays) > .chips2", z("发到哪里就选哪种", "pick where it will be seen"), area=z("尺寸", "Size")), m(2, ".lays", z("点一下就换", "one click changes it"), "brace", side="right", pad=0, area=z("版式", "Layout")), m(3, ".pals", z("点一种", "pick one"), area=z("颜色", "Colours")),
                  m(4, "#like", z("借它的样子，不借字", "takes its look, not its words"), "circle"), m(5, ".blk:has(textarea.field):not(:has(#brief)) > h3 .btn", z("替你写画面", "writes the scene"), "circle")], (X, 56, W - X, 640))


def s04(w):
    w.go()
    w.brief()
    time.sleep(3)
    w.pg.evaluate("document.querySelector('.scroll').scrollTop = 99999")
    time.sleep(1)
    z = w.z
    w.shot("04", [m(1, "#fields > .blk:last-child > .chips2", z("生成、照片或不用图", "made, a photo or none"), area=z("图从哪来", "Picture source")), m(2, ".meter", z("80 以上再生成", "aim for 80"), area=z("画面分数", "Scene score")),
                  m(3, ".tips", z("绿色已有，黄色要补", "green is there, amber is missing"), "high", area=z("还缺什么", "What is missing")), m(4, ".pay:has(input[type=checkbox])", z("不勾就不花钱", "unticked: never spends"), area=z("付费同意", "Payment consent")),
                  m(5, ".mfoot .cost", z("按之前先看", "read before you press"), "circle", pad=0, area=z("费用", "Cost"))], (X, 186, W - X, 654))


def poster(w):
    if "poster" not in w.item:
        w.go()
        w.brief()
        time.sleep(3)
        w.pg.click("[data-lay=cover]")
        time.sleep(1.5)
        w.pg.click("#go")
        w.finish()
        w.item["poster"] = w.pg.evaluate("S.it.id")
    else:
        w.go("#/i/" + w.item["poster"])
        time.sleep(2)


def s05(w):
    poster(w)
    z = w.z
    w.shot("05", [m(1, ".tabs2 .seg", z("编辑中或成品", "editing or finished"), area=z("切换", "Switch")), m(2, ".below .dl", z("图片、PDF、PPTX", "picture, PDF, PPTX"), pad=2, area=z("下载", "Downloads")),
                  m(3, ".below .dl button", z("免费变成视频", "a free moving version"), "circle", pad=0), m(4, ".below .say", z("写一句话就改", "type one sentence"), area=z("一句话修改", "Change in words")),
                  m(5, ".verdict", z("分数和每项检查", "score and every check"), "high", area=z("检查结果", "Checks")), m(6, "#go", z("旧版本还在", "the old one stays"), "circle", pad=0)], (X, 56, W - X, 784), soft=.2)


def s06(w):
    w.size(700)
    w.go("#/picture")
    w.pg.fill("textarea", SCENE[w.lang])
    time.sleep(1.2)
    w.pg.click("#go")
    w.finish()
    z = w.z
    w.shot("06", [m(1, "textarea", z("只写画面，不写字", "describe it, no words in it"), area=z("画面", "The scene")), m(2, ".blk:has(.pick) .chips2:nth-of-type(2)", z("点一种", "pick one"), area=z("风格", "Style")), m(3, ".blk > h3 .seg", z("一次出几张", "how many at once"), "circle", area=z("几张", "How many")),
                  m(4, ".pcard.on", z("红框得分最高", "outlined: best score"), area=z("最好的一张", "Best picture")), m(5, ".pgrid2 > .blk:first-child .dl", z("保存，或接着做视频", "save, or start a clip"), pad=2, area=z("下一步", "Next steps"))], (X, 56, W - X, 644))


def s07(w):
    w.go("#/clip")
    sc, ti, cap, steps = CLIP[w.lang]
    w.pg.fill("textarea >> nth=0", sc)
    for i, x in enumerate(steps):
        w.pg.fill(f".words input >> nth={i}", x)
    f = w.pg.locator(".blk:last-of-type input.field:not([type=number])").last
    f.fill(ti)
    w.pg.fill("textarea >> nth=1", cap)
    w.pg.evaluate("document.querySelector('.scroll').scrollTop = 9999")
    time.sleep(1.5)
    w.pg.evaluate("document.querySelector('.scroll').scrollTop = 9999")
    w.still(["input[type=range]"])
    w.pg.wait_for_function("document.querySelector('.ct').style.opacity === '1'")
    z = w.z
    w.shot("07", [m(1, "input[type=range]", z("拖动选几秒", "drag to set the length"), "circle", pad=-2, area=z("秒数", "Seconds")), m(2, ".words", z("每 3 到 4 秒一个", "one every 3 to 4 seconds"), "brace", side="right", pad=0, area=z("动作", "Actions")), m(3, ".chips2:has(.pick:nth-child(5))", z("点一种", "pick one"), area=z("镜头", "Camera")),
                  m(4, ".blk:has(textarea[rows='2']) textarea", z("一行一条", "one per line"), area=z("字幕", "Captions")), m(5, ".cstage", z("先看，不花钱", "look first, free"), area=z("预演", "Rehearsal")), m(6, ".mfoot .cost", z("按之前先看", "read before you press"), "circle", pad=0, area=z("费用", "Cost"))], (X, 140, W - X, 700))


FILM = {"zh": "安全周\n进门先戴好头盔 | 进门之前，请先戴好安全帽。\n周二 14:00 消防演练", "en": "Safety week\nHelmets on at the gate | Please put your helmet on before the gate.\nFire drill Tuesday 14:00"}


def s10(w):
    w.size(940)
    w.pg.goto(w.base + "/video/")
    w.pg.wait_for_selector("textarea")
    w.pg.locator("textarea").first.fill(FILM[w.lang])
    time.sleep(2)
    z = w.z
    w.shot("10", [m(1, "#modes button:nth-child(4)", z("几行字变短片", "lines to a film"), "circle", pad=-2), m(2, "#brief", z("一行一个镜头", "one line, one shot"), area=z("要说的话", "Your lines")), m(3, ".nf-out", z("先看有哪些镜头", "see the shots first"), area=z("镜头表", "Shot list")), m(4, "#nfVoice", z("选谁来读", "who reads it"), area=z("配音", "Voice")),
                  m(5, "#makeBtn", z("免费", "free"), "circle", pad=0)], (X, 0, W - X, 940))


def s08(w):
    w.size(640)
    w.go("#/voice")
    w.pg.fill("textarea", LINES[w.lang])
    w.pg.click("#go")
    w.finish()
    z = w.z
    w.shot("08", [m(1, "textarea", z("一行一段", "one line, one file"), area=z("台词", "Lines")), m(2, ".blk .chips2", z("点一个", "pick one"), area=z("音色", "Voices")), m(3, "#go", z("开始读", "starts reading"), "circle"), m(4, ".vline audio", z("点播放", "press play"), area=z("试听", "Listen")), m(5, ".below .dl", z("声音和字幕", "sound and subtitles"), area=z("下载", "Downloads"))], (X, 0, W - X, 640))


def s09(w):
    w.go("#/library")
    w.pg.evaluate("document.querySelector('.lib > .small').style.display = 'none'")       # the folder of this run
    w.pg.hover(".li")
    time.sleep(.6)
    z = w.z
    w.shot("09", [m(1, "#modes button:last-child", z("做过的都在这里", "everything you made"), "circle", pad=-2), m(2, ".lib > .chips2", z("按类型找", "filter by kind"), area=z("筛选", "Filter")), m(3, ".li", z("点开继续改", "open it to go on"), area=z("一件成品", "One piece")), m(4, ".li .act", z("收藏或删除，可撤销", "star or delete, with undo"), "circle", pad=-3, area=z("小按钮", "Small buttons")), m(5, "#recent", z("刚做的几件", "the last ones"), area=z("最近", "Recent list"))], (0, 0, 1200, 560))


SHOTS = {f.__name__[1:]: f for f in (s00, s01, s02, s03, s04, s05, s06, s07, s10, s08, s09)}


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
            b = p.chromium.launch(channel="chrome")
            for lang in a.lang.split(","):
                import json
                import urllib.request as u
                for it in json.load(u.urlopen(base + "/api/media/items")):              # each language starts from an empty library
                    u.urlopen(u.Request(f"{base}/api/media/items/{it['id']}", method="DELETE"))
                u.urlopen(u.Request(base + "/api/media/memory/forget", method="POST", data=b""))
                cx = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=1.7, locale="zh-CN" if lang == "zh" else "en-US")
                cx.route("**/fonts.g*", lambda r: r.abort())
                cx.add_init_script(f"localStorage.setItem('ds-lang', '{lang}')")
                pg = cx.new_page()
                w = Media(pg, base, lang, OUT)
                for k, f in SHOTS.items():
                    if not a.only or k in a.only.split(","):
                        w.size(H)
                        f(w)
                cx.close()
            b.close()
    os._exit(0)                             # the server threads have nothing left to say


if __name__ == "__main__":
    main()
