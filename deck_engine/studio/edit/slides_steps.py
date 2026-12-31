"""Changes of a .pptx by hand, one: places, layers, words, colours, tables. A step names shapes by their key; only the parts it is about are written.

Places come as the page draws them: units of 1/96 inch inside the frame the shape stands in (the slide, or its group), so a shape in a
stretched and turned group lands where the mouse was. Colours are "#RRGGBB" or a name of the theme ("accent1", "accent1+40" lighter,
"accent1-25" darker). Every step answers with one line for the history, Chinese | English."""
from __future__ import annotations

import copy
import math
import re
import secrets

from lxml import etree

from . import EditError, slides_draw as D
from .slides_draw import PX, child_frame, fill_el, keys, nv, place, real, spot, tree
from .slides_zip import A, C, P, Pack, parse

NS = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
SMALL = 8.0                                                 # points: nothing is made smaller than this to fit
RPR = ("ln", "noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill", "effectLst", "effectDag", "highlight", "uLnTx", "uLn", "uFillTx", "uFill", "latin", "ea", "cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst")
PPR = ("lnSpc", "spcBef", "spcAft", "buClrTx", "buClr", "buSzTx", "buSzPct", "buSzPts", "buFontTx", "buFont", "buNone", "buAutoNum", "buChar", "buBlip", "tabLst", "defRPr", "extLst")
SPPR = ("xfrm", "custGeom", "prstGeom", "noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill", "ln", "effectLst", "effectDag", "scene3d", "sp3d", "extLst")
LN = ("noFill", "solidFill", "gradFill", "pattFill", "prstDash", "custDash", "round", "bevel", "miter", "headEnd", "tailEnd", "extLst")
TCPR = ("lnL", "lnR", "lnT", "lnB", "lnTlToBr", "lnBlToTr", "cell3D", "noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill", "headers", "extLst")
STEPS: dict[str, object] = {}


def step(f):
    STEPS[f.__name__.rstrip("_")] = f
    return f


def frag(s: str):
    """A piece of a slide from its text."""
    return parse(re.sub(r"^<([\w:]+)", rf"<\1 {NS}", s, count=1).encode("utf-8"))


def el(tag: str, **a):
    e = etree.Element(A + tag, nsmap={"a": A[1:-1]})
    for k, v in a.items():
        e.set(k, str(v))
    return e


def name_of(e) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def put(parent, child, names: tuple, clear: tuple = ()) -> None:
    """child at its place in a parent whose order is fixed; what it replaces goes."""
    for c in list(parent):
        if isinstance(c.tag, str) and (c.tag == child.tag or name_of(c) in clear):
            parent.remove(c)
    k = names.index(name_of(child))
    for i, c in enumerate(parent):
        if (q := name_of(c)) in names and names.index(q) > k:
            parent.insert(i, child)
            return
    parent.append(child)


def clr(v: str):
    """The element of a colour."""
    if m := re.fullmatch(r"#?([0-9a-fA-F]{6})", str(v or "")):
        return el("srgbClr", val=m[1].upper())
    m = re.fullmatch(r"(accent[1-6]|dk1|lt1|dk2|lt2|tx1|tx2|bg1|bg2|hlink|folHlink)([+-]\d{1,2})?", str(v or ""))
    if not m:
        raise EditError("不认识这个颜色 | This colour is not known")
    e, k = el("schemeClr", val={"dk1": "tx1", "lt1": "bg1", "dk2": "tx2", "lt2": "bg2"}.get(m[1], m[1])), int(m[2] or 0)
    if k > 0:
        e.append(el("lumMod", val=(100 - k) * 1000))
        e.append(el("lumOff", val=k * 1000))
    elif k < 0:
        e.append(el("lumMod", val=(100 + k) * 1000))
    return e


def solid(v: str, alpha: float | None = None):
    f, c = el("solidFill"), clr(v)
    if alpha is not None and alpha < 100:
        c.append(el("alpha", val=int(max(0, alpha) * 1000)))
    f.append(c)
    return f


def num(v, lo=-1e6, hi=1e6) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        x = math.nan
    if not math.isfinite(x):
        raise EditError("这个数不对 | This number is not right")
    return min(hi, max(lo, x))


CTRL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\u200b" + D.MARK + D.MEDIA + "]")


def clean(t) -> str:
    """Words as XML takes them: no control letters, no half letters."""
    t = CTRL.sub("", ("" if t is None else str(t)).replace("\r", "").replace("\u00a0", " "))
    return t.encode("utf-16", "surrogatepass").decode("utf-16", "ignore")


class Deck:
    """The file while a step changes it."""

    def __init__(self, pack: Pack):
        self.p = pack
        self.main, self.slides = D.order(pack)
        self.w, self.h = D.size(pack, self.main)

    def slide(self, i) -> dict:
        s = next((s for s in self.slides if str(s["id"]) == str(i)), None)
        if not s:
            raise EditError("这一页不在了 | This slide is no longer there")
        return s

    def no(self, i) -> int:
        q = self.slide(i)
        return next(n for n, s in enumerate(self.slides, 1) if s is q)

    def tree(self, i):
        return tree(self.p, self.slide(i)["part"], True)

    def sheet(self, i) -> D.Sheet:
        return D.Sheet(self.p, self.slide(i)["part"], self.main)

    def get(self, i, ks) -> list[tuple[str, object, object]]:
        """[(key, shape, what stands in the tree)] in drawing order. All have to be there."""
        ks = {str(k) for k in (ks if isinstance(ks, list) else [ks])}
        got = [q for q in keys(self.tree(i)) if q[0] in ks]
        if not ks or len(got) != len(ks):
            raise EditError("选中的东西不在了，刷新一下 | What was selected is no longer there, reload the page")
        return got


def said(e) -> tuple[str, str]:
    """How the history calls a shape: its words, or what it is."""
    t = "".join(q.text or "" for q in e.iter(A + "t")).strip()
    if t and e.tag not in (P + "graphicFrame", P + "grpSp"):
        return f"「{t[:12]}」", f'"{t[:20]}"'
    if e.tag == P + "graphicFrame":
        return ("表格", "the table") if e.find(f".//{A}tbl") is not None else ("图表", "the chart") if e.find(f".//{C}chart") is not None else ("对象", "the object")
    return {P + "pic": ("图片", "the picture"), P + "grpSp": ("组合", "the group"), P + "cxnSp": ("线条", "the line")}.get(e.tag, ("图形", "the shape"))


def both(zh: str, en: str, got: list) -> str:
    """% stands for what the step was about."""
    a, b = said(got[0][1]) if len(got) == 1 else (f"{len(got)} 个对象", f"{len(got)} objects")
    return zh.replace("%", a) + " | " + en.replace("%", b)


# ------------------------------------------------------------------ places

