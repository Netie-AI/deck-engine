"""How a PPTX composes its slides, read from the XML: layers in z-order, opacity, gradients,
pictures under text, scrims, watermarks, shadows, tints. Exact values, no guessing from pixels.

Numbers and structure only: no slide text is kept (the learn pipeline's privacy rule).

    python -m deck_engine.composition deck.pptx [more.pptx ...]   (prints the deck summary)
"""
from __future__ import annotations

import json
import statistics as stats
import sys
from collections import Counter
from pathlib import Path

from lxml import etree

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
W = 1920.0
BUCKETS = ((0, 10), (10, 30), (30, 60), (60, 90), (90, 100))


def _q(tag):
    pre, _, local = tag.partition(":")
    return "{%s}%s" % (NS[pre], local)


def _colour(el) -> dict | None:
    """The first colour element under el: {kind, val, alpha %, tint ops}."""
    if el is None:
        return None
    for c in el:
        tag = etree.QName(c).localname
        if tag in ("srgbClr", "schemeClr", "prstClr", "sysClr", "scrgbClr", "hslClr"):
            val = c.get("val") or c.get("lastClr") or ""
            out = {"ckind": tag, "val": val, "alpha": 100.0}
            for m in c:
                ml = etree.QName(m).localname
                if ml == "alpha":
                    out["alpha"] = int(m.get("val", "100000")) / 1000
                elif ml in ("lumMod", "lumOff", "tint", "shade", "satMod"):
                    out[ml] = int(m.get("val", "0")) / 1000
            return out
    return None


def _fill(sppr) -> dict:
    """Fill of a shape properties element: none, solid (colour, alpha), gradient (stops), picture."""
    if sppr is None:
        return {"kind": "inherit"}
    for c in sppr:
        tag = etree.QName(c).localname
        if tag == "noFill":
            return {"kind": "none"}
        if tag == "solidFill":
            return {"kind": "solid", **(_colour(c) or {})}
        if tag == "gradFill":
            stops = []
            for gs in c.iter(_q("a:gs")):
                col = _colour(gs) or {}
                stops.append({"pos": int(gs.get("pos", "0")) / 1000, "val": col.get("val"), "alpha": col.get("alpha", 100.0)})
            lin = c.find(_q("a:lin"))
            path = c.find(_q("a:path"))
            return {"kind": "gradient", "stops": stops,
                    "shape": "linear" if lin is not None else (path.get("path") if path is not None else "linear"),
                    "angle": round(int(lin.get("ang", "0")) / 60000) if lin is not None else None}
        if tag == "blipFill":
            amt = c.find(".//" + _q("a:alphaModFix"))
            return {"kind": "picture", "alpha": int(amt.get("amt", "100000")) / 1000 if amt is not None else 100.0}
        if tag == "pattFill":
            return {"kind": "pattern"}
        if tag == "grpFill":
            return {"kind": "group"}
    return {"kind": "inherit"}


def _line(sppr) -> dict | None:
    ln = sppr.find(_q("a:ln")) if sppr is not None else None
    if ln is None:
        return None
    if ln.find(_q("a:noFill")) is not None:
        return {"w": 0}
    sf = ln.find(_q("a:solidFill"))
    col = _colour(sf) if sf is not None else None
    dash = ln.find(_q("a:prstDash"))
    return {"w": round(int(ln.get("w", "9525")) / 12700, 2), "alpha": (col or {}).get("alpha", 100.0),
            "dash": dash.get("val") if dash is not None else None}


def _effects(sppr) -> list[str]:
    out = []
    if sppr is None:
        return out
    el = sppr.find(_q("a:effectLst"))
    if el is not None:
        for c in el:
            out.append(etree.QName(c).localname)
    return out


class _Xf:
    """Maps a group's child coordinates to slide pixels."""

    def __init__(self, k, ox=0.0, oy=0.0, sx=1.0, sy=1.0, cx=0.0, cy=0.0):
        self.k, self.ox, self.oy, self.sx, self.sy, self.cx, self.cy = k, ox, oy, sx, sy, cx, cy

    def box(self, x, y, w, h):
        return ((self.ox + (x - self.cx) * self.sx) * self.k, (self.oy + (y - self.cy) * self.sy) * self.k,
                w * self.sx * self.k, h * self.sy * self.k)

    def child(self, xfrm):
        off, ext = xfrm.find(_q("a:off")), xfrm.find(_q("a:ext"))
        choff, chext = xfrm.find(_q("a:chOff")), xfrm.find(_q("a:chExt"))
        if None in (off, ext, choff, chext):
            return self
        ex, ey = int(ext.get("cx")), int(ext.get("cy"))
        cx_, cy_ = int(chext.get("cx")) or 1, int(chext.get("cy")) or 1
        ox = self.ox + (int(off.get("x")) - self.cx) * self.sx
        oy = self.oy + (int(off.get("y")) - self.cy) * self.sy
        return _Xf(self.k, ox, oy, self.sx * ex / cx_, self.sy * ey / cy_, int(choff.get("x")), int(choff.get("y")))


