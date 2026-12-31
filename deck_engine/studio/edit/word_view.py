"""What the page draws of a Word file: HTML per block, with the styles, numbers and tables worked out the way Word does (docs/EDITORS.md).

Every `<p data-p>` is one paragraph of word_flat.paragraphs, in the same order; its letters and `data-c` marks are the string of
word_flat.pieces. A thing that cannot be drawn is shown as a named box, never left out."""
from __future__ import annotations

import re
import zlib
from html import escape

from lxml import etree

from . import word_flat as F
from .word_flat import NS, PPR, RPR, SECT, TBL, TC, TR, VAL, P, q

CJK = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]")
SONG, HEI = '"SimSun","Songti SC","Noto Serif CJK SC",serif', '"SimHei","Heiti SC","Noto Sans CJK SC",sans-serif'
FALL = {"宋体": SONG, "SimSun": SONG, "新宋体": SONG, "NSimSun": SONG, "仿宋": '"FangSong","STFangsong",' + SONG, "仿宋_GB2312": '"FangSong","STFangsong",' + SONG, "FangSong": '"STFangsong",' + SONG,
        "楷体": '"KaiTi","STKaiti",' + SONG, "楷体_GB2312": '"KaiTi","STKaiti",' + SONG, "KaiTi": '"STKaiti",' + SONG, "方正小标宋简体": SONG, "方正小标宋_GBK": SONG,
        "黑体": HEI, "SimHei": HEI, "微软雅黑": '"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif', "Microsoft YaHei": '"PingFang SC","Noto Sans CJK SC",sans-serif',
        "等线": '"DengXian","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif', "DengXian": '"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif',
        "Times New Roman": '"Liberation Serif"', "Cambria": '"Caladea",Georgia', "Calibri": '"Carlito","Segoe UI",Arial', "Arial": '"Liberation Sans",Helvetica', "Courier New": '"Liberation Mono",monospace'}
SERIF = re.compile(r"times|serif|georgia|cambria|garamond|song|ming|宋|明|楷|仿", re.I)
TALL = {"Calibri": 1.22, "Cambria": 1.17, "Times New Roman": 1.15, "Arial": 1.15, "Segoe UI": 1.33, "微软雅黑": 1.32, "Microsoft YaHei": 1.32, "Verdana": 1.22, "Georgia": 1.14, "Consolas": 1.17}
HILITE = {"yellow": "#ffff00", "green": "#00ff00", "cyan": "#00ffff", "magenta": "#ff00ff", "blue": "#0000ff", "red": "#ff0000", "darkBlue": "#000080", "darkCyan": "#008080", "darkGreen": "#008000",
          "darkMagenta": "#800080", "darkRed": "#800000", "darkYellow": "#808000", "darkGray": "#808080", "lightGray": "#c0c0c0", "black": "#000000", "white": "#ffffff"}
LINE = {"nil": None, "none": None, "single": "solid", "thick": "solid", "double": "double", "dotted": "dotted", "dashed": "dashed", "dashSmallGap": "dashed", "dotDash": "dashed", "dotDotDash": "dashed",
        "thinThickSmallGap": "double", "thickThinSmallGap": "double", "triple": "double", "wave": "solid"}
BULLET = {"\uf0b7": "\u2022", "\uf0a7": "\u25aa", "\uf0d8": "\u27a2", "\uf0fc": "\u2713", "\uf0a8": "\u25fb", "\uf06e": "\u25a0", "\uf06c": "\u25cf", "\uf076": "\u2756", "\uf075": "\u25c6", "\uf0e8": "\u21e8", "\uf09f": "\u2022", "o": "\u25cb"}
A, WP, C, V, WPS, PIC, M = (f"{{{NS[k]}}}" for k in ("a", "wp", "c", "v", "wps", "pic", "m"))


def _w(name: str) -> str:
    return q("w:" + name)


def _n(s, d=0.0) -> float:
    try:
        return float(re.sub(r"[a-z%]+$", "", str(s)))
    except ValueError:
        return d


def pt(tw) -> float:
    return round(_n(tw) / 20, 2)


def _val(n, name, d=None):
    c = n.find(_w(name)) if n is not None else None
    return c.get(VAL, d) if c is not None else d


def _on(n, name) -> bool | None:
    c = n.find(_w(name))
    return None if c is None else c.get(VAL, "1") not in ("0", "false", "off", "none")


def _color(v, shade=None) -> str | None:
    return "#" + v.lower() if v and re.fullmatch(r"[0-9A-Fa-f]{6}", v) else None


def _out(b) -> float:
    """How far a border at the side stands from the text."""
    return b[1] + float(b[0].partition("pt")[0]) if b else 0.0


def dark(c: str | None) -> bool:
    """On such a ground Word writes automatic text white."""
    if not c or len(c) != 7:
        return False
    v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2] <= .18


def attr(s) -> str:
    return escape(str(s), quote=True)


# ------------------------------------------------------------------ numbers of lists

def _zh(n: int, legal=False) -> str:
    d, u = ("零壹贰叁肆伍陆柒捌玖", ["", "拾", "佰", "仟"]) if legal else ("零一二三四五六七八九", ["", "十", "百", "千"])
    if not 0 < n < 10000:
        return str(n)
    s = "".join((d[int(c)] + u[len(str(n)) - 1 - i]) if c != "0" else d[0] for i, c in enumerate(str(n)))
    s = re.sub(d[0] + "+", d[0], s).rstrip(d[0])
    return s[1:] if not legal and s.startswith("一十") else s


def _roman(n: int) -> str:
    out = ""
    for v, s in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        out, n = out + s * (n // v), n % v
    return out


def number(n: int, fmt: str) -> str:
    if fmt in ("lowerLetter", "upperLetter"):
        s = chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1) if n > 0 else ""
        return s if fmt == "lowerLetter" else s.upper()
    if fmt in ("lowerRoman", "upperRoman"):
        return _roman(n).lower() if fmt == "lowerRoman" else _roman(n)
    if fmt in ("chineseCounting", "chineseCountingThousand", "japaneseCounting", "taiwaneseCounting", "taiwaneseCountingThousand", "ideographDigital"):
        return _zh(n)
    if fmt in ("chineseLegalSimplified", "ideographLegalTraditional"):
        return _zh(n, True)
    if fmt == "ideographTraditional" and 0 < n < 11:
        return "甲乙丙丁戊己庚辛壬癸"[n - 1]
    if fmt.startswith("decimalEnclosedCircle") and 0 < n < 21:
        return chr(0x245F + n)
    if fmt == "decimalZero":
        return f"{n:02d}"
    if fmt == "ordinal":
        return str(n) + ("th" if 10 < n % 100 < 14 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))
    return "" if fmt == "none" else str(n)


class Lists:
    def __init__(self, root, styles):
        self.abs, self.num, self.at, self.seen = {}, {}, {}, set()
        if root is None:
            return
        link = {}
        for a in root.findall(_w("abstractNum")):
            i = a.get(_w("abstractNumId"))
            self.abs[i] = {int(v.get(_w("ilvl"), 0)): v for v in a.findall(_w("lvl"))}
            if (s := _val(a, "styleLink")):
                link[s] = i
        for a in root.findall(_w("abstractNum")):                      # a list that only names a list style
            if (s := _val(a, "numStyleLink")) and s in link:
                self.abs[a.get(_w("abstractNumId"))] = self.abs[link[s]]
        for n in root.findall(_w("num")):
            over = {}
            for o in n.findall(_w("lvlOverride")):
                over[int(o.get(_w("ilvl"), 0))] = (_val(o, "startOverride"), o.find(_w("lvl")))
            self.num[n.get(_w("numId"))] = (_val(n, "abstractNumId"), over)

    def level(self, num: str, lv: int):
        a, over = self.num.get(num, (None, {}))
        o = over.get(lv, (None, None))[1]
        return o if o is not None else self.abs.get(a, {}).get(lv)

    def kind(self, num: str, lv: int) -> str:
        x = self.level(num, lv)
        return "bullet" if x is not None and _val(x, "numFmt") == "bullet" else "number"

    def next(self, num: str, lv: int) -> str:
        """The number of the next paragraph of this list, counted as Word counts: one count per list definition."""
        a, over = self.num[num]
        at = self.at.setdefault(a, {})
        for k, (s, _) in over.items():
            if s is not None and (num, k) not in self.seen:
                self.seen.add((num, k))
                at[k] = int(_n(s, 1)) - 1
        x = self.level(num, lv)
        if x is None:
            return ""
        at[lv] = at.get(lv, int(_n(_val(x, "start", "1"), 1)) - 1) + 1
        for k in [k for k in at if k > lv]:
            r = self.level(num, k)
            if r is None or _val(r, "lvlRestart") != "0":
                del at[k]
        fmt, text = _val(x, "numFmt", "decimal"), _val(x, "lvlText", "") or ""
        if fmt == "bullet":
            return BULLET.get(text, "\u2022" if text[:1] >= "\ue000" and text[:1] <= "\uf8ff" else text)
        legal = _on(x, "isLgl")

        def one(m):
            k = int(m[1]) - 1
            y = self.level(num, k)
            f = "decimal" if legal else _val(y, "numFmt", "decimal") if y is not None else "decimal"
            return number(at.get(k, int(_n(_val(y, "start", "1"), 1))), f)
        return re.sub(r"%(\d)", one, text)


# ------------------------------------------------------------------ styles

TOGGLES = ("b", "i", "caps", "smallCaps", "strike", "dstrike", "vanish")