def frame_of(top, stop) -> tuple[float, float, float, float]:
    """(kx, ky, ox, oy) of the group a shape stands in: how much its units are stretched on the slide, and what they are counted from."""
    kx = ky = 1.0
    ox, oy, first, g = 0, 0, True, top.getparent()
    while g is not None and g is not stop:
        if g.tag == P + "grpSp" and (x := spot(g)) is not None:
            cx, cy, sx, sy = child_frame(x)
            if first:
                ox, oy, first = cx, cy, False
            kx, ky = kx * sx, ky * sy
        g = g.getparent()
    return kx or 1.0, ky or 1.0, ox, oy


def xfrm(e, sheet=None):
    """The shape's own place; one that came from the layout is written down first."""
    x = spot(e)
    if x is not None:
        return x
    up = spot(e, sheet) if sheet is not None else None
    x = copy.deepcopy(up) if up is not None else el("xfrm")
    if up is None:
        x.append(el("off", x=0, y=0))
        x.append(el("ext", cx=0, cy=0))
    pr = e.find(P + ("grpSpPr" if e.tag == P + "grpSp" else "spPr"))
    if pr is None:
        raise EditError("这个对象没有自己的位置，动不了 | This object has no place of its own and cannot be moved")
    put(pr, x, SPPR)
    return x


def write_place(x, X, Y, W, H, rot=None, fh=None, fv=None) -> None:
    o, e = x.find(A + "off"), x.find(A + "ext")
    for q, k, v in ((o, "x", X), (o, "y", Y), (e, "cx", max(0, W)), (e, "cy", max(0, H))):
        q.set(k, str(round(v)))
    for k, v in (("rot", None if rot is None else round((rot % 360) * 60000)), ("flipH", None if fh is None else int(bool(fh))), ("flipV", None if fv is None else int(bool(fv)))):
        if v is not None:
            x.attrib.pop(k, None)
            if v:
                x.set(k, str(v))


def hull(e) -> tuple:
    """The upright box a (turned) shape takes in its frame."""
    X, Y, W, H, rot, _, _ = place(spot(e))
    if not rot:
        return X, Y, X + W, Y + H
    a, cx, cy = math.radians(rot), X + W / 2, Y + H / 2
    w, h = abs(W * math.cos(a)) + abs(H * math.sin(a)), abs(W * math.sin(a)) + abs(H * math.cos(a))
    return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2


def regroup(g) -> None:
    """A group is as large as what is in it; nothing in it moves on the slide. The groups around it follow."""
    if g is None or g.tag != P + "grpSp":
        return
    x = spot(g)
    inside = [hull(q) for c in g if (q := real(c)) is not None and spot(q) is not None]
    if x is not None and inside and x.find(A + "chExt") is not None:
        X, Y, W, H, rot, fh, fv = place(x)
        cx, cy, sx, sy = child_frame(x)
        left, top, right, low = min(q[0] for q in inside), min(q[1] for q in inside), max(q[2] for q in inside), max(q[3] for q in inside)
        if not (fh or fv):
            X2, Y2, W2, H2 = X + (left - cx) * sx, Y + (top - cy) * sy, (right - left) * sx, (low - top) * sy
            a = math.radians(rot)
            dx, dy = X + W / 2 - X2 - W2 / 2, Y + H / 2 - Y2 - H2 / 2
            write_place(x, X2 + dx - dx * math.cos(a) + dy * math.sin(a), Y2 + dy - dx * math.sin(a) - dy * math.cos(a), W2, H2)
            for tag, v in (("chOff", {"x": left, "y": top}), ("chExt", {"cx": right - left, "cy": low - top})):
                for k, q in v.items():
                    x.find(A + tag).set(k, str(round(q)))
    regroup(g.getparent())


SIDE = {0: (.5, 0), 1: (0, .5), 2: (.5, 1), 3: (1, .5)}


def tied(root, moved: dict) -> None:
    """Connectors follow the shapes they are tied to. moved: {id: (place before, place after)}"""
    for c in root.findall(P + "cxnSp"):
        ends = {t: e for t in ("stCxn", "endCxn") if (e := c.find(f"{P}nvCxnSpPr/{P}cNvCxnSpPr/{A}{t}")) is not None and e.get("id") in moved}
        x = spot(c)
        if not ends or x is None or nv(c).get("id") in moved:
            continue
        X, Y, W, H, rot, fh, fv = place(x)
        pts, d = {"stCxn": [X + W * fh, Y + H * fv], "endCxn": [X + W * (not fh), Y + H * (not fv)]}, {}
        for t, e in ends.items():
            a, b = moved[e.get("id")]
            fx, fy = SIDE.get(int(e.get("idx") or 0), (.5, .5))
            d[t] = (b[0] + b[2] * fx - a[0] - a[2] * fx, b[1] + b[3] * fy - a[1] - a[3] * fy)
        if rot:                                             # a turned one only goes along when both of its ends do
            if len(d) == 2 and max(abs(d["stCxn"][i] - d["endCxn"][i]) for i in (0, 1)) < 200:
                write_place(x, X + d["stCxn"][0], Y + d["stCxn"][1], W, H)
            continue
        for t, (dx, dy) in d.items():
            pts[t] = [pts[t][0] + dx, pts[t][1] + dy]
        (x0, y0), (x1, y1) = pts["stCxn"], pts["endCxn"]
        write_place(x, min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0), None, x1 < x0, y1 < y0)


@step
def place_(d: Deck, s: dict) -> str:
    """items: [{k, x, y, w, h, rot, fh, fv}] in the frame of each shape."""
    root, items, sheet = d.tree(s["slide"]), {str(q.get("k")): q for q in s.get("items") or []}, d.sheet(s["slide"])
    got = d.get(s["slide"], list(items))
    before, groups, turned, resized = {}, {}, False, False
    for k, e, top in got:
        q = items[k]
        kx, ky, ox, oy = frame_of(top, root)
        same = [z for z in top.iter(*D.SHAPES) if z is not e and nv(z) is not None and nv(z).get("id") == nv(e).get("id")] if top is not e else []
        for one in [e, *same]:                              # a choice of two drawings: both move
            x = xfrm(one, sheet)
            was = place(x)
            W, H = num(q["w"], 0) * PX / kx if "w" in q else was[2], num(q["h"], 0) * PX / ky if "h" in q else was[3]
            write_place(x, num(q["x"]) * PX / kx + ox if "x" in q else was[0], num(q["y"]) * PX / ky + oy if "y" in q else was[1], W, H, num(q["rot"]) if "rot" in q else None, q.get("fh"), q.get("fv"))
            if one.tag == P + "graphicFrame" and (t := one.find(f".//{A}tbl")) is not None:
                stretch(t, W if "w" in q else None, H if "h" in q else None)
                fit_frame(one)
            now = place(x)
            turned |= abs(now[4] - was[4]) > .01
            resized |= abs(now[2] - was[2]) > PX or abs(now[3] - was[3]) > PX
            if one is e:
                before[nv(e).get("id")] = (was, now)
        groups[id(top.getparent())] = top.getparent()
    tied(root, before)
    for g in groups.values():
        regroup(g)
    return both(*(("转了 %", "Turned %") if turned else ("调整了 % 的大小", "Resized %") if resized else ("移动了 %", "Moved %")), got)


