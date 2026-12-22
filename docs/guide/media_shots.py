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
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = Path(__file__).parent / "pics" / "media"

W, H, X = 1200, 840, 222                      # a small window: the words stay readable at half a page
MARK_JS = r"""
({marks, clip, soft}) => {
  document.querySelector('#gmarks')?.remove();
  const NS = 'http://www.w3.org/2000/svg', RED = '#E5342B', W = innerWidth, H = innerHeight;
  const el = (t, a, p) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); p && p.append(e); return e; };
  const svg = el('svg', {id: 'gmarks', width: W, height: H, viewBox: `0 0 ${W} ${H}`}); svg.style.cssText = 'position:fixed;inset:0;z-index:99999;pointer-events:none;font-family:"Noto Sans SC","Noto Sans CJK SC","Microsoft YaHei",Inter,sans-serif';
  const defs = el('defs', {}, svg), mk = el('marker', {id: 'gah', viewBox: '0 0 10 10', refX: 8, refY: 5, markerWidth: 5.2, markerHeight: 5.2, orient: 'auto-start-reverse'}, defs); el('path', {d: 'M0 0L10 5L0 10z', fill: RED}, mk);
  document.body.append(svg);
  const missing = [], boxes = [], todo = [];
  for (const m of marks) {
    const els = [].concat(m.on).flatMap(s => { const f = [...document.querySelectorAll(s)].filter(e => e.getClientRects().length); if (!f.length) missing.push(s); return m.all ? f : f.slice(0, 1); });
    if (!els.length) continue;
    const rs = els.map(e => e.getBoundingClientRect()), p = m.pad ?? 5;
    let x0 = Math.min(...rs.map(r => r.left)) - p, y0 = Math.min(...rs.map(r => r.top)) - p, x1 = Math.max(...rs.map(r => r.right)) + p, y1 = Math.max(...rs.map(r => r.bottom)) + p;
    x0 = Math.max(clip.x + 3, x0); y0 = Math.max(clip.y + 3, y0); x1 = Math.min(clip.x + clip.width - 3, x1); y1 = Math.min(clip.y + clip.height - 3, y1);
    if (x1 - x0 < 8 || y1 - y0 < 8) { missing.push([].concat(m.on)[0] + ' is outside the picture'); continue; }
    const g = el('g', {}, svg), st = {fill: 'none', stroke: RED, 'stroke-width': 3};
    if (m.how === 'circle') el('ellipse', {cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, rx: (x1 - x0) / 2 + 8, ry: (y1 - y0) / 2 + 7, ...st, 'stroke-width': 3.5}, g);
    else if (m.how === 'high') { const d = document.createElement('div'); d.className = 'ghigh'; d.style.cssText = `position:fixed;left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px;background:#FFE76B;mix-blend-mode:multiply;border-radius:6px;z-index:99998;pointer-events:none`; document.body.append(d); }
    else if (m.how === 'brace') { const s = m.side || 'left', d = 11;
      if (s === 'left' || s === 'right') { const a = s === 'left' ? x0 : x1, k = s === 'left' ? -1 : 1, my = (y0 + y1) / 2; el('path', {d: `M${a} ${y0}q${k * d} 0 ${k * d} ${d}V${my - d}q0 ${d} ${k * d} ${d}q${-k * d} 0 ${-k * d} ${d}V${y1 - d}q0 ${d} ${-k * d} ${d}`, ...st, 'stroke-linecap': 'round'}, g); }
      else { const a = s === 'top' ? y0 : y1, k = s === 'top' ? -1 : 1, mx = (x0 + x1) / 2; el('path', {d: `M${x0} ${a}q0 ${k * d} ${d} ${k * d}H${mx - d}q${d} 0 ${d} ${k * d}q0 ${-k * d} ${d} ${-k * d}H${x1 - d}q${d} 0 ${d} ${-k * d}`, ...st, 'stroke-linecap': 'round'}, g); } }
    else el('rect', {x: x0, y: y0, width: x1 - x0, height: y1 - y0, rx: 8, ...st}, g);
    todo.push({m, g, x0, y0, x1, y1});
  }
  // labels go where the page is empty: every line of text, field and button is an obstacle, and so is every mark
  const obs = [], cv = document.createElement('canvas').getContext('2d'), add = (r, w) => { if (r.width > 2 && r.height > 2 && r.right > clip.x && r.bottom > clip.y && r.left < clip.x + clip.width && r.top < clip.y + clip.height) obs.push([r.left - 3, r.top - 2, r.right + 3, r.bottom + 2, w]); };
  const tw = document.createTreeWalker(document.querySelector('.app') || document.body, NodeFilter.SHOW_TEXT);
  for (let n = tw.nextNode(); n; n = tw.nextNode()) if (n.data.trim() && n.parentElement.getClientRects().length) { const r = document.createRange(); r.selectNodeContents(n); for (const x of r.getClientRects()) add(x, 3); }
  for (const e of document.querySelectorAll('input,textarea,select')) { const r = e.getBoundingClientRect(); cv.font = getComputedStyle(e).font; const ls = (e.value || e.placeholder || '').split('\n'), lh = parseFloat(getComputedStyle(e).lineHeight) || 20;
    if (e.tagName === 'TEXTAREA') ls.forEach((t, i) => add({left: r.left + 8, top: r.top + 8 + i * lh, right: r.left + 12 + cv.measureText(t).width, bottom: Math.min(r.bottom, r.top + 8 + (i + 1) * lh), width: 9, height: 9}, 3));
    else { add({left: r.left, top: r.top, right: r.left + 14 + cv.measureText(ls[0]).width, bottom: r.bottom, width: 9, height: 9}, 3); add(r, .5); } }
  for (const e of document.querySelectorAll('button,.btn,.lay,.pal,audio,video,.bar')) add(e.getBoundingClientRect(), 2);
  for (const e of document.querySelectorAll('.canvas,.pcard,.li .im')) add(e.getBoundingClientRect(), soft);
  const over = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  const worst = [];
  todo.sort((a, b) => (b.m.how === 'circle') - (a.m.how === 'circle'));      // the smallest targets get the nearest room
  for (const {m, g, x0, y0, x1, y1} of todo) {
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, t = el('text', {'font-size': 19, 'font-weight': 700, fill: '#fff', 'dominant-baseline': 'central'}); t.textContent = m.text || ''; svg.append(t);
    const w = m.text ? t.getBBox().width : 0, bw = 34 + (w ? w + 14 : 0), bh = 34, s = m.side || 'left', ex = m.how === 'circle' ? 10 : 2;
    const tip = m.how === 'brace' ? (s === 'left' ? [x0 - 24, cy] : s === 'right' ? [x1 + 24, cy] : s === 'top' ? [cx, y0 - 24] : [cx, y1 + 24]) : null;
    const end = (ax, ay) => { if (tip) return tip; const px = Math.min(x1 - 12, Math.max(x0 + 12, ax)), py = Math.min(y1 - 8, Math.max(y0 + 8, ay));   // the nearest point of the frame
      if (ax < x0) return [x0 - ex, py]; if (ax > x1) return [x1 + ex, py]; return ay < cy ? [px, y0 - ex] : [px, y1 + ex]; };
    let best = null;
    for (let bx = clip.x + 8; bx <= clip.x + clip.width - bw - 8; bx += 9) for (let by = clip.y + 8; by <= clip.y + clip.height - bh - 8; by += 8) {
      const ax = bx + bw / 2, ay = by + bh / 2, e = end(ax, ay), sx = Math.min(bx + bw, Math.max(bx, e[0])), sy = Math.min(by + bh, Math.max(by, e[1])), d = Math.hypot(e[0] - sx, e[1] - sy);
      if (d > 460) continue; const me = [bx - 4, by - 4, bx + bw + 4, by + bh + 4], own = over(me, [x0, y0, x1, y1]);
      if (own && m.how !== 'high' && !(m.inside)) continue;
      const inside = m.how === 'high' && own; let c = inside ? 20 : Math.abs(d - 34) * (d > 120 ? 2.6 : 1.1); for (const o of obs) c += over(me, o) * o[4] * .12; for (const o of boxes) if (over(me, [o[1] - 8, o[2] - 8, o[3] + 8, o[4] + 8])) c += 5000;
      for (const o of todo) if (o.m !== m && over(me, [o.x0 - 4, o.y0 - 4, o.x1 + 4, o.y1 + 4])) c += m.how === 'high' || o.m.how === 'high' ? 200 : 160;
      if (best && c >= best.c) continue;
      for (let k = 1; k < 9; k++) { const X = sx + (e[0] - sx) * k / 9, Y = sy + (e[1] - sy) * k / 9; for (const o of obs) if (X > o[0] && X < o[2] && Y > o[1] && Y < o[3]) c += o[4] * 9; for (const o of boxes) if (X > o[1] && X < o[3] && Y > o[2] && Y < o[4]) c += 400; }
      if (!best || c < best.c) best = {c, bx, by, e, sx, sy, d: inside ? 0 : d};
    }
    if (!best) { missing.push('no room for label ' + m.n); continue; }
    const {bx, by, e, sx, sy, d} = best;
    if (d > 9) { const mx = (sx + e[0]) / 2 - (e[1] - sy) * .12, my = (sy + e[1]) / 2 + (e[0] - sx) * .12;
      el('path', {d: `M${sx} ${sy}Q${mx} ${my} ${e[0]} ${e[1]}`, fill: 'none', stroke: '#fff', 'stroke-width': 7, 'stroke-opacity': .85}, g); el('path', {d: `M${sx} ${sy}Q${mx} ${my} ${e[0]} ${e[1]}`, fill: 'none', stroke: RED, 'stroke-width': 3, 'marker-end': 'url(#gah)'}, g); }
    el('rect', {x: bx, y: by, width: bw, height: bh, rx: 17, fill: RED, stroke: '#fff', 'stroke-width': 2}, g);
    const n = el('text', {x: bx + 17, y: by + 18, 'font-size': 20, 'font-weight': 800, fill: '#fff', 'text-anchor': 'middle', 'dominant-baseline': 'central'}, g); n.textContent = m.n; if (w) { t.setAttribute('x', bx + 33); t.setAttribute('y', by + 18); g.append(t); } else t.remove();
    svg.append(g); boxes.push([m.n, bx, by, bx + bw, by + bh]);
    const cover = obs.reduce((k, o) => k + (o[4] >= 2 ? over([bx, by, bx + bw, by + bh], o) : 0), 0) / (bw * bh); if (cover > .12) worst.push(`${m.n} covers ${(cover * 100).toFixed(0)}%`);
  }
  const hit = []; for (let i = 0; i < boxes.length; i++) for (let j = 0; j < i; j++) { const a = boxes[i], b = boxes[j]; if (a[1] < b[3] && b[1] < a[3] && a[2] < b[4] && b[2] < a[4]) hit.push(a[0] + ' over ' + b[0]); }
  return {missing, hit, worst};
}
"""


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


