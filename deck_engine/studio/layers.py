"""Pages with depth, for a message with few words: the sheet is one picture or one colour from edge to edge, and things stand
in front of and behind each other. They join the pages of bloom.py and are picked the same way.

Every page fills the sheet, has one thing that is seen first, and sets its words at 24px or more. Only the claim is needed;
`points` pages also take two to four {title, value, text}. A picture is `photo` {src, licence, credit} when a person or a
search gives one, else a drawing of the engine (CC0). Everything but the picture is a native shape: in PowerPoint each
piece can be brought to the front or sent to the back.
"""
from __future__ import annotations

from ..stage import deep_of
from ..util import contrast, mix, text_width
from .bloom import GREY, INK, RED, H, W, _b, _foot, _slide, fit, head, page, rect, text

NIGHT, DEEP, PALE = "#0E1420", "#8E0008", "#F3F1EC"
# the same page in another colour: the tints a page uses, from deepest to palest. A page with the engine's own drawing stays
# red, because the drawing is painted in the colours of the pack.
TINTS = ("#8E0008", RED, "#D6303A", "#E4555D", "#FF6B73", "#E9C9CB", "#F7D9DB", "#FFE3E4", "#FBE9EA")
COLOURS = {"blue": ("#073E75", "#0B5CAB", "#1F70C0", "#4A90D6", "#6FB1F2", "#C6D8EA", "#D6E5F4", "#E3EFFB", "#E8F1FB"),
           "green": ("#064836", "#0B6B4F", "#1C7F61", "#3FA283", "#5CC9A5", "#C3DDD4", "#D3EAE2", "#DDF3EB", "#E6F5F0"),
           "violet": ("#3A2673", "#5B3FA8", "#6E52BC", "#8F76D3", "#B49CF5", "#D5CCEA", "#E1DAF3", "#ECE6FB", "#F0ECFB")}
ART = ("skyline", "mountains", "horizon", "sky-clouds", "aisles", "facade")


def cells(c: dict) -> list[dict]:
    """What can stand on the page beside the claim, best first: points, then reasons, then before and after."""
    out = [{"title": p.get("title", ""), "value": str(p.get("value") or ""), "text": p.get("text") or ""} for p in [*(c.get("points") or []), *(c.get("drivers") or [])] if p.get("title")]
    out += [{"title": p["name"], "value": f"{p['b']:g}{p.get('unit', '')}", "text": f"{(c.get('pair_names') or ['', ''])[0]} {p['a']:g}{p.get('unit', '')}".strip()} for p in c.get("pairs") or [] if p.get("name")]
    seen: set[str] = set()
    return [p for p in out if not (p["title"] in seen or seen.add(p["title"]))][:4]