class Styles:
    def __init__(self, doc: F.Doc):
        self.doc, self.by, self.css, self._chain, self._rc = doc, {}, {}, {}, {}
        root = doc.xml(n) if (n := doc.by_type("styles")) else None
        th = doc.xml(n) if (n := doc.by_type("theme")) else None
        self.fonts, self.colors = {}, {}
        sett = doc.xml(n) if (n := doc.by_type("settings")) else None
        self.larger = sett is None or sett.find(f"{_w('compat')}/{_w('doNotUseHTMLParagraphAutoSpacing')}") is None
        if th is not None:
            for k in ("major", "minor"):
                f = th.find(f".//{A}{k}Font")
                if f is not None:
                    ea = f.find(A + "ea").get("typeface") if f.find(A + "ea") is not None else ""
                    self.fonts[k] = (f.find(A + "latin").get("typeface"), ea or next((x.get("typeface") for x in f.findall(A + "font") if x.get("script") == "Hans"), ""))
            for c in th.find(f".//{A}clrScheme") if th.find(f".//{A}clrScheme") is not None else ():
                self.colors[etree.QName(c).localname] = next((x.get("val") if x.tag == A + "srgbClr" else x.get("lastClr") for x in c), None)
        d = root.find(_w("docDefaults")) if root is not None else None
        self.r0 = self.rprops(d.find(f"{_w('rPrDefault')}/{RPR}") if d is not None else None)
        self.p0 = self.pprops(d.find(f"{_w('pPrDefault')}/{PPR}") if d is not None else None)
        self.default = {}
        for s in root.findall(_w("style")) if root is not None else ():
            i, ty = s.get(_w("styleId")), s.get(_w("type"), "paragraph")
            self.by[i] = {"id": i, "type": ty, "name": _val(s, "name", i), "based": _val(s, "basedOn"), "next": _val(s, "next"), "el": s, "hidden": s.find(_w("semiHidden")) is not None}
            if s.get(_w("default")) in ("1", "true"):
                self.default[ty] = i

    def color(self, n, key="val", theme="themeColor", tint="themeTint", shade="themeShade") -> str | None:
        t = n.get(_w(theme))
        if t:
            t = {"text1": "dk1", "dark1": "dk1", "background1": "lt1", "light1": "lt1", "text2": "dk2", "dark2": "dk2", "background2": "lt2", "light2": "lt2", "hyperlink": "hlink", "followedHyperlink": "folHlink"}.get(t, t)
            v = self.colors.get(t)
            if v:
                c = [int(v[i:i + 2], 16) for i in (0, 2, 4)]
                if n.get(_w(tint)):
                    k = int(n.get(_w(tint)), 16) / 255
                    c = [round(255 - (255 - x) * k) for x in c]
                if n.get(_w(shade)):
                    k = int(n.get(_w(shade)), 16) / 255
                    c = [round(x * k) for x in c]
                return "#{:02x}{:02x}{:02x}".format(*c)
        return _color(n.get(_w(key)))

    def fill(self, pr) -> str | None:
        s = pr.find(_w("shd")) if pr is not None else None
        if s is None:
            return None
        f = self.color(s, "fill", "themeFill", "themeFillTint", "themeFillShade")
        if (m := re.fullmatch(r"pct(\d+)", s.get(VAL) or "")) and not f:
            g = round(255 - 2.55 * int(m[1]))
            return f"#{g:02x}{g:02x}{g:02x}"
        return (_color(s.get(_w("color"))) or "#000000") if s.get(VAL) == "solid" else f

    def rprops(self, r) -> dict:
        o: dict = {}
        for c in r if r is not None else ():
            t = c.tag.rpartition("}")[2] if isinstance(c.tag, str) else ""
            v = c.get(VAL)
            if t in TOGGLES:
                o[t] = v not in ("0", "false", "off")
            elif t == "rFonts":
                for k, names, th in (("ascii", ("ascii", "hAnsi"), ("asciiTheme", "hAnsiTheme")), ("ea", ("eastAsia",), ("eastAsiaTheme",))):
                    if (tv := next((c.get(_w(x)) for x in th if c.get(_w(x))), None)):
                        f = self.fonts.get("major" if tv.startswith("major") else "minor", ("", ""))[1 if k == "ea" else 0]
                        if f:
                            o[k] = f
                    elif (fv := next((c.get(_w(x)) for x in names if c.get(_w(x))), None)):
                        o[k] = fv
            elif t == "color":
                o["color"] = self.color(c)
            elif t == "sz":
                o["sz"] = _n(v, 20) / 2
            elif t == "u":
                o["u"] = v or "single"
                if (cc := self.color(c, "color")):
                    o["uc"] = cc
            elif t == "highlight":
                o["hi"] = HILITE.get(v)
            elif t == "shd":
                o["shd"] = self.fill(r)
            elif t == "vertAlign":
                o["va"] = v
            elif t == "spacing":
                o["ls"] = pt(v)
            elif t == "position":
                o["pos"] = _n(v) / 2
            elif t == "bdr":
                o["bdr"] = self.line(c)
            elif t == "em":
                o["em"] = v
        return o

    def pprops(self, x) -> dict:
        o: dict = {}
        for c in x if x is not None else ():
            t = c.tag.rpartition("}")[2] if isinstance(c.tag, str) else ""
            v = c.get(VAL)
            if t == "jc":
                o["jc"] = v
            elif t == "spacing":
                for k in ("before", "after", "line", "lineRule", "beforeLines", "afterLines", "beforeAutospacing", "afterAutospacing"):
                    if (y := c.get(_w(k))) is not None:
                        o[k] = y
                if c.get(_w("line")) and not c.get(_w("lineRule")):
                    o["lineRule"] = "auto"
            elif t == "ind":
                for a, b in (("left", "left"), ("start", "left"), ("right", "right"), ("end", "right"), ("firstLine", "first"), ("firstLineChars", "firstC"), ("leftChars", "leftC"), ("rightChars", "rightC"), ("hangingChars", "hangC")):
                    if (y := c.get(_w(a))) is not None:
                        o[b] = _n(y)
                if c.get(_w("hanging")) is not None:
                    o["first"] = -_n(c.get(_w("hanging")))
                    o.pop("firstC", None)
            elif t == "shd":
                o["shd"] = self.fill(x)
            elif t == "pBdr":
                o["bdr"] = {**o.get("bdr", {}), **{e.tag.rpartition("}")[2]: (self.line(e), _n(e.get(_w("space")), 1)) for e in c}}
            elif t == "tabs":
                have = dict(o.get("tabs", ()))
                for e in c:
                    k = pt(e.get(_w("pos")))
                    if e.get(VAL) == "clear":
                        have.pop(k, None)
                    else:
                        have[k] = (e.get(VAL) or "left", e.get(_w("leader")) or "")
                o["tabs"] = tuple(sorted(have.items()))
            elif t == "numPr":
                if (y := _val(c, "numId")) is not None:
                    o["num"] = y
                if (y := _val(c, "ilvl")) is not None:
                    o["lvl"] = int(_n(y))
            elif t in ("pageBreakBefore", "contextualSpacing", "keepNext", "bidi"):
                o[t] = v not in ("0", "false", "off")
            elif t == "snapToGrid":
                o["grid"] = v not in ("0", "false", "off")
            elif t == "outlineLvl":
                o["out"] = int(_n(v, 9))
        return o

    def line(self, b) -> str | None:
        """A border as CSS, or None when there is none."""
        k = LINE.get(b.get(VAL) or "", "solid")
        if not k:
            return None
        w = max(_n(b.get(_w("sz")), 4) / 8, .5) * (3 if k == "double" else 1)
        return f"{w:g}pt {k} {self.color(b, 'color') or '#000'}"

    def chain(self, sid: str | None) -> list[dict]:
        if sid not in self._chain:
            out, s, seen = [], sid, set()
            while s and s in self.by and s not in seen:
                seen.add(s)
                out.append(self.by[s])
                s = self.by[s]["based"]
            self._chain[sid] = out[::-1]
        return self._chain[sid]

    def style(self, sid: str | None, what: str) -> dict:
        """The properties a style comes to with the styles it is based on. what: r or p."""
        key = (sid, what)
        if key not in self._rc:
            o: dict = {}
            for s in self.chain(sid):
                if what == "r":
                    o.update(self.rprops(s["el"].find(RPR)))
                else:
                    x = self.pprops(s["el"].find(PPR))
                    if "bdr" in x:
                        x["bdr"] = {**o.get("bdr", {}), **x["bdr"]}
                    if "tabs" in x:
                        x["tabs"] = tuple(sorted({**dict(o.get("tabs", ())), **dict(x["tabs"])}.items()))
                    if "num" in x:
                        x["numby"] = s["id"]
                    o.update(x)
            self._rc[key] = o
        return self._rc[key]

    def list(self) -> list[dict]:
        out = []
        for s in self.by.values():
            if s["type"] != "paragraph" or s["hidden"]:
                continue
            r = {**self.r0, **self.style(s["id"], "r")}
            out.append({"id": s["id"], "name": s["name"], "default": s["id"] == self.default.get("paragraph"), "size": r.get("sz", 10), "bold": bool(r.get("b")), "color": r.get("color")})
        return out

    # ---- CSS

    def cls(self, prefix: str, css: str) -> str:
        """The class for a set of rules. Its name comes from the rules, so a block that did not change has the same HTML after a step."""
        if not css:
            return ""
        k = zlib.crc32(css.encode())
        n = f"{prefix}{k:x}"
        while self.css.setdefault(n, css) != css:
            k += 1
            n = f"{prefix}{k:x}"
        return n

    @staticmethod
    def family(r: dict) -> str:
        a, e = r.get("ascii") or "Times New Roman", r.get("ea") or ""
        out = [f'"{a}"'] + ([FALL[a]] if a in FALL else [])
        if e and e != a:
            out += [f'"{e}"'] + ([FALL[e]] if e in FALL else [])
        out.append(SONG if SERIF.search(e or a) else '"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif')
        return ",".join(re.sub(r'[<>;{}]', "", x) for x in out)

    def rcss(self, r: dict, full: bool = True) -> dict[str, str]:
        sz = r.get("sz", 10)
        o = {"font-family": self.family(r), "font-size": f"{sz:g}pt", "color": r.get("color") or ("#fff" if dark(r.get("hi") or r.get("shd")) else r.get("auto")) or "#000", "font-weight": "700" if r.get("b") else "400",
             "font-style": "italic" if r.get("i") else "normal", "letter-spacing": f"{r['ls']:g}pt" if r.get("ls") else "normal"}
        if full:
            dec = [w for w, on in (("underline", r.get("u") and r["u"] != "none"), ("line-through", r.get("strike") or r.get("dstrike"))) if on]
            if dec:
                kind = {"double": " double", "dotted": " dotted", "dash": " dashed", "wave": " wavy"}.get(r.get("u") or "", "")
                o["text-decoration"] = " ".join(dec) + kind + (f" {r['uc']}" if r.get("uc") else "")
            if r.get("caps"):
                o["text-transform"] = "uppercase"
            if r.get("smallCaps"):
                o["font-variant"] = "small-caps"
            if (bg := r.get("hi") or r.get("shd")):
                o["background"] = bg
            if r.get("bdr"):
                o["border"] = r["bdr"]
            if r.get("va") in ("superscript", "subscript"):
                o["vertical-align"], o["font-size"] = "super" if r["va"] == "superscript" else "sub", f"{sz * .65:g}pt"
            elif r.get("pos"):
                o["vertical-align"] = f"{r['pos']:g}pt"
            if r.get("vanish"):
                o["opacity"], o["border-bottom"] = ".55", "1px dotted #888"
            if r.get("em") and r["em"] != "none":
                o["text-emphasis"], o["text-emphasis-position"] = "filled dot", "under right"
        return o