@step
def order(d: Deck, s: dict) -> str:
    got, to = d.get(s["slide"], s.get("ks")), s.get("to")
    if to not in ("front", "back", "up", "down"):
        raise EditError("放到哪一层？ | Which layer?")
    tops = list(dict.fromkeys(t for _, _, t in got))
    for t in tops if to in ("front", "down") else reversed(tops):
        mine = [c for c in t.getparent() if real(c) is not None]
        i = mine.index(t)
        if to == "front" and mine[-1] is not t:
            mine[-1].addnext(t)
        elif to == "back" and i:
            mine[0].addprevious(t)
        elif to == "up" and i + 1 < len(mine) and mine[i + 1] not in tops:
            mine[i + 1].addnext(t)
        elif to == "down" and i and mine[i - 1] not in tops:
            mine[i - 1].addprevious(t)
    zh, en = {"front": ("置于顶层", "to the front"), "back": ("置于底层", "to the back"), "up": ("上移一层", "one layer up"), "down": ("下移一层", "one layer down")}[to]
    return both(f"% {zh}", f"% {en}", got)


def forget(root, ids: set) -> None:
    """Animations and connector ends that point at a shape that is gone: PowerPoint would offer to repair the file."""
    for e in [*root.iter(A + "stCxn", A + "endCxn")]:
        if e.get("id") in ids:
            e.getparent().remove(e)
    sld = root.getparent().getparent()
    t = sld.find(P + "timing")
    if t is None:
        return
    for e in [*t.iter(P + "bldP", P + "bldGraphic", P + "bldDgm", P + "bldOleChart")]:
        if e.get("spid") in ids:
            up = e.getparent()
            up.remove(e)
            if not len(up):
                up.getparent().remove(up)
    for e in [q for q in t.iter(P + "spTgt") if q.get("spid") in ids]:
        n = e                                               # up to the step around it, and further while a list would stay empty
        while n is not None and n is not t:
            up = n.getparent()
            if up is not None and up.tag == P + "childTnLst" and n.tag == P + "par" and len(up) > 1:
                up.remove(n)
                break
            n = up
        else:
            if e.getroottree().getroot() is sld:
                sld.remove(t)
                return
    if t.getparent() is not None and next(t.iter(P + "tgtEl"), None) is None:
        sld.remove(t)


def loose(d: Deck, part: str) -> None:
    """Relations nothing on the slide names any more go, and with them what only they held."""
    text = d.p.read(part).decode("utf-8", "replace")
    for rid, (kind, _, _) in list(d.p.rels(part).items()):
        if kind in ("image", "chart", "hyperlink", "slide", "oleObject", "package", "video", "audio", "media", "diagramData", "diagramLayout", "diagramQuickStyle", "diagramColors") and f'"{rid}"' not in text:
            d.p.unrelate(part, rid)
    if "/diagram" not in text:
        for rid in [i for i, (kind, _, _) in d.p.rels(part).items() if kind == "diagramDrawing"]:
            d.p.unrelate(part, rid)


@step
def delete(d: Deck, s: dict) -> str:
    got, root = d.get(s["slide"], s.get("ks")), d.tree(s["slide"])
    say, groups, ids = both("删掉了 %", "Deleted %", got), {}, {q.get("id") for _, e, _ in got for q in e.iter(P + "cNvPr")}
    for _, _, top in got:
        g = top.getparent()
        if g is None:
            continue
        g.remove(top)
        while g.tag == P + "grpSp" and not any(real(c) is not None for c in g):
            ids.add(nv(g).get("id"))
            up = g.getparent()
            up.remove(g)
            g = up
        groups[id(g)] = g
    for g in groups.values():
        regroup(g)
    forget(root, ids - {q.get("id") for q in root.iter(P + "cNvPr")})
    loose(d, d.slide(s["slide"])["part"])
    return say


def free_id(root) -> int:
    return max([int(x.get("id")) for x in root.iter(P + "cNvPr") if (x.get("id") or "").isdigit()] or [1]) + 1


def fresh(root, els: list) -> None:
    """New ids for copies; connectors inside the copy keep their ends."""
    n, was = free_id(root), {}
    for e in els:
        for x in e.iter():
            if x.tag == P + "cNvPr":
                was[x.get("id")] = str(n)
                x.set("id", str(n))
                n += 1
            elif name_of(x) == "creationId" and x.get("id", "").startswith("{"):
                u = secrets.token_hex(16).upper()
                x.set("id", f"{{{u[:8]}-{u[8:12]}-{u[12:16]}-{u[16:20]}-{u[20:]}}}")
    for e in els:
        for x in [*e.iter(A + "stCxn", A + "endCxn")]:
            if x.get("id") in was:
                x.set("id", was[x.get("id")])


def shift(e, dx: float, dy: float) -> None:
    if (x := spot(e)) is not None:
        X, Y, W, H, *_ = place(x)
        write_place(x, X + dx * PX, Y + dy * PX, W, H)


def topmost(got: list) -> list:
    """Without shapes whose group is chosen too."""
    tops = [t for _, _, t in got]
    return [q for q in got if not any(a is t for a in q[2].iterancestors() for t in tops)]


@step
def group(d: Deck, s: dict) -> str:
    got, root = topmost(d.get(s["slide"], s.get("ks"))), d.tree(s["slide"])
    if len(got) < 2:
        raise EditError("至少选两个对象才能组合 | Select two objects or more to group them")
    if any(t.getparent() is not got[0][2].getparent() for _, _, t in got):
        raise EditError("要组合的对象不在同一层：先取消里面的组合 | These objects are in different groups: ungroup first")
    if any(e.find(f"*/{P}nvPr/{P}ph") is not None or e.find(f".//{A}tbl") is not None and e.tag == P + "graphicFrame" for _, e, _ in got):
        raise EditError("标题这类占位框和表格不能放进组合，和 PowerPoint 一样 | Placeholders and tables cannot be in a group, as in PowerPoint")
    boxes = [hull(e) for _, e, _ in got]
    x, y, r, b = (round(v) for v in (min(q[0] for q in boxes), min(q[1] for q in boxes), max(q[2] for q in boxes), max(q[3] for q in boxes)))
    n = free_id(root)
    g = frag(f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{n}" name="Group {n}"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{r - x}" cy="{b - y}"/>'
             f'<a:chOff x="{x}" y="{y}"/><a:chExt cx="{r - x}" cy="{b - y}"/></a:xfrm></p:grpSpPr></p:grpSp>')
    got[-1][2].addnext(g)
    for _, _, top in got:
        g.append(top)
    return both("组合了 %", "Grouped %", got)