def block(t: str, w: float, h: float, most: float, least: float = 24, line: float = 1.2, keep: float = .68) -> tuple[str, int]:
    """The words broken where a person would and the largest size at which they fill w x h."""
    def largest(whole: bool) -> float:
        size = most
        while size > least:
            rows = head(t, size, w).split("\n")
            wide = [text_width(x, size, True) for x in rows]
            if whole and max(wide) <= w * .97 and len(rows) * size * line <= h or not whole and sum(max(1, -(-x // (w * .95))) for x in wide) * size * line <= h:
                break
            size -= 2
        return size
    whole, wrapped = largest(True), largest(False)
    size = whole if whole >= keep * wrapped else wrapped        # a break after the comma is worth a smaller size than a figure cut in two
    return head(t, size, w), int(size)


def tints(accent: str) -> tuple[str, ...]:
    """The nine tints of a page in any colour, dark enough where white words stand on them."""
    deep = next(c for k in range(21) if contrast(c := mix(accent, "#000000", k * .05), "#FFFFFF") >= 5.4)
    return (deep_of(accent), deep, *(mix(deep, "#FFFFFF", k) for k in (.08, .30, .42, .78, .84, .88, .92)))


def painted(fn):
    """Half the draws keep the red, the others take one of three colours; `accent` in the content (red, blue, green, violet or
    #RRGGBB) decides."""
    def draw(c, rng):
        s, pick = fn(c, rng), c.get("accent") or rng.choice(("red", "red", "red", *COLOURS))
        if str(pick).startswith("#"):
            if pick.upper() == RED:
                return s
            to = dict(zip(TINTS, tints(pick)))
            s["boxes"] = [{k: to.get(v, v).replace("==", "**") if isinstance(v, str) else v for k, v in b.items()} for b in s["boxes"]]
            return s
        own = any((b.get("image") or {}).get("art") for b in s["boxes"])
        if pick not in COLOURS or own and not c.get("accent"):
            return s
        to = dict(zip(TINTS, COLOURS[pick]))
        s["boxes"] = [{k: to.get(v, v).replace("==", "**") if isinstance(v, str) else v for k, v in b.items()} for b in s["boxes"]]      # == marks take the red of the pack: bold instead
        return s
    return draw


def photo(c: dict, rng, x=0, y=0, w=W, h=H, art=None) -> dict:
    return _b(x, y, w, h, image={"fit": "cover", **(c["photo"] if isinstance(c.get("photo"), dict) and c["photo"].get("src") else {"art": art or rng.choice(ART)})}, role="picture")


def words(x, y, w, h, t, most, color, on, keep=.68, **k) -> dict:
    said, size = block(t, w, h, most, keep=keep)
    return text(x, y, w, h, said, size, color, True, line=1.2, on=on, **k)


def star(c: dict) -> tuple[str, str] | None:
    """The one figure worth the largest type, and its name."""
    s = c.get("series") or []
    if s:
        return f"{s[-1][1]:g}{c.get('unit', '')}", f"{c.get('metric', '')} {s[-1][0]}".strip()
    p = next((p for p in cells(c) if p["value"]), None)
    return (p["value"], p["title"]) if p else None


@page("bleed", "满幅实景", "一张图铺满整页，结论压在图上，数字浮在最前", "bold", "low", ())
@painted
def _bleed(c, rng):
    out = [photo(c, rng), rect(0, 0, W, H, NIGHT, opacity=.42), rect(0, 0, 1180, H, NIGHT, opacity=.55), rect(110, 150, 96, 12, RED),
           text(110, 188, 1000, 48, c.get("kicker", ""), 28, "#E9C9CB", True, on=NIGHT), words(110, 250, 1240, 430, c["claim"], 108, "#FFFFFF", NIGHT, role="title")]
    ps = cells(c)
    if ps:
        w = (W - 220 - 28 * (len(ps) - 1)) / len(ps)
        for i, p in enumerate(ps):
            x = 110 + i * (w + 28)
            first = i == 0
            on, ink = (RED, "#FFFFFF") if first else ("#FFFFFF", INK)
            top = 716 if first else 748                          # the first card stands a step higher and nearer
            out += [rect(x, top, w, 1000 - top, on, radius=18) | {"shadow": True}, text(x + 34, top + 26, w - 60, 100, p["value"] or p["title"], fit(p["value"] or p["title"], 84, w - 60), ink, True, font="arial", wrap=False, valign="middle", on=on),
                    text(x + 34, top + 132, w - 60, 40, p["title"] if p["value"] else "", 28, ink, True, on=on), text(x + 34, top + 174, w - 60, 1000 - top - 184, p["text"], 26, "#F7D9DB" if first else GREY, on=on)]
    return _slide(c, out + [_foot(c, "#E3E6EA", x=110, on=NIGHT)])


@page("behind", "巨字在后", "最重要的那个数大到出血，站在所有东西后面", "bold", "low", ("figure",))
@painted
def _behind(c, rng):
    v, name = star(c)
    size = min(400, fit(v, 400, 1880))
    ps = [p for p in cells(c) if p["title"] != name][:3]
    wide = 1700 if not ps else 1060
    out = [rect(0, 0, W, H, RED), text(60, 90, 1860, 470, v, size, "#E4555D", True, font="arial", wrap=False, valign="middle", line=1.0, on=RED, role="art"),
           text(110, 54, 1200, 48, c.get("kicker", ""), 28, "#FFE3E4", True, on=RED)]
    out += [rect(110, 470, wide, 470, "#FFFFFF", radius=8) | {"shadow": True}, rect(110, 470, 16, 470, INK),
            words(176, 500, wide - 120, 300, c["claim"], 92, INK, "#FFFFFF", role="title", valign="middle"),
            text(176, 820, wide - 120, 84, f"{name}  =={v}==", 42, INK, True, valign="middle", on="#FFFFFF")]
    for i, p in enumerate(ps):                                 # the cards at the right stand in front of the panel, each a step further out
        h = 640 / len(ps)
        x, y = 1090 + i * 40, 270 + i * h
        on = INK if i % 2 == 0 else "#FFFFFF"
        ink = "#FFFFFF" if on == INK else INK
        out += [rect(x, y, 680, h - 20, on, radius=8) | {"shadow": True}, text(x + 40, y + 12, 600, h * .41, p["value"] or p["title"], fit(p["value"] or p["title"], min(110, h * .34), 590), ink, True, font="arial", wrap=False, valign="middle", on=on),
                text(x + 40, y + 8 + h * .41, 610, h * .59 - 40, (f"{p['title']}  " if p["value"] else "") + p["text"], 32 if h > 250 else 28, "#D5D8DE" if on == INK else GREY, on=on, valign="middle", line=1.22)]
    return _slide(c, out + [_foot(c, "#FFE3E4", x=110, on=RED)])


@page("window", "开窗", "图占大半，白板伸进图里，红块压住角", "calm", "low", ())
@painted
def _window(c, rng):
    v = star(c)
    out = [rect(0, 0, W, H, PALE), photo(c, rng, 700, 0, 1220, 900), rect(110, 190, 1010, 560, "#FFFFFF") | {"shadow": True},
           text(170, 236, 860, 44, c.get("kicker", ""), 26, DEEP, True, on="#FFFFFF"), words(170, 300, 890, 400, c["claim"], 92, INK, "#FFFFFF", role="title", valign="middle")]
    ps = [p for p in cells(c) if not v or p["title"] != v[1]][:2 if v else 3]
    if v:
        out += [rect(1000, 640, 520, 330, RED) | {"shadow": True}, text(1040, 668, 440, 180, v[0], fit(v[0], 150, 440), "#FFFFFF", True, font="arial", wrap=False, valign="middle", on=RED),
                text(1040, 862, 440, 80, v[1], 28, "#FFE3E4", True, on=RED)]
    for i, p in enumerate(ps):
        x = 110 + i * 292 if v else 110 + i * 560
        out += [rect(x, 800, 56, 6, RED), text(x, 816, 280 if v else 520, 74, p["value"] or p["title"], fit(p["value"] or p["title"], 56, 270 if v else 500), INK, True, font="arial", wrap=False, valign="middle", on=PALE),
                text(x, 896, 280 if v else 520, 90, p["title"] if p["value"] else p["text"], 26, GREY, on=PALE)]
    return _slide(c, out + [_foot(c, GREY, x=110, on=PALE)])


@page("ledge", "台阶", "红色台面托起几块白板，一块比一块高", "bold", "mid", ("points",))
@painted
def _ledge(c, rng):
    ps = cells(c)
    out = [rect(0, 0, W, H, "#FFFFFF"), rect(0, 600, W, 480, RED), rect(1500, -260, 620, 620, "#FBE9EA", oval=True), text(110, 74, 1200, 44, c.get("kicker", ""), 28, RED, True, on="#FFFFFF"),
           words(110, 128, 1500, 210, c["claim"], 88, INK, "#FFFFFF", role="title")]
    n, gap = len(ps), 36
    w = (W - 220 - gap * (n - 1)) / n
    say = min(block(p["text"], w - 70, 108 + i * (150 / max(1, n - 1)), 34, 24, 1.45, keep=9)[1] for i, p in enumerate(ps))      # one size for all the cards
    for i, p in enumerate(ps):
        x, top = 110 + i * (w + gap), 560 - i * (150 / max(1, n - 1))
        last = i == n - 1
        on, ink = (INK, "#FFFFFF") if last else ("#FFFFFF", INK)
        out += [rect(x, top, w, 980 - top, on, radius=10) | {"shadow": True}, text(x + 38, top + 34, w - 70, 150, p["value"] or f"{i + 1}", fit(p["value"] or f"{i + 1}", 128, w - 70), "#FF6B73" if last else RED, True, font="arial", wrap=False, valign="middle", on=on),
                text(x + 38, top + 196, w - 70, 58, p["title"], 42, ink, True, on=on), rect(x + 38, top + 268, 60, 5, "#FF6B73" if last else RED),
                text(x + 38, top + 292, w - 70, 980 - top - 312, p["text"], say, "#D5D8DE" if last else GREY, line=1.4, on=on)]
    return _slide(c, out + [_foot(c, "#FFE3E4", x=110, on=RED)])


@page("deck3", "叠卡", "几张卡片前后叠着，最前面那张是结论", "playful", "mid", ("points",))
@painted
def _deck3(c, rng):
    ps = cells(c)[:3]
    out = [rect(0, 0, W, H, "#1D2733"), rect(1180, -300, 1100, 1100, "#263444", oval=True), rect(-300, 560, 900, 900, "#263444", oval=True)]
    tones = ("#3A4B60", "#C9D3DF", "#F2C94C")
    for i, p in enumerate(reversed(ps)):                       # from the back to the front, each a step lower and to the left
        k = len(ps) - 1 - i
        x, y, w, h = 980 + k * 90, 110 + i * 40, 780, 780
        out.append(rect(x, y, w, h, tones[k % 3], radius=22) | {"shadow": True})
    n = len(ps)
    out.append(rect(110, 250, 1010, 720, "#FFFFFF", radius=22) | {"shadow": True})
    out += [rect(110, 250, 1010, 20, RED), text(170, 312, 880, 44, c.get("kicker", ""), 28, RED, True, on="#FFFFFF"), words(170, 376, 890, 540, c["claim"], 104, INK, "#FFFFFF", role="title", valign="middle")]
    row = 640 / n
    out.append(rect(1060, 180, 750, 700, "#FFFFFF", radius=22) | {"shadow": True})
    for i, p in enumerate(ps):
        y = 210 + i * row
        if i:
            out.append(rect(1140, y, 630, 2, "#D9DDE3"))
        out += [text(1140, y + 16, 300, row - 32, p["value"] or f"{i + 1}", fit(p["value"] or f"{i + 1}", 84, 280), RED, True, font="arial", wrap=False, valign="middle", on="#FFFFFF"),
                text(1450, y + 16, 330, row - 32, f"=={p['title']}==\n{p['text']}" if p["text"] else p["title"], 32, INK, valign="middle", line=1.35, on="#FFFFFF")]
    return _slide(c, out + [_foot(c, "#C9D3DF", x=110, on="#1D2733")])


@page("poster", "满版大字", "字就是画面，铺满整页", "bold", "low", ())
@painted
def _poster(c, rng):
    import re
    parts = [x.strip() for x in re.split(r"(?<=[，、；：。！])|(?<=[,:;.!])\s+", c["claim"]) if x.strip()]
    tall = lambda ps: sum(min(330.0, 1600 / max(text_width(x, 1, True), .1)) * 1.26 for x in ps)
    while len(parts) < 4 and tall(parts) < 600:                # still room: the longest line becomes two, between words, never inside a figure
        k = max(range(len(parts)), key=lambda q: text_width(parts[q], 1, True))
        t = parts[k]
        gaps = [m.end() for m in re.finditer(r"\s", t)] or [m.end() for m in re.finditer(r"(?<=..)[的了和与及让把向对为到从是在]", t) if m.end() < len(t) - 1]      # Chinese: only after a small word, never inside one
        if not gaps:
            break
        cut = min(gaps, key=lambda q: abs(q - len(t) / 2))
        parts[k:k + 1] = [t[:cut].strip(), t[cut:].strip()]
    parts = [p.rstrip("，、；：,;: 。") for p in parts][:4]
    dark = rng.random() < .5
    paper = NIGHT if dark else RED
    sizes = [min(330.0, 1600 / max(text_width(p, 1, True), .1)) for p in parts]
    room = 800
    loud = max(range(len(parts)), key=lambda q: (bool(re.search(r"\d", parts[q])), sizes[q]))       # the line with the figure, else the largest
    k = min(1.0, room / sum(z * 1.26 for z in sizes))
    y = 120 + (room - sum(z * k * 1.26 for z in sizes)) / 2
    out = [rect(0, 0, W, H, paper), rect(1180, 340, 1100, 1100, "#1B2536" if dark else "#D6303A", oval=True)]
    for i, (p, z) in enumerate(zip(parts, sizes)):
        z *= k
        h = z * 1.26
        big = i == loud and len(parts) > 1
        if big:                                                # the loudest line stands on its own bar, in front of the circle
            out.append(rect(0, y + 6, min(W, 110 + text_width(p, z, True) + 70), h - 6, "#FFFFFF" if not dark else RED))
        out.append(text(110, y, 1800, h, p, int(z), RED if big and not dark else "#FFFFFF", True, wrap=False, valign="middle", line=1.0, on="#FFFFFF" if big and not dark else RED if big else paper, role="title" if i == 0 else "text"))
        y += h
    out += [text(110, 60, 1500, 44, c.get("kicker", ""), 30, "#FFE3E4" if not dark else "#C9D3DF", True, on=paper), text(110, 950, 1500, 44, c.get("ask") or "", 32, "#FFFFFF", True, on=paper)]
    return _slide(c, out + [_foot(c, "#FFE3E4" if not dark else "#C9D3DF", x=110, on=paper)])


@page("filmstrip", "横幅长卷", "一条画面横贯整页，数字一半在画里一半在画外", "calm", "mid", ("points",))
@painted
def _filmstrip(c, rng):
    ps = cells(c)
    out = [rect(0, 0, W, H, "#FFFFFF"), photo(c, rng, 0, 330, W, 400, art=rng.choice(("mountains", "skyline", "horizon"))), rect(0, 330, W, 400, NIGHT, opacity=.18),
           text(110, 62, 1300, 44, c.get("kicker", ""), 28, RED, True, on="#FFFFFF"), words(110, 112, 1700, 190, c["claim"], 86, INK, "#FFFFFF", role="title")]
    n, gap = len(ps), 32
    w = (W - 220 - gap * (n - 1)) / n
    for i, p in enumerate(ps):
        x = 110 + i * (w + gap)
        out += [rect(x, 590, w, 390, "#FFFFFF", radius=6) | {"shadow": True}, rect(x, 590, w, 12, RED if i == 0 else INK),
                text(x + 34, 624, w - 64, 124, p["value"] or p["title"], fit(p["value"] or p["title"], 104, w - 64), RED if i == 0 else INK, True, font="arial", wrap=False, valign="middle", on="#FFFFFF"),
                text(x + 34, 758, w - 64, 46, p["title"] if p["value"] else "", 36, INK, True, on="#FFFFFF"), text(x + 34, 818, w - 64, 150, p["text"], 32, GREY, line=1.4, on="#FFFFFF")]
    return _slide(c, out + [_foot(c, GREY, x=110, on="#FFFFFF")])


@page("orbit", "半个圆", "半个大圆从边上切进来，事实沿着圆边排开", "playful", "mid", ("points",))
@painted
def _orbit(c, rng):
    ps = cells(c)
    out = [rect(0, 0, W, H, PALE), rect(-620, -210, 1500, 1500, RED, oval=True), rect(-520, -110, 1300, 1300, "#D6303A", oval=True), text(96, 200, 570, 44, c.get("kicker", ""), fit(c.get("kicker") or "-", 28, 560), "#FFFFFF", True, on="#D6303A"),
           words(96, 260, 650, 560, c["claim"], 92, "#FFFFFF", "#D6303A", keep=.5, role="title", valign="middle")]
    n = len(ps)
    step = 860 / n
    for i, p in enumerate(ps):
        cy = 110 + step * (i + .5)
        dx = (750 ** 2 - (cy - 540) ** 2) ** .5                # where the edge of the circle is at this height
        x = 130 + dx
        r = min(150, step * .42)
        out += [rect(x - r, cy - r, 2 * r, 2 * r, "#FFFFFF", oval=True) | {"shadow": True}, text(x - r + 14, cy - r, 2 * r - 28, 2 * r, p["value"] or f"{i + 1}", fit(p["value"] or f"{i + 1}", r * .74, 2 * r - 50), RED, True, "center", "middle", font="arial", wrap=False, line=1.0, on="#FFFFFF"),
                text(x + r + 34, cy - 80, 1810 - x - r - 34, 76, p["title"], 54, INK, True, on=PALE), text(x + r + 34, cy + 4, 1810 - x - r - 34, max(52, r * .96), p["text"], 36, GREY, line=1.3, on=PALE)]
    return _slide(c, out + [_foot(c, GREY, x=1000, w=810, align="right", on=PALE)])
