"""Changes of a .pptx by hand, two: pictures, new things, copies (also from another file), slides, notes, find and replace, charts, many at once."""
from __future__ import annotations

import base64
import binascii
import copy
import io
import re
from pathlib import Path

from lxml import etree

from . import EditError, slides_chart, slides_draw as D
from .slides_draw import PX, fill_el, keys, nv, place, real, spot, tree
from .slides_steps import (BULLETS, PPR, RPR, SPPR, STEPS, Deck, both, clean, dress, each_run, el, fit_frame, frag, frame_of, free_id, fresh, kids, loose, name_of, num, place_, ppr_of, put, regroup, rewrite, shift, solid, step, topmost,
                           write_place, xfrm)
from .slides_zip import REL, A, C, P, Pack, R, dump

CT = "application/vnd.openxmlformats-officedocument.presentationml."


# ------------------------------------------------------------------ pictures

def image(data) -> tuple[bytes, str, int, int]:
    """(bytes, extension, width, height) of a picture a person gives; an unusual kind becomes a PNG."""
    from PIL import Image
    try:
        raw = base64.b64decode(str(data or "").split(",", 1)[-1])
        im = Image.open(io.BytesIO(raw))
        kind, (w, h) = (im.format or "").lower(), im.size
        if w * h > 120_000_000:
            raise EditError("这张图片太大了 | This picture is too large")
        if kind not in ("png", "jpeg", "gif"):
            im.convert("RGBA").save(o := io.BytesIO(), "PNG")
            raw, kind = o.getvalue(), "png"
        return raw, kind, w, h
    except (binascii.Error, OSError, SyntaxError) as e:
        raise EditError("这张图片打不开 | This picture cannot be opened") from e


@step
def picture(d: Deck, s: dict) -> str:
    """data: another picture in the same place; crop: shares cut off at l, t, r, b (with the new place in items); alt: what the picture shows."""
    _, e, _ = d.get(s["slide"], s.get("k"))[0]
    part, bf = d.slide(s["slide"])["part"], e.find(P + "blipFill")
    if bf is None:
        raise EditError("这不是图片 | This is not a picture")
    if "alt" in s:
        nv(e).set("descr", clean(s["alt"])[:2000])
        return "写了图片说明 | Picture description"
    for c in bf.findall(A + "srcRect"):
        bf.remove(c)
    blip = bf.find(A + "blip")
    if s.get("data"):
        raw, ext, w, h = image(s["data"])
        for x in blip.findall(A + "extLst"):                # the sharper copy of the old picture
            blip.remove(x)
        blip.set(R + "embed", d.p.relate(part, "image", d.p.picture(raw, ext)))
        x = place(spot(e, d.sheet(s["slide"])))
        if x[2] and x[3]:                                   # it fills the place without being pulled out of shape
            k = (x[2] / x[3]) / (w / h)
            a = round((1 - min(k, 1 / k)) / 2 * 100000)
            if a > 200:
                blip.addnext(el("srcRect", **dict.fromkeys(("t", "b") if k > 1 else ("l", "r"), a)))
        loose(d, part)
        return "换了图片 | Picture replaced"
    v = {k: round(num((s.get("crop") or {}).get(k, 0), -1, .98) * 100000) for k in "ltrb"}
    if v["l"] + v["r"] > 98000 or v["t"] + v["b"] > 98000:
        raise EditError("裁得太多，图片没有了 | Nothing of the picture would be left")
    if any(v.values()):
        blip.addnext(el("srcRect", **{k: q for k, q in v.items() if q}))
    if s.get("items"):
        place_(d, {"slide": s["slide"], "items": s["items"]})
    return "裁剪了图片 | Picture cropped"


# ------------------------------------------------------------------ new things

