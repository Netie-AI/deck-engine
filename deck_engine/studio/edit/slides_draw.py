"""One slide of a .pptx as HTML, straight from its XML: no Office, no waiting, every part still a thing that can be clicked.

One unit of the page is 9525 EMU (1/96 inch). Colours, fonts and places come down the way PowerPoint takes them: theme, master, layout,
placeholder, shape, paragraph, run. What cannot be drawn (video, ink, odd charts) is a box with its name; it stays in the file.
Every shape carries data-k, the id a step names it by (a second shape with the same id is `7~2`)."""
from __future__ import annotations

import colorsys
import html
import math
import re
import zlib
from urllib.parse import quote

from . import slides_chart, slides_geo as G
from .slides_zip import MC, A, C, P, Pack, R, parse

PX = 9525
MARK, MEDIA = "\ue0fe", "\ue0fd"                            # stand for a number the page gives and for the address of the file's pictures
SHAPES = {P + t for t in ("sp", "pic", "grpSp", "graphicFrame", "cxnSp", "contentPart")}
DGM = "http://schemas.microsoft.com/office/drawing/2008/diagram"
NAMED = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF", "yellow": "FFFF00", "gray": "808080", "grey": "808080", "orange": "FFA500", "ltGray": "D3D3D3", "dkGray": "A9A9A9",
         "cyan": "00FFFF", "magenta": "FF00FF", "darkBlue": "00008B", "navy": "000080", "purple": "800080", "silver": "C0C0C0", "maroon": "800000", "teal": "008080", "lime": "00FF00", "gold": "FFD700"}
COLORS = ("srgbClr", "schemeClr", "sysClr", "prstClr", "scrgbClr", "hslClr")
SAME_FONT = {"微软雅黑": "Microsoft YaHei", "宋体": "SimSun", "黑体": "SimHei", "等线": "DengXian", "仿宋": "FangSong", "楷体": "KaiTi", "新宋体": "NSimSun", "等线 light": "DengXian Light"}
# height of a line over the size of the type, so a page looks the same on a computer that lacks the font
TALL = {"Microsoft YaHei": 1.32, "Microsoft YaHei UI": 1.27, "SimSun": 1.141, "NSimSun": 1.141, "SimHei": 1.141, "KaiTi": 1.141, "FangSong": 1.141, "Calibri": 1.2207, "Arial": 1.15, "Times New Roman": 1.15, "Segoe UI": 1.33,
        "Arial Narrow": 1.15, "Cambria": 1.172, "Verdana": 1.215, "Tahoma": 1.207, "Georgia": 1.136}
SERIF = re.compile(r"song|sun|times|serif|georgia|cambria|garamond|宋|fang|仿|kai|楷|ming|mincho", re.I)
DASH = {"dash": (4, 3), "sysDash": (3, 1), "dot": (1, 3), "sysDot": (1, 1), "lgDash": (8, 3), "dashDot": (4, 3, 1, 3), "lgDashDot": (8, 3, 1, 3), "lgDashDotDot": (8, 3, 1, 3, 1, 3), "sysDashDot": (3, 1, 1, 1), "sysDashDotDot": (3, 1, 1, 1, 1, 1)}
WINGDINGS = {"l": "●", "n": "■", "Ø": "➢", "ü": "✓", "§": "▪", "u": "◆", "q": "❑", "v": "❖", "à": "→", "è": "➔", "¨": "□", "o": "□", "Ÿ": "•", "w": "⬥", "m": "○", "p": "□", "û": "✗", "þ": "☑", "ð": "⇨", "F": "☞", "J": "☺", "ª": "✦"}
TAGS = [A + t for t in ("lvl1pPr", "lvl2pPr", "lvl3pPr", "lvl4pPr", "lvl5pPr", "lvl6pPr", "lvl7pPr", "lvl8pPr", "lvl9pPr")]


def esc(t) -> str:
    return html.escape(str(t).replace(MARK, "").replace(MEDIA, ""), quote=True)


def f(v: float) -> str:
    return G.n(round(v, 2))


def css(c: tuple) -> str:
    r, g, b, a = c
    return f"#{r:02X}{g:02X}{b:02X}" if a >= .999 else f"rgba({r},{g},{b},{a:.3g})"


# ------------------------------------------------------------------ theme

