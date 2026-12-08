"""Any file to Markdown, reusing the studio readers.

Word, PowerPoint and HTML go through deck_engine/studio/notes.py, PDF through deck_engine/pdfread.py
(the engine's one PDF reader), CSV and Excel through deck_engine/studio/data.py. Markers in the text:
`[page N]`, `[slide N]`, `[sheet NAME]`. Pages, slides and pictures with no text layer come back as
images for the OCR tiers (ocr.py); this module never reads pixels itself.

Result: {"kind", "markdown", "pages", "images": [{"page", "png"}], "sheets": [...], "headings": [...],
"notes": [...]}. `page` on an image is the page or slide number (1 for a lone picture).
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from deck_engine.studio import data as D
from deck_engine.studio import notes

KINDS = {
    ".docx": "word", ".pdf": "pdf", ".pptx": "slides", ".xlsx": "excel", ".xlsm": "excel",
    ".csv": "table", ".tsv": "table", ".json": "table", ".html": "web page", ".htm": "web page",
    ".txt": "text", ".md": "text", ".markdown": "text",
    ".png": "picture", ".jpg": "picture", ".jpeg": "picture", ".webp": "picture", ".bmp": "picture",
    ".tif": "picture", ".tiff": "picture",
    ".mp3": "audio", ".m4a": "audio", ".wav": "audio", ".amr": "audio", ".aac": "audio", ".ogg": "audio",
}
NATIVE_MIN = 40          # characters on a PDF page below which it is a scan (same as notes.py)
SLIDE_MIN = 20           # characters on a slide below which its pictures are read
MAX_IMAGES = 40          # pages or pictures sent to OCR per file
MAX_ROWS_MD = 200        # table rows written to the Markdown per sheet
TRANSCRIPT = (".txt", ".srt", ".vtt")


class IntakeReadError(ValueError):
    pass


def kind_of(name: str) -> str:
    return KINDS.get(Path(name).suffix.lower(), "unknown")


def convert(name: str, blob: bytes, path: Path | None = None) -> dict:
    kind = kind_of(name)
    out = {"kind": kind, "markdown": "", "pages": 0, "images": [], "sheets": [], "headings": [], "notes": []}
    try:
        if kind == "word":
            _word(blob, out)
        elif kind == "pdf":
            _pdf(blob, out)
        elif kind == "slides":
            _slides(blob, out)
        elif kind in ("excel", "table"):
            _table(name, blob, out)
        elif kind == "web page":
            out["markdown"] = notes._html(blob.decode("utf-8", "replace"))
        elif kind == "text":
            out["markdown"] = blob.decode("utf-8-sig", "replace")
        elif kind == "picture":
            out["images"].append({"page": 1, "png": _png(blob)})
            out["pages"] = 1
        elif kind == "audio":
            _audio(path, out)
        else:
            out["notes"].append(f"{Path(name).suffix or 'no extension'}: not a type intake reads; filed by name only")
    except IntakeReadError:
        raise
    except Exception as e:      # a broken file is filed by name with the reason, not lost
        out["notes"].append(f"could not read the file ({type(e).__name__}); filed by name only")
    out["markdown"] = notes._tidy(out["markdown"])
    out["headings"] = headings(out["markdown"])
    return out


def headings(md: str) -> list[str]:
    """Markdown headings plus the first line under each page/slide marker and the first lines of the file."""
    out: list[str] = []
    lines = [ln.strip() for ln in md.splitlines()]
    first = [ln for ln in lines if ln and not ln.startswith(("[", "(OCR", "(no text"))][:3]
    for i, ln in enumerate(lines):
        if ln.startswith("#"):
            out.append(ln.lstrip("#").strip())
        elif re.match(r"^\[(page|slide) \d+\]$", ln):
            nxt = next((x for x in lines[i + 1:i + 4] if x and not x.startswith(("[", "(OCR", "(no text"))), None)
            if nxt:
                out.append(nxt)
    for ln in first:
        if ln not in out:
            out.append(ln)
    return [h[:120] for h in out if h][:60]


# ---------------------------------------------------------------- per type

def _word(blob: bytes, out: dict) -> None:
    out["markdown"] = notes._docx(blob)
    if len(out["markdown"].strip()) < NATIVE_MIN:     # a scan pasted into Word: read its pictures
        from docx import Document
        doc = Document(io.BytesIO(blob))
        for n, rel in enumerate((r for r in doc.part.rels.values() if "image" in r.reltype), 1):
            if n > MAX_IMAGES:
                break
            try:
                out["images"].append({"page": n, "png": _png(rel.target_part.blob)})
            except Exception:
                continue
        out["pages"] = len(out["images"])


def _pdf(blob: bytes, out: dict) -> None:
    from deck_engine import pdfread
    parts = []
    with pdfread.open_pdf(blob) as doc:
        out["pages"] = len(doc)
        for i, page in enumerate(doc, 1):
            t = pdfread.page_text(page).strip()
            if len(t) >= NATIVE_MIN or len(out["images"]) >= MAX_IMAGES:
                parts.append(f"[page {i}]\n{t}")
            else:
                out["images"].append({"page": i, "png": pdfread.render_png(page, width=1600)})
                parts.append(f"[page {i}]\n{t}" if t else f"[page {i}]")
    out["markdown"] = "\n\n".join(parts)


def _slides(blob: bytes, out: dict) -> None:
    out["markdown"] = notes._pptx(blob)
    from pptx import Presentation
    prs = Presentation(io.BytesIO(blob))
    out["pages"] = len(prs.slides)
    for i, slide in enumerate(prs.slides, 1):
        text = "".join(sh.text_frame.text for sh in notes._walk(slide.shapes)
                       if getattr(sh, "has_text_frame", False) and sh.has_text_frame)
        if len(text.strip()) >= SLIDE_MIN:
            continue
        for sh in notes._walk(slide.shapes):
            if sh.shape_type == 13 and len(out["images"]) < MAX_IMAGES:   # a picture
                try:
                    out["images"].append({"page": i, "png": _png(sh.image.blob)})
                except Exception:
                    continue


def _table(name: str, blob: bytes, out: dict) -> None:
    try:
        sets = D.parse(name, blob, set())
    except D.DataInputError as e:
        if Path(name).suffix.lower() in (".xlsx", ".xlsm"):
            _raw_xlsx(blob, out)
            out["notes"].append(f"read as raw cells: {e}")
            return
        raise IntakeReadError(str(e)) from None
    parts = []
    for ds in sets:
        sheet = ds.get("sheet") or Path(name).stem
        out["sheets"].append(sheet)
        parts.append(f"[sheet {sheet}]" + (f"\n# {ds['caption']}" if ds.get("caption") else ""))
        parts.append(_md_grid(ds["grid"]) if ds.get("grid") else _md_rows(ds))
    out["pages"] = len(sets)
    out["markdown"] = "\n\n".join(parts)
    if Path(name).suffix.lower() in (".xlsx", ".xlsm"):
        _all_sheet_names(blob, out)


def _all_sheet_names(blob: bytes, out: dict) -> None:
    """Sheets data.parse skipped (one row, a cover page) still name the file's kind."""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True)
        for n in wb.sheetnames:
            if n not in out["sheets"]:
                out["sheets"].append(n)
        wb.close()
    except Exception:
        pass


