"""Any file to units: small pieces of text that know where they stand.

    read(name, blob) -> {"title", "units": [{"loc", "text", "head", "rec", "up"}], "note", "pages"}

head: 1 to 4 for a heading, else 0. rec: {column or key: value or list} when the piece is a row of a table or an object of a data book.
up: the place in `units` of the object this one belongs to (a step belongs to its process). Web pages are read, never opened: a script
is text, and only the plain data in it is taken (js_data.py). There is no cap on pages: a paper of 3,000 pages is read whole."""
from __future__ import annotations

import csv
import io
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from . import js_data

EXT = {".html", ".htm", ".docx", ".xlsx", ".xlsm", ".pptx", ".pdf", ".md", ".markdown", ".txt", ".csv", ".json"}
LONG = 1200                     # characters of one piece
SPACE = re.compile(r"[ \t\r\f\v\u00a0\u3000]+")
LABEL = re.compile(r"^(?:[-*•·●▪■◆✓√]\s*)?(.{1,24}?)\s*[：:]\s*(.+)$", re.S)


class ReadError(ValueError):
    pass


def tidy(t) -> str:
    return SPACE.sub(" ", re.sub(r"\s*\n\s*", "\n", str(t if t is not None else ""))).strip()


def unit(loc: str, text: str, head: int = 0, rec: dict | None = None, up: int | None = None) -> dict:
    return {"loc": loc, "text": tidy(text)[:LONG], "head": head, "rec": rec, "up": up}


def told(rec: dict) -> str:
    """A row or an object as one line: "负责人：质检工程师 | 输入：检查记录表、签到表"."""
    return " | ".join(f"{k}：{flat(v)}" for k, v in rec.items() if flat(v))


def flat(v) -> str:
    if isinstance(v, dict):
        return "，".join(x for x in map(flat, v.values()) if x)
    if isinstance(v, list):
        return "、".join(x for x in map(flat, v) if x)
    return "" if v is None or isinstance(v, bool) else tidy(re.sub(r"<[^>]{1,200}>", " ", str(v)))