class Walk:
    def __init__(self, pg, base, lang):
        self.pg, self.base, self.lang, self.item = pg, base, lang, {}

    def z(self, zh, en):
        return zh if self.lang == "zh" else en

    def size(self, h):
        self.pg.set_viewport_size({"width": W, "height": h})

    def go(self, path=""):
        self.pg.goto(self.base + "/media/#/")
        self.pg.goto(self.base + "/media/" + path)
        self.pg.wait_for_selector("#modes button")
        time.sleep(.8)

    def brief(self):
        self.pg.fill("#brief", BRIEF[self.lang])
        self.pg.evaluate("document.activeElement.blur(); document.querySelector('#brief').style.height = '172px'; document.querySelector('#brief').scrollTop = 0")

    def top(self, sel, lead=20):
        self.pg.evaluate("([s, k]) => { const e = document.querySelector(s), b = e.closest('.scroll, .outp, .lib'); b.scrollTop += e.getBoundingClientRect().top - b.getBoundingClientRect().top - k; }", [sel, lead])
        time.sleep(.5)

    def finish(self):
        for _ in range(400):
            time.sleep(.4)
            if self.pg.evaluate("()=>S.it && !S.job && location.hash.startsWith('#/i/')") and (self.pg.evaluate("()=>S.it.versions.length + S.it.pictures.length")):
                break
        else:
            raise SystemExit("the job did not finish")
        time.sleep(1.5)

    def still(self, sels):
        """Wait until nothing the marks point at has moved for a second."""
        js, last, same = "(ss) => ss.map((s) => { const e = document.querySelector(s), r = e ? e.getBoundingClientRect() : {left: 0, top: 0}; return [Math.round(r.left), Math.round(r.top)]; })", None, 0
        for _ in range(60):
            now = self.pg.evaluate(js, sels)
            same = same + 1 if now == last else 0
            last = now
            if same >= 4:
                return now
            time.sleep(.25)
        raise SystemExit("the page does not come to rest")

    def shot(self, name, marks, clip=(0, 0, 1200, 840), soft=1.5):
        c = dict(zip(("x", "y", "width", "height"), clip))
        self.seen = self.still([x["on"] for x in marks])
        r = self.pg.evaluate(MARK_JS, {"marks": marks, "clip": c, "soft": soft})
        if r["missing"] or r["hit"]:
            self.pg.screenshot(path=str(OUT / f"BAD-{name}-{self.lang}.png"))
            raise SystemExit(f"{name} {self.lang}: {r}")
        where = "(ss) => ss.map((s) => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)]; })"
        sels = [x["on"] for x in marks]
        before = self.pg.evaluate(where, sels)
        self.pg.screenshot(path=str(OUT / f"{name}-{self.lang}.jpg"), type="jpeg", quality=80, clip=c)
        if self.pg.evaluate(where, sels) != before or before != self.seen:
            raise SystemExit(f"{name} {self.lang}: the page moved while it was photographed")
        self.pg.evaluate("document.querySelectorAll('#gmarks, .ghigh').forEach((x) => x.remove())")
        print(name, self.lang, r["worst"] or "", flush=True)


