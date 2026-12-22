"""Drawings of the engine inside somebody else's deck: every block is rendered once, in one browser session, and its native
shapes (text boxes, tables, charts with their workbook) are copied onto the page, scaled to the box and the type size there."""
from __future__ import annotations

import copy
import io

from lxml import etree
from pptx import Presentation

from .. import engine

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PX, PAD = 6350, 8                   # EMU of one pixel of the engine's 1920 page; the block stands this far from its corner
BODY = 21 / 2                       # points of the engine's body text on a 960 pt wide page


def _scale(el, k: float) -> None:
    """Type, lines, margins and table cells by k; places are set by the caller."""
    def mul(e, *names):
        for n in names:
            if e.get(n) and e.get(n).lstrip("-").isdigit():
                e.set(n, str(round(int(e.get(n)) * k)))
    for e in el.iter():
        t = etree.QName(e).localname if isinstance(e.tag, str) else ""
        if t in ("rPr", "endParaRPr", "defRPr"):
            if e.get("sz"):
                e.set("sz", str(max(100, round(int(e.get("sz")) * k / 50) * 50)))
        elif t in ("ln", "lnL", "lnR", "lnT", "lnB", "gridCol"):
            mul(e, "w")
        elif t == "tr":
            mul(e, "h")
        elif t == "bodyPr":
            mul(e, "lIns", "tIns", "rIns", "bIns")
        elif t == "tcPr":
            mul(e, "marL", "marR", "marT", "marB")
        elif t == "pPr":
            mul(e, "marL", "indent")
        elif t == "spcPts":
            mul(e, "val")
        elif t in ("outerShdw", "innerShdw"):
            mul(e, "blurRad", "dist")


def _chart(part, package, k: float):
    from pptx.opc.packuri import PackURI
    from pptx.parts.chart import ChartPart
    root = etree.fromstring(part.blob)
    c = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    for e in root.findall(c + "externalData"):
        root.remove(e)
    _scale(root, k)
    new = ChartPart.load(PackURI(str(package.next_partname("/ppt/charts/chart%d.xml"))), part.content_type, package, etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True))
    book = part.chart_workbook.xlsx_part
    if book is not None:
        new.chart_workbook.update_from_xlsx_blob(book.blob)
    return new


def put(todo: list[tuple], accent: str, lang: str = "zh") -> list[str]:
    """todo: (slide, (x, y, w, h) in points, block, size of the body text there in points). Returns what did not fit."""
    if not todo:
        return []
    sizes, off = [t[3] for t in todo], []
    for turn in range(3):                                       # what does not fit gets smaller type, twice at most
        slides, how = [], []
        for (_, (x, y, w, h), b, _), size in zip(todo, sizes):
            pt = max(size / BODY / 2, w / 1880, h / 1040)       # points of the page per pixel of the engine
            how.append(pt)
            slides.append({"layout": "canvas", "boxes": [{"id": "b", "x": PAD / 1920, "y": PAD / 1080, "w": w / pt / 1920, "h": h / pt / 1080, "block": b}]})
        spec = {"kind": "deck", "meta": {"lang": lang}, "style": {"pack": "huawei-review", "density": "dense", "variety": True, "bg_tone": "white", "seed": 4, "brand": {"accent": accent}}, "slides": slides}
        rep = engine.preview(spec, shots=[])["report"]
        bad = [s["i"] for s in rep.get("slides") or [] if any(i.get("severity") == "fail" and i.get("rule") in ("overflow", "offslide") for i in s.get("issues") or [])]
        if not bad or turn == 2:
            off = [todo[i][2].get("title") or todo[i][2]["type"] for i in bad]
            break
        sizes = [z * .82 if i in bad else z for i, z in enumerate(sizes)]
    src = Presentation(io.BytesIO(engine.render(spec, formats=("pptx",))["files"]["deck.pptx"]))
    for (sl, (x, y, _, _), b, _), page, pt in zip(todo, src.slides, how):
        k = pt * 2                                              # against the engine's own page, where a pixel is half a point
        ids = max([int(e.get("id")) for e in sl._element.iter(P + "cNvPr") if (e.get("id") or "").isdigit()] + [1])
        for el in list(page.shapes._spTree):
            if etree.QName(el).localname in ("nvGrpSpPr", "grpSpPr"):
                continue
            new = copy.deepcopy(el)
            xf = next((e for e in new.iter(A + "xfrm", P + "xfrm")), None)
            if xf is None:
                continue
            o, e = xf.find(A + "off"), xf.find(A + "ext")
            o.set("x", str(round((int(o.get("x")) - PAD * PX) * k + x * 12700)))
            o.set("y", str(round((int(o.get("y")) - PAD * PX) * k + y * 12700)))
            e.set("cx", str(round(int(e.get("cx")) * k)))
            e.set("cy", str(round(int(e.get("cy")) * k)))
            _scale(new, k)
            for e in new.iter():
                if e.tag == P + "cNvPr":
                    ids += 1
                    e.set("id", str(ids))
                    e.attrib.pop("descr", None)
                for a, v in list(e.attrib.items()):
                    if a.startswith(R) and v in page.part.rels:
                        rel = page.part.rels[v]
                        if rel.reltype.endswith("/chart"):
                            e.set(a, sl.part.relate_to(_chart(rel.target_part, sl.part.package, k), rel.reltype))
                        elif not rel.is_external:
                            if rel.reltype.endswith("/image"):
                                _, rid = sl.part.get_or_add_image_part(io.BytesIO(rel.target_part.blob))
                                e.set(a, rid)
                            else:
                                e.attrib.pop(a)
            sl.shapes._spTree.append(new)
    return off
