"""Files that are not tables: documents, notes and pictures ("bring everything").

Word, PDF, PowerPoint, HTML, text and Markdown files are read to plain text here. Pictures, and PDF
pages without a text layer (scans), are kept as images; Claude reads them in the understanding call
(the words on them, OCR, and what they show) and its transcript is stored next to the file, marked as
read by the model. Everything stays with the project in the studio's store, never in the repo.
Personal identifiers are masked before any of it goes to the model.

Figures in these files count as given by the user: the figure guard lets a slide repeat a figure that
appears in a file, and the deck call is told to name the file in the slide's source line.
"""
from __future__ import annotations

import base64
import io
import json
import re
import secrets
from html.parser import HTMLParser
from pathlib import Path

from . import privacy

MAX_BYTES = 40 * 1024 * 1024
MAX_CHARS = 2_000_000   # text kept per file (about 1,000 pages); the deck call searches it in passages
MAX_IMAGES = 12         # pictures kept per file (scanned pages, slides without text)
MODEL_IMAGES = 8        # pictures sent to the model per call, across all files
KINDS = {".docx": "word", ".pdf": "pdf", ".pptx": "slides", ".html": "web page", ".htm": "web page", ".txt": "text",
         ".md": "text", ".markdown": "text", ".png": "picture", ".jpg": "picture", ".jpeg": "picture", ".webp": "picture"}
ID = re.compile(r"^[0-9a-f]{10}$")


class NoteError(ValueError):
    pass


def kind_of(filename: str) -> str | None:
    return KINDS.get(Path(filename).suffix.lower())


def add(root: Path, filename: str, blob: bytes) -> dict:
    kind = kind_of(filename)
    if not kind:
        raise NoteError(f"{filename}: documents are Word, PDF, PowerPoint, HTML, text, Markdown or pictures")
    if len(blob) > MAX_BYTES:
        raise NoteError(f"{filename}: {len(blob) / 1e6:.0f} MB; the limit is {MAX_BYTES // 1_000_000} MB")
    nid = secrets.token_hex(5)
    d = root / nid
    (d / "img").mkdir(parents=True, exist_ok=True)
    try:
        if kind == "word":
            text, pages = _docx(blob), 0
        elif kind == "pdf":
            text, pages = _pdf(blob, d / "img")
        elif kind == "slides":
            text, pages = _pptx(blob), 0
        elif kind == "web page":
            text, pages = _html(blob.decode("utf-8", "replace")), 0
        elif kind == "text":
            text, pages = blob.decode("utf-8-sig", "replace"), 0
        else:
            text, pages = "", _picture(blob, d / "img" / "01.jpg")
    except NoteError:
        raise
    except Exception as e:  # a broken file should not take the project down
        raise NoteError(f"{filename}: could not read ({type(e).__name__})") from None
    text = _tidy(text)[:MAX_CHARS]
    (d / "text.txt").write_text(text, encoding="utf-8")
    images = len(list((d / "img").glob("*.jpg")))
    private = privacy.scan_text(text)
    meta = {"id": nid, "name": Path(filename).name[:120], "kind": kind, "chars": len(text), "pages": pages,
            "images": images, "private": private, "read": "", "note": ""}
    if images and not text.strip():
        meta["note"] = "a picture: Claude reads the words on it when it reads your request"
    elif images:
        meta["note"] = f"{images} page(s) without a text layer: Claude reads them as pictures"
    _save(d, meta)
    return meta


def _save(d: Path, meta: dict) -> None:
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _docx(blob: bytes) -> str:
    from docx import Document
    doc = Document(io.BytesIO(blob))
    out = []
    body = doc.element.body
    paras = {p._p: p for p in doc.paragraphs}
    tables = {t._tbl: t for t in doc.tables}
    for child in body.iterchildren():
        if child in paras:
            p = paras[child]
            t = p.text.strip()
            if not t:
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            m = re.search(r"heading\s*(\d)", style)
            out.append(("#" * int(m.group(1)) + " " + t) if m else ("# " + t if style == "title" else t))
        elif child in tables:
            for row in tables[child].rows:
                cells, last = [], None
                for c in row.cells:
                    v = c.text.strip().replace("\n", " ")
                    if v != last:   # merged cells repeat
                        cells.append(v)
                    last = v
                if any(cells):
                    out.append(" | ".join(cells))
            out.append("")
    return "\n".join(out)


def _pdf(blob: bytes, imgdir: Path) -> tuple[str, int]:
    import pymupdf as fitz
    doc = fitz.open(stream=blob, filetype="pdf")
    out, n_img = [], 0
    for i, page in enumerate(doc):
        t = (page.get_text("text") or "").strip()
        if len(t) >= 40:
            out.append(f"[page {i + 1}]\n{t}")
        elif n_img < MAX_IMAGES:   # a scanned page: keep it as a picture for the model to read
            w = page.rect.width or 1
            pix = page.get_pixmap(matrix=fitz.Matrix(1400 / w, 1400 / w), alpha=False)
            n_img += 1
            _picture(pix.tobytes("png"), imgdir / f"{n_img:02d}.jpg")
            out.append(f"[page {i + 1}: scanned, read as a picture]")
    return "\n\n".join(out), len(doc)