def m(n, on, text="", how="box", **k):
    return {"n": n, "on": on, "text": text, "how": how, **k}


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
    w.shot("00", [m(1, ".me2", z("在首页说一句", "Say it on the home page")), m(2, ".res .btn.accent", z("下载图片", "Download"), "circle", pad=0), m(3, ".res .rh a.btn:first-of-type", z("进图片视频精修", "Fine-tune in Media"), "circle", pad=0),
                  m(4, ".composer2", z("接着说就能改", "Keep talking to change it"))], (0, 0, 1200, 900))


def s01(w):
    w.go()
    w.brief()
    time.sleep(3)
    z = w.z
    w.shot("01", [m(1, ".engines a[href='/media/']", z("进图片视频", "Open Media")), m(2, "#modes", z("选做什么", "Pick what to make"), "brace", side="right"),
                  m(3, "#brief", z("写你要的字", "Type your words")), m(4, ".canvas", z("实时预览", "Live preview")), m(5, "#go", z("按这里生成", "Press to make it"), "circle"),
                  m(6, ".sh-lang", z("中英切换", "Chinese or English"), "circle", pad=1)])


def s02(w):
    w.go()
    w.brief()
    time.sleep(3)
    z = w.z
    w.shot("02", [m(1, ".blk .chips2", z("没头绪先点一个样例", "Stuck? Start from one of these")), m(2, "#brief", z("一行一件事", "One thing per line"), "high"),
                  m(3, ".words", z("自动分好格，可以改", "Sorted into fields, edit any"), "brace", side="right", pad=0), m(4, ".canvas", z("点图上的字也能改", "Or click a word here"))], (X, 56, W - X, 640))


