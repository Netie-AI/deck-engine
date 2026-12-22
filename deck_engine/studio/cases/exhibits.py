"""The graphs, pictures and drawings of the papers as slides: a graph native and in its best form with what it shows, a picture beside the
words the paper wrote about it, a drawing as its own shapes. Nothing is read off a picture, and no reason is made up.
"""
from __future__ import annotations

import base64
import copy
import io
import re

from . import assets as A
from . import drawing

MOST = 16           # more than this and the deck is an archive: the rest is listed for the person to choose


def _src(a: dict) -> dict:
    return {"src": f"data:image/{'png' if a['blob'][:4] == bytes([137, 80, 78, 71]) else 'jpeg'};base64," + base64.b64encode(a["blob"]).decode(), "licence": "client", "alt": a["title"][:80]}


def from_(a: dict) -> str:
    return f"{a['paper']}（{a['loc']}）" if a["loc"] else a["paper"]


def cut(s: str, n: int) -> str:
    s = str(s or "").strip()
    if A._w(s) <= n * 2:
        return s
    at = [m.end() for m in re.finditer(r"[。；;，,]|\. ", s) if A._w(s[:m.end()]) <= n * 2]
    if at and at[-1] >= n * .45:
        return s[:at[-1]].rstrip("。；;，,. ")
    k, w = 0, 0
    for k, c in enumerate(s):
        w += 2 if ord(c) > 0x2e80 else 1
        if w > n * 2 - 2:
            break
    return s[:k] + "…"


def _head(a: dict) -> str:
    """The title of a picture page: its caption, and the first thing the paper says about it."""
    t = a["title"] or a["head"]
    say = a["near"][0].rstrip("。. ") if a["near"] else ""
    if not say:
        return f"=={cut(t, 40)}==" if t else "资料里的图"
    return f"{cut(t, 20)}：=={cut(say, 30)}==" if t and t not in say else f"=={cut(say, 44)}=="


def chart_block(a: dict) -> tuple[dict, str, list[dict]]:
    b = A.better(a["chart"])
    title, outs = A.say(dict(b, title=b.get("title") or a["title"]))
    if re.match(r"[A-Za-z]{2}", b.get("unit") or ""):
        b["unit"] = " " + b["unit"]             # 2,140 token/s, not 2,140token/s
    return b, title, outs


def numbers(b: dict) -> dict | None:
    """The figures of a graph as a row under it, where the graph itself has no room to print them all."""
    if b.get("points") or not b.get("series") and b["chart"] not in ("line", "area") or not 2 <= len(b["categories"]) <= 12:
        return None
    ser = b.get("series") or [{"name": b.get("name") or "数值", "values": b["values"]}]
    if len(ser) > 5:
        return None
    n = len(b["categories"])
    return {"type": "table", "style": "lines", "columns": [{"key": "n", "label": (b.get("unit") or "").strip(), "width": 1.5}] + [{"key": f"c{i}", "label": str(c), "width": 1, "align": "right"} for i, c in enumerate(b["categories"])],
            "rows": [{"n": s["name"], **{f"c{i}": "" if s["values"][i] is None else A.num(s["values"][i]) for i in range(n)}} for s in ser]}


def _readout(outs: list[dict], n: int, **k) -> dict:
    return {"type": "cards", "cols": 1, "style": "outline", "items": [{"icon": o["icon"], "title": o["label"], "value": o["value"], "label": o["foot"]} for o in outs[:n]], **k}


def _said(words: list[str]) -> dict:
    """What the paper says about it, as a band across the page: short words in a tall column would leave the column empty."""
    return {"type": "callout", "tone": "soft", "label": "资料里写", "text": "；".join(w.rstrip("。；;. ") for w in words)}


def of_chart(a: dict, tight: bool = False) -> dict:
    b, title, outs = chart_block(a)
    words = [cut(w, 60 if tight else 90) for w in a["near"][:1 if tight else 3]]
    tab = None if tight else numbers(b)
    bl = [dict(b, col=0, col_weight=2.1)] + ([dict(tab, col=0)] if tab else []) + ([_readout(outs, 4, col=1)] if outs else [])
    return {"layout": "panels" if len(bl) > 1 else "stack", "title": title, "source": from_(a), "blocks": bl + ([_said(words)] if words else [])}