def _pptx(blob: bytes) -> str:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(blob))
    out = []
    for i, slide in enumerate(prs.slides, 1):
        lines = []
        for sh in _walk(slide.shapes):
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                t = sh.text_frame.text.strip()
                if t:
                    lines.append(t)
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    lines.append(" | ".join(c.text.strip().replace("\n", " ") for c in row.cells))
        notes = ""
        if slide.has_notes_slide:
            notes = (slide.notes_slide.notes_text_frame.text or "").strip()
        out.append(f"[slide {i}]\n" + "\n".join(lines) + (f"\n(notes) {notes}" if notes else ""))
    return "\n\n".join(out)


def _walk(shapes):
    for sh in shapes:
        yield sh
        if sh.shape_type == 6 and hasattr(sh, "shapes"):
            yield from _walk(sh.shapes)


class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" | ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def _html(html: str) -> str:
    p = _Text()
    p.feed(html)
    return re.sub(r"[ \t]{2,}", " ", "".join(p.out))


def _picture(blob: bytes, out: Path) -> int:
    from PIL import Image
    im = Image.open(io.BytesIO(blob))
    im = im.convert("RGB")
    if max(im.size) > 1600:
        k = 1600 / max(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    im.save(out, "JPEG", quality=85)
    return 1


# ---------------------------------------------------------------- reading back

def load(root: Path, nid: str) -> dict | None:
    if not ID.match(nid or ""):
        return None
    try:
        return json.loads((root / nid / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def text_of(root: Path, meta: dict) -> str:
    """The file's own text, plus what the model read off its pictures."""
    try:
        t = (root / meta["id"] / "text.txt").read_text(encoding="utf-8")
    except OSError:
        t = ""
    if meta.get("read"):
        t = (t + "\n\n" if t else "") + f"[read from the pictures by the model]\n{meta['read']}"
    return t


def images(root: Path, meta: dict) -> list[Path]:
    return sorted((root / meta["id"] / "img").glob("*.jpg"))[:MAX_IMAGES]


def set_read(root: Path, nid: str, text: str) -> None:
    meta = load(root, nid)
    if meta is None:
        return
    meta["read"] = _tidy(text or "")[:40_000]
    meta["private"] = _merge(meta.get("private") or [], privacy.scan_text(meta["read"]))
    _save(root / nid, meta)


def _merge(a: list[dict], b: list[dict]) -> list[dict]:
    seen = {(p["kind"], p["value"]) for p in a}
    return a + [p for p in b if (p["kind"], p["value"]) not in seen]


def private_of(metas: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in metas:
        out = _merge(out, m.get("private") or [])
    return out


def public(meta: dict) -> dict:
    """What the browser sees: no text, no personal values."""
    return {"id": meta["id"], "name": meta["name"], "kind": meta["kind"], "chars": meta.get("chars", 0),
            "pages": meta.get("pages", 0), "images": meta.get("images", 0), "note": meta.get("note", ""),
            "read": bool(meta.get("read")), "private": sorted({p["kind"] for p in meta.get("private") or []})}


def for_prompt(root: Path, metas: list[dict], cap_chars: int = 60_000) -> str:
    """Every file's text, masked, each cut to its share of the budget."""
    if not metas:
        return ""
    private = private_of(metas)
    texts = [(m, privacy.mask_text(text_of(root, m), private)) for m in metas]
    share = max(2000, cap_chars // max(len(texts), 1))
    parts = []
    for m, t in texts:
        cut = t[:share]
        more = f"\n... ({len(t) - share:,} more characters not shown)" if len(t) > share else ""
        parts.append(f"### File `{m['name']}` ({m['kind']})\n{cut or '(no text: pictures only)'}{more}")
    return "\n\n".join(parts)


def all_text(root: Path, metas: list[dict]) -> str:
    """Raw text of every file: the figures in it are free for the figure guard."""
    return "\n".join(text_of(root, m) for m in metas)


def image_blocks(root: Path, metas: list[dict], budget: int = MODEL_IMAGES) -> list[dict]:
    """Content blocks: each file's pictures, labelled, up to `budget` in all."""
    blocks: list[dict] = []
    left = budget
    for m in metas:
        for i, p in enumerate(images(root, m), 1):
            if left <= 0:
                return blocks
            blocks.append({"type": "text", "text": f"File `{m['name']}` (id {m['id']}), picture {i}:"})
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": base64.standard_b64encode(p.read_bytes()).decode()}})
            left -= 1
    return blocks