def s03(w):
    w.go()
    w.brief()
    time.sleep(3)
    w.top("#like", 22)
    time.sleep(1.5)
    z = w.z
    w.shot("03", [m(1, ".blk:has(.lays) > .chips2", z("尺寸", "Size")), m(2, ".lays", z("版式，点一下就换", "Layout, one click"), "brace", side="right", pad=0), m(3, ".pals", z("颜色", "Colours")),
                  m(4, "#like", z("照着一张海报排", "Copy the look of a poster"), "circle"), m(5, ".blk:has(textarea.field):not(:has(#brief)) > h3 .btn", z("帮我写画面", "Writes the scene for you"), "circle")], (X, 56, W - X, 640))


def s04(w):
    w.go()
    w.brief()
    time.sleep(3)
    w.pg.evaluate("document.querySelector('.scroll').scrollTop = 99999")
    time.sleep(1)
    z = w.z
    w.shot("04", [m(1, "#fields > .blk:last-child > .chips2", z("图从哪来", "Where the picture comes from")), m(2, ".meter", z("画面分数，80 以上再生成", "Scene score, aim for 80")),
                  m(3, ".tips", z("绿色已有，黄色要补", "Green is there, amber is missing"), "high"), m(4, ".pay:has(input[type=checkbox])", z("不勾就绝不花钱", "Unticked: never spends")),
                  m(5, ".mfoot .cost", z("按之前先看这里", "Read this before you press"), "circle", pad=0)], (X, 186, W - X, 654))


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
    w.shot("05", [m(1, ".tabs2 .seg", z("切换：编辑中 / 成品", "Switch: editing or finished")), m(2, ".below .dl", z("下载", "Download"), pad=2),
                  m(3, ".below .dl button", z("免费变成视频", "Free moving version"), "circle", pad=0), m(4, ".below .say", z("用一句话改", "Change it in one sentence")),
                  m(5, ".verdict", z("分数和检查结果", "Score and checks"), "high"), m(6, "#go", z("改完出新版本", "Make a new version"), "circle", pad=0)], (X, 56, W - X, 784), soft=.2)


