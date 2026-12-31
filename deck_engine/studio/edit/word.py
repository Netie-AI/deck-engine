"""Documents (.docx) in the editor: what the shell needs, pictures of the file, and a wish said in words (docs/EDITORS.md, "Word").

word_flat.py the file and its paragraphs as strings, word_view.py what the page draws, word_steps.py the changes, word_ai.py the model."""
from __future__ import annotations

import io
from pathlib import Path

from fastapi import Body, HTTPException
from fastapi.responses import Response

from . import kind
from . import path as path_of
from . import word_flat as F
from . import word_steps, word_view

PICS = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp", "webp": "image/webp"}


def view(path: Path, q: dict) -> dict:
    """The whole document, or with ?part= the plain paragraphs of a header, a footer or the notes."""
    with F.Doc(path) as d:
        if q.get("part"):
            e = word_steps.Edit(d, {})
            e.enter(q["part"])
            note = [p.xpath("string(ancestor::w:footnote/@w:id|ancestor::w:endnote/@w:id)", namespaces=F.NS) for p in e.ps]
            return {"part": e.part, "ps": [{"i": i, "text": F.text_of(p), "note": n} for i, (p, n) in enumerate(zip(e.ps, note))]}
        return word_view.draw(d, "media/")


def routes(r, store, say) -> None:
    @r.get("/api/edit/{eid}/media/{name:path}")
    def media(eid: str, name: str):
        """A picture of the file. The address carries its checksum, so the browser may keep it."""
        def do():
            with F.Doc(path_of(store(), eid)[0]) as d:
                return d.read(name) if name in d.info and "/media/" in "/" + name else None
        blob, ext = say(do), name.rpartition(".")[2].lower()
        if blob is None:
            raise HTTPException(404, {"error": "没有这张图 | No such picture"})
        if ext in ("tif", "tiff", "bmp"):
            from PIL import Image
            b = io.BytesIO()
            Image.open(io.BytesIO(blob)).convert("RGBA").save(b, "PNG")
            blob, ext = b.getvalue(), "png"
        head = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}
        return Response(blob, media_type="image/svg+xml" if ext == "svg" else PICS.get(ext, "application/octet-stream"), headers=head)

    @r.post("/api/edit/{eid}/word/say")
    def wish(eid: str, x: dict = Body(...)):
        from . import word_ai
        return say(lambda: word_ai.say(path_of(store(), eid)[0], x))


kind("word", ("docx",), view, word_steps.apply)
