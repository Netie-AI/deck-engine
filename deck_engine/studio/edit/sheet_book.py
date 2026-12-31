"""A workbook as its own XML parts, changed in place.

Nothing is loaded into a model and written out again: a part that a step does not touch goes into the new file with the very bytes it had,
compressed as it was. Of a sheet only the rows that changed are written again; shared strings and styles only ever grow. A Book is one
version: clone() shares everything that does not change, so undo and redo find the parsed version again."""
from __future__ import annotations

import posixpath
import re
import struct
import zipfile
import zlib
from html import unescape
from io import BytesIO
from xml.sax.saxutils import escape

from lxml import etree

from . import EditError

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
XM = "http://schemas.microsoft.com/office/excel/2006/main"
MAX_R, MAX_C = 1048576, 16384
MOST = 1500 * 1024 * 1024
ORDER = ("sheetPr dimension sheetViews sheetFormatPr cols sheetData sheetCalcPr sheetProtection protectedRanges scenarios autoFilter sortState "
         "dataConsolidate customSheetViews mergeCells phoneticPr conditionalFormatting dataValidations hyperlinks printOptions pageMargins pageSetup "
         "headerFooter rowBreaks colBreaks customProperties cellWatches ignoredErrors smartTags drawing legacyDrawing legacyDrawingHF drawingHF picture "
         "oleObjects controls webPublishItems tableParts extLst").split()


def q(t: str) -> str:
    return f"{{{M}}}{t}"


def local(e) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def xml(blob: bytes):
    if b"<!DOCTYPE" in blob[:2000]:
        raise EditError("这个文件里有不该有的内容，没有打开 | This file holds something it should not, so it was not opened")
    return etree.fromstring(blob, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, remove_blank_text=False))


