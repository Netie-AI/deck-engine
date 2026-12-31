"""Slides: open a .pptx, see it, change it (docs/EDITORS.md). A slide is drawn from its XML (slides_draw), a step changes the XML in
place (slides_steps, slides_more), a model's wish goes through the hands of same_hand and comes back as a step (slides_wish).

    view  {}                       size, slides, layouts, colours, fonts; with cur: that slide drawn too
          {s: "256,257"}           the drawn slides, with notes
          {find: words}            where they stand
          {chart: key, slide: id}  the numbers of a chart
    step  {do: place | text | fmt | look | ..., slide: id, ...}      every kind stands in slides_steps.STEPS"""
from __future__ import annotations

import io
import re
import shutil
import threading
from collections import Counter, OrderedDict
from pathlib import Path

from fastapi import Body
from fastapi.responses import FileResponse, Response

from . import EditError, kind, path, slides_chart, slides_draw as D, slides_more as M, slides_wish as W
from .slides_draw import order, size, stamp
from .slides_steps import Deck
from .slides_zip import TYPES, P, Pack, known

HTML: OrderedDict[str, str] = OrderedDict()                 # drawn slides; the key changes with everything they are drawn from
TRUE = threading.Lock()                                     # one Office at a time


def drawn(pack: Pack, part: str, main: str, page: int, key: str) -> str:
    k = f"{key}{page}"
    if k not in HTML:
        try:
            HTML[k] = D.slide(pack, part, main, page)
        except (ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError, IndexError) as e:      # one odd slide does not close the file
            HTML[k] = f'<div class="bg"></div><div class="lab" data-what="broken" data-why="{type(e).__name__}"></div>'
        while len(HTML) > 400:
            HTML.popitem(last=False)
    HTML.move_to_end(k)
    return HTML[k]


def fonts_of(pack: Pack, slides: list[dict]) -> list[str]:
    """The faces the file uses, the usual one first."""
    n: Counter = Counter()
    for s in slides[:80]:
        n.update(known(("fonts", pack.crc(s["part"])), lambda s=s: Counter(f.decode("utf-8", "replace") for f in re.findall(rb'typeface="([^"+]{1,60})"', pack.read(s["part"])))))
    return [k for k, _ in n.most_common(20) if k not in ("Arial Unicode MS", "Wingdings", "Symbol")][:14]


def hidden(pack: Pack, part: str) -> bool:
    return known(("hidden", pack.crc(part)), lambda: pack.xml(part).get("show") in ("0", "false"))


def view(f: Path, q: dict) -> dict:
    pack = Pack(f)
    main, slides = order(pack)
    if q.get("find"):
        return {"hits": M.find(Deck(pack), q)}
    if q.get("chart"):
        d = Deck(pack)
        return {"chart": slides_chart.data(pack.xml(M.chart_part(d, q.get("slide"), q["chart"])))}
    w, h = size(pack, main)
    first = int(pack.xml(main).get("firstSlideNum") or 1)
    base = f"{pack.crc(main):08x}"
    marks = {s["id"]: base + stamp(pack, s["part"]) for s in slides}
    if q.get("s"):
        want = q["s"].split(",")[:60]
        return {"slides": {str(s["id"]): {"h": marks[s["id"]], "html": drawn(pack, s["part"], main, n + first, marks[s["id"]]), "notes": M.notes_text(pack, s["part"])} for n, s in enumerate(slides) if str(s["id"]) in want}}
    if q.get("cur"):                                        # after a step: what changed, and the slide in front at once
        n = next((n for n, s in enumerate(slides) if str(s["id"]) == q["cur"]), 0)
    sheet = D.Sheet(pack, slides[0]["part"], main) if slides else None
    front = {"cur": {"id": slides[n]["id"], "html": drawn(pack, slides[n]["part"], main, n + first, marks[slides[n]["id"]]), "notes": M.notes_text(pack, slides[n]["part"])}} if q.get("cur") and slides else {}
    return {**front, "w": w, "h": h, "slides": [{"id": s["id"], "h": marks[s["id"]], "hidden": hidden(pack, s["part"])} for s in slides],
            "layouts": M.layouts(Deck(pack)), "colors": {k: "#" + sheet.theme.scheme(k) for k in ("bg1", "tx1", "bg2", "tx2", *(f"accent{i}" for i in range(1, 7)))} if sheet else {},
            "fonts": fonts_of(pack, slides), "theme": [sheet.theme.font("+mn-ea"), sheet.theme.font("+mn-lt")] if sheet else [], "office": W.can_see()}


def apply(f: Path, s: dict) -> tuple[bytes, str]:
    if s.get("do") == "take":
        return W.take(f, s)
    pack = Pack(f)
    used, d = pack.reach(), Deck(pack)
    for q in [s, *(s.get("steps") or [])] if isinstance(s.get("steps") or [], list) else [s]:
        if isinstance(q, dict) and q.get("do") == "paste":
            q["_clip"] = clip(f, q.get("from") or {})
    say = M.run(d, s)
    for q in [s, *(s.get("steps") or [])]:
        if isinstance(q, dict):
            q.pop("_clip", None)
    pack.sweep(used)
    return pack.save(), say