def xml(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


STYLE = ('<p:style><a:lnRef idx="{0}"><a:schemeClr val="accent1"/></a:lnRef><a:fillRef idx="{1}"><a:schemeClr val="accent1"/></a:fillRef><a:effectRef idx="0"><a:schemeClr val="accent1"/></a:effectRef>'
         '<a:fontRef idx="minor"><a:schemeClr val="{2}"/></a:fontRef></p:style>')
TABLE = "http://schemas.openxmlformats.org/drawingml/2006/table"


def new_table(d: Deck, s: dict, n: int, X: int, Y: int, W: int):
    grid = [[clean(v) for v in r] for r in s.get("grid") or [] if isinstance(r, list) and r][:300]
    nr, nc = len(grid) or int(num(s.get("rows", 3), 1, 100)), min(60, max(map(len, grid), default=0)) or int(num(s.get("cols", 3), 1, 40))
    W = W if s.get("w") else round(min(d.w * .86, nc * 150) * PX)
    rh = round((num(s["h"]) / nr if s.get("h") else max(28, min(40, d.h * .7 / nr))) * PX)
    if s.get("x") is None:
        X, Y = round(d.w * PX / 2 - W / 2), round(max(d.h * PX * .16, d.h * PX / 2 - rh * nr / 2))
    z = "" if nr <= 12 else ' sz="1200"' if nr <= 18 else ' sz="1000"'

    def one(i, j):
        t = xml(grid[i][j]) if grid and j < len(grid[i]) else ""
        return f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p>{f"<a:r><a:rPr lang=%zh-CN%{z}/><a:t>{t}</a:t></a:r>".replace("%", chr(34)) if t else f"<a:endParaRPr lang=%zh-CN%{z}/>".replace("%", chr(34))}</a:p></a:txBody><a:tcPr anchor="ctr"/></a:tc>'
    e = frag(f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{n}" name="Table {n}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
             f'<p:xfrm><a:off x="{X}" y="{Y}"/><a:ext cx="{W}" cy="{rh * nr}"/></p:xfrm><a:graphic><a:graphicData uri="{TABLE}"><a:tbl><a:tblPr firstRow="1" bandRow="1"><a:tableStyleId>{{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}}</a:tableStyleId></a:tblPr>'
             f'<a:tblGrid>{f"<a:gridCol w={chr(34)}{W // nc}{chr(34)}/>" * nc}</a:tblGrid>{"".join(f"<a:tr h={chr(34)}{rh}{chr(34)}>" + "".join(one(i, j) for j in range(nc)) + "</a:tr>" for i in range(nr))}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')
    fit_frame(e)
    return e


@step
def insert(d: Deck, s: dict) -> str:
    """what: text, shape (geom), line (arrow), picture (data), table (rows, cols, grid); x, y, w, h on the slide."""
    root, part, what = d.tree(s["slide"]), d.slide(s["slide"])["part"], s.get("what")
    get = lambda k, v: round(num(s[k] if s.get(k) is not None else v, -20000 if k in "xy" else 0, 20000) * PX)      # noqa: E731
    X, Y, W, H, n = get("x", d.w * .3), get("y", d.h * .3), get("w", d.w * .3), get("h", 48), free_id(root)
    xf = lambda a="": f'<a:xfrm{a}><a:off x="{X}" y="{Y}"/><a:ext cx="{W}" cy="{H}"/></a:xfrm>'      # noqa: E731
    if what == "text":
        lines = "".join(f'<a:p><a:r><a:rPr lang="zh-CN" altLang="en-US"/><a:t>{xml(t)}</a:t></a:r></a:p>' if t else '<a:p><a:endParaRPr lang="zh-CN"/></a:p>' for t in clean(s.get("text")).split("\n")[:400])
        e = frag(f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="TextBox {n}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>{xf()}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
                 f'<p:txBody><a:bodyPr wrap="square" rtlCol="0"><a:spAutoFit/></a:bodyPr><a:lstStyle/>{lines}</p:txBody></p:sp>')
        for r in [r for p in e.iter(A + "p") for r in each_run(p)] if s.get("run") else []:
            dress(r, s["run"])
        say = "加了文本框 | Text box added"
    elif what == "shape":
        g = s["geom"] if re.fullmatch(r"\w{2,40}", s.get("geom") or "") else "rect"
        e = frag(f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="Shape {n}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{xf()}<a:prstGeom prst="{g}"><a:avLst/></a:prstGeom></p:spPr>{STYLE.format(2, 1, "lt1")}'
                 f'<p:txBody><a:bodyPr rtlCol="0" anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="ctr"/><a:endParaRPr lang="zh-CN" altLang="en-US"/></a:p></p:txBody></p:sp>')
        say = "加了图形 | Shape added"
    elif what == "line":
        flip = "".join(f' {k}="1"' for k, v in (("flipH", s.get("fh")), ("flipV", s.get("fv"))) if v)
        tail = '<a:tailEnd type="triangle"/>' if s.get("arrow") else ""
        e = frag(f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{n}" name="Line {n}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr><p:spPr>{xf(flip)}<a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom><a:ln w="19050">{tail}</a:ln></p:spPr>{STYLE.format(1, 0, "tx1")}</p:cxnSp>')
        say = "加了线条 | Line added"
    elif what == "picture":
        raw, ext, w, h = image(s.get("data"))
        if s.get("w") is None:                              # as large as it is, at most two thirds of the slide
            k = min(1, d.w * .66 / w, d.h * .66 / h)
            W, H = round(w * k * PX), round(h * k * PX)
            if s.get("x") is None:
                X, Y = round(d.w * PX / 2 - W / 2), round(d.h * PX / 2 - H / 2)
        rid = d.p.relate(part, "image", d.p.picture(raw, ext))
        e = frag(f'<p:pic><p:nvPicPr><p:cNvPr id="{n}" name="Picture {n}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                 f'<p:spPr>{xf()}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
        say = "加了图片 | Picture added"
    elif what == "table":
        e, say = new_table(d, s, n, X, Y, W), "加了表格 | Table added"
    else:
        raise EditError("要加什么？ | What should be added?")
    lay(root, [e])
    return say


def lay(root, els: list) -> None:
    """On top of what is there."""
    end = root.find(P + "extLst")
    for e in els:
        if end is not None:
            end.addprevious(e)
        else:
            root.append(e)


# ------------------------------------------------------------------ copies

def full(pack: Pack, part: str, rid: str) -> str:
    """The whole type of a relation (the drawing of a SmartArt has one that is not in the usual family)."""
    return next(r.get("Type") for r in pack.xml(pack.rels_name(part)) if r.get("Id") == rid)


def bring(src: Pack, name: str, to: Pack) -> str:
    """A part and what it needs, into another file (or once more into the same one). A picture that is there already is used again."""
    ext, kind = name.rsplit(".", 1)[-1].lower(), src.kind(name) or "application/octet-stream"
    if ext in ("png", "jpg", "jpeg", "gif", "bmp"):
        return to.picture(src.read(name), ext)
    m = re.match(r"(.*?)\d*\.(\w+)$", name)
    new = to.add(f"{m[1]}{{n}}.{m[2]}", src.read(name), kind)
    if src.has(rn := src.rels_name(name)):
        root = copy.deepcopy(src.xml(rn))
        for r in root:
            t = src.rels(name).get(r.get("Id"))
            if t and not t[2] and src.has(t[1]):
                r.set("Target", "/" + bring(src, t[1], to))
        to.write(to.rels_name(new), dump(root))
    return new


def carry(src: Pack, part: str, to: Pack, target: str, e) -> None:
    """The relations of a copied shape, made again on the slide it goes to. A chart gets numbers of its own."""
    done: dict[str, str | None] = {}

    def make(v: str) -> str | None:
        got = src.rels(part).get(v)
        if not got or not got[2] and not src.has(got[1]):
            return None
        kind, t, ext = got
        if ext:
            return to.relate(target, full(src, part, v), t, True)
        if kind == "slide":
            return to.relate(target, "slide", t) if src is to else None
        return to.relate(target, full(src, part, v), t if src is to and kind != "chart" else bring(src, t, to))
    for x in [x for x in e.iter() if isinstance(x.tag, str)]:
        for a in [a for a in x.attrib if a.startswith(R) and x.get(a)]:
            v = x.get(a)
            if v not in done:
                done[v] = make(v)
            if done[v]:
                x.set(a, done[v])
            elif x.tag in (A + "hlinkClick", A + "hlinkMouseOver"):
                x.getparent().remove(x)
                break
            else:
                x.set(a, "")


def bake(e, sheet: D.Sheet) -> None:
    """What a placeholder took from its layout is written on it, so it looks the same where there is no such layout."""
    for sp in [x for x in e.iter(P + "sp") if x.find(f"{P}nvSpPr/{P}nvPr/{P}ph") is not None]:
        xfrm(sp, sheet)
        ups, body = sheet.above(sp), sp.find(P + "txBody")
        if body is not None:
            t = D.Text(sheet, [sheet.default, sheet.style_of(sp)], [*[q.find(f"{P}txBody/{A}lstStyle") for q in reversed(ups)], body.find(A + "lstStyle")], sp.find(P + "style"))
            for p in body.findall(A + "p"):
                got, pp = t.para(p), ppr_of(p)
                if not pp.get("algn"):
                    pp.set("algn", got.get("algn", "l"))
                for k in ("marL", "indent"):
                    if pp.get(k) is None and got.get(k):
                        pp.set(k, str(round(got[k] * PX)))
                if isinstance(got.get("bu"), str) and not any(pp.find(A + q) is not None for q in BULLETS):
                    put(pp, el("buChar", char=got["bu"]), PPR)
                for r in each_run(p):
                    if not r.get("sz"):
                        r.set("sz", str(got["r"]["sz"]))
                    if got["r"].get("b") and r.get("b") is None:
                        r.set("b", "1")
                    if fill_el(r) is None:
                        put(r, solid("#{:02X}{:02X}{:02X}".format(*got["r"]["c"][:3])), RPR)
            bp = body.find(A + "bodyPr")
            for q in [q.find(f"{P}txBody/{A}bodyPr") for q in ups]:
                for k, v in q.attrib.items() if q is not None else ():
                    if bp.get(k) is None:
                        bp.set(k, v)
        ph = sp.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
        ph.getparent().remove(ph)


@step
def twin(d: Deck, s: dict) -> str:
    """The same shapes once more, a little to the side."""
    got, root, part = topmost(d.get(s["slide"], s.get("ks"))), d.tree(s["slide"]), d.slide(s["slide"])["part"]
    out, sheet, last = [], d.sheet(s["slide"]), {}
    for _, e, top in got:
        xfrm(e, sheet)
        c = copy.deepcopy(top)
        carry(d.p, part, d.p, part, c)
        shift(real(c), num(s.get("dx", 16)), num(s.get("dy", 16)))
        g = top.getparent()
        last.get(id(g), [q for q in got if q[2].getparent() is g][-1][2]).addnext(c)
        last[id(g)] = c
        out.append(c)
    fresh(root, out)
    for c in out:
        regroup(c.getparent())
    return both("复制了 %", "Duplicated %", got)


@step
def paste(d: Deck, s: dict) -> str:
    """What was copied, of this file or another one of the editor: shapes onto a slide, or whole slides behind `after`. from: {slide, ks} or
    {slides}; _clip: the file as it was when it was copied (the server puts it there)."""
    src, clip = s["_clip"], s["from"]
    if clip.get("slides"):
        return paste_slides(d, s, src, clip["slides"])
    root, part, a = d.tree(s["slide"]), d.slide(s["slide"])["part"], src.slide(clip.get("slide"))["part"]
    found, sheet, out = topmost(src.get(clip["slide"], clip.get("ks"))), src.sheet(clip["slide"]), []
    for _, e, top in found:
        xfrm(e, sheet)
        kx, ky, ox, oy = frame_of(top, src.tree(clip["slide"]))
        c = copy.deepcopy(top)
        x = real(c)
        X, Y, W, H, *_ = place(spot(x))
        if top.getparent().tag == P + "grpSp":              # out of its group, as large as it was there
            write_place(spot(x), (X - ox) * kx, (Y - oy) * ky, W * kx, H * ky)
        bake(c, sheet)
        carry(src.p, a, d.p, part, c)
        shift(x, num(s.get("dx", 0)), num(s.get("dy", 0)))
        out.append(c)
    lay(root, out)
    fresh(root, out)
    return both("贴上了 %", "Pasted %", found)


def paste_slides(d: Deck, s: dict, src: Deck, ids: list) -> str:
    at = d.no(s.get("after") or d.slides[-1]["id"])
    names = {q["name"]: q["part"] for q in reversed(layouts(d))}
    for n, i in enumerate(ids[:200]):
        a = src.slide(i)["part"]
        lay_ = src.p.to(a, "slideLayout")
        name = src.p.xml(lay_).find(P + "cSld").get("name") if lay_ else ""
        root = copy.deepcopy(src.p.xml(a))
        if name not in names:                               # no such layout here: what came from it is written on the slide
            bake(root, src.sheet(i))
        part = add_slide(d, dump(root), names.get(name) or layouts(d)[0]["part"], at + n)
        carry(src.p, a, d.p, part, d.p.xml(part, True))
    return f"贴上了 {len(ids)} 页 | {len(ids)} slides pasted"


# ------------------------------------------------------------------ slides

def layouts(d: Deck) -> list[dict]:
    out = []
    for e in d.p.xml(d.main).iterfind(f"{P}sldMasterIdLst/{P}sldMasterId"):
        m = d.p.rels(d.main).get(e.get(R + "id"))
        for q in d.p.xml(m[1]).iterfind(f"{P}sldLayoutIdLst/{P}sldLayoutId") if m and d.p.has(m[1]) else []:
            t = d.p.rels(m[1]).get(q.get(R + "id"))
            if t and d.p.has(t[1]):
                out.append({"part": t[1], "name": d.p.xml(t[1]).find(P + "cSld").get("name") or ""})
    return out


def sections(d: Deck) -> list:
    """The slide lists of the sections (they are kept in an extension of the presentation)."""
    return [e for e in d.p.xml(d.main).iter() if name_of(e) == "sldIdLst" and e.tag != P + "sldIdLst"]


def add_slide(d: Deck, blob: bytes, layout: str | None, at: int) -> str:
    """A slide part, its place in the deck (at: 0 is the first) and in the section of the slide before it."""
    pres = d.p.xml(d.main, True)
    part = d.p.add("ppt/slides/slide{n}.xml", blob, CT + "slide+xml")
    if layout:
        d.p.relate(part, "slideLayout", layout)
    rid, lst = d.p.relate(d.main, "slide", part), pres.find(P + "sldIdLst")
    if lst is None:
        lst = etree.Element(P + "sldIdLst")
        next(q for t in ("handoutMasterIdLst", "notesMasterIdLst", "sldMasterIdLst") if (q := pres.find(P + t)) is not None).addnext(lst)
    e = etree.Element(P + "sldId", id=str(max([255, *(int(q.get("id")) for q in lst)]) + 1))
    e.set(R + "id", rid)
    lst.insert(at, e)
    secs = sections(d)
    near = lst[at - 1].get("id") if at else lst[1].get("id") if len(lst) > 1 else None
    for sec in secs:
        ref = next((x for x in sec if x.get("id") == near), None)
        if ref is not None:
            new = etree.Element(ref.tag, id=e.get("id"))
            if at:
                ref.addnext(new)
            else:
                ref.addprevious(new)
    d.slides = D.order(d.p)[1]
    return part


BLANK = ('<p:sld><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def from_layout(d: Deck, layout: str) -> bytes:
    """An empty slide with the places its layout has."""
    root = frag(BLANK)
    t = root.find(f"{P}cSld/{P}spTree")
    for e in tree(d.p, layout).iter(P + "sp"):
        ph = e.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
        if ph is None or ph.get("type") in ("dt", "ftr", "sldNum", "hdr"):
            continue
        n = free_id(root)
        q = frag(f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="Placeholder {n}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>')
        nv(q).set("name", nv(e).get("name") or f"Placeholder {n}")
        q.find(f"{P}nvSpPr/{P}nvPr").append(etree.Element(P + "ph", dict(ph.attrib)))
        t.append(q)
    return dump(root)


def copy_slide(d: Deck, i, at: int) -> None:
    """The slide once more, with charts and notes of its own."""
    src, new = d.slide(i)["part"], None
    new = add_slide(d, d.p.read(src), None, at)
    root = etree.Element(REL + "Relationships", nsmap={None: REL[1:-1]})
    for rid, (kind, t, ext) in d.p.rels(src).items():
        if kind in ("comments", "threadedComment") or not ext and not d.p.has(t):
            continue
        whole = full(d.p, src, rid)
        if kind == "chart":
            t = bring(d.p, t, d.p)
        elif kind == "notesSlide":
            note = d.p.add("ppt/notesSlides/notesSlide{n}.xml", d.p.read(t), CT + "notesSlide+xml")
            for k, q, x in d.p.rels(t).values():
                d.p.relate(note, k, new if k == "slide" else q, x)
            t = note
        x = etree.SubElement(root, REL + "Relationship", Id=rid, Type=whole, Target=t if ext else "/" + t)
        if ext:
            x.set("TargetMode", "External")
    d.p.write(d.p.rels_name(new), dump(root))
    d.p._rels.pop(new, None)


def drop_slide(d: Deck, q: dict) -> None:
    """The slide, its place in sections and shows, and links on other slides that led to it."""
    pres, i = d.p.xml(d.main, True), str(q["id"])
    for x in [x for x in pres.iter() if name_of(x) == "sldId" and x.get("id") == i] + [x for x in pres.iter(P + "sld") if x.get(R + "id") == q["rid"]]:
        x.getparent().remove(x)
    d.p.unrelate(d.main, q["rid"])
    for o in [o for o in d.slides if o is not q]:
        for rid in [r for r, (kind, t, ext) in d.p.rels(o["part"]).items() if kind == "slide" and not ext and t == q["part"]]:
            for x in [x for x in d.p.xml(o["part"], True).iter(A + "hlinkClick", A + "hlinkMouseOver") if x.get(R + "id") == rid]:
                x.getparent().remove(x)
            d.p.unrelate(o["part"], rid)


def move_slides(d: Deck, ids: list, to: int) -> None:
    lst, want = d.p.xml(d.main, True).find(P + "sldIdLst"), {str(i) for i in ids}
    mine, rest = [e for e in lst if e.get("id") in want], [e for e in lst if e.get("id") not in want]
    to = min(to, len(rest))
    near, after = (rest[to - 1].get("id"), True) if to else (rest[0].get("id") if rest else None, False)
    for j, e in enumerate(mine):
        lst.remove(e)
        lst.insert(to + j, e)
    all_ = {x.get("id"): x for sec in sections(d) for x in sec}      # a slide belongs to the section it now stands in
    at = all_.get(near)
    for x in [all_[e.get("id")] for e in (mine if after else reversed(mine)) if e.get("id") in all_] if at is not None else []:
        if after:
            at.addnext(x)
        else:
            at.addprevious(x)
        at = x


@step
def slides_(d: Deck, s: dict) -> str:
    """op: add (layout, after), twin, delete, hide, show, move (ids, to: place among the others, 0 is the first)."""
    op, ids = s.get("op"), sorted({d.slide(i)["id"] for i in s.get("ids") or []}, key=d.no)
    if op == "add":
        after = s.get("after")
        all_ = layouts(d)
        if not all_:
            raise EditError("这个文件没有版式，加不了页；可以复制一页 | This file has no layouts: duplicate a slide instead")
        lay_ = next((q["part"] for q in all_ if q["part"] == s.get("layout")), None) or (d.p.to(d.slide(after)["part"], "slideLayout") if after else None) or all_[0]["part"]
        add_slide(d, from_layout(d, lay_), lay_, d.no(after) if after else 0)
        return "加了一页 | Slide added"
    if not ids:
        raise EditError("先选一页 | Select a slide first")
    if op == "twin":
        at = d.no(ids[-1])
        for k, i in enumerate(ids):
            copy_slide(d, i, at + k)
        return "复制了一页 | Slide duplicated" if len(ids) == 1 else f"复制了 {len(ids)} 页 | {len(ids)} slides duplicated"
    if op == "delete":
        if len(ids) >= len(d.slides):
            raise EditError("至少要留一页 | One slide has to stay")
        nos = [str(d.no(i)) for i in ids]
        for q in [d.slide(i) for i in ids]:
            drop_slide(d, q)
            d.slides.remove(q)
        return f"删掉了第 {'、'.join(nos[:6])} 页 | Slide {', '.join(nos[:6])} deleted"
    if op in ("hide", "show"):
        for i in ids:
            r = d.p.xml(d.slide(i)["part"], True)
            r.attrib.pop("show", None)
            if op == "hide":
                r.set("show", "0")
        return "隐藏了幻灯片，放映时跳过 | Slide hidden, it is skipped when presenting" if op == "hide" else "不再隐藏 | Slide shown again"
    if op == "move":
        move_slides(d, ids, int(num(s.get("to"), 0, 9999)))
        d.slides = D.order(d.p)[1]
        return f"移到第 {d.no(ids[0])} 页 | Moved to page {d.no(ids[0])}"
    raise EditError("不认识这个操作 | This action is not known")


# ------------------------------------------------------------------ notes

NOTES = ('<p:notes><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
         '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
         '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>'
         '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>')


def notes_part(d: Deck, i) -> str:
    """The notes page of a slide; made, with the plain master python-pptx carries, when there is none."""
    part = d.slide(i)["part"]
    if n := d.p.to(part, "notesSlide"):
        return n
    master = d.p.to(d.main, "notesMaster")
    if not master:
        import pptx
        at = Path(pptx.__file__).parent / "templates"
        master = d.p.add("ppt/notesMasters/notesMaster{n}.xml", (at / "notesMaster.xml").read_bytes(), CT + "notesMaster+xml")
        d.p.relate(master, "theme", d.p.add("ppt/theme/theme{n}.xml", (at / "theme.xml").read_bytes(), "application/vnd.openxmlformats-officedocument.theme+xml"))
        rid = d.p.relate(d.main, "notesMaster", master)
        d.p.xml(d.main, True).find(P + "sldMasterIdLst").addnext(frag(f'<p:notesMasterIdLst><p:notesMasterId r:id="{rid}"/></p:notesMasterIdLst>'))
    n = d.p.add("ppt/notesSlides/notesSlide{n}.xml", dump(frag(NOTES)), CT + "notesSlide+xml")
    d.p.relate(n, "notesMaster", master)
    d.p.relate(n, "slide", part)
    d.p.relate(part, "notesSlide", n)
    return n


def notes_body(root):
    return next((e.find(P + "txBody") for e in root.iter(P + "sp") if (q := e.find(f"{P}nvSpPr/{P}nvPr/{P}ph")) is not None and q.get("type") == "body" and e.find(P + "txBody") is not None), None)


def notes_text(pack: Pack, part: str) -> str:
    n = pack.to(part, "notesSlide")
    b = notes_body(pack.xml(n)) if n else None
    return "\n".join("".join("\n" if q.tag == A + "br" else q.text or "" for q in p.iter(A + "t", A + "br")) for p in b.findall(A + "p")) if b is not None else ""


@step
def notes(d: Deck, s: dict) -> str:
    b = notes_body(d.p.xml(notes_part(d, s["slide"]), True))
    if b is None:
        raise EditError("这一页的备注格式特别，改不了 | The notes of this slide have an unusual form and cannot be changed here")
    n = len(b.findall(A + "p")) or 1
    rewrite(b, [{"p": min(i, n - 1), "runs": [{"r": [min(i, n - 1), 0], "t": t}]} for i, t in enumerate(clean(s.get("text")).split("\n"))])
    return f"改了第 {d.no(s['slide'])} 页的备注 | Notes of slide {d.no(s['slide'])}"


# ------------------------------------------------------------------ find and replace, charts, many at once

def finder(s: dict):
    t = clean(s.get("find"))
    if not t:
        raise EditError("要找什么？ | What should be found?")
    return re.compile(re.escape(t), 0 if s.get("case") in (True, "1") else re.I)


def spoken(p) -> list:
    return [r for r in kids(p) if r.tag == A + "r" and r.find(A + "t") is not None]


def find(d: Deck, s: dict) -> list[dict]:
    rx, out = finder(s), []
    for n, q in enumerate(d.slides, 1):
        for k, e, _ in keys(tree(d.p, q["part"])):
            for p in e.iter(A + "p") if e.tag != P + "grpSp" else ():
                t = "".join(r.find(A + "t").text or "" for r in spoken(p))
                out += [{"slide": q["id"], "n": n, "k": k, "a": t[max(0, m.start() - 12):m.start()], "b": m[0], "c": t[m.end():m.end() + 16]} for m in rx.finditer(t)]
    return out[:2000]


@step
def replace(d: Deck, s: dict) -> str:
    """The new words take the look of the run the old ones began in. slide: only there."""
    rx, to, n = finder(s), clean(s.get("to")), 0
    for q in d.slides:
        if s.get("slide") and str(q["id"]) != str(s["slide"]) or not any(rx.search("".join(r.find(A + "t").text or "" for r in spoken(p))) for p in tree(d.p, q["part"]).iter(A + "p")):
            continue
        for p in d.p.xml(q["part"], True).iter(A + "p"):
            rs = spoken(p)
            for m in reversed([*rx.finditer("".join(r.find(A + "t").text or "" for r in rs))]):
                at, new, n = 0, to, n + 1
                for e in [r.find(A + "t") for r in rs]:
                    w = e.text or ""
                    a, b = max(m.start() - at, 0), min(m.end() - at, len(w))
                    if a < b:
                        e.text, new = w[:a] + new + w[b:], ""
                    at += len(w)
            for r in rs:
                if not r.find(A + "t").text and len(kids(p)) > 1:
                    p.remove(r)
    if not n:
        raise EditError("没有找到 | Nothing was found")
    return f"替换了 {n} 处「{clean(s['find'])[:20]}」 | \"{clean(s['find'])[:20]}\" replaced {n} times"


def chart_part(d: Deck, i, k) -> str:
    _, e, _ = d.get(i, k)[0]
    c = e.find(f".//{C}chart")
    t = d.p.rels(d.slide(i)["part"]).get(c.get(R + "id")) if c is not None else None
    if not t or not d.p.has(t[1]):
        raise EditError("这不是能改数字的图表 | The numbers of this chart cannot be changed here")
    return t[1]


@step
def chart(d: Deck, s: dict) -> str:
    """cats, series [{name, vals}]: the grid of the page, written into the chart and into the workbook inside it."""
    slides_chart.write(d.p, chart_part(d, s["slide"], s.get("k")), s.get("cats") or [], s.get("series") or [])
    return "改了图表的数字 | Chart numbers"


@step
def many(d: Deck, s: dict) -> str:
    """Several steps that count as one."""
    out = [run(d, q) for q in (s.get("steps") or [])[:200]]
    if not out:
        raise EditError("没有要做的事 | There is nothing to do")
    return clean(s.get("say"))[:200] or (out[0] if len(set(out)) == 1 else f"{len(out)} 处改动 | {len(out)} changes")


def run(d: Deck, s: dict) -> str:
    f = STEPS.get(str(s.get("do"))) if isinstance(s, dict) else None
    if not f:
        raise EditError("不认识这一步 | This step is not known")
    try:
        return f(d, s)
    except (KeyError, TypeError, AttributeError, IndexError, StopIteration, ValueError) as e:
        if isinstance(e, EditError):
            raise
        raise EditError(f"这一步没有做成（{type(e).__name__}） | This step did not work ({type(e).__name__})") from e


__all__ = ["SPPR", "Deck", "chart_part", "find", "layouts", "notes_text", "run"]
