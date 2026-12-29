"""Papers to rows with a place. Rules only. Studio may pass a richer reader (OCR, zip, mail)."""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

TEXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".html", ".htm"}
OFFICE = {".pptx", ".docx", ".xlsx", ".xlsm", ".pdf"}
OK = TEXT | OFFICE


class ReadError(ValueError):
    pass


def rows_of(name: str, blob: bytes, reader=None) -> list[dict]:
    """[{loc, text}]. reader(name, blob) -> same shape or papers.read dict, when the caller has one."""
    if reader is not None:
        got = reader(name, blob)
        if isinstance(got, dict) and "rows" in got:
            out, header = [], []
            for r in got["rows"]:
                loc = str(r.get("loc") or "line") if isinstance(r, dict) else "line"
                cells = [str(c).strip() for c in (r.get("cells") or [])] if isinstance(r, dict) else [str(r)]
                if loc.endswith("row 1") and not header:
                    header = cells
                    text = " | ".join(c for c in cells if c)
                elif header and "row " in loc:
                    text = " | ".join(f"{h}: {c}" for h, c in zip(header, cells) if c)
                else:
                    text = " | ".join(c for c in cells if c) if isinstance(r, dict) else str(r)
                if text.strip():
                    out.append({"loc": loc, "text": text.strip()})
            return out
        if isinstance(got, list):
            return [{"loc": str(x.get("loc") or "line"), "text": str(x.get("text") or "").strip()} for x in got if str(x.get("text") or "").strip()]
    ext = Path(name).suffix.lower()
    if ext in (".txt", ".md", ".markdown", ".html", ".htm"):
        return _lines(_decode(blob), "p")
    if ext in (".csv", ".tsv"):
        return _csv(blob, "\t" if ext == ".tsv" else ",")
    if ext == ".json":
        return _json(blob)
    if ext == ".pptx":
        return _pptx(blob)
    if ext == ".docx":
        return _docx(blob)
    if ext in (".xlsx", ".xlsm"):
        return _xlsx(blob)
    if ext == ".pdf":
        return _pdf(blob)
    raise ReadError(f"{name}: this kind of file is not read here")


def structure_of(name: str, blob: bytes) -> dict | None:
    """Page titles of a finished deck or document. None when the file is not a finished Office report."""
    ext = Path(name).suffix.lower()
    if ext == ".pptx":
        from pptx import Presentation
        prs = Presentation(io.BytesIO(blob))
        titles = []
        for i, slide in enumerate(prs.slides, 1):
            title = ""
            for sh in slide.shapes:
                if getattr(sh, "has_text_frame", False):
                    t = (sh.text_frame.text or "").strip().split("\n")[0].strip()
                    if t:
                        title = t[:80]
                        break
            titles.append(title or f"page {i}")
        return {"file": name, "kind": "deck", "pages": len(titles), "titles": titles}
    if ext == ".docx":
        from docx import Document
        doc = Document(io.BytesIO(blob))
        titles = []
        for p in doc.paragraphs:
            style = (p.style.name or "") if p.style is not None else ""
            t = (p.text or "").strip()
            if t and (style.lower().startswith("heading") or style.startswith("标题")):
                titles.append(t[:80])
        if not titles:
            titles = [(p.text or "").strip()[:80] for p in doc.paragraphs if (p.text or "").strip()][:12]
        return {"file": name, "kind": "doc", "pages": len(titles), "titles": titles}
    return None


def _decode(blob: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    return blob.decode("utf-8", "replace")


def _lines(text: str, prefix: str) -> list[dict]:
    out, n = [], 0
    for raw in text.replace("\r\n", "\n").split("\n"):
        t = re.sub(r"<[^>]+>", " ", raw)
        t = re.sub(r"\s+", " ", t).strip()
        if not t:
            continue
        n += 1
        out.append({"loc": f"{prefix} {n}", "text": t[:2000]})
    return out


def _csv(blob: bytes, delim: str) -> list[dict]:
    out, header = [], []
    for i, row in enumerate(csv.reader(io.StringIO(_decode(blob)), delimiter=delim), 1):
        cells = [str(c).strip() for c in row]
        if i == 1:
            header = cells
            text = " | ".join(c for c in cells if c)
        elif header:
            text = " | ".join(f"{h}: {c}" for h, c in zip(header, cells) if c)
        else:
            text = " | ".join(c for c in cells if c)
        if text:
            out.append({"loc": f"row {i}", "text": text[:2000]})
    return out


def _json(blob: bytes) -> list[dict]:
    try:
        got = json.loads(_decode(blob))
    except ValueError as e:
        raise ReadError(f"json: {e}") from None
    if isinstance(got, list):
        return [{"loc": f"item {i}", "text": json.dumps(x, ensure_ascii=False)[:2000]} for i, x in enumerate(got, 1)]
    if isinstance(got, dict):
        return [{"loc": k, "text": json.dumps(v, ensure_ascii=False)[:2000]} for k, v in got.items()]
    return [{"loc": "json", "text": str(got)[:2000]}]


def _pptx(blob: bytes) -> list[dict]:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(blob))
    out = []
    for i, slide in enumerate(prs.slides, 1):
        bits = []
        for sh in slide.shapes:
            if getattr(sh, "has_text_frame", False):
                t = (sh.text_frame.text or "").strip()
                if t:
                    bits.append(t)
            if getattr(sh, "has_table", False):
                for row in sh.table.rows:
                    bits.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
        text = "\n".join(bits).strip()
        if text:
            for j, line in enumerate(text.split("\n"), 1):
                if line.strip():
                    out.append({"loc": f"slide {i} p {j}", "text": line.strip()[:2000]})
    return out


def _docx(blob: bytes) -> list[dict]:
    from docx import Document
    doc = Document(io.BytesIO(blob))
    out, n = [], 0
    for p in doc.paragraphs:
        t = (p.text or "").strip()
        if t:
            n += 1
            out.append({"loc": f"p {n}", "text": t[:2000]})
    for ti, table in enumerate(doc.tables, 1):
        for ri, row in enumerate(table.rows, 1):
            text = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
            if text:
                out.append({"loc": f"table {ti} row {ri}", "text": text[:2000]})
    return out


def _xlsx(blob: bytes) -> list[dict]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True, read_only=True)
    out = []
    try:
        for ws in wb.worksheets:
            for i, row in enumerate(ws.iter_rows(values_only=True), 1):
                text = " | ".join(str(c).strip() for c in row if c not in (None, ""))
                if text:
                    out.append({"loc": f"{ws.title} row {i}", "text": text[:2000]})
    finally:
        wb.close()
    return out


def _pdf(blob: bytes) -> list[dict]:
    from .. import pdfread
    out = []
    with pdfread.open_pdf(blob) as doc:
        for i in range(len(doc)):
            text = pdfread.page_text(doc[i])
            for j, line in enumerate(text.split("\n"), 1):
                t = re.sub(r"\s+", " ", line).strip()
                if t:
                    out.append({"loc": f"page {i + 1} p {j}", "text": t[:2000]})
    return out
