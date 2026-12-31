"""A Word file and one paragraph of it as plain text, both ways (docs/EDITORS.md, "Word").

`Doc` is the package: a part nobody touched is copied into the new file as its compressed bytes, so it is the same byte for byte.

A paragraph is one string to the page and to every step: letters, and one character for each thing that is not a letter (tab, line break,
picture, note mark, formula). `pieces(p)` is the only place that says what is in that string; the view draws from it and the steps cut and
write by it, so a caret on the page and a place in the file cannot mean two things. What has no width (field codes, bookmarks, comment
marks, deleted text of tracked changes) is not in the string and stays in the file."""
from __future__ import annotations

import copy
import io
import re
import zipfile
from pathlib import Path, PurePosixPath
from posixpath import normpath, relpath

from lxml import etree

from . import EditError

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
NS = {"w": W, "r": RNS, "mc": MC, "m": M, "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing", "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
      "c": "http://schemas.openxmlformats.org/drawingml/2006/chart", "v": "urn:schemas-microsoft-com:vml",
      "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"}
OBJ = "\ufffc"
PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, remove_blank_text=False)


def q(name: str) -> str:
    a, b = name.split(":")
    return f"{{{NS[a]}}}{b}"


P, R, T, PPR, RPR, TBL, TR, TC, SDT, SDTC, SECT = (q("w:" + x) for x in ("p", "r", "t", "pPr", "rPr", "tbl", "tr", "tc", "sdt", "sdtContent", "sectPr"))
INS, DEL, MFROM, MTO, LINK, FSIMPLE, FCHAR, VAL = (q("w:" + x) for x in ("ins", "del", "moveFrom", "moveTo", "hyperlink", "fldSimple", "fldChar", "val"))
ALT, CHOICE, FALLBACK = f"{{{MC}}}AlternateContent", f"{{{MC}}}Choice", f"{{{MC}}}Fallback"
TXBX = q("w:txbxContent")


def el(name: str, attrs: dict | None = None, *kids) -> etree._Element:
    n = etree.Element(q(name), {q(k) if ":" in k else k: str(v) for k, v in (attrs or {}).items()}, nsmap={"w": W} if name.startswith("w:") else None)
    n.extend(kids)
    return n


# ------------------------------------------------------------------ the package