def css_text(o: dict) -> str:
    return ";".join(f"{k}:{v}" for k, v in o.items())


# ------------------------------------------------------------------ blocks

COND = {"firstRow": 0x20, "lastRow": 0x40, "firstColumn": 0x80, "lastColumn": 0x100, "noHBand": 0x200, "noVBand": 0x400}


class View:
    """HTML of one part. The main document counts its paragraphs (data-p); headers, notes and text boxes are drawn without a count."""

    def __init__(self, doc: F.Doc, st: Styles, lists: Lists, part: str, pic: str, count: bool = True):
        self.doc, self.st, self.lists, self.part, self.pic, self.count = doc, st, lists, part, pic, count
        self.n, self.rels, self.grid, self.cm, self.revs, self.notes, self.odd = 0, doc.rels(part), 0.0, [], [], [], []
        self.prev: tuple | None = None                       # the paragraph just above: its space after, its style, does it keep that style together

    # ---- text

    def _run_css(self, ps: str | None, extra: tuple, run, kind="r") -> str:
        r = run.find(RPR) if run is not None and run.tag != RPR else run
        key = (ps, extra, etree.tostring(r) if r is not None else b"", kind)
        c = self.st._rc.get(key)
        if c is None:
            base = {**self.st.r0, **dict(extra), **self.st.style(ps, "r")}
            rs = self.st.style(_val(r, "rStyle"), "r") if r is not None and _val(r, "rStyle") else {}
            eff = {**base, **rs}
            for t in TOGGLES:
                if rs.get(t) and base.get(t) and self.st.style(ps, "r").get(t):       # bold in a style on bold in a style is not bold
                    eff[t] = False
            eff.update(self.st.rprops(r))
            p = self.st.rcss(base, False)
            c = (self.st.cls("r", css_text({k: v for k, v in self.st.rcss(eff).items() if p.get(k) != v})), eff)
            self.st._rc[key] = c
        return c

    def text(self, p, ps: str | None, extra: tuple) -> tuple[str, dict]:
        """The inside of a paragraph and what is known of it: biggest size, breaks, the class for text in an empty one."""
        out, info, last = [], {"sz": 0.0, "tall": 0.0, "lead": False, "tab": False}, None
        xs, head = F.pieces(p), []
        seen = False
        for k, x in enumerate(xs):
            if x.kind == "zero":
                t = x.el.tag
                i = x.el.get(_w("id"))
                if t == _w("commentRangeStart"):
                    self.cm.append(i)
                elif t == _w("commentRangeEnd") and i in self.cm:
                    self.cm.remove(i)
                elif t == _w("bookmarkStart") and not (x.el.get(_w("name")) or "").startswith("_GoBack"):
                    out.append(f'<a class="bm" data-z id="b-{attr(x.el.get(_w("name")))}"></a>')
                elif t == _w("commentReference"):
                    out.append(f'<span class="cmr" data-z data-cm="{attr(i)}" contenteditable="false"></span>')
                last = None
                continue
            cls, eff = self._run_css(ps, extra, x.run)
            open_, close = "", ""
            for b in x.box:
                if b.tag == F.LINK:
                    href = self.rels.get(b.get(q("r:id")), ("", "", True))[1] or ("#b-" + b.get(_w("anchor")) if b.get(_w("anchor")) else "")
                    open_, close = open_ + f'<a href="{attr(href if re.match(r"(https?:|mailto:|#)", href) else "")}" title="{attr(href.replace("#b-", "#"))}">', "</a>" + close
                elif b.tag in (F.INS, F.DEL, F.MFROM, F.MTO):
                    i = self.rev(b)
                    tag = "ins" if b.tag in (F.INS, F.MTO) else "del"
                    open_ += f'<{tag} data-rev="{i}"' + (' data-z contenteditable="false">' if tag == "del" else ">")
                    close = f"</{tag}>" + close
            if x.kind not in ("dead",):
                seen = True
                if x.text.strip() or x.kind == "t":
                    sz = eff.get("sz", 10)
                    cj = CJK.search(x.text)
                    tall = 1.3 if cj and (eff.get("ea") or "") not in TALL else TALL.get((eff.get("ea") if cj else eff.get("ascii")) or "", 1.17)
                    info["sz"], info["tall"] = max(info["sz"], sz), max(info["tall"], sz * tall)
            c = " ".join(z for z in (cls, "cm" if self.cm else "", "fld" if x.field and x.field.instr.strip() and "HYPERLINK" not in x.field.instr and "TOC" not in x.field.instr else "") if z)
            a = f' class="{c}"' if c else ""
            if self.cm:
                a += f' data-cm="{attr(" ".join(self.cm))}"'
            if x.kind in ("t", "dead"):
                code = (x.field.instr.split() or [""])[0].upper() if x.field else ""
                if not self.count and code in ("PAGE", "NUMPAGES", "SECTIONPAGES"):
                    a += f' data-f="{code}"'
                s = escape(x.text, quote=False).replace("\u200b", '<span data-c="8203" contenteditable="false"></span>')
                new = (open_, close, a)
                if last == new and out[-1].endswith("</span>" + close):
                    out[-1] = out[-1][:-len("</span>" + close)] + s + "</span>" + close
                else:
                    out.append(f"{open_}<span{a}>{s}</span>{close}")
                last = new
                continue
            last = None
            if x.kind == "tab":
                info["tab"] = True
                h = f'<span data-c="9" class="tab {c}" contenteditable="false"></span>'
            elif x.kind == "br":
                h = '<br data-c="10">'
            elif x.kind == "page":
                info["brk"] = True
                info["lead"] = info["lead"] or not any(y.kind not in ("zero", "dead", "page") for y in xs[:k])
                info["after"] = any(y.kind not in ("zero", "dead", "page") and y.text for y in xs[k + 1:])
                h = '<span data-c="12" class="brk" contenteditable="false"></span>'
            elif x.kind == "char":
                h = f'<span data-c="{ord(x.text)}"{a} contenteditable="false">{"&#8209;" if x.text == chr(0x2011) else ""}</span>'
            elif x.kind == "sym":
                ch = x.el.get(_w("char")) or ""
                h = f'<span data-c="65532"{a} contenteditable="false">{BULLET.get(chr(int(ch, 16)) if re.fullmatch("[0-9A-Fa-f]{4}", ch) else "", chr(9642))}</span>'
            elif x.kind == "note":
                h = self.note(x, a)
            elif x.kind == "math":
                h = f'<span data-c="65532" class="math" contenteditable="false"><math>{"".join(mathml(m) for m in (x.el if x.el.tag.endswith("Para") else [x.el]))}</math></span>'
            else:
                h = self.obj(x)
                if "float:" in h[:200] and any(y.text for y in xs[:k] if y.kind not in ("zero", "dead")):       # the text runs beside it from the first line on: drawn in front, its place in the text is a mark
                    head.append(h.replace('data-c="65532" class="ob"', f'data-z data-m="{len(head)}" class="ob"', 1))
                    h = '<span data-c="65532" class="obm" contenteditable="false"></span>'
            if (k + 1 == len(xs) or all(y.kind == "zero" for y in xs[k + 1:]) or xs[k + 1].kind not in ("t",)) and x.kind != "br":
                h += "\u200b"                          # a place for the caret after a thing that is not text
            out.append(open_ + h + close)
        body = "".join(head + out)
        if not seen or (xs and [y for y in xs if y.kind not in ("zero", "dead")][-1:] and [y for y in xs if y.kind not in ("zero", "dead")][-1].kind == "br"):
            body += '<br class="e">'
        return body, info

    def rev(self, n) -> int:
        """A tracked change; neighbours of one person, time and kind are one change, as Word shows them."""
        key = (n.tag, n.get(_w("author")), (n.get(_w("date")) or "")[:16])
        if self.revs and self.revs[-1]["key"] == key and (self.revs[-1]["last"] is n or n.getprevious() is self.revs[-1]["last"]):
            self.revs[-1]["last"] = n
        else:
            self.revs.append({"key": key, "last": n, "p": self.n - 1, "els": []})
        self.revs[-1]["els"].append(n)
        return len(self.revs) - 1

    def note(self, x, a) -> str:
        kind = "f" if "footnote" in x.el.tag else "e"
        if x.el.tag.endswith("Ref"):
            return f'<sup data-c="65532" data-noteno contenteditable="false"{a}></sup>'
        i = x.el.get(_w("id"))
        if (kind, i) not in self.notes:
            self.notes.append((kind, i))
        n = sum(1 for k, _ in self.notes[:self.notes.index((kind, i)) + 1] if k == kind)
        return f'<sup data-c="65532" class="fn" data-{kind}n="{attr(i)}" contenteditable="false">{number(n, "lowerRoman") if kind == "e" else n}</sup>'

    # ---- paragraph

    def _between(self, o: dict, ps: str | None) -> None:
        """Word shows the larger of the space after one paragraph and the space before the next, not both, unless the file asks for the old way."""
        ctx, a, boxed = bool(o.get("contextualSpacing")), self._gap(o, "after"), self._boxed(o)
        if self.prev:
            pa, pps, pctx, pboxed = self.prev
            pa = 0 if pctx and pps == ps else pa
            b = 0 if ctx and pps == ps else self._gap(o, "before")
            top = max(0, b - pa) if self.st.larger else b
            o["top"] = top + pa if boxed and pboxed else top             # two margins in a row count once in CSS
        self.prev = (a, ps, ctx, boxed)

    @staticmethod
    def _boxed(o: dict) -> bool:
        """With a border or a colour the space is outside of it."""
        return bool(o.get("shd") or any(v[0] for v in o.get("bdr", {}).values()))

    def _gap(self, o: dict, k: str) -> float:
        return 14 if o.get(k + "Autospacing") == "1" else _n(o[k + "Lines"]) / 100 * (self.grid or 12) if _n(o.get(k + "Lines")) else pt(o.get(k, 0))

    def para(self, p, table: dict | None = None) -> str:
        i, self.n = self.n, self.n + 1
        st, ppr = self.st, p.find(PPR)
        ps = _val(ppr, "pStyle") if ppr is not None else None
        if ps not in st.by:
            ps = st.default.get("paragraph")
        extra = tuple(sorted((table or {}).get("r", {}).items(), key=lambda z: z[0]))
        direct = st.pprops(ppr)
        o = {**st.p0, **(table or {}).get("p", {}), **st.style(ps, "p")}
        num, lvl = direct.get("num", o.get("num")), direct.get("lvl", o.get("lvl", 0))
        if num in (None, "0") or self.lists.level(num, lvl) is None:
            num = None
        if num and "lvl" not in direct and "lvl" not in o and o.get("numby"):
            lvl = next((k for k in range(9) if (y := self.lists.level(num, k)) is not None and _val(y, "pStyle") == o["numby"]), 0)
        lx = self.lists.level(num, lvl) if num else None
        if lx is not None:
            li = st.pprops(lx.find(PPR))
            own = st.style(ps, "p") if "num" not in direct else {}
            o.update({k: v for k, v in li.items() if k not in own or own.get("numby") is None})
        for k in ("first", "left", "right"):
            if k in direct and k + "C" not in direct:
                o.pop(k + "C", None)
        if "bdr" in direct:
            direct["bdr"] = {**o.get("bdr", {}), **direct["bdr"]}
        if "tabs" in direct:
            direct["tabs"] = tuple(sorted({**dict(o.get("tabs", ())), **dict(direct["tabs"])}.items()))
        o.update(direct)
        self._between(o, ps)
        body, info = self.text(p, ps, extra)
        mark = ppr.find(RPR) if ppr is not None else None
        rc, reff = self._run_css(ps, extra, mark)
        base = {**st.r0, **dict(extra), **st.style(ps, "r")}
        css = st.rcss(base, False)
        sz = info["sz"] or reff.get("sz", 10)
        css.update(self._space(o, sz, info["tall"] or sz * 1.2, base.get("sz", 10), bool(table)))
        cl = st.cls("p", css_text(css))
        a = f' data-p="{i}"' if self.count else ""
        a += f' class="{cl}"' + (f' data-s="{attr(ps)}"' if ps else "") + (f' data-rc="{rc}"' if rc else "")
        out = o.get("out", 9)
        if out < 9:
            a += f' role="heading" aria-level="{min(out + 1, 6)}" data-l="{out + 1}"'
        if lx is not None:
            t = self.lists.next(num, lvl)
            if t:
                nr = {**base, **st.rprops(mark), **st.rprops(lx.find(RPR))}
                nr.pop("u", None)
                nc = {k: v for k, v in st.rcss(nr).items() if css.get(k) != v and not (k == "font-family" and _val(lx, "numFmt") == "bullet")}
                hang = -min(o.get("first", 0), 0) / 20
                nc["min-width"] = f"{hang:g}pt" if hang else "0"
                if not hang and _val(lx, "suff", "tab") != "nothing":
                    nc["padding-right"] = ".35em"
                a += f' data-n="{attr(t)}"'
                cl2 = st.cls("n", css_text(nc))
                a = a.replace(f'class="{cl}"', f'class="{cl} {cl2}"', 1)
            a += f' data-li="{self.lists.kind(num, lvl)}" data-lv="{lvl}"'
        elif o.get("left"):
            a += f' data-in="{pt(o["left"]):g}"'
        if info["tab"] and o.get("tabs"):
            a += ' data-tabs="' + attr(";".join(f"{k:g},{v[0]},{v[1]}" for k, v in o["tabs"])) + '"'
        if info["tab"]:
            a += " data-tab"
        if o.get("pageBreakBefore") or info["lead"] and info.get("after"):
            a += " data-pb"
        elif info.get("brk"):
            a += " data-pa"
        if o.get("keepNext"):
            a += " data-kn"
        if o.get("contextualSpacing"):
            a += " data-ctx"
        if ppr is not None and ppr.find(SECT) is not None:
            a += " data-sect"
        if mark is not None and (mark.find(F.INS) is not None or mark.find(F.DEL) is not None):
            m = mark.find(F.DEL) if mark.find(F.DEL) is not None else mark.find(F.INS)
            body += f'<{"del" if m.tag == F.DEL else "ins"} data-rev="{self.rev(m)}" data-z contenteditable="false">\u00b6</{"del" if m.tag == F.DEL else "ins"}>'
        for m in p.iterfind(f".//{_w('rPrChange')}"):
            self.rev(m)
        if ppr is not None and ppr.find(_w("pPrChange")) is not None:
            self.rev(ppr.find(_w("pPrChange")))
        return f"<p{a}>{body}</p>"

    def _space(self, o: dict, sz: float, tall: float, em: float, in_table: bool) -> dict:
        c: dict = {}
        rule, line = o.get("lineRule", "auto"), _n(o.get("line"), 240)
        grid = self.grid if o.get("grid", True) and not in_table else 0
        one = -(-round(tall, 1) // grid) * grid if grid else tall
        lh = line / 20 if rule == "exact" else max(line / 20, one) if rule == "atLeast" else one * line / 240
        c["line-height"] = f"{lh:.1f}pt"
        b, a = o.get("top", self._gap(o, "before")), self._gap(o, "after")
        bd = {k: v for k, v in o.get("bdr", {}).items() if v[0]}
        kind = "margin" if self._boxed(o) else "padding"
        if b:
            c[f"{kind}-top"] = f"{b:g}pt"
        if a:
            c[f"{kind}-bottom"] = f"{a:g}pt"
        left, right = o["leftC"] / 100 * em if o.get("leftC") else pt(o.get("left", 0)), o["rightC"] / 100 * em if o.get("rightC") else pt(o.get("right", 0))
        first = o["firstC"] / 100 * em if o.get("firstC") else -o["hangC"] / 100 * em if o.get("hangC") else pt(o.get("first", 0))
        left -= _out(bd.get("left"))          # the line stands outside, the text keeps its edge
        right -= _out(bd.get("right"))
        if left:
            c["margin-left"] = f"{left:g}pt"
        if right:
            c["margin-right"] = f"{right:g}pt"
        if first:
            c["text-indent"] = f"{first:g}pt"
        for side, (ln, gap) in bd.items():
            if side in ("top", "bottom", "left", "right"):
                c[f"border-{side}"] = ln
                c[f"padding-{side}"] = f"{gap:g}pt"
        if o.get("shd"):
            c["background"] = o["shd"]
        j = {"both": "justify", "distribute": "justify", "center": "center", "right": "right", "end": "right"}.get(o.get("jc") or "")
        if o.get("bidi"):
            c["direction"] = "rtl"
        if j:
            c["text-align"] = j
            if o["jc"] == "distribute":
                c["text-align-last"] = "justify"
        return c

    # ---- tables

    def table(self, t) -> str:
        st, pr = self.st, t.find(_w("tblPr"))
        sid = _val(pr, "tblStyle") if pr is not None else None
        chain = [x["el"] for x in st.chain(sid if sid in st.by else st.default.get("table"))]
        look = pr.find(_w("tblLook")) if pr is not None else None
        bits = int(look.get(VAL) or "0", 16) if look is not None and re.fullmatch("[0-9A-Fa-f]+", look.get(VAL) or "") else 0x4A0 if look is None else 0
        on = {k: look.get(_w(k)) in ("1", "true") if look is not None and look.get(_w(k)) is not None else bool(bits & v) for k, v in COND.items()}
        borders, mar, whole_r, whole_p = {}, {"left": 5.4, "right": 5.4, "top": 0.0, "bottom": 0.0}, {}, {}
        fill = None
        for s in [*chain, None]:
            x = s.find(_w("tblPr")) if s is not None else pr
            if x is not None and (b := x.find(_w("tblBorders"))) is not None:
                borders.update({e.tag.rpartition("}")[2].replace("start", "left").replace("end", "right"): st.line(e) for e in b})
            if x is not None and (b := x.find(_w("tblCellMar"))) is not None:
                mar.update({e.tag.rpartition("}")[2].replace("start", "left").replace("end", "right"): pt(e.get(_w("w"))) for e in b})
            if s is not None:
                whole_r.update(st.rprops(s.find(RPR)))
                whole_p.update(st.pprops(s.find(PPR)))
                fill = st.fill(s.find(_w("tcPr"))) or fill
        cond: dict[str, list] = {}
        for s in chain:
            for c in s.findall(_w("tblStylePr")):
                cond.setdefault(c.get(_w("type")), []).append(c)
        grid = [pt(g.get(_w("w"))) for g in t.findall(f"{_w('tblGrid')}/{_w('gridCol')}")]
        rows = [r for r in _rows(t)]
        cells = [[(c, max(1, int(_n(_val(c.find(_w("tcPr")), "gridSpan"), 1))), _merge(c)) for c in _cells(r)] for r in rows]
        starts = []
        for r, cs in zip(rows, cells):
            k, row = int(_n(_val(r.find(_w("trPr")), "gridBefore"), 0)), []
            for _, span, _m in cs:
                row.append(k)
                k += span
            starts.append(row)
        ncol = max([len(grid), *(s[-1] + c[-1][1] for s, c in zip(starts, cells) if c)], default=1)
        width = pr.find(_w("tblW")) if pr is not None else None
        wt, wv = (width.get(_w("type")), _n(width.get(_w("w")))) if width is not None else ("auto", 0)
        if wt == "pct" and wv:
            w = f"{wv if '%' in (width.get(_w('w')) or '') else wv / 50:g}%"
        elif sum(grid) and len(grid) == ncol:
            w = f"{sum(grid):g}pt"
        else:
            w = f"{pt(wv):g}pt" if wt == "dxa" and wv else "auto"
        fixed = sum(grid) > 0 and len(grid) == ncol
        css = {"width": w, "table-layout": "fixed" if fixed or w == "100%" else "auto"}
        jc = _val(pr, "jc") if pr is not None else None
        if jc == "center":
            css["margin-left"] = css["margin-right"] = "auto"
        elif jc in ("right", "end"):
            css["margin-left"] = "auto"
        else:
            ind = pr.find(_w("tblInd")) if pr is not None else None
            css["margin-left"] = f"{(pt(ind.get(_w('w'))) if ind is not None else 0) - (mar['left'] if ind is None and wt != 'pct' else 0):g}pt"
        out = ["<colgroup>" + "".join(f'<col style="width:{g:g}pt">' for g in grid) + "</colgroup>"] if fixed else []
        for ri, (r, cs) in enumerate(zip(rows, cells)):
            trp = r.find(_w("trPr"))
            h = trp.find(_w("trHeight")) if trp is not None else None
            a = f' style="height:{pt(h.get(VAL)):g}pt"' if h is not None and h.get(VAL) else ""
            if trp is not None and _on(trp, "tblHeader"):
                a += " data-th"
            rv = next((x for x in (trp if trp is not None else ()) if x.tag in (F.INS, F.DEL)), None)
            if rv is not None:
                a += f' data-rev="{self.rev(rv)}" class="{"rins" if rv.tag == F.INS else "rdel"}"'
            tds = []
            if starts[ri] and starts[ri][0]:
                tds.append(f'<td class="gap" colspan="{starts[ri][0]}" contenteditable="false"></td>')
            for ci, (c, span, mg) in enumerate(cs):
                col, tcp = starts[ri][ci], c.find(_w("tcPr"))
                if mg == "continue" and any(s2 == col and m2 in ("restart", "continue") for s2, (_, _, m2) in zip(starts[ri - 1], cells[ri - 1])) and ri:
                    tds.append("<td hidden>" + self.blocks(c, {"r": {}, "p": {}}) + "</td>")
                    continue
                down = 1
                if mg:
                    while ri + down < len(rows) and any(s2 == col and m2 == "continue" for s2, (_, _, m2) in zip(starts[ri + down], cells[ri + down])):
                        down += 1
                hb, vb = (ri - on["firstRow"]) % 2, (col - on["firstColumn"]) % 2
                body = not (on["firstRow"] and ri == 0) and not (on["lastRow"] and ri == len(rows) - 1)
                use = ["wholeTable"] + ([("band1Horz", "band2Horz")[hb]] if not on["noHBand"] and body else []) + ([("band1Vert", "band2Vert")[vb]] if not on["noVBand"] else [])
                use += [k for k, z in (("firstCol", on["firstColumn"] and col == 0), ("lastCol", on["lastColumn"] and col + span >= ncol), ("firstRow", on["firstRow"] and ri == 0),
                                       ("lastRow", on["lastRow"] and ri == len(rows) - 1)) if z]
                rr, pp, bg = dict(whole_r), dict(whole_p), fill
                b = {"top": borders.get("top" if ri == 0 else "insideH"), "bottom": borders.get("bottom" if ri + down == len(rows) else "insideH"),
                     "left": borders.get("left" if col == 0 else "insideV"), "right": borders.get("right" if col + span >= ncol else "insideV")}
                for k in use:
                    for x in cond.get(k, ()):
                        rr.update(st.rprops(x.find(RPR)))
                        pp.update(st.pprops(x.find(PPR)))
                        bg = st.fill(x.find(_w("tcPr"))) or bg
                        tb = x.find(f"{_w('tcPr')}/{_w('tcBorders')}")
                        for e in tb if tb is not None else ():
                            n = e.tag.rpartition("}")[2]
                            row_like = k in ("firstRow", "lastRow") or "Horz" in k
                            if n in ("left", "right") and row_like and not (col == 0 if n == "left" else col + span >= ncol):
                                continue
                            if n == "insideV" and row_like:
                                b.update({z: st.line(e) for z in ("left", "right") if not (col == 0 if z == "left" else col + span >= ncol)})
                            elif n in b:
                                b[n] = st.line(e)
                m = dict(mar)
                if tcp is not None:
                    bg = st.fill(tcp) if tcp.find(_w("shd")) is not None else bg
                    for e in tcp.find(_w("tcBorders")) if tcp.find(_w("tcBorders")) is not None else ():
                        n = e.tag.rpartition("}")[2].replace("start", "left").replace("end", "right")
                        if n in b:
                            b[n] = st.line(e)
                    for e in tcp.find(_w("tcMar")) if tcp.find(_w("tcMar")) is not None else ():
                        m[e.tag.rpartition("}")[2].replace("start", "left").replace("end", "right")] = pt(e.get(_w("w")))
                s = {f"border-{k}": v or "0" for k, v in b.items()}
                s["padding"] = " ".join(f"{m.get(k, 0):g}pt" for k in ("top", "right", "bottom", "left"))
                if bg:
                    s["background"] = bg
                    rr.update({"auto": "#fff"} if dark(bg) else {})
                va = _val(tcp, "vAlign") if tcp is not None else None
                s["vertical-align"] = {"center": "middle", "bottom": "bottom"}.get(va or "", "top")
                if tcp is not None and (_val(tcp, "textDirection") or "").startswith(("tbRl", "btLr")):
                    s["writing-mode"] = "vertical-rl"
                if not fixed and tcp is not None and tcp.find(_w("tcW")) is not None and tcp.find(_w("tcW")).get(_w("type")) == "dxa":
                    s["width"] = f"{pt(tcp.find(_w('tcW')).get(_w('w'))):g}pt"
                a2 = (f' colspan="{span}"' if span > 1 else "") + (f' rowspan="{down}"' if down > 1 else "")
                tds.append(f'<td class="{st.cls("t", css_text(s))}"{a2}>' + self.blocks(c, {"r": rr, "p": pp}) + "</td>")
            out.append(f"<tr{a}>" + "".join(tds) + "</tr>")
        return f'<table class="{st.cls("w", css_text(css))}">' + "".join(out) + "</table>"

    def blocks(self, node, table: dict | None = None) -> str:
        self.prev = None
        h = "".join(self.each(node, table))
        self.prev = None
        return h

    def each(self, node, table: dict | None = None):
        """One string per block; content controls are opened up, so what is in them is a block like any other."""
        for c in node:
            if c.tag == P:
                yield self.para(c, table)
            elif c.tag == TBL:
                self.prev = None
                yield f'<div class="tw">{self.table(c)}</div>'
            elif c.tag == F.SDT and (s := c.find(F.SDTC)) is not None:
                yield from self.each(s, table)
            elif c.tag in (F.INS, F.DEL, F.MFROM, F.MTO, _w("customXml"), F.ALT, F.CHOICE):
                yield from self.each(c if c.tag != F.ALT else c.find(F.CHOICE), table)
            elif c.tag == _w("altChunk"):
                yield self.box("嵌入的一段文档，在 Word 里能看到 | An embedded piece of another document, shown in Word", "div")
            elif c.tag in F.MATH:
                yield f'<div class="math" contenteditable="false"><math display="block">{"".join(mathml(m) for m in c)}</math></div>'

    # ---- pictures, charts, text boxes

    def box(self, words: str, tag="span", w=0.0, h=0.0) -> str:
        self.odd.append(words)
        s = f' style="width:{w:g}pt;height:{h:g}pt"' if w and h else ""
        return f'<{tag} class="odd"{s} contenteditable="false" data-t="{attr(words)}"></{tag}>'

    def obj(self, x) -> str:
        e = x.el
        if e.tag == F.ALT:
            d = e.find(f"{F.CHOICE}//{_w('drawing')}")
            e = d if d is not None else next((y for y in e.iter(_w("pict"), _w("drawing"))), None)
        if e is None:
            return f'<span data-c="65532" contenteditable="false">{self.box("一个这里画不出的对象 | An object that cannot be drawn here")}</span>'
        if e.tag == _w("ruby"):
            rt, base = ("".join(t.text or "" for z in e.findall(_w(n)) for t in z.iter(F.T)) for n in ("rt", "rubyBase"))
            return f'<ruby data-c="65532" contenteditable="false">{escape(base)}<rt>{escape(rt)}</rt></ruby>'
        if e.tag == _w("pgNum"):
            return '<span data-c="65532" data-f="PAGE" contenteditable="false">1</span>'
        if e.tag in (_w("pict"), _w("object")):
            return self.vml(e)
        d = next((y for y in e if y.tag in (WP + "inline", WP + "anchor")), None)
        if d is None:
            return f'<span data-c="65532" contenteditable="false">{self.box("一个这里画不出的对象 | An object that cannot be drawn here")}</span>'
        ext = d.find(WP + "extent")
        w, h = round(_n(ext.get("cx")) / 12700, 2), round(_n(ext.get("cy")) / 12700, 2)
        dp = d.find(WP + "docPr")
        alt = (dp.get("descr") or dp.get("title") or "") if dp is not None else ""
        gd = d.find(f"{A}graphic/{A}graphicData")
        kind = (gd.get("uri") or "").rpartition("/")[2] if gd is not None else ""
        css, extra = {"width": f"{w:g}pt"}, ""
        if d.tag == WP + "anchor":
            css, extra = self.anchor(d, w, h)
        inner = ""
        if kind == "picture":
            inner = self.img(gd.find(f".//{PIC}pic"), w, h, alt)
        elif kind == "chart":
            c = gd.find(C + "chart")
            part = self.rels.get(c.get(q("r:id")), ("", "", True))[1] if c is not None else ""
            try:
                inner = chart(self.doc.xml(part), w, h, self.st)
            except Exception:                                       # a chart kind nobody drew before: named, not missing
                inner = self.box("图表（还在文件里，这里画不出） | A chart (still in the file, not drawn here)", w=w, h=h)
        elif gd is not None:
            shapes = [s for s in gd.iter(WPS + "wsp")]
            inner = "".join(self.shape(s, w, h, len(shapes) > 1) for s in shapes) + "".join(self.img(z, w, h, alt) for z in gd.iter(PIC + "pic"))
            if not inner:
                inner = self.box("图形（SmartArt 等，还在文件里，这里画不出） | A graphic such as SmartArt (still in the file, not drawn here)", w=w, h=h)
        size = f' data-w="{w:g}" data-h="{h:g}"' if kind == "picture" and self.count else ""
        return f'<span data-c="65532" class="ob" style="{attr(css_text(css))}"{extra}{size} contenteditable="false">{inner}</span>'

    def anchor(self, d, w, h) -> tuple[dict, str]:
        """A floating picture or shape: beside the text when the text runs round it, else at its place."""
        ph, pv = d.find(WP + "positionH"), d.find(WP + "positionV")
        ha, va = (z.findtext(WP + "align") if z is not None else None for z in (ph, pv))
        ho, vo = (round(_n(z.findtext(WP + "posOffset") or 0) / 12700, 1) if z is not None else 0 for z in (ph, pv))
        wrap = next((etree.QName(z).localname for z in d if etree.QName(z).localname.startswith("wrap")), "wrapNone")
        css = {"width": f"{w:g}pt"}
        if wrap in ("wrapSquare", "wrapTight", "wrapThrough") and w < 330:
            side = "right" if ha in ("right", "outside") or (not ha and ho > 180) else "left"
            css.update({"float": side, "margin": "2pt 9pt 2pt 0" if side == "left" else "2pt 0 2pt 9pt"})
            return css, ""
        if wrap != "wrapNone":
            css.update({"display": "block", "margin": {"center": "0 auto", "right": "0 0 0 auto"}.get(ha or "", f"0 0 0 {max(ho, 0) if ph is not None and ph.get('relativeFrom') == 'column' else 0:g}pt")})
            return css, ""
        css.update({"position": "absolute", "z-index": "0" if d.get("behindDoc") in ("1", "true") else "1"})
        return css, f' data-an="{ph.get("relativeFrom") if ph is not None else "column"},{ha or ho},{pv.get("relativeFrom") if pv is not None else "paragraph"},{va or vo},{w:g},{h:g}"'

    def img(self, p, w, h, alt) -> str:
        b = p.find(f"{PIC}blipFill/{A}blip") if p is not None else None
        rid = b.get(q("r:embed")) if b is not None else None
        part = self.rels.get(rid, ("", "", True))
        src = p.find(f"{PIC}blipFill/{A}srcRect")
        crop = [_n(src.get(k)) / 100000 for k in "ltrb"] if src is not None else [0] * 4
        return self.pict(part[1] if not part[2] else "", w, h, alt, crop)

    def pict(self, part: str, w, h, alt, crop=(0, 0, 0, 0)) -> str:
        ext = part.rpartition(".")[2].lower()
        i = self.doc.info.get(part)
        if ext not in ("png", "jpg", "jpeg", "gif", "bmp", "webp", "svg", "tif", "tiff") or not i:
            return self.box("图片（EMF 等旧格式，还在文件里，这里画不出） | A picture in an old format such as EMF (still in the file, not drawn here)", w=w, h=h)
        u = f'{self.pic}{part}?v={i.CRC:x}'
        if any(crop):
            cw, ch = 1 - crop[0] - crop[2], 1 - crop[1] - crop[3]
            if cw > 0 and ch > 0:
                return f'<span class="crop" style="width:{w:g}pt;height:{h:g}pt"><img src="{attr(u)}" alt="{attr(alt)}" draggable="false" style="width:{w / cw:g}pt;height:{h / ch:g}pt;margin:{-crop[1] * h / ch:g}pt 0 0 {-crop[0] * w / cw:g}pt"></span>'
        return f'<img src="{attr(u)}" alt="{attr(alt)}" draggable="false" style="width:{w:g}pt;height:{h:g}pt">'

    def shape(self, s, w, h, many=False) -> str:
        sp = s.find(WPS + "spPr")
        css = {"min-height": f"{h:g}pt"}
        if many and sp is not None and (e := sp.find(f"{A}xfrm/{A}ext")) is not None:
            css = {"min-height": f"{_n(e.get('cy')) / 12700:g}pt"}

        def col(n):
            c = n.find(A + "srgbClr") if n is not None else None
            t = n.find(A + "schemeClr") if n is not None else None
            return "#" + c.get("val") if c is not None else "#" + (self.st.colors.get({"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}.get(t.get("val"), t.get("val"))) or "888888") if t is not None else None
        if sp is not None:
            if (f := col(sp.find(A + "solidFill"))):
                css["background"] = f
            ln = sp.find(A + "ln")
            if ln is not None and ln.find(A + "noFill") is None and (c := col(ln.find(A + "solidFill"))):
                css["border"] = f"{max(_n(ln.get('w'), 9525) / 12700, .5):g}pt solid {c}"
            g = sp.find(A + "prstGeom")
            css["border-radius"] = {"roundRect": "8pt", "ellipse": "50%"}.get(g.get("prst") if g is not None else "", "0")
        tx = s.find(f"{WPS}txbx/{F.TXBX}")
        return f'<span class="tbx" style="{attr(css_text(css))}">{self.inside(tx) if tx is not None else ""}</span>'

    def inside(self, node) -> str:
        """The text of a text box: drawn, not counted."""
        c, n, self.count = self.count, self.n, False
        h = self.blocks(node).replace("<p ", '<span role="paragraph" ').replace("<p>", "<span>").replace("</p>", "</span>")
        self.count, self.n = c, n
        return h

    def vml(self, e) -> str:
        sh = next((y for y in e.iter() if isinstance(y.tag, str) and y.tag.startswith(V) and y.get("style")), None)
        st = dict(z.split(":", 1) for z in (sh.get("style") if sh is not None else "").split(";") if ":" in z)

        def size(k):
            v = st.get(k, "").strip()
            return _n(v) * {"in": 72, "cm": 28.35, "mm": 2.835, "px": .75}.get(v[-2:], 1)
        w, h = round(size("width"), 1), round(size("height"), 1)
        tp, im, tx = next(e.iter(V + "textpath"), None), next(e.iter(V + "imagedata"), None), next(e.iter(F.TXBX), None)
        if tp is not None:
            inner = f'<span class="wm">{escape(tp.get("string") or "")}</span>'
            w = h = 0
        elif im is not None:
            part = self.rels.get(im.get(q("r:id")), ("", "", True))
            inner = self.pict(part[1] if not part[2] else "", w or 100, h or 60, im.get("{urn:schemas-microsoft-com:office:office}title") or "")
        elif tx is not None:
            inner = f'<span class="tbx" style="border:.75pt solid #000">{self.inside(tx)}</span>'
        elif sh is not None and sh.get("{urn:schemas-microsoft-com:office:office}hr"):
            inner = '<span class="hr"></span>'
        else:
            inner = self.box("图形（旧格式，还在文件里，这里画不出） | A drawing in an old format (still in the file, not drawn here)", w=min(w, 400), h=min(h, 200))
        return f'<span data-c="65532" class="ob"{f" style=width:{w:g}pt" if w else ""} contenteditable="false">{inner}</span>'


def _rows(t):
    for c in t:
        if c.tag == TR:
            yield c
        elif c.tag in (F.SDT, F.SDTC, F.INS, F.DEL, _w("customXml")):
            yield from _rows(c)


def _cells(r):
    for c in r:
        if c.tag == TC:
            yield c
        elif c.tag in (F.SDT, F.SDTC, _w("customXml")):
            yield from _cells(c)


def _merge(c) -> str | None:
    x = c.find(f"{_w('tcPr')}/{_w('vMerge')}")
    return None if x is None else x.get(VAL, "continue")


# ------------------------------------------------------------------ formulas and charts

def mathml(n) -> str:
    """Office math as MathML, the shapes people use; anything else keeps its letters."""
    t = etree.QName(n).localname if isinstance(n.tag, str) else ""
    g = lambda k: "".join(mathml(c) for c in (n.find(M + k) if n.find(M + k) is not None else ()))     # noqa: E731
    row = lambda s: f"<mrow>{s}</mrow>"                                                                    # noqa: E731
    if t == "r":
        s = escape("".join(x.text or "" for x in n.iter(M + "t", F.T)))
        return "".join(f"<mn>{x}</mn>" if x[0].isdigit() else f"<mi>{x}</mi>" if x[0].isalpha() else f"<mo>{x}</mo>" for x in re.findall(r"\d+(?:\.\d+)?|&\w+;|\w|\S", s))
    if t == "f":
        return f"<mfrac>{row(g('num'))}{row(g('den'))}</mfrac>"
    if t in ("sSup", "sSub"):
        return f"<m{t[1:].lower()}>{row(g('e'))}{row(g('sup' if t == 'sSup' else 'sub'))}</m{t[1:].lower()}>"
    if t == "sSubSup":
        return f"<msubsup>{row(g('e'))}{row(g('sub'))}{row(g('sup'))}</msubsup>"
    if t == "rad":
        return f"<mroot>{row(g('e'))}{row(g('deg'))}</mroot>" if g("deg") else f"<msqrt>{g('e')}</msqrt>"
    if t == "nary":
        ch = n.find(f"{M}naryPr/{M}chr")
        return f"<munderover><mo>{escape(ch.get(M + 'val') or '') if ch is not None else '&#8747;'}</mo>{row(g('sub'))}{row(g('sup'))}</munderover>{row(g('e'))}"
    if t == "d":
        a, b = (n.find(f"{M}dPr/{M}{k}") for k in ("begChr", "endChr"))
        es = "<mo>,</mo>".join(row("".join(mathml(c) for c in e)) for e in n.findall(M + "e"))
        return row(f"<mo>{escape(a.get(M + 'val') or '') if a is not None else '('}</mo>{es}<mo>{escape(b.get(M + 'val') or '') if b is not None else ')'}</mo>")
    if t == "m":
        return "<mtable>" + "".join("<mtr>" + "".join(f"<mtd>{''.join(mathml(c) for c in e)}</mtd>" for e in r.findall(M + "e")) + "</mtr>" for r in n.findall(M + "mr")) + "</mtable>"
    return "" if t.endswith("Pr") else "".join(mathml(c) for c in n)


PAL = ["accent1", "accent2", "accent3", "accent4", "accent5", "accent6"]


def chart(x, w: float, h: float, st: Styles) -> str:
    """A small picture of a native chart from the values it keeps: columns, bars, lines, areas, pies. The chart in the file is not touched."""
    pa = x.find(f".//{C}plotArea")
    groups = [g for g in pa if etree.QName(g).localname.endswith("Chart")]

    def vals(n):
        pts = {int(p.get("idx")): p.findtext(C + "v") for p in n.iter(C + "pt")} if n is not None else {}
        return [pts.get(i) for i in range(max(pts, default=-1) + 1)]

    def color(n, i):
        c = n.find(f"{C}spPr/{A}solidFill/{A}srgbClr") if n is not None else None
        c = c if c is not None else n.find(f"{C}spPr/{A}ln/{A}solidFill/{A}srgbClr") if n is not None else None
        none = n is not None and n.find(f"{C}spPr/{A}noFill") is not None
        return "none" if none else "#" + c.get("val") if c is not None else "#" + (st.colors.get(PAL[i % 6]) or "4472c4")
    sers = [(etree.QName(g).localname, g, s) for g in groups for s in g.findall(C + "ser")]
    if not sers:
        raise ValueError("no series")
    cats = next((v for _, _, s in sers if (v := vals(s.find(C + "cat")))), [])
    data = [[_n(v) if v is not None else None for v in vals(s.find(C + "val"))] for _, _, s in sers]
    names = [(vals(s.find(C + "tx")) or [""])[0] or "" for _, _, s in sers]
    n = max(max(map(len, data)), 1)
    cats = [str(c or "") for c in cats] + [""] * (n - len(cats))
    fs, out = 8, []
    txt = lambda x_, y_, s, a="middle", c="#444": out.append(f'<text x="{x_:.1f}" y="{y_:.1f}" text-anchor="{a}" fill="{c}">{escape(str(s))}</text>')      # noqa: E731
    code = next((f.get("formatCode") for f in x.iter(C + "numFmt") if f.getparent().tag == C + "dLbls"), None) or next((f.text for f in x.iter(C + "formatCode")), None) or ""

    def num(v):
        m = re.fullmatch(r'[#,0]*?0?(\.0+)?(%)?(?:"([^"]*)"|\\?([%万亿]))?', code)
        if not code or code == "General" or not m:
            return f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.2f}".rstrip("0").rstrip(".")
        return f"{v * 100 if m[2] else v:,.{len(m[1] or '.') - 1}f}{m[2] or ''}{m[3] or m[4] or ''}"
    head = f'<svg class="chart" role="img" aria-label="{attr("; ".join(f"{a}: {num(b)}" for a, b in zip(cats, data[0]) if b is not None))}" viewBox="0 0 {w:g} {h:g}" width="{w:g}pt" height="{h:g}pt" font-size="{fs}">'
    kind, g0 = sers[0][0], sers[0][1]
    if kind in ("pieChart", "doughnutChart", "ofPieChart", "pie3DChart"):
        import math
        tot, a0, r = sum(v or 0 for v in data[0]) or 1, -math.pi / 2, min(w * .3, h * .42)
        cx, cy = w * .34, h / 2
        for i, v in enumerate(data[0]):
            a1 = a0 + 2 * math.pi * min((v or 0) / tot, .9999)
            dp = next((d for d in sers[0][2].findall(C + "dPt") if d.find(C + "idx").get("val") == str(i)), None)
            c = color(dp, i)
            out.append(f'<path d="M{cx:.1f} {cy:.1f}L{cx + r * math.cos(a0):.1f} {cy + r * math.sin(a0):.1f}A{r:.1f} {r:.1f} 0 {int(a1 - a0 > math.pi)} 1 {cx + r * math.cos(a1):.1f} {cy + r * math.sin(a1):.1f}Z" fill="{c}" stroke="#fff"/>')
            out.append(f'<rect x="{w * .68:.1f}" y="{12 + i * 13}" width="8" height="8" fill="{c}"/>')
            txt(w * .68 + 12, 19 + i * 13, f"{cats[i]}  {num(v or 0)}", "start")
            a0 = a1
        if kind == "doughnutChart":
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * .58:.1f}" fill="#fff"/>')
        return head + "".join(out) + "</svg>"
    flat_ = kind == "barChart" and g0.find(C + "barDir") is not None and g0.find(C + "barDir").get("val") == "bar"
    grouping = g0.find(C + "grouping").get("val") if g0.find(C + "grouping") is not None else "clustered"
    bars = [i for i, (k, _, _) in enumerate(sers) if k.startswith("bar")]
    stacked = "tacked" in grouping
    if grouping == "percentStacked":
        tots = [sum(abs(data[i][j] or 0) for i in bars if j < len(data[i])) or 1 for j in range(n)]
        data = [[v / tots[j] * 100 if v is not None and i in bars else v for j, v in enumerate(d)] for i, d in enumerate(data)]
    tops = [sum(max(data[i][j] or 0, 0) for i in bars if j < len(data[i])) for j in range(n)] if stacked and bars else []
    every = [v for i, d in enumerate(data) for v in d if v is not None and not (stacked and i in bars)] + tops
    lo, hi = min(0, *every), max(0, *every)
    hi = hi or 1
    many = len([z for z in names if z.strip()]) > 1
    left = max(len(c) * (fs if CJK.search(c) else 4.6) for c in cats) + 10 if flat_ else 8
    left = min(left, w * .4)
    x0, y0, x1, y1 = left, 20 if many else 12, w - (30 if flat_ else 8), h - (6 if flat_ else 18)
    if many:
        lx = x0
        for i, nm in enumerate(names):
            out.append(f'<rect x="{lx:.1f}" y="4" width="8" height="8" fill="{color(sers[i][2], i)}"/>')
            txt(lx + 11, 11, nm, "start")
            lx += 24 + len(nm) * (fs if CJK.search(nm) else 4.6)
    pos = (lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)) if flat_ else (lambda v: y1 - (v - lo) / (hi - lo) * (y1 - y0))
    band = ((y1 - y0) if flat_ else (x1 - x0)) / n
    lab = x.find(f".//{C}showVal") is not None and any(v.get("val") == "1" for v in x.iter(C + "showVal"))
    acc = [[0.0, 0.0] for _ in range(n)]
    for i, (k, _, s) in enumerate(sers):
        c = color(s, i)
        if k.startswith("bar"):
            dpt = {d.find(C + "idx").get("val"): d for d in s.findall(C + "dPt")}
            nb = 1 if stacked else len(bars)
            bw = band * .66 / nb
            for j, v in enumerate(data[i]):
                if v is None:
                    continue
                a = acc[j][v < 0] if stacked else 0.0
                acc[j][v < 0] = a + v
                p, r_ = sorted((pos(a), pos(a + v)))
                o = (y0 if flat_ else x0) + band * j + band * .17 + (0 if stacked else bars.index(i) * bw)
                f = color(dpt[str(j)], i) if str(j) in dpt else c
                out.append(f'<rect x="{p if flat_ else o:.1f}" y="{o if flat_ else p:.1f}" width="{r_ - p if flat_ else bw:.1f}" height="{bw if flat_ else r_ - p:.1f}" fill="{f}"/>')
                if lab and f != "none":
                    if stacked:
                        txt(*(((p + r_) / 2, o + bw / 2 + 3) if flat_ else (o + bw / 2, (p + r_) / 2 + 3)), num(v), c="#fff")
                    else:
                        txt(*((r_ + 3, o + bw / 2 + 3) if flat_ else (o + bw / 2, p - 3)), num(v), "start" if flat_ else "middle")
        else:
            pts = [(x0 + band * (j + .5), pos(v)) for j, v in enumerate(data[i]) if v is not None]
            if k.startswith("area") and pts:
                out.append(f'<path d="M{pts[0][0]:.1f} {y1:.1f}' + "".join(f"L{a:.1f} {b:.1f}" for a, b in pts) + f'L{pts[-1][0]:.1f} {y1:.1f}Z" fill="{c}" fill-opacity=".5"/>')
            else:
                out.append(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}" fill="none" stroke="{c}" stroke-width="1.8"/>')
            for (a, b), v in zip(pts, [v for v in data[i] if v is not None]):
                if lab:
                    txt(a, b - 5, num(v))
    z = pos(0)
    out.append(f'<path d="M{z:.1f} {y0:.1f}V{y1:.1f}" stroke="#999"/>' if flat_ else f'<path d="M{x0:.1f} {z:.1f}H{x1:.1f}" stroke="#999"/>')
    if not lab:
        for v in (lo, hi) if lo < 0 else (hi,):
            txt(pos(v) if flat_ else x0, y0 - 2 if flat_ else pos(v) - 2, num(v), "middle" if flat_ else "start", "#888")
    step = max(1, round(n * 34 / max(x1 - x0, 1))) if not flat_ else 1
    for j, c in enumerate(cats):
        if j % step == 0:
            if flat_:
                txt(x0 - 4, y0 + band * (j + .5) + 3, c, "end")
            else:
                txt(x0 + band * (j + .5), y1 + 12, c)
    return head + "".join(out) + "</svg>"


# ------------------------------------------------------------------ the document

def sections(doc: F.Doc) -> list:
    """The section settings in order, with how many body blocks belong to each."""
    return [s for s in doc.body.iter(SECT)]


def draw(doc: F.Doc, pic: str) -> dict:
    """Everything the page needs. pic: the address pictures are read from."""
    st = Styles(doc)
    nums = doc.xml(n) if (n := doc.by_type("numbering")) else None
    v = View(doc, st, Lists(nums, st), doc.main, pic)
    sett = doc.xml(n) if (n := doc.by_type("settings")) else None
    sects = sections(doc) or [None]
    odd_even = sett is not None and sett.find(_w("evenAndOddHeaders")) is not None and _on(sett, "evenAndOddHeaders")
    secs, prev = [], {}
    for s in sects:
        sz, mg, cols, grid, pg = (s.find(_w(k)) if s is not None else None for k in ("pgSz", "pgMar", "cols", "docGrid", "pgNumType"))
        g = lambda n, k, d: pt(n.get(_w(k), d)) if n is not None else pt(d)                              # noqa: E731
        refs = {}
        for r in s if s is not None else ():
            if r.tag in (_w("headerReference"), _w("footerReference")):
                refs[("h" if "header" in r.tag else "f") + (r.get(_w("type")) or "default")] = doc.rels(doc.main).get(r.get(q("r:id")), ("", None, True))[1]
        prev = {**prev, **refs}
        secs.append({"w": g(sz, "w", 11906), "h": g(sz, "h", 16838), "mt": abs(g(mg, "top", 1440)), "mb": abs(g(mg, "bottom", 1440)), "ml": g(mg, "left", 1800), "mr": g(mg, "right", 1800),
                     "hd": g(mg, "header", 720), "fd": g(mg, "footer", 720), "cols": int(_n(cols.get(_w("num")), 1)) if cols is not None else 1, "gap": g(cols, "space", 720),
                     "type": _val(s, "type", "nextPage") if s is not None else "nextPage", "title": bool(s is not None and _on(s, "titlePg")), "even": bool(odd_even),
                     "refs": dict(prev), "start": int(_n(pg.get(_w("start")), 1)) if pg is not None and pg.get(_w("start")) else None, "fmt": pg.get(_w("fmt")) if pg is not None else None,
                     "grid": pt(grid.get(_w("linePitch"))) if grid is not None and grid.get(_w("type")) in ("lines", "linesAndChars", "snapToChars") else 0.0})
    blocks, k = [], 0
    v.grid = secs[0]["grid"]
    for c in doc.body:
        hs = [c]
        if c.tag == F.SDT or c.tag == F.ALT:
            hs = _open(c)
        for b in hs:
            for h in v.each([b]):
                blocks.append({"h": h, "s": k})
            if b.tag == P and b.find(f"{PPR}/{SECT}") is not None and k + 1 < len(secs):
                k += 1
                v.grid = secs[k]["grid"]
    parts, hf = {}, {}
    for name in dict.fromkeys(t for s in secs for t in s["refs"].values() if t):
        x = doc.xml(name)
        if x is not None:
            hf[name] = View(doc, st, v.lists, name, pic, False).blocks(x)
    notes = {}
    for kind, word in (("f", "footnotes"), ("e", "endnotes")):
        name = doc.by_type(word)
        x = doc.xml(name) if name and any(z == kind for z, _ in v.notes) else None
        for n in x if x is not None else ():
            i = n.get(_w("id"))
            if (kind, i) in v.notes:
                notes[kind + i] = View(doc, st, v.lists, name, pic, False).blocks(n)
        if name:
            parts[kind] = name
    revs = []
    for r in v.revs:
        e = r["last"]
        t = etree.QName(e).localname
        kind = {"ins": "ins", "del": "del", "moveFrom": "del", "moveTo": "ins"}.get(t, "fmt")
        words = "" if kind == "fmt" else "".join(z.text or "" for x in r["els"] for z in x.iter(F.T, F.DELTEXT))
        revs.append({"kind": kind, "who": e.get(_w("author")) or "", "at": (e.get(_w("date")) or "")[:16], "text": words[:200], "p": r["p"], "mark": not words and kind != "fmt"})
    return {"css": "".join(f".wd .{k}{'::before' if k[0] == 'n' else ''}{{{c}}}" for k, c in st.css.items()), "secs": secs, "blocks": blocks, "hf": hf, "notes": notes, "order": [a + b for a, b in v.notes], "parts": parts,
            "styles": st.list(), "revs": revs, "comments": comments(doc), "track": tracking(sett), "odd": sorted(set(v.odd))}


def _open(c) -> list:
    out = []
    for x in c.find(F.SDTC) if c.tag == F.SDT and c.find(F.SDTC) is not None else c.find(F.CHOICE) if c.tag == F.ALT and c.find(F.CHOICE) is not None else ():
        out += _open(x) if x.tag in (F.SDT, F.ALT) else [x]
    return out


def tracking(sett) -> bool:
    return bool(sett is not None and sett.find(_w("trackRevisions")) is not None and _on(sett, "trackRevisions"))


def comments(doc: F.Doc) -> list[dict]:
    x = doc.xml(n) if (n := doc.by_type("comments")) else None
    return [{"id": c.get(_w("id")), "who": c.get(_w("author")) or "", "at": (c.get(_w("date")) or "")[:16], "text": "\n".join(F.text_of(p) for p in c.iter(P)).strip()} for c in (x if x is not None else ())]