class Theme:
    """Colours, fonts and the format list of one master, seen through its colour map."""

    def __init__(self, pack: Pack, part: str | None, cmap: dict):
        root = pack.xml(part) if part else None
        self.map, self.col = cmap, {}
        self.fonts = {"mj": {}, "mn": {}}
        self.fmt = None
        if root is not None:
            for e in root.iterfind(f"{A}themeElements/{A}clrScheme/*"):
                if len(e):
                    self.col[e.tag.rsplit("}", 1)[-1]] = e[0].get("val") if e[0].tag == A + "srgbClr" else e[0].get("lastClr") or "000000"
            for k, t in (("mj", "majorFont"), ("mn", "minorFont")):
                el = root.find(f"{A}themeElements/{A}fontScheme/{A}{t}")
                if el is not None:
                    got = {q: (el.find(A + tag).get("typeface") if el.find(A + tag) is not None else "") for q, tag in (("lt", "latin"), ("ea", "ea"))}
                    hans = next((e.get("typeface") for e in el.iterfind(A + "font") if e.get("script") == "Hans"), "")
                    self.fonts[k] = {"lt": got["lt"], "ea": got["ea"] or hans}
            self.fmt = root.find(f"{A}themeElements/{A}fmtScheme")

    def scheme(self, name: str) -> str:
        return self.col.get(self.map.get(name, name), self.col.get({"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}.get(name, name), "000000"))

    def color(self, el, ph: tuple | None = None) -> tuple | None:
        """The first colour in el (or el itself) as r, g, b, alpha."""
        if el is None:
            return None
        t = el.tag.rsplit("}", 1)[-1]
        if t not in COLORS:
            return self.color(next((c for c in el if isinstance(c.tag, str) and c.tag.rsplit("}", 1)[-1] in COLORS), None), ph)
        v, a = el.get("val") or "", 1.0
        try:
            if t == "srgbClr":
                rgb = [int(v[i:i + 2], 16) for i in (0, 2, 4)]
            elif t == "schemeClr" and v == "phClr":
                rgb, a = list((ph or (0, 0, 0, 1))[:3]), (ph or (0, 0, 0, 1))[3]
            elif t == "schemeClr":
                s = self.scheme(v)
                rgb = [int(s[i:i + 2], 16) for i in (0, 2, 4)]
            elif t == "sysClr":
                s = el.get("lastClr") or ("FFFFFF" if v == "window" else "000000")
                rgb = [int(s[i:i + 2], 16) for i in (0, 2, 4)]
            elif t == "scrgbClr":
                rgb = [round(255 * _gamma(int(el.get(k)) / 100000)) for k in "rgb"]
            elif t == "hslClr":
                rgb = [round(255 * q) for q in colorsys.hls_to_rgb(int(el.get("hue")) / 21600000, int(el.get("lum")) / 100000, int(el.get("sat")) / 100000)]
            else:
                s = NAMED.get(v, "808080")
                rgb = [int(s[i:i + 2], 16) for i in (0, 2, 4)]
        except (ValueError, TypeError):
            rgb = [0, 0, 0]
        for m in el:
            if not isinstance(m.tag, str):
                continue
            k, q = m.tag.rsplit("}", 1)[-1], int(m.get("val") or 0) / 100000
            if k == "alpha":
                a = q
            elif k == "alphaMod":
                a *= q
            elif k in ("tint", "shade"):
                lin = [_lin(c / 255) * q + (1 - q if k == "tint" else 0) for c in rgb]
                rgb = [round(255 * _gamma(c)) for c in lin]
            elif k in ("lumMod", "lumOff", "satMod", "satOff", "lum", "sat"):
                hh, ll, ss = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
                if k[:3] == "lum":
                    ll = ll * q if k == "lumMod" else ll + q if k == "lumOff" else q
                else:
                    ss = ss * q if k == "satMod" else ss + q if k == "satOff" else q
                rgb = [round(255 * c) for c in colorsys.hls_to_rgb(hh, min(1, max(0, ll)), min(1, max(0, ss)))]
            elif k == "inv":
                rgb = [255 - c for c in rgb]
            elif k == "gray":
                rgb = [round(.3 * rgb[0] + .59 * rgb[1] + .11 * rgb[2])] * 3
        return (*(min(255, max(0, c)) for c in rgb), min(1, max(0, a)))

    def font(self, face: str, ea: bool = False) -> str:
        m = re.match(r"\+(mj|mn)-(lt|ea|cs)$", face or "")
        return self.fonts[m[1]].get("ea" if m[2] == "ea" else "lt") or "" if m else face or ""


def _lin(c):
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def _gamma(c):
    c = min(1, max(0, c))
    return c * 12.92 if c <= .0031308 else 1.055 * c ** (1 / 2.4) - .055


def stack(latin: str, ea: str) -> str:
    """A font-family list: Latin letters in the Latin face, the rest falls to the Chinese face, then to what a computer has."""
    names = []
    for x in (latin, ea):
        x = re.sub(r"[\"'\\;{}<>@]", "", x or "").strip()
        for y in (x, SAME_FONT.get(x.lower(), ""), next((k for k, v in SAME_FONT.items() if v.lower() == x.lower()), "")):
            if y and y not in names:
                names.append(y)
    tail = ["Noto Serif CJK SC", "serif"] if SERIF.search(ea or latin or "") else ["Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "sans-serif"]
    return ",".join(f"'{x}'" if x not in ("serif", "sans-serif") else x for x in [*names, *[t for t in tail if t not in names]])


# ------------------------------------------------------------------ the deck around a slide

def order(pack: Pack) -> tuple[str, list[dict]]:
    """(the presentation part, [{id, part, el}] in order)."""
    main = pack.to("", "officeDocument")
    if not main:
        raise ValueError("no presentation in this file")
    rel, out = pack.rels(main), []
    for e in pack.xml(main).iterfind(f"{P}sldIdLst/{P}sldId"):
        t = rel.get(e.get(R + "id"))
        if t and pack.has(t[1]):
            out.append({"id": int(e.get("id")), "part": t[1], "rid": e.get(R + "id")})
    return main, out


def size(pack: Pack, main: str) -> tuple[float, float]:
    e = pack.xml(main).find(P + "sldSz")
    return (int(e.get("cx")) / PX, int(e.get("cy")) / PX) if e is not None else (960.0, 720.0)


def tree(pack: Pack, part: str, edit: bool = False):
    return pack.xml(part, edit).find(f"{P}cSld/{P}spTree")


def real(el):
    """The shape inside a choice of two drawings: the older one when it can be drawn."""
    if el.tag != MC + "AlternateContent":
        return el if el.tag in SHAPES else None
    for b in [*el.iterfind(MC + "Fallback"), *el.iterfind(MC + "Choice")]:
        got = next((c for c in b if c.tag in SHAPES), None)
        if got is not None:
            return got
    return None


def nv(el):
    return next((c for c in el.iter(P + "cNvPr")), None)


def keys(sptree) -> list[tuple[str, object, object]]:
    """[(key, shape, what stands in the tree)] of every shape in drawing order, groups before what is in them."""
    out, seen = [], {}

    def walk(parent):
        for c in parent:
            el = real(c)
            if el is None:
                continue
            i = (nv(el).get("id") if nv(el) is not None else None) or "0"
            seen[i] = seen.get(i, 0) + 1
            out.append((i if seen[i] == 1 else f"{i}~{seen[i]}", el, c))
            if el.tag == P + "grpSp":
                walk(el)
    walk(sptree)
    return out


def stamp(pack: Pack, part: str) -> str:
    """Changes when anything the slide is drawn from changes."""
    seen, todo, h = set(), [part], 0
    while todo:
        q = todo.pop()
        if q in seen or not pack.has(q):
            continue
        seen.add(q)
        h = zlib.crc32(f"{q}{pack.crc(q)}".encode(), h)
        if pack.has(rn := pack.rels_name(q)):
            h = zlib.crc32(f"{pack.crc(rn)}".encode(), h)
        todo += [t for k, t, x in pack.rels(q).values() if not x and k in ("slideLayout", "slideMaster", "theme", "chart", "image", "diagramDrawing", "themeOverride") and not (k == "slideLayout" and "slideMasters/" in q)]
    return f"{h:08x}"


class Sheet:
    """What a slide inherits: layout, master, theme, text styles."""

    def __init__(self, pack: Pack, part: str, main: str):
        self.pack, self.part, self.main = pack, part, main
        self.root = pack.xml(part)
        self.layout = pack.to(part, "slideLayout") if "slideLayouts/" not in part else part
        self.master = pack.to(self.layout, "slideMaster") if self.layout else None
        mroot = pack.xml(self.master) if self.master else None
        cm = mroot.find(P + "clrMap") if mroot is not None else None
        for q in ([self.layout] if self.layout else []) + [part]:
            o = pack.xml(q).find(f"{P}clrMapOvr/{A}overrideClrMapping")
            cm = o if o is not None else cm
        self.theme = Theme(pack, pack.to(self.master, "theme") if self.master else None, dict(cm.attrib) if cm is not None else {})
        self.styles = mroot.find(P + "txStyles") if mroot is not None else None
        self.default = pack.xml(main).find(P + "defaultTextStyle")
        self.ph = {q: [(e, e.find(f"{P}nvSpPr/{P}nvPr/{P}ph")) for e in tree(pack, q).iter(P + "sp") if e.find(f"{P}nvSpPr/{P}nvPr/{P}ph") is not None] if q else [] for q in (self.layout, self.master)}
        self.n = 0

    def uid(self) -> str:
        self.n += 1
        return f"g{MARK}{self.n}"

    def above(self, el) -> list:
        """The placeholders of layout and master a shape takes from, the nearest first."""
        ph = el.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
        ph = ph if ph is not None else el.find(f"{P}nvPicPr/{P}nvPr/{P}ph")
        if ph is None:
            return []
        t, i, out = ph.get("type", "obj"), ph.get("idx"), []
        same = {"ctrTitle": "title", "subTitle": "body", "obj": "body", "tbl": "body", "chart": "body", "pic": "body", "dgm": "body", "media": "body", "clipArt": "body"}
        lay = self.ph.get(self.layout, [])
        got = next((e for e, q in lay if i is not None and q.get("idx") == i), None) if i not in (None, "0") else None
        if got is None:
            got = next((e for e, q in lay if q.get("type", "obj") == t and (i is None or q.get("idx", "0") == i)), None)
        if got is None:
            got = next((e for e, q in lay if same.get(q.get("type", "obj"), q.get("type", "obj")) == same.get(t, t) and t not in ("obj", "body")), None)
        if got is not None and got is not el:
            out.append(got)
            t = got.find(f"{P}nvSpPr/{P}nvPr/{P}ph").get("type", t)
        up = next((e for e, q in self.ph.get(self.master, []) if q.get("type", "obj") == same.get(t, t)), None)
        return [*out, *([up] if up is not None and up is not el else [])]

    def role(self, el) -> str | None:
        ph = el.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
        return ph.get("type", "obj") if ph is not None else None

    def style_of(self, el):
        """title, body or other style of the master."""
        r = self.role(el)
        if self.styles is None:
            return None
        return self.styles.find(P + ("titleStyle" if r in ("title", "ctrTitle") else "bodyStyle" if r and r not in ("dt", "ftr", "sldNum", "hdr") else "otherStyle"))


def spot(el, sheet: Sheet | None = None):
    """The xfrm a shape is drawn by: its own, or the one of its placeholder."""
    if el.tag == P + "graphicFrame":
        x = el.find(P + "xfrm")
    elif el.tag == P + "grpSp":
        x = el.find(f"{P}grpSpPr/{A}xfrm")
    elif el.tag == P + "contentPart":
        x = next((c for c in el if c.tag.endswith("}xfrm")), None)
    else:
        x = el.find(f"{P}spPr/{A}xfrm")
    if (x is None or x.find(A + "off") is None) and sheet is not None:
        for up in sheet.above(el):
            y = up.find(f"{P}spPr/{A}xfrm")
            if y is not None and y.find(A + "off") is not None:
                return y
    return x if x is not None and x.find(A + "off") is not None else None


def place(x) -> tuple:
    """x, y, w, h in EMU, degrees, flipped across, flipped down."""
    if x is None:
        return 0, 0, 0, 0, 0.0, False, False
    o, e = x.find(A + "off"), x.find(A + "ext")
    return int(float(o.get("x"))), int(float(o.get("y"))), int(float(e.get("cx"))), int(float(e.get("cy"))), int(x.get("rot") or 0) / 60000, x.get("flipH") in ("1", "true"), x.get("flipV") in ("1", "true")


def child_frame(x) -> tuple:
    """Where the inside of a group is counted from, and how much it is stretched."""
    o, e = x.find(A + "off"), x.find(A + "ext")
    co, ce = x.find(A + "chOff"), x.find(A + "chExt")
    if co is None or ce is None:
        return int(o.get("x")), int(o.get("y")), 1.0, 1.0
    cw, ch = int(ce.get("cx")), int(ce.get("cy"))
    return int(co.get("x")), int(co.get("y")), int(e.get("cx")) / cw if cw else 1.0, int(e.get("cy")) / ch if ch else 1.0


# ------------------------------------------------------------------ paint

FILLS = ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")


def fill_el(pr):
    return next((c for c in pr if isinstance(c.tag, str) and c.tag.rsplit("}", 1)[-1] in FILLS), None) if pr is not None else None


class Paint:
    """A fill: none, a colour, a run of colours, or a picture."""

    def __init__(self, sheet: Sheet, part: str, el, ph=None, group=None):
        self.kind, self.c, self.stops = "none", None, []
        th, self.sheet = sheet.theme, sheet
        t = el.tag.rsplit("}", 1)[-1] if el is not None else "noFill"
        if t == "solidFill":
            self.c = th.color(el, ph)
            self.kind = "solid" if self.c else "none"
        elif t == "gradFill":
            self.stops = sorted((int(g.get("pos") or 0) / 100000, th.color(g, ph) or (0, 0, 0, 1)) for g in el.iterfind(f"{A}gsLst/{A}gs"))
            self.kind = "grad" if self.stops else "none"
            lin, path = el.find(A + "lin"), el.find(A + "path")
            self.ang = int(lin.get("ang") or 0) / 60000 if lin is not None else 0
            self.radial, self.boxy = path is not None, path is not None and path.get("path") in ("rect", "shape")
            box = path.find(A + "fillToRect") if path is not None else None
            self.mid = ((int(box.get("l", 0)) + 100000 - int(box.get("r", 0))) / 200000, (int(box.get("t", 0)) + 100000 - int(box.get("b", 0))) / 200000) if box is not None else (.5, .5)
            self.core = tuple(min(1, max(0, int(box.get(k, 0)) / 100000)) for k in "ltrb") if box is not None else (.5, .5, .5, .5)
            self.c = self.stops[len(self.stops) // 2][1] if self.stops else None
        elif t == "pattFill":
            a, b = (th.color(el.find(A + q), ph) or d for q, d in (("fgClr", (0, 0, 0, 1)), ("bgClr", (255, 255, 255, 1))))
            m = re.match(r"pct(\d+)", el.get("prst") or "")
            k = int(m[1]) / 100 if m else .3
            self.c, self.kind = (*(round(x * k + y * (1 - k)) for x, y in zip(a[:3], b[:3], strict=True)), 1.0), "solid"
        elif t == "blipFill":
            self.el, self.part, self.kind = el, part, "pic"
        elif t == "grpFill" and group is not None:
            self.__dict__.update(group.__dict__)

    def svg(self, w: float, h: float) -> tuple[str, str]:
        """(attributes, definitions)."""
        if self.kind == "solid":
            return f'fill="{css((*self.c[:3], 1))}"' + (f' fill-opacity="{self.c[3]:.3g}"' if self.c[3] < .999 else ""), ""
        if self.kind == "grad":
            i = self.sheet.uid()
            stops = "".join(f'<stop offset="{p:.4g}" stop-color="{css((*c[:3], 1))}"' + (f' stop-opacity="{c[3]:.3g}"' if c[3] < .999 else "") + "/>" for p, c in self.stops)
            if self.radial and self.boxy and w and h:        # from the edge of the sheet to the box in the middle, side by side
                le, t, r, b = self.core[0] * w, self.core[1] * h, w - self.core[2] * w, h - self.core[3] * h
                defs, inside = "", f'<rect width="{f(w)}" height="{f(h)}" fill="{css(self.stops[0][1])}"/>'
                for k, (x1, y1, x2, y2, pts) in enumerate((((le + r) / 2, t, (le + r) / 2, 0, ((0, 0), (w, 0), (r, t), (le, t))), ((le + r) / 2, b, (le + r) / 2, h, ((0, h), (w, h), (r, b), (le, b))),
                                                           (le, 0, 0, 0, ((0, 0), (le, t), (le, b), (0, h))), (r, 0, w, 0, ((w, 0), (r, t), (r, b), (w, h))))):
                    if abs(x2 - x1) + abs(y2 - y1) > .01:
                        defs += f'<linearGradient id="{i}_{k}" gradientUnits="userSpaceOnUse" x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}">{stops}</linearGradient>'
                        inside += f'<path d="{G.poly(*pts)}" fill="url(#{i}_{k})"/>'
                return f'fill="url(#{i})"', f'{defs}<pattern id="{i}" patternUnits="userSpaceOnUse" width="{f(w)}" height="{f(h)}">{inside}</pattern>'
            if self.radial:
                x, y = self.mid[0] * w, self.mid[1] * h
                r = math.hypot(max(x, w - x), max(y, h - y)) or 1
                return f'fill="url(#{i})"', f'<radialGradient id="{i}" gradientUnits="userSpaceOnUse" cx="{f(x)}" cy="{f(y)}" r="{f(r)}">{stops}</radialGradient>'
            a = math.radians(self.ang)
            half = (abs(w * math.cos(a)) + abs(h * math.sin(a))) / 2
            dx, dy = math.cos(a) * half, math.sin(a) * half
            return f'fill="url(#{i})"', f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="{f(w / 2 - dx)}" y1="{f(h / 2 - dy)}" x2="{f(w / 2 + dx)}" y2="{f(h / 2 + dy)}">{stops}</linearGradient>'
        return 'fill="none"', ""

    def css(self) -> str:
        if self.kind == "solid":
            return css(self.c)
        if self.kind == "grad":
            s = ",".join(f"{css(c)} {p * 100:.4g}%" for p, c in self.stops)
            return f"radial-gradient({s})" if self.radial else f"linear-gradient({self.ang + 90:.4g}deg,{s})"
        return "transparent"

    def img(self) -> str:
        """A picture that fills its box."""
        if self.kind != "pic":
            return ""
        return picture(self.sheet, self.part, self.el)


def media(sheet: Sheet, part: str, rid: str | None) -> str | None:
    t = sheet.pack.rels(part).get(rid or "")
    if not t or t[2] or not sheet.pack.has(t[1]):
        return None
    return f"{MEDIA}?n={quote(t[1])}&amp;v={sheet.pack.crc(t[1]):08x}"


def picture(sheet: Sheet, part: str, el, alt: str = "") -> str:
    """The <img> of a blipFill, cut the way the file says."""
    blip = el.find(A + "blip")
    if blip is None:
        return ""
    sv = next((e for e in blip.iter() if isinstance(e.tag, str) and e.tag.endswith("}svgBlip")), None)
    src = (media(sheet, part, sv.get(R + "embed")) if sv is not None else None) or media(sheet, part, blip.get(R + "embed"))
    if not src:
        return '<div class="nop"></div>'
    s = el.find(A + "srcRect")
    le, t, r, b = ((int(float(s.get(k) or 0)) / 100000 if s is not None else 0) for k in "ltrb")
    box = el.find(f"{A}stretch/{A}fillRect")
    if box is not None and box.attrib and not (le or t or r or b):
        x0, y0, x1, y1 = (int(float(box.get(k) or 0)) / 100000 for k in "ltrb")
        kw, kh = 1 - x0 - x1, 1 - y0 - y1                   # the picture stands inside the box, or hangs over it
        le, t = -x0 / kw if kw else 0, -y0 / kh if kh else 0
    else:
        kw, kh = 1 / max(.01, 1 - le - r), 1 / max(.01, 1 - t - b)
    am = blip.find(A + "alphaModFix")
    gray = blip.find(A + "grayscl") is not None
    st = f"left:{f(-le * kw * 100)}%;top:{f(-t * kh * 100)}%;width:{f(kw * 100)}%;height:{f(kh * 100)}%" + (f";opacity:{int(am.get('amt') or 100000) / 100000:.3g}" if am is not None else "") + (";filter:grayscale(1)" if gray else "")
    return f'<img src="{src}" alt="{esc(alt)}" draggable="false" style="{st}">'


class Line:
    def __init__(self, sheet: Sheet, spPr, style, own=None):
        th = sheet.theme
        self.c, self.w, self.dash, self.head, self.tail, self.cap = None, .75 * 96 / 72, None, None, None, None
        ref = style.find(A + "lnRef") if style is not None else None
        layers = []
        if ref is not None and int(ref.get("idx") or 0) > 0 and th.fmt is not None:
            ls = th.fmt.find(A + "lnStyleLst")
            if ls is not None and len(ls):
                layers.append((ls[min(len(ls), int(ref.get("idx"))) - 1], th.color(ref)))
        ln = own if own is not None else spPr.find(A + "ln") if spPr is not None else None
        if ln is not None:
            layers.append((ln, layers[0][1] if layers else None))
        for e, ph in layers:
            if e.get("w"):
                self.w = int(e.get("w")) / PX
            self.cap = e.get("cap") or self.cap
            p = fill_el(e)
            if p is not None:
                self.c = Paint(sheet, sheet.part, p, ph).c
            if (d := e.find(A + "prstDash")) is not None:
                self.dash = DASH.get(d.get("val"))
                self.dash_name = d.get("val")
            for k, t in (("head", "headEnd"), ("tail", "tailEnd")):
                if (q := e.find(A + t)) is not None:
                    setattr(self, k, (q.get("type"), q.get("w", "med"), q.get("len", "med")) if q.get("type") not in (None, "none") else None)

    def svg(self, sheet: Sheet) -> tuple[str, str]:
        if not self.c:
            return 'stroke="none"', ""
        w = max(.35, self.w)
        out = f'stroke="{css((*self.c[:3], 1))}" stroke-width="{f(w)}"' + (f' stroke-opacity="{self.c[3]:.3g}"' if self.c[3] < .999 else "")
        if self.dash:
            out += f' stroke-dasharray="{" ".join(f(max(1, w) * k) for k in self.dash)}"'
        if self.cap in ("rnd", "sq"):
            out += f' stroke-linecap="{"round" if self.cap == "rnd" else "square"}"'
        defs = ""
        for k, end in (("start", self.head), ("end", self.tail)):
            if end:
                i, m = sheet.uid(), {"sm": 2, "med": 3, "lg": 5}
                mw, ml = m.get(end[1], 3) * max(w, 2) / w, m.get(end[2], 3) * max(w, 2) / w
                d = {"oval": "M0 5A5 5 0 1 1 10 5A5 5 0 1 1 0 5Z", "diamond": "M0 5L5 0L10 5L5 10Z", "stealth": "M0 0L10 5L0 10L3 5Z", "arrow": "M1 1L9 5L1 9"}.get(end[0], "M0 0L10 5L0 10Z")
                how = f'fill="none" stroke="{css(self.c)}" stroke-width="1.6"' if end[0] == "arrow" else f'fill="{css(self.c)}"'
                x = 5 if end[0] in ("oval", "diamond") else 9
                defs += f'<marker id="{i}" viewBox="0 0 10 10" refX="{x}" refY="5" markerWidth="{f(ml)}" markerHeight="{f(mw)}" orient="auto-start-reverse" preserveAspectRatio="none"><path d="{d}" {how}/></marker>'
                out += f' marker-{k}="url(#{i})"'
        return out, defs


# ------------------------------------------------------------------ text

def _ppr(el, d: dict, th: Theme, ph=None) -> None:
    for k in ("marL", "indent", "defTabSz"):
        if el.get(k) is not None:
            d[k] = int(el.get(k)) / PX
    if el.get("algn"):
        d["algn"] = el.get("algn")
    for c in el:
        t = c.tag.rsplit("}", 1)[-1] if isinstance(c.tag, str) else ""
        if t in ("lnSpc", "spcBef", "spcAft") and len(c):
            d[t] = (c[0].tag.rsplit("}", 1)[-1], int(float(str(c[0].get("val") or 0).rstrip("%"))) / 100000 if c[0].tag.endswith("spcPct") else int(c[0].get("val") or 0) / 75)
        elif t in ("buNone", "buChar", "buAutoNum", "buBlip"):
            d["bu"] = None if t == "buNone" else c.get("char") if t == "buChar" else ("auto", c.get("type") or "arabicPeriod", int(c.get("startAt") or 1)) if t == "buAutoNum" else "•"
        elif t == "buClr":
            d["buc"] = th.color(c, ph)
        elif t == "buClrTx":
            d["buc"] = None
        elif t in ("buSzPct", "buSzPts"):
            d["bus"] = (t, int(str(c.get("val") or 100000).rstrip("%")))
        elif t == "buFont":
            d["buf"] = c.get("typeface")
        elif t == "tabLst":
            d["tabs"] = [(int(q.get("pos") or 0) / PX, q.get("algn") or "l") for q in c]
        elif t == "defRPr":
            _rpr(c, d["r"], th, ph)


def _rpr(el, d: dict, th: Theme, ph=None) -> None:
    for k in ("sz", "spc", "baseline"):
        if el.get(k) is not None:
            d[k] = int(float(el.get(k).rstrip("%")))
    for k in ("b", "i"):
        if el.get(k) is not None:
            d[k] = el.get(k) in ("1", "true", "on")
    for k in ("u", "strike", "cap"):
        if el.get(k) is not None:
            d[k] = None if el.get(k) in ("none", "noStrike") else el.get(k)
    for c in el:
        t = c.tag.rsplit("}", 1)[-1] if isinstance(c.tag, str) else ""
        if t == "solidFill":
            d["c"] = th.color(c, ph) or d.get("c")
            d.pop("g", None)
        elif t == "gradFill":
            s = [th.color(g, ph) for g in c.iterfind(f"{A}gsLst/{A}gs")]
            if s and all(s):
                d["c"], d["g"] = s[0], c
        elif t == "noFill":
            d["c"] = (0, 0, 0, 0)
        elif t == "highlight":
            d["hi"] = th.color(c, ph)
        elif t in ("latin", "ea"):
            if c.get("typeface") is not None:
                d[t] = c.get("typeface")
        elif t == "hlinkClick" and (c.get(R + "id") or c.get("action")):
            d["link"] = True


class Text:
    """How the words of one body look, level by level."""

    def __init__(self, sheet: Sheet, far: list, near: list = (), style=None, base: dict | None = None, scale: float = 1.0):
        """far: styles of file and master; near: lists of the placeholder and the box. Between them stands the drawing style, or the table style (base)."""
        self.sheet, self.th, self.far, self.near, self.levels = sheet, sheet.theme, far, near, {}
        self.scale, self.base = scale, base or {}
        self.ref = style.find(A + "fontRef") if style is not None else None

    def level(self, i: int) -> dict:
        if i not in self.levels:
            d = {"r": {"sz": 1800, "latin": "+mn-lt", "ea": "+mn-ea", "c": (*(int(self.th.scheme("tx1")[q:q + 2], 16) for q in (0, 2, 4)), 1.0)}, "algn": "l"}
            for u in [*(q for q in self.far if q is not None), "style", *(q for q in self.near if q is not None)]:
                if isinstance(u, str):
                    self._over(d)
                    continue
                for t in (A + "defPPr", TAGS[min(8, i)]):
                    if (e := u.find(t)) is not None:
                        _ppr(e, d, self.th)
            self.levels[i] = d
        return self.levels[i]

    def _over(self, d: dict) -> None:
        if self.ref is not None:
            c = self.th.color(self.ref)
            if c:
                d["r"]["c"] = c
            if self.ref.get("idx") in ("major", "minor"):
                d["r"]["latin"], d["r"]["ea"] = ("+mj-lt", "+mj-ea") if self.ref.get("idx") == "major" else ("+mn-lt", "+mn-ea")
        d["r"].update(self.base)

    def para(self, p) -> dict:
        pp = p.find(A + "pPr")
        d = self.level(int(pp.get("lvl") or 0) if pp is not None else 0)
        d = {**d, "r": dict(d["r"])}
        if pp is not None:
            e = {**d, "r": {}}                              # PowerPoint takes no letters from here
            _ppr(pp, e, self.th)
            d = {**e, "r": d["r"]}
        return d

    def run(self, d: dict, rpr) -> tuple[str, float, str, tuple]:
        """(css, size in px, font stack, height of a line of Latin and of Chinese letters)."""
        r = dict(d["r"])
        if rpr is not None:
            _rpr(rpr, r, self.th)
        px = r["sz"] / 75 * self.scale
        c = r.get("c") or (0, 0, 0, 1)
        if r.get("link"):
            c = (*(int(self.th.scheme("hlink")[q:q + 2], 16) for q in (0, 2, 4)), 1.0)
        lt, ea = self.th.font(r.get("latin")), self.th.font(r.get("ea"))
        fam = stack(lt, ea)
        a, b = (TALL.get(SAME_FONT.get(x.strip().lower(), x.strip())) for x in (lt, ea or lt))
        s = f"font-size:{f(px)}px;color:{css(c)};font-family:{fam}"
        s += (";font-weight:700" if r.get("b") else "") + (";font-style:italic" if r.get("i") else "")
        deco = " ".join(x for x in ("underline" if r.get("u") or r.get("link") else "", "line-through" if r.get("strike") else "") if x)
        s += f";text-decoration:{deco}" if deco else ""
        if r.get("spc"):
            s += f";letter-spacing:{f(r['spc'] / 75)}px"
        if r.get("cap") == "all":
            s += ";text-transform:uppercase"
        elif r.get("cap") == "small":
            s += ";font-variant:small-caps"
        if r.get("hi"):
            s += f";background-color:{css(r['hi'])}"
        if r.get("baseline"):
            s += f";vertical-align:{r['baseline'] / 1000 * 1.0:.3g}%;font-size:{f(px * .66)}px"
        if r.get("g") is not None:
            s += f";background-image:{Paint(self.sheet, self.sheet.part, r['g']).css()};-webkit-background-clip:text;-webkit-text-fill-color:transparent"
        return s, px, fam, (a, max(a or 0, b) if b else None)


NUMS = {"arabicPeriod": "{}.", "arabicParenR": "{})", "arabicParenBoth": "({})", "arabicPlain": "{}", "circleNumDbPlain": "circle", "circleNumWdBlackPlain": "circle", "circleNumWdWhitePlain": "circle", "alphaLcPeriod": "a.", "alphaLcParenR": "a)", "alphaUcPeriod": "A.", "alphaUcParenR": "A)",
        "romanLcPeriod": "i.", "romanUcPeriod": "I.", "ea1ChsPeriod": "zh、", "ea1JpnChsDbPeriod": "zh、", "ea1ChsPlain": "zh"}


def number(kind: str, k: int) -> str:
    how = NUMS.get(kind, "{}.")
    if how == "circle":
        return chr(0x2460 + k - 1) if k <= 20 else str(k)
    if how[:2] == "zh":
        d = "零一二三四五六七八九十"
        return (d[k] if k <= 10 else ("" if k < 20 else d[k // 10]) + "十" + (d[k % 10] if k % 10 else "")) + how[2:]
    if how[0] in "aA":
        return chr((97 if how[0] == "a" else 65) + (k - 1) % 26) * ((k - 1) // 26 + 1) + how[1:]
    if how[0] in "iI":
        out, m = "", k
        for v, s in ((50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
            while m >= v:
                out, m = out + s, m - v
        return (out.lower() if how[0] == "i" else out) + how[1:]
    return how.format(k)


CJK = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]")


def words(p) -> str:
    return "".join(t.text or "" for t in p.iter(A + "t"))


def paragraphs(t: Text, body, page: int | None, less: float = 0.0) -> str:
    """The <div class=p> of every paragraph; data-p and data-r say which paragraph and run of the file it is."""
    out, counts = [], {}
    for i, p in enumerate(body.findall(A + "p")):
        d, kids = t.para(p), [c for c in p if isinstance(c.tag, str) and c.tag not in (A + "pPr", A + "endParaRPr")]
        lvl = int(p.find(A + "pPr").get("lvl") or 0) if p.find(A + "pPr") is not None else 0
        spans, first = [], None
        for k, c in enumerate(kids):
            if c.tag == A + "br":
                spans.append(f'<br data-r="{k}">')
                continue
            txt = "".join(q.text or "" for q in c.iter(A + "t")) if c.tag in (A + "r", A + "fld") else ""
            s, px, fam, tall = t.run(d, c.find(A + "rPr"))
            if first is None or (not first[3] and txt.strip()):
                first = (s, px, fam, bool(txt.strip()), c.find(A + "rPr"), tall)
            if c.tag == A + "fld":
                kind = c.get("type") or ""
                txt = str(page) if kind == "slidenum" and page else txt
                spans.append(f'<span data-r="{k}" data-fld="{esc(kind)}" style="{s}">{esc(txt)}</span>')
            elif c.tag == A + "r":
                spans.append(f'<span data-r="{k}" style="{s}">' + esc(txt).replace("\t", '<span class="tab">\t</span>').replace("\v", "<br>") + "</span>")
            else:
                spans.append(f'<span data-r="{k}" data-keep contenteditable="false" style="{s}">[formula]</span>')
        end = p.find(A + "endParaRPr")
        if first is None or not any(c.tag != A + "br" for c in kids):
            s, px, fam, tall = t.run(d, end if end is not None else kids[-1].find(A + "rPr") if kids else None)
            first = (s, px, fam, False, None, tall)
            spans.append(f'<span data-end style="{s}"><br></span>')
        elif kids[-1].tag == A + "br":
            spans.append("<br>")
        _, px0, fam, _, rp0, tall = first
        txt = words(p)
        zh = bool(CJK.search(txt))
        fid, known = f"{zlib.crc32(fam.encode()):08x}{'c' if zh else 'l'}", tall[zh]
        st = [f"font-size:{f(px0)}px", f"font-family:{fam}"]
        kind, v = d.get("lnSpc", ("spcPct", 1.0))
        if kind == "spcPts":
            st.append(f"line-height:{f(v * t.scale if t.scale < 1 else v)}px")
        elif known:
            st.append(f"line-height:{known * (v - less):.4g}")
        elif abs(v - less - 1) > .004:
            st.append(f"line-height:calc(var(--n{fid},1.25)*{v - less:.4g})")
        for k, side in (("spcBef", "top"), ("spcAft", "bottom")):
            if k in d and d[k][1]:
                st.append(f"margin-{side}:{f(d[k][1] * 1.2 * px0 if d[k][0] == 'spcPct' else d[k][1])}px")
        ml, ind = d.get("marL", 0), d.get("indent", 0)
        if ml:
            st.append(f"padding-left:{f(ml)}px")
        if ind:
            st.append(f"text-indent:{f(max(ind, -ml))}px")
        al = {"ctr": "center", "r": "right", "just": "justify", "dist": "justify"}.get(d.get("algn"), "left")
        st.append(f"text-align:{al}")
        bu, extra = d.get("bu"), ""
        if isinstance(bu, tuple):
            key = (lvl, bu[1])
            if txt.strip():
                counts[key] = counts.get(key, bu[2] - 1) + 1
                for q in [q for q in counts if q[0] > lvl]:
                    counts.pop(q)
            bu = number(bu[1], counts.get(key, bu[2]))
        elif not bu:
            counts = {q: v for q, v in counts.items() if q[0] < lvl}
        if bu:
            face = d.get("buf") or ""
            if "ingdings" in face or "0xf0" in hex(ord(bu[0])):
                bu = WINGDINGS.get(chr(ord(bu[0]) & 0xFF) if ord(bu[0]) >= 0xF000 else bu[0], "•")
            r = {**d["r"]}
            if rp0 is not None:
                _rpr(rp0, r, t.th)
            c = d.get("buc") or r.get("c")
            bs = d.get("bus")
            z = f"{bs[1] / 1000:.4g}%" if bs and bs[0] == "buSzPct" else f"{f(bs[1] / 75)}px" if bs else "1em"
            st.append(f"--bw:{f(max(0, -ind))}px;--bc:{css(c)};--bs:{z}")
            extra = f' data-bu="{esc(bu)}"' + ("" if txt.strip() else ' data-dry=""')
        if d.get("tabs"):
            extra += ' data-tabs="' + ",".join(f"{f(a)}{b}" for a, b in d["tabs"]) + '"'
        out.append(f'<div class="p" data-p="{i}" data-l="{lvl}" data-f="{fid}"{extra} style="{";".join(st)}">{"".join(spans)}</div>')
    return "".join(out)


def text_rect(name: str, w: float, h: float, adj: dict) -> tuple[float, float, float, float]:
    """How far the words stay inside the edge of a shape: left, top, right, bottom."""
    s, a = min(w, h), lambda d: (adj.get("adj", adj.get("adj1", d))) / 100000
    if name in ("ellipse", "flowChartConnector", "donut", "teardrop", "wedgeEllipseCallout"):
        return w * .1464, h * .1464, w * .1464, h * .1464
    if name in ("roundRect", "wedgeRoundRectCallout", "flowChartAlternateProcess", "plaque"):
        q = s * min(.5, a(16667)) * .2929
        return q, q, q, q
    if name in ("round2SameRect", "snip2SameRect"):
        q = s * a(16667) * .2929
        return q, q, q, 0
    if name in ("diamond", "flowChartDecision"):
        return w / 4, h / 4, w / 4, h / 4
    if name in ("triangle", "flowChartExtract"):
        x = w * a(50000) / 2 if name == "triangle" else w / 4
        return x, h / 2, w / 2 - x, 0
    if name == "homePlate":
        return 0, 0, min(w, s * a(50000)) / 2, 0
    if name == "chevron":
        x = min(w, s * a(50000))
        return x, 0, x, 0
    if name == "trapezoid":
        x = s * a(25000)
        q = min(1, x / w * 4 / 3) / 3 if w else 0
        return w * q * .5 + x / 3, h * q, w * q * .5 + x / 3, 0
    if name in ("parallelogram", "flowChartInputOutput", "hexagon"):
        x = s * a(25000) / 2
        return x, 0, x, 0
    if name in ("rightArrow", "leftArrow", "notchedRightArrow"):
        q = h * (1 - adj.get("adj1", 50000) / 100000) / 2
        return (0, q, s * .25, q) if name != "leftArrow" else (s * .25, q, 0, q)
    if name in ("upArrow", "downArrow"):
        q = w * (1 - adj.get("adj1", 50000) / 100000) / 2
        return (q, 0, q, s * .25) if name[0] == "d" else (q, s * .25, q, 0)
    if name == "flowChartTerminator":
        return s * .146, s * .146, s * .146, s * .146
    if name == "can":
        return 0, s * a(25000), 0, s * a(25000) / 2
    return 0, 0, 0, 0


def _body_prop(bodies: list, k: str, d=None):
    return next((b.get(k) for b in bodies if b is not None and b.get(k) is not None), d)


HINT = {"title": "title", "ctrTitle": "title", "subTitle": "sub", "pic": "pic", "tbl": "tbl", "chart": "chart"}


def text_box(sheet: Sheet, el, w: float, h: float, inset: tuple, page: int | None, part: str, parity: bool = False, flip_v: bool = False) -> str:
    body = el.find(P + "txBody")
    if body is None:
        return ""
    ups = sheet.above(el)
    others = [u.find(P + "txBody") for u in ups]
    bps = [b.find(A + "bodyPr") for b in [body, *others] if b is not None]
    near = [*[o.find(A + "lstStyle") for o in reversed(others) if o is not None], body.find(A + "lstStyle")]
    fit = next((b.find(A + t) for b in bps for t in ("normAutofit", "noAutofit", "spAutoFit") if b is not None and b.find(A + t) is not None), None)
    norm = fit is not None and fit.tag.endswith("normAutofit")
    scale = int(str(fit.get("fontScale") or 100000).rstrip("%")) / 100000 if norm else 1.0
    less = int(str(fit.get("lnSpcReduction") or 0).rstrip("%")) / 100000 if norm else 0.0
    t = Text(sheet, [sheet.default, sheet.style_of(el)], near, el.find(P + "style"), scale=max(.05, scale))
    has = any(words(p) for p in body.iter(A + "p")) or body.find(f".//{A}fld") is not None
    ins = [int(_body_prop(bps, k, d)) / PX + q for k, d, q in zip(("lIns", "tIns", "rIns", "bIns"), (91440, 45720, 91440, 45720), inset, strict=True)]
    anchor, vert, wrap = _body_prop(bps, "anchor", "t"), _body_prop(bps, "vert", "horz"), _body_prop(bps, "wrap", "square")
    rot = int(_body_prop(bps, "rot", 0)) / 60000 + (180 if flip_v else 0)
    st, tr = [], []
    if vert in ("eaVert", "wordArtVertRtl", "wordArtVert", "mongolianVert"):
        st.append("writing-mode:vertical-rl" + (";text-orientation:upright" if vert.startswith("wordArt") else ""))
    elif vert == "vert":
        st.append("writing-mode:vertical-rl;text-orientation:sideways")
    elif vert == "vert270":
        st.append("writing-mode:vertical-rl;text-orientation:sideways")
        ins = [ins[2], ins[3], ins[0], ins[1]]
        tr.append("rotate(180deg)")
    st.append("padding:" + " ".join(f(ins[k]) + "px" for k in (1, 2, 3, 0)))
    st.append("justify-content:" + {"ctr": "center", "b": "flex-end"}.get(anchor, "flex-start"))
    first = body.find(A + "p")
    if wrap == "none":
        al = t.para(first).get("algn", "l") if first is not None else "l"
        st.append("align-items:" + {"ctr": "center", "r": "flex-end"}.get(al, "flex-start"))
    elif _body_prop(bps, "anchorCtr") in ("1", "true"):
        st.append("align-items:center")
    if rot:
        tr.append(f"rotate({f(rot)}deg)")
    if parity:
        tr.append("scaleX(-1)")
    if tr:
        st.append("transform:" + " ".join(tr))
    cols = int(_body_prop(bps, "numCol", 1))
    inner = f' style="columns:{cols};column-gap:{f(int(_body_prop(bps, "spcCol", 0)) / PX)}px"' if cols > 1 else ""
    how = ("nw" if wrap == "none" else "") + (" ctr" if _body_prop(bps, "anchorCtr") in ("1", "true") else "")
    hint = ""
    if not has and sheet.role(el) and "slides/" in part and sheet.role(el) not in ("dt", "ftr", "sldNum"):
        hint = f' data-hint="{HINT.get(sheet.role(el), "body")}"'
    auto = {"normAutofit": "norm", "spAutoFit": "shape"}.get(fit.tag.rsplit("}", 1)[-1], "") if fit is not None else ""
    fs = f' data-fs="{scale:.4g}"' if scale != 1 else ""
    return f'<div class="t {how}" data-fit="{auto}"{fs}{hint} style="{";".join(st)}"><div class="tx"{inner}>{paragraphs(t, body, page, less)}</div></div>'


# ------------------------------------------------------------------ shapes

def _shadow(sheet: Sheet, spPr, style) -> str:
    fx = spPr.find(A + "effectLst") if spPr is not None else None
    ph = None
    if fx is None and style is not None and sheet.theme.fmt is not None:
        ref = style.find(A + "effectRef")
        ls = sheet.theme.fmt.find(A + "effectStyleLst")
        k = int(ref.get("idx") or 0) if ref is not None else 0
        if k and ls is not None and k <= len(ls):
            fx, ph = ls[k - 1].find(A + "effectLst"), sheet.theme.color(ref)
    s = fx.find(A + "outerShdw") if fx is not None else None
    if s is None:
        return ""
    a, d = math.radians(int(s.get("dir") or 0) / 60000), int(s.get("dist") or 0) / PX
    c = sheet.theme.color(s, ph) or (0, 0, 0, .4)
    return f"filter:drop-shadow({f(d * math.cos(a))}px {f(d * math.sin(a))}px {f(int(s.get('blurRad') or 0) / PX / 2)}px {css(c)})"


def adjusts(geo) -> dict:
    out = {}
    for g in geo.iterfind(f"{A}avLst/{A}gd") if geo is not None else []:
        q = (g.get("fmla") or "").split()
        if len(q) == 2 and q[0] == "val":
            try:
                out[g.get("name")] = float(q[1])
            except ValueError:
                pass
    return out


def shape(sheet: Sheet, part: str, key: str, el, kx: float, ky: float, ox: float, oy: float, page: int | None, group: Paint | None = None, parity: bool = False, still: bool = False) -> str:
    """ox, oy, kx, ky: from units of the file to the frame the shape stands in. still: from the layout, not to be clicked."""
    x = spot(el, sheet)
    c = nv(el)
    if c is not None and c.get("hidden") in ("1", "true") or x is None and el.tag != P + "grpSp":
        return ""
    X, Y, W, H, rot, fh, fv = place(x)
    le, t, w, h = (X - ox) * kx / PX, (Y - oy) * ky / PX, W * kx / PX, H * ky / PX
    tr = (f"rotate({f(rot)}deg)" if rot else "")
    kind = {P + "pic": "pic", P + "grpSp": "group", P + "cxnSp": "line"}.get(el.tag, "shape")
    inner, extra = "", ""
    if el.tag == P + "grpSp":
        tr += " scaleX(-1)" * fh + " scaleY(-1)" * fv
        cx, cy, sx, sy = child_frame(x) if x is not None else (0, 0, 1, 1)
        p = fill_el(el.find(P + "grpSpPr"))
        g = Paint(sheet, part, p, None, group) if p is not None else group
        if x is None:
            le = t = 0
        inner = "".join(shape(sheet, part, k, e, kx * sx, ky * sy, cx, cy, page, g, parity ^ fh ^ fv, still) for k, e in _kids(sheet, part, el))
    elif el.tag == P + "graphicFrame":
        kind, inner, extra = _frame(sheet, part, el, w, h, page)
    elif el.tag == P + "contentPart":
        kind, inner = "other", _label("ink")
    else:
        pr, style = el.find(P + "spPr"), el.find(P + "style")
        geo, cust = pr.find(A + "prstGeom") if pr is not None else None, pr.find(A + "custGeom") if pr is not None else None
        ups = sheet.above(el)
        if geo is None and cust is None:
            geo = next((u.find(f"{P}spPr/{A}prstGeom") for u in ups if u.find(f"{P}spPr/{A}prstGeom") is not None), None)
        name, adj = (geo.get("prst") if geo is not None else "rect"), adjusts(geo)
        paths = G.custom(cust, w, h, PX) if cust is not None else G.preset(name, w, h, adj)
        if name in G.LINES and cust is None:
            kind = "line"
        own = fill_el(pr)
        fel, ph = own, None
        for u in ups if own is None else []:
            fel = fill_el(u.find(P + "spPr"))
            if fel is not None:
                break
        if fel is None and style is not None and (ref := style.find(A + "fillRef")) is not None and int(ref.get("idx") or 0) and sheet.theme.fmt is not None:
            k, ph = int(ref.get("idx")), sheet.theme.color(ref)
            ls = sheet.theme.fmt.find(A + ("bgFillStyleLst" if k > 1000 else "fillStyleLst"))
            fel = ls[min(len(ls), k % 1000) - 1] if ls is not None and len(ls) else None
        paint = Paint(sheet, part, fel, ph, group)
        lnel = next((u.find(f"{P}spPr/{A}ln") for u in ([] if pr is not None and pr.find(A + "ln") is not None else ups) if u.find(f"{P}spPr/{A}ln") is not None), None)
        line = Line(sheet, pr, style, lnel)
        shade = _shadow(sheet, pr, style) if paint.kind != "none" or line.c or el.tag == P + "pic" else ""
        a1, d1 = paint.svg(w, h)
        a2, d2 = line.svg(sheet)
        flip = "transform:" + " ".join(x for x in ("scaleX(-1)" if fh else "", "scaleY(-1)" if fv else "") if x) if fh or fv else ""
        img = picture(sheet, part, el.find(P + "blipFill"), c.get("descr") or "") if el.tag == P + "pic" and el.find(P + "blipFill") is not None else paint.img()
        whole = name == "rect" and cust is None
        if img:
            clip = "" if whole else f"clip-path:path(evenodd,'{paths[0][0]}')"
            inner += f'<div class="im" style="{";".join(q for q in (clip, flip, shade if whole else "") if q)}">{img}</div>'
            if el.tag == P + "pic" and (el.find(f"{P}nvPicPr/{P}nvPr/{A}videoFile") is not None or el.find(f"{P}nvPicPr/{P}nvPr/{A}audioFile") is not None):
                inner += _label("media")
                extra += ' data-media=""'
        if line.c or not img:
            d = "".join(f'<path d="{q}" fill-rule="evenodd" ' + (a1 if filled else 'fill="none"') + f" {a2}/>" for q, filled in paths)
            hit = "" if still or paint.kind != "none" or img else f'<path class="hit" d="{paths[0][0]}"/>'
            if line.c or paint.kind != "none" or hit:
                inner += f'<svg class="g" style="{";".join(q for q in (flip, shade if not img else "") if q)}">' + (f"<defs>{d1}{d2}</defs>" if d1 or d2 else "") + (d if line.c or paint.kind in ("solid", "grad") else "") + hit + "</svg>"
        if paint.kind == "none" and not img:
            extra += ' data-open=""'
        if el.tag == P + "sp":
            inner += text_box(sheet, el, w, h, text_rect(name, w, h, adj) if cust is None else (0, 0, 0, 0), page, part, parity, fv)
        role = sheet.role(el)
        extra += f' data-ph="{esc(role)}"' if role else ""
        extra += f' data-g="{esc(name if cust is None else "custom")}"'
    k = "" if still else f' data-k="{key}"'
    n = esc((c.get("name") if c is not None else "") or "")
    st = f"left:{f(le)}px;top:{f(t)}px;width:{f(w)}px;height:{f(h)}px" + (f";transform:{tr.strip()}" if tr else "")
    box = f' data-b="{f(le)},{f(t)},{f(w)},{f(h)},{f(rot)},{int(fh)},{int(fv)}"' if not still else ""
    return f'<div class="s"{k} data-t="{kind}" data-n="{n}"{box}{extra} style="{st}">{inner}</div>'


def _kids(sheet: Sheet, part: str, group) -> list:
    if not hasattr(sheet, "names"):
        sheet.names = {}
    if part not in sheet.names:
        root = sheet.pack.xml(part).find(f"{P}cSld/{P}spTree")
        sheet.names[part] = {el: k for k, el, _ in keys(root)} if root is not None else {}
    return [(sheet.names[part].get(e, "0"), e) for c in group if (e := real(c)) is not None]


def _label(what: str) -> str:
    return f'<div class="lab" data-what="{what}"></div>'


def _frame(sheet: Sheet, part: str, el, w: float, h: float, page: int | None) -> tuple[str, str, str]:
    data = el.find(f"{A}graphic/{A}graphicData")
    uri = data.get("uri", "") if data is not None else ""
    if data is None:
        return "other", _label("other"), ""
    if uri.endswith("/table"):
        return "table", table(sheet, part, data.find(A + "tbl"), w, h, page), ""
    if uri.endswith("/2006/chart"):
        ref = data.find(C + "chart")
        t = sheet.pack.rels(part).get(ref.get(R + "id")) if ref is not None else None
        if t and sheet.pack.has(t[1]):
            got = slides_chart.svg(sheet.pack.xml(t[1]), w, h, sheet.theme)
            if got:
                return "chart", got, ' data-ok=""'
        return "chart", _label("chart"), ""
    if uri.endswith("/diagram"):
        ids = next((c for c in data if c.tag.endswith("}relIds")), None)
        dm = sheet.pack.rels(part).get(ids.get(R + "dm")) if ids is not None else None
        draw = None
        if dm and sheet.pack.has(dm[1]):
            ext = next((e.get("relId") for e in sheet.pack.xml(dm[1]).iter() if isinstance(e.tag, str) and e.tag.endswith("}dataModelExt")), None)
            draw = sheet.pack.rels(part).get(ext or "")
        if draw and sheet.pack.has(draw[1]):
            root = parse(sheet.pack.read(draw[1]).replace(DGM.encode(), P[1:-1].encode()))
            tr = root.find(P + "spTree")
            if tr is not None:
                return "smart", "".join(shape(sheet, draw[1], "", e, 1, 1, 0, 0, page, None, False, True) for e in tr if e.tag in SHAPES), ""
        return "smart", _label("smart"), ""
    pic = data.find(f".//{P}pic")
    if pic is not None and pic.find(P + "blipFill") is not None:
        return "ole", f'<div class="im">{picture(sheet, part, pic.find(P + "blipFill"))}</div>', ""
    return "other", _label("ole" if uri.endswith("/ole") else "other"), ""


# ------------------------------------------------------------------ tables

ACCENT = {"{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}": "accent1", "{21E4AEA4-8DFA-4A89-87EB-49C32662AFE0}": "accent2", "{F5AB1C69-6EDB-4FF4-983F-18BD219EF322}": "accent3", "{00A15C55-8517-42AA-B614-E9B94910E393}": "accent4",
          "{7DF18680-E054-41AD-8BC1-D1AEF772440D}": "accent5", "{93296810-A885-4BE3-A3E7-6D5BEEA58F35}": "accent6", "{073A0DAA-6AF3-43AB-8588-CEC1D06C72B9}": "dk1"}
GRID = "{5940675A-B579-460E-94D1-54222C63F5DA}"


def _table_style(sheet: Sheet, sid: str | None) -> dict:
    th = sheet.theme
    name = sheet.pack.to(sheet.main, "tableStyles")
    root = sheet.pack.xml(name) if name else None
    el = next((s for s in root if s.get("styleId") == sid), None) if root is not None and sid else None
    rgb = lambda n, tint=1.0: (*(round(255 * _gamma(_lin(int(th.scheme(n)[i:i + 2], 16) / 255) * tint + 1 - tint)) for i in (0, 2, 4)), 1.0)      # noqa: E731
    if el is None:
        if sid in ACCENT:
            a, white, dk = ACCENT[sid], rgb("lt1"), rgb("dk1")
            edge = {k: (1.33, white, None) for k in ("left", "right", "top", "bottom", "insideH", "insideV")}
            head = {"fill": rgb(a), "b": True, "c": white}
            return {"wholeTbl": {"fill": rgb(a, .2), "c": dk, "bd": edge}, "band1H": {"fill": rgb(a, .4)}, "band1V": {"fill": rgb(a, .4)}, "firstRow": {**head, "bd": {"bottom": (4, white, None)}},
                    "lastRow": {**head, "bd": {"top": (4, white, None)}}, "firstCol": head, "lastCol": head}
        if sid == GRID:
            return {"wholeTbl": {"bd": {k: (1.33, rgb("tx1"), None) for k in ("left", "right", "top", "bottom", "insideH", "insideV")}}}
        return {}
    out = {}
    for p in el:
        d, tx, tc = {}, p.find(A + "tcTxStyle"), p.find(A + "tcStyle")
        if tx is not None:
            d["b"] = tx.get("b") == "on"
            d["c"] = th.color(tx)
        if tc is not None:
            fe = tc.find(A + "fill")
            if fe is not None and len(fe):
                q = Paint(sheet, name, fe[0])
                d["fill"] = q.c if q.kind != "none" else None
            elif (r := tc.find(A + "fillRef")) is not None:
                d["fill"] = th.color(r)
            bd = {}
            for s in tc.find(A + "tcBdr") if tc.find(A + "tcBdr") is not None else []:
                if len(s):
                    ln = Line(sheet, None, None, s[0]) if s[0].tag == A + "ln" else None
                    if s[0].tag == A + "lnRef":
                        c = th.color(s[0])
                        bd[s.tag.rsplit("}", 1)[-1]] = (1.0, c, None) if c else None
                    else:
                        bd[s.tag.rsplit("}", 1)[-1]] = (ln.w, ln.c, ln.dash) if ln and ln.c else None
            d["bd"] = bd
        out[p.tag.rsplit("}", 1)[-1]] = d
    return out


def table(sheet: Sheet, part: str, tbl, w: float, h: float, page: int | None) -> str:
    if tbl is None:
        return _label("table")
    pr = tbl.find(A + "tblPr")
    on = lambda k: pr is not None and pr.get(k) in ("1", "true")      # noqa: E731
    sid = pr.find(A + "tableStyleId") if pr is not None else None
    st = _table_style(sheet, (sid.text or "").strip() if sid is not None else None)
    cols = [int(g.get("w") or 0) / PX for g in tbl.iterfind(f"{A}tblGrid/{A}gridCol")]
    trs = tbl.findall(A + "tr")
    out = [f'<table class="tbl" style="width:{f(sum(cols))}px"><colgroup>' + "".join(f'<col style="width:{f(c)}px">' for c in cols) + "</colgroup><tbody>"]
    R_, K = len(trs), len(cols)
    for i, tr in enumerate(trs):
        out.append(f'<tr style="height:{f(int(tr.get("h") or 0) / PX)}px">')
        for j, tc in enumerate(tr.findall(A + "tc")):
            if tc.get("hMerge") in ("1", "true") or tc.get("vMerge") in ("1", "true"):
                continue
            rs, cs = int(tc.get("rowSpan") or 1), int(tc.get("gridSpan") or 1)
            layers = [st.get("wholeTbl", {})]
            r0, c0 = i - on("firstRow"), j - on("firstCol")
            if on("bandCol") and c0 >= 0:
                layers.append(st.get("band1V" if c0 % 2 == 0 else "band2V", {}))
            if on("bandRow") and r0 >= 0:
                layers.append(st.get("band1H" if r0 % 2 == 0 else "band2H", {}))
            layers += [st.get(k, {}) for k, yes in (("firstCol", on("firstCol") and j == 0), ("lastCol", on("lastCol") and j == K - 1), ("firstRow", on("firstRow") and i == 0), ("lastRow", on("lastRow") and i == R_ - 1)) if yes]
            look = {}
            for y in layers:
                look |= {k: v for k, v in y.items() if k in ("b", "c") and v}
                if "fill" in y:
                    look["fill"] = y["fill"]
            edge = {}
            for side, inner, outer in (("top", "insideH", i == 0), ("bottom", "insideH", i + rs >= R_), ("left", "insideV", j == 0), ("right", "insideV", j + cs >= K)):
                for y in layers:
                    bd = y.get("bd") or {}
                    k = side if outer or y is not layers[0] else inner
                    if k in bd:
                        edge[side] = bd[k]
            p = tc.find(A + "tcPr")
            css_ = []
            fe = fill_el(p)
            if fe is not None:
                q = Paint(sheet, part, fe)
                css_.append(f"background:{q.css()}")
            elif look.get("fill"):
                css_.append(f"background:{css(look['fill'])}")
            for side, t in (("left", "lnL"), ("right", "lnR"), ("top", "lnT"), ("bottom", "lnB")):
                e = p.find(A + t) if p is not None else None
                if e is not None:
                    ln = Line(sheet, None, None, e)
                    if fill_el(e) is not None or e.get("w"):
                        edge[side] = (ln.w, ln.c, ln.dash) if ln.c and ln.w else None
                if edge.get(side):
                    bw, bc, dash = edge[side]
                    css_.append(f"border-{side}:{f(max(.5, bw))}px {'dashed' if dash else 'solid'} {css(bc)}")
            mar = [int(p.get(k) if p is not None and p.get(k) is not None else d) / PX for k, d in (("marT", 45720), ("marR", 91440), ("marB", 45720), ("marL", 91440))]
            css_.append("padding:" + " ".join(f(m) + "px" for m in mar))
            css_.append("vertical-align:" + {"ctr": "middle", "b": "bottom"}.get(p.get("anchor") if p is not None else "", "top"))
            body = tc.find(A + "txBody")
            t = Text(sheet, [sheet.default], [body.find(A + "lstStyle")] if body is not None else [], base={k: v for k, v in (("b", look.get("b")), ("c", look.get("c"))) if v})
            v = p.get("vert") if p is not None else None
            way = f' style="writing-mode:vertical-rl;margin:auto{";transform:rotate(180deg)" if v == "vert270" else ""}{";text-orientation:sideways" if v != "eaVert" else ""}"' if v and v != "horz" else ""
            out.append(f'<td data-r="{i}" data-c="{j}"' + (f' rowspan="{rs}"' if rs > 1 else "") + (f' colspan="{cs}"' if cs > 1 else "") + f' style="{";".join(css_)}"><div class="tx"{way}>{paragraphs(t, body, page) if body is not None else ""}</div></td>')
        out.append("</tr>")
    return "".join(out) + "</tbody></table>"


# ------------------------------------------------------------------ the slide

def ground(sheet: Sheet, parts: list[str]) -> str:
    """The background: the slide's own, else the layout's, else the master's."""
    for part in parts:
        bg = sheet.pack.xml(part).find(f"{P}cSld/{P}bg")
        if bg is None:
            continue
        pr, ref = bg.find(P + "bgPr"), bg.find(P + "bgRef")
        el, ph = fill_el(pr), None
        if ref is not None and sheet.theme.fmt is not None:
            k, ph = int(ref.get("idx") or 0), sheet.theme.color(ref)
            ls = sheet.theme.fmt.find(A + ("bgFillStyleLst" if k > 1000 else "fillStyleLst"))
            el = ls[min(len(ls), max(1, k % 1000)) - 1] if ls is not None and len(ls) and k else None
        p = Paint(sheet, part, el, ph)
        if p.kind == "pic":
            return f'<div class="bg"><div class="im">{p.img()}</div></div>'
        if p.kind != "none":
            return f'<div class="bg" style="background:{p.css()}"></div>'
        return '<div class="bg"></div>'
    return '<div class="bg"></div>'


def slide(pack: Pack, part: str, main: str, page: int | None) -> str:
    """Everything inside the sheet, from back to front."""
    sh = Sheet(pack, part, main)
    out = [ground(sh, [q for q in (part, sh.layout, sh.master) if q])]
    if sh.root.get("showMasterSp") not in ("0", "false"):
        lay = pack.xml(sh.layout) if sh.layout and sh.layout != part else None
        behind = ([sh.master] if sh.master and (lay is None or lay.get("showMasterSp") not in ("0", "false")) else []) + ([sh.layout] if lay is not None else [])
        for q in behind:
            tr = tree(pack, q)
            for k, e, c in keys(tr):
                if c.getparent() is tr and e.find(f".//{P}nvPr/{P}ph") is None:
                    out.append(shape(sh, q, k, e, 1, 1, 0, 0, page, still=True))
    tr = tree(pack, part)
    out += [shape(sh, part, k, e, 1, 1, 0, 0, page) for k, e, c in keys(tr) if c.getparent() is tr]
    return "".join(out)