class Doc:
    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            self.zip = zipfile.ZipFile(self.path)
        except zipfile.BadZipFile:
            raise EditError("这不是 Word 的 .docx 文件（可能是旧的 .doc，或加了密码） | This is not a Word .docx file (an old .doc, or one with a password)") from None
        self.info = {i.filename: i for i in self.zip.infolist()}
        if sum(i.file_size for i in self.info.values()) > 1 << 30:
            raise EditError("这个文件解开后太大 | This file is too large once unpacked")
        self.trees: dict[str, etree._Element] = {}
        self.new: dict[str, bytes] = {}
        self.dirty: set[str] = set()
        self.main = next((t for ty, t, _ in self.rels("").values() if ty.endswith("/officeDocument")), "word/document.xml")
        root = self.xml(self.main)
        if root is None or root.tag != q("w:document") or root.find(q("w:body")) is None:
            raise EditError("这个 Word 文件用了少见的格式（严格 Open XML），请在 Word 里另存为普通 .docx 再打开 | This file uses strict Open XML: save it in Word as a normal .docx first")
        self.body = root.find(q("w:body"))

    def close(self) -> None:
        self.zip.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def read(self, name: str) -> bytes | None:
        return self.new[name] if name in self.new else self.zip.read(name) if name in self.info else None

    def xml(self, name: str) -> etree._Element | None:
        if name not in self.trees:
            b = self.read(name)
            if b is None:
                return None
            self.trees[name] = etree.fromstring(b, PARSER)
        return self.trees[name]

    def touch(self, name: str) -> None:
        self.dirty.add(name)

    @staticmethod
    def rels_name(part: str) -> str:
        p = PurePosixPath(part)
        return f"{p.parent}/_rels/{p.name}.rels" if part else "_rels/.rels"

    def rels(self, part: str) -> dict[str, tuple[str, str, bool]]:
        """id: (type, the part it leads to or the address, is it an address)."""
        x = self.xml(self.rels_name(part))
        base = str(PurePosixPath(part).parent) if part else ""
        out = {}
        for r in x if x is not None else ():
            if r.tag == f"{{{PR}}}Relationship":
                t, ext = r.get("Target") or "", r.get("TargetMode") == "External"
                out[r.get("Id")] = (r.get("Type") or "", t if ext else t.lstrip("/") if t.startswith("/") else normpath(f"{base}/{t}").lstrip("./"), ext)
        return out

    def by_type(self, kind: str) -> str | None:
        return next((t for ty, t, ext in self.rels(self.main).values() if ty.endswith("/" + kind) and not ext), None)

    def relate(self, part: str, kind: str, target: str, external: bool = False) -> str:
        """The id of a relationship, an existing one when there is one."""
        for i, (ty, t, ext) in self.rels(part).items():
            if t == target and ext == external and ty.endswith("/" + kind):
                return i
        name = self.rels_name(part)
        if self.xml(name) is None:
            self.trees[name] = etree.Element(f"{{{PR}}}Relationships", nsmap={None: PR})
        x, have = self.trees[name], self.rels(part)
        i = next(f"rId{n}" for n in range(len(have) + 1, len(have) * 2 + 9999) if f"rId{n}" not in have)
        a = {"Id": i, "Type": f"{RNS}/{kind}", "Target": target if external else relpath("/" + target, "/" + str(PurePosixPath(part).parent))}
        if external:
            a["TargetMode"] = "External"
        etree.SubElement(x, f"{{{PR}}}Relationship", a)
        self.touch(name)
        return i

    def add_part(self, name: str, blob: bytes, ctype: str, ext: str | None = None) -> str:
        """A new part under a free name (word/media/image{}.png), with its content type."""
        if "{}" in name:
            name = next(name.format(n) for n in range(1, 99999) if name.format(n) not in self.info and name.format(n) not in self.new)
        self.new[name] = blob
        x = self.xml("[Content_Types].xml")
        if ext:
            if not any(d.tag == f"{{{CT}}}Default" and (d.get("Extension") or "").lower() == ext for d in x):
                x.insert(0, etree.Element(f"{{{CT}}}Default", {"Extension": ext, "ContentType": ctype}))
        else:
            etree.SubElement(x, f"{{{CT}}}Override", {"PartName": "/" + name, "ContentType": ctype})
        self.touch("[Content_Types].xml")
        return name

    def save(self) -> bytes:
        for n in self.dirty:
            self.new[n] = etree.tostring(self.trees[n], xml_declaration=True, encoding="UTF-8", standalone=True)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z, self.path.open("rb") as src:
            for i in self.zip.infolist():
                if i.filename in self.new:
                    z.writestr(zipfile.ZipInfo(i.filename, i.date_time), self.new[i.filename], zipfile.ZIP_DEFLATED, 4)
                    continue
                src.seek(i.header_offset)                       # as it is, still packed: a part with forty pictures costs nothing
                h = src.read(30)
                src.seek(i.header_offset + 30 + int.from_bytes(h[26:28], "little") + int.from_bytes(h[28:30], "little"))
                c = copy.copy(i)
                c.flag_bits &= ~8
                c.extra = b""
                c.header_offset = z.fp.tell()
                z.fp.write(c.FileHeader(False))
                z.fp.write(src.read(i.compress_size))
                z.filelist.append(c)
                z.NameToInfo[c.filename] = c
                z.start_dir = z.fp.tell()
            for n, b in self.new.items():
                if n not in self.info:
                    z.writestr(n, b)
        return out.getvalue()


def paragraphs(root: etree._Element) -> list[etree._Element]:
    """Every paragraph of a part in order, without the ones inside text boxes (they are drawn with the picture they belong to)."""
    return _paras(root)


_paras = etree.XPath("descendant::w:p[not(ancestor::w:txbxContent)]", namespaces=NS)


# ------------------------------------------------------------------ one paragraph as a string