def dump(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


# ---------- addresses

_COL: dict[int, str] = {}
_NUM: dict[str, int] = {}


def col(n: int) -> str:
    s = _COL.get(n)
    if s is None:
        s, k = "", n
        while k:
            k, r = divmod(k - 1, 26)
            s = chr(65 + r) + s
        _COL[n] = s
        _NUM[s] = n
    return s


def colnum(s: str) -> int:
    n = _NUM.get(s)
    if n is None:
        n = 0
        for ch in s.upper():
            n = n * 26 + ord(ch) - 64
        _NUM[s] = n
    return n


def addr(r: int, c: int) -> str:
    return f"{col(c)}{r}"


CELL = re.compile(r"\$?([A-Za-z]{1,3})\$?(\d{1,7})")
AREA = re.compile(r"\$?([A-Za-z]{1,3})?\$?(\d{1,7})?(?::\$?([A-Za-z]{1,3})?\$?(\d{1,7})?)?")


def area(ref: str) -> tuple[int, int, int, int]:
    """"B2:D9", "B2", "B:D" or "2:9" as (r1, c1, r2, c2)."""
    m = AREA.fullmatch(ref.strip()) if ref else None
    if not m or not (m[1] or m[2]):
        raise EditError(f"看不懂这个区域：{ref} | This range is not clear: {ref}")
    c1, r1 = (colnum(m[1]) if m[1] else 1), int(m[2] or 1)
    if ":" in ref:
        c2, r2 = (colnum(m[3]) if m[3] else MAX_C), int(m[4] or MAX_R)
    else:
        c2, r2 = c1 if m[1] else MAX_C, r1 if m[2] else MAX_R
    r1, r2, c1, c2 = min(r1, r2), max(r1, r2), min(c1, c2), max(c1, c2)
    if r1 < 1 or r2 > MAX_R or c2 > MAX_C:
        raise EditError(f"这个区域超出了表格：{ref} | This range is outside the sheet: {ref}")
    return r1, c1, r2, c2


def ref_of(a: tuple[int, int, int, int]) -> str:
    r1, c1, r2, c2 = a
    if (r1, c1) == (r2, c2):
        return addr(r1, c1)
    if r1 == 1 and r2 >= MAX_R:
        return f"{col(c1)}:{col(c2)}"
    if c1 == 1 and c2 >= MAX_C:
        return f"{r1}:{r2}"
    return f"{addr(r1, c1)}:{addr(r2, c2)}"


# ---------- text in XML

_ESC = re.compile(r"_x([0-9A-Fa-f]{4})_")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def untext(b: bytes) -> str:
    s = b.decode("utf-8")
    if "&" in s:
        s = unescape(s)
    if "\r" in s:
        s = s.replace("\r\n", "\n")
    return _ESC.sub(lambda m: chr(int(m[1], 16)), s) if "_x" in s else s


def totext(s: str) -> bytes:
    s = _ESC.sub(lambda m: "_x005F" + m[0], s)
    s = _CTRL.sub(lambda m: f"_x{ord(m[0]):04X}_", s)
    return escape(s).encode("utf-8", "replace")


class Err:
    """An error value of Excel: #N/A, #DIV/0! ..."""
    __slots__ = ("code",)
    held: dict[str, Err] = {}

    def __new__(cls, code: str):
        if code not in cls.held:
            e = object.__new__(cls)
            e.code = code
            cls.held[code] = e
        return cls.held[code]

    def __str__(self):
        return self.code

    __repr__ = __str__


# ---------- cells and rows

class Cell:
    """rest: what stands in the file after r="A1", so a cell that moves is written without being read. x: index of its shared string."""
    __slots__ = ("rest", "s", "v", "f", "fa", "x")

    def __init__(self, rest, s, v, f=None, fa=None, x=None):
        self.rest, self.s, self.v, self.f, self.fa, self.x = rest, s, v, f, fa, x


_CELLS = re.compile(rb'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', re.S)
_ROWS = re.compile(rb'<row r="(\d+)"([^>]*?)(?:/>|>(.*?)</row>)', re.S)
_F = re.compile(rb"<f([^>]*?)(?:/>|>(.*?)</f>)", re.S)
_V = re.compile(rb"<v[^>]*>(.*?)</v>", re.S)
_T = re.compile(rb"<t(?: [^>]*)?>(.*?)</t>", re.S)
_ATT = re.compile(rb'([\w:]+)="([^"]*)"')
_COLB: dict[bytes, int] = {}
_AT: dict[bytes, tuple[int, bytes]] = {}


def _number(b: bytes):
    try:
        return int(b)
    except ValueError:
        try:
            v = float(b)
        except ValueError:
            return None
        return v


class Row:
    __slots__ = ("n", "attrs", "body", "_c")

    def __init__(self, n, attrs, body, cells=None):
        self.n, self.attrs, self.body, self._c = n, attrs, body, cells          # n: the number the cells carry inside body

    def cells(self, strings) -> dict[int, Cell]:
        if self._c is None:
            out = {}
            for a, at, inner in _CELLS.findall(self.body or b""):
                c = _COLB.get(a)
                if c is None:
                    c = _COLB[a] = colnum(a.decode())
                k = _AT.get(at)
                if k is None:
                    d = dict(_ATT.findall(at))
                    k = _AT[at] = (int(d.get(b"s", b"0") or 0), d.get(b"t", b"n"))
                s, t = k
                if not inner:
                    out[c] = Cell(at + b"/>", s, None)
                    continue
                f = fa = x = None
                rest = at + b">" + inner + b"</c>"
                if inner.startswith(b"<f>"):
                    f, _, inner = inner[3:].partition(b"</f>")
                    f = untext(f)
                elif b"<f" in inner and (m := _F.search(inner)):
                    f = untext(m[2]) if m[2] else ""
                    fa = {k.decode(): untext(v) for k, v in _ATT.findall(m[1])} if m[1] else None
                if t == b"inlineStr":
                    v = untext(inner[7:-9]) if inner.startswith(b"<is><t>") and inner.count(b"<t") == 1 and inner.endswith(b"</t></is>") else "".join(untext(z) for z in _T.findall(re.sub(rb"<rPh.*?</rPh>", b"", inner, flags=re.S)))
                else:
                    if inner.startswith(b"<v>") and inner.endswith(b"</v>"):
                        raw = inner[3:-4]
                    else:
                        m = _V.search(inner)
                        raw = m[1] if m else b""
                    if t == b"s":
                        x = int(raw) if raw else None
                        v = strings.get(x) if x is not None else None
                    elif not raw and t != b"str":
                        v = None
                    elif t == b"n":
                        v = _number(raw)
                    elif t == b"str":
                        v = untext(raw) if raw or b"<v" in inner else None
                    elif t == b"b":
                        v = raw == b"1"
                    elif t == b"e":
                        v = Err(raw.decode())
                    else:
                        v = untext(raw)
                out[c] = Cell(rest, s, v, f, fa, x)
            self._c = out
        return self._c

    def at(self) -> dict[str, str]:
        return {k.decode(): untext(v) for k, v in _ATT.findall(self.attrs)}

    def out(self, n: int) -> bytes:
        if self.body is None:
            self.body = b"".join([b'<c r="%s%d"%s' % (col(c).encode(), n, x.rest) for c, x in sorted(self._c.items())])
            self.n = n
        elif self.n != n:
            self.body = re.sub(rb'<c r="([A-Z]+)\d+"', rb'<c r="\g<1>%d"' % n, self.body)
            self.n = n
        return b'<row r="%d"%s>%s</row>' % (n, self.attrs, self.body) if self.body else b'<row r="%d"%s/>' % (n, self.attrs)


def row_attrs(d: dict[str, str]) -> bytes:
    return b"".join(b' %s="%s"' % (k.encode(), escape(str(v), {'"': "&quot;"}).encode()) for k, v in d.items() if v is not None and k != "spans")


class Strings:
    """sharedStrings.xml. Grows, never shrinks: a string that is no longer used does no harm."""

    def __init__(self, blob: bytes | None):
        self.head, self.items, self.vals, self.find = b"", [], [], None
        if blob:
            if blob[:3] == b"\xef\xbb\xbf":
                blob = blob[3:]
            if b"<sst" not in blob or b"<!--" in blob or b"<![CDATA[" in blob or b"UTF-16" in blob[:80].upper():
                blob = _plain(blob)
            i = blob.find(b">", blob.index(b"<sst")) + 1
            self.head = re.sub(rb' (count|uniqueCount)="\d*"', b"", blob[:i])
            if self.head.endswith(b"/>"):
                self.head = self.head[:-2] + b">"
            self.items = re.findall(rb"<si>.*?</si>|<si/>", blob[i:], re.S)
        else:
            self.head = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<sst xmlns="%s">' % M.encode()
        self.vals = [None] * len(self.items)
        self.tail = b"</sst>"

    def get(self, i: int) -> str | None:
        if i >= len(self.items):
            return None
        v = self.vals[i]
        if v is None:
            b = self.items[i]
            if b"<rPh" in b:
                b = re.sub(rb"<rPh.*?</rPh>", b"", b, flags=re.S)
            v = self.vals[i] = "".join([untext(x) for x in _T.findall(b)])
        return v

    def rich(self, i: int | None) -> bytes | None:
        return self.items[i] if i is not None and i < len(self.items) and b"<r>" in self.items[i] else None

    def put(self, s: str) -> int:
        if self.find is None:
            self.find = {}
            for i, b in enumerate(self.items):
                if b"<r>" not in b and b"<rPh" not in b:
                    self.find.setdefault(self.get(i), i)
        i = self.find.get(s)
        if i is None:
            i = self.find[s] = len(self.items)
            sp = b' xml:space="preserve"' if s != s.strip() or "\n" in s or "  " in s else b""
            self.items.append(b"<si><t%s>%s</t></si>" % (sp, totext(s)))
            self.vals.append(s)
        return i

    def out(self) -> bytes:
        return self.head + b"".join(self.items) + self.tail


def _plain(blob: bytes) -> bytes:
    """A part written another way (a prefix, comments, CDATA, UTF-16, cells without an address): the same content in the usual form."""
    root = xml(blob)
    for e in root.iter():
        if isinstance(e.tag, str) and local(e) in ("row", "c") and e.tag.startswith("{" + M):
            if local(e) == "row":
                prev = e.getprevious()
                if e.get("r") is None:
                    e.set("r", str(int(prev.get("r")) + 1 if prev is not None else 1))
            elif e.get("r") is None:
                prev = e.getprevious()
                n = colnum(CELL.fullmatch(prev.get("r"))[1]) + 1 if prev is not None else 1
                e.set("r", addr(int(e.getparent().get("r")), n))
            at = dict(e.attrib)
            e.attrib.clear()
            e.set("r", at.pop("r"))
            for k, v in at.items():
                e.set(k, v)
    etree.strip_tags(root, etree.Comment, etree.ProcessingInstruction)
    out = dump(root)
    if root.prefix:
        p = root.prefix.encode()
        out = re.sub(rb"(</?)" + p + rb":", rb"\1", out).replace(b"xmlns:" + p + b"=", b"xmlns=", 1)
    return out


# ---------- sheets

class Sheet:
    """One tab. head and tail are the XML before and after the rows; rows is {number: Row}."""

    def __init__(self, book, name, sid, state, rid, part, kind="sheet"):
        self.book, self.name, self.sid, self.state, self.rid, self.part, self.kind = book, name, sid, state, rid, part, kind
        self.head = self.tail = None
        self.rows: dict[int, Row] | None = None
        self.touched = False
        self.memo: dict = {}

    def clone(self, book):
        s = Sheet(book, self.name, self.sid, self.state, self.rid, self.part, self.kind)
        s.head, s.tail, s.rows, s.touched, s.memo = self.head, self.tail, self.rows, self.touched, self.memo
        s.own = False
        return s

    own = False

    def load(self):
        if self.rows is not None:
            return self
        b = self.book.read(self.part)
        if self.kind != "sheet":
            self.head, self.tail, self.rows = b, b"", {}
            return self
        if (b[:3] == b"\xef\xbb\xbf"):
            b = b[3:]
        if (b"<sheetData" not in b or b.count(b"<c ") != b.count(b'<c r="') or b.count(b"<row") != b.count(b'<row r="') or b"<c>" in b
                or b"<!--" in b or b"<![CDATA[" in b):
            b = _plain(b)
        i = b.index(b"<sheetData")
        j = b.index(b">", i)
        if b[j - 1:j] == b"/":
            self.head, body, self.tail = b[:i], b"", b[j + 1:]
        else:
            k = b.rindex(b"</sheetData>")
            self.head, body, self.tail = b[:i], b[j + 1:k], b[k + 12:]
        self.rows = {}
        for n, at, inner in _ROWS.findall(body):
            n = int(n)
            self.rows[n] = Row(n, at, inner)
        return self

    # reading
    def cells(self, r: int) -> dict[int, Cell]:
        row = self.rows.get(r)
        return row.cells(self.book.strings) if row else {}

    def cell(self, r: int, c: int) -> Cell | None:
        row = self.rows.get(r)
        return row.cells(self.book.strings).get(c) if row else None

    def order(self) -> list[int]:
        k = self.memo.get("order")
        if k is None or k[0] is not self.rows:
            k = self.memo["order"] = (self.rows, sorted(self.rows))
        return k[1]

    def size(self) -> tuple[int, int]:
        """The last row and column that hold something or have a look."""
        k = self.memo.get("size")
        if k is None or k[0] is not self.rows:
            mr = max((r for r, x in self.rows.items() if x.body or x._c), default=0)
            mc = 0
            for x in self.rows.values():
                if x._c:
                    mc = max(mc, max(x._c))
                elif x.body:
                    i = x.body.rfind(b'<c r="') + 6
                    mc = max(mc, colnum(x.body[i:i + 3].rstrip(b'0123456789"').decode()))
            k = self.memo["size"] = (self.rows, (mr, mc))
        return k[1]

    def root(self):
        """The sheet without its rows, to read. To change it: edit()."""
        k = self.memo.get("root")
        if k is None or k[0] is not self.head or k[1] is not self.tail:
            k = self.memo["root"] = (self.head, self.tail, xml(self.head + b"<sheetData/>" + self.tail))
        return k[2]

    # changing
    def _mine(self):
        if not self.own:
            self.rows, self.memo, self.own = dict(self.rows), {k: v for k, v in self.memo.items() if k == "root"}, True
        self.memo.pop("size", None)
        self.memo.pop("order", None)
        self.touched = True

    def put_cells(self, r: int, new: dict[int, Cell | None]):
        self._mine()
        row = self.rows.get(r)
        cells = dict(row.cells(self.book.strings)) if row else {}
        for c, x in new.items():
            if x is None:
                cells.pop(c, None)
            else:
                cells[c] = x
        if cells or (row and row.attrs):
            self.rows[r] = Row(r, re.sub(rb' spans="[^"]*"', b"", row.attrs) if row else b"", None, cells)
        else:
            self.rows.pop(r, None)

    def put_row(self, r: int, attrs: dict):
        self._mine()
        row = self.rows.get(r)
        self.rows[r] = Row(row.n, row_attrs(attrs), row.body, row._c) if row else Row(r, row_attrs(attrs), b"")

    def set_rows(self, rows: dict):
        self._mine()
        self.rows = rows

    def edit(self, root):
        """root(): change a fresh copy, then edit(copy)."""
        out = dump(root)
        i = out.index(b"<sheetData")
        self.head, self.tail, self.touched = out[:i], out[out.index(b">", i) + 1:], True
        if self.tail.startswith(b"</sheetData>"):
            self.tail = self.tail[12:]

    def fresh(self):
        return xml(self.head + b"<sheetData/>" + self.tail)

    def out(self) -> bytes:
        if self.kind != "sheet":
            return self.head
        mr, mc = self.size()
        head = re.sub(rb'<dimension ref="[^"]*"', b'<dimension ref="%s"' % ref_of((1, 1, max(mr, 1), max(mc, 1))).encode(), self.head, count=1)
        return b"".join([head, b"<sheetData>", *[self.rows[r].out(r) for r in self.order()], b"</sheetData>", self.tail])


def place(root, tag: str, make: bool = True):
    """The child of a worksheet called tag, made at the place the schema wants when it is not there."""
    e = root.find(q(tag))
    if e is None and make:
        at, i = ORDER.index(tag), 0
        for i, k in enumerate(root):
            if (n := local(k)) in ORDER and ORDER.index(n) > at:
                break
        else:
            i = len(root)
        e = etree.Element(q(tag))
        root.insert(i, e)
    return e


# ---------- the file

class Book:
    def __init__(self, blob: bytes):
        self.blob, self.new, self.gone, self.memo = blob, {}, set(), {}
        self._index()
        ct = self.xml("[Content_Types].xml")
        self.types = {e.get("PartName").lstrip("/"): e.get("ContentType") for e in ct if local(e) == "Override"}
        root = self.rels("")
        self.main = next((t for t, target, _ in root.values() if t.endswith("/officeDocument")), None) and \
            next(target for t, target, _ in root.values() if t.endswith("/officeDocument"))
        if not self.main or not self.has(self.main) or local(self.xml(self.main)) != "workbook":
            raise EditError("这不是一个 Excel 工作簿 | This is not an Excel workbook")
        rel = self.rels(self.main)
        by = {t.rsplit("/", 1)[-1]: target for t, target, _ in rel.values()}
        self.sst_part, self.style_part, self.theme_part = by.get("sharedStrings"), by.get("styles"), by.get("theme")
        self._strings = None
        self.sst_mark = self.style_mark = None
        self._styles = None
        wb = self.xml(self.main)
        self.sheets: list[Sheet] = []
        for e in wb.find(q("sheets")):
            rid = e.get(f"{{{R}}}id")
            t, part, _ = rel.get(rid, ("", None, None))
            kind = {"worksheet": "sheet", "chartsheet": "chart"}.get(t.rsplit("/", 1)[-1], "other")
            self.sheets.append(Sheet(self, e.get("name"), e.get("sheetId"), e.get("state") or "visible", rid, part, kind if part and self.has(part) else "other"))
        pr = wb.find(q("workbookPr"))
        self.d1904 = pr is not None and pr.get("date1904") in ("1", "true")

    def _index(self):
        try:
            z = zipfile.ZipFile(BytesIO(self.blob))
        except zipfile.BadZipFile:
            if self.blob[:4] == b"\xd0\xcf\x11\xe0":
                raise EditError("这个文件有密码，或者是旧的 .xls 格式。请先在 Excel 里去掉密码或另存为 .xlsx | This file has a password or is an old .xls. Take the password off in Excel, or save it as .xlsx, first") from None
            raise EditError("这个文件坏了，打不开 | This file is damaged and does not open") from None
        self.ents = {}
        if sum(i.file_size for i in z.infolist()) > MOST:
            raise EditError("这个文件展开以后太大 | This file is too large once unpacked")
        for i in z.infolist():
            n, x = struct.unpack("<HH", self.blob[i.header_offset + 26:i.header_offset + 30])
            self.ents[i.filename] = (i, i.header_offset + 30 + n + x)

    def clone(self) -> Book:
        b = object.__new__(Book)
        b.__dict__.update(self.__dict__)
        b.new, b.gone, b.memo, b.types = dict(self.new), set(self.gone), {}, dict(self.types)
        b.sheets = [s.clone(b) for s in self.sheets]
        return b

    # parts
    def has(self, name: str) -> bool:
        return name in self.new or (name in self.ents and name not in self.gone)

    def names(self) -> list[str]:
        return [n for n in [*self.ents, *(n for n in self.new if n not in self.ents)] if self.has(n)]

    def read(self, name: str) -> bytes:
        if name in self.new:
            return self.new[name]
        if name not in self.ents or name in self.gone:
            raise EditError(f"文件里少了一部分：{name} | A part of the file is missing: {name}")
        i, at = self.ents[name]
        raw = self.blob[at:at + i.compress_size]
        return raw if i.compress_type == 0 else zlib.decompress(raw, -15)

    def xml(self, name: str):
        """A fresh tree of a part."""
        return xml(self.read(name))

    def write(self, name: str, blob: bytes, ctype: str | None = None):
        self.new[name] = blob
        self.gone.discard(name)
        if ctype and self.types.get(name) != ctype:
            ct = self.xml("[Content_Types].xml")
            for e in list(ct):
                if e.get("PartName") == "/" + name:
                    ct.remove(e)
            etree.SubElement(ct, f"{{{CT}}}Override", PartName="/" + name, ContentType=ctype)
            self.new["[Content_Types].xml"] = dump(ct)
            self.types[name] = ctype

    def drop(self, name: str):
        self.new.pop(name, None)
        self.gone.add(name)
        if self.types.pop(name, None):
            ct = self.xml("[Content_Types].xml")
            for e in list(ct):
                if e.get("PartName") == "/" + name:
                    ct.remove(e)
            self.new["[Content_Types].xml"] = dump(ct)

    def default_type(self, ext: str, ctype: str):
        ct = self.xml("[Content_Types].xml")
        if not any(local(e) == "Default" and e.get("Extension", "").lower() == ext for e in ct):
            ct.insert(0, etree.Element(f"{{{CT}}}Default", Extension=ext, ContentType=ctype))
            self.new["[Content_Types].xml"] = dump(ct)

    @staticmethod
    def rels_name(part: str) -> str:
        d, f = posixpath.split(part)
        return posixpath.join(d, "_rels", f + ".rels")

    def rels(self, part: str) -> dict[str, tuple[str, str, bool]]:
        """{id: (type, target part or address, is it outside)}"""
        n = self.rels_name(part)
        if not self.has(n):
            return {}
        out = {}
        for e in self.xml(n):
            if local(e) != "Relationship":
                continue
            t, outside = e.get("Target") or "", e.get("TargetMode") == "External"
            if not outside:
                t = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(part), t))
            out[e.get("Id")] = (e.get("Type") or "", t, outside)
        return out

    def relate(self, part: str, rtype: str, target: str, outside: bool = False) -> str:
        n = self.rels_name(part)
        root = self.xml(n) if self.has(n) else etree.Element(f"{{{PR}}}Relationships", nsmap={None: PR})
        have = {e.get("Id") for e in root}
        i = 1
        while f"rId{i}" in have:
            i += 1
        e = etree.SubElement(root, f"{{{PR}}}Relationship", Id=f"rId{i}", Type=f"{R}/{rtype}" if "/" not in rtype else rtype,
                             Target=target if outside else posixpath.relpath(target, posixpath.dirname(part) or "."))
        if outside:
            e.set("TargetMode", "External")
        self.write(n, dump(root))
        return f"rId{i}"

    def unrelate(self, part: str, test) -> None:
        n = self.rels_name(part)
        if not self.has(n):
            return
        root, held = self.xml(n), self.rels(part)
        for e in list(root):
            if e.get("Id") in held and test(*held[e.get("Id")]):
                root.remove(e)
        self.write(n, dump(root))

    def free(self, pattern: str) -> str:
        i = 1
        while self.has(pattern.format(i)):
            i += 1
        return pattern.format(i)

    # what all sheets share
    @property
    def strings(self) -> Strings:
        if self._strings is None:
            self._strings = Strings(self.read(self.sst_part) if self.sst_part and self.has(self.sst_part) else None)
            self.sst_mark = len(self._strings.items)
        return self._strings

    @property
    def styles(self):
        if self._styles is None:
            from .sheet_look import Styles
            if not self.style_part or not self.has(self.style_part):
                from .sheet_look import EMPTY
                self.style_part = posixpath.join(posixpath.dirname(self.main), "styles.xml")
                self.write(self.style_part, EMPTY, "application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml")
                self.relate(self.main, "styles", self.style_part)
            self._styles = Styles(self.xml(self.style_part), self.read(self.theme_part) if self.theme_part and self.has(self.theme_part) else None)
            self.style_mark = self._styles.n
        return self._styles

    def workbook(self):
        """A fresh tree of workbook.xml: change it, then put_workbook()."""
        return self.xml(self.main)

    def put_workbook(self, root):
        self.new[self.main] = dump(root)
        self.memo.pop("names", None)

    def names_defined(self) -> list[tuple[str, int | None, str, bool]]:
        """[(name, sheet it belongs to or None, formula, hidden)]"""
        k = self.memo.get("names")
        if k is None:
            e = self.workbook().find(q("definedNames"))
            k = self.memo["names"] = [(d.get("name"), int(d.get("localSheetId")) if d.get("localSheetId") else None, d.text or "", d.get("hidden") == "1")
                                      for d in (e if e is not None else [])]
        return k

    def index(self, name: str) -> int:
        low = name.lower()
        for i, s in enumerate(self.sheets):
            if s.name.lower() == low:
                return i
        return -1

    # writing
    def save(self) -> bytes:
        if self._strings is not None and len(self._strings.items) != self.sst_mark:
            if not self.sst_part or not self.has(self.sst_part):
                self.sst_part = posixpath.join(posixpath.dirname(self.main), "sharedStrings.xml")
                self.write(self.sst_part, b"", "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml")
                self.relate(self.main, "sharedStrings", self.sst_part)
            self.new[self.sst_part] = self._strings.out()
            self.sst_mark = len(self._strings.items)
        if self._styles is not None and self._styles.n != self.style_mark:
            self.new[self.style_part] = self._styles.out()
            self.style_mark = self._styles.n
        for s in self.sheets:
            if s.touched:
                self.new[s.part] = s.out()
                s.touched = s.own = False
        self.blob = self._zip()
        self.new, self.gone = {}, set()
        self._index()
        return self.blob

    def _zip(self) -> bytes:
        out, central, at = [], [], 0
        for name in self.names():
            nb = name.encode("utf-8")
            if name in self.new:
                data = self.new[name]
                c = zlib.compressobj(1 if len(data) > 4_000_000 else 6, zlib.DEFLATED, -15)
                body = c.compress(data) + c.flush()
                method, crc, size, when = 8, zlib.crc32(data), len(data), (0, 0x21)
            else:
                i, pos = self.ents[name]
                body = self.blob[pos:pos + i.compress_size]
                method, crc, size = i.compress_type, i.CRC, i.file_size
                d = i.date_time
                when = (d[3] << 11 | d[4] << 5 | d[5] // 2, (d[0] - 1980) << 9 | d[1] << 5 | d[2])
            flag = 0x800 if not name.isascii() else 0
            fields = (20, flag, method, *when, crc, len(body), size, len(nb), 0)
            head = b"PK\x03\x04" + struct.pack("<5H3I2H", *fields) + nb
            central.append(b"PK\x01\x02" + struct.pack("<6H3I5H2I", 20, *fields, 0, 0, 0, 0, at) + nb)
            out += [head, body]
            at += len(head) + len(body)
        cd = b"".join(central)
        return b"".join([*out, cd, b"PK\x05\x06" + struct.pack("<4H2IH", 0, 0, len(central), len(central), len(cd), at, 0)])