def _xfrm_box(el, xf):
    x = el.find(".//" + _q("a:xfrm"))
    if x is None:
        return None
    off, ext = x.find(_q("a:off")), x.find(_q("a:ext"))
    if off is None or ext is None:
        return None
    return xf.box(int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy")))


def _text_sizes(el) -> list[tuple]:
    """(size pt, characters, text alpha %) for each run; sizes from rPr or the body's level-1 default."""
    out = []
    body = el.find(".//" + _q("p:txBody"))
    if body is None:
        return out
    default = None
    d = body.find(_q("a:lstStyle") + "/" + _q("a:lvl1pPr") + "/" + _q("a:defRPr"))
    if d is not None and d.get("sz"):
        default = int(d.get("sz")) / 100
    for r in body.iter(_q("a:r")):
        t = r.find(_q("a:t"))
        n = len((t.text or "").strip()) if t is not None else 0
        if not n:
            continue
        rpr = r.find(_q("a:rPr"))
        sz = int(rpr.get("sz")) / 100 if rpr is not None and rpr.get("sz") else default
        col = None
        if rpr is not None:
            sf = rpr.find(_q("a:solidFill"))
            col = _colour(sf) if sf is not None else None
        out.append((sz, n, (col or {}).get("alpha", 100.0)))
    return out


def _layers(tree, k) -> list[dict]:
    """Every drawn element in z-order (back to front), groups flattened, with box in px."""
    out = []

    def walk(parent, xf):
        for el in parent:
            tag = etree.QName(el).localname
            if tag == "grpSp":
                gx = el.find(_q("p:grpSpPr") + "/" + _q("a:xfrm"))
                walk(el, xf.child(gx) if gx is not None else xf)
                continue
            if tag not in ("sp", "pic", "graphicFrame", "cxnSp"):
                continue
            box = _xfrm_box(el, xf)
            if box is None:
                continue
            item = {"box": [round(v, 1) for v in box]}
            sppr = el.find(_q("p:spPr"))
            if tag == "pic":
                item["kind"] = "picture"
                bf = el.find(_q("p:blipFill"))
                amt = bf.find(".//" + _q("a:alphaModFix")) if bf is not None else None
                item["alpha"] = int(amt.get("amt", "100000")) / 1000 if amt is not None else 100.0
                blip = bf.find(_q("a:blip")) if bf is not None else None
                if blip is not None:
                    fx = [etree.QName(c).localname for c in blip]
                    item["image_fx"] = [x for x in fx if x not in ("extLst", "alphaModFix")]
                item["effects"] = _effects(sppr)
            elif tag == "graphicFrame":
                gd = el.find(".//" + _q("a:graphicData"))
                uri = gd.get("uri", "") if gd is not None else ""
                item["kind"] = "table" if uri.endswith("/table") else ("chart" if "chart" in uri else "frame")
            elif tag == "cxnSp":
                item["kind"] = "line"
                item["line"] = _line(sppr)
            else:
                geom = sppr.find(_q("a:prstGeom")) if sppr is not None else None
                item["geom"] = geom.get("prst") if geom is not None else ("custom" if sppr is not None and sppr.find(_q("a:custGeom")) is not None else None)
                item["fill"] = _fill(sppr)
                item["line"] = _line(sppr)
                item["effects"] = _effects(sppr)
                sizes = _text_sizes(el)
                chars = sum(n for _, n, _ in sizes)
                item["kind"] = "text" if chars and item["fill"]["kind"] in ("none", "inherit") else ("card" if chars else "shape")
                if chars:
                    item["chars"] = chars
                    sz = [s for s, _, _ in sizes if s]
                    if sz:
                        item["pt_max"], item["pt_min"] = max(sz), min(sz)
                    item["text_alpha"] = min(a for _, _, a in sizes)
                rot = el.find(".//" + _q("a:xfrm"))
                if rot is not None and rot.get("rot"):
                    item["rot"] = round(int(rot.get("rot")) / 60000)
            out.append(item)

    tree_root = tree.find(".//" + _q("p:cSld") + "/" + _q("p:spTree"))
    if tree_root is not None:
        walk(tree_root, _Xf(k))
    return out


def _bg(el) -> dict | None:
    bg = el.find(".//" + _q("p:cSld") + "/" + _q("p:bg"))
    if bg is None:
        return None
    pr = bg.find(_q("p:bgPr"))
    if pr is not None:
        return _fill(pr)
    return {"kind": "theme"}


def _area(b):
    return max(0.0, b[2]) * max(0.0, b[3])


def _inter(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def slide_facts(layers: list[dict], H: float, bg: dict | None, pt_px: float = 2.0) -> dict:
    """Composition facts for one slide from its layers."""
    page = W * H
    f = Counter()
    alphas = []
    for i, it in enumerate(layers):
        b, a = it["box"], _area(it["box"]) / page
        fill = it.get("fill") or {}
        if it["kind"] == "picture":
            f["pictures"] += 1
            if a > 0.8:
                f["full_bleed_picture"] += 1
            elif a > 0.25:
                f["large_picture"] += 1
            elif a < 0.01:
                f["icon_picture"] += 1
            if it.get("alpha", 100) < 99:
                f["translucent_picture"] += 1
                alphas.append(it["alpha"])
            # what sits on top of this picture
            for top in layers[i + 1:]:
                ov = _inter(b, top["box"]) / max(_area(top["box"]), 1)
                if ov < 0.6:
                    continue
                tf = top.get("fill") or {}
                if top["kind"] in ("shape", "card") and tf.get("kind") == "solid" and tf.get("alpha", 100) < 99 and _area(top["box"]) / page > 0.05:
                    f["scrim_over_picture"] += 1
                if top["kind"] in ("shape", "card") and tf.get("kind") == "gradient" and any(s["alpha"] < 99 for s in tf.get("stops", [])):
                    f["gradient_scrim_over_picture"] += 1
                if top["kind"] in ("text", "card"):
                    f["text_over_picture"] += 1
        if fill.get("kind") == "solid" and fill.get("alpha", 100) < 99:
            f["translucent_fill"] += 1
            alphas.append(fill["alpha"])
        if fill.get("kind") == "solid" and ("lumMod" in fill or "lumOff" in fill or "tint" in fill):
            f["tinted_theme_fill"] += 1
        if fill.get("kind") == "gradient":
            f["gradient_fill"] += 1
            if any(s["alpha"] < 99 for s in fill.get("stops", [])):
                f["gradient_to_transparent"] += 1
        eff = it.get("effects") or []
        for e in eff:
            f["fx_" + e] += 1
        if it["kind"] in ("text", "card") and it.get("pt_max", 0) * pt_px >= 120:
            f["huge_type"] += 1
            if it.get("text_alpha", 100) < 60:
                f["watermark_type"] += 1
        if it["kind"] in ("text", "card") and it.get("text_alpha", 100) < 99:
            f["translucent_text"] += 1
        if it.get("geom") == "roundRect":
            f["rounded"] += 1
        if (it.get("line") or {}).get("dash") not in (None, "solid"):
            f["dashed_line"] += 1
        if it["kind"] == "card":
            f["cards"] += 1
    # overlapping cards: a filled shape on a filled shape (layered panels)
    filled = [it for it in layers if it["kind"] in ("shape", "card") and (it.get("fill") or {}).get("kind") in ("solid", "gradient")
              and _area(it["box"]) / page > 0.01]
    for i, lo in enumerate(filled):
        for hi in filled[i + 1:]:
            if _inter(lo["box"], hi["box"]) > 0.5 * _area(hi["box"]) and _area(hi["box"]) < _area(lo["box"]):
                f["panel_on_panel"] += 1
    out = dict(f)
    out["layers"] = len(layers)
    out["alphas"] = [round(x) for x in alphas]
    out["bg"] = (bg or {}).get("kind")
    return out


def read(path) -> dict:
    """Per-slide layers and facts for a .pptx. Layout and master pictures count as the back layers."""
    from pptx import Presentation
    prs = Presentation(str(path))
    k = W / prs.slide_width
    H = prs.slide_height * k
    pt_px = W / (prs.slide_width / 12700)
    slides = []
    for s in prs.slides:
        lay = s.slide_layout
        back = _layers(lay.slide_master._element, k) + _layers(lay._element, k)
        back = [b for b in back if b["kind"] in ("picture", "shape")]       # placeholders carry no ink
        mine = _layers(s._element, k)
        bg = _bg(s._element) or _bg(lay._element) or _bg(lay.slide_master._element)
        facts = slide_facts(back + mine, H, bg, pt_px)
        facts["own_layers"] = len(mine)
        facts["hidden"] = s._element.get("show") == "0"
        slides.append({"facts": facts, "layers": mine})
    return {"file": Path(path).name, "slides": slides, "height_px": round(H)}


def summary(deck: dict) -> dict:
    """Deck-level shares and the opacity values in use."""
    sl = [s["facts"] for s in deck["slides"] if not s["facts"].get("hidden")]
    n = max(len(sl), 1)
    keys = sorted({k for f in sl for k, v in f.items() if isinstance(v, int) and k not in ("layers", "own_layers")})
    share = {k: round(sum(1 for f in sl if f.get(k)) / n * 100) for k in keys}
    alphas = [a for f in sl for a in f["alphas"]]
    hist = {f"{lo}-{hi}": sum(1 for a in alphas if lo <= a < hi or (hi == 100 and a == 100)) for lo, hi in BUCKETS}
    bgs = Counter(f["bg"] for f in sl)
    return {"slides": len(sl), "layers_median": stats.median([f["layers"] for f in sl]) if sl else 0,
            "share_of_slides_pct": share, "alpha_values": hist,
            "alpha_common": [a for a, _ in Counter(alphas).most_common(8)], "backgrounds": dict(bgs)}


if __name__ == "__main__":
    for p in sys.argv[1:]:
        d = read(p)
        print(json.dumps({"file": d["file"], **summary(d)}, ensure_ascii=False))
