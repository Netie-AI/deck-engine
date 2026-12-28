"""百花齐放: one message, many genuinely different pages, chosen by seed among those the data can carry.

A page here is a composition, not a recoloured template: each has its own skeleton, type and mood. Every one carries a
label that says what it is for, which facts it needs and what to ask for when a fact is missing, so a choice is made
from the label and never by habit. No model is called; a model or a person writes the content dict.

    python -m deck_engine.studio.bloom labels                                  every page and its label
    python -m deck_engine.studio.bloom pick content.json -n 4 --seed 7         which pages, and what is missing for the rest
    python -m deck_engine.studio.bloom make content.json -n 6 --seed 7 -o out  a deck spec, rendered
    python -m deck_engine.studio.bloom learn --page duel --changed 0.8         this person changed most of it

content: {claim, short, verse, kicker, metric, unit, series [[label, value]], marker {at, text}, pairs [{name, a, b, unit}],
          pair_names [before, after], drivers [{title, value, text}], ask, source, who, date, name}

Figures: only what is in the content, and the change between the first and the last point of the series. Shapes and text
are native; pages labelled chart=native carry an Office chart whose data opens in PowerPoint, chart=drawn are shapes
drawn to scale (from zero).
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

W, H = 1920, 1080
RED, INK, GREY = "#C7000B", "#1A1A1C", "#5C5F66"
OCCASIONS = ("review", "report", "customer", "allhands", "brochure")
ASK = {
    "series": ("这个指标每期的数字是多少？至少 4 期，从哪张表来？", "What is the figure for each period? At least 4 periods, and which table is it from?"),
    "pairs": ("还有哪些指标有“之前”和“之后”的数？至少 2 个，同一口径", "Which measures have a before and an after? At least 2, counted the same way"),
    "drivers": ("为什么会变？给 3 个原因，每个带一个数", "Why did it change? 3 reasons, a figure for each"),
    "verse": ("用一句不超过 14 个字的话说出结论", "Say the point in one line of at most 14 characters"),
    "share": ("这个指标是不是百分比（0 到 100）？", "Is this measure a share, 0 to 100?"),
    "moved": ("第一期和最后一期一样，要讲的是哪一段变化？", "The first and the last period are the same: which stretch is the story?"),
    "ask": ("你希望对方做什么决定？", "What decision do you want?"),
    "claim": ("用一句话说出这一页要讲的事", "Say in one sentence what this page is about"),
}
PAGES: dict[str, dict] = {}


def page(name, zh, says, mood, density, needs, occasions=OCCASIONS, chart="drawn"):
    """Register a composition with its label."""
    def keep(fn):
        PAGES[name] = {"id": name, "zh": zh, "says": says, "mood": mood, "density": density, "needs": needs,
                       "occasions": occasions, "chart": chart, "draw": fn}
        return fn
    return keep


def label(p: dict) -> dict:
    return {k: v for k, v in p.items() if k != "draw"}


# ---------------------------------------------------------------- what the content holds

def _num(v) -> str:
    if float(v).is_integer():
        return f"{int(v):,}" if abs(v) >= 10000 else str(int(v))
    return f"{round(float(v), 4):g}"


def fit(t: str, size: float, w: float) -> int:
    """The size a big figure is set at: as drawn when it fits, smaller when the figure is longer than the one the page was
    drawn with ("52%" and "12,640单" share a page)."""
    from ..util import text_width
    return int(min(size, 0.94 * w / max(text_width(t, 1, True), 0.1)))


def facts(c: dict) -> dict:
    s = c.get("series") or []
    first, last = (s[0], s[-1]) if s else (None, None)
    d = round(last[1] - first[1], 4) if s else 0
    return {"first": first, "last": last, "delta": d, "sign": "+" if d > 0 else "", "dunit": "pt" if c.get("unit") == "%" else c.get("unit", "")}


def missing(p: dict, c: dict) -> list[str]:
    """Which needs of a page the content does not meet."""
    s = c.get("series") or []
    held = {"series": 4 <= len(s) <= 10 and all(isinstance(v, (int, float)) and v >= 0 for _, v in s) and max((v for _, v in s), default=0) > 0,
            "pairs": len(c.get("pairs") or []) >= 2, "drivers": len(c.get("drivers") or []) >= 3,
            "moved": len(s) > 1 and s[0][1] != s[-1][1], "verse": 0 < len(re.sub(r"\s", "", c.get("verse") or "")) <= 14, "ask": bool(c.get("ask")),
            "share": c.get("unit") == "%" and bool(s) and 0 <= s[-1][1] <= 100 and float(s[-1][1]).is_integer(),
            "claim": bool(str(c.get("claim") or "").strip())}
    return [n for n in p["needs"] if not held[n]]


# ---------------------------------------------------------------- what this person keeps, learned on this computer only

LOOK = ("x", "y", "w", "h", "size", "color", "fill", "font", "bold", "align", "radius", "shape")
MEMORY = 40            # about this many past uses count; older ones fade, so a taste can change


def change_rate(made: dict, kept: dict | None) -> float:
    """How much of the design a person changed: 0 left alone, 1 thrown away (kept is None). New words are not a complaint
    about the design, so only place, size, colour and shape count."""
    if not kept:
        return 1.0
    a, b = made.get("boxes") or [], kept.get("boxes") or []
    top = max(len(a), len(b)) or 1
    same = sum(all(x.get(k) == y.get(k) for k in LOOK) for x, y in zip(a, b))
    return round(1 - same / top, 4)


def learn(taste: dict, name: str, changed: float, occasion: str | None = None) -> dict:
    """Add one use to {occasion: {page: [kept, changed]}}. Nothing but page names and two numbers is stored."""
    if name not in PAGES:
        raise ValueError(f"no page called {name}")
    if not 0 <= changed <= 1:
        raise ValueError("changed: 0 (left alone) to 1 (replaced)")
    row = taste.setdefault(occasion or "any", {}).setdefault(name, [0.0, 0.0])
    fade = min(1.0, (MEMORY - 1) / max(sum(row), 1e-9))
    row[:] = [round(row[0] * fade + 1 - changed, 4), round(row[1] * fade + changed, 4)]
    return taste


def pick(c: dict, n: int = 4, seed: int = 0, occasion: str | None = None, recent: list[str] | None = None, lang: str = "zh", taste: dict | None = None) -> dict:
    """-> {pages: [id], asks: [{page, need, ask}]}. The label decides who may play, the seed decides who does: moods are
    dealt round before any mood comes twice, and pages used lately go to the back.
    taste (from `learn`) tilts the draw to pages this person keeps. It is a draw, not a ranking: with no history all fit
    pages are equal, a disliked page comes less often but never disappears, and no taste lets in a page that does not fit."""
    rng = random.Random(f"bloom:{seed}")
    recent = recent or []
    ok, asks = [], []
    for p in PAGES.values():
        if occasion and occasion not in p["occasions"]:
            continue
        miss = missing(p, c)
        if miss:
            asks += [{"page": p["id"], "zh": p["zh"], "need": m, "ask": ASK[m][0 if lang == "zh" else 1]} for m in miss]
        else:
            ok.append(p)
    held = (taste or {}).get(occasion or "any", {})
    draw = {p["id"]: rng.betavariate(1 + held.get(p["id"], (0, 0))[0], 1 + held.get(p["id"], (0, 0))[1]) for p in ok}
    ok.sort(key=lambda p: -draw[p["id"]])
    ok.sort(key=lambda p: recent.index(p["id"]) + 1 if p["id"] in recent else 0)
    out, seen = [], []
    while ok and len(out) < n:
        p = min(ok, key=lambda q: (q["id"] in recent, seen.count(q["mood"])))       # min keeps the drawn order in a tie
        ok.remove(p)
        out.append(p["id"])
        seen.append(p["mood"])
    return {"pages": out, "asks": asks}


# ---------------------------------------------------------------- drawing on the page, in px

def _b(x, y, w, h, **k) -> dict:
    return {"x": round(x / W, 5), "y": round(y / H, 5), "w": round(w / W, 5), "h": round(h / H, 5), **k}


def rect(x, y, w, h, fill=None, line=None, lw=2, radius=None, oval=False, opacity=None, dash=False) -> dict:
    b = _b(x, y, w, h, shape="ellipse" if oval else "round" if radius else "rect")
    if fill:
        b["fill"] = fill
    if line:
        b |= {"line_color": line, "line_w": lw}
    if radius:
        b["radius"] = radius
    if opacity is not None:
        b["opacity"] = opacity
    if dash:
        b["dash"] = True
    return b


def text(x, y, w, h, t, size, color=INK, bold=False, align="left", valign="top", wrap=True, font="yahei", line=1.25, on=None, role="text") -> dict:
    b = _b(x, y, w, h, text=str(t), size=size, color=color, bold=bold, align=align, valign=valign, wrap=wrap, font=font, line=line, role=role)
    if on:
        b["ground"] = on
    return b


def head(t: str, size: float, w: float) -> str:
    """A headline broken where a person would: after a comma when both halves fit, so no line ends on a lone figure."""
    from ..util import text_width
    if text_width(t, size, True) <= w:
        return t
    cuts = [m.end() for m in re.finditer(r"[，、：；,:;]\s*", t) if text_width(t[:m.end()], size, True) <= w and text_width(t[m.end():], size, True) <= w]
    if not cuts:
        return t
    k = min(cuts, key=lambda i: abs(i - len(t) / 2))
    return t[:k].rstrip() + "\n" + t[k:]


def _slide(c, boxes, bg="#FFFFFF", image=None) -> dict:
    base = [] if image else [rect(0, 0, W, H, bg)]
    s = {"layout": "canvas", "title": c["claim"], "boxes": base + boxes}
    if image:
        s["image"] = image
    return s


def _foot(c, color=GREY, x=90, on=None, w=1200, align="left") -> dict:
    return text(x, 1022, w, 28, c.get("source", ""), 16, color, valign="middle", wrap=False, on=on, align=align, role="source")


def _chart(c, x, y, w, h, kind="column") -> dict:
    s = c["series"]
    return _b(x, y, w, h, block={"type": "chart", "chart": kind, "categories": [k for k, _ in s], "values": [v for _, v in s], "unit": c.get("unit", ""),
                                 "highlight": [len(s) - 1], "value_labels": "all", "panel": "none"})


# ---------------------------------------------------------------- the pages

@page("half", "红白对开", "一个数压住全场，右边马上给证据", "bold", "mid", ("series", "drivers"), chart="native")
def _half(c, rng):
    f = facts(c)
    k = 780
    out = [rect(0, 0, k, H, RED), text(90, 96, k - 150, 34, c.get("kicker", ""), 24, "#FFFFFF", on=RED),
           text(70, 250, k - 100, 330, _num(f['last'][1]), fit(_num(f['last'][1]), 330, k - 140), "#FFFFFF", True, wrap=False, line=1.0, font="arial", valign="middle", on=RED),
           text(90, 600, k - 150, 50, f"{c['metric']}（{c.get('unit', '')}），{f['last'][0]}", 32, "#FFFFFF", True, on=RED),
           rect(90, 680, 120, 6, "#FFFFFF"),
           text(90, 710, k - 170, 100, f"{f['first'][0]} 是 {_num(f['first'][1])}{c.get('unit', '')}，{f['sign']}{_num(f['delta'])}{f['dunit']}", 30, "#FFFFFF", on=RED),
           text(k + 90, 90, W - k - 180, 130, head(c["claim"], 46, W - k - 180), 46, INK, True, role="title"),
           _chart(c, k + 80, 250, W - k - 160, 400)]
    cw = (W - k - 180 - 60) / 3
    for i, d in enumerate(c["drivers"][:3]):
        x = k + 90 + i * (cw + 30)
        out += [rect(x, 700, cw, 4, RED), text(x, 722, cw, 60, d["value"], 44, RED, True, font="arial", wrap=False),
                text(x, 790, cw, 36, d["title"], 25, INK, True), text(x, 832, cw, 130, d["text"], 21, GREY)]
    return _slide(c, out + [_foot(c, x=k + 90, w=W - k - 180)])


@page("night", "万家灯火", "每亮一扇窗就是一个点，越往后越亮", "story", "low", ("series", "share"), ("allhands", "customer", "brochure", "report"))
def _night(c, rng):
    s = c["series"]
    sky, tower, lit, warm = "#0B1222", "#1B2740", "#8FA3C7", "#FFC857"
    n = len(s)
    x0, gap = 110, 26
    bw = (W - 2 * x0 - gap * (n - 1)) / n
    base, peak = 940, max(v for _, v in s)
    for cols in range(5, 15):                    # wider towers and smaller windows until the tallest stays under the title
        px = min(38, bw / cols)
        if -(-int(peak) // cols) * px * 1.25 <= 540:
            break
    out = [rect(1560, 90, 130, 130, "#F3E9C6", oval=True), rect(0, base, W, H - base, "#070C18")]
    for i, (k, v) in enumerate(s):
        rows = -(-int(v) // cols)
        h = rows * px * 1.25 + 84
        x, last = x0 + i * (bw + gap), i == n - 1
        out.append(rect(x, base - h, bw, h, RED if last else tower))
        full, rest = divmod(int(v), cols)
        lines = ["■ " * rest] if rest else []
        lines += ["■ " * cols] * full
        out.append(text(x + 18, base - h + 70, bw - 26, h - 78, "\n".join(t.rstrip() for t in lines), px * 0.86, warm if last else lit, font="arial", line=1.44, on=RED if last else tower))
        out.append(text(x, base - h + 12, bw, 50, f"{_num(v)}{c.get('unit', '')}", 36 if not last else 42, "#FFFFFF", True, "center", font="arial", wrap=False, on=RED if last else tower))
        out.append(text(x, base + 16, bw, 34, k, 24, "#C9D3E8", align="center", on="#070C18"))
    out += [text(110, 80, 1350, 40, c.get("kicker", ""), 24, "#C9D3E8", on=sky), text(110, 126, 1350, 150, head(c["claim"], 58, 1350), 58, "#FFFFFF", True, on=sky, role="title"),
            text(110, 1016, 1700, 30, f"一扇窗 = 1 个百分点　　{c.get('source', '')}", 17, "#C9D3E8", on="#070C18", wrap=False, role="source")]
    return _slide(c, out, sky)


@page("gazette", "号外", "像一张报纸头版：大标题、三栏原因、一张图", "story", "high", ("series", "drivers", "ask"), ("allhands", "report", "brochure"), chart="native")
def _gazette(c, rng):
    f = facts(c)
    paper, ink, faint = "#F5EFE1", "#211C15", "#5E5547"
    song = "宋体"
    out = [text(90, 40, 900, 100, c.get("masthead", "经营日报"), 76, ink, True, font=song, line=1.0, valign="middle", on=paper),
           text(1130, 56, 700, 34, c.get("date", ""), 24, faint, align="right", font=song, on=paper), text(1130, 94, 700, 34, c.get("who", ""), 24, faint, align="right", font=song, on=paper),
           rect(90, 156, 1740, 6, ink), rect(90, 168, 1740, 2, ink),
           text(90, 192, 1740, 210, head(c["claim"], 82, 1740), 82, ink, True, font=song, line=1.15, valign="middle", on=paper, role="title"), rect(90, 420, 1740, 2, ink)]
    out += [text(90, 440, 800, 36, f"图：{c['metric']}（{c.get('unit', '')}），{f['first'][0]} 至 {f['last'][0]}", 23, faint, font=song, on=paper), _chart(c, 80, 482, 830, 420)]
    cw = 270
    for i, d in enumerate(c["drivers"][:3]):
        x = 950 + i * (cw + 35)
        if i:
            out.append(rect(x - 18, 446, 1, 456, faint))
        out += [text(x, 440, cw, 44, d["title"], 31, ink, True, font=song, on=paper), text(x, 496, cw, 90, d["value"], 62, "#9E1B1E", True, font="georgia", wrap=False, on=paper),
                text(x, 598, cw, 300, d["text"], 28, ink, font=song, line=1.7, on=paper)]
    out += [rect(90, 924, 1740, 72, ink), text(120, 924, 1680, 72, f"今日待决：{c['ask']}", 29, "#FFFFFF", True, font=song, valign="middle", wrap=False, on=ink), _foot(c, faint, on=paper)]
    return _slide(c, out, paper)


@page("draft", "工程图纸", "像施工图一样把变化量标注出来", "technical", "mid", ("series", "moved", "drivers"), ("review", "report", "customer"))
def _draft(c, rng):
    f, s = facts(c), c["series"]
    sea, line, soft = "#0F3D73", "#FFFFFF", "#BFD6F2"
    out = [rect(0, y, W, 1, "#1D4F8A") for y in range(60, H, 60)] + [rect(x, 0, 1, H, "#1D4F8A") for x in range(60, W, 60)]
    out += [rect(40, 40, W - 80, H - 80, line=line, lw=3), text(90, 80, 1700, 130, c["claim"], 50, line, True, on=sea, role="title")]
    n, x0, base, top = len(s), 150, 850, 300
    full = 1060
    gap = 34
    bw = (full - gap * (n - 1)) / n
    peak = max(v for _, v in s)
    yv = lambda v: base - (base - top) * v / peak                                 # noqa: E731
    for i, (k, v) in enumerate(s):
        x, last = x0 + i * (bw + gap), i == n - 1
        out.append(rect(x, yv(v), bw, base - yv(v), "#E9F1FB" if last else None, line=line, lw=2.5, dash=not last))
        out.append(text(x - 10, yv(v) - 44, bw + 20, 38, _num(v), 28, line, True, "center", font="mono", wrap=False, on=sea))
        out.append(text(x - 10, base + 14, bw + 20, 32, k, 21, soft, align="center", font="mono", wrap=False, on=sea))
    out.append(rect(x0 - 30, base, full + 60, 3, line))
    dx = x0 + full + 40                                                          # the dimension line: exactly the change
    out += [rect(dx - 18, yv(f["last"][1]), 60, 2, line), rect(dx - 18, yv(f["first"][1]), 60, 2, line),
            rect(dx + 12, min(yv(f["last"][1]), yv(f["first"][1])), 2, abs(yv(f["last"][1]) - yv(f["first"][1])), line)]
    mid = (yv(f["last"][1]) + yv(f["first"][1])) / 2
    out.append(text(dx + 30, mid - 28, 190, 56, f"{f['sign']}{_num(f['delta'])}{f['dunit']}", fit(f"{f['sign']}{_num(f['delta'])}{f['dunit']}", 40, 165), "#FFD75E", True, font="mono", wrap=False, valign="middle", on=sea))
    x, y = 1480, 290
    for i, d in enumerate(c["drivers"][:3]):
        yy = y + i * 190
        out += [rect(x, yy + 4, 44, 44, line=line, lw=2.5, oval=True), text(x, yy + 4, 44, 44, "ABC"[i], 24, line, True, "center", "middle", font="mono", on=sea),
                text(x + 62, yy, 320, 44, d["value"], 34, "#FFD75E", True, font="mono", wrap=False, on=sea), text(x + 62, yy + 48, 320, 34, d["title"], 25, line, True, on=sea), text(x + 62, yy + 84, 320, 90, d["text"], 20, soft, on=sea)]
    out += [rect(1190, 940, 690, 100, sea, line=line, lw=2), rect(1420, 940, 2, 100, line), rect(1650, 940, 2, 100, line)]
    for i, (a, v) in enumerate((("图名", c["metric"]), ("单位", c.get("unit", "") or "-"), ("日期", c.get("date", "") or "-"))):
        out += [text(1206 + i * 230, 948, 200, 28, a, 17, soft, on=sea), text(1206 + i * 230, 978, 205, 50, v, 25, line, True, valign="middle", wrap=False, on=sea)]
    return _slide(c, out + [text(90, 990, 1060, 28, c.get("source", ""), 16, soft, wrap=False, valign="middle", on=sea, role="source")], sea)


@page("swiss", "瑞士海报", "只留一个变化量，其他全部让开", "bold", "low", ("series", "moved"), ("allhands", "customer", "brochure", "report"))
def _swiss(c, rng):
    f = facts(c)
    out = [rect(1010, 130, 820, 820, RED, oval=True), rect(90, 90, 480, 14, INK),
           text(90, 130, 480, 80, c.get("kicker", ""), 22, INK, True), text(600, 90, 360, 100, c["metric"], 28, INK, True),
           text(70, 330, 1000, 440, f"{f['sign']}{_num(f['delta'])}", fit(f"{f['sign']}{_num(f['delta'])}", 400, 900), INK, True, font="arial", wrap=False, line=0.95, valign="middle"),
           text(1110, 330, 620, 170, f"{_num(f['last'][1])}{c.get('unit', '')}", fit(f"{_num(f['last'][1])}{c.get('unit', '')}", 170, 620), "#FFFFFF", True, "center", "middle", font="arial", wrap=False, line=1.0, on=RED),
           text(1110, 510, 620, 40, f["last"][0], 30, "#FFFFFF", align="center", on=RED), rect(1390, 580, 60, 4, "#FFFFFF"),
           text(1110, 610, 620, 80, f"{_num(f['first'][1])}{c.get('unit', '')}", 64, "#FFFFFF", align="center", font="arial", wrap=False, on=RED),
           text(1110, 694, 620, 40, f["first"][0], 26, "#FFFFFF", align="center", on=RED),
           text(90, 830, 900, 130, head(c["claim"], 44, 900), 44, INK, True, role="title"), _foot(c)]
    return _slide(c, out)


@page("duel", "前后对决", "两套打法并排，每一行谁赢一眼看见", "data", "mid", ("pairs",))
def _duel(c, rng):
    a, b = c.get("pair_names") or ("之前", "之后")
    ps = c["pairs"][:4]
    grey = "#E9EAEC"
    out = [rect(0, 0, 860, H, grey), rect(1060, 0, 860, H, RED), text(90, 60, 680, 60, a, 44, GREY, True, on=grey), text(1150, 60, 680, 60, b, 44, "#FFFFFF", True, "right", on=RED)]
    y0, room = 170, 660
    rh = room / len(ps)
    for i, p in enumerate(ps):
        y = y0 + i * rh
        u = p.get("unit", "")
        out += [text(90, y, 700, rh - 14, f"{_num(p['a'])}{u}", fit(f"{_num(p['a'])}{u}", min(118, rh * 0.62), 700), GREY, True, "right", "middle", font="arial", wrap=False, line=1.0, on=grey),
                text(1130, y, 700, rh - 14, f"{_num(p['b'])}{u}", fit(f"{_num(p['b'])}{u}", min(118, rh * 0.62), 700), "#FFFFFF", True, "left", "middle", font="arial", wrap=False, line=1.0, on=RED),
                text(864, y, 192, rh - 14, p["name"], 27, INK, True, "center", "middle")]
        if i:
            out += [rect(90, y - 8, 700, 1, "#B9BCC2"), rect(1130, y - 8, 700, 1, "#E0666D"), rect(890, y - 8, 140, 1, "#B9BCC2")]
    out += [rect(0, 870, W, 210, INK), text(90, 886, 1740, 110, c["claim"], 46, "#FFFFFF", True, "center", "middle", on=INK, role="title"), _foot(c, "#C9CBD0", on=INK, x=90, w=1740, align="center")]
    return _slide(c, out)


@page("sky", "天空留白", "一张照片讲情绪，三个数讲事实", "calm", "low", ("series", "drivers"), ("customer", "allhands", "brochure", "report"))
def _sky(c, rng):
    f = facts(c)
    img = c.get("photo") or {"src": str(Path(__file__).resolve().parents[2] / "assets" / "photos" / "parachute-sky.jpg"), "licence": "CC0", "credit": "Photo: Michel Paz (Unsplash), CC0"}
    out = [text(110, 110, 900, 40, c.get("kicker", ""), 26, "#8E0008", True, on="#E8EDF1"), text(110, 170, 1100, 330, head(c["claim"], 72, 1100), 72, INK, True, line=1.25, on="#E8EDF1", role="title"),
           rect(110, 760, 1700, 210, "#FFFFFF", radius=26, opacity=0.9)]
    cells = [(f"{_num(f['last'][1])}{c.get('unit', '')}", f"{c['metric']}，{f['last'][0]}")] + [(d["value"], d["title"]) for d in c["drivers"][:3]]
    cw = 1700 / 4
    for i, (v, t) in enumerate(cells):
        x = 110 + i * cw
        if i:
            out.append(rect(x, 800, 2, 130, "#D4D7DC"))
        out += [text(x + 40, 790, cw - 60, 84, v, fit(v, 60, cw - 70), RED if not i else INK, True, font="arial", wrap=False, valign="middle", on="#FFFFFF"),
                text(x + 40, 880, cw - 60, 60, t, 23, GREY, on="#FFFFFF")]
    return _slide(c, out + [_foot(c, INK, x=110, on="#E8EDF1")], image=img)


@page("ink", "水墨题字", "竖排题字加一方印章，适合开场和收尾", "calm", "low", ("series", "verse"), ("allhands", "customer", "brochure"))
def _ink(c, rng):
    f = facts(c)
    paper, song = "#F7F2E7", "宋体"
    out = [rect(-60, 800, 900, 420, "#C9C6BD", oval=True, opacity=0.55), rect(420, 860, 1000, 380, "#A9A69D", oval=True, opacity=0.45),
           rect(1060, 820, 960, 420, "#8B8982", oval=True, opacity=0.4)]
    cols = [x[k:k + 7] for x in re.split(r"[，。、；,;\s]+", c["verse"]) for k in range(0, len(x), 7)]     # a break in the line is a new column
    size = 104
    for i, col in enumerate(cols):
        out.append(text(1560 - i * 190, 90, 130, 800, "\n".join(col), size if len(cols) < 4 else 80, "#1E1B16", True, "center", font=song, line=1.05, wrap=False, on=paper))
    out += [rect(1740, 120, 84, 84, "#B3231F", radius=10), text(1740, 120, 84, 84, c.get("seal", "进"), 52, "#FFFFFF", True, "center", "middle", font=song, on="#B3231F"),
            text(120, 130, 700, 40, c.get("kicker", ""), 26, "#5E5547", font=song, on=paper),
            text(110, 230, 900, 230, f"{_num(f['first'][1])} → {_num(f['last'][1])}", fit(f"{_num(f['first'][1])} → {_num(f['last'][1])}", 150, 960), "#1E1B16", font="georgia", wrap=False, line=1.1, valign="middle", on=paper),
            text(120, 480, 900, 44, f"{c['metric']}（{c.get('unit', '')}），{f['first'][0]} 至 {f['last'][0]}", 30, "#5E5547", font=song, on=paper),
            rect(120, 560, 90, 3, "#B3231F"), text(120, 590, 960, 120, c["claim"], 34, "#1E1B16", font=song, line=1.5, on=paper, role="title")]
    return _slide(c, out + [text(120, 1022, 1200, 28, c.get("source", ""), 16, "#2A2620", wrap=False, font=song, on="#C9C6BD", role="source")], paper)


@page("pass", "登机牌", "从哪里到哪里，下一站要什么", "playful", "low", ("series", "moved", "ask"), ("allhands", "brochure"))
def _pass(c, rng):
    f = facts(c)
    sky = "#DCE8F2"
    u = c.get("unit", "")
    big = min(fit(f"{_num(f[k][1])}{u}", 140, 385) for k in ("first", "last"))
    out = [rect(150, 200, 1620, 640, "#FFFFFF", radius=36), rect(150, 200, 1620, 110, RED, radius=36), rect(150, 260, 1620, 50, RED),
           text(210, 205, 900, 100, c.get("name", "登机牌"), 40, "#FFFFFF", True, valign="middle", on=RED), text(1310, 205, 400, 100, c.get("date", ""), 28, "#FFFFFF", align="right", valign="middle", on=RED)]
    out += [rect(1272, 326 + i * 34, 4, 18, "#B9C4CF") for i in range(15)]
    out += [rect(1254, 178, 44, 44, sky, oval=True), rect(1254, 818, 44, 44, sky, oval=True)]
    out += [text(210, 350, 380, 34, f"出发　{f['first'][0]}", 26, GREY), text(210, 390, 430, 170, f"{_num(f['first'][1])}{u}", big, INK, True, font="arial", wrap=False, valign="middle", line=1.0),
            text(800, 350, 430, 34, f"到达　{f['last'][0]}", 26, GREY), text(800, 390, 440, 170, f"{_num(f['last'][1])}{u}", big, RED, True, font="arial", wrap=False, valign="middle", line=1.0),
            rect(610, 472, 130, 5, INK), text(600, 415, 150, 44, f"{f['sign']}{_num(f['delta'])}{f['dunit']}", fit(f"{f['sign']}{_num(f['delta'])}{f['dunit']}", 32, 150), INK, True, "center", font="arial", wrap=False), rect(730, 463, 22, 22, INK, oval=True)]
    out += [rect(210, 596, 1010, 2, "#D4DBE2"), text(210, 620, 200, 34, "航线", 23, GREY), text(210, 654, 1010, 140, c["claim"], 38, INK, True, role="title"),
            text(1320, 350, 400, 34, "下一站", 26, GREY), text(1320, 392, 400, 300, c["ask"], 34, INK, True, line=1.4), text(1320, 730, 400, 60, c.get("who", ""), 24, GREY, valign="middle")]
    return _slide(c, out + [_foot(c, "#3F4A55", x=150, on=sky)], sky)


@page("bento", "彩色拼盘", "一屏六块，每块一件事，颜色分清主次", "playful", "high", ("series", "drivers", "ask"), ("allhands", "brochure", "report", "customer"), chart="native")
def _bento(c, rng):
    f = facts(c)
    tiles = ["#FFE8D6", "#DDEFE3", "#E3E6FB"]
    rng.shuffle(tiles)
    g, x0, y0 = 24, 70, 70
    r = 30
    out = [rect(x0, y0, 860, 300, INK, radius=r), text(x0 + 44, y0 + 34, 770, 36, c.get("kicker", ""), 24, "#D5D7DB", on=INK), text(x0 + 44, y0 + 84, 780, 190, head(c["claim"], 50, 780), 50, "#FFFFFF", True, on=INK, role="title"),
           rect(x0 + 860 + g, y0, 430, 300, RED, radius=r), text(x0 + 860 + g + 36, y0 + 34, 360, 150, f"{_num(f['last'][1])}{c.get('unit', '')}", fit(f"{_num(f['last'][1])}{c.get('unit', '')}", 132, 360), "#FFFFFF", True, font="arial", wrap=False, line=1.0, valign="middle", on=RED),
           text(x0 + 860 + g + 40, y0 + 200, 360, 70, f"{c['metric']}\n{f['last'][0]}", 25, "#FFFFFF", on=RED),
           rect(x0 + 1290 + 2 * g, y0, 442, 300, "#F4D35E", radius=r), text(x0 + 1290 + 2 * g + 36, y0 + 44, 380, 120, f"{f['sign']}{_num(f['delta'])}{f['dunit']}", fit(f"{f['sign']}{_num(f['delta'])}{f['dunit']}", 96, 380), INK, True, font="arial", wrap=False, line=1.0, valign="middle", on="#F4D35E"),
           text(x0 + 1290 + 2 * g + 40, y0 + 200, 370, 70, f"比 {f['first'][0]} 的 {_num(f['first'][1])}{c.get('unit', '')}", 26, INK, on="#F4D35E")]
    y1 = y0 + 300 + g
    out += [rect(x0, y1, 860, 590, "#F5F6F8", radius=r), text(x0 + 44, y1 + 28, 770, 40, f"{c['metric']}（{c.get('unit', '')}）", 27, INK, True, on="#F5F6F8"), _chart(c, x0 + 30, y1 + 80, 800, 480)]
    cw = (896 - g) / 2
    spots = [(x0 + 860 + g, y1, cw, 283), (x0 + 860 + 2 * g + cw, y1, cw, 283), (x0 + 860 + g, y1 + 283 + g, cw, 283)]
    for d, (x, y, w, h), t in zip(c["drivers"], spots, tiles):
        out += [rect(x, y, w, h, t, radius=r), text(x + 32, y + 24, w - 60, 72, d["value"], 56, INK, True, font="arial", wrap=False, on=t), text(x + 32, y + 104, w - 60, 40, d["title"], 28, INK, True, on=t),
                text(x + 32, y + 148, w - 60, 120, d["text"], 22, "#3A3C42", on=t)]
    x, y = x0 + 860 + 2 * g + cw, y1 + 283 + g
    out += [rect(x, y, cw, 283, INK, radius=r), text(x + 32, y + 28, cw - 60, 40, "需要你决定", 25, "#F4D35E", True, on=INK), text(x + 32, y + 78, cw - 60, 180, c["ask"], 31, "#FFFFFF", True, line=1.4, on=INK)]
    return _slide(c, out + [_foot(c, x=70)])


@page("steps", "步步高", "每期一级台阶占满整页，标题坐在空出来的天上", "bold", "low", ("series",), ("allhands", "report", "customer", "brochure"))
def _steps(c, rng):
    from ..util import mix, text_width
    s = c["series"]
    n = len(s)
    bw = W / n
    peak = max(v for _, v in s)
    sky = next((i for i, (_, v) in enumerate(s) if v > peak * 0.82), n) * bw - 180
    full = sky < 1000                       # falling or level steps leave no sky at the left: the title takes the whole width above them
    top, room = (600, W - 180) if full else (800, sky)
    said = [f"{_num(v)}{c.get('unit', '') if i in (0, n - 1) else ''}" for i, (_, v) in enumerate(s)]
    px = int(min(68, *((bw - 24) / max(text_width(t, 1, True), 0.1) for t in said)))
    out = []
    for i, ((k, v), t) in enumerate(zip(s, said)):
        h = max(236, top * v / peak)
        col = mix("#F3C9CB", RED, i / (n - 1))
        fg = "#FFFFFF" if i / (n - 1) > 0.62 else INK
        x = i * bw
        w = min(bw + 1, W - x)
        out += [rect(x, H - h, w, h, col), text(x, H - h + 18, w, 84, t, px, fg, True, "center", font="arial", wrap=False, on=col),
                text(x, H - h + 108, w, 34, k, 25, fg, align="center", wrap=False, on=col)]
    out += [text(90, 80, room, 40, c.get("kicker", ""), 26, RED, True), text(90, 130, room, 260, head(c["claim"], 62, room), 62, INK, True, line=1.25, role="title"), _foot(c, INK, on="#F3C9CB", w=900)]
    return _slide(c, out)


@page("hundred", "百格图", "把百分比变成人话：每 100 个里有几个", "data", "low", ("series", "share", "drivers"))
def _hundred(c, rng):
    f = facts(c)
    v, was = int(f["last"][1]), int(f["first"][1])
    dot = 70
    x0, y0 = 90, 170
    out = []
    for r in range(10):                                                          # one native text box a run: easy to recolour
        a, b = min(10, max(0, was - r * 10)), min(10, max(0, v - r * 10))
        a, b = min(a, b), max(a, b)
        for k0, k1, col in ((0, a, RED), (a, b, "#E8757B"), (b, 10, "#DFE1E5")):
            out += [rect(x0 + k * dot + 5, y0 + r * dot + 5, dot - 12, dot - 12, col, oval=True) for k in range(k0, k1)]
    x = 870
    out += [text(x, 90, 960, 40, c.get("kicker", ""), 26, GREY), text(x, 150, 960, 150, c.get("human") or c["claim"], 60, INK, True, line=1.25, role="title"),
            rect(x, 338, 30, 30, RED, oval=True), text(x + 46, 330, 880, 46, f"{f['first'][0]} 就有的 {was} 个", 29, INK, valign="middle"),
            rect(x, 392, 30, 30, "#E8757B", oval=True), text(x + 46, 384, 880, 46, f"到 {f['last'][0]} 多出来的 {v - was} 个" if v >= was else f"到 {f['last'][0]} 少掉的 {was - v} 个", 29, INK, valign="middle")]
    for i, d in enumerate(c["drivers"][:3]):
        y = 490 + i * 150
        out += [rect(x, y - 14, 960, 1, "#D4D7DC"), text(x, y, 250, 110, d["value"], 56, RED, True, font="arial", wrap=False, valign="middle"),
                text(x + 270, y + 4, 690, 40, d["title"], 28, INK, True), text(x + 270, y + 48, 690, 70, d["text"], 23, GREY)]
    return _slide(c, out + [_foot(c)])


def _bits(c: dict) -> list[dict]:
    """Title + text points from drivers, or from the claim when there are no figures."""
    out, seen = [], set()
    for d in c.get("drivers") or []:
        if not isinstance(d, dict):
            continue
        t = str(d.get("title") or "").strip()
        if not t or t in seen:
            continue
        seen.add(t)
        out.append({"title": t[:12], "value": str(d.get("value") or ""), "text": str(d.get("text") or t)})
    for t in (c.get("human"), c.get("verse"), c.get("ask"), c.get("kicker"), c.get("who")):
        t = str(t or "").strip()
        if t and t not in seen and len(out) < 4:
            seen.add(t)
            out.append({"title": t[:10], "value": "", "text": t})
    for part in re.split(r"[。；;，,\n/|]", str(c.get("claim") or "")):
        part = part.strip()
        if part and part not in seen and len(out) < 4:
            seen.add(part)
            out.append({"title": part[:8], "value": "", "text": part})
    while len(out) < 3 and c.get("claim"):
        out.append({"title": str(c["claim"])[:8], "value": "", "text": c["claim"]})
    return out[:4]


@page("pillars", "三根柱", "三根等宽的柱子各讲一件事，没有图也站得住", "data", "mid", ("claim",))
def _pillars(c, rng):
    pts = _bits(c)[:3]
    fills = ("#F7F2F2", "#EEF2F6", "#F4F0E8")
    out = [text(90, 70, 1740, 36, c.get("kicker") or c.get("who") or "", 22, GREY),
           text(90, 116, 1740, 140, head(c["claim"], 48, 1740), 48, INK, True, line=1.2, role="title")]
    gap, top, h = 36, 300, 680
    cw = (W - 180 - gap * (len(pts) - 1)) / len(pts)
    for i, p in enumerate(pts):
        x, col = 90 + i * (cw + gap), fills[i]
        out += [rect(x, top, cw, h, col, radius=18),
                text(x + 36, top + 40, cw - 72, 50, f"{i + 1:02d}", 40, RED, True, font="arial", wrap=False, on=col),
                text(x + 36, top + 110, cw - 72, 70, p["title"], 32, INK, True, on=col),
                text(x + 36, top + 200, cw - 72, 400, p["text"] or p["value"], 24, GREY, on=col)]
    return _slide(c, out + [_foot(c)])


@page("callout", "一句落地", "一个主张占满整页，旁边只留出处", "bold", "low", ("claim",))
def _callout(c, rng):
    paper = "#FAFAF8"
    out = [rect(0, 0, 72, H, RED),
           text(160, 90, 1660, 40, c.get("kicker") or c.get("who") or "", 24, RED, True, on=paper),
           text(160, 200, 1600, 520, head(c["claim"], 72, 1600), 72, INK, True, line=1.2, on=paper, role="title")]
    sub = c.get("human") or c.get("verse") or ""
    if sub:
        out.append(text(160, 760, 1600, 120, sub, 32, GREY, on=paper))
    out.append(rect(160, 920, 120, 6, RED))
    return _slide(c, out + [_foot(c, x=160)], bg=paper)


@page("cards", "四宫格", "四个色块各放一个要点，像卡片钉在墙上", "playful", "mid", ("claim",))
def _cards(c, rng):
    pts = (_bits(c) + _bits(c))[:4]
    fills = (RED, INK, "#E8EDF1", "#F7F2E7")
    fgs = ("#FFFFFF", "#FFFFFF", INK, INK)
    muted = ("#F3C9CB", "#C9CBD0", GREY, GREY)
    out = [text(90, 50, 1740, 90, head(c["claim"], 36, 1740), 36, INK, True, role="title")]
    gap, top = 28, 170
    cw, ch = (W - 180 - gap) / 2, (H - top - 90 - gap) / 2
    for i, p in enumerate(pts):
        col, fg = fills[i], fgs[i]
        x, y = 90 + (i % 2) * (cw + gap), top + (i // 2) * (ch + gap)
        out += [rect(x, y, cw, ch, col, radius=16),
                text(x + 40, y + 36, cw - 80, 50, p["title"], 30, fg, True, on=col),
                text(x + 40, y + 100, cw - 80, ch - 150, p["text"] or p["value"] or p["title"], 24, muted[i], on=col)]
    return _slide(c, out + [_foot(c)])


@page("intro", "开场名牌", "左边一块名牌，右边把主张和要点写清楚", "story", "low", ("claim",))
def _intro(c, rng):
    k = 640
    pts = _bits(c)[:3]
    name = c.get("name") or c.get("who") or c.get("kicker") or ""
    out = [rect(0, 0, k, H, RED),
           text(70, 80, k - 140, 36, c.get("kicker") or "", 22, "#FFFFFF", on=RED),
           text(70, 160, k - 140, 280, name or head(c["claim"], 44, k - 140), 44, "#FFFFFF", True, line=1.2, on=RED),
           text(70, 480, k - 140, 80, c.get("verse") or c.get("human") or "", 26, "#FFFFFF", on=RED),
           text(k + 80, 80, W - k - 160, 200, head(c["claim"], 46, W - k - 160), 46, INK, True, line=1.2, role="title")]
    for i, p in enumerate(pts):
        y = 340 + i * 200
        out += [rect(k + 80, y, 8, 140, RED),
                text(k + 110, y, W - k - 200, 50, p["title"], 28, INK, True),
                text(k + 110, y + 56, W - k - 200, 80, p["text"] or p["value"], 22, GREY)]
    return _slide(c, out + [_foot(c, x=k + 80)])


# ---------------------------------------------------------------- a deck out of them

def deck(c: dict, pages: list[str], seed: int = 0, pack: str = "huawei-red") -> dict:
    rng = random.Random(f"bloom-draw:{seed}")
    for p in pages:
        miss = missing(PAGES[p], c)
        if miss:                       # never drawn with a hole in it
            raise ValueError(f"{p} needs {', '.join(miss)}: " + " ".join(ASK[m][0] for m in miss))
    return {"meta": {"title": c["claim"], "lang": c.get("lang", "zh")}, "style": {"pack": pack, "seed": seed},
            "slides": [PAGES[p]["draw"](c, rng) for p in pages]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m deck_engine.studio.bloom", description="one message, many different pages")
    ap.add_argument("cmd", choices=("labels", "pick", "make", "learn"))
    ap.add_argument("content", nargs="?")
    ap.add_argument("-n", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--occasion", choices=OCCASIONS)
    ap.add_argument("--recent", default="", help="pages used lately, newest last: a,b,c")
    ap.add_argument("--page", help="learn: the page that was used")
    ap.add_argument("--changed", type=float, help="learn: 0 left alone, 1 replaced")
    ap.add_argument("-o", "--out", default="out/bloom")
    a = ap.parse_args(argv)
    if a.cmd == "labels":
        print(json.dumps([label(p) for p in PAGES.values()], ensure_ascii=False, indent=1))
        return 0
    from . import harness
    book = harness.store() / "bloom-taste.json"
    taste = json.loads(book.read_text("utf-8")) if book.is_file() else {}
    if a.cmd == "learn":
        if not a.page or a.changed is None:
            ap.error("learn needs --page and --changed")
        learn(taste, a.page, a.changed, a.occasion)
        book.parent.mkdir(parents=True, exist_ok=True)
        book.write_text(json.dumps(taste, indent=1), "utf-8")
        print(json.dumps(taste))
        return 0
    if not a.content:
        ap.error("content.json is needed")
    c = json.loads(Path(a.content).read_text("utf-8"))
    got = pick(c, a.n, a.seed, a.occasion, [x for x in a.recent.split(",") if x], taste=taste)
    print(json.dumps(got, ensure_ascii=False, indent=1))
    if a.cmd == "make":
        from .. import engine
        rep = engine.render(deck(c, got["pages"], a.seed), formats=("html", "png", "pptx"), out_dir=a.out)["report"]
        for sl in rep["slides"]:
            for x in sl["issues"]:
                print(f"  {got['pages'][sl['i']]} [{x['severity']}] {x['rule']}: {x['msg'][:220]}")
        print(f"fails={rep['fails']} warns={rep['warns']} -> {a.out}")
        return 1 if rep["fails"] else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