def out_of(x, q, e) -> None:
    """The place q of a shape in the group x, as the slide (or the group around) counts it."""
    X, Y, W, H, rot, fh, fv = place(x)
    cx, cy, sx, sy = child_frame(x)
    x1, y1, w1, h1, r1, f1, v1 = place(q)
    w1, h1 = w1 * sx, h1 * sy
    px, py = X + (x1 - cx) * sx + w1 / 2, Y + (y1 - cy) * sy + h1 / 2
    mx, my, a = X + W / 2, Y + H / 2, math.radians(rot)
    if fh:
        px, r1, f1 = 2 * mx - px, -r1, not f1
    if fv:
        py, r1, v1 = 2 * my - py, -r1, not v1
    px, py = mx + (px - mx) * math.cos(a) - (py - my) * math.sin(a), my + (px - mx) * math.sin(a) + (py - my) * math.cos(a)
    write_place(q, px - w1 / 2, py - h1 / 2, w1, h1, r1 + rot, f1, v1)
    if e.tag == P + "graphicFrame" and (t := e.find(f".//{A}tbl")) is not None:
        stretch(t, w1, h1)


@step
def ungroup(d: Deck, s: dict) -> str:
    n = 0
    for _, g, top in reversed(d.get(s["slide"], s.get("ks"))):
        x = spot(g)
        if g.tag != P + "grpSp" or g is not top:
            continue
        paint, last = fill_el(g.find(P + "grpSpPr")), g
        for c in list(g):
            e = real(c)
            if e is None:
                continue
            if x is not None and spot(e) is not None:
                out_of(x, spot(e), e)
            pr = e.find(P + "spPr")
            if paint is not None and pr is not None and pr.find(A + "grpFill") is not None:
                put(pr, copy.deepcopy(paint), SPPR, ("grpFill",))
            last.addnext(c)
            last = c
        g.getparent().remove(g)
        forget(d.tree(s["slide"]), {nv(g).get("id")})
        n += 1
    if not n:
        raise EditError("选中的不是组合 | What is selected is not a group")
    return "取消了组合 | Ungrouped"


# ------------------------------------------------------------------ words

def rpr_of(r):
    p = r.find(A + "rPr")
    if p is None:
        p = el("rPr", lang="zh-CN")
        r.insert(0, p)
    return p


def dress(rpr, k: dict, size: float = 18) -> None:
    """Letters: b, i, u, strike (true, false), sz (points), grow (+2, -2 points), times (a share), color, hi, font. size: what it is now when the run does not say."""
    for t in ("b", "i"):
        if t in k:
            rpr.set(t, "1" if k[t] else "0")
    if "u" in k:
        rpr.set("u", "sng" if k["u"] else "none")
    if "strike" in k:
        rpr.set("strike", "sngStrike" if k["strike"] else "noStrike")
    now = int(rpr.get("sz")) / 100 if rpr.get("sz") else size
    if "sz" in k:
        rpr.set("sz", str(round(num(k["sz"], 1, 400) * 100)))
    elif "grow" in k:
        rpr.set("sz", str(round(max(1, min(400, now + num(k["grow"]))) * 100)))
    elif "times" in k:
        rpr.set("sz", str(int(max(min(now, SMALL), now * num(k["times"], .1, 10)) * 2) * 50))
    if k.get("color"):
        put(rpr, solid(k["color"]), RPR, ("noFill", "gradFill", "pattFill", "blipFill", "grpFill"))
    if "hi" in k:
        for c in rpr.findall(A + "highlight"):
            rpr.remove(c)
        if k["hi"]:
            h = el("highlight")
            h.append(clr(k["hi"]))
            put(rpr, h, RPR)
    if k.get("font"):
        face = clean(k["font"])[:60]
        for t in ("latin", "ea", "cs"):
            put(rpr, el(t, typeface=face if face[:1] != "+" else f"{face[:3]}-{'lt' if t == 'latin' else t}"), RPR)


def ppr_of(p):
    e = p.find(A + "pPr")
    if e is None:
        e = el("pPr")
        p.insert(0, e)
    return e


BULLETS = ("buNone", "buAutoNum", "buChar", "buBlip")


def line_up(p, k: dict, size: float = 18) -> None:
    """A paragraph: algn (l, ctr, r, just), lvl (+1, -1), bullet (none, dot, num, or a sign), ls (1.2 or "20pt"), bef, aft (points)."""
    e, em = ppr_of(p), size * 12700
    if k.get("algn") in ("l", "ctr", "r", "just", "dist"):
        e.set("algn", k["algn"])
    if k.get("lvl"):
        up = int(num(k["lvl"], -8, 8))
        lv = max(0, min(8, int(e.get("lvl") or 0) + up))
        if e.get("marL") is not None:
            e.set("marL", str(max(0, round(int(e.get("marL")) + up * em * 1.5))))
        e.attrib.pop("lvl", None)
        if lv:
            e.set("lvl", str(lv))
    if k.get("bullet") == "none":
        put(e, el("buNone"), PPR, BULLETS)
        e.set("marL", "0")
        e.set("indent", "0")
    elif k.get("bullet"):
        n = k["bullet"] == "num"
        put(e, el("buFont", typeface="+mj-lt" if n else "Arial"), PPR, ("buFontTx",))
        put(e, el("buAutoNum", type="arabicPeriod") if n else el("buChar", char="•" if k["bullet"] == "dot" else clean(k["bullet"])[:1] or "•"), PPR, BULLETS)
        if int(e.get("indent") or 0) >= 0:
            e.set("marL", str(round(int(e.get("marL") or 0) + em * 1.25)))
            e.set("indent", str(-round(em * 1.25)))
    for t, tag in (("ls", "lnSpc"), ("bef", "spcBef"), ("aft", "spcAft")):
        if t in k:
            box, v = el(tag), str(k[t])
            box.append(el("spcPts", val=round(num(v.removesuffix("pt"), 0, 1500) * 100)) if v.endswith("pt") or t != "ls" else el("spcPct", val=round(num(v, .1, 10) * 100000)))
            put(e, box, PPR)


def kids(p) -> list:
    """The runs, line breaks and fields of a paragraph."""
    return [c for c in p if isinstance(c.tag, str) and c.tag not in (A + "pPr", A + "endParaRPr")]


def as_end(rpr):
    e = copy.deepcopy(rpr)
    e.tag = A + "endParaRPr"
    return e