def clip(f: Path, c: dict) -> Deck:
    eid, token = str(c.get("eid")), str(c.get("token"))
    src = f.parent.parent / eid / f"clip-{token}.pptx"
    if not re.fullmatch(r"[0-9a-f]{12}", eid) or not re.fullmatch(r"[0-9a-f]{8,32}", token) or not src.is_file():
        raise EditError("复制的内容已经不在了，再复制一次 | What was copied is gone, copy it once more")
    return Deck(Pack(src))


kind("slides", ("pptx",), view, apply)


# ------------------------------------------------------------------ http

def as_png(name: str, blob: bytes) -> bytes | None:
    """An old Windows drawing (EMF, WMF) or a TIFF as a picture a browser can show."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(blob))
        im.load(**({"dpi": 192} if name.lower().endswith(("emf", "wmf")) else {}))
        im.convert("RGBA").save(o := io.BytesIO(), "PNG")
        return o.getvalue()
    except Exception:                                       # Pillow draws EMF on Windows only
        from ..cases import formats
        try:
            return formats.convert(name, blob, ".png")
        except Exception:
            return None


def one_slide(f: Path, sid: int) -> bytes:
    """The file with this slide alone, so Office draws one page and not eighty, and a model sees one. The slide itself is not touched."""
    pack = Pack(f)
    used, (main, slides) = pack.reach(), order(pack)
    pres = pack.xml(main, True)
    at = next((i for i, s in enumerate(slides) if s["id"] == sid), None)
    if at is None:
        raise EditError("这一页不在了 | This slide is no longer there")
    pres.set("firstSlideNum", str(int(pres.get("firstSlideNum") or 1) + at))
    for e in [e for e in pres.find(P + "sldIdLst") if e.get("id") != str(sid)] + [*pres.findall(P + "extLst"), *pres.findall(P + "custShowLst")]:
        e.getparent().remove(e)
    for s in slides:
        if s["id"] != sid:
            pack.unrelate(main, s["rid"])
    part = slides[at]["part"]
    if any(k == "slide" for k, _, _ in pack.rels(part).values()):      # links to other slides keep their number and lead nowhere
        for r in pack.xml(pack.rels_name(part), True):
            if (r.get("Type") or "").endswith("/slide"):
                r.set("TargetMode", "External")
        pack._rels.pop(part)
    pack.sweep(used)
    return pack.save()


def routes(r, store, say) -> None:
    @r.get("/api/edit/{eid}/slides/media")
    def media(eid: str, n: str, v: str = ""):
        def do():
            f, m = path(store(), eid)
            if m["kind"] != "slides":
                raise FileNotFoundError(eid)
            pack, ext = Pack(f), n.rsplit(".", 1)[-1].lower()
            if not n.startswith("ppt/") or not pack.has(n) or ext in ("xml", "rels", "vml", "bin"):
                raise FileNotFoundError(n)
            head = {"Cache-Control": "private, max-age=86400", "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'", "X-Content-Type-Options": "nosniff"}
            if ext in TYPES and ext != "xlsx":
                return Response(pack.read(n), media_type=TYPES[ext], headers=head)
            keep = f.parent / f"media-{pack.crc(n):08x}.png"
            if not keep.is_file():
                b = as_png(n.rsplit("/", 1)[-1], pack.read(n))
                if not b:
                    raise FileNotFoundError(n)
                keep.write_bytes(b)
            return FileResponse(keep, media_type="image/png", headers=head)
        return say(do)

    @r.get("/api/edit/{eid}/slides/true/{sid}")
    def true_picture(eid: str, sid: int):
        """The slide as PowerPoint (or LibreOffice) draws it. Seconds, so only when somebody asks."""
        def do():
            f, _ = path(store(), eid)
            pack = Pack(f)
            part = Deck(pack).slide(sid)["part"]
            keep = f.parent / f"true-{sid}-{stamp(pack, part)}.jpg"
            with TRUE:
                if not keep.is_file():
                    for old in f.parent.glob(f"true-{sid}-*.jpg"):
                        old.unlink(missing_ok=True)
                    if not W.picture(one_slide(f, sid), keep):
                        raise EditError("这台电脑没有能画出真实效果的 Office，看左边画的就可以 | No Office on this computer can draw the true picture; the drawn slide is what there is")
            return FileResponse(keep, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
        return say(do)

    @r.post("/api/edit/{eid}/slides/clip")
    def copied(eid: str, x: dict = Body(...)):
        """Remember the file as it is now under the number the page put on the clipboard."""
        def do():
            f, m = path(store(), eid)
            if m["kind"] != "slides" or not re.fullmatch(r"[0-9a-f]{8,32}", str(x.get("token"))):
                raise EditError("没有复制成 | Nothing was copied")
            shutil.copyfile(f, f.parent / f"clip-{x['token']}.pptx")
            for old in sorted(f.parent.glob("clip-*.pptx"), key=lambda q: q.stat().st_mtime)[:-4]:
                old.unlink(missing_ok=True)
            return {"ok": True}
        return say(do)

    @r.post("/api/edit/{eid}/slides/wish")
    def wish(eid: str, x: dict = Body(...)):
        return say(lambda: W.start(*path(store(), eid), x))

    @r.get("/api/edit/{eid}/slides/wish/{wid}")
    def wished(eid: str, wid: str):
        return say(lambda: W.state(path(store(), eid)[0], wid))

    @r.delete("/api/edit/{eid}/slides/wish/{wid}")
    def unwish(eid: str, wid: str):
        return say(lambda: W.stop(path(store(), eid)[0], wid))

