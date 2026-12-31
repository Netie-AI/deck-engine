"""Files made from the list of what was done to a picture: PNG, JPG, WebP, a PDF page, a slide whose marks are PowerPoint's own shapes.

Nothing of the camera travels: no place, no time, no small copy of the original inside the file. The pictures are written from the pixels alone."""
from __future__ import annotations

import io
from collections import OrderedDict
from pathlib import Path

from PIL import Image

from . import image as I
from . import image_draw as D

MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "pdf": "application/pdf",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
DONE: OrderedDict[tuple, Image.Image] = OrderedDict()       # the last finished picture: trying another format or quality does not draw it again


def _drawn(path: Path, most: int) -> Image.Image:
    with D.LOCK:
        k = (str(path), path.stat().st_mtime_ns, most)
        if k not in DONE:
            DONE[k] = I.result(path, most)
            while len(DONE) > 1:
                DONE.popitem(last=False)
        return DONE[k]


def _white(im: Image.Image) -> Image.Image:
    if im.mode == "RGB":
        return im
    w = Image.new("RGB", im.size, (255, 255, 255))
    w.paste(im, (0, 0), im)
    return w


def coded(im: Image.Image, fmt: str, q: int = 90) -> bytes:
    b, q = io.BytesIO(), min(100, max(10, int(q)))
    if fmt == "png":
        im.save(b, "PNG", compress_level=6 if im.width * im.height < 6e6 else 3)
    elif fmt == "jpg":
        _white(im).save(b, "JPEG", quality=min(q, 97), subsampling=0 if q >= 85 else 2, optimize=im.width * im.height < 6e6)      # full colour at high quality: red letters stay sharp
    else:
        im.save(b, "WEBP", quality=q, method=4 if im.width * im.height < 6e6 else 2)
    return b.getvalue()


def make(path: Path, m: dict, fmt: str, q: int = 90, most: int = 0) -> tuple[bytes, str, str]:
    name = f"{Path(m['name']).stem[:80] or 'picture'}.{fmt}"
    if fmt == "pptx":
        return slide(path), name, MIME[fmt]
    im = _drawn(path, max(0, min(int(most), 20000)))
    return (page(im) if fmt == "pdf" else coded(im, fmt, q)), name, MIME[fmt]


def page(im: Image.Image) -> bytes:
    """One A4 page, upright or on its side as the picture is. A picture of the shape of A4 fills it, any other stands in the middle with an edge."""
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    a, b = 595.2756, 841.8898
    W, H = (b, a) if im.width > im.height else (a, b)
    edge = 0 if abs(im.width / im.height / (W / H) - 1) < .006 else 28.35
    k = min((W - 2 * edge) / im.width, (H - 2 * edge) / im.height)
    w, h = (W, H) if not edge else (im.width * k, im.height * k)
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(W, H), invariant=1)
    c.setTitle("")
    c.drawImage(ImageReader(io.BytesIO(coded(im, "jpg", 94))), (W - w) / 2, (H - h) / 2, w, h)
    c.showPage()
    c.save()
    return out.getvalue()


# ---------------------------------------------------------------- the slide

NATIVE = ("text", "box", "circle", "arrow", "line", "bracket", "num", "shine", "pic")
FACES = {"hei": "Microsoft YaHei", "song": "SimSun", "yahei": "Microsoft YaHei", "kai": "KaiTi", "fang": "FangSong", "arial": "Arial"}


def burnt(s: dict) -> set[str]:
    """Layers that have to become part of the picture: covers and light, and whatever lies under one of them. A name under a mosaic must not
    come back as a text box that somebody can pull out."""
    flat: list[tuple] = []
    ids = set()
    whole = lambda q: q["kind"] == "tone" and q["out"]
    for q in reversed(s["layers"]):
        b = D.bounds(q)
        if q["kind"] not in NATIVE or any(f is None or (b[0] < f[2] and b[2] > f[0] and b[1] < f[3] and b[3] > f[1]) for f in flat):
            ids.add(q["id"])
            flat.append(None if whole(q) else b)
    return ids


