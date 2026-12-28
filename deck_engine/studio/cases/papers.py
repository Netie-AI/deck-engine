"""Any paper to rows with their place, what kind of paper it is, and the fields and tables of a kind found in it. Rules only, no model.

A row is {"loc": "page 2" | "Sheet1 row 5" | "table 3 row 2", "cells": [text, ...], "t": table number or None, "head": bool}.
A finding is {"value", "show", "paper", "role", "loc", "label", "how"}: the typed value, the words as written, and where they stand.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from ... import pdfread

HERE = Path(__file__).resolve().parent
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".heic", ".tif", ".tiff"}
EXT = {".docx", ".xlsx", ".xlsm", ".csv", ".pptx", ".pdf", ".txt", ".md", ".html", ".htm", ".eml"} | PICTURES
MAX_ROWS = 4000


class PaperError(ValueError):
    pass


@lru_cache(maxsize=16)
def _kind(path: str, stamp: float, size: int = 0) -> dict:
    return json.loads(Path(path).read_text("utf-8"))


def kinds(store: Path | None = None) -> list[dict]:
    """The kinds that came with the app, and the ones a newer pack put in the store (same id: the newer version wins)."""
    out: dict[str, dict] = {}
    for d in (HERE / "kinds", (store / "cases" / "kinds") if store else None):
        for f in sorted(d.glob("*.json")) + sorted(d.glob("*/kind.json")) if d and d.is_dir() else []:
            try:
                st = f.stat()
                k = _kind(str(f), st.st_mtime, st.st_size)
            except ValueError:
                continue
            if k.get("id") and (k["id"] not in out or str(k.get("version")) >= str(out[k["id"]].get("version"))):
                out[k["id"]] = k
    return list(out.values())


def kind(kid: str, store: Path | None = None) -> dict:
    for k in kinds(store):
        if k["id"] == kid:
            return k
    raise PaperError(f"no such kind of deck: {kid}")


# ------------------------------------------------------------------ reading

def _clean(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d") if v.time() == dt.time() else v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else f"{v:.10g}"
    return re.sub(r"[ \t\u00a0\u3000]+", " ", str(v)).strip()


def _row(rows: list, loc: str, cells, t=None, head=False, col=0):
    cells = [_clean(c) for c in cells]
    while cells and not cells[-1]:
        cells.pop()
    if any(cells) and len(rows) < MAX_ROWS:
        rows.append({"loc": loc, "cells": cells, "t": t, "head": head})


def _docx(blob: bytes, rows: list, pics: list):
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = Document(io.BytesIO(blob))
    nt = np = 0
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:p"):
            p = Paragraph(el, d)
            np += 1
            if p.text.strip():
                style = (p.style.name if p.style is not None else "") or ""
                bold = bool(p.runs) and all(r.bold for r in p.runs if r.text.strip())
                for ln in p.text.split("\n"):
                    _row(rows, f"paragraph {np}", [ln], None, style.lower().startswith(("heading", "title")) or (bold and len(ln) < 40))
        elif el.tag == qn("w:tbl"):
            nt += 1
            for i, r in enumerate(Table(el, d).rows, 1):
                cells, last = [], None
                for c in r.cells:           # a merged cell comes back once per grid column: keep it once
                    if c._tc is not last:
                        cells.append(c.text.replace("\n", " "))
                    last = c._tc
                _row(rows, f"table {nt} row {i}", cells, nt)
    for s in d.sections:
        for p in list(s.header.paragraphs) + list(s.footer.paragraphs):
            if p.text.strip():
                _row(rows, "header", [p.text])
    for r in d.part.rels.values():
        if "image" in r.reltype and not r.is_external:
            pics.append(r.target_part.blob)


def _xlsx(blob: bytes, rows: list, pics: list):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(blob), data_only=True)
    raw = None
    for n, ws in enumerate(wb.worksheets, 1):
        if ws.sheet_state != "visible":
            continue
        gap = 0
        t = n * 1000
        for i, r in enumerate(ws.iter_rows(max_row=MAX_ROWS), 1):
            vals = [c.value for c in r]
            if not any(v not in (None, "") for v in vals):
                gap += 1
                if gap == 1:
                    t += 1          # a blank row ends a table
                continue
            gap = 0
            if any(isinstance(v, float) and "%" in (c.number_format or "") for v, c in zip(vals, r)):
                vals = [f"{v * 100:.6g}%" if isinstance(v, (int, float)) and "%" in (c.number_format or "") else v for v, c in zip(vals, r)]
            _row(rows, f"{ws.title} row {i}", vals, t)
    if not rows:                    # a workbook saved by a program holds formulas without their results
        raw = load_workbook(io.BytesIO(blob))
        if any(str(c.value).startswith("=") for ws in raw.worksheets for r in ws.iter_rows(max_row=200) for c in r if c.value):
            raise PaperError("this workbook holds formulas without results: open it in Excel, save it, and add it again")


def _pptx(blob: bytes, rows: list, pics: list):
    from pptx import Presentation
    p = Presentation(io.BytesIO(blob))
    nt = 0

    def walk(shapes, n):
        nonlocal nt
        for sh in sorted(shapes, key=lambda s: ((s.top or 0) // 200000, s.left or 0)):
            if sh.shape_type == 6:
                walk(sh.shapes, n)
            elif getattr(sh, "has_table", False) and sh.has_table:
                nt += 1
                for i, r in enumerate(sh.table.rows, 1):
                    _row(rows, f"slide {n} table row {i}", [c.text.replace("\n", " ") for c in r.cells], 50000 + nt)
            elif sh.has_text_frame:
                title = sh.is_placeholder and sh.placeholder_format.type in (1, 3)
                for par in sh.text_frame.paragraphs:
                    _row(rows, f"slide {n}", ["".join(r.text for r in par.runs)], None, bool(title))
    for n, s in enumerate(p.slides, 1):
        walk(s.shapes, n)


@pdfread.alone
def _pdf(blob: bytes, rows: list, pics: list):
    import pypdfium2 as pdfium
    d = pdfium.PdfDocument(blob)
    for n in range(min(len(d), 200)):
        tp = d[n].get_textpage()
        # words by their place: a PDF has no table, only words that line up
        chars = tp.count_chars()
        if chars < 8:
            continue
        lines: dict[int, list] = {}
        for k in range(tp.count_rects()):
            l, b, r, t = tp.get_rect(k)
            txt = tp.get_text_bounded(l, b, r, t).strip()
            if txt:
                y = round((b + t) / 2)
                key = next((q for q in lines if abs(q - y) <= 4), y)
                lines.setdefault(key, []).append((l, r, txt.replace("\r\n", " ").replace("\n", " ")))
        prev, cols = None, 0
        t = 90000 + n * 100
        for y in sorted(lines, reverse=True):
            parts = sorted(lines[y])
            cells, end = [], None
            for l, r, txt in parts:
                if end is not None and l - end < 7:
                    cells[-1] += ("" if l - end < 1.5 else " ") + txt
                else:
                    cells.append(txt)
                end = r
            if len(cells) == 1 or prev is not None and prev - y > 34:
                t += 1
            prev = y
            _row(rows, f"page {n + 1}", cells, t if len(cells) > 1 else None)


SCAN = "（扫描识别）"            # on every place read by OCR, so a figure from a scan is always seen as one


def _ocr_rows(image, loc: str, rows: list, t0: int) -> int:
    """A picture of a page read on this computer: printed lines in order, and boxes that stand in columns as the cells of a table.
    -> how many lines. 0 when nothing is there; -1 when this computer has no reader."""
    from intake import ocr
    eng, _ = ocr.engine()
    if eng is None:
        return -1
    import numpy as np
    im = image.convert("RGB")
    im.thumbnail((2200, 2200))
    try:
        res = eng(np.array(im))
    except Exception:                       # the reader broke on this page: the file is still kept, and marked as not read
        return -1
    boxes = [(min(q[0] for q in b), max(q[0] for q in b), sum(q[1] for q in b) / 4, max(q[1] for q in b) - min(q[1] for q in b), t) for b, t, c in ocr._boxes(res[0] if isinstance(res, tuple) else res) if c >= .5 and t.strip()]
    lines: list[list] = []
    for b in sorted(boxes, key=lambda b: b[2]):
        if lines and abs(lines[-1][-1][2] - b[2]) < max(8, min(b[3], lines[-1][-1][3]) * .55):
            lines[-1].append(b)
        else:
            lines.append([b])
    i, t = 0, t0
    lines = [sorted(x) for x in lines]
    while i < len(lines):
        j = i
        while j < len(lines) and len(lines[j]) >= 2:
            j += 1
        if j - i >= 2:                      # a table: the columns are where most of its cells start
            starts: list[float] = []
            for x in sorted(c[0] for ln in lines[i:j] for c in ln):
                if not starts or x - starts[-1] > im.width * .035:
                    starts.append(x)
            t += 1
            for ln in lines[i:j]:
                cells = [""] * len(starts)
                for c in ln:
                    n = max((k for k, x in enumerate(starts) if x <= c[0] + im.width * .02), default=0)
                    cells[n] = (cells[n] + " " + c[4]).strip()
                _row(rows, loc + SCAN, cells, t)
            i = j
        else:
            _row(rows, loc + SCAN, [" ".join(c[4] for c in lines[i])], None, False)
            i += 1
    return len(lines)


def _lines_of(im) -> tuple[list[int], list[int]]:
    """Where a table is ruled: y of the lines across, x of the lines down. Dotted lines count; text does not reach from edge to edge."""
    import numpy as np
    a = np.array(im.convert("L")) < 150
    h, w = a.shape

    def ruled(m, need: float) -> list[int]:
        n, L = m.shape
        bins = max(12, L // 14)
        cut = m[:, : L // bins * bins].reshape(n, bins, -1).any(axis=2).mean(axis=1)
        at = [i for i in range(n) if cut[i] >= need]
        out: list[int] = []
        for i in at:
            if not out or i - last > 3:
                out.append(i)
            last = i
        return out
    ys = ruled(a, .9)
    # a line down is thin and dark from row to row, with white on both sides; a column of digits is not
    rows_ = [i for i in range(h) if all(abs(i - y) > 1 for y in ys)]
    d = a[rows_].mean(axis=0)
    xs: list[int] = []
    for x in range(w):
        side = min(d[max(0, x - 4):max(1, x - 1)].mean() if x > 4 else 0, d[x + 2:x + 5].mean() if x < w - 5 else 0)
        if d[x] >= .28 and d[x] >= 2.2 * side + .1 and (not xs or x - xs[-1] > 4):
            xs.append(x)
    return ys, xs


def _grid_rows(im, loc: str, rows: list, t: int) -> int:
    """A ruled table in a picture, cell by cell: each column is read on its own, so words of two cells never run together."""
    from PIL import Image
    from intake import ocr
    ys, xs = _lines_of(im)
    if len(ys) < 5 or len(xs) < 3:
        return 0
    if ys[0] > im.height * .02:
        ys.insert(0, 0)
    if im.height - ys[-1] > im.height * .015:
        ys.append(im.height - 1)
    xs = [x for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > im.width * .025]
    if xs[0] > im.width * .04:
        xs.insert(0, 0)
    if im.width - xs[-1] > im.width * .03:
        xs.append(im.width - 1)
    if len(xs) < 4:
        return 0
    eng, _ = ocr.engine()
    if eng is None:
        return -1
    import numpy as np
    k = min(3.0, max(1.0, 2000 / max(im.size)))
    big = im.convert("RGB").resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
    cells = [[[] for _ in xs[1:]] for _ in ys[1:]]
    whole: dict[int, str] = {}
    for c, (l, r) in enumerate(zip(xs, xs[1:])):
        part = big.crop((int((l + 1) * k), 0, int(r * k), big.height))
        pad = Image.new("RGB", (part.width + 40, part.height), "white")
        pad.paste(part, (20, 0))
        try:
            res = eng(np.array(pad), use_cls=False)
        except Exception:
            continue
        for b, s, conf in ocr._boxes(res[0] if isinstance(res, tuple) else res):
            y = sum(q[1] for q in b) / 4 / k
            i = next((i for i, (u, d) in enumerate(zip(ys, ys[1:])) if u <= y < d), None)
            if i is not None and conf >= .5 and s.strip():
                cells[i][c].append((y, min(q[0] for q in b), s.strip()))
    # the last column holds the quantities: one short number a cell, read by itself, because a finder of text lines misses single digits
    l, r = xs[-2], xs[-1]
    for i, (u, d) in enumerate(zip(ys, ys[1:])):
        if d - u < 6 or not any(cells[i][c] for c in range(len(xs) - 2)):
            continue
        one = big.crop((int((l + 2) * k), int((u + 1.5) * k), int((r - 1) * k), int((d - .5) * k)))
        dark = np.array(one.convert("L")) < 150
        yy, xx = np.where(dark)
        if not len(yy):
            continue
        box = one.crop((max(0, xx.min() - 12), max(0, yy.min() - 8), min(one.width, xx.max() + 12), min(one.height, yy.max() + 8)))
        pad = Image.new("RGB", (max(box.width + 24, 64), box.height + 12), "white")
        pad.paste(box, ((pad.width - box.width) // 2, 6))
        try:
            res = eng(np.array(pad), use_det=False, use_cls=False, use_rec=True)
            t_, c_ = (res.txts[0], res.scores[0]) if getattr(res, "txts", None) else ("", 0)
        except Exception:
            continue
        t_ = t_.strip()
        if re.fullmatch(r"[\d,.]+", t_):
            cells[i][-1] = [(0, 0, t_)] if c_ >= .8 else [(0, 0, t_ + "?")]
    if hasattr(eng, "update_params"):       # the engine keeps the last setting: back to finding lines for the next picture
        eng.update_params(use_det=True, use_cls=True, use_rec=True)
    n = 0
    for i, row in enumerate(cells):
        got = [_clean(" ".join(s for _, _, s in sorted(x, key=lambda q: (round(q[0] / 4), q[1])))) for x in row]
        if any(got):
            _row(rows, loc + SCAN, got, t)
            n += 1
    return n


def _scan_pdf(blob: bytes, rows: list, only: set[int] | None = None, most: int = 40) -> int:
    n = 0
    with pdfread.open_pdf(blob) as d:
        pages = len(d)
    for i in range(min(pages, most)):
        if only is not None and i not in only:
            continue
        with pdfread.open_pdf(blob) as d:                   # reading the letters takes long: others may use PDFium meanwhile
            im = d[i].render(scale=2.2).to_pil().copy()
        got = _ocr_rows(im, f"page {i + 1}", rows, 80000 + i * 20)
        if got < 0:
            return -1
        n += got
    return n


def _document(blob: bytes, rows: list) -> bool:
    """A photo or screenshot of a paper is read; a photo of a room is a photo. Many printed lines make a paper."""
    from PIL import Image, ImageOps
    got: list = []
    try:
        n = _ocr_rows(ImageOps.exif_transpose(Image.open(io.BytesIO(blob))), "图片", got, 90000)
    except Exception:
        return False
    # an axis with its numbers is a graph, not a paper: its figures are never read off
    wordy = sum(1 for r in got if len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z]{2,}", " ".join(r["cells"]))) >= 2)
    if n < 6 or wordy < max(5, .6 * len(got)):
        return False
    rows += got
    return True


def _mail(blob: bytes) -> str:
    """Subject, people, date and the words of a mail. What is attached is a paper of its own (formats.expand)."""
    import email
    from email import policy
    from ..notes import _html
    m = email.message_from_bytes(blob, policy=policy.default)
    body = m.get_body(preferencelist=("html", "plain"))
    text = ""
    if body is not None:
        try:
            text = body.get_content()
        except (LookupError, UnicodeError):         # a charset name nobody knows
            text = (body.get_payload(decode=True) or b"").decode("gb18030", "replace")
        if body.get_content_type() == "text/html":
            text = _html(text)
    head = [f"{zh}: {m[k]}" for zh, k in (("Subject", "Subject"), ("Date", "Date"), ("From", "From"), ("To", "To")) if m[k]]
    return "\n".join(head) + "\n" + text


def read(name: str, blob: bytes) -> dict:
    """{"name", "rows", "pictures": [bytes], "picture": bool, "note"}"""
    ext = Path(name).suffix.lower()
    rows: list = []
    pics: list = []
    note = ""
    if ext in PICTURES:
        paper = _document(blob, rows)
        return {"name": name, "rows": rows, "pictures": [blob], "picture": not paper, "note": "ocr" if paper else ""}
    try:
        if ext == ".docx":
            _docx(blob, rows, pics)
        elif ext in (".xlsx", ".xlsm"):
            _xlsx(blob, rows, pics)
        elif ext == ".pptx":
            _pptx(blob, rows, pics)
        elif ext == ".pdf":
            _pdf(blob, rows, pics)
            have = {r["loc"] for r in rows}
            with pdfread.open_pdf(blob) as d:
                blank = {i for i in range(min(40, len(d))) if f"page {i + 1}" not in have}
            if blank:                       # pages without letters are scans
                got = _scan_pdf(blob, rows, blank)
                note = "ocr" if got > 0 else "" if rows and got == 0 else "scan"
        elif ext == ".csv":
            import csv
            for enc in ("utf-8-sig", "gb18030"):
                try:
                    text = blob.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            for i, r in enumerate(csv.reader(io.StringIO(text)), 1):
                _row(rows, f"row {i}", r, 1)
        elif ext in EXT:
            from intake import to_text
            t = 0
            for i, ln in enumerate((_mail(blob) if ext == ".eml" else to_text.convert(name, blob)["markdown"]).splitlines(), 1):
                if ln.strip().startswith("|"):
                    cells = [c.strip() for c in ln.strip().strip("|").split("|")]
                    if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                        _row(rows, f"line {i}", cells, 7000 + t)
                else:
                    t += 1
                    _row(rows, f"line {i}", [re.sub(r"^#+\s*", "", ln)], None, ln.startswith("#"))
        else:
            raise PaperError(f"{ext or 'this file'} is not a paper the studio reads. Save it as PDF, Word, Excel or PowerPoint.")
    except PaperError:
        raise
    except Exception as e:      # a damaged or locked file: said, never skipped in silence
        raise PaperError(f"{name} could not be opened ({type(e).__name__}). If it has a password or is open in Office, save a copy without it.") from e
    return {"name": name, "rows": rows, "pictures": pics, "picture": False, "note": note}


def role_of(k: dict, name: str, rows: list) -> str:
    """What kind of paper it is: the first lines say it, the file name helps, and the tables it holds decide between two."""
    if Path(name).suffix.lower() in PICTURES and not rows:
        return "photo"
    head = " \n".join(" ".join(r["cells"]) for r in rows[:14])
    body = " \n".join(" ".join(r["cells"]) for r in rows[:400])
    best, score = "other", 0.0
    for rid, r in k["roles"].items():
        s = 3.2 * bool(re.search(r["file"], Path(name).stem, re.I)) + 2.0 * bool(re.search(r["detect"], head, re.I)) + min(3, len(re.findall(r["detect"], body, re.I))) * .35
        if s > score:
            best, score = rid, s
    if Path(name).suffix.lower() == ".pptx" and re.search(k.get("detect") or "$^", name + " " + head, re.I):
        # the review before this one, of the same project, is a paper to read; a finished deck of this very kind is an example
        early = next((i for i, r in k["roles"].items() if r.get("early") and re.search(r["file"], name, re.I)), None)
        return early or "deck"
    return best if score >= .7 else "other"


# ------------------------------------------------------------------ values

MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
DATE = re.compile(r"(?<!\d)(20\d\d)\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?|(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d)(?!\d)"
                  r"|(?<!\d)(\d{1,2})(?:st|nd|rd|th)?[ -]([A-Za-z]{3,9})\.?,?[ -](20\d\d)|([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (20\d\d)")
CUR = r"SGD|S\$|USD|US\$|RMB|CNY|￥|¥|MYR|RM|IDR|Rp|EUR|€|THB|HKD|\$|新元|新币|美元|人民币|元"
CURN = {"S$": "SGD", "US$": "USD", "￥": "CNY", "¥": "CNY", "RMB": "CNY", "人民币": "CNY", "元": "CNY", "新元": "SGD", "新币": "SGD", "美元": "USD", "RM": "MYR", "Rp": "IDR", "€": "EUR"}
NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
MONEY = re.compile(rf"(?:(?P<c1>{CUR})\s*)?(?P<n>{NUM})\s*(?P<k>万|百万|亿|k\b|m\b|mil(?:lion)?\b)?\s*(?P<c2>{CUR})?", re.I)
KM = {"万": 1e4, "百万": 1e6, "亿": 1e8, "k": 1e3, "m": 1e6, "mil": 1e6, "million": 1e6}


def date_of(s: str) -> str | None:
    for m in DATE.finditer(str(s)):
        g = m.groups()
        try:
            if g[0]:
                y, mo, d = int(g[0]), int(g[1]), int(g[2])
            elif g[5]:
                y, mo, d = int(g[5]), int(g[4]), int(g[3])          # day first: the SG and MY habit
            elif g[8]:
                y, mo, d = int(g[8]), MONTHS[g[7][:3].lower()], int(g[6])
            else:
                y, mo, d = int(g[11]), MONTHS[g[9][:3].lower()], int(g[10])
            return dt.date(y, mo, d).isoformat()
        except (KeyError, ValueError):
            continue
    return None


def money_of(s: str) -> tuple[float, str] | None:
    best = None
    for m in MONEY.finditer(str(s)):
        c = m["c1"] or m["c2"]
        v = float(m["n"].replace(",", "")) * KM.get((m["k"] or "").lower(), 1)
        cur = CURN.get(c, CURN.get((c or "").upper(), (c or "").upper())) if c else ""
        rank = (bool(c), "," in m["n"], v)
        if best is None or rank > best[0]:
            best = (rank, (v, cur))
    return best[1] if best else None


def number_of(s: str) -> float | None:
    m = re.search(rf"(?<![\w.])(?<!第 )(?<!图 )-?(?:{NUM})", str(s))          # row 3 and figure 1 are not amounts
    return float(m[0].replace(",", "")) if m else None


CODE = re.compile(r"(?=[A-Za-z0-9/_-]*\d)[A-Za-z0-9][A-Za-z0-9/_-]{3,}")
EMPTY = re.compile(r"^\s*(tbd|tba|n/?a|待定|待确认|待补充|无|-+|/|—+|\?+|xx+)?\s*$", re.I)


def typed(kind_: str, s: str):
    """(value, words to show) or None when the text holds no value of that type."""
    s = _clean(s).strip(" ：:;；。,，")
    if EMPTY.match(s):
        return None
    if kind_ == "date":
        v = date_of(s)
        return (v, v) if v else None
    if kind_ == "money":
        v = money_of(s)
        if v and not v[1] and v[0] < 100:           # a bare "3" next to a word like price is a count
            return None
        return ({"n": v[0], "cur": v[1]}, s if len(s) < 40 else f"{v[1]} {v[0]:,.0f}".strip()) if v else None
    if kind_ == "number":
        v = number_of(s)
        return (v, f"{v:g}") if v is not None else None
    if kind_ == "code":
        m = CODE.search(s)
        return (m[0], m[0]) if m else None
    return (s, s) if len(s) <= 400 else (s[:400], s[:400])


# ------------------------------------------------------------------ fields

def norm(s: str) -> str:
    return re.sub(r"[\s：:*＊（）()\[\]【】]+", " ", unicodedata.normalize("NFKC", _clean(s))).strip().lower()


@lru_cache(maxsize=4096)
def _full(alias: str) -> re.Pattern:
    return re.compile(rf"^(?:\d+(?:\.\d+)*[.、 ]*)?(?:{alias})(?: ?[（(\[/].{{0,24}}| (?:sgd|usd|cny|myr|kw|kg.{{0,4}}|date|日期|年|个|年限))?$", re.I)


@lru_cache(maxsize=512)
def _say(rx: str) -> re.Pattern:
    return re.compile(rx, re.I)


@lru_cache(maxsize=4096)
def _inline(alias: str, kind_: str) -> re.Pattern:
    gap = r"(?:\s*(?:为|是|[:：]|约|不超过|at|is|of|on|:)\s*|\s{1,3}|[^\dA-Za-z\n。；;]{0,8}?)"
    val = {"date": rf"(?:{DATE.pattern})", "money": rf"(?:(?:{CUR})\s*(?:{NUM})(?:\s*(?:万|百万|亿|k|m|million))?|(?:{NUM})\s*(?:万|百万|亿)?\s*(?:{CUR}))",
           "number": rf"(?<!第)(?<!第 )(?<!图 )(?:{NUM})", "code": CODE.pattern}.get(kind_)
    if not val:
        return re.compile(rf"^(?:{alias})\s*[:：]\s*(?P<v>.+)$", re.I)
    # 空闲机柜 11 is not how many racks are needed: a word in front that turns the meaning is not this label
    return re.compile(rf"(?<![闲用余空剩])(?:{alias}){gap}(?P<v>{val})" if not alias.isascii() else rf"(?<![A-Za-z])(?:{alias}){gap}(?P<v>{val})", re.I)


def label_hit(label: str, aliases: list[str]) -> bool:
    if not label or len(label) > 60:
        return False
    # "空闲机柜数 (rack_free)", "2.1 楼面承重": the words in brackets and the numbering do not name the field
    bare = re.sub(r"[（(\[【][^）)\]】]*[）)\]】]", " ", label)
    return any(n and len(n) <= 40 and any(_full(a).match(n) for a in aliases) for n in {norm(label), norm(bare)})


UNITS = re.compile(r"^\s*(kwh?|kva|w\b|kg|%|年|years?|个月|months?|天|days?|人|小时|hours?|sgd|usd|cny|myr|元|g\b|u\b|台|套|柜|racks?|个)", re.I)
UNIT_OK = {"kW": r"kw|kva|w\b", "kg": r"kg", "kg/m2": r"kg", "年": r"年|year", "个": r"个|柜|rack|台"}


def unit_fits(f: dict, after: str) -> bool:
    """8.3 kW is not a number of racks: a figure followed by the unit of something else is not this field."""
    m = UNITS.match(after)
    return not m or f["type"] != "number" or not f.get("unit") or bool(re.match(UNIT_OK.get(f["unit"], ""), m[1], re.I))


def fields_in(k: dict, paper: dict, extra: list[dict] = ()) -> dict[str, list[dict]]:
    """`fit` of a field: what its value has to look like (a network names speeds or layers, not a sales channel)."""
    out: dict[str, list[dict]] = {}
    tabs = {i for t in paper.get("_tables") or [] for i in t["rows_at"]}

    def add(f, raw, loc, label, how):
        v = typed(f["type"], raw)
        if v is None or f.get("fit") and not re.search(f["fit"], str(v[1]), re.I) or (f.get("only") and paper["role"] not in f["only"] + ["other"]):
            return
        if f["type"] == "number" and f.get("unit") == "kW" and re.search(r"\d\s*w(?:att)?s?\b", raw, re.I) and not re.search(r"kw|kva", raw, re.I):
            v = (v[0] / 1000, f"{v[0] / 1000:g}")
        got = out.setdefault(f["id"], [])
        if all(not same(g["value"], v[0]) for g in got):
            got.append({"value": v[0], "show": v[1], "paper": paper["name"], "role": paper["role"], "loc": loc, "label": _clean(label)[:60], "how": how})
    paired = {}
    for h in pair_rows(k, paper) if paper["role"] not in ("po", "boq", "risk") else []:
        paired[h["i"]] = h
        for fid, v in ((h["need"], h["a"]), (h["actual"], h["b"])):
            out.setdefault(fid, []).append({"value": v[0], "show": v[1], "paper": paper["name"], "role": paper["role"], "loc": h["row"]["_loc"], "label": h["row"]["item"][:60], "how": "row"})
    for i, r in enumerate(paper["rows"]):
        cells = r["cells"]
        if i in paired:
            continue
        for f in list(k["fields"]) + list(extra):
            for c, cell in enumerate(cells):
                if not cell or len(cell) > 600:
                    continue
                m = re.match(r"^\s*(.{1,40}?)\s*[:：]\s*(.+)$", cell)
                if m and label_hit(m[1], f["alias"]):
                    add(f, m[2], r["loc"], m[1], "label")
                elif label_hit(cell.rstrip("：: "), f["alias"]) and i not in tabs:
                    nxt = next((x for x in cells[c + 1:] if x), "")
                    if nxt and not any(label_hit(nxt, g["alias"]) for g in k["fields"]):
                        add(f, nxt, r["loc"], cell, "label")
                    elif not nxt and len(cells) == 1 and i + 1 < len(paper["rows"]) and f["type"] != "text" and not r.get("t"):
                        add(f, " ".join(paper["rows"][i + 1]["cells"])[:80], paper["rows"][i + 1]["loc"], cell, "next line")
                elif f["type"] != "text" and len(cell) > 8 and i not in tabs:
                    for a in f["alias"]:
                        for m in _inline(a, f["type"]).finditer(cell):
                            if unit_fits(f, cell[m.end("v"):]):
                                add(f, m["v"], r["loc"], a if a.isascii() is False else m[0][:30], "sentence")
                if f.get("say") and len(cell) > 5 and i not in tabs and (not f.get("only") or paper["role"] in f["only"]):
                    for rx in f["say"]:
                        m = _say(rx).search(cell)
                        if m:
                            add(f, m["v"], r["loc"], m[0][:30], "sentence")
                            break
    return out


def same(a, b) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return abs(a["n"] - b["n"]) < max(1.0, abs(a["n"]) * 1e-6) and (not a["cur"] or not b["cur"] or a["cur"] == b["cur"])
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-6
    return norm(str(a)) == norm(str(b))


# ------------------------------------------------------------------ tables and lists

TOTAL = re.compile(r"^\s*(合计|总计|小计|总价|total|grand total|sub-?total|sum)\b", re.I)


def _head_of(spec: dict, cells: list[str]) -> dict[int, str]:
    got: dict[int, str] = {}
    used = set()
    for exact in (True, False):
        for c, cell in enumerate(cells):
            if c in got or not cell or len(cell) > 40:
                continue
            n = norm(cell)
            for col, al in spec["cols"].items():
                if col in used:
                    continue
                if any((_full(a).match(n) if exact else re.search(rf"(?:{a})", n, re.I) and len(n) <= 14) for a in al if exact or len(a) > 2 or not a.isascii()):
                    got[c] = col
                    used.add(col)
                    break
    return got


PART = re.compile(r"^(?:\d{8,10}|\d{4,6}[A-Z]{2,4}(?:-[0-9A-Z]{1,4})?|\d{7,8}-\d{3})$")
COUNT = re.compile(r"^\d{1,5}$")


def _bare_boq(rows: list) -> list[dict]:
    """A configuration list with no header line, the way it is pasted from a quoting tool: part code, model, description, number at the end.
    The line above a part (6.1.2 Controller Enclosure) names its group; a total line closes a unit."""
    out, unit, group = [], "", ""
    for r in rows:
        c = [x for x in r["cells"] if x]
        code = next((x for x in c[:2] if PART.match(x.replace(" ", "").upper())), None)
        if r.get("t") is None or len(c) < 1:
            continue
        if code and COUNT.match(c[-1]) and len(c) >= 3:
            rest = [x for x in c[c.index(code) + 1:-1]]
            out.append({"no": code, "name": max(rest, key=len) if rest else code, "model": rest[0] if len(rest) > 1 else code, "qty": c[-1], "group": group or unit, "unit_of": unit, "_loc": r["loc"]})
        elif not code and len(c) <= 2 and re.match(r"^\d+(\.\d+)*$", c[0]) and len(c) == 2:
            unit, group = (c[1], "") if c[0].count(".") <= 1 else (unit, c[1])
    return out if len(out) >= 3 else []


def tables_in(k: dict, paper: dict) -> dict[str, dict]:
    """{table id: {"rows": [{col: text}], "head": {col: header text}, "loc", "paper", "role"}}, one table of each type per paper:
    the best header wins; two tables with the same header (a BOQ split over sheets) are joined."""
    rows = paper["rows"]
    cands = []
    for i, r in enumerate(rows):
        if r.get("t") is None or len([c for c in r["cells"] if c]) < 2:
            continue
        for spec in k["tables"]:
            h = _head_of(spec, r["cells"])
            for col, other in (spec.get("stand") or {}).items():        # a short survey has only "result", and writes there what was found
                if col not in h.values() and other in h.values():
                    h = {c: col if v == other else v for c, v in h.items()}
            if set(spec["need"]) <= set(h.values()) and len(h) >= 2:
                exact = sum(any(_full(a).match(norm(r["cells"][c])) for a in spec["cols"][col]) for c, col in h.items())
                pri = 1.5 if paper["role"] == spec["wins"][0] else .7 if paper["role"] in spec["wins"] else 0
                cands.append((exact + .3 * len(h) + pri - .25 * max(0, len([x for x in r["cells"] if x]) - len(h)), i, spec, h))
    heads_at = {i for sc, i, spec, h in cands if sum(any(_full(a).match(norm(rows[i]["cells"][c])) for a in spec["cols"][col]) for c, col in h.items()) >= 2}
    out: dict[str, dict] = {}
    taken: set[int] = set()
    paper["_tables"] = []
    for sc, i, spec, h in sorted(cands, key=lambda x: (-x[0], x[1])):
        if i in taken:
            continue
        got, at, group = [], [i], ""
        for j in range(i + 1, len(rows)):
            r = rows[j]
            if r.get("t") != rows[i]["t"] or j in taken:
                break
            if j in heads_at:          # the next table starts right under this one
                break
            at.append(j)
            cells = r["cells"] + [""] * (max(h) + 1 - len(r["cells"]))
            rec = {col: cells[c] for c, col in h.items()}
            filled = [x for x in rec.values() if x]
            if len([c for c in r["cells"] if c]) == 1 and len(h) > 2:
                group = next(c for c in r["cells"] if c)              # a line across the table names the group below it
                continue
            if any(TOTAL.match(c) for c in r["cells"] if c) or len(filled) < 2:
                continue
            if group and "group" in spec["cols"] and not rec.get("group"):
                rec["group"] = group
            rec["_loc"] = r["loc"]
            got.append(rec)
        if not got:
            continue
        if spec["id"] == "site" and paper["role"] not in ("survey", "design", "other"):
            continue
        taken.update(at)
        paper["_tables"].append({"id": spec["id"], "rows_at": at})
        head = {col: rows[i]["cells"][c] for c, col in h.items()}
        if spec["id"] in out:
            if set(out[spec["id"]]["head"]) == set(head):
                out[spec["id"]]["rows"] += got
            continue
        out[spec["id"]] = {"rows": got, "head": head, "loc": rows[i]["loc"], "paper": paper["name"], "role": paper["role"]}
    if "boq" not in out and any(t["id"] == "boq" for t in k["tables"]):
        got = _bare_boq(rows)
        if got:
            out["boq"] = {"rows": got, "head": {"name": "描述", "model": "部件", "qty": "数量", "group": "分组"}, "loc": got[0]["_loc"], "paper": paper["name"], "role": paper["role"]}
    if "site" not in out and paper["role"] == "survey":       # no header the kind knows, but the lines have the shape of a survey
        hit = pair_rows(k, paper)
        if len(hit) >= 2:
            t = rows[hit[0]["i"]]["t"]
            at = [i for i, r in enumerate(rows) if r.get("t") == t and len([c for c in r["cells"] if c]) >= 3]
            got = []
            for i in at:
                cells = [c for c in rows[i]["cells"]]
                cells = cells[1:] if re.fullmatch(r"\d{1,2}", cells[0] or "") else cells
                res = cells[-1] if OKNO.match(cells[-1]) and len(cells) > 3 else ""
                if res or any(h["i"] == i for h in hit):
                    got.append({"item": cells[0], "need": cells[1], "actual": cells[2] if len(cells) > 2 else "", "result": res, "_loc": rows[i]["loc"]})
            paper["_tables"].append({"id": "site", "rows_at": at})
            out["site"] = {"rows": got, "head": {"item": "", "need": "", "actual": "", "result": ""}, "loc": rows[at[0]]["loc"], "paper": paper["name"], "role": paper["role"]}
    return out


OKNO = re.compile(r"^\s*(满足|不满足|符合|不符合|通过|不通过|合格|不合格|ok|not ok|pass|fail|yes|no|meets?|超限|√|×|✓|✗)(?![a-z]).{0,12}$", re.I)


def pair_rows(k: dict, paper: dict) -> list[dict]:
    """Survey lines read by their shape, whatever the header says: what the project needs next to what the room gives.
    [{"need": fid, "actual": fid, "row": {item, need, actual, result}, "i": row number}]"""
    by = {f["id"]: f for f in k["fields"]}
    out = []
    for i, r in enumerate(paper["rows"]):
        cells = r["cells"]
        if r.get("t") is None or len(cells) < 3 or not cells[0]:
            continue
        at = 1 if re.fullmatch(r"\d{1,2}", cells[0]) else 0
        rest = [c for c in cells[at + 1:] if c]
        res = rest.pop() if len(rest) > 1 and OKNO.match(rest[-1]) else ""
        if len(rest) < 2 or any(DATE.search(c) for c in rest[:2]):
            continue
        for need, actual in k.get("pairs") or []:
            if label_hit(cells[at], by[need]["alias"]) or label_hit(cells[at], by[actual]["alias"]):
                a, b = typed("number", rest[0]), typed("number", rest[1])
                if a and b:
                    out.append({"need": need, "actual": actual, "a": a, "b": b, "i": i, "row": {"item": cells[at], "need": rest[0], "actual": rest[1], "result": res, "_loc": r["loc"]}})
                break
    return out


BULLET = re.compile(r"^\s*(?:[-*•·●▪■◆✓√]|\(?\d{1,2}[.)、）]|[a-z][.)])\s*")


def lists_in(k: dict, paper: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    rows = paper["rows"]

    def heads(cell: str):
        n = norm(BULLET.sub("", cell))
        # the longest name wins: "不在范围内" is out of scope, not "范围内"
        best = None
        for l in k["lists"]:
            for a in l["head"]:
                m = re.search(rf"(?:{a})", n, re.I)
                if m and len(n) <= (70 if re.search(r"[:：]\s*$", cell) else 28) and (best is None or len(m[0]) > best[0]):
                    best = (len(m[0]), l["id"])
        return best[1] if best else None
    cur, start = None, -9
    for i, r in enumerate(rows):
        cells = [c for c in r["cells"] if c]
        if len(cells) == 1 and r.get("t") is None:
            c = cells[0]
            m = re.match(r"^\s*(.{2,28}?)\s*[:：]\s*(.{4,})$", c)
            if m and heads(m[1]) and not BULLET.match(c):
                items = [x.strip() for x in re.split(r"[;；、]|\d[.)]", m[2]) if len(x.strip()) > 1]
                got = out.setdefault(heads(m[1]), {"items": [], "loc": r["loc"], "paper": paper["name"], "role": paper["role"]})
                got["items"] += [x for x in items if x not in got["items"]]
                cur = None
                continue
            h = heads(c) if (r.get("head") or len(c) <= 28 or re.search(r"[:：]\s*$", c) and len(c) <= 80) and not re.search(r"[。.;；]$", c) else None
            if h:
                cur, start = h, i
                continue
            if r.get("head") or cur is None or (not BULLET.match(c) and i - start > 12):
                cur = None if r.get("head") else cur
                if cur is None:
                    continue
            if len(c) > 200:
                continue
            got = out.setdefault(cur, {"items": [], "loc": r["loc"], "paper": paper["name"], "role": paper["role"]})
            v = BULLET.sub("", c).strip(" ;；。")
            if v and v not in got["items"] and len(got["items"]) < 14:
                got["items"].append(v)
        elif len(cells) == 2 and heads(cells[0]) and r.get("t") is not None:
            got = out.setdefault(heads(cells[0]), {"items": [], "loc": r["loc"], "paper": paper["name"], "role": paper["role"]})
            got["items"] += [x.strip() for x in re.split(r"[;；\n]", cells[1]) if len(x.strip()) > 1 and x.strip() not in got["items"]]
            cur = None
        else:
            cur = None
    return out


CACHE: Path | None = None           # where the text of pasted tables is kept on this computer (desk sets it)


def _pasted_tables(p: dict, got: list[dict], most: int = 24) -> None:
    """People paste a quotation or a plan into a slide as a picture. A picture that holds a table is read as one (marked, like any scan);
    the picture itself stays available. A graph is not a table: most of its lines hold one number."""
    from PIL import Image
    for n, a in enumerate([a for a in got if a.get("blob") and not a.get("alone") and a["kind"] in ("figure", "photo")][:most]):
        rows: list = []
        kept = CACHE / (hashlib.sha1(a["blob"]).hexdigest() + ".json") if CACHE else None
        if kept and kept.is_file():         # the same picture stands in every version of a deck: read once
            for c in json.loads(kept.read_text("utf-8")):
                _row(rows, a["loc"] + SCAN, c, 95000 + n)
        else:
            _grid_rows(Image.open(io.BytesIO(a["blob"])), a["loc"], rows, 95000 + n)
            if kept:
                kept.parent.mkdir(parents=True, exist_ok=True)
                kept.write_text(json.dumps([r["cells"] for r in rows], ensure_ascii=False), "utf-8")
        if not rows:
            continue                        # no ruled lines: a photo or a drawing, shown as it is
        wide = [r for r in rows if len([c for c in r["cells"] if c]) >= 3]
        if len(wide) >= 3 and len(wide) >= .3 * len(rows):
            p["rows"] += rows
            a["kind"] = "scan"
            a["table"] = True


def digest(k: dict, name: str, blob: bytes, role: str | None = None, extra: list[dict] = ()) -> dict:
    """One paper read and understood: what the store keeps next to the file."""
    from . import assets
    p = read(name, blob)
    p["role"] = role or role_of(k, name, p["rows"])
    end = 0
    if Path(name).suffix.lower() == ".pptx":        # slides behind the closing page are spare ones: read, but never put on a page unasked
        on = {int(m[1]) for r in p["rows"] if (m := re.search(r"slide (\d+)", r["loc"]))}
        last = max(on, default=0)
        end = next((n for n in range(max(3, last // 2), last) if n not in on), 0)
    # a photographed page is text; a photo of people under a banner has letters in it and is still a photo
    page = p["note"] == "ocr" and sum(len(c) for r in p["rows"] for c in r["cells"]) > 240
    got = [dict(a, kind="scan") if page and a.get("alone") else a for a in assets.of(name, blob, p["role"])]
    if p["role"] != "deck":
        _pasted_tables(p, got)
    tables = tables_in(k, p) if p["role"] != "deck" else {}
    return {"name": name, "role": p["role"], "rows": p["rows"], "tables": tables, "fields": fields_in(k, p, extra) if p["role"] != "deck" else {},
            "lists": lists_in(k, p) if p["role"] != "deck" else {}, "pictures": len(p["pictures"]), "note": p["note"],
            "assets": [dict(a, spare=True) if end and (m := re.match(r"第 (\d+) 页", a["loc"])) and int(m[1]) > end else a for a in got], "end": end}