class Field:
    __slots__ = ("begin", "end", "instr", "shown")

    def __init__(self, begin):
        self.begin, self.end, self.instr, self.shown = begin, None, "", False


class Piece:
    """kind: t text, tab, br, page, sym, obj, note, math, char; dead (deleted text), zero (no width; nothing of it is in the string)."""
    __slots__ = ("kind", "text", "el", "run", "box", "field")

    def __init__(self, kind, text, el_, run, box, field):
        self.kind, self.text, self.el, self.run, self.box, self.field = kind, text, el_, run, box, field


def ttext(t: etree._Element) -> str:
    s = t.text or ""
    if t.get(XML_SPACE) != "preserve":
        s = s.strip(" \t\r\n")
    return re.sub(r"[\t\r\n\x0b\x0c]", " ", s)


def settext(t: etree._Element, s: str) -> None:
    t.text = s
    if s != s.strip() or "  " in s:
        t.set(XML_SPACE, "preserve")


LEAF = {q("w:tab"): ("tab", "\t"), q("w:ptab"): ("tab", "\t"), q("w:cr"): ("br", "\n"), q("w:noBreakHyphen"): ("char", "\u2011"), q("w:softHyphen"): ("char", "\u00ad"),
        q("w:sym"): ("sym", OBJ), q("w:drawing"): ("obj", OBJ), q("w:pict"): ("obj", OBJ), q("w:object"): ("obj", OBJ), q("w:footnoteReference"): ("note", OBJ),
        q("w:endnoteReference"): ("note", OBJ), q("w:footnoteRef"): ("note", OBJ), q("w:endnoteRef"): ("note", OBJ), q("w:ruby"): ("obj", OBJ), q("w:pgNum"): ("obj", OBJ)}
BR, DELTEXT, INSTR = q("w:br"), q("w:delText"), q("w:instrText")
MATH = (f"{{{M}}}oMath", f"{{{M}}}oMathPara")
LISTED = {q("w:" + x) for x in ("commentRangeStart", "commentRangeEnd", "commentReference", "bookmarkStart")}      # no width, but the view wants to know


def pieces(p: etree._Element) -> list[Piece]:
    out: list[Piece] = []
    open_: list[Field] = []

    def run(r, box, dead):
        for c in r:
            t = c.tag
            if t == RPR or not isinstance(t, str):
                continue
            f = open_[-1] if open_ else None
            hidden = any(not x.shown for x in open_)
            if t == FCHAR:
                k = c.get(q("w:fldCharType"))
                if k == "begin":
                    open_.append(Field(r))
                elif k == "separate" and f:
                    f.shown = True
                elif k == "end" and f:
                    f.end = r
                    open_.pop()
                continue
            if t == INSTR:
                if f and not f.shown:
                    f.instr += c.text or ""
                continue
            if t == T or t == DELTEXT:
                s = ttext(c)
                out.append(Piece("dead" if dead or t == DELTEXT else "zero" if hidden else "t", s, c, r, box, f))
                continue
            if t == BR:
                k = ("page", "\f") if c.get(q("w:type")) in ("page", "column") else ("br", "\n")
            elif t in LEAF:
                k = LEAF[t]
            elif t == ALT:
                k = ("obj", OBJ)
            elif t in LISTED:
                out.append(Piece("zero", "", c, r, box, f))
                continue
            else:
                continue
            out.append(Piece("dead" if dead else "zero" if hidden else k[0], k[1], c, r, box, f))

    def walk(node, box, dead):
        for c in node:
            t = c.tag
            if t == R:
                run(c, box, dead)
            elif t == PPR or not isinstance(t, str):
                continue
            elif t in MATH:
                out.append(Piece("dead" if dead else "math", OBJ, c, None, box, open_[-1] if open_ else None))
            elif t in LISTED:
                out.append(Piece("zero", "", c, None, box, None))
            elif t == ALT:
                ch = c.find(CHOICE)
                if ch is not None:
                    walk(ch, box, dead)
            elif len(c):
                walk(c, (*box, c), dead or t in (DEL, MFROM))
    walk(p, (), False)
    return out