def _half(a: dict, i: int, tight: bool) -> tuple[list[dict], str]:
    """One graph or picture with its words, as half a page."""
    if a["kind"] == "chart":
        b, title, outs = chart_block(a)
        pts = [f"{o['label']}：{o['value']}（{o['foot']}）" for o in outs[:2 if tight else 3]] + [cut(w, 40) for w in a["near"][:0 if tight else 1]]
        return [dict(b, col=i, title=b.get("title") or cut(a["title"], 24))] + ([{"type": "bullets", "col": i, "items": pts}] if pts else []), title
    words = [cut(w, 40 if tight else 70) for w in a["near"][:1 if tight else 3]]
    return [{"type": "image", "col": i, "fit": "contain" if a["kind"] in ("figure", "scan") else "smart", **_src(a), "caption": cut(a["title"] or a["head"] or "资料里的图", 30) + ("（原图，数字未改）" if a["kind"] == "figure" else "")}] + ([{"type": "bullets", "col": i, "items": words}] if words else []), _head(a)


def pair(x: dict, y: dict, tight: bool = False) -> dict:
    """Two of one page side by side, each with what it shows or what the paper says under it. The first one's message is the title."""
    (p, t), (q, u) = _half(x, 0, tight), _half(y, 1, tight)
    return {"layout": "panels", "title": t if x["kind"] == "chart" or x["near"] or not y["near"] else u, "source": "；".join(dict.fromkeys(from_(a) for a in (x, y))), "blocks": p + q}


def of_picture(a: dict, tight: bool = False) -> dict:
    words = [cut(w, 50 if tight else 120) for w in a["near"][:1 if tight else 5]]
    im = {"type": "image", "fit": "contain" if a["kind"] in ("figure", "scan") else "smart", **_src(a)}
    long = sum(A._w(w) for w in words)
    if long > 260 or a["h"] > a["w"] * 1.15 and words:
        return {"layout": "panels", "title": _head(a), "source": from_(a), "blocks": [dict(im, col=0, col_weight=1.1 if a["h"] > a["w"] * 1.15 else 1.9), {"type": "bullets", "col": 1, "title": "资料里写", "items": words}]}
    return {"layout": "stack", "title": _head(a), "source": from_(a) + ("，原图，数字未改" if a["kind"] == "figure" else ""), "blocks": [im] + ([_said(words)] if words else [])}


def of_photos(part: list[dict]) -> dict:
    names = "、".join(cut(a["title"], 14) for a in part if a["title"]) or "现场"
    told = any(a["near"] for a in part)
    return {"layout": "stack", "title": f"现场照片：=={cut(names, 40)}==", "source": "；".join(dict.fromkeys(from_(a) for a in part)),
            "blocks": [{"type": "image_cards", "image_ratio": .72 if told else .88, "items": [{"image": _src(a), "title": cut(a["title"] or a["head"] or "现场照片", 22), "text": cut(a["near"][0], 60) if a["near"] else ""} for a in part]}]}


def of_drawing(a: dict) -> dict:
    return {"layout": "stack", "title": f"=={cut(a['title'] or '图示', 40)}==", "source": from_(a) + "，图形可以直接修改", "blocks": [{"type": "image", "fit": "contain", **_src(a)}]}


