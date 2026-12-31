"""styles.xml: what a cell looks like, and new looks added at the end (nothing that is there changes, so every other cell keeps its look)."""
from __future__ import annotations

import colorsys
import copy
import json

from lxml import etree

from . import EditError
from .sheet_book import M, dump, local, q, xml
from .sheet_show import BUILTIN, COLOURS

EMPTY = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="{M}"><fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
         '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
         '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
         '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs></styleSheet>').encode()
INDEXED = ("000000 FFFFFF FF0000 00FF00 0000FF FFFF00 FF00FF 00FFFF 000000 FFFFFF FF0000 00FF00 0000FF FFFF00 FF00FF 00FFFF 800000 008000 000080 808000 800080 "
           "008080 C0C0C0 808080 9999FF 993366 FFFFCC CCFFFF 660066 FF8080 0066CC CCCCFF 000080 FF00FF FFFF00 00FFFF 800080 800000 008080 0000FF 00CCFF CCFFFF "
           "CCFFCC FFFF99 99CCFF FF99CC CC99FF FFCC99 3366FF 33CCCC 99CC00 FFCC00 FF9900 FF6600 666699 969696 003366 339966 003300 333300 993300 993366 333399 333333").split()
THEME = "FFFFFF 000000 EEECE1 1F497D 4F81BD C0504D 9BBB59 8064A2 4BACC6 F79646 0000FF 800080".split()
FONT = ["b", "i", "strike", "condense", "extend", "outline", "shadow", "u", "vertAlign", "sz", "color", "name", "family", "charset", "scheme"]
DXF = ["font", "numFmt", "fill", "alignment", "border", "protection"]
TOP = "numFmts fonts fills borders cellStyleXfs cellXfs cellStyles dxfs tableStyles colors extLst".split()
SIDES = ("left", "right", "top", "bottom")
LINES = ("thin", "medium", "thick", "dashed", "dotted", "double", "hair", "mediumDashed", "dashDot")
PATCH = {"b", "i", "u", "strike", "color", "fill", "font", "size", "num", "h", "v", "wrap", "indent", "border", "border_color"}


def _on(e) -> bool:
    return e is not None and e.get("val", "1") not in ("0", "false")


def hexcolour(v) -> str:
    """A colour from the page or a model as RRGGBB."""
    s = str(v or "").strip().lstrip("#")
    if s.lower() in COLOURS:
        s = COLOURS[s.lower()][1:]
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6 or any(c not in "0123456789abcdefABCDEF" for c in s):
        raise EditError(f"不认识这个颜色：{v} | This colour is not known: {v}")
    return s.upper()