def _raw_xlsx(blob: bytes, out: dict) -> None:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        out["sheets"].append(ws.title)
        grid = D._grid([list(r) for _, r in zip(range(D.GRID_ROWS), ws.iter_rows(values_only=True))])
        parts.append(f"[sheet {ws.title}]\n" + _md_grid(grid))
    wb.close()
    out["pages"] = len(out["sheets"])
    out["markdown"] = "\n\n".join(parts)


def _cell(v) -> str:
    return "" if v is None else str(v).replace("|", "/").replace("\n", " ").strip()


def _md_rows(ds: dict) -> str:
    keys = [c["key"] for c in ds["columns"]]
    lines = ["| " + " | ".join(_cell(k) for k in keys) + " |", "|" + "---|" * len(keys)]
    for r in ds["rows"][:MAX_ROWS_MD]:
        lines.append("| " + " | ".join(_cell(r.get(k)) for k in keys) + " |")
    if len(ds["rows"]) > MAX_ROWS_MD:
        lines.append(f"({len(ds['rows']) - MAX_ROWS_MD} more rows not written)")
    return "\n".join(lines)


def _md_grid(grid: list[list]) -> str:
    return "\n".join(" | ".join(_cell(v) for v in row) for row in grid[:MAX_ROWS_MD] if any(v not in (None, "") for v in row))


def _audio(path: Path | None, out: dict) -> None:
    """No local speech model ships with the studio. A transcript next to the file (same name, .txt,
    .srt or .vtt) is read; otherwise the file is filed by name and says so."""
    if path is not None:
        for ext in TRANSCRIPT:
            t = path.with_suffix(ext)
            if t.is_file():
                raw = t.read_text(encoding="utf-8-sig", errors="replace")
                raw = re.sub(r"^\d+\s*$|^[\d:,.]+ --> [\d:,.]+.*$|^WEBVTT.*$", "", raw, flags=re.M)
                out["markdown"] = raw
                out["notes"].append(f"audio: transcript read from {t.name}")
                return
    out["notes"].append("audio: no local transcriber; put a transcript next to the file (same name, .txt) "
                        "or the file is filed by name only")


def _png(blob: bytes) -> bytes:
    from PIL import Image
    im = Image.open(io.BytesIO(blob)).convert("RGB")
    if max(im.size) > 2400:
        k = 2400 / max(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()