def slides(assets: list[dict], tight: set[str] = frozenset()) -> list[tuple[dict, list[dict]]]:
    """[(slide, its assets)]. Pages are filled before new ones start: two small graphs share a page, a graph or picture left over takes
    another one beside it, photos without words stand three to a page. A drawing always has the page to itself."""
    small = lambda a: a["kind"] != "chart" or not a["chart"].get("points") and len(a["chart"]["categories"]) <= 8 and len(a["chart"]["series"]) <= 3        # noqa: E731
    out = []
    bare = [a for a in assets if a["kind"] == "photo" and not a["near"]]
    rest = [a for a in assets if a["kind"] in ("chart", "figure", "photo", "scan") and a not in bare]
    rest.sort(key=lambda a: ("chart", "figure", "scan", "photo").index(a["kind"]))
    if len(bare) == 1 and any(a["kind"] == "photo" or small(a) for a in rest):
        rest += bare
        bare = []
    out += [(of_chart(a, a["id"] in tight), [a]) for a in rest if not small(a)]
    half = [a for a in rest if small(a)]
    while len(half) >= 2:
        x, y = half.pop(0), half.pop(0)
        out.append((pair(x, y, {x["id"], y["id"]} & set(tight) != set()), [x, y]))
    out += [(of_chart(a, a["id"] in tight) if a["kind"] == "chart" else of_picture(a, a["id"] in tight), [a]) for a in half]
    out += [(of_drawing(a), [a]) for a in assets if a["kind"] == "drawing" and a.get("blob")]
    parts = [bare[i:i + 3] for i in range(0, len(bare), 3)]
    if len(parts) > 1 and len(parts[-1]) == 1:          # 4 is 2 and 2, not 3 and 1
        parts[-1].insert(0, parts[-2].pop())
    out += [(of_photos(x) if len(x) > 1 else of_picture(x[0]), x) for x in parts]
    for sl, on in out:
        if any(a["id"] in tight for a in on):       # it did not fit: a shorter title too
            sl["title"] = cut(sl["title"].replace("==", ""), 34)
    return out


# ------------------------------------------------------------------ drawings

def draw_all(assets: list[dict], read) -> None:
    """The preview picture of every drawing (blob, w, h) and its shapes. read(paper name) -> bytes of that paper."""
    todo = [a for a in assets if a["kind"] == "drawing" and not a.get("blob")]
    if not todo:
        return
    from pptx import Presentation
    from ... import browser
    open_: dict = {}
    pics = []
    for a in todo:
        prs = open_.get(a["paper"]) or open_.setdefault(a["paper"], Presentation(io.BytesIO(read(a["paper"]))))
        sl = prs.slides[a["slide"] - 1]
        els, box = drawing.shapes_of(sl)
        if not els or not box[2] or not box[3]:
            continue
        a["_plain"] = copy.deepcopy(els)            # in the colours of whatever theme they land in: for a team's own deck
        own = drawing.theme_of(sl)
        for e in els:
            drawing.recolour(e, own)
            drawing.readable(e)
        a["_shapes"], a["_box"], a["_from"] = els, box, sl
        pics.append((a, drawing.svg(els, box, sl)))
    if not pics:
        return
    with browser.session() as page:
        for a, svg in pics:
            w = 1720 if a["_box"][2] >= a["_box"][3] * 2 else int(800 * a["_box"][2] / a["_box"][3])
            h = max(60, int(w * a["_box"][3] / a["_box"][2]))
            page.set_viewport_size({"width": w, "height": h})
            page.set_content(f'<body style="margin:0;background:transparent">{svg.replace("<svg ", f"<svg width={chr(34)}{w}{chr(34)} height={chr(34)}{h}{chr(34)} ", 1)}</body>')
            a["blob"], a["w"], a["h"] = page.screenshot(type="png", omit_background=True), w, h


def finish(pptx: bytes, at: dict[int, dict]) -> bytes:
    """The preview picture of each drawing replaced by the real shapes. at: {slide index: asset}"""
    at = {i: a for i, a in at.items() if a.get("_shapes")}
    if not at:
        return pptx
    from pptx import Presentation
    prs = Presentation(io.BytesIO(pptx))
    for i, a in at.items():
        sl = prs.slides[i]
        pics = [x for x in sl.shapes if x.shape_type == 13]
        if not pics:
            continue
        p = max(pics, key=lambda x: x.width * x.height)
        drawing.put(sl, a["_shapes"], a["_box"], p.left, p.top, p.width, p.height, a["_from"])
        rid = p._element.blipFill.blip.rEmbed
        p._element.getparent().remove(p._element)
        if rid not in sl._element.xml:
            sl.part.drop_rel(rid)
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()