def rewrite(body, paras: list) -> None:
    """paras: [{p: paragraph it comes from, runs: [{r: [paragraph, run], t: words, set: {}, br, fld, keep}], set: {}}]. A run keeps every
    property it had; what is new takes them from the run beside it."""
    old = body.findall(A + "p") or [el("p")]
    runs, new = [kids(p) for p in old], []

    def was(r):
        r = r if isinstance(r, list) and len(r) == 2 and all(isinstance(q, int) for q in r) else [-1, -1]
        return runs[r[0]][r[1]] if 0 <= r[0] < len(old) and 0 <= r[1] < len(runs[r[0]]) else None
    for q in paras[:2000]:
        i = q.get("p") if isinstance(q.get("p"), int) and 0 <= q.get("p") < len(old) else min(len(new), len(old) - 1)
        src, p, last = old[i], el("p"), None
        if src.find(A + "pPr") is not None:
            p.append(copy.deepcopy(src.find(A + "pPr")))
        for r in q.get("runs") or []:
            w = was(r.get("r"))
            if r.get("keep") and w is not None:             # a formula: as it is
                p.append(copy.deepcopy(w))
                last = None
                continue
            rp = w.find(A + "rPr") if w is not None else src.find(A + "endParaRPr")
            rp = copy.deepcopy(rp) if rp is not None else el("rPr", lang="zh-CN")
            rp.tag = A + "rPr"
            if isinstance(r.get("set"), dict):
                dress(rp, r["set"], num(r["set"].get("now") or 18))
            if r.get("br"):
                etree.SubElement(p, A + "br").append(rp)
                last = None
            elif w is not None and w.tag == A + "fld" and r.get("fld"):
                f = copy.deepcopy(w)
                rpr_of(f).getparent().replace(f.find(A + "rPr"), rp)
                p.append(f)
                last = None
            elif t := clean(r.get("t")).replace("\n", " "):
                if last is not None and etree.tostring(last.find(A + "rPr")) == etree.tostring(rp):
                    last.find(A + "t").text += t
                    continue
                last = etree.SubElement(p, A + "r")
                last.append(rp)
                etree.SubElement(last, A + "t").text = t
        end = src.find(A + "endParaRPr")
        if end is None and not kids(p) and runs[i] and runs[i][-1].find(A + "rPr") is not None:      # an emptied line keeps its size
            end = as_end(runs[i][-1].find(A + "rPr"))
        if end is not None:
            p.append(copy.deepcopy(end))
        if isinstance(q.get("set"), dict):
            line_up(p, q["set"], num(q["set"].get("now") or 18))
        new.append(p)
    for p in body.findall(A + "p"):
        body.remove(p)
    for p in new or [el("p")]:
        body.append(p)


def cells(e) -> list[list]:
    t = e.find(f"{A}graphic/{A}graphicData/{A}tbl") if e.tag == P + "graphicFrame" else None
    if t is None:
        raise EditError("这不是表格 | This is not a table")
    return [r.findall(A + "tc") for r in t.findall(A + "tr")]


def cell(e, r, c):
    g, r, c = cells(e), int(num(r)), int(num(c))
    if not (0 <= r < len(g) and 0 <= c < len(g[r])):
        raise EditError("这个格子不在了 | This cell is no longer there")
    return g[r][c]


def tc_body(tc):
    b = tc.find(A + "txBody")
    if b is None:
        b = el("txBody")
        b.extend([el("bodyPr"), el("lstStyle"), el("p")])
        tc.insert(0, b)
    return b


def sp_body(e):
    if e.tag != P + "sp":
        raise EditError("这里不能写字 | Text cannot be written here")
    b = e.find(P + "txBody")
    if b is None:
        b = frag('<p:txBody><a:bodyPr rtlCol="0" anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="ctr"/></a:p></p:txBody>')
        (e.find(P + "style") if e.find(P + "style") is not None else e.find(P + "spPr")).addnext(b)
    return b


@step
def text(d: Deck, s: dict) -> str:
    """What was typed in place. w, h: how large the page says a box that grows with its words is now; rows: heights of a table's rows."""
    _, e, top = d.get(s["slide"], s.get("k"))[0]
    in_cell = s.get("r") is not None
    body = tc_body(cell(e, s["r"], s.get("c"))) if in_cell else sp_body(e)
    rewrite(body, s.get("paras") or [])
    if s.get("h") and not in_cell:
        x = xfrm(e, d.sheet(s["slide"]))
        X, Y, W, H, rot, _, _ = place(x)
        kx, ky, _, _ = frame_of(top, d.tree(s["slide"]))
        new = num(s["h"], 1) * PX / ky
        Y += (H - new) * {"ctr": .5, "b": 1}.get(body.find(A + "bodyPr").get("anchor"), 0) if not rot else 0
        write_place(x, X, Y, num(s["w"], 1) * PX / kx if s.get("w") else W, new)
        regroup(top.getparent())
    if in_cell:
        grow_rows(e, s.get("rows"))
    t = "".join(q.text or "" for q in body.iter(A + "t")).strip()
    return f"改了文字「{t[:14]}」 | Text: \"{t[:24]}\"" if t else "清空了文字 | Text cleared"


def bodies(e, only=None) -> list:
    """Every text body of a shape, a group or (chosen cells of) a table."""
    if e.tag == P + "graphicFrame" and e.find(f".//{A}tbl") is not None:
        want = {(int(r), int(c)) for r, c in only} if only else None
        return [tc_body(tc) for i, r in enumerate(cells(e)) for j, tc in enumerate(r) if want is None or (i, j) in want]
    return [b for q in e.iter(P + "sp") if (b := q.find(P + "txBody")) is not None]


def sizer(sheet: D.Sheet, body):
    """of(paragraph, run properties or None): the size in points, wherever it comes from."""
    up = body.getparent()
    if up.tag == P + "sp":
        near = [*[q.find(f"{P}txBody/{A}lstStyle") for q in reversed(sheet.above(up))], body.find(A + "lstStyle")]
        t = D.Text(sheet, [sheet.default, sheet.style_of(up)], near, up.find(P + "style"))
    else:
        t = D.Text(sheet, [sheet.default], [body.find(A + "lstStyle")])

    def of(p, r=None) -> float:
        q = dict(t.para(p)["r"])
        if r is not None:
            D._rpr(r, q, sheet.theme)
        return q["sz"] / 100
    return of


def each_run(p) -> list:
    """The properties of every run, and of the end of the line (what is typed next)."""
    out = [rpr_of(r) for r in kids(p) if r.tag in (A + "r", A + "fld", A + "br")]
    e = p.find(A + "endParaRPr")
    if e is None:
        e = el("endParaRPr")
        p.append(e)
    return [*out, e]