class Atom:
    __slots__ = ("ch", "i", "p")

    def __init__(self, ch, i, p):
        self.ch, self.i, self.p = ch, i, p


def flat(p: etree._Element) -> list[Atom]:
    return [Atom(ch, i, x) for x in pieces(p) if x.kind not in ("dead", "zero") for i, ch in enumerate(x.text)]


def text_of(p: etree._Element) -> str:
    return "".join(x.text for x in pieces(p) if x.kind not in ("dead", "zero"))


def points(s: str, off: int) -> int:
    """The page counts in UTF-16 units, Python in characters: an emoji is two there and one here."""
    if s.isascii() or all(c < "\U00010000" for c in s):
        return max(0, min(off, len(s)))
    n = 0
    for i, c in enumerate(s):
        if n >= off:
            return i
        n += 2 if c >= "\U00010000" else 1
    return len(s)


# ------------------------------------------------------------------ properties in the order the schema wants

RPR_ORDER = ["ins", "del", "moveFrom", "moveTo", "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow", "emboss", "imprint", "noProof",
             "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText",
             "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath", "rPrChange"]
PPR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens",
             "kinsoku", "wordWrap", "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid", "spacing", "ind",
             "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc", "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle",
             "rPr", "sectPr", "pPrChange"]
TCPR_ORDER = ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd", "noWrap", "tcMar", "textDirection", "tcFitText", "vAlign", "hideMark"]
TRPR_ORDER = ["cnfStyle", "divId", "gridBefore", "gridAfter", "wBefore", "wAfter", "cantSplit", "trHeight", "tblHeader", "tblCellSpacing", "jc", "hidden", "ins", "del", "trPrChange"]
ORDERS = {RPR: RPR_ORDER, PPR: PPR_ORDER, q("w:tcPr"): TCPR_ORDER, q("w:trPr"): TRPR_ORDER}


def put_prop(pr: etree._Element, child: etree._Element) -> etree._Element:
    """Set one property: replaces the one of that name, else goes where the schema has it."""
    old = pr.find(child.tag)
    if old is not None:
        pr.replace(old, child)
        return child
    order = ORDERS[pr.tag]
    rank = order.index(etree.QName(child).localname)
    for i, c in enumerate(pr):
        n = etree.QName(c).localname if isinstance(c.tag, str) and c.tag.startswith(f"{{{W}}}") else ""
        if (order.index(n) if n in order else 999) > rank:
            pr.insert(i, child)
            return child
    pr.append(child)
    return child


def drop_prop(pr: etree._Element | None, *names: str) -> None:
    for n in names:
        for c in pr.findall(q("w:" + n)) if pr is not None else ():
            pr.remove(c)


def prop_box(n: etree._Element, tag: str) -> etree._Element:
    """The pPr of a paragraph, the rPr of a run or a paragraph mark, the tcPr of a cell: made when it is missing, where the schema has it."""
    x = n.find(tag)
    if x is None:
        x = etree.Element(tag)
        if n.tag in ORDERS:
            return put_prop(n, x)
        n.insert(1 if len(n) and n[0].tag == q("w:tblPrEx") else 0, x)
    return x


def mark_rpr(p: etree._Element) -> etree._Element | None:
    """The format of the paragraph mark, which is what new text in an empty paragraph gets; a copy without its change marks."""
    r = p.find(f"{PPR}/{RPR}")
    if r is None:
        return None
    r = copy.deepcopy(r)
    drop_prop(r, "ins", "del", "moveFrom", "moveTo", "rPrChange")
    return r if len(r) else None


# ------------------------------------------------------------------ cutting and writing

class Track:
    """Who and when, for changes written as tracked changes. None = the file does not track."""

    def __init__(self, root: etree._Element, who: str, when: str):
        self.root, self.who, self.when, self.n = root, who, when, None

    def attrs(self) -> dict:
        if self.n is None:
            self.n = max((int(v) for v in self.root.xpath("//@w:id", namespaces=NS) if v.lstrip("-").isdigit()), default=0)
        self.n += 1
        return {"w:id": self.n, "w:author": self.who, "w:date": self.when}

    def mine(self, box) -> etree._Element | None:
        return next((c for c in reversed(box) if c.tag == INS and c.get(q("w:author")) == self.who), None)