def table(rows: list[list[str]], loc) -> list[dict]:
    """Rows of cells to units; the first full row names the columns. loc(i) says where row i (from 1) stands."""
    rows = [(i, [tidy(c).replace("\n", " ") for c in r]) for i, r in enumerate(rows, 1)]
    rows = [(i, r) for i, r in rows if any(r)]
    if not rows:
        return []
    wide = max(sum(1 for c in r if c) for _, r in rows)
    at = next((k for k, (_, r) in enumerate(rows[:6]) if sum(1 for c in r if c) >= max(2, wide - 1) and all(len(c) <= 24 for c in r)), None)
    if at is None or len(rows) == 1:
        return [unit(loc(i), " | ".join(c for c in r if c)) for i, r in rows]
    if wide == 2 and len(rows) > 1 and all(len(r) >= 2 and len(r[0]) <= 24 for _, r in rows):       # two columns: "负责人 | 质检工程师" row by row
        from .flows import field
        if sum(bool(field(r[0])) for _, r in rows) >= max(2, len(rows) // 2) and not (field(rows[0][1][0]) and field(rows[0][1][1])):
            return [unit(loc(i), f"{r[0]}：{r[1]}" if len(r) > 1 and r[1] else r[0]) for i, r in rows]
    head = rows[at][1]
    out = [unit(loc(i), " | ".join(c for c in r if c)) for i, r in rows[:at]]
    for i, r in rows[at + 1:]:
        rec = {(head[j] if j < len(head) and head[j] else f"#{j + 1}"): c for j, c in enumerate(r) if c}
        out.append(unit(loc(i), told(rec), 0, rec))
    return out


# ------------------------------------------------------------------ a data book (an object or a list out of a script or a JSON file)

NAMES = ("name", "title", "名称", "标题", "流程", "流程名称", "label", "zh", "cn", "step", "步骤", "动作", "角色", "资料", "text")


MARKUP = re.compile(r"<(?:p|li|ol|ul|h[1-6]|tr|td|div|section|br)\b[^>]*>", re.I)
STEPS = re.compile(r"steps?|步骤|stages|activities|nodes|环节|活动", re.I)


def name_of(d: dict) -> str:
    low = {str(k).lower(): v for k, v in d.items()}
    return next((flat(low[k]) for k in NAMES if isinstance(low.get(k), (str, dict)) and flat(low[k])), "")


def data(v, where: str = "") -> list[dict]:
    """An object with a name and lists of objects under it is a chapter; its plain fields are its record; every object below knows it (`up`)."""
    out: list[dict] = []

    def walk(x, path: str, up: int | None, deep: int, key: str = "", n: int = 0) -> None:
        if deep > 12 or len(out) > 400_000:
            return
        if isinstance(x, list):
            for i, y in enumerate(x, 1):
                walk(y, path, up, deep + 1, key, i)
            return
        if not isinstance(x, dict):
            t = flat(x)
            if len(t) > 1:
                out.append(unit(path or where, f"{key}：{t}" if key else t, 0, None, up))
            return
        rec, below, pages = {}, [], []
        for k, y in x.items():
            if isinstance(y, str) and MARKUP.search(y):         # a page of the book kept as HTML in a string
                pages.append(y)
            elif isinstance(y, list) and any(isinstance(z, dict) and z for z in y) and not (_small(y) and STEPS.fullmatch(key)):
                below.append((k, y))
            elif isinstance(y, dict) and (not all(isinstance(z, (str, int, float, bool, type(None))) for z in y.values()) or len(y) > 3 and not name_of(y)):
                below.append((k, y))
            else:
                rec[str(k)] = y
        rec = {k: y for k, y in rec.items() if flat(y)}
        name, me = name_of(x)[:40], up
        here = f"{n}. {name}" if name and n and STEPS.fullmatch(key) else name or (f"{key} {n}" if n else key)      # "交付评审 › 2. 做出厂检查"
        here = " › ".join(t for t in (path, here) if t)
        if rec:
            t = told(rec)
            if len(re.sub(r"[\W\d]", "", t)) > 1:
                me = len(out)
                out.append(unit(here or where, t, (min(4, 1 + deep // 3) if name and (below or deep <= 3) else 0), {**rec, **({"_key": key} if key else {})}, up))
        inner = here if deep else ""                    # the book's own title says nothing about the place
        for y in pages:
            p = _Page()
            p.feed(y)
            p.close()
            p.flush()
            out.extend({**u, "loc": " › ".join(t for t in (inner, u["loc"]) if t), "head": u["head"] and min(4, max(2, u["head"]))} for u in p.units)
        for k, y in below:
            if isinstance(y, dict) and all(isinstance(z, dict) for z in y.values()):            # {"KC": {...}, "JF": {...}}: the keys are short names
                for i, (kk, z) in enumerate(y.items(), 1):
                    walk({"code": kk, **z} if not re.fullmatch(r"\d+", str(kk)) else z, inner, me, deep + 1, str(k), i)
            else:
                walk(y, inner, me, deep + 1, str(k))
    if isinstance(v, dict) and v and all(isinstance(z, dict) for z in v.values()):
        for k, z in v.items():
            walk({"code": k, **z}, where, None, 1, "")
    else:
        walk(v, where, None, 0)
    return out


def _small(xs: list) -> bool:
    """[{"name": "检查记录表", "from": "质检工程师"}] inside a step: a list of names with a word each is a field, not a chapter."""
    return all(isinstance(z, dict) and len(z) <= 4 and all(isinstance(q, (str, int, float, bool, type(None))) and len(str(q)) <= 60 for q in z.values()) for z in xs)


# ------------------------------------------------------------------ web pages

class _Page(HTMLParser):
    """Text, headings, lists and tables of a page in reading order. Styles, pictures and scripts are left out; scripts are kept apart as text."""
    BLOCK = {"p", "div", "br", "li", "ul", "ol", "section", "article", "main", "header", "footer", "nav", "aside", "blockquote", "pre", "dt", "dd", "dl", "figure", "figcaption", "details", "summary", "button", "option", "label", "form", "text"}
    SKIP = {"style", "noscript", "template", "iframe", "object", "canvas"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.units, self.buf, self.head, self.skip, self.script = [], [], 0, 0, None
        self.scripts, self.tables, self.title, self.in_title, self.n, self.nt, self.ol = [], [], "", False, 0, 0, []
        self.li = ""

    def flush(self):
        t = tidy("".join(self.buf))
        self.buf = []
        if self.tables:
            return t
        for ln in t.split("\n") if not self.head else [t.replace("\n", " ")]:
            if ln.strip():
                self.n += 1
                self.units.append(unit(f"line {self.n}", self.li + ln, self.head))
                self.li = ""
        return ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            kind = (a.get("type") or "").lower()
            self.script = [] if not kind or "json" in kind or "javascript" in kind or kind in ("module", "text/babel", "text/plain") else None
            self.skip += self.script is None
            return
        if tag in self.SKIP:
            self.skip += 1
        if self.skip:
            return
        if tag == "title":
            self.in_title = not self.title
        elif tag == "table":
            self.flush()
            self.nt += 1
            self.tables.append({"n": self.nt, "rows": []})
        elif self.tables and tag == "tr":
            self.tables[-1]["rows"].append([])
        elif self.tables and tag in ("td", "th"):
            self.buf = []
            if not self.tables[-1]["rows"]:
                self.tables[-1]["rows"].append([])
        elif re.fullmatch(r"h[1-6]", tag) and not self.tables:
            self.flush()
            self.head = min(4, int(tag[1]))
        elif tag in self.BLOCK:
            if self.tables:
                self.buf.append("\n")
            elif not self.head:
                self.flush()
            if tag == "ol":
                self.ol.append(0)
            elif tag == "ul":
                self.ol.append(None)
            elif tag == "li" and not self.tables:
                if self.ol and self.ol[-1] is not None:
                    self.ol[-1] += 1
                    self.li = f"{self.ol[-1]}. "
                else:
                    self.li = "- "

    def handle_endtag(self, tag):
        if tag == "script":
            if self.script is not None:
                self.scripts.append("".join(self.script))
                self.script = None
            else:
                self.skip = max(0, self.skip - 1)
            return
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "title":
            self.in_title = False
        elif self.tables and tag in ("td", "th"):
            if self.tables[-1]["rows"]:
                self.tables[-1]["rows"][-1].append(tidy("".join(self.buf)))
            self.buf = []
        elif tag == "table" and self.tables:
            t = self.tables.pop()
            self.buf = []
            got = table(t["rows"], lambda i, n=t["n"]: f"table {n} row {i}")
            if not self.tables:
                self.units += got
        elif re.fullmatch(r"h[1-6]", tag):
            self.flush()
            self.head = 0
        elif tag in self.BLOCK:
            self.flush()
            if tag in ("ol", "ul") and self.ol:
                self.ol.pop()

    def handle_data(self, d):
        if self.script is not None:
            self.script.append(d)
        elif self.in_title:
            self.title += d
        elif not self.skip:
            self.buf.append(d if self.tables or self.head or "\n" not in d else re.sub(r"\s*\n\s*", " ", d))


def _html(blob: bytes) -> dict:
    p = _Page()
    p.feed(text_of(blob))
    p.close()
    p.flush()
    units = p.units
    for s in p.scripts:
        for v in js_data.find(s):
            base = len(units)
            units = units + [{**u, "up": None if u["up"] is None else u["up"] + base} for u in data(v)]
    return {"title": tidy(p.title).replace("\n", " "), "units": units, "pages": 1}


def text_of(blob: bytes) -> str:
    if blob[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return blob.decode("utf-16", "replace")
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    return blob.decode("utf-8", "replace")


# ------------------------------------------------------------------ Office, PDF, text

def _docx(blob: bytes) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d, out, n, nt, count = Document(io.BytesIO(blob)), [], 0, 0, {}
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:p"):
            p = Paragraph(el, d)
            t, n = tidy(p.text), n + 1
            if not t:
                continue
            style = ((p.style.name if p.style is not None else "") or "").lower()
            m = re.search(r"(?:heading|标题)\s*(\d)", style)
            bold = bool(p.runs) and all(r.bold for r in p.runs if r.text.strip()) and len(t) < 40
            head = min(4, int(m[1])) if m else 1 if style == "title" else 4 if bold and not re.search(r"[。；;.]$", t) else 0
            if head:
                count = {}
            elif "number" in style or "编号" in style:              # Word numbers a list itself; the number is not in the text
                k = style
                count[k] = count.get(k, 0) + 1
                t = f"{count[k]}. {t}"
            for ln in t.split("\n") if not head else [t.replace("\n", " ")]:
                out.append(unit(f"paragraph {n}", ln, head))
        elif el.tag == qn("w:tbl"):
            nt += 1
            rows = []
            for r in Table(el, d).rows:
                cells, last = [], None
                for c in r.cells:
                    if c._tc is not last:
                        cells.append(c.text)
                    last = c._tc
                rows.append(cells)
            out += table(rows, lambda i, k=nt: f"table {k} row {i}")
    return {"title": next((u["text"] for u in out if u["head"]), ""), "units": out, "pages": 1}


def _xlsx(blob: bytes) -> dict:
    from openpyxl import load_workbook

    from ..cases.papers import _clean
    wb = load_workbook(io.BytesIO(blob), data_only=True, read_only=True)
    out, n = [], 0
    try:
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            n += 1
            rows = [[_clean(c) for c in r] for r in ws.iter_rows(values_only=True)]
            if any(any(r) for r in rows):
                out.append(unit(f"{ws.title}", ws.title, 1))
                out += table(rows, lambda i, t=ws.title: f"{t} row {i}")
    finally:
        wb.close()
    return {"title": "", "units": out, "pages": n}


def _pptx(blob: bytes) -> dict:
    from pptx import Presentation

    from ..notes import _walk
    p, out = Presentation(io.BytesIO(blob)), []
    for n, s in enumerate(p.slides, 1):
        shapes = sorted(_walk(s.shapes), key=lambda x: ((x.top or 0) // 200000, x.left or 0))
        title = s.shapes.title
        t = tidy(title.text_frame.text).replace("\n", " ") if title is not None and title.has_text_frame else ""
        first = next((tidy(x.text_frame.text).split("\n")[0] for x in shapes if getattr(x, "has_text_frame", False) and x.has_text_frame and tidy(x.text_frame.text)), "")
        out.append(unit(f"slide {n}", t or first[:60] or f"slide {n}", 1))
        k = 0
        for x in shapes:
            if getattr(x, "has_table", False) and x.has_table:
                k += 1
                out += table([[c.text for c in r.cells] for r in x.table.rows], lambda i, n=n, k=k: f"slide {n} table {k} row {i}")
            elif getattr(x, "has_text_frame", False) and x.has_text_frame and x is not title and not (t and title is not None and x.shape_id == title.shape_id):
                out += [unit(f"slide {n}", ln) for ln in tidy(x.text_frame.text).split("\n") if ln.strip()]
        if s.has_notes_slide and (note := tidy(s.notes_slide.notes_text_frame.text if s.notes_slide.notes_text_frame else "")):
            out += [unit(f"slide {n} notes", ln) for ln in note.split("\n") if ln.strip()]
    return {"title": out[0]["text"] if out else "", "units": out, "pages": len(p.slides)}


TITLE = re.compile(r"^(?:第[一二三四五六七八九十\d]+[章节]\s*|\d{1,2}(?:\.\d{1,2}){0,3}[.、]?\s+|[一二三四五六七八九十]{1,3}、\s*)\S.{0,38}$")


def _plain(ln: str) -> int:
    """A numbered chapter line of a PDF or a text file: "3.2 交付评审" is a heading, "3. 做出厂检查。" is a step."""
    m = TITLE.match(ln)
    if not m or re.search(r"[。；;：:，,]", ln):
        return 0
    return 2 if re.match(r"第.+章|[一二三四五六七八九十]{1,3}、", ln) else 1 + min(3, ln.split(" ")[0].strip(".、").count(".") + 1) if re.match(r"\d+\.\d", ln) or re.match(r"\d+\s", ln) else 3


def _pdf(blob: bytes) -> dict:
    from deck_engine import pdfread
    out, blank = [], []
    with pdfread.open_pdf(blob) as d:
        pages = len(d)
    for a in range(0, pages, 40):                                   # the lock is given back between parts: a deck drawn meanwhile does not wait for 3,000 pages
        with pdfread.open_pdf(blob) as d:
            for n in range(a, min(a + 40, pages)):
                lines = [x for x in tidy(pdfread.page_text(d[n])).split("\n") if x.strip()]
                if not lines:
                    blank.append(n + 1)
                    continue
                out.append(unit(f"page {n + 1}", next((x for x in lines if len(x) > 3), lines[0])[:60], 4))
                buf = ""
                for ln in lines:
                    if (h := _plain(ln)) or len(buf) > 300:
                        if buf:
                            out.append(unit(f"page {n + 1}", buf))
                        buf = ""
                    if h:
                        out.append(unit(f"page {n + 1}", ln, h))
                    elif re.search(r"[。；;.!?！？：:]$", ln) or re.match(r"\d{1,2}[.、)）]", ln) or len(ln) < 24 or LABEL.match(ln):
                        if re.match(r"\d{1,2}[.、)）]|[-•●]", ln) and buf:
                            out.append(unit(f"page {n + 1}", buf))
                            buf = ""
                        out.append(unit(f"page {n + 1}", f"{buf} {ln}".strip()))
                        buf = ""
                    else:
                        buf = f"{buf} {ln}".strip()
                if buf:
                    out.append(unit(f"page {n + 1}", buf))
    return {"title": "", "units": out, "pages": pages, "note": f"scan {len(blank)}" if blank else ""}


def _md(t: str, md: bool) -> dict:
    out, rows, at = [], [], 0
    lines = t.replace("\r\n", "\n").split("\n")

    def end():
        nonlocal rows
        if rows:
            a = at
            out.extend(table(rows, lambda i: f"line {a + i - 1}"))
            rows = []
    for n, ln in enumerate(lines, 1):
        s = ln.strip()
        if s.startswith("|") and s.count("|") > 1:
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue
            at = at if rows else n
            rows.append(cells)
            continue
        end()
        if not s:
            continue
        m = re.match(r"(#{1,6})\s+(.+)", s)
        head = min(4, len(m[1])) if m else 0 if md else _plain(s)
        out.append(unit(f"line {n}", re.sub(r"\*\*|__|`", "", m[2] if m else s), head))
    end()
    return {"title": next((u["text"] for u in out if u["head"]), ""), "units": out, "pages": 1}


def read(name: str, blob: bytes) -> dict:
    ext = Path(name).suffix.lower()
    try:
        if ext in (".html", ".htm"):
            got = _html(blob)
        elif ext == ".docx":
            got = _docx(blob)
        elif ext in (".xlsx", ".xlsm"):
            got = _xlsx(blob)
        elif ext == ".pptx":
            got = _pptx(blob)
        elif ext == ".pdf":
            got = _pdf(blob)
        elif ext == ".csv":
            got = {"title": "", "units": table(list(csv.reader(io.StringIO(text_of(blob)))), lambda i: f"row {i}"), "pages": 1}
        elif ext == ".json":
            got = {"title": "", "units": data(json.loads(text_of(blob))), "pages": 1}
        elif ext in (".md", ".markdown", ".txt"):
            got = _md(text_of(blob), ext != ".txt")
        else:
            raise ReadError(f"{name}：这种文件放不进知识 | this kind of file cannot be read")
    except ReadError:
        raise
    except Exception as e:                      # damaged, locked, not what its name says: that is said, the other files go on
        raise ReadError(f"{name}：打不开（{type(e).__name__}）。有密码或正开着的话，另存一份再放 | could not be opened ({type(e).__name__}); save a copy without a password") from e
    got["units"] = [u for u in _kept(got["units"])]
    return {"note": "", **got}


def _kept(units: list[dict]) -> list[dict]:
    """Empty pieces go; `up` still points at the right one."""
    new, out = {}, []
    for i, u in enumerate(units):
        if len(u["text"]) > 1:
            new[i] = len(out)
            out.append(u)
    for u in out:
        u["up"] = new.get(u["up"]) if u["up"] is not None else None
    return out