def s06(w):
    w.size(700)
    w.go("#/picture")
    w.pg.fill("textarea", SCENE[w.lang])
    time.sleep(1.2)
    w.pg.click("#go")
    w.finish()
    z = w.z
    w.shot("06", [m(1, "textarea", z("只写画面，不写字", "Describe the scene, no words")), m(2, ".blk:has(.pick) .chips2:nth-of-type(2)", z("风格", "Style")), m(3, ".blk > h3 .seg", z("几张", "How many"), "circle"),
                  m(4, ".pcard.on", z("红框是最好的一张", "The outlined one scored best")), m(5, ".pgrid2 > .blk:first-child .dl", z("保存，或接着做视频", "Save, or start a clip from it"), pad=2)], (X, 56, W - X, 644))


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
    w.shot("07", [m(1, "input[type=range]", z("拖动选秒数", "Drag to set seconds"), "circle", pad=-2), m(2, ".words", z("每 3 到 4 秒一个动作", "One action per 3 to 4 s"), "brace", side="right", pad=0), m(3, ".chips2:has(.pick:nth-child(5))", z("镜头", "Camera")),
                  m(4, ".blk:has(textarea[rows='2']) textarea", z("字幕，一行一条", "Captions, one per line")), m(5, ".cstage", z("先免费预演", "Free rehearsal first")), m(6, ".mfoot .cost", z("价格在这里", "The price shows here"), "circle", pad=0)], (X, 140, W - X, 700))


FILM = {"zh": "安全周\n进门先戴好头盔 | 进门之前，请先戴好安全帽。\n周二 14:00 消防演练", "en": "Safety week\nHelmets on at the gate | Please put your helmet on before the gate.\nFire drill Tuesday 14:00"}


def s10(w):
    w.size(700)
    w.pg.goto(w.base + "/video/")
    w.pg.wait_for_selector("textarea")
    w.pg.locator("textarea").first.fill(FILM[w.lang])
    time.sleep(2)
    z = w.z
    w.shot("10", [m(1, "#modes button:nth-child(4)", z("短片", "Film"), "circle", pad=-2), m(2, "textarea", z("一行一个镜头", "One line, one shot")), m(3, ".outp, aside:last-of-type", z("先看有哪些镜头", "See the shots first")), m(4, "select", z("配音、音乐可选", "Voice and music")),
                  m(5, "button.accent", z("生成短片，免费", "Make the film, free"), "circle", pad=0)], (X, 0, W - X, 640))


def s08(w):
    w.size(640)
    w.go("#/voice")
    w.pg.fill("textarea", LINES[w.lang])
    w.pg.click("#go")
    w.finish()
    z = w.z
    w.shot("08", [m(1, "textarea", z("一行一段", "One line, one file")), m(2, ".blk .chips2", z("选声音", "Pick a voice")), m(3, "#go", z("开始朗读", "Read it"), "circle"), m(4, ".vline audio", z("试听", "Listen")), m(5, ".below .dl", z("下载音频和字幕", "Download sound and subtitles"))], (X, 0, W - X, 640))


def s09(w):
    w.go("#/library")
    w.pg.evaluate("document.querySelector('.lib > .small').style.display = 'none'")       # the folder of this run
    w.pg.hover(".li")
    time.sleep(.6)
    z = w.z
    w.shot("09", [m(1, "#modes button:last-child", z("素材库", "Library"), "circle", pad=-2), m(2, ".lib > .chips2", z("按类型找", "Filter by kind")), m(3, ".li", z("点开继续改", "Open it to go on")), m(4, ".li .act", z("收藏、删除（可撤销）", "Star, or delete with undo"), "circle", pad=-3), m(5, "#recent", z("最近做的", "Recent"))], (0, 0, 1200, 560))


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
                w = Walk(pg, base, lang)
                for k, f in SHOTS.items():
                    if not a.only or k in a.only.split(","):
                        w.size(H)
                        f(w)
                cx.close()
            b.close()
    os._exit(0)                             # the server threads have nothing left to say


if __name__ == "__main__":
    main()