def slide(path: Path) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Pt
    s, d = I.read(path), path.parent
    flat = burnt(s)
    pics = I.pics(d)
    im = D.draw(s, I.base(d), pics, 4000, lambda q: q["id"] in flat)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    sh = sl.shapes
    x0, y0, w, h = s["crop"]
    k = min(12192000 / w, 6858000 / h)                                     # EMU for one pixel of the picture
    ox, oy = (12192000 - w * k) / 2, (6858000 - h * k) / 2
    X, Y, Z = (lambda v: Emu(round(ox + (v - x0) * k))), (lambda v: Emu(round(oy + (v - y0) * k))), (lambda v: Emu(max(1, round(v * k))))
    blob = coded(im, "png" if im.mode == "RGBA" or im.width * im.height < 2e6 else "jpg", 93)
    p = sh.add_picture(io.BytesIO(blob), Emu(round(ox)), Emu(round(oy)), Z(w), Z(h))
    p.name, p._element.nvPicPr.cNvPr.attrib["descr"] = "Picture", ""
    hexa = lambda c: RGBColor(*D.rgb(c))

    def clear(f, share):
        f._xPr.find(qn("a:solidFill"))[0].append(parse_xml(f'<a:alpha xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" val="{round(share * 100000)}"/>'))

    def bare(e):                                                            # no shadow and no style of the theme
        st = e._element.find(qn("p:style"))
        if st is not None:
            e._element.remove(st)

    def write(e, rows, size, font, bold, color, align):
        t = e.text_frame
        t.margin_left = t.margin_right = t.margin_top = t.margin_bottom = 0
        t.word_wrap, t.vertical_anchor = False, MSO_ANCHOR.MIDDLE
        for i, row in enumerate(rows):
            par = t.paragraphs[0] if i == 0 else t.add_paragraph()
            par.alignment = align
            r = par.add_run()
            r.text, r.font.size, r.font.bold, r.font.color.rgb = row, Pt(max(1, round(size * k / 12700 * 2) / 2)), bold, hexa(color)
            pr = r._r.get_or_add_rPr()
            for tag in ("latin", "ea", "cs"):
                pr.append(parse_xml(f'<a:{tag} xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" typeface="{FACES[font]}"/>'))
        return t

    for q in s["layers"]:
        if q["id"] in flat:
            continue
        kind = q["kind"]
        bx, by, bw, bh = D.box_of(q)
        if kind in ("arrow", "line"):
            e = sh.add_connector(MSO_CONNECTOR.STRAIGHT, X(q["x1"]), Y(q["y1"]), X(q["x2"]), Y(q["y2"]))
            e.line.color.rgb, e.line.width = hexa(q["color"]), Z(q["width"])
            if kind == "arrow":
                e.line._get_or_add_ln().append(parse_xml('<a:tailEnd xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" type="triangle" w="lg" len="lg"/>'))
        elif kind == "pic":
            b = io.BytesIO()
            t = pics(q["src"])
            t = t.resize((max(1, min(t.width, round(q["w"] * 2))), max(1, min(t.height, round(q["h"] * 2)))), Image.Resampling.LANCZOS) if t.width > q["w"] * 2 else t
            t.save(b, "PNG")
            e = sh.add_picture(io.BytesIO(b.getvalue()), X(bx), Y(by), Z(bw), Z(bh))
            if q["share"] < 1:
                e._element.blipFill.find(qn("a:blip")).append(parse_xml(f'<a:alphaModFix xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" amt="{round(q["share"] * 100000)}"/>'))
        elif kind == "text":
            e = sh.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if q["back"] else MSO_SHAPE.RECTANGLE, X(bx), Y(by), Z(bw), Z(bh))
            if q["back"]:
                e.adjustments[0] = min(.5, .18 * q["size"] / min(bw, bh))
                e.fill.solid()
                e.fill.fore_color.rgb = hexa(q["back"])
            else:
                e.fill.background()
            e.line.fill.background()
            t = write(e, D.lay(q)["rows"], q["size"], q["font"], q["bold"], q["color"], {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[q["align"]])
            t.margin_left = t.margin_right = Z(D.PAD_X * q["size"])
            for par in t.paragraphs:
                par.line_spacing = Pt(round(D.LINE * q["size"] * k / 12700, 2))
            if q["edge"]:                                                    # PowerPoint draws an outline over the letters and thins them: a tight glow stands round them
                for r in t._txBody.iter(qn("a:rPr")):
                    r.insert(1, parse_xml(f'<a:effectLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:glow rad="{round(.09 * q["size"] * k)}"><a:srgbClr val="{q["edge"][1:]}"/></a:glow></a:effectLst>'))
        else:
            shape = {"box": MSO_SHAPE.RECTANGLE, "shine": MSO_SHAPE.RECTANGLE, "circle": MSO_SHAPE.OVAL, "num": MSO_SHAPE.OVAL, "bracket": MSO_SHAPE.LEFT_BRACE}[kind]
            turn = 0
            if kind == "bracket" and q["side"] != "left":                   # one shape of PowerPoint, turned: its own box is then as wide as the bracket is high
                turn = {"right": 180, "top": 90, "bottom": -90}[q["side"]]
                if turn != 180:
                    bx, by, bw, bh = bx + (bw - bh) / 2, by + (bh - bw) / 2, bh, bw
            e = sh.add_shape(shape, X(bx), Y(by), Z(bw), Z(bh))
            e.rotation = turn
            if kind == "bracket":
                e.adjustments[0] = min(bw / 2, bh / 4) / min(bw, bh)
            if kind in ("box", "circle", "bracket"):
                e.line.color.rgb, e.line.width = hexa(q["color"]), Z(q["width"])
                if q.get("fill"):
                    e.fill.solid()
                    e.fill.fore_color.rgb = hexa(q["color"])
                    clear(e.fill, .22)
                else:
                    e.fill.background()
            else:
                e.fill.solid()
                e.fill.fore_color.rgb = hexa(q["color"])
                if kind == "shine":
                    clear(e.fill, .45)
                    e.line.fill.background()
                else:
                    e.line.color.rgb, e.line.width = RGBColor(255, 255, 255), Z(q["r"] * .1)
                    write(e, [str(q["n"])], q["r"] * (1.15 if q["n"] < 10 else .95 if q["n"] < 100 else .72), "hei", True, D.over(q["color"]), PP_ALIGN.CENTER)
        if q.get("rot"):
            e.rotation = (e.rotation + q["rot"]) % 360
        bare(e)
        e.name = I.NAMES[kind][0]
    b = io.BytesIO()
    prs.core_properties.author = prs.core_properties.last_modified_by = ""
    prs.core_properties.title = ""
    prs.save(b)
    return b.getvalue()