def split_run(run: etree._Element, leaf: etree._Element, i: int) -> etree._Element:
    """Cut a run before character i of a leaf; returns the second half, which has the same properties."""
    b = etree.Element(R, run.attrib)
    pr = run.find(RPR)
    if pr is not None:
        b.append(copy.deepcopy(pr))
    if i > 0:
        s = ttext(leaf)
        rest = copy.copy(leaf)
        settext(leaf, s[:i])
        settext(rest, s[i:])
        leaf.addnext(rest)
        leaf = rest
    for c in [leaf, *leaf.itersiblings()]:
        b.append(c)
    run.addnext(b)
    return b


def split_box(box: etree._Element, child: etree._Element) -> etree._Element:
    """Cut a container (link, insertion, content control) so that child begins the second one."""
    b = etree.Element(box.tag, box.attrib, nsmap=box.nsmap)
    for c in box:
        if etree.QName(c).localname.endswith("Pr"):
            b.append(copy.deepcopy(c))
            drop_prop(b[-1], "id")
    for c in [child, *child.itersiblings()]:
        b.append(c)
    box.addnext(b)
    return b


def isolate(p: etree._Element, a: int, b: int) -> list[Piece]:
    """Cut runs so that [a, b) is made of whole runs; the pieces of that part."""
    for off in (b, a):
        at = flat(p)
        if 0 < off < len(at) and at[off].p.run is not None and at[off].p.run is at[off - 1].p.run:
            split_run(at[off].p.run, at[off].p.el, at[off].i)
    seen, out = set(), []
    for x in flat(p)[a:b]:
        if id(x.p) not in seen:
            seen.add(id(x.p))
            out.append(x.p)
    return out


def tidy(p: etree._Element, run: etree._Element) -> None:
    """A run without content goes, and the containers that held only it."""
    if any(c.tag != RPR for c in run):
        return
    up = run.getparent()
    if up is None or (up.tag == SDTC and len(up) == 1):
        return
    up.remove(run)
    while up is not p and up is not None and up.tag != SDTC and not any(isinstance(c.tag, str) and not etree.QName(c).localname.endswith("Pr") for c in up):
        up, gone = up.getparent(), up
        up.remove(gone)


def cut(p: etree._Element, a: int, b: int, track: Track | None = None) -> None:
    """Delete [a, b) of the string. Runs keep their properties; a field whose whole result went goes too; bookmarks stay."""
    if a >= b:
        return
    if track:
        for x in isolate(p, a, b):
            mine = track.mine(x.box)
            if x.run is None or mine is not None:
                n = x.run if x.run is not None else x.el
                if x.run is not None:
                    x.run.remove(x.el)
                    tidy(p, x.run)
                else:
                    n.getparent().remove(n)
            elif x.run.getparent().tag != DEL:
                for t in x.run.findall(T):
                    s, sp = ttext(t), t.get(XML_SPACE)
                    t.tag, t.text = DELTEXT, s
                    if sp:
                        t.set(XML_SPACE, sp)
                d = el("w:del", track.attrs())
                x.run.addprevious(d)
                d.append(x.run)
        return
    at = flat(p)[a:b]
    full = {id(f): f for x in at if (f := x.p.field) and f.end is not None}
    by: dict[int, tuple[Piece, list[int]]] = {}
    for x in at:
        by.setdefault(id(x.p), (x.p, []))[1].append(x.i)
    for x, idx in by.values():
        if x.kind == "t" and len(idx) < len(x.text):
            settext(x.el, x.text[:idx[0]] + x.text[idx[-1] + 1:])
        else:
            x.el.getparent().remove(x.el)
        if x.run is not None:
            tidy(p, x.run)
    if full:
        left = {id(y.field.begin) for y in pieces(p) if y.field and y.kind not in ("dead", "zero")}
        for f in full.values():
            if id(f.begin) not in left:
                _drop_field(p, f)


