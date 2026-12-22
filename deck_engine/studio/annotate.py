"""The marking page (/annotate/): a photo or a screenshot, boxes, circles, arrows and brackets on it, each with its exact name.
The drawing is the engine's own (deck_engine/marks.py), so the picture, the slide and the Word file carry the same marks."""
from __future__ import annotations

import base64
import io
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import engine, marks

TYPES = {"png": "image/png", "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


class Sheet(BaseModel):
    image: str = Field(max_length=34_000_000)
    marks: list = Field(max_length=marks.MOST)
    title: str = Field("", max_length=120)
    lang: str = "zh"


def smaller(uri: str, most: int = 2400) -> str:
    """The photo of a phone, turned the right way up and brought to a size a slide needs. A picture nobody can open is said so."""
    from PIL import Image, ImageOps
    if not re.match(r"data:image/[a-z.+-]+;base64,", uri[:60]):
        raise ValueError("not a picture")
    try:
        with Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((most, most))
            out, png = io.BytesIO(), im.mode in ("RGBA", "LA", "P")
            im.convert("RGBA" if png else "RGB").save(out, "PNG" if png else "JPEG", **({} if png else {"quality": 90}))
    except Exception:
        raise ValueError("this picture cannot be opened (JPG, PNG and WEBP work)") from None
    return f"data:image/{'png' if png else 'jpeg'};base64," + base64.b64encode(out.getvalue()).decode()


def make(x: Sheet, fmt: str) -> bytes:
    errs = marks.check(x.marks, "marks")
    if errs:
        raise ValueError("; ".join(errs[:4]))
    block = {"type": "image", "src": smaller(x.image), "licence": "own", "marks": x.marks}
    lang, title = "en" if x.lang == "en" else "zh", x.title.strip()
    if fmt == "png":
        from ..docs import picture_of
        out = io.BytesIO()
        picture_of(block, lang).save(out, "PNG")
        return out.getvalue()
    title = title or ("Marked picture" if lang == "en" else "标注图")
    if fmt == "docx":
        spec = {"kind": "doc", "meta": {"title": title, "lang": lang}, "style": {"pack": "memo-red"}, "body": [{**block, "caption": title}]}
    else:
        spec = {"kind": "deck", "meta": {"title": title, "lang": lang}, "style": {"pack": "huawei-review", "bg_tone": "white"}, "slides": [{"layout": "stack", "title": title, "blocks": [block]}]}
    return next(v for k, v in engine.render(spec, formats=(fmt,))["files"].items() if k.endswith("." + fmt))


def build(render, static) -> APIRouter:
    r = APIRouter()

    @r.get("/annotate")
    @r.get("/annotate/")
    def page():
        return Response((static / "annotate.html").read_text("utf-8"), media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    @r.post("/api/annotate/{fmt}")
    def run(fmt: str, x: Sheet):
        if fmt not in TYPES:
            raise HTTPException(404, {"error": f"no format '{fmt}'"})
        try:
            with render:
                blob = make(x, fmt)
        except (ValueError, engine.SpecError) as e:
            raise HTTPException(422, {"error": str(e)}) from None
        return Response(blob, media_type=TYPES[fmt], headers={"Content-Disposition": f'attachment; filename="marked.{fmt}"'})
    return r