@step
def fmt(d: Deck, s: dict) -> str:
    """run, para, body: what all words of the shapes (or of the chosen cells) get."""
    got, sheet = d.get(s["slide"], s.get("ks")), d.sheet(s["slide"])
    run, para, box = (s.get(k) or {} for k in ("run", "para", "body"))
    n = 0
    for _, e, _ in got:
        for b in bodies(e, s.get("cells")):
            n, of = n + 1, sizer(sheet, b)
            for p in b.findall(A + "p"):
                rs = each_run(p)
                if para:
                    line_up(p, para, of(p, rs[0]))
                for r in rs if run else []:
                    dress(r, run, of(p, r))
            if box and b.getparent().tag == P + "sp":
                frame_text(b.find(A + "bodyPr"), box)
            elif box.get("anchor") in ("t", "ctr", "b"):
                tcpr(b.getparent()).set("anchor", box["anchor"])
    if not n:
        raise EditError("选中的东西里没有文字 | There is no text in what is selected")
    return both("% 改了文字格式", "Text format of %", got)


def frame_text(bp, box: dict) -> None:
    for k, ok in (("anchor", ("t", "ctr", "b")), ("wrap", ("square", "none")), ("vert", ("horz", "eaVert", "vert", "vert270"))):
        if box.get(k) in ok:
            bp.set(k, box[k])
    if box.get("fit") in ("none", "shape", "norm"):
        for c in [c for c in bp if name_of(c) in ("noAutofit", "normAutofit", "spAutoFit")]:
            bp.remove(c)
        k = next((i for i, c in enumerate(bp) if name_of(c) in ("scene3d", "sp3d", "flatTx", "extLst")), len(bp))
        bp.insert(k, el({"none": "noAutofit", "shape": "spAutoFit", "norm": "normAutofit"}[box["fit"]]))
    for k in ("lIns", "tIns", "rIns", "bIns"):
        if k in box:
            bp.set(k, str(round(num(box[k], 0, 2000) * PX)))


@step
def fit(d: Deck, s: dict) -> str:
    """items: [{k, r, c, times}]: the words of these boxes get smaller by a share the page has measured."""
    sheet, items = d.sheet(s["slide"]), s.get("items") or []
    if not items:
        raise EditError("没有放不下的文字 | All text fits")
    for q in items:
        _, e, _ = d.get(s["slide"], q.get("k"))[0]
        body, k = tc_body(cell(e, q["r"], q["c"])) if q.get("r") is not None else sp_body(e), num(q.get("times"), .2, 1)
        nf = body.find(f"{A}bodyPr/{A}normAutofit")
        if nf is not None:                                  # PowerPoint's own shrink
            nf.set("fontScale", str(max(25000, int(int(str(nf.get("fontScale") or 100000).rstrip("%")) * k / 1000) * 1000)))
            continue
        of = sizer(sheet, body)
        for p in body.findall(A + "p"):
            for r in each_run(p):
                dress(r, {"times": k}, of(p, r))
    return "字缩小到放得下 | Text made to fit"


# ------------------------------------------------------------------ colour and lines

def set_line(ln, k) -> None:
    if not isinstance(k, dict):
        put(ln, el("noFill"), LN, ("solidFill", "gradFill", "pattFill"))
        return
    if k.get("w") is not None:
        ln.set("w", str(round(num(k["w"], 0, 200) * 12700)))
    if k.get("color"):
        put(ln, solid(k["color"], k.get("alpha")), LN, ("noFill", "gradFill", "pattFill"))
    if k.get("dash"):
        put(ln, el("prstDash", val=k["dash"] if k["dash"] in D.DASH else "solid"), LN, ("custDash",))
    for t, tag in (("head", "headEnd"), ("tail", "tailEnd")):
        if t in k:
            put(ln, el(tag, type=k[t] if k[t] in ("triangle", "stealth", "arrow", "oval", "diamond") else "none"), LN)


def fill_of(f):
    if f == "none":
        return el("noFill")
    if not isinstance(f, dict):
        return solid(f)
    q, cs = el("gradFill", rotWithShape=1), (f.get("grad") or [])[:10]
    ls = etree.SubElement(q, A + "gsLst")
    for i, c in enumerate(cs):
        etree.SubElement(ls, A + "gs", pos=str(round(i / max(1, len(cs) - 1) * 100000))).append(clr(c))
    etree.SubElement(q, A + "lin", ang=str(round(num(f.get("ang", 90)) % 360 * 60000)), scaled="0")
    return q


def see_through(e, pr, a: float) -> None:
    """a: 100 hides what is behind, 0 cannot be seen."""
    if e.tag == P + "pic":
        blip = e.find(f"{P}blipFill/{A}blip")
        for c in blip.findall(A + "alphaModFix"):
            blip.remove(c)
        if a < 100:
            blip.insert(0, el("alphaModFix", amt=round(a * 1000)))
        return
    q, ref = fill_el(pr), e.find(f"{P}style/{A}fillRef")
    if q is None and ref is not None and int(ref.get("idx") or 0) and len(ref):
        q = el("solidFill")
        q.append(copy.deepcopy(ref[0]))
        put(pr, q, SPPR)
    for c in [c for c in q.iter() if name_of(c) in D.COLORS] if q is not None else []:
        for o in c.findall(A + "alpha"):
            c.remove(o)
        if a < 100:
            c.append(el("alpha", val=round(a * 1000)))


@step
def look(d: Deck, s: dict) -> str:
    """fill: "none", a colour, or {grad: [a, b], ang}; alpha: 0 to 100; line: "none" or {color, w, dash, head, tail}; geom: another outline; shadow."""
    got = d.get(s["slide"], s.get("ks"))
    for e in [q for _, top, _ in got for q in ([*top.iter(P + "sp", P + "cxnSp", P + "pic")] if top.tag == P + "grpSp" else [top])]:
        pr = e.find(P + "spPr")
        if pr is None:
            continue
        if s.get("geom") and e.tag == P + "sp" and re.fullmatch(r"\w{2,40}", s["geom"]):
            g = el("prstGeom", prst=s["geom"])
            g.append(el("avLst"))
            put(pr, g, SPPR, ("custGeom",))
        if s.get("fill") and e.tag == P + "sp":
            put(pr, fill_of(s["fill"]), SPPR, D.FILLS)
        if s.get("alpha") is not None and e.tag != P + "cxnSp":
            see_through(e, pr, num(s["alpha"], 0, 100))
        if s.get("line") is not None:
            ln = pr.find(A + "ln")
            if ln is None:
                ln = el("ln")
                put(pr, ln, SPPR)
            set_line(ln, s["line"])
        if s.get("shadow") is not None:
            fx = el("effectLst")
            if s["shadow"]:
                q = etree.SubElement(fx, A + "outerShdw", blurRad="76200", dist="25400", dir="5400000", algn="t", rotWithShape="0")
                q.append(clr("#000000"))
                q[0].append(el("alpha", val=28000))
            put(pr, fx, SPPR)
    return both("% 换了样子", "Look of %", got)