def _drop_field(p: etree._Element, f: Field) -> None:
    runs, on = [], False
    for r in p.iter(R):
        on = on or r is f.begin
        if on:
            runs.append(r)
        if r is f.end:
            break
    for r in runs:
        for c in list(r):
            if c.tag in (FCHAR, INSTR) or c.tag == q("w:delInstrText"):
                r.remove(c)
        tidy(p, r)


def _special(x: Piece, track: Track | None) -> bool:
    """Text typed at the edge of a link, a field or somebody's insertion does not belong to it."""
    return bool((x.field and x.field.end is not None) or any(c.tag in (LINK, FSIMPLE) or (c.tag == INS and not (track and c.get(q("w:author")) == track.who)) for c in x.box))


def _outer(x: Piece, after: bool) -> etree._Element:
    """The node next to which text stands when it must not be inside the link or the field of x."""
    n = (x.field.end if after else x.field.begin) if x.field and x.field.end is not None else x.run if x.run is not None else x.el
    up = n
    while up.getparent() is not None and up.getparent().tag != P:
        up = up.getparent()
        if up.tag in (LINK, FSIMPLE, INS):
            n = up
    return n


def leaves(text: str) -> list[etree._Element]:
    out = []
    for s in re.split(r"([\t\n\f])", text):
        if s in ("\t", "\n", "\f"):
            out.append(el("w:tab") if s == "\t" else el("w:br", {"w:type": "page"} if s == "\f" else None))
        elif s:
            t = el("w:t")
            settext(t, s)
            out.append(t)
    return out


CLEAN = re.compile("[\x00-\x08\x0b\x0e-\x1f\ufffe\uffff\ufffc\u200b\ud800-\udfff]")


def clean(s: object) -> str:
    """What may be written into the file: no control characters, no place holders of the page."""
    return CLEAN.sub("", str(s or "").replace("\r\n", "\n").replace("\r", "\n"))


def put(p: etree._Element, off: int, text: str, track: Track | None = None) -> int:
    """Write text at a place of the string. It takes the format of the letter before it, as in Word. Returns how many characters came in."""
    text = clean(text)
    if not text:
        return 0
    at = flat(p)
    prev, nxt = at[off - 1].p if off else None, at[off].p if off < len(at) else None
    same = prev is not None and nxt is not None and prev.box == nxt.box and prev.field is nxt.field
    like, side = None, 0
    if prev is not None and prev.run is not None and (same or not _special(prev, track)):
        like, side = prev, 1
    elif nxt is not None and nxt.run is not None and (same or not _special(nxt, track)):
        like, side = nxt, 0
    for c in reversed(like.box if like else ()):                # typing into a prompt of a content control: it is an answer now
        pr = c.getparent().find(q("w:sdtPr")) if c.tag == SDTC else None
        if pr is not None and pr.find(q("w:showingPlcHdr")) is not None:
            drop_prop(pr, "showingPlcHdr")
            drop_prop(like.run.find(RPR), "rStyle")
    if like is None or (track and track.mine(like.box) is None):
        r = el("w:r")
        src = like.run.find(RPR) if like else None
        if src is not None:
            src = copy.deepcopy(src)
        elif like is None and prev is None and nxt is None:
            src = mark_rpr(p)
        elif like is None:
            x = prev or nxt
            src = copy.deepcopy(x.run.find(RPR)) if x.run is not None and x.run.find(RPR) is not None else None
            if any(c.tag == LINK for c in x.box) or (x.field and "HYPERLINK" in x.field.instr):
                drop_prop(src, "rStyle", "color", "u")
        if src is not None:
            drop_prop(src, "rPrChange")
            r.append(src)
        r.extend(leaves(text))
        node = el("w:ins", track.attrs(), r) if track else r
        if like is None:
            if prev is not None:
                _outer(prev, True).addnext(node)
            elif nxt is not None:
                _outer(nxt, False).addprevious(node)
            else:
                p.append(node)
            return len(text)
        if nxt is not None and prev is not None and nxt.run is prev.run:
            split_run(prev.run, nxt.el, at[off].i)
        ref = like.run
        while (up := ref.getparent()).tag == INS:                # an insertion is not put inside another one
            if side and ref.getnext() is not None:
                split_box(up, ref.getnext())
            elif not side and ref.getprevious() is not None:
                split_box(up, ref)
                up = ref.getparent()
            ref = up
        ref.addnext(node) if side else ref.addprevious(node)
        return len(text)
    x, i = (prev, at[off - 1].i + 1) if side else (nxt, at[off].i)
    if x.kind == "t" and not re.search(r"[\t\n\f]", text):
        settext(x.el, x.text[:i] + text + x.text[i:])
        return len(text)
    new = leaves(text)
    if x.kind == "t" and 0 < i < len(x.text):
        rest = copy.copy(x.el)
        settext(rest, x.text[i:])
        settext(x.el, x.text[:i])
        x.el.addnext(rest)
        i = len(x.text)
    if i or side:
        for n in reversed(new):
            x.el.addnext(n)
    else:
        for n in new:
            x.el.addprevious(n)
    return len(text)


