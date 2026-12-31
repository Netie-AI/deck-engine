"""Invented pictures for the tests of the picture editor: a machine room drawn with a few lines, every sign on it is made up."""
import io
import random

from PIL import Image, ImageDraw

from deck_engine.studio.edit import image_draw as D


def font(size, bold=False):
    return D._face("hei", bold, size)


def room(w=1600, h=1000, seed=1, name="王小明 工号 A7310"):
    """A room with cabinets, a door and a name plate. Returns the picture and where things are (shares of the picture)."""
    r = random.Random(seed)
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        v = y / h
        d.line([(0, y), (w, y)], fill=(int(150 - 40 * v), int(165 - 45 * v), int(176 - 40 * v)))
    d.polygon([(0, h), (0, h * .78), (w * .3, h * .62), (w, h * .62), (w, h)], fill=(118, 112, 104))
    for i in range(5):
        x = w * (.06 + i * .13)
        d.rectangle([x, h * .22, x + w * .11, h * .8], fill=(38, 42, 48), outline=(20, 22, 26), width=max(1, w // 400))
        for k in range(14):
            y = h * (.25 + k * .038)
            d.rectangle([x + w * .01, y, x + w * .1, y + h * .02], fill=(58, 64, 72))
            for m in range(4):
                d.ellipse([x + w * (.015 + m * .012), y + h * .006, x + w * (.02 + m * .012), y + h * .014], fill=r.choice([(70, 200, 110), (240, 180, 60), (70, 200, 110)]))
    d.rectangle([w * .78, h * .2, w * .92, h * .78], fill=(196, 178, 146), outline=(120, 104, 80), width=max(2, w // 250))
    d.ellipse([w * .795, h * .48, w * .81, h * .505], fill=(80, 70, 60))
    s = max(10, int(h * .032))
    d.rectangle([w * .3, h * .08, w * .56, h * .15], fill=(245, 245, 240))
    d.text((w * .31, h * .115), name, fill=(20, 20, 20), font=font(s), anchor="lm")
    d.text((w * .80, h * .16), "3 号机房", fill=(250, 250, 250), font=font(s, True), anchor="lm")
    return im, {"plate": (.3, .08, .26, .07), "door": (.78, .2, .14, .58)}


def blob(im, fmt="PNG", **k):
    b = io.BytesIO()
    im.save(b, fmt, **k)
    return b.getvalue()


def layers(w, h):
    """One of everything, with Chinese letters, on a picture of w x h."""
    u = h / 1000
    q = lambda kind, **k: {"kind": kind, **k}
    return [q("shine", x=w * .3, y=h * .08, w=w * .26, h=h * .07, color="#FFE24A"),
            q("hide", x=w * .1, y=h * .3, w=w * .12, h=h * .2, how="mosaic", seed=7), q("hide", x=w * .25, y=h * .3, w=w * .1, h=h * .12, how="blur", seed=9, rot=12),
            q("hide", x=w * .4, y=h * .3, w=w * .08, h=h * .05, how="cover"), q("tone", x=w * .55, y=h * .5, w=w * .3, h=h * .35, adj={"light": 45, "warm": 20}),
            q("box", x=w * .77, y=h * .18, w=w * .16, h=h * .62, width=8 * u, fill=True), q("circle", x=w * .05, y=h * .55, w=w * .15, h=h * .2, width=6 * u, color="#1F5FAE", rot=20),
            q("arrow", x1=w * .6, y1=h * .9, x2=w * .77, y2=h * .6, width=10 * u), q("line", x1=w * .05, y1=h * .95, x2=w * .5, y2=h * .88, width=5 * u, color="#2F7D4F"),
            q("bracket", x=w * .7, y=h * .3, w=w * .04, h=h * .4, side="left", width=6 * u, color="#E36C09"), q("num", x=w * .8, y=h * .3, r=30 * u, n=3), q("num", x=w * .88, y=h * .3, r=30 * u, n=12, color="#FFE24A"),
            q("text", x=w * .06, y=h * .05, size=46 * u, text="机房现场，请看右边的门：Door 3", back="#C8102E", color="#FFFFFF", bold=True),
            q("text", x=w * .35, y=h * .55, w=w * .3, size=40 * u, text="这里要加一条桥架（宽 300 mm），从 A 柜走到门边。\nCable tray 300 mm, from cabinet A to the door.", color="#1F1C18", edge="#FFFFFF", rot=-6, align="center"),
            q("text", x=w * .62, y=h * .86, size=36 * u, text="宋体说明 v1.2", font="song", color="#FFFFFF", bold=False)]
