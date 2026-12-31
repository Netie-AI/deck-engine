"""One change of a Word file, written into its XML in place (docs/EDITORS.md, "Word").

A step names paragraphs by their number (word_flat.paragraphs) and places in them by the string of word_flat.pieces. Where it matters it says
what the page showed (`was`): when the file has something else there, nothing is written. If the file tracks changes, what is typed, deleted
and formatted is written as tracked changes."""
from __future__ import annotations

import base64
import binascii
import copy
import io
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

from lxml import etree

from . import EditError
from . import word_flat as F
from . import word_view as V
from .word_flat import INS, LINK, NS, PPR, RPR, SDTC, SECT, TBL, TC, TR, VAL, P, R, cut, drop_prop, el, flat, prop_box, put, put_prop, q, text_of

HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")
COMMENTS = "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"
NUMBERING = "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"
STYLES = "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"
SETTINGS = "application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"
BEFORE_TRACK = {"writeProtection", "view", "zoom", "removePersonalInformation", "removeDateAndTime", "doNotDisplayPageBoundaries", "displayBackgroundShape", "printPostScriptOverText",
                "printFractionalCharacterWidth", "printFormsData", "embedTrueTypeFonts", "embedSystemFonts", "saveSubsetFonts", "saveFormsData", "mirrorMargins", "alignBordersAndEdges",
                "bordersDoNotSurroundHeader", "bordersDoNotSurroundFooter", "gutterAtTop", "hideSpellingErrors", "hideGrammaticalErrors", "activeWritingStyle", "proofState",
                "formsDesign", "attachedTemplate", "linkStyles", "stylePaneFormatFilter", "stylePaneSortMethod", "documentType", "mailMerge", "revisionView"}


def _tw(points: float) -> int:
    return round(float(points) * 20)


def _short(s: str, n: int = 24) -> str:
    s = re.sub(r"\s+", " ", s.replace(F.OBJ, "")).replace("|", "/").strip()
    return s if len(s) <= n else s[:n] + "..."