# ------------------------------------------------------------------ tables

def tcpr(tc):
    e = tc.find(A + "tcPr")
    if e is None:
        e = el("tcPr")
        tc_body(tc).addnext(e)
    return e


def columns(tbl) -> list:
    return tbl.findall(f"{A}tblGrid/{A}gridCol")


def total(els, k) -> int:
    return sum(int(c.get(k) or 0) for c in els)


def stretch(tbl, W: float | None, H: float | None) -> None:
    for els, k, size in ((columns(tbl), "w", W), (tbl.findall(A + "tr"), "h", H)):
        tot = total(els, k)
        for c in els if size and tot else []:
            c.set(k, str(max(1, round(int(c.get(k) or 0) * size / tot))))


def fit_frame(e) -> None:
    t, x = e.find(f".//{A}tbl"), e.find(f"{P}xfrm/{A}ext")
    x.set("cx", str(total(columns(t), "w")))
    x.set("cy", str(total(t.findall(A + "tr"), "h")))


def grow_rows(e, rows) -> None:
    """rows: the heights the page measured. A row is written as high as its words made it, as PowerPoint does."""
    trs = e.find(f".//{A}tbl").findall(A + "tr")
    if isinstance(rows, list) and len(rows) == len(trs):
        for r, v in zip(trs, rows, strict=True):
            r.set("h", str(max(int(r.get("h") or 0), round(num(v, 0, 5000) * PX))))
        fit_frame(e)


def flag(tc, k) -> bool:
    return tc.get(k) in ("1", "true")


def span(tc, k, n: int) -> None:
    tc.attrib.pop(k, None)
    if n > 1:
        tc.set(k, str(n))


def blank(tc) -> None:
    """The words go, the look of the first stays."""
    ps = tc_body(tc).findall(A + "p")
    for p in ps[1:]:
        p.getparent().remove(p)
    rs = kids(ps[0]) if ps else []
    first = next((r.find(A + "rPr") for r in rs if r.find(A + "rPr") is not None), None)
    for r in rs:
        ps[0].remove(r)
    if first is not None:
        for q in ps[0].findall(A + "endParaRPr"):
            ps[0].remove(q)
        ps[0].append(as_end(first))


def new_ids(root) -> None:
    for x in root.iter():
        if name_of(x) in ("rowId", "colId"):
            x.set("val", str(secrets.randbelow(4 * 10 ** 9)))


def add_row(tbl, i: int, t: int) -> None:
    """A row like row i at place t. Inside a merged area it belongs to the area."""
    trs = tbl.findall(A + "tr")
    G = [r.findall(A + "tc") for r in trs]
    new = copy.deepcopy(trs[i])
    for c, tc in enumerate(new.findall(A + "tc")):
        blank(tc)
        tc.attrib.pop("rowSpan", None)
        tc.attrib.pop("vMerge", None)
        if t < len(G) and flag(G[t][c], "vMerge"):
            tc.set("vMerge", "1")
            o = next(G[q][c] for q in range(t, -1, -1) if not flag(G[q][c], "vMerge"))
            if int(o.get("rowSpan") or 1) > 1:
                o.set("rowSpan", str(int(o.get("rowSpan")) + 1))
    new_ids(new)
    if t < len(trs):
        trs[t].addprevious(new)
    else:
        trs[-1].addnext(new)


def add_col(tbl, i: int, t: int) -> None:
    cs = columns(tbl)
    g = copy.deepcopy(cs[i])
    new_ids(g)
    for r in tbl.findall(A + "tr"):
        tcs = r.findall(A + "tc")
        n = copy.deepcopy(tcs[i])
        blank(n)
        n.attrib.pop("gridSpan", None)
        n.attrib.pop("hMerge", None)
        if t < len(tcs) and flag(tcs[t], "hMerge"):
            n.set("hMerge", "1")
            o = next(tcs[q] for q in range(t, -1, -1) if not flag(tcs[q], "hMerge"))
            if int(o.get("gridSpan") or 1) > 1:
                o.set("gridSpan", str(int(o.get("gridSpan")) + 1))
        if t < len(tcs):
            tcs[t].addprevious(n)
        else:
            tcs[-1].addnext(n)
    if t < len(cs):
        cs[t].addprevious(g)
    else:
        cs[-1].addnext(g)


def cut(line: list, nxt: list | None, sp: str, merge: str, first) -> None:
    """One row or column of cells goes: a merged area gets shorter, or its name moves to the next cell."""
    for c, tc in enumerate(line):
        if flag(tc, merge):
            if (o := first(c)) is not None:
                span(o, sp, int(o.get(sp) or 1) - 1)
        elif int(tc.get(sp) or 1) > 1 and nxt:
            nxt[c].attrib.pop(merge, None)
            span(nxt[c], sp, int(tc.get(sp)) - 1)
            nxt[c].replace(tc_body(nxt[c]), copy.deepcopy(tc_body(tc)))


def del_row(tbl, i: int) -> None:
    trs = tbl.findall(A + "tr")
    G = [r.findall(A + "tc") for r in trs]
    cut(G[i], G[i + 1] if i + 1 < len(G) else None, "rowSpan", "vMerge", lambda c: next((G[q][c] for q in range(i - 1, -1, -1) if not flag(G[q][c], "vMerge")), None))
    tbl.remove(trs[i])


def del_col(tbl, j: int) -> None:
    G = [r.findall(A + "tc") for r in tbl.findall(A + "tr")]
    cut([r[j] for r in G], [r[j + 1] for r in G] if j + 1 < len(G[0]) else None, "gridSpan", "hMerge", lambda c: next((G[c][q] for q in range(j - 1, -1, -1) if not flag(G[c][q], "hMerge")), None))
    for x in [*(r[j] for r in G), columns(tbl)[j]]:
        x.getparent().remove(x)