def split(p: etree._Element, at: int, nxt_style: str | None = None) -> etree._Element:
    """Enter. The first half stays the node it is; a paragraph that ends a section keeps ending it with its second half."""
    ppr, s = p.find(PPR), flat(p)
    new = etree.Element(P, nsmap=p.nsmap)
    if at <= 0 and s:                                            # in front of everything: what is there keeps its node, its bookmarks and its place in the contents
        if ppr is not None:
            new.append(copy.deepcopy(ppr))
            drop_prop(new[0], "sectPr", "pPrChange")
            drop_prop(ppr, "pageBreakBefore")
        p.addprevious(new)
        return p
    if ppr is not None:
        c = copy.deepcopy(ppr)
        drop_prop(c, "pageBreakBefore", "pPrChange")
        drop_prop(ppr, "sectPr")
        new.append(c)
    if at < len(s):
        x = s[at].p
        n = x.run if x.run is not None else x.el
        if x.run is not None and x.run is s[at - 1].p.run:
            n = split_run(x.run, x.el, s[at].i)
        elif x.field and x.field is not s[at - 1].p.field and any(r is x.field.begin for r in p.iter(R)):
            n = x.field.begin                                     # the code of a field goes with its result
        while n.getparent() is not p:
            box = n.getparent()
            n = split_box(box, n) if any(isinstance(c.tag, str) and not etree.QName(c).localname.endswith("Pr") for c in n.itersiblings(preceding=True)) else box
        new.extend([n, *n.itersiblings()])
    else:
        last = next((x.p.run.find(RPR) for x in reversed(s) if x.p.run is not None), None)
        if nxt_style is not None:
            keep = new.find(f"{PPR}/{SECT}")
            for c in list(new):
                new.remove(c)
            if nxt_style or keep is not None:
                pr = prop_box(new, PPR)
                if nxt_style:
                    pr.append(el("w:pStyle", {"w:val": nxt_style}))
                if keep is not None:
                    pr.append(keep)
        elif last is not None:
            c = copy.deepcopy(last)
            drop_prop(c, "rPrChange", "vertAlign")
            pr = prop_box(new, PPR)
            drop_prop(pr, "rPr")
            put_prop(pr, c)
    p.addnext(new)
    return new


def join(p: etree._Element, n: etree._Element) -> None:
    """The content of n goes to the end of p; an empty p takes the look of n. The two must be neighbours."""
    a, b = p.find(PPR), n.find(PPR)
    sect = b.find(SECT) if b is not None else None
    if not flat(p):
        if a is not None:
            p.remove(a)
        if b is not None:
            p.insert(0, b)
    elif sect is not None:
        put_prop(prop_box(p, PPR), sect)
    for c in list(n):
        if c.tag != PPR:
            p.append(c)
    n.getparent().remove(n)


def ranges_runs(p: etree._Element, a: int, b: int) -> list[etree._Element]:
    out = []
    for x in isolate(p, a, b):
        if x.run is not None and not any(x.run is r for r in out):
            out.append(x.run)
    return out