class Styles:
    def __init__(self, root, theme: bytes | None):
        self.root, self.n, self.theme = root, 0, list(THEME)
        if theme:
            sch = xml(theme).find(".//{*}clrScheme")
            if sch is not None:
                got = [next((c.get("lastClr") or c.get("val") for c in e), None) for e in sch]
                if len(got) >= 12:
                    got = [got[1], got[0], got[3], got[2], *got[4:12]]
                    self.theme = [g if g and len(g) == 6 else t for g, t in zip(got, THEME, strict=False)]
        ix = root.find(f".//{q('indexedColors')}")
        self.indexed = [c.get("rgb", "FF000000")[-6:] for c in ix] if ix is not None else INDEXED
        self.codes = dict(BUILTIN)
        for e in root.iter(q("numFmt")):
            if e.getparent().tag == q("numFmts"):
                self.codes[int(e.get("numFmtId"))] = e.get("formatCode") or "General"
        self.fonts, self.fills, self.borders, self.xfs = (self._top(t) for t in ("fonts", "fills", "borders", "cellXfs"))
        if not len(self.xfs):
            for t in ("fonts", "fills", "borders", "cellXfs"):
                src = xml(EMPTY).find(q(t))
                self._top(t).extend(list(src))
        self._look: dict[int, dict] = {}
        self._made: dict[str, int] = {}
        self._dxf: dict[int, dict] = {}

    def _top(self, tag: str):
        e = self.root.find(q(tag))
        if e is None:
            e = etree.Element(q(tag))
            at = TOP.index(tag)
            i = next((i for i, k in enumerate(self.root) if local(k) in TOP and TOP.index(local(k)) > at), len(self.root))
            self.root.insert(i, e)
        return e

    def out(self) -> bytes:
        return dump(self.root)

    # ---------- reading
    def colour(self, e) -> str | None:
        if e is None or e.get("auto"):
            return None
        if e.get("rgb"):
            c = e.get("rgb")[-6:]
        elif e.get("theme") is not None:
            c = self.theme[min(int(e.get("theme")), 11)]
        elif e.get("indexed") is not None:
            i = int(e.get("indexed"))
            if i >= len(self.indexed):
                return None
            c = self.indexed[i]
        else:
            return None
        t = float(e.get("tint") or 0)
        if t:
            h, li, s = colorsys.rgb_to_hls(*(int(c[k:k + 2], 16) / 255 for k in (0, 2, 4)))
            li = li * (1 + t) if t < 0 else li * (1 - t) + t
            c = "".join(f"{round(x * 255):02X}" for x in colorsys.hls_to_rgb(h, min(max(li, 0), 1), s))
        return "#" + c

    def _font(self, e) -> dict:
        d = {}
        if e is None:
            return d
        for k, t in (("b", "b"), ("i", "i"), ("st", "strike")):
            if e.find(q(t)) is not None:
                d[k] = _on(e.find(q(t)))
        u = e.find(q("u"))
        if u is not None and u.get("val") != "none":
            d["u"] = 1
        if (x := e.find(q("sz"))) is not None:
            d["fs"] = float(x.get("val"))
        x = e.find(q("name"))
        x = e.find(q("rFont")) if x is None else x
        if x is not None:
            d["ff"] = x.get("val")
        if c := self.colour(e.find(q("color"))):
            d["c"] = c
        if (x := e.find(q("vertAlign"))) is not None:
            d["va"] = x.get("val")
        return d

    def _fill(self, e, dxf: bool = False) -> str | None:
        if e is None or not len(e):
            return None
        p = e[0]
        if local(p) == "gradientFill":
            return next((self.colour(s[0]) for s in p if len(s)), None)
        fg, bg, kind = self.colour(p.find(q("fgColor"))), self.colour(p.find(q("bgColor"))), p.get("patternType")
        if dxf:
            return bg or fg
        if kind in (None, "none"):
            return None
        if kind == "solid":
            return fg or "#000000"
        return _mix(fg or "#000000", bg or "#FFFFFF", {"gray125": .125, "gray0625": .0625, "lightGray": .25, "mediumGray": .5, "darkGray": .75}.get(kind, .3))

    def _border(self, e) -> dict:
        d = {}
        for s in e if e is not None else ():
            side = {"start": "left", "end": "right"}.get(local(s), local(s))
            if side in SIDES and s.get("style") and s.get("style") != "none":
                d["b" + side[0]] = [s.get("style"), self.colour(s.find(q("color"))) or "#000000"]
        return d

    def look(self, i: int) -> dict:
        """What the page draws: short keys, only what is not the usual."""
        d = self._look.get(i)
        if d is None:
            if not 0 <= i < len(self.xfs):
                return {}
            x = self.xfs[i]
            fo, fi, bo = (int(x.get(k) or 0) for k in ("fontId", "fillId", "borderId"))
            d = {k: v for k, v in self._font(self.fonts[fo] if fo < len(self.fonts) else None).items() if v}
            if bg := self._fill(self.fills[fi] if fi < len(self.fills) else None):
                d["bg"] = bg
            d.update(self._border(self.borders[bo] if bo < len(self.borders) else None))
            a = x.find(q("alignment"))
            if a is not None:
                for k, t in (("h", "horizontal"), ("v", "vertical")):
                    if a.get(t):
                        d[k] = a.get(t)
                for k, t in (("w", "wrapText"), ("sh", "shrinkToFit")):
                    if a.get(t) in ("1", "true"):
                        d[k] = 1
                for k, t in (("ind", "indent"), ("rot", "textRotation")):
                    if int(a.get(t) or 0):
                        d[k] = int(a.get(t))
            if (n := self.code(i)) != "General":
                d["nf"] = n
            if x.get("quotePrefix") == "1":
                d["q"] = 1
            p = x.find(q("protection"))
            if p is not None and p.get("locked") in ("0", "false"):
                d["open"] = 1
            self._look[i] = d
        return d

    def code(self, i: int) -> str:
        if not 0 <= i < len(self.xfs):
            return "General"
        c = self.codes.get(int(self.xfs[i].get("numFmtId") or 0), "General")
        return "General" if c.lower() == "general" or c == "G/通用格式" else c

    def dxf(self, i: int) -> dict:
        d = self._dxf.get(i)
        if d is None:
            all_ = self.root.find(q("dxfs"))
            if all_ is None or not 0 <= i < len(all_):
                return {}
            d = self._dxf[i] = self.dxf_look(all_[i])
        return d

    def dxf_look(self, e) -> dict:
        d = self._font(e.find(q("font")))
        if bg := self._fill(e.find(q("fill")), True):
            d["bg"] = bg
        d.update(self._border(e.find(q("border"))))
        if (n := e.find(q("numFmt"))) is not None:
            d["nf"] = n.get("formatCode")
        return d

    # ---------- adding
    def _add(self, box, e) -> int:
        """The index of a child equal to e, added when there is none."""
        want = etree.tostring(e, method="c14n")
        key = box.tag + want.decode("utf-8", "replace")
        if key in self._made:
            return self._made[key]
        for i, k in enumerate(box):
            c = copy.copy(k)
            c.tail = None
            if etree.tostring(c, method="c14n") == want:
                break
        else:
            i = len(box)
            box.append(e)
            box.set("count", str(len(box)))
            self.n += 1
        self._made[key] = i
        return i

    def num_id(self, code: str) -> int:
        code = code if code.lower() != "general" else "General"
        for k, v in sorted(self.codes.items()):
            if v == code:
                return k
        if len(code) > 200 or code.count('"') % 2 or code.count("[") != code.count("]"):
            raise EditError(f"这个数字格式不对：{code} | This number format is not right: {code}")
        k = max(163, *self.codes) + 1
        box = self._top("numFmts")
        etree.SubElement(box, q("numFmt"), numFmtId=str(k), formatCode=code)
        box.set("count", str(len(box)))
        self.codes[k] = code
        self.n += 1
        return k

    def _set(self, font, tag: str, val: str | None, **at):
        old = font.find(q(tag))
        if old is not None:
            font.remove(old)
        if val is None and not at:
            return
        e = etree.Element(q(tag), **at)
        if val is not None:
            e.set("val", val)
        i = next((i for i, k in enumerate(font) if local(k) in FONT and FONT.index(local(k)) > FONT.index(tag)), len(font))
        font.insert(i, e)

    def _font_patch(self, font, p: dict):
        for k, t in (("b", "b"), ("i", "i"), ("strike", "strike")):
            if k in p:
                self._set(font, t, None)
                if p[k]:
                    font.insert(next((i for i, x in enumerate(font) if local(x) in FONT and FONT.index(local(x)) > FONT.index(t)), len(font)), etree.Element(q(t)))
        if "u" in p:
            self._set(font, "u", None)
            if p["u"]:
                self._set(font, "u", "single")
        if p.get("size"):
            self._set(font, "sz", f"{min(max(float(p['size']), 1), 409):g}")
        if p.get("font"):
            self._set(font, "name", str(p["font"])[:60])
            for t in ("scheme", "charset", "family"):
                self._set(font, t, None)
        if "color" in p:
            self._set(font, "color", None, **({"rgb": "FF" + hexcolour(p["color"])} if p["color"] else {}))

    @staticmethod
    def _fill_of(colour, dxf: bool = False):
        f = etree.Element(q("fill"))
        p = etree.SubElement(f, q("patternFill"))
        if not colour:
            p.set("patternType", "none")
        elif dxf:
            etree.SubElement(p, q("bgColor"), rgb="FF" + hexcolour(colour))
        else:
            p.set("patternType", "solid")
            etree.SubElement(p, q("fgColor"), rgb="FF" + hexcolour(colour))
            etree.SubElement(p, q("bgColor"), indexed="64")
        return f

    def xf(self, base: int, patch: dict) -> int:
        """The look `base` with changes: b i u strike color fill font size num h v wrap indent border {left right top bottom: line or null}."""
        base = base if 0 <= base < len(self.xfs) else 0
        key = f"{base}|{json.dumps(patch, sort_keys=True)}"
        if key in self._made:
            return self._made[key]
        if bad := set(patch) - PATCH:
            raise EditError(f"不认识这个格式：{', '.join(sorted(bad))} | This format is not known: {', '.join(sorted(bad))}")
        x = copy.deepcopy(self.xfs[base])
        x.tail = None
        if any(k in patch for k in ("b", "i", "u", "strike", "color", "font", "size")):
            fo = copy.deepcopy(self.fonts[int(x.get("fontId") or 0)])
            fo.tail = None
            self._font_patch(fo, patch)
            x.set("fontId", str(self._add(self.fonts, fo)))
            x.set("applyFont", "1")
        if "fill" in patch:
            x.set("fillId", str(self._add(self.fills, self._fill_of(patch["fill"]))) if patch["fill"] else "0")
            x.set("applyFill", "1")
        if "num" in patch:
            x.set("numFmtId", str(self.num_id(str(patch["num"]))))
            x.set("applyNumberFormat", "1")
        if patch.get("border") is not None:
            old = self.borders[int(x.get("borderId") or 0)]
            bo = etree.Element(q("border"))
            for s in (*SIDES, "diagonal"):
                k = old.find(q(s))
                e = copy.deepcopy(k) if k is not None else etree.Element(q(s))
                e.tail = None
                if s in patch["border"]:
                    line = patch["border"][s]
                    e = etree.Element(q(s))
                    if line:
                        if line not in LINES:
                            raise EditError(f"没有这种边框：{line} | There is no such border: {line}")
                        e.set("style", line)
                        etree.SubElement(e, q("color"), **({"rgb": "FF" + hexcolour(patch["border_color"])} if patch.get("border_color") else {"auto": "1"}))
                bo.append(e)
            x.set("borderId", str(self._add(self.borders, bo)))
            x.set("applyBorder", "1")
        if any(k in patch for k in ("h", "v", "wrap", "indent")):
            a = x.find(q("alignment"))
            if a is None:
                a = etree.Element(q("alignment"))
                x.insert(0, a)
            for k, t, ok in (("h", "horizontal", ("left", "center", "right", "justify", "fill", "centerContinuous", "distributed")), ("v", "vertical", ("top", "center", "bottom", "justify"))):
                if k in patch:
                    if patch[k] and patch[k] not in ok:
                        raise EditError(f"没有这种对齐：{patch[k]} | There is no such alignment: {patch[k]}")
                    if patch[k]:
                        a.set(t, patch[k])
                    else:
                        a.attrib.pop(t, None)
            if "wrap" in patch:
                a.set("wrapText", "1" if patch["wrap"] else "0")
            if "indent" in patch:
                a.set("indent", str(min(max(int(patch["indent"] or 0), 0), 15)))
            x.set("applyAlignment", "1")
        i = self._made[key] = self._add(self.xfs, x)
        return i

    def add_dxf(self, patch: dict) -> int:
        """A look for a rule: b i color fill."""
        d = etree.Element(q("dxf"))
        if any(k in patch for k in ("b", "i", "u", "strike", "color")):
            f = etree.SubElement(d, q("font"))
            self._font_patch(f, {k: v for k, v in patch.items() if k in ("b", "i", "u", "strike", "color")})
        if patch.get("fill"):
            d.append(self._fill_of(patch["fill"], True))
        if not len(d):
            raise EditError("请说要用什么颜色 | Say which colour to use")
        return self._add(self._top("dxfs"), d)


def _mix(a: str, b: str, t: float) -> str:
    return "#" + "".join(f"{round(int(a[k:k + 2], 16) * t + int(b[k:k + 2], 16) * (1 - t)):02X}" for k in (1, 3, 5))