def merge(G: list, r0: int, c0: int, r1: int, c1: int) -> None:
    while True:                                             # whole areas only
        was = (r0, c0, r1, c1)
        for i in range(r0, r1 + 1):
            for j in range(c0, c1 + 1):
                tc = G[i][j]
                r0 = min(r0, next(q for q in range(i, -1, -1) if not flag(G[q][j], "vMerge") or not q))
                c0 = min(c0, next(q for q in range(j, -1, -1) if not flag(G[i][q], "hMerge") or not q))
                r1, c1 = min(len(G) - 1, max(r1, i + int(tc.get("rowSpan") or 1) - 1)), min(len(G[0]) - 1, max(c1, j + int(tc.get("gridSpan") or 1) - 1))
        if was == (r0, c0, r1, c1):
            break
    if (r0, c0) == (r1, c1):
        raise EditError("选两个以上的格子才能合并 | Select two cells or more to merge them")
    first = tc_body(G[r0][c0])
    for i in range(r0, r1 + 1):
        for j in range(c0, c1 + 1):
            tc = G[i][j]
            for k in ("rowSpan", "gridSpan", "vMerge", "hMerge"):
                tc.attrib.pop(k, None)
            if i == r0:
                span(tc, "rowSpan", r1 - r0 + 1)
            else:
                tc.set("vMerge", "1")
            if j == c0:
                span(tc, "gridSpan", c1 - c0 + 1)
            else:
                tc.set("hMerge", "1")
            if (i, j) == (r0, c0):
                continue
            ps = [p for p in tc_body(tc).findall(A + "p") if D.words(p).strip()]
            if ps and not any(D.words(p).strip() for p in first.findall(A + "p")):
                for p in first.findall(A + "p"):
                    first.remove(p)
            first.extend(copy.deepcopy(p) for p in ps)
            blank(tc)


def split(G: list, r0: int, c0: int) -> None:
    rs, cs = int(G[r0][c0].get("rowSpan") or 1), int(G[r0][c0].get("gridSpan") or 1)
    if rs * cs < 2:
        raise EditError("这个格子没有合并过 | This cell is not merged")
    for r in G[r0:r0 + rs]:
        for tc in r[c0:c0 + cs]:
            for k in ("rowSpan", "gridSpan", "vMerge", "hMerge"):
                tc.attrib.pop(k, None)


def say_cell(tc, t: str) -> None:
    """Plain words in a cell that keeps its look."""
    b = tc_body(tc)
    n = len(b.findall(A + "p")) or 1
    rewrite(b, [{"p": min(i, n - 1), "runs": [{"r": [min(i, n - 1), 0], "t": q}]} for i, q in enumerate(clean(t).split("\n"))])


def fill_in(e, tbl, r0: int, c0: int, rows: list) -> None:
    """A piece of a sheet from cell r0, c0 on; the table grows when it has to and keeps its width."""
    while (n := len(tbl.findall(A + "tr"))) < r0 + len(rows):
        add_row(tbl, n - 1, n)
    while (n := len(columns(tbl))) < min(60, c0 + max(map(len, rows))):
        was = total(columns(tbl), "w")
        add_col(tbl, n - 1, n)
        stretch(tbl, was, None)
    for r, line in zip(cells(e)[r0:], rows, strict=False):
        for tc, v in zip(r[c0:], line, strict=False):
            say_cell(tc, v)


@step
def table(d: Deck, s: dict) -> str:
    """op: row+ row- col+ col- merge split widths heights fill border fill_in flags clear. at: [r0, c0, r1, c1], the cells that are chosen."""
    _, e, _ = d.get(s["slide"], s.get("k"))[0]
    G, tbl, op, at = cells(e), e.find(f".//{A}tbl"), s.get("op"), s.get("at") or [0, 0]
    rc = [int(num(v, 0, 9999)) for v in [*at, *at][:4]]
    r0, r1, c0, c1 = min(rc[0], rc[2]), min(len(G) - 1, max(rc[0], rc[2])), min(rc[1], rc[3]), min(len(G[0]) - 1, max(rc[1], rc[3]))
    r0, c0, after = min(r0, r1), min(c0, c1), s.get("side") != "before"
    chosen = [tc for r in G[r0:r1 + 1] for tc in r[c0:c1 + 1]]
    if op == "row+":
        for _ in range(int(num(s.get("n", 1), 1, 200))):
            add_row(tbl, r1 if after else r0, r1 + 1 if after else r0)
        say = "加了一行 | A row added"
    elif op == "col+":
        was, x = total(columns(tbl), "w"), place(spot(e))[0]
        for _ in range(int(num(s.get("n", 1), 1, 50))):
            add_col(tbl, c1 if after else c0, c1 + 1 if after else c0)
        if x + total(columns(tbl), "w") > d.w * PX:         # it would leave the slide: the columns share the width there is
            stretch(tbl, max(was, d.w * PX - 2 * x), None)
        say = "加了一列 | A column added"
    elif op in ("row-", "col-"):
        a, b, tot, one = (r0, r1, len(G), del_row) if op == "row-" else (c0, c1, len(G[0]), del_col)
        if b - a + 1 >= tot:
            raise EditError("表格至少要留一行一列；要删整张表，点表格边框再按 Delete | A table keeps one row and one column. To remove it, click its edge and press Delete")
        for i in range(b, a - 1, -1):
            one(tbl, i)
        say = "删掉了行 | Rows deleted" if op == "row-" else "删掉了列 | Columns deleted"
    elif op == "merge":
        merge(G, r0, c0, r1, c1)
        say = "合并了格子 | Cells merged"
    elif op == "split":
        split(G, r0, c0)
        say = "拆开了格子 | Cells split"
    elif op == "widths":
        for c, w in zip(columns(tbl), s.get("sizes") or [], strict=False):
            c.set("w", str(round(num(w, 4, 20000) * PX)))
        say = "调了列宽 | Column width"
    elif op == "heights":
        for r, h in zip(tbl.findall(A + "tr"), s.get("sizes") or [], strict=False):
            r.set("h", str(round(num(h, 4, 20000) * PX)))
        say = "调了行高 | Row height"
    elif op == "fill":
        for tc in chosen:
            put(tcpr(tc), fill_of(s.get("fill") or "none"), TCPR, D.FILLS)
        say = "格子换了底色 | Cell colour"
    elif op == "border":
        for tc in chosen:
            for side in ("lnL", "lnR", "lnT", "lnB"):
                q = tcpr(tc).find(A + side)
                if q is None:
                    q = el(side, w=12700, cap="flat", cmpd="sng", algn="ctr")
                    put(tcpr(tc), q, TCPR)
                set_line(q, s.get("line"))
        say = "改了格子边框 | Cell borders"
    elif op == "flags":
        pr = tbl.find(A + "tblPr")
        if pr is None:
            pr = el("tblPr")
            tbl.insert(0, pr)
        for k in ("firstRow", "bandRow", "firstCol", "lastRow", "lastCol", "bandCol"):
            if k in s:
                pr.set(k, "1" if s[k] else "0")
        say = "改了表格样子 | Table look"
    elif op == "fill_in":
        rows = [[clean(v) for v in r] for r in s.get("grid") or [] if isinstance(r, list) and r][:300]
        if not rows:
            raise EditError("没有内容可以贴 | There is nothing to paste")
        fill_in(e, tbl, r0, c0, rows)
        say = f"贴进了 {len(rows)} 行 | {len(rows)} rows pasted"
    elif op == "clear":
        for tc in chosen:
            blank(tc)
        say = "清空了格子 | Cells cleared"
    else:
        raise EditError("不认识这个表格操作 | This table action is not known")
    fit_frame(e)
    return say