class Edit:
    def __init__(self, doc: F.Doc, step: dict):
        self.doc, self._ps, self.part, self.root = doc, None, doc.main, doc.body
        sett = doc.xml(n) if (n := doc.by_type("settings")) else None
        who = re.sub(r"[\x00-\x1f]", "", str(step.get("who") or "我 / Me"))[:60]
        self.who, self.when = who, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.track = F.Track(doc.xml(doc.main), who, self.when) if V.tracking(sett) else None

    # ---- finding

    @property
    def ps(self) -> list:
        if self._ps is None:
            self._ps = F.paragraphs(self.root)
        return self._ps

    def moved(self) -> None:
        self._ps = None

    def p(self, i) -> etree._Element:
        if not isinstance(i, int) or not 0 <= i < len(self.ps):
            raise EditError("找不到这一段，页面已重新读取 | That paragraph is not there. The page was read again")
        return self.ps[i]

    def at(self, a) -> tuple[etree._Element, int]:
        p = self.p(a[0])
        return p, F.points(text_of(p), int(a[1]))

    def same(self, p, was) -> None:
        if was is not None and text_of(p) != was:
            raise EditError("这一段和页面上看到的不一样，没有改，页面已重新读取 | The file has other text here than the page. Nothing was changed, the page was read again")

    def enter(self, part: str | None) -> None:
        """Header, footer and notes are parts of their own with their own paragraphs."""
        if part and part != self.doc.main:
            ok = {t for ty, t, ext in self.doc.rels(self.doc.main).values() if not ext and ty.rpartition("/")[2] in ("header", "footer", "footnotes", "endnotes")}
            if part not in ok:
                raise EditError("找不到页眉、页脚或脚注 | That header, footer or note is not there")
            self.part, self.root = part, self.doc.xml(part)
            self.moved()

    def do(self, s: dict) -> str:
        fn = getattr(self, "do_" + re.sub(r"\W", "", str(s.get("do"))), None)
        if not fn:
            raise EditError("不认识这一步 | This step is not known")
        self.enter(s.get("part"))
        try:
            say = fn(s)
        except (KeyError, TypeError, ValueError, IndexError) as e:
            if isinstance(e, EditError):
                raise
            raise EditError(f"这一步缺少内容，没有改（{type(e).__name__}） | This step is not complete, nothing was changed ({type(e).__name__})") from None
        self.doc.touch(self.part)
        return say

    # ---- text

    def do_text(self, s: dict) -> str:
        """ops: [[place, how many go, what comes, format of what comes]], one after the other as they were typed."""
        p = self.p(s["p"])
        self.same(p, s.get("was"))
        came, went = "", 0
        for op in s["ops"]:
            t = text_of(p)
            a, b = F.points(t, int(op[0])), F.points(t, int(op[0]) + int(op[1]))
            ins = F.clean(op[2])
            n = self.swap(p, a, b, ins)
            if len(op) > 3 and op[3] and n:
                self.mark(p, a, a + n, op[3])
            came, went = came + ins, went + b - a
        return f"输入 {_short(came)} | Typed {_short(came)}" if came.strip() else f"删除 {went} 个字 | Deleted {went} characters" if went else "改文字 | Changed text"

    def swap(self, p, a: int, b: int, new: str) -> int:
        """Text in the place of text: it takes the format of the first letter that goes."""
        if b <= a:
            return put(p, a, new, self.track)
        if not new:
            cut(p, a, b, self.track)
            return 0
        k = flat(p)[a].p.kind
        if k != "t" or self.track:
            cut(p, a, b, self.track)
            return put(p, a, new, self.track)
        n = put(p, a + 1, new)
        cut(p, a + 1 + n, b + n)
        cut(p, a, a + 1)
        return n

    def do_retext(self, s: dict) -> str:
        """New wording of a stretch of a paragraph: only words that differ are touched, so bold, links and pictures around them stay."""
        p = self.p(s["p"])
        t = text_of(p)
        a, b = (F.points(t, int(s["a"])), F.points(t, int(s["b"]))) if "b" in s else (0, len(t))
        if s.get("was") is not None and t[a:b] != s["was"]:
            self.same(p, None if t == s["was"] else "\0")
        cutup = lambda x: re.findall(r"[A-Za-z0-9_\u00c0-\u024f]+|[ \u3000]+|.", x, re.S)           # noqa: E731
        old, new = cutup(t[a:b]), cutup(F.OBJ.join(F.clean(x) for x in str(s["now"]).split(F.OBJ)))
        pos = [a]
        for w in old:
            pos.append(pos[-1] + len(w))
        for tag, i1, i2, j1, j2 in reversed(SequenceMatcher(None, old, new, autojunk=False).get_opcodes()):
            if tag == "equal":
                continue
            x, y, words = pos[i1], pos[i2], "".join(new[j1:j2])
            at = flat(p)
            keep = [k for k in range(x, y) if at[k].p.kind != "t"]            # a picture, a note mark, a tab: never taken away by new wording
            if not keep:
                self.swap(p, x, y, words)
                continue
            for k in range(y - 1, x - 1, -1):
                if k not in keep:
                    cut(p, k, k + 1, self.track)
            put(p, x, re.sub(r"[\t\n\f]", "", words), self.track)
        return f"改写 {_short(s['now'])} | Rewrote {_short(s['now'])}"

    def do_split(self, s: dict) -> str:
        p, at = self.at([s["p"], s["at"]])
        self.same(p, s.get("was"))
        st, sid = V.Styles(self.doc), None
        ppr = p.find(PPR)
        cur = st.by.get(V._val(ppr, "pStyle") if ppr is not None else None)
        if cur and cur["next"] and cur["next"] != cur["id"] and cur["next"] in st.by and at >= len(text_of(p)) > 0:
            sid = "" if cur["next"] == st.default.get("paragraph") else cur["next"]
        new = F.split(p, at, sid)
        if self.track:
            first = new.getprevious() if at <= 0 and new is p else p
            put_prop(prop_box(prop_box(first, PPR), RPR), el("w:ins", self.track.attrs()))
        self.moved()
        return "新的一段 | New paragraph"

    def do_del(self, s: dict) -> str:
        (a, x), (b, y) = self.at(s["a"]), self.at(s["b"])
        i, j = s["a"][0], s["b"][0]
        if (i, x) > (j, y):
            raise EditError("选的范围不对 | The selection is not right")
        if a is b:
            self.swap(a, x, y, F.clean(s.get("ins")))
            return "删除 | Deleted"
        mid = self.ps[i + 1:j]
        cut(a, x, len(text_of(a)), self.track)
        cut(b, 0, y, self.track)
        ends = lambda n: n.find(f"{PPR}/{SECT}") is not None                                            # noqa: E731
        if a.getparent() is not b.getparent():
            for n in mid:
                cut(n, 0, len(text_of(n)), self.track)
        elif self.track:
            for n in mid:
                cut(n, 0, len(text_of(n)), self.track)
            for n in [a, *a.itersiblings()]:
                if n is b:
                    break
                if n.tag == P:
                    r = prop_box(prop_box(n, PPR), RPR)
                    own = r.find(INS)
                    if own is None or own.get(q("w:author")) != self.track.who:
                        put_prop(r, el("w:del", self.track.attrs()))
                elif n.tag == TBL:
                    for tr in V._rows(n):
                        put_prop(prop_box(tr, q("w:trPr")), el("w:del", self.track.attrs()))
        else:
            stop = ends(a)
            for n in list(a.itersiblings()):
                if n is b:
                    break
                if n.tag == P:
                    cut(n, 0, len(text_of(n)))
                    if ends(n):                                    # the settings of a section stay, with the empty paragraph that holds them
                        stop = True
                        continue
                    for c in list(n):
                        if c.tag != PPR:
                            a.append(c)
                    n.getparent().remove(n)
                elif n.tag in (TBL, F.SDT):
                    for r in n.xpath(".//w:r[w:fldChar]", namespaces=NS):
                        a.append(r)
                    n.getparent().remove(n)
            if not stop:
                F.join(a, b)
        if s.get("ins"):
            put(a, x, s["ins"], self.track)
        self.moved()
        return "删除，合并段落 | Deleted and joined"

    def do_break(self, s: dict) -> str:
        p, at = self.at([s["p"], s["at"]])
        put(p, at, "\f", self.track)
        F.split(p, at + 1)
        self.moved()
        return "分页 | Page break"

    def do_replace(self, s: dict) -> str:
        find, to = str(s["find"]), F.clean(s.get("to"))
        if not find:
            raise EditError("先写要找的字 | Write what to look for first")
        rx, n = re.compile(re.escape(find), 0 if s.get("case") else re.I), 0
        for i, p in enumerate(self.ps):
            if s.get("only") and i != s["only"][0]:
                continue
            for m in reversed(list(rx.finditer(text_of(p)))):
                if s.get("only") and m.start() != F.points(text_of(p), s["only"][1]):
                    continue
                self.swap(p, m.start(), m.end(), to)
                n += 1
        if not n:
            raise EditError("没有找到，什么也没改 | Not found, nothing was changed")
        return f"替换 {n} 处：{_short(find, 12)} | Replaced {n}: {_short(find, 12)}"

    # ---- format of letters

    def do_mark(self, s: dict) -> str:
        for i, a, b in s["r"]:
            p = self.p(i)
            t = text_of(p)
            self.mark(p, F.points(t, a), F.points(t, b), s["set"])
        names = {"b": "加粗 | Bold", "i": "斜体 | Italic", "u": "下划线 | Underline", "s": "删除线 | Strikethrough", "color": "文字颜色 | Text colour", "hi": "突出显示 | Highlight",
                 "size": "字号 | Size", "font": "字体 | Font", "va": "上下标 | Super or subscript", "clear": "清除格式 | Clear format"}
        return names.get(next(iter(s["set"]), ""), "格式 | Format")

    def mark(self, p, a: int, b: int, what: dict) -> None:
        for r in F.ranges_runs(p, a, b):
            self.rset(prop_box(r, RPR), what)
            if not len(r.find(RPR)):
                r.remove(r.find(RPR))
        if a == 0 and b >= len(flat(p)):                          # the whole paragraph: its mark too, so what is typed next looks the same
            pr = prop_box(prop_box(p, PPR), RPR)
            self.rset(pr, what, False)
            if not len(pr):
                pr.getparent().remove(pr)

    def rset(self, pr, what: dict, track: bool = True) -> None:
        old = copy.deepcopy(pr)
        drop_prop(old, "rPrChange", "ins", "del")
        on = lambda name, v: put_prop(pr, el(f"w:{name}") if v else el(f"w:{name}", {"w:val": "0"}))          # noqa: E731
        for k, v in what.items():
            if k in ("b", "i"):
                on(k, v)
                on(k + "Cs", v)
            elif k == "u":
                put_prop(pr, el("w:u", {"w:val": "single" if v else "none"}))
            elif k == "s":
                on("strike", v)
            elif k == "color":
                m = HEX.match(str(v or ""))
                if m:
                    put_prop(pr, el("w:color", {"w:val": m[1].upper()}))
                else:
                    drop_prop(pr, "color")
            elif k == "hi":
                if v in V.HILITE:
                    put_prop(pr, el("w:highlight", {"w:val": v}))
                else:
                    drop_prop(pr, "highlight", "shd")
            elif k == "size":
                n = round(float(v) * 2)
                if not 2 <= n <= 3276:
                    raise EditError("字号要在 1 到 1638 之间 | The size has to be between 1 and 1638")
                put_prop(pr, el("w:sz", {"w:val": n}))
                put_prop(pr, el("w:szCs", {"w:val": n}))
            elif k == "font":
                f = re.sub(r'[<>"&;]', "", str(v))[:60]
                a = {"w:eastAsia": f} if V.CJK.search(f) else {}
                put_prop(pr, el("w:rFonts", {"w:ascii": f, "w:hAnsi": f, "w:eastAsia": f, "w:cs": f, **a}))
            elif k == "va":
                if v in ("superscript", "subscript"):
                    put_prop(pr, el("w:vertAlign", {"w:val": v}))
                else:
                    drop_prop(pr, "vertAlign")
            elif k == "clear" and v:
                for c in list(pr):
                    if etree.QName(c).localname not in ("ins", "del", "moveFrom", "moveTo", "rPrChange", "lang"):
                        pr.remove(c)
        if track and self.track and pr.find(q("w:rPrChange")) is None and etree.tostring(old) != etree.tostring(pr):
            old.tail = None
            put_prop(pr, el("w:rPrChange", self.track.attrs(), old))

    # ---- format of paragraphs

    def do_para(self, s: dict) -> str:
        what, num = s["set"], None
        st = V.Styles(self.doc)
        nums = self.doc.xml(n) if (n := self.doc.by_type("numbering")) else None
        lists = V.Lists(nums, st)
        for i in s["ps"]:
            p = self.p(i)
            pr = prop_box(p, PPR)
            old = copy.deepcopy(pr)
            drop_prop(old, "rPr", "sectPr", "pPrChange")
            for k, v in what.items():
                if k == "align":
                    put_prop(pr, el("w:jc", {"w:val": {"justify": "both"}.get(v, v)}))
                elif k == "style":
                    sid = self.style_id(str(v), st)
                    drop_prop(pr, "outlineLvl")
                    put_prop(pr, el("w:pStyle", {"w:val": sid}))
                    if sid == st.default.get("paragraph"):
                        drop_prop(pr, "pStyle")
                elif k in ("line", "before", "after"):
                    x = pr.find(q("w:spacing"))
                    x = copy.deepcopy(x) if x is not None else el("w:spacing")
                    if k == "line":
                        x.set(q("w:line"), str(round(float(v) * 240)))
                        x.set(q("w:lineRule"), "auto")
                    else:
                        x.set(q("w:" + k), str(_tw(v)))
                        for z in ("Lines", "Autospacing"):
                            x.attrib.pop(q(f"w:{k}{z}"), None)
                    put_prop(pr, x)
                elif k == "first":
                    x = pr.find(q("w:ind"))
                    x = copy.deepcopy(x) if x is not None else el("w:ind")
                    for z in ("firstLine", "hanging", "hangingChars"):
                        x.attrib.pop(q("w:" + z), None)
                    x.set(q("w:firstLineChars"), str(round(float(v) * 100)))
                    x.set(q("w:firstLine"), str(round(float(v) * 210)))
                    put_prop(pr, x)
                elif k == "list":
                    if v == "none":
                        style = self._style_num(st, pr)
                        drop_prop(pr, "numPr", "ind")
                        if style:
                            put_prop(pr, el("w:numPr", None, el("w:ilvl", {"w:val": 0}), el("w:numId", {"w:val": 0})))
                        continue
                    num = num or self._list_near(p, v, lists, st) or self.new_list(v)
                    drop_prop(pr, "ind")
                    put_prop(pr, el("w:numPr", None, el("w:ilvl", {"w:val": max(0, min(8, int(what.get("lv", 0) or 0)))}), el("w:numId", {"w:val": num})))
                elif k == "level":
                    nid, lv = self._num(st, pr)
                    if nid:
                        put_prop(pr, el("w:numPr", None, el("w:ilvl", {"w:val": max(0, min(8, lv + int(v)))}), el("w:numId", {"w:val": nid})))
                    else:
                        x = pr.find(q("w:ind"))
                        x = copy.deepcopy(x) if x is not None else el("w:ind")
                        left = V._n(x.get(q("w:left")) or x.get(q("w:start")) or st.style(V._val(pr, "pStyle"), "p").get("left", 0))
                        for z in ("start", "leftChars", "startChars"):
                            x.attrib.pop(q("w:" + z), None)
                        x.set(q("w:left"), str(max(0, round(left + 420 * int(v)))))
                        put_prop(pr, x)
                elif k == "newpage":
                    put_prop(pr, el("w:pageBreakBefore")) if v else drop_prop(pr, "pageBreakBefore")
            if self.track and pr.find(q("w:pPrChange")) is None:
                put_prop(pr, el("w:pPrChange", self.track.attrs(), old))
            if not len(pr):
                p.remove(pr)
        names = {"align": "对齐 | Alignment", "style": "样式 | Style", "line": "行距 | Line spacing", "before": "段前 | Space before", "after": "段后 | Space after", "first": "首行缩进 | First line indent",
                 "list": "列表 | List", "level": "缩进 | Indent", "newpage": "从新的一页开始 | Start on a new page"}
        return names.get(next(iter(what), ""), "段落 | Paragraph")

    @staticmethod
    def _num(st, pr) -> tuple[str | None, int]:
        x, y = st.pprops(pr), st.style(V._val(pr, "pStyle") or st.default.get("paragraph"), "p")
        n = x.get("num", y.get("num"))
        return (None if n in (None, "0") else n), x.get("lvl", y.get("lvl", 0))

    @staticmethod
    def _style_num(st, pr) -> bool:
        return st.style(V._val(pr, "pStyle") or st.default.get("paragraph"), "p").get("num") not in (None, "0")

    def _list_near(self, p, kind: str, lists, st) -> str | None:
        """The list just before or after goes on, as in Word."""
        for n in (p.getprevious(), p.getnext()):
            if n is not None and n.tag == P and n.find(PPR) is not None:
                i, lv = self._num(st, n.find(PPR))
                if i and lists.level(i, lv) is not None and lists.kind(i, lv) == kind:
                    return i
        return None

    def new_list(self, kind: str) -> str:
        """A list of our own, added behind the ones the file has."""
        name = self.doc.by_type("numbering")
        if not name:
            name = self.doc.add_part("word/numbering.xml", etree.tostring(etree.Element(q("w:numbering"), nsmap={"w": F.W}), xml_declaration=True, encoding="UTF-8", standalone=True), NUMBERING)
            self.doc.relate(self.doc.main, "numbering", name)
        x = self.doc.xml(name)
        free = lambda tag, a: max((int(n.get(q(a))) for n in x.findall(q(tag))), default=0) + 1                          # noqa: E731
        ai, ni = free("w:abstractNum", "w:abstractNumId"), free("w:num", "w:numId")
        ab = el("w:abstractNum", {"w:abstractNumId": ai}, el("w:multiLevelType", {"w:val": "hybridMultilevel"}))
        for k in range(9):
            fmt, text = ("bullet", "\u2022\u25e6\u25aa"[k % 3]) if kind == "bullet" else (("decimal", "lowerLetter", "lowerRoman")[k % 3], f"%{k + 1}.")
            lv = el("w:lvl", {"w:ilvl": k}, el("w:start", {"w:val": 1}), el("w:numFmt", {"w:val": fmt}), el("w:lvlText", {"w:val": text}), el("w:lvlJc", {"w:val": "left"}),
                    el("w:pPr", None, el("w:ind", {"w:left": 420 * (k + 1), "w:hanging": 420})))
            if kind == "bullet":
                lv.append(el("w:rPr", None, el("w:rFonts", {"w:ascii": "Arial", "w:hAnsi": "Arial", "w:cs": "Arial"})))
            ab.append(lv)
        first = x.find(q("w:num"))
        after = x.findall(q("w:abstractNum"))
        if after:
            after[-1].addnext(ab)
        elif first is not None:
            first.addprevious(ab)
        else:
            x.append(ab)
        n = el("w:num", {"w:numId": ni}, el("w:abstractNumId", {"w:val": ai}))
        nums = x.findall(q("w:num"))
        nums[-1].addnext(n) if nums else ab.addnext(n)
        self.doc.touch(name)
        return str(ni)

    def style_id(self, want: str, st) -> str:
        """A style of the document by id or name; heading 1 to 3 are made when the file has none."""
        if want in st.by:
            return want
        low = want.lower()
        for s in st.by.values():
            if s["type"] == "paragraph" and s["name"].lower() == low:
                return s["id"]
        m = re.fullmatch(r"heading ([1-3])", low)
        name = self.doc.by_type("styles")
        if not m:
            raise EditError("这个文件没有这个样式 | This file has no such style")
        if not name:
            name = self.doc.add_part("word/styles.xml", etree.tostring(etree.Element(q("w:styles"), nsmap={"w": F.W}), xml_declaration=True, encoding="UTF-8", standalone=True), STYLES)
            self.doc.relate(self.doc.main, "styles", name)
        k = int(m[1])
        sid = f"Heading{k}" if f"Heading{k}" not in st.by else f"Heading{k}New"
        base = st.default.get("paragraph")
        s = el("w:style", {"w:type": "paragraph", "w:styleId": sid}, el("w:name", {"w:val": low}), *([el("w:basedOn", {"w:val": base}), el("w:next", {"w:val": base})] if base else []),
               el("w:uiPriority", {"w:val": 9}), el("w:qFormat"),
               el("w:pPr", None, el("w:keepNext"), el("w:keepLines"), el("w:spacing", {"w:before": (360, 280, 220)[k - 1], "w:after": 120}), el("w:outlineLvl", {"w:val": k - 1})),
               el("w:rPr", None, el("w:b"), el("w:bCs"), el("w:sz", {"w:val": (36, 30, 26)[k - 1]}), el("w:szCs", {"w:val": (36, 30, 26)[k - 1]})))
        self.doc.xml(name).append(s)
        self.doc.touch(name)
        st.by[sid] = {"id": sid, "type": "paragraph", "name": low, "based": base, "next": base, "el": s, "hidden": False}
        return sid

    # ---- links, pictures, pasted blocks

    def do_link(self, s: dict) -> str:
        p, a = self.at([s["p"], s["a"]])
        _, b = self.at([s["p"], s["b"]])
        url = str(s.get("url") or "").strip()
        if not url:
            for x in flat(p)[a:max(b, a + 1)]:
                for c in x.p.box:
                    if c.tag == LINK and c.getparent() is not None:
                        for r in c.iter(R):
                            drop_prop(r.find(RPR), "rStyle", "u", "color")
                        for n in list(c):
                            c.addprevious(n)
                        c.getparent().remove(c)
            return "去掉链接 | Link removed"
        if not re.match(r"(https?://|mailto:)", url, re.I):
            if re.match(r"[a-z][a-z0-9+.-]*:", url, re.I) and not re.match(r"[\w.-]+:\d", url):
                raise EditError("链接要以 http 或 mailto 开头 | A link starts with http or mailto")
            url = ("mailto:" if "@" in url and "/" not in url else "https://") + url
        if a >= b:
            b = a + put(p, a, F.clean(s.get("text") or url), None)
        rid = self.doc.relate(self.part, "hyperlink", url, True)
        have = next((c for x in flat(p)[a:b] for c in x.p.box if c.tag == LINK), None)
        if have is not None:
            have.set(q("r:id"), rid)
            have.attrib.pop(q("w:anchor"), None)
            return "改链接 | Link changed"
        st = V.Styles(self.doc)
        hs = next((x["id"] for x in st.by.values() if x["type"] == "character" and x["name"].lower() == "hyperlink"), None)
        box = None
        for r in F.ranges_runs(p, a, b):
            pr = prop_box(r, RPR)
            if hs:
                put_prop(pr, el("w:rStyle", {"w:val": hs}))
            else:
                put_prop(pr, el("w:color", {"w:val": "0563C1"}))
                put_prop(pr, el("w:u", {"w:val": "single"}))
            if box is None or r.getprevious() is not box:
                box = el("w:hyperlink", {"r:id": rid})
                r.addprevious(box)
            box.append(r)
        return f"链接到 {_short(url, 40)} | Link to {_short(url, 40)}"

    def width(self, p) -> float:
        """Room for a picture or a table where p stands, in points: the cell, else the page without its margins."""
        up = p.getparent()
        while up is not None and up.tag != TC:
            up = up.getparent()
        if up is not None and (w := up.find(f"{q('w:tcPr')}/{q('w:tcW')}")) is not None and w.get(q("w:type")) == "dxa":
            return max(30.0, V.pt(w.get(q("w:w"))) - 11)
        sects = self.doc.body.xpath(".//w:sectPr", namespaces=NS)
        s = next(iter(p.xpath("(ancestor-or-self::w:p|following::w:p)/w:pPr/w:sectPr", namespaces=NS)), sects[-1] if sects else None)
        sz, mg, cols = (s.find(q("w:" + k)) if s is not None else None for k in ("pgSz", "pgMar", "cols"))
        full = V.pt(sz.get(q("w:w"), 11906) if sz is not None else 11906) - V.pt(mg.get(q("w:left"), 1800) if mg is not None else 1800) - V.pt(mg.get(q("w:right"), 1800) if mg is not None else 1800)
        n = int(V._n(cols.get(q("w:num")), 1)) if cols is not None else 1
        return max(60.0, full / max(n, 1) - (18 if n > 1 else 0))

    def picture(self, data: str) -> tuple[str, float, float]:
        """A picture as a part of the file: (relationship id, width, height in points)."""
        from PIL import Image, UnidentifiedImageError
        try:
            blob = base64.b64decode(str(data).partition(",")[2] or data, validate=False)
            im = Image.open(io.BytesIO(blob))
            im.load()
        except (binascii.Error, UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise EditError("这不是能用的图片 | This is not a picture that can be used") from None
        fmt = (im.format or "").lower()
        if fmt not in ("png", "jpeg", "gif"):                       # Word does not draw webp
            b = io.BytesIO()
            im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB").save(b, "PNG")
            blob, fmt = b.getvalue(), "png"
        dpi = im.info.get("dpi", (96, 96))[0]
        dpi = dpi if isinstance(dpi, (int, float)) and 60 <= dpi <= 600 else 96
        ext = "jpg" if fmt == "jpeg" else fmt
        part = self.doc.add_part(f"word/media/image{{}}.{ext}", blob, f"image/{fmt}", ext)
        return self.doc.relate(self.part, "image", part), im.width * 72 / dpi, im.height * 72 / dpi

    def do_pic(self, s: dict) -> str:
        p, at = self.at([s["p"], s["at"]])
        rid, w, h = self.picture(s["data"])
        k = min(1.0, self.width(p) / w)
        n = max((int(x) for x in self.doc.body.xpath("//wp:docPr/@id", namespaces=NS) if x.isdigit()), default=0) + 1
        run = el("w:r", None, drawing(rid, w * k, h * k, n, F.clean(s.get("alt"))[:200]))
        node = el("w:ins", self.track.attrs(), run) if self.track else run
        a = flat(p)
        if not a:
            p.append(node)
        elif at >= len(a):
            F._outer(a[-1].p, True).addnext(node)
        else:
            x = a[at].p
            if at and x.run is not None and x.run is a[at - 1].p.run:
                F.split_run(x.run, x.el, a[at].i).addprevious(node)
            else:
                F._outer(x, False).addprevious(node)
        return "插入图片 | Picture"

    def _drawing(self, s: dict):
        p, at = self.at([s["p"], s["at"]])
        a = flat(p)
        d = a[at].p.el if at < len(a) and a[at].p.kind == "obj" else None
        d = d if d is None or d.tag == q("w:drawing") else d.find(f".//{q('w:drawing')}")
        if d is None or d.find(f".//{q('a:blip')}") is None:
            raise EditError("这里不是能改的图片 | This is not a picture that can be changed here")
        return d

    def do_picset(self, s: dict) -> str:
        """A picture in the file: another picture, another size, words for who cannot see it."""
        d = self._drawing(s)
        ext, blip = d.find(f".//{q('wp:extent')}"), d.find(f".//{q('a:blip')}")
        w, h = int(ext.get("cx")) / 12700, int(ext.get("cy")) / 12700
        say = "图片说明 | Picture description"
        if s.get("data"):
            rid, w2, h2 = self.picture(s["data"])
            blip.set(q("r:embed"), rid)
            for x in blip.findall(q("a:extLst")):                    # an svg twin of the old picture would win over the new one
                blip.remove(x)
            crop = blip.getparent().find(q("a:srcRect"))
            if crop is not None:
                blip.getparent().remove(crop)
            w, h, say = w, w * h2 / w2, "换图片 | Picture replaced"
        if s.get("w"):
            w, h, say = float(s["w"]), float(s.get("h") or h * float(s["w"]) / w), "图片大小 | Picture size"
            if not (4 <= w <= 2000 and 4 <= h <= 2000):
                raise EditError("图片大小不对 | That size does not work")
        cx, cy = str(round(w * 12700)), str(round(h * 12700))
        ext.set("cx", cx)
        ext.set("cy", cy)
        for x in d.iter(q("a:ext")):
            if x.getparent().tag == q("a:xfrm") and x.get("cx"):
                x.set("cx", cx)
                x.set("cy", cy)
        if "alt" in s:
            d.find(f".//{q('wp:docPr')}").set("descr", F.clean(s["alt"])[:300])
        return say

    def do_paste(self, s: dict) -> str:
        """Blocks from the clipboard or a model: {runs, h, li, lv} or {rows}. The words come in with the styles of this document."""
        (p, at), blocks = self.at(s["at"]), s["blocks"][:3000]
        if s.get("to") and s["to"] != s["at"]:
            self.do_del({"a": s["at"], "b": s["to"]})
            p, at = self.at(s["at"])
        plain = lambda b: b.get("runs") is not None and not b.get("h") and not b.get("li")                                  # noqa: E731
        if len(blocks) == 1 and "runs" in blocks[0] and (plain(blocks[0]) or text_of(p)):
            self.runs(p, at, blocks[0]["runs"])
            return "粘贴 | Pasted"
        st, lists = V.Styles(self.doc), {}
        t, tail = text_of(p), None
        ppr = p.find(PPR)
        cur = st.by.get(V._val(ppr, "pStyle") if ppr is not None else None, {})
        if t and at < len(t):
            tail = F.split(p, at) if at else p
        head = p if at else None
        if tail is p:
            head = el("w:p")
            p.addprevious(head)
        empty = not at
        ref = head if head is not None else p
        if at and plain(blocks[0]):
            self.runs(p, at, blocks[0]["runs"])
            blocks = blocks[1:]
        last = None
        if tail is not None and len(s["blocks"]) > 1 and blocks and plain(blocks[-1]):
            last, blocks = blocks[-1], blocks[:-1]
        for b in blocks:
            if b.get("rows"):
                n = self.make_table(ref, b["rows"], st)
                ref.addnext(n)
                if n.getnext() is None or n.getnext().tag not in (P, TBL):
                    n.addnext(el("w:p"))
            else:
                n = el("w:p")
                ref.addnext(n)
                pr = prop_box(n, PPR)
                if b.get("h"):
                    pr.append(el("w:pStyle", {"w:val": self.style_id(f"heading {min(int(b['h']), 3)}", st)}))
                elif ppr is not None and not (cur.get("name") or "").lower().startswith(("heading", "title")):
                    n.replace(pr, pr := copy.deepcopy(ppr))
                    drop_prop(pr, "sectPr", "numPr", "pageBreakBefore", "pPrChange", *(["ind"] if ppr.find(q("w:numPr")) is not None else []))
                if b.get("li"):
                    li = b["li"] if b["li"] in ("bullet", "number") else "bullet"
                    lists.setdefault(li, None)
                    lists[li] = lists[li] or self.new_list(li)
                    drop_prop(pr, "ind")
                    put_prop(pr, el("w:numPr", None, el("w:ilvl", {"w:val": max(0, min(8, int(b.get("lv") or 0)))}), el("w:numId", {"w:val": lists[li]})))
                if b.get("align") in ("center", "right"):
                    put_prop(pr, el("w:jc", {"w:val": b["align"]}))
                if not len(pr):
                    n.remove(pr)
                self.runs(n, 0, b["runs"])
            ref = n
        if last:
            self.runs(tail, 0, last["runs"])
        if empty and head is not None and head is not p:
            head.getparent().remove(head)
        elif empty and not t and (ppr is None or ppr.find(SECT) is None) and p.getnext() is not None and p.getnext().tag in (P, TBL):
            left = [c for c in p if c.tag != PPR]
            if not left:
                p.getparent().remove(p)
        self.moved()
        return "粘贴 | Pasted"

    def runs(self, p, at: int, runs: list) -> int:
        n = 0
        for r in runs:
            k = put(p, at + n, r.get("t") or "", self.track)
            what = {x: r[x] for x in ("b", "i", "u", "s", "va") if r.get(x)}
            if k and what:
                self.mark(p, at + n, at + n + k, what)
            if k and r.get("href") and re.match(r"(https?://|mailto:)", str(r["href"]), re.I):
                s16 = lambda i: len(text_of(p)[:i].encode("utf-16-le")) // 2                                       # noqa: E731
                self._link(p, s16(at + n), s16(at + n + k), r["href"])
            n += k
        return n

    def _link(self, p, a, b, url) -> None:
        keep, self._ps = self._ps, [p]
        try:
            self.do_link({"p": 0, "a": a, "b": b, "url": url})
        except EditError:
            pass
        self._ps = keep

    # ---- tables

    def make_table(self, near, rows: list, st=None) -> etree._Element:
        st = st or V.Styles(self.doc)
        rows = [[c if isinstance(c, dict) else {"t": c} for c in r][:63] for r in rows[:2000]]
        nc = max((len(r) for r in rows), default=0)
        if not nc:
            raise EditError("表格是空的 | The table is empty")
        w = _tw(self.width(near)) // nc
        grid = next((x["id"] for x in st.by.values() if x["type"] == "table" and x["name"].lower() == "table grid"), None)
        pr = el("w:tblPr")
        if grid:
            pr.append(el("w:tblStyle", {"w:val": grid}))
        pr.append(el("w:tblW", {"w:w": w * nc, "w:type": "dxa"}))
        if not grid:
            pr.append(el("w:tblBorders", None, *(el(f"w:{k}", {"w:val": "single", "w:sz": 4, "w:space": 0, "w:color": "auto"}) for k in ("top", "left", "bottom", "right", "insideH", "insideV"))))
        pr.append(el("w:tblLook", {"w:val": "04A0"}))
        t = el("w:tbl", None, pr, el("w:tblGrid", None, *(el("w:gridCol", {"w:w": w}) for _ in range(nc))))
        for r in rows:
            tr = el("w:tr")
            for c in [*r, *({"t": ""} for _ in range(nc - len(r)))]:
                p = el("w:p", None, el("w:pPr", None, el("w:spacing", {"w:before": 0, "w:after": 0}), el("w:ind", {"w:left": 0, "w:right": 0, "w:firstLineChars": 0, "w:firstLine": 0})))
                put(p, 0, str(c.get("t") or ""))
                if c.get("b"):
                    self.mark(p, 0, len(text_of(p)), {"b": True})
                tr.append(el("w:tc", None, el("w:tcPr", None, el("w:tcW", {"w:w": w, "w:type": "dxa"})), p))
            t.append(tr)
        return t

    def do_newtable(self, s: dict) -> str:
        """After paragraph p, or in its place when it is empty and not needed."""
        p = self.p(s["p"])
        rows = s.get("cells") or [[""] * max(1, min(30, int(s["cols"]))) for _ in range(max(1, min(200, int(s["rows"]))))]
        t = self.make_table(p, rows)
        p.addnext(t)
        if t.getnext() is None or t.getnext().tag not in (P,):
            t.addnext(el("w:p"))
        if not text_of(p) and (p.find(PPR) is None or p.find(f"{PPR}/{SECT}") is None) and not any(c.tag != PPR for c in p):
            p.getparent().remove(p)
        self.moved()
        return "插入表格 | Table"

    def cell(self, i):
        tc = self.p(i)
        while tc is not None and tc.tag != TC:
            tc = tc.getparent()
        if tc is None:
            raise EditError("光标要在表格里 | The caret has to be in a table")
        t = tc.getparent()
        while t.tag != TBL:
            t = t.getparent()
        return t, Table(t), tc

    def do_table(self, s: dict) -> str:
        t, m, tc = self.cell(s["p"])
        _, _, tc2 = self.cell(s["q"]) if s.get("q") is not None else (0, 0, tc)
        if not any(c is tc2 for r in m.cells for c in r):
            tc2 = tc
        op = str(s["op"])
        (r0, g0, g1), (r1, h0, h1) = m.find(tc), m.find(tc2)
        r0, r1, g0, g1 = min(r0, r1), max(r0, r1), min(g0, h0), max(g1, h1)
        say = {"above": "加一行 | Row added", "below": "加一行 | Row added", "left": "加一列 | Column added", "right": "加一列 | Column added", "rowdel": "删行 | Row deleted", "coldel": "删列 | Column deleted",
               "merge": "合并单元格 | Cells merged", "unmerge": "拆分单元格 | Cell split", "del": "删除表格 | Table deleted", "width": "列宽 | Column width", "fill": "单元格底色 | Cell colour"}
        if op in ("above", "below"):
            m.add_row(r0 if op == "above" else m.down(r1, tc2), op == "below", self.track)
        elif op in ("left", "right"):
            m.add_col(g0 if op == "left" else g1)
        elif op == "rowdel":
            if self.track:
                for r in m.rows[r0:r1 + 1]:
                    put_prop(prop_box(r, q("w:trPr")), el("w:del", self.track.attrs()))
                    for p in r.iter(P):
                        cut(p, 0, len(text_of(p)), self.track)
            elif r1 - r0 + 1 >= len(m.rows):
                self.drop(t)
            else:
                m.del_rows(r0, r1)
        elif op == "coldel":
            if g1 - g0 >= m.n:
                self.drop(t)
            else:
                m.del_cols(g0, g1)
        elif op == "merge":
            m.merge(r0, r1, g0, g1)
        elif op == "unmerge":
            m.unmerge(tc)
        elif op == "del":
            self.drop(t)
        elif op == "width":
            m.widths([max(8.0, min(1500.0, float(x))) for x in s["cols"]])
        elif op == "fill":
            h = HEX.match(str(s.get("color") or ""))
            for r in range(r0, r1 + 1):
                for c, a, b in m.row(r):
                    if a < g1 and b > g0:
                        pr = prop_box(c, q("w:tcPr"))
                        drop_prop(pr, "shd")
                        if h:
                            put_prop(pr, el("w:shd", {"w:val": "clear", "w:color": "auto", "w:fill": h[1].upper()}))
        else:
            raise EditError("不认识这一步 | This step is not known")
        self.moved()
        return say[op]

    def drop(self, t) -> None:
        up, nxt = t.getparent(), t.getnext()
        up.remove(t)
        if up.tag in (TC, SDTC) and (nxt is None or nxt.tag != P) and not any(c.tag == P for c in up):
            up.append(el("w:p"))
        if up.tag == self.doc.body.tag and not any(c.tag == P for c in up):
            up.insert(0, el("w:p"))

    # ---- tracked changes and comments

    def do_track(self, s: dict) -> str:
        name = self.doc.by_type("settings")
        if not name:
            name = self.doc.add_part("word/settings.xml", etree.tostring(etree.Element(q("w:settings"), nsmap={"w": F.W}), xml_declaration=True, encoding="UTF-8", standalone=True), SETTINGS)
            self.doc.relate(self.doc.main, "settings", name)
        x = self.doc.xml(name)
        for c in x.findall(q("w:trackRevisions")):
            x.remove(c)
        if s["on"]:
            i = next((i for i, c in enumerate(x) if isinstance(c.tag, str) and etree.QName(c).localname not in BEFORE_TRACK), len(x))
            x.insert(i, el("w:trackRevisions"))
        self.doc.touch(name)
        return "开始记录修改 | Changes are tracked" if s["on"] else "停止记录修改 | Changes are no longer tracked"

    def do_rev(self, s: dict) -> str:
        """Accept or reject change n of the list the view gave, or all."""
        ok = bool(s["ok"])
        st = V.Styles(self.doc)
        v = V.View(self.doc, st, V.Lists(self.doc.xml(n) if (n := self.doc.by_type("numbering")) else None, st), self.doc.main, "")
        v.blocks(self.doc.body)
        todo = [e for r in (v.revs if s["n"] == "all" else [v.revs[int(s["n"])]]) for e in r["els"]]
        marks = []
        for e in todo:
            up = e.getparent()
            if up is None:
                continue
            tag, good = etree.QName(e).localname, etree.QName(e).localname in ("ins", "moveTo")
            if tag.endswith("PrChange"):
                old = next((c for c in e), None)
                up.remove(e)
                if not ok and old is not None:
                    for c in list(up):
                        if etree.QName(c).localname not in ("rPr", "sectPr", "ins", "del", "headerReference", "footerReference") or up.tag == RPR and etree.QName(c).localname not in ("ins", "del"):
                            up.remove(c)
                    if up.tag in F.ORDERS:
                        for c in list(old):
                            put_prop(up, c)
                    else:
                        up.extend(list(old))
            elif up.tag == RPR:
                marks.append((up.getparent().getparent(), good != ok))
                up.remove(e)
            elif up.tag == q("w:trPr"):
                up.remove(e)
                if good != ok:
                    tr = up.getparent()
                    t = tr.getparent()
                    t.remove(tr)
                    if t.tag == TBL and next(V._rows(t), None) is None:
                        self.drop(t)
            elif up.tag == q("w:numPr"):
                up.remove(e)
            elif good == ok:
                for x in e.iter(F.DELTEXT) if not good else ():
                    x.tag = F.T
                for c in list(e):
                    e.addprevious(c)
                up.remove(e)
            else:
                up.remove(e)
        for p, gone in reversed(marks):
            if gone and p.getnext() is not None and p.getnext().tag == P and p.find(f"{PPR}/{SECT}") is None:
                F.join(p, p.getnext())
            elif gone and not flat(p) and p.getparent() is not None and p.getparent().tag != TC and p.getnext() is not None and p.find(f"{PPR}/{SECT}") is None:
                p.getparent().remove(p)
        if s["n"] == "all":
            root = self.doc.xml(self.doc.main)
            for e in root.xpath("//w:moveFromRangeStart|//w:moveFromRangeEnd|//w:moveToRangeStart|//w:moveToRangeEnd|//w:tblPrChange|//w:tcPrChange|//w:trPrChange|//w:sectPrChange|//w:tblGridChange|//w:tblPrExChange", namespaces=NS):
                up, old = e.getparent(), next(iter(e), None)
                up.remove(e)
                if not ok and old is not None and etree.QName(e).localname != "tblGridChange" and "Range" not in e.tag:
                    for c in list(up):
                        if "Reference" not in c.tag:
                            up.remove(c)
                    up.extend(list(old))
        self.moved()
        n = len(v.revs) if s["n"] == "all" else 1
        return f"接受 {n} 处修改 | Accepted {n} changes" if ok else f"拒绝 {n} 处修改 | Rejected {n} changes"

    def do_comment(self, s: dict) -> str:
        name = self.doc.by_type("comments")
        if s.get("gone") is not None:
            i = str(s["gone"])
            x = self.doc.xml(name) if name else None
            for c in x if x is not None else ():
                if c.get(q("w:id")) == i:
                    x.remove(c)
                    self.doc.touch(name)
            for e in self.doc.body.xpath(".//w:commentRangeStart|.//w:commentRangeEnd|.//w:commentReference", namespaces=NS):
                if e.get(q("w:id")) == i:
                    r = e.getparent()
                    r.remove(e)
                    if r.tag == R and not any(c.tag != RPR for c in r):
                        r.getparent().remove(r)
            return "删除批注 | Comment deleted"
        text = F.clean(s["text"]).strip()
        if not text:
            raise EditError("批注是空的 | The comment is empty")
        if not name:
            name = self.doc.add_part("word/comments.xml", etree.tostring(etree.Element(q("w:comments"), nsmap={"w": F.W}), xml_declaration=True, encoding="UTF-8", standalone=True), COMMENTS)
            self.doc.relate(self.doc.main, "comments", name)
        x = self.doc.xml(name)
        i = max((int(c.get(q("w:id"))) for c in x if (c.get(q("w:id")) or "").isdigit()), default=-1) + 1
        c = el("w:comment", {"w:id": i, "w:author": self.who, "w:date": self.when, "w:initials": self.who[:1]})
        for line in text.split("\n"):
            p = el("w:p")
            put(p, 0, line)
            c.append(p)
        x.append(c)
        self.doc.touch(name)
        (p, a), (p2, b) = self.at(s["a"]), self.at(s["b"])
        F.isolate(p, a, len(flat(p)))
        F.isolate(p2, 0, b)
        fa, fb = flat(p), flat(p2)
        start, end = el("w:commentRangeStart", {"w:id": i}), el("w:commentRangeEnd", {"w:id": i})
        if a < len(fa):
            F._outer(fa[a].p, False).addprevious(start)
        else:
            p.append(start)
        if b and fb:
            F._outer(fb[b - 1].p, True).addnext(end)
        else:
            p2.append(end) if p2 is p or not fb else F._outer(fb[0].p, False).addprevious(end)
        end.addnext(el("w:r", None, el("w:commentReference", {"w:id": i})))
        return f"批注：{_short(text)} | Comment: {_short(text)}"

    def do_many(self, s: dict) -> str:
        """Several steps that count as one: one undo takes them back. Nothing is written when one of them does not work."""
        said = [self.do(x) for x in s["steps"]]
        if not said:
            raise EditError("没有要改的 | There is nothing to change")
        return str(s.get("say") or (said[0] if len(said) == 1 else f"{len(said)} 处一起改 | {len(said)} changes at once"))


class Table:
    """A table as rows and grid columns. Merged cells are where Word has them: gridSpan across, vMerge down."""

    def __init__(self, t):
        self.t = t
        self.read()

    def read(self) -> None:
        self.rows = list(V._rows(self.t))
        self.cells = [list(V._cells(r)) for r in self.rows]
        self.n = max((sum(self.span(c) for c in r) + self.before(i) for i, r in enumerate(self.cells)), default=0)

    def before(self, i: int) -> int:
        return int(V._n(V._val(self.rows[i].find(q("w:trPr")), "gridBefore"), 0))

    @staticmethod
    def span(c) -> int:
        return max(1, int(V._n(V._val(c.find(q("w:tcPr")), "gridSpan"), 1)))

    @staticmethod
    def set_span(c, n: int) -> None:
        pr = prop_box(c, q("w:tcPr"))
        drop_prop(pr, "gridSpan")
        if n > 1:
            put_prop(pr, el("w:gridSpan", {"w:val": n}))

    @staticmethod
    def set_merge(c, how: str | None) -> None:
        pr = prop_box(c, q("w:tcPr"))
        drop_prop(pr, "vMerge")
        if how:
            put_prop(pr, el("w:vMerge", {"w:val": "restart"} if how == "restart" else None))

    def row(self, i: int) -> list[tuple]:
        k, out = self.before(i), []
        for c in self.cells[i]:
            out.append((c, k, k + self.span(c)))
            k = out[-1][2]
        return out

    def find(self, tc) -> tuple[int, int, int]:
        for i in range(len(self.rows)):
            for c, a, b in self.row(i):
                if c is tc:
                    return i, a, b
        raise EditError("找不到这个单元格 | That cell is not there")

    def under(self, i: int, a: int) -> str | None:
        """How the cell at grid column a of row i is merged downwards."""
        c = next((c for c, x, _ in self.row(i) if x == a), None) if 0 <= i < len(self.rows) else None
        return V._merge(c) if c is not None else None

    def down(self, r: int, tc) -> int:
        """The last row a merged cell reaches."""
        i, a, _ = self.find(tc)
        while V._merge(tc) and i + 1 < len(self.rows) and self.under(i + 1, a) == "continue":
            i += 1
        return max(r, i)

    @staticmethod
    def blank(c):
        """An empty cell that looks like c."""
        n = el("w:tc")
        pr = c.find(q("w:tcPr"))
        if pr is not None:
            n.append(copy.deepcopy(pr))
            drop_prop(n[0], "gridSpan", "vMerge", "hMerge")
        p, src = el("w:p"), next(c.iter(P), None)
        if src is not None and src.find(PPR) is not None:
            p.append(copy.deepcopy(src.find(PPR)))
            drop_prop(p[0], "sectPr", "pPrChange", "pageBreakBefore")
            m = p[0].find(RPR)
            drop_prop(m, "ins", "del", "rPrChange")
        r = next((x for x in src.iter(R) if x.find(RPR) is not None), None) if src is not None else None
        if r is not None:
            m = copy.deepcopy(r.find(RPR))
            drop_prop(m, "rPrChange", "vertAlign")
            put_prop(prop_box(p, PPR), m)
        n.append(p)
        return n

    def add_row(self, i: int, below: bool, track=None) -> None:
        tr = el("w:tr")
        pr = self.rows[i].find(q("w:trPr"))
        if pr is not None:
            tr.append(copy.deepcopy(pr))
            drop_prop(tr[0], "tblHeader", "ins", "del", "trPrChange")
        for c, a, b in self.row(i):
            n = self.blank(c)
            self.set_span(n, b - a)
            if (self.under(i + 1, a) if below else V._merge(c)) == "continue":
                self.set_merge(n, "continue")
            tr.append(n)
        if track:
            put_prop(prop_box(tr, q("w:trPr")), el("w:ins", track.attrs()))
        self.rows[i].addnext(tr) if below else self.rows[i].addprevious(tr)

    def del_rows(self, r0: int, r1: int) -> None:
        if r1 + 1 < len(self.rows):
            for c, a, _ in self.row(r1 + 1):
                if V._merge(c) == "continue" and not (r0 and self.under(r0 - 1, a)):
                    self.set_merge(c, "restart" if self.under(r1 + 2, a) == "continue" else None)
        for r in self.rows[r0:r1 + 1]:
            r.getparent().remove(r)

    def grid(self) -> list[float]:
        g = [V._n(x.get(q("w:w"))) for x in self.t.findall(f"{q('w:tblGrid')}/{q('w:gridCol')}")]
        return g if len(g) == self.n and all(g) else [round(sum(g) / self.n) if sum(g) else 1440] * self.n

    def set_grid(self, g: list[float]) -> None:
        x = self.t.find(q("w:tblGrid"))
        if x is None:
            x = el("w:tblGrid")
            self.t.find(q("w:tblPr")).addnext(x) if self.t.find(q("w:tblPr")) is not None else self.t.insert(0, x)
        for c in x.findall(q("w:gridCol")):
            x.remove(c)
        for i, w in enumerate(g):
            x.insert(i, el("w:gridCol", {"w:w": round(w)}))
        self.read()
        for i in range(len(self.rows)):
            for c, a, b in self.row(i):
                pr = prop_box(c, q("w:tcPr"))
                w = pr.find(q("w:tcW"))
                if w is None or w.get(q("w:type")) != "pct":
                    put_prop(pr, el("w:tcW", {"w:w": round(sum(g[a:b])), "w:type": "dxa"}))
        w = self.t.find(f"{q('w:tblPr')}/{q('w:tblW')}")
        if w is not None and w.get(q("w:type")) == "dxa":
            w.set(q("w:w"), str(round(sum(g))))

    def widths(self, cols: list[float]) -> None:
        if len(cols) != self.n:
            raise EditError("列数对不上，页面已重新读取 | The columns do not match. The page was read again")
        self.set_grid([w * 20 for w in cols])

    def add_col(self, at: int) -> None:
        g = self.grid()
        w, total = g[min(at, self.n - 1)], sum(g)
        for i in range(len(self.rows)):
            row = self.row(i)
            hit = next(((c, a, b) for c, a, b in row if a < at < b), None)
            if hit:
                self.set_span(hit[0], hit[2] - hit[1] + 1)
                continue
            left, right = next((c for c, _, b in row if b == at), None), next((c for c, a, _ in row if a == at), None)
            if left is None and right is None:
                continue
            n = self.blank(left if left is not None else right)
            left.addnext(n) if left is not None else right.addprevious(n)
        g.insert(at, w)
        self.read()
        self.set_grid([x * total / sum(g) for x in g])

    def del_cols(self, g0: int, g1: int) -> None:
        g = self.grid()
        for i in range(len(self.rows)):
            for c, a, b in self.row(i):
                over = min(b, g1) - max(a, g0)
                if over > 0:
                    if over >= b - a:
                        c.getparent().remove(c)
                    else:
                        self.set_span(c, b - a - over)
        for r in list(self.rows):
            if next(V._cells(r), None) is None:
                r.getparent().remove(r)
        del g[g0:g1]
        self.read()
        self.set_grid(g[:self.n] if len(g) >= self.n else g + [1440] * (self.n - len(g)))

    def merge(self, r0: int, r1: int, g0: int, g1: int) -> None:
        go = True
        while go:                                                # a merged cell that sticks out makes the area larger, as in Word
            go = False
            for i in range(r0, r1 + 1):
                for c, a, b in self.row(i):
                    if a < g1 and b > g0:
                        e = self.down(i, c)
                        s = i
                        while s and V._merge(c) and self.under(s, a) == "continue" and self.under(s - 1, a):
                            s -= 1
                        new = (min(r0, s), max(r1, e), min(g0, a), max(g1, b))
                        if new != (r0, r1, g0, g1):
                            r0, r1, g0, g1, go = *new, True
        if r0 == r1 and sum(1 for _, a, b in self.row(r0) if a < g1 and b > g0) < 2:
            raise EditError("先选两个以上的格子 | Select two or more cells first")
        top = None
        for i in range(r0, r1 + 1):
            hit = [c for c, a, b in self.row(i) if a < g1 and b > g0]
            if not hit:
                continue
            first = hit[0]
            top = first if top is None else top
            for c in hit:
                if c is not top:
                    for n in [x for x in c if x.tag != q("w:tcPr")]:
                        if n.tag != P or text_of(n):
                            top.append(n)
                    if c is not first:
                        c.getparent().remove(c)
            self.set_span(first, g1 - g0)
            self.set_merge(first, ("restart" if first is top else "continue") if r1 > r0 else None)
            if first is not top and not any(x.tag == P for x in first):
                first.append(el("w:p"))
        ps = [x for x in top if x.tag == P]
        if len(ps) > 1 and not text_of(ps[0]) and ps[0].find(f"{PPR}/{SECT}") is None:
            top.remove(ps[0])
        if len(top) and top[-1].tag != P:
            top.append(el("w:p"))
        self.read()
        self.set_grid(self.grid())

    def unmerge(self, tc) -> None:
        i, a, b = self.find(tc)
        end = self.down(i, tc)
        if b - a < 2 and end == i:
            raise EditError("这个格子没有合并过 | This cell is not merged")
        for r in range(i, end + 1):
            c = next(c for c, x, _ in self.row(r) if x == a)
            self.set_merge(c, None)
            self.set_span(c, 1)
            for _ in range(b - a - 1):
                c.addnext(self.blank(c))
        self.read()
        self.set_grid(self.grid())


def drawing(rid: str, w: float, h: float, n: int, alt: str) -> etree._Element:
    cx, cy = round(w * 12700), round(h * 12700)
    x = etree.fromstring(f"""<w:drawing xmlns:w="{F.W}" xmlns:wp="{NS['wp']}" xmlns:a="{NS['a']}" xmlns:pic="{NS['pic']}" xmlns:r="{NS['r']}"><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>\
<wp:docPr id="{n}" name="Picture {n}"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="{NS['pic']}"><pic:pic><pic:nvPicPr>\
<pic:cNvPr id="{n}" name="Picture {n}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>\
<a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing>""")
    if alt:
        x.find(f".//{q('wp:docPr')}").set("descr", alt)
    return x


def apply(path: Path, step: dict) -> tuple[bytes, str]:
    with F.Doc(path) as d:
        say = Edit(d, step).do(step)
        return d.save(), say
