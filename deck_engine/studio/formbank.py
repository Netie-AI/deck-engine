"""The form bank: every good page becomes a fill-in form by itself, so what was drawn well once is filled in from then on.

authored.py had 11 forms chosen by hand. Here a page is learned by code, with no model:

    learn    a finished page (an engine spec, or a PPTX page with every box where it stands) -> `mask`: the words become 字, the digits 8 and the
             chart figures a fixed ramp, so a form holds the design and the length of every box and nothing of what was said.
             It has to be masked before it is saved: a company page stays on the computer it came from, the form may travel.
    vary     the same page with one chart, list or table shown another way (visuals.py says which ways can carry it), and
             with its panels swapped
    gate     every form is rendered full. Text that overflows or shrinks, a blank quarter, a type under 14px: it does not get in.
             A page that looks like one already in the bank does not get in either (look.py), so the count is a count of looks
    pick     what the content has (a trend, a comparison, rows, points) decides which forms may play; the seed decides which
             does; `taste` tilts it to what this person keeps
    fill     authored.write: any model gives words and figures, every figure is proved

    python -m deck_engine.studio.formbank learn deck.json|deck.pptx [...] [--bank FILE]
    python -m deck_engine.studio.formbank merge other-laptop.json [--bank FILE]
    python -m deck_engine.studio.formbank list|count [--bank FILE]
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path

from .. import schema
from .. import visuals as V
from ..util import is_cjk
from . import authored, dense, look

HOUSE = Path(__file__).resolve().parents[1] / "forms.json"          # made from the repo's own fictional examples, never by hand
SKIP = ("cover", "agenda", "section", "closing", "statement", "quote", "hero_image", "canvas")
DROP = {"exemplar", "notes", "tab", "kicker", "image", "morph", "number", "transition", "animations", "tones", "data", "id", "auto_kicker",
        "window_title", "badge", "today", "min", "max", "cagr"}
NO_FORM = {"image", "image_cards", "arch", "panorama", "swimlane", "decision", "sankey", "venn", "matrix", "house"}       # pictures, and drawings whose parts point at each other
STYLE = ("pack", "density", "look", "card_style", "title_style", "variety")
RAMP = (62, 48, 71, 55, 80, 44, 67, 58, 74, 51, 69, 60)
LOOK_BAD = {"overflow", "shrunk", "min_font", "off_slide", "offslide", "overlap", "coverage", "empty_area", "thin", "clipped", "title_lines", "contrast"}
SAME_KINDS, OTHER_KINDS = look.SAME, look.SAME / 2                  # with other kinds of blocks a smaller distance is still another page


class FormError(ValueError):
    pass


# ---------------------------------------------------------------- a page -> a form that says nothing

# headings every work report uses. They say what a box is for and nothing about whose page it was, so they stay.
COMMON = set("""价值 方案 数据底座 业务痛点 业务流 业务逻辑 业务逻辑设计 输出 输入 核心观点 结论 目标 现状 问题 原因 对策 措施 计划 进展 风险 下一步 责任人 完成时间 时间 状态 背景 总结
序号 类别 说明 备注 指标 单位 合计 同比 环比 实际 完成率 AS-IS TO-BE KPI SLA No. Item Owner Status Date Total Target Actual Risk Action Notes""".split())


def words(t: str) -> str:
    """Same length, same line breaks, same marks; no word and no figure left but the headings in COMMON."""
    if t.strip(" :：①②③④⑤⑥") in COMMON:
        return t
    return "".join("字" if is_cjk(c) else "8" if c.isdigit() else "x" if c != "_" and re.match(r"\w", c) else c for c in t)


def _figures(b: dict) -> dict:
    """A chart keeps how many figures it has, never which."""
    b = dict(b)
    kind, n = b.get("chart"), len(b.get("categories") or [])
    for k in ("x", "y", "names", "field", "highlight_top"):
        b.pop(k, None) if not isinstance(b.get(k), list) or k != "names" else None
    if b.get("series"):
        b["series"] = [{**s, "values": [RAMP[(i + 3 * j) % 12] for i in range(len(s.get("values") or []))]} for j, s in enumerate(b["series"])]
    elif kind == "waterfall" and n > 2:
        v = [100] + [(12, -9, 15, -7, 11, -6)[i % 6] for i in range(n - 2)]
        b["values"], b["totals"] = [*v, sum(v)], [0, n - 1]
    elif isinstance(b.get("values"), list):
        b["values"] = sorted((RAMP * 9)[:len(b["values"])], reverse=True) if kind in ("pareto", "donut", "hbar", "waffle", "lollipop") else list((RAMP * 9)[:len(b["values"])])
    if kind == "gantt":
        b["start"], b["end"] = list(range(n)), [i + 2 for i in range(n)]
    if b.get("points"):
        b["points"] = [{**p, **{k: RAMP[(i * (5 if k == "y" else 1) + q) % 12] for q, k in enumerate(("x", "y", "size")) if k in p}} for i, p in enumerate(b["points"])]
    if isinstance(b.get("target"), dict):
        b["target"] = {**b["target"], "value": 60}
    if isinstance(b.get("targets"), list):
        b["targets"] = [70] * len(b["targets"])
    for k in ("y_min", "y_max", "decimals", "center"):
        if not (k == "center" and kind == "donut"):
            b.pop(k, None)
    if isinstance(b.get("highlight"), list):                         # named bars become places in the row
        c = b.get("categories") or []
        b["highlight"] = [i for i in (c.index(h) if h in c else h for h in b["highlight"]) if isinstance(i, int) and i < max(n, 1)]
    return b


def mask(o, key: str = ""):
    if isinstance(o, dict):
        if o.get("type") == "chart" or key == "chart":
            o = _figures(o)
        if o.get("type") == "table":
            keys = {c["key"]: f"c{i}" for i, c in enumerate(o["columns"])}
            row = lambda r: {keys[k]: v for k, v in r.items() if k in keys}
            o = {**o, "columns": [{**c, "key": keys[c["key"]]} for c in o["columns"]], "rows": [row(r) for r in o["rows"]], **({"total": row(o["total"])} if isinstance(o.get("total"), dict) else {})}
        return {k: v if (authored.fixed(k, v) or k in ("key", "icon")) and k != "good" else mask(v, k) for k, v in o.items() if k not in DROP and v is not None}
    if isinstance(o, list):
        return [mask(x, key) for x in o]
    if isinstance(o, str):
        return words(o)
    if isinstance(o, (int, float)) and not isinstance(o, bool) and re.fullmatch(r"c\d+|spark|value|rate", key):
        return RAMP[int(re.sub(r"\D", "", key) or 0) % 12]
    return o


def leaks(form: dict, page: dict) -> list[str]:
    """Words or figures of the page that are still in its form. Must be empty before a form is saved."""
    def strings(o, k=""):
        if isinstance(o, dict):
            for a, b in o.items():
                if not (authored.fixed(a, b) or a in ("icon", "key", "color", "fill", "line", "ground", "backing", "bullet_color", "bullet", "num", "font", "role", "valign", "shape", "borders", "original")):
                    yield from strings(b, a)
        elif isinstance(o, list):
            for x in o:
                yield from strings(x, k)
        elif isinstance(o, str):
            yield o
    return [t for t in strings(form) if re.sub(r"[字8xX\W_]", "", t) and t.strip(" :：①②③④⑤⑥") not in COMMON]


# ---------------------------------------------------------------- a PowerPoint page: every box stays where it stands

ICON, BACKDROP = .03, .6    # a smaller picture is an icon or a logo and goes; a larger one is the page's background
GEOM = {"round1Rect": "roundRect", "round2SameRect": "roundRect", "round2DiagRect": "roundRect", "flowChartAlternateProcess": "roundRect", "flowChartTerminator": "roundRect",
        "flowChartConnector": "ellipse", "donut": "ellipse"}
RECTS = re.compile(r"snip|homePlate|chevron|pentagon|flowChartProcess|plaque|bevel|frame|foldedCorner|trapezoid|parallelogram", re.I)
MOST_TEXTS, HOLE, COVER = 120, .42, .3 # a page with a larger blank, or with less on it, is a cover or a stub
STAMP = re.compile(r"^[\dIVXivx.、()（）一二三四五六七八九十]+$")
KEEP = {"box": {"x", "y", "w", "h", "text", "size", "wrap", "align", "valign", "bold", "color", "paras", "font", "fit_min", "role", "shape", "backing", "table", "chart", "line", "vert"},
        "para": {"t", "level", "bullet", "num", "bullet_color", "bullet_size", "space_before", "space_after", "line", "line_px", "size", "color", "align"},
        "cell": {"t", "fill", "color", "size", "bold", "font", "align", "valign", "span", "borders", "spanned"}}      # a field nobody here knows may hold words


def on_top(b: dict, d: dict) -> bool:
    """A note stuck over a table or chart: a good part of it lies on the data, and it is not the panel the data stands on."""
    w = min(b["x"] + b["w"], d["x"] + d["w"]) - max(b["x"], d["x"])
    h = min(b["y"] + b["h"], d["y"] + d["h"]) - max(b["y"], d["y"])
    return w > 0 and h > 0 and w * h > .25 * b["w"] * b["h"] and w * h < .9 * d["w"] * d["h"]


def honest(boxes: list[dict], inside) -> list[dict]:
    """Without what was drawn by hand from the old figures: bars and badges over a table, notes over a chart, the colours of a
    heat table. New figures would stand beside old lengths. Empty icon tiles go too."""
    data = [b for b in boxes if b.get("table") or b.get("chart")]
    small = lambda b: b["w"] * b["h"] < .004
    tile = lambda b: isinstance(b.get("shape"), dict) and not b.get("text") and small(b) and b["w"] > .008 and b["h"] > .015 and not any(o.get("text") and inside(b, o) for o in boxes)
    out = [b for b in boxes if b in data or not (any(b["w"] * b["h"] < .3 * d["w"] * d["h"] and inside(d, b) or on_top(b, d) for d in data) or tile(b))]
    for b in out:
        for r in (b.get("table") or {}).get("rows", [])[1:]:
            fills = {c.get("fill") for c in r["cells"]}
            if len(fills) > 1:
                for c in r["cells"]:
                    c.pop("fill", None)
    return out


def settle(boxes: list[dict], icons: list[dict]) -> None:
    """A label moves to where its icon stood; the words of a small badge go to its middle."""
    for i in icons:
        mid = i["y"] + i["h"] / 2
        label = next((b for b in boxes if b.get("text") and 0 <= b["x"] - i["x"] - i["w"] < .03 and b["y"] <= mid <= b["y"] + b["h"]), None)
        for b in [b for b in boxes if label and b.get("text") and abs(b["x"] - label["x"]) < .003 and -.05 < b["y"] - label["y"] < .07]:      # and the line under it
            b["x"], b["w"] = i["x"], round(b["w"] + b["x"] - i["x"], 4)
    for t in boxes:
        for b in boxes if t.get("text") else ():
            if isinstance(b.get("shape"), dict) and b["w"] * b["h"] < .004 and abs(t["x"] - b["x"]) < .012 and abs(t["y"] - b["y"]) < .012 and t["w"] <= b["w"] + .01:
                t.update(x=b["x"], y=b["y"], w=b["w"], h=b["h"], align="center", valign="middle")
                break


def loosen(slide: dict) -> tuple[list[dict], int]:
    """Get a page of learn.read_pptx ready for kb_canvas, which without a picture of the page leaves out every group with the words
    in it: each member stands by itself. -> straight lines as thin boxes, and how much of the drawing cannot be kept."""
    lines, lost = [], 0
    for e in slide["elements"]:
        e["gid"] = None
        x, y, w, h = e["box"]
        if e["kind"] == "line":
            if min(w, h) <= 4:
                lines.append({"x": round(x / 1920, 4), "y": round(y / 1080, 4), "w": max(.0008, round(w / 1920, 4)), "h": max(.0014, round(h / 1080, 4)),
                              "shape": {"kind": "rect", "fill": "#9AA0A8"}, "role": "shape"})
            else:
                lost += 1
        elif e.get("geom") and e["geom"] not in ("rect", "roundRect", "ellipse"):
            to = GEOM.get(e["geom"]) or ("rect" if RECTS.search(e["geom"]) else None)
            if to:
                e["geom"] = to
                e["radius"] = .06
            elif e["kind"] == "shape" and w * h > .002 * 1920 * 1080:
                lost += 1
    return [b for b in lines if 0 <= b["x"] <= 1 and 0 <= b["y"] <= 1 and b["w"] <= 1 and b["h"] <= 1], lost


def inside(b: dict, o: dict) -> bool:
    return b["x"] <= o["x"] + o["w"] / 2 <= b["x"] + b["w"] and b["y"] <= o["y"] + o["h"] / 2 <= b["y"] + b["h"]


def readable(boxes: list[dict]) -> None:
    """White words on a background that did not come along would be white on white: every text gets a colour that shows on what is
    under it now, and no text is under 14px."""
    from .kb_canvas import contrast

    def right(colour, ground):
        if contrast(colour or "#1A1A1C", ground) >= 4.5:
            return colour or "#1A1A1C"
        return max(("#1A1A1C", "#FFFFFF"), key=lambda c: contrast(c, ground))
    for i, b in enumerate(boxes):
        under = next((o["shape"]["fill"] for o in reversed(boxes[:i]) if isinstance(o.get("shape"), dict) and o["shape"].get("fill") and inside(o, b)), "#FFFFFF")
        if b.get("text"):
            own = b["shape"].get("fill") if isinstance(b.get("shape"), dict) else b.get("backing")
            b["color"], b["size"] = right(b.get("color"), own or under), max(14.0, float(b.get("size") or 18))
        for r in (b.get("table") or {}).get("rows", []):
            for c in r["cells"]:
                c["color"], c["size"] = right(c.get("color"), c.get("fill") or under), max(14.0, float(c.get("size") or 18))


def frame(b: dict) -> dict:
    """Where a picture stood: a frame that says which picture belongs there, until a person or a search puts one in."""
    return {**{k: b[k] for k in "xywh"}, "shape": {"kind": "rect", "fill": "#EEF0F3", "line": "#C4C9D1", "line_w": 1}, "text": "字" * 8, "size": 18.0, "color": "#5A6270",
            "align": "center", "valign": "middle", "wrap": True, "fit_min": .72, "role": "picture"}


def content(boxes: list[dict]) -> float:
    """How much a page says, counted in text boxes: four cells are one, a chart is three."""
    return sum(1 if b.get("text") else sum(len(r["cells"]) for r in b["table"]["rows"]) / 4 if b.get("table") else 3 if b.get("chart") else 0 for b in boxes)


def standing(p: Path) -> tuple[dict, Counter]:
    """A PPTX as canvas slides, in place. No picture is kept (it may be a customer's): a photo leaves its frame. What stands on most
    pages (tabs, logo line, page number, disclaimer) belongs to that deck, not to the page."""
    import tempfile
    from . import kb_editable as E, kb_fill as K
    why = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        d = E.Deck(p, Path(tmp), {})
        pages = []
        for n, was in enumerate(d.deck["slides"], 1):
            lines, lost = loosen(was)
            s = d.spec(n, None, Path(tmp) / "crops")[0]["slides"][0]
            s["boxes"] += lines
            pages.append((was["title"], s, lost))
        style = {k: v for k, v in d.style.items() if k in STYLE}
    at = lambda b: tuple(round(b[k], 2) for k in "xy")
    often = Counter(k for _, s, _ in pages for k in {at(b) for b in s["boxes"] if b.get("text") and (b["y"] < .08 or b["y"] > .9)})
    strip = lambda b: b["w"] > .9 and b["h"] < .15 or b["h"] > .9 and b["w"] < .12              # a band along the edge is the template's, not a photo
    out = []
    for title, s, lost in pages:
        pics = [b for b in s["boxes"] if b.get("image")]
        photos = [b for b in pics if ICON <= b["w"] * b["h"] < BACKDROP and not strip(b)]
        gone = [b for b in s["boxes"] if b.get("text") and b.get("role") != "title" and often.get(at(b), 0) >= max(3, len(pages) * .12)]
        gone += [b for b in s["boxes"] if b.get("text") and b not in gone and abs(b.get("rotate") or 0) % 90 > 5]      # a stamp across the corner
        keep = [frame(b) if b in photos else b for b in s["boxes"] if (not b.get("image") or b in photos) and b not in gone
                and not (isinstance(b.get("shape"), dict) and b["w"] * b["h"] < .01 and any(inside(b, o) for o in gone))]
        settle(keep, [b for b in pics if b not in photos])
        keep = honest(keep, inside)
        said_ = [str(b["text"]).strip() for b in keep if b.get("text") and b.get("role") not in ("picture", "title")]
        texts, data = len(said_), any(b.get("table") or b.get("chart") for b in keep)
        bad = ("a contents page" if not data and texts and sum(bool(STAMP.match(t)) for t in said_) >= .4 * texts and max(map(authored.size, said_)) < 24 else
               "a photo wall" if sum(b["w"] * b["h"] for b in photos) > .4 or len(photos) > 6 else
               "a drawing kept as a picture" if any(sum(1 for t in keep if t.get("text") and t.get("role") != "picture" and inside(b, t)) > 1 for b in photos) else
               "a drawing whose lines cannot be kept" if lost > max(3, .1 * len(keep)) else
               "too many small boxes" if texts > MOST_TEXTS or len(keep) > 400 else
               "a table that cannot be read" if any(b.get("block") for b in keep) else
               "too little on it" if content([b for b in keep if b.get("role") != "picture"]) < 6 else None)
        if bad:
            why[bad] += 1
            continue
        readable(keep)
        for b in keep:                                   # a big figure with a small unit is read as one big line: size it to its box
            t = str(b.get("text") or "")
            if t and "\n" not in t and b.get("size") and b["h"] * 1080 < 2.2 * b["size"]:
                wide = K.units(t) * b["size"] / 1920
                if b["w"] < wide < 2 * b["w"]:           # past twice its width it is a sentence, not a figure
                    b["size"] = max(14.0, round(b["size"] * b["w"] / wide * .97, 1))
                    for q in b.get("paras") or []:
                        q.pop("line_px", None)
        out.append({"layout": "canvas", "original": True, "title": title or "", "boxes": keep})
    return {"style": style, "slides": out}, why


def cut_to(paras: list[str], size: float, w: float, h: float) -> list[str]:
    """As much of the masked text as the box holds. A form promises a length; what the old deck let run over its box is no promise."""
    from .kb_fill import units
    per, room = max(1.0, w * 1920 / size), max(1, int(h * 1080 / (size * 1.25) + .3))
    high = lambda t: max(1, math.ceil(units(t) / per - .08))
    paras = [t for t in paras if t.strip()] or paras[:1]
    while len(paras) > room:
        paras.pop()
    while sum(high(t) for t in paras) > room:
        i = max(range(len(paras)), key=lambda k: high(paras[k]))
        keep = int(units(paras[i]) - .5 if high(paras[i]) == 1 else (high(paras[i]) - 1) * per)
        while paras[i] and units(paras[i]) > keep:
            paras[i] = paras[i][:-1]
    return paras


def mask_boxes(s: dict) -> dict:
    out = {**{k: v for k, v in s.items() if k in ("layout", "original")}, "title": words(s.get("title") or ""), "boxes": []}
    for b in s["boxes"]:
        b = {k: copy.deepcopy(v) for k, v in b.items() if k in KEEP["box"]}
        if b.get("text"):
            was = [q for q in b.get("paras") or [] if str(q.get("t") or "").strip()]
            t = cut_to([words(str(q["t"]).replace("\n", " ")) for q in was] or words(b["text"]).split("\n"), float(b.get("size") or 24), b["w"], b["h"])
            b["text"], b["wrap"], b["fit_min"] = "\n".join(t), True, .72      # new words turn at the edge of the box and may shrink as far as kb_fill lets a filled one
            if was:
                b["paras"] = [{**{k: v for k, v in q.items() if k in KEEP["para"]}, "t": x} for q, x in zip(was, t)]
        if b.get("table"):
            tall, wide = sum(r.get("h") or 0 for r in b["table"]["rows"]) or 1, b["table"].get("cols") or []
            usual = Counter(c.get("size") for r in b["table"]["rows"] for c in r["cells"] if c.get("t"))
            for r in b["table"]["rows"]:
                r["cells"] = [{k: v for k, v in c.items() if k in KEEP["cell"]} for c in r["cells"]]
                sizes = Counter(c.get("size") for c in r["cells"] if c.get("t")) or usual
                for j, c in enumerate(r["cells"]):
                    if not c.get("t") and sizes:             # an empty cell has no size of its own
                        c["size"] = sizes.most_common(1)[0][0]
                    w = (wide[j] if j < len(wide) else 1 / len(r["cells"])) if not c.get("span") else sum(wide[j:j + c["span"][1]])
                    c["t"] = "" if c.get("spanned") else " ".join(cut_to((words(str(c.get("t") or "")) or "字字").split("\n"), c.get("size") or 18, b["w"] * w - .006, b["h"] * (r.get("h") or .1) / tall - .004))
        if b.get("chart"):
            c = _figures(b["chart"])
            b["chart"] = {k: c[k] for k in ("chart", "categories", "values", "color", "legend", "value_labels") if k in c}
            b["chart"]["categories"] = [words(str(x)) for x in c.get("categories") or []]
            if c.get("series"):
                b["chart"]["series"] = [{"name": words(str(x.get("name") or "")) or "x", "values": x["values"], **({"color": x["color"]} if x.get("color") else {})} for x in c["series"]]
        out["boxes"].append(b)
    return out


def parts(s: dict) -> tuple[dict, list[str], str, str]:
    """needs, kinds and labels of a canvas page, read before it is masked."""
    need, kind, zh, en = {}, [], [], []
    for b in s["boxes"]:
        if b.get("table"):
            r, c = len(b["table"]["rows"]) - 1, max(len(x["cells"]) for x in b["table"]["rows"])
            need["detail"] = max(need.get("detail", 0), r)
            kind.append("table")
            zh.append(f"表格 {r}x{c}")
            en.append(f"Table {r}x{c}")
        elif b.get("chart"):
            f, n = V.form({"type": "chart", **b["chart"]}), len(b["chart"].get("categories") or [])
            fam = V.family({"type": "chart", **b["chart"]}) or "compare"
            if fam == "trend" and not V.TIME.match(str((b["chart"].get("categories") or [""])[0])):
                fam = "compare"
            need[fam] = max(need.get(fam, 0), n)
            kind.append(f)
            zh.append(f"{V.label(f)} {n}")
            en.append(f"{V.label(f, 'en')} {n}")
    t = [b for b in s["boxes"] if b.get("text")]
    long = sum(authored.size(b["text"]) >= 8 for b in t)
    if long > 5:
        need["points"] = min(6, long // 3)
    return need, kind + ["boxes"] * (len(t) // 8), " + ".join([*zh, f"文字 {len(t)} 处"]), " + ".join([*en, f"{len(t)} texts"])


# ---------------------------------------------------------------- what a page is

def walk(s: dict):
    for b in s.get("blocks") or []:
        if isinstance(b, dict):
            yield b


def kinds(s: dict) -> list[str]:
    return [V.form(b) or b.get("type", "") for b in walk(s)]


def size_of(b: dict) -> int:
    if b.get("type") == "table":
        return len(b.get("rows") or [])
    if b.get("type") == "chart":
        return len(b.get("categories") or b.get("points") or [])
    for k in ("items", "steps", "stages", "nodes", "levels", "phases", "rings", "layers", "branches", "bones", "rows"):
        if isinstance(b.get(k), list):
            return len(b[k])
    return 0


def needs(s: dict, was: dict | None = None) -> dict[str, int]:
    """What the content must have: {family: how many}. Read from the page as it was, while its labels still say what they are."""
    out: dict[str, int] = {}
    for b in walk(was or s):
        f = V.family(b)
        if not f or b.get("type") in ("callout", "text"):
            continue
        if b.get("type") == "chart" and f == "trend" and not V.TIME.match(str((b.get("categories") or [""])[0])):
            f = "compare"
        out[f] = max(out.get(f, 0), size_of(b))
    return out


def said(s: dict, lang: str = "zh") -> str:
    """The label a person reads: 折线图 6 + 表格 5x4 + 要点卡 3."""
    out = []
    for b in walk(s):
        if b.get("type") in ("callout", "text"):
            continue
        n = f" {size_of(b)}x{len(b['columns'])}" if b.get("type") == "table" else f" {size_of(b)}" if size_of(b) else ""
        out.append(V.label(V.form(b), lang) + n)
    return " + ".join(out)


# ---------------------------------------------------------------- learn, vary, gate

def usable(s: dict) -> str | None:
    """Why a page cannot be a form, or None."""
    if s.get("layout") in SKIP or not s.get("blocks"):
        return "not a content page"
    no = [k for k in kinds(s) if k in NO_FORM]
    return f"holds {no[0]}" if no else None


def turned(s: dict) -> dict | None:
    """The panels in the other order. None when the page has no sides to swap."""
    cols = [b.get("col") for b in walk(s) if not b.get("across")]
    if s.get("layout") != "panels" or len(set(cols)) < 2 or not all(isinstance(c, int) for c in cols) or s.get("links"):
        return None
    s, m = copy.deepcopy(s), max(cols)
    for b in s["blocks"]:
        if not b.get("across"):
            b["col"] = m - b["col"]
    s["blocks"].sort(key=lambda b: b.get("col", 0) if not b.get("across") else -1 if b["across"] == "top" else 99)
    return s


def wide_figure(x: dict) -> bool:
    """A figure that spills out of its ring."""
    return authored.size(f"{x.get('value') or ''}") + .6 * authored.size(str(x.get("unit") or "")) > 2.2


def dull(b: dict, f: str, s: dict) -> bool:
    """A swap that loses nothing and still makes the page worse: a drawing turned into a table, a second block of a form the
    page already has, or sentences without a heading set as headings."""
    m = V.matter(b) or {}
    if f == "table" or f in kinds(s) or f == "steps" and size_of(b) > 4:       # five step cards break into two rows, and the arrows with them
        return True
    if f == "rings" and any(wide_figure(x) for x in b.get("items") or []):
        return True
    return m.get("kind") == "words" and f not in ("icons", "numbered") and any(not x["t"] and not x["points"] and authored.size(x["h"]) > 14 for x in m["items"])


def swaps(s: dict) -> list[tuple[int, str, dict]]:
    """(block, what became what, the page)"""
    out = []
    for i, b in enumerate(s["blocks"]):
        now = V.form(b)
        try:
            ways = [f for f, auto in V.forms(V.matter(b), 1.8) if auto and f != now and f not in NO_FORM and not dull(b, f, s)]
        except (KeyError, TypeError, ValueError):
            continue
        for f in ways:
            try:
                n = copy.deepcopy(s)
                n["blocks"][i] = V.swap(b, f)
            except (KeyError, TypeError, ValueError):
                continue
            out.append((i, f"{now} as {f}", n))
    return out


def variants(s: dict, two: int = 8) -> list[tuple[str, dict]]:
    """The page as it is, one block shown another way, up to `two` with two blocks shown another way, and each with the panels swapped."""
    one = swaps(s)
    both = [(f"{how}, {h2}", n2) for i, how, n in one for j, h2, n2 in swaps(n) if j > i]
    random.Random(len(both)).shuffle(both)
    out = [("as drawn", s)] + [(how, n) for _, how, n in one] + both[:two]
    return out + [(f"{k}, turned", t) for k, v in out if (t := turned(v))]


def learn(spec: dict, origin: str = "own", vary: bool = True, keep_words: bool = False) -> tuple[list[dict], Counter]:
    """Every content page of a finished deck -> forms, not gated yet, and why the other pages were left out.
    keep_words: the page as it was goes along as `was`, so a person sees which page a form came from. `slide`, the part that is
    filled, picked and sent to a model, is masked either way: a customer's name left in it reached the prompt, and stood on
    the new page whenever the writer left a box out."""
    out, why = [], Counter()
    style = {k: v for k, v in (spec.get("style") or {}).items() if k in STYLE}
    def add(f, s, no, how, zh, en, kind, need):
        if leaks(f, s):
            why["words left in the form"] += 1
        elif schema.validate({"meta": {"title": "t"}, "style": style, "slides": [f]}):
            why["not valid once masked"] += 1
        else:
            fid = hashlib.sha1(json.dumps([f, style], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
            out.append({"id": fid, "parent": f"{origin}:{no + 1}", "how": how, "zh": zh, "en": en, "kinds": kind, "needs": need, "style": style, "slide": f, **({"was": s} if keep_words else {})})
    for no, page in enumerate(spec.get("slides") or []):
        if page.get("layout") == "canvas" and page.get("original"):
            need, kind, zh, en = parts(page)
            add(mask_boxes(page), page, no, "as it stands", zh, en, kind, need)
            continue
        no_good = usable(page)
        if no_good:
            why[no_good] += 1
            continue
        for how, s in variants(page) if vary else [("as drawn", page)]:
            f = mask({**{k: v for k, v in s.items() if k not in DROP}, "title": s.get("title") or ""})
            add(f, page, no, how, said(f), said(f, "en"), kinds(f), needs(f, s))
    return out, why


def judge(report: dict, bound: dict, density: str) -> list[list[str]]:
    """Per slide what the eye would see wrong. What the words say is not judged: there are none."""
    rows = {r["i"]: r for r in dense.check(bound, report, density)}
    out = []
    for s in report["slides"]:
        bad = [x["rule"] for x in s["issues"] if x["severity"] in ("fail", "warn") and x["rule"] in LOOK_BAD]
        # a page kept in place already stood in a real deck: only what breaks when it is redrawn is judged
        if bound["slides"][s["i"]].get("layout") == "canvas":
            hole = (s.get("metrics") or {}).get("empty_rect") or {}
            out.append(sorted({x["rule"] for x in s["issues"] if x["severity"] == "fail" and x["rule"] in LOOK_BAD} | ({"half empty"} if (hole.get("share") or 0) > HOLE or ((s.get("metrics") or {}).get("coverage") or 1) < COVER else set())))
            continue
        bad += [k for k in rows[s["i"]]["failed"] if k in ("fill", "empty_quarter", "min_font", "overlap", "chart_height")]
        out.append(sorted(set(bad)))
    return out


def near(a: dict, b: dict) -> bool:
    if "canvas" in (a["slide"].get("layout"), b["slide"].get("layout")):           # pages of one template differ in a line or a colour, and count once
        data = [sorted(k for k in f["kinds"] if k != "boxes") for f in (a, b)]
        return look.slide_distance(a["sig"], b["sig"]) < (.13 if data[0] == data[1] else OTHER_KINDS)
    return look.slide_distance(a["sig"], b["sig"]) < (SAME_KINDS if sorted(a["kinds"]) == sorted(b["kinds"]) else OTHER_KINDS)


def gate(forms: list[dict], bank: list[dict], render=None, log=lambda t: None, out_dir: Path | None = None, size: int = 30, look_at: list[dict] = ()) -> Counter:
    """Render every form full; those that hold and look new join `bank`. -> what happened to the rest. `look_at`: another bank
    they must differ from as well."""
    from ..engine import render as R
    import io
    from PIL import Image
    render, why = render or R, Counter()
    have = {f["id"] for f in [*bank, *look_at]}
    groups: dict[str, list[dict]] = {}
    for f in forms:
        if f["id"] in have:
            why["already in the bank"] += 1
            continue
        have.add(f["id"])
        groups.setdefault(json.dumps(f["style"], sort_keys=True), []).append(f)
    for fs in groups.values():
        for at in range(0, len(fs), size):
            part = fs[at:at + size]
            spec = {"meta": {"title": "t", "lang": "zh"}, "style": {**part[0]["style"], "seed": 0}, "slides": [copy.deepcopy(f["slide"]) for f in part]}
            r = render(spec, formats=("png",))
            faults = judge(r["report"], spec, spec["style"].get("density") or "dense")
            for f, bad, png in zip(part, faults, (r["files"][f"slides/{i + 1:02d}.png"] for i in range(len(part)))):
                if bad:
                    why["looks wrong: " + bad[0]] += 1
                    continue
                f["sig"] = look.slide_signature(Image.open(io.BytesIO(png)))
                f["sig"].update({k: [[round(v, 2) for v in r] for r in f["sig"][k]] for k in ("layout",)})
                if any(near(f, g) for g in [*bank, *look_at]):
                    why["looks like one we have"] += 1
                    continue
                bank.append(f)
                if out_dir:
                    out_dir.mkdir(parents=True, exist_ok=True)
                    (out_dir / f"{f['id']}.png").write_bytes(png)
            log(f"{at + len(part)} of {len(fs)} rendered, {len(bank)} in the bank")
    return why


def looks(bank: list[dict], far: float = look.CLEAR) -> int:
    """How many pages a person would call different: each counted one is `far` from every other counted one."""
    seen: list[dict] = []
    for f in bank:
        if all(look.slide_distance(f["sig"], g["sig"]) >= far for g in seen):
            seen.append(f)
    return len(seen)


# ---------------------------------------------------------------- keep and find

def home() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio") / "forms.json"


def clean(f: dict) -> dict:
    """A form with words in it (a bank saved on 28 Dec 2026 kept them) -> the same form masked, the page beside it as `was`."""
    s = f["slide"]
    if not leaks(s, {}):
        return f
    return {**f, "slide": mask_boxes(s) if s.get("layout") == "canvas" else mask(s), "was": f.get("was") or s}


def load(*files: Path) -> list[dict]:
    """The house forms and this person's own, the own ones first."""
    out, seen = [], set()
    for p in files or (home(), HOUSE):
        for f in json.loads(p.read_text("utf-8")) if p.is_file() else []:
            if f["id"] not in seen:
                seen.add(f["id"])
                out.append(clean(f))
    return out


def save(bank: list[dict], p: Path) -> None:
    if p.resolve() != home().resolve():                   # only this person's own bank, on this computer, may say what a page said
        bank = [{k: v for k, v in f.items() if k != "was"} for f in bank]
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text("[\n" + ",\n".join(json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in bank) + "\n]\n", "utf-8")
    tmp.replace(p)


def remember(spec: dict, p: Path | None = None, origin: str = "own") -> tuple[int, Counter]:
    """A person kept this page: it is a form from now on, with its variations. -> how many are new, why not the others."""
    p = p or home()
    bank = load(p)
    was = len(bank)
    forms, why = learn(spec, origin, keep_words=True)
    why += gate(forms, bank, look_at=load(HOUSE))
    save(bank, p)
    return len(bank) - was, why


def merge(other: Path, p: Path | None = None) -> tuple[int, Counter]:
    """Forms from another laptop. The file is somebody else's: every form is checked for words left in it, for its fields and by
    rendering, exactly like a new one; what it says about itself is not believed."""
    p, why, ok = p or home(), Counter(), []
    bank = load(p)
    was = len(bank)
    for f in json.loads(Path(other).read_text("utf-8")):
        s = f.get("slide") if isinstance(f, dict) else None
        if not isinstance(s, dict) or not isinstance(f.get("needs"), dict) or not isinstance(f.get("style"), dict) or set(f["style"]) - set(STYLE):
            why["not a form"] += 1
        elif leaks(s, {}) or '"src"' in json.dumps(s):
            why["words or pictures left in it"] += 1
        elif schema.validate({"meta": {"title": "t"}, "style": f["style"], "slides": [s]}):
            why["not valid"] += 1
        else:
            fid = hashlib.sha1(json.dumps([s, f["style"]], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
            zh, en, kind = (parts(s)[2], parts(s)[3], parts(s)[1]) if s.get("layout") == "canvas" else (said(s), said(s, "en"), kinds(s))
            ok.append({"id": fid, "parent": "shared:" + hashlib.sha1(str(f.get("parent")).encode()).hexdigest()[:10], "how": "shared", "zh": zh, "en": en, "kinds": kind,
                       "needs": {k: int(v) for k, v in f["needs"].items() if k in V.FAMILIES and isinstance(v, int)}, "style": f["style"], "slide": s})
    why += gate(ok, bank, look_at=load(HOUSE))
    save(bank, p)
    return len(bank) - was, why


def liked(taste: dict, fid: str, changed: float) -> dict:
    """One use of a form: 0 left as it was, 1 thrown away. Only its id and two numbers are kept; old uses fade."""
    if not 0 <= changed <= 1:
        raise ValueError("changed: 0 (left alone) to 1 (replaced)")
    kept, moved = taste.get(fid, (0, 0))
    fade = min(1.0, 19 / max(kept + moved, 1e-9))
    taste[fid] = [round(kept * fade + 1 - changed, 4), round(moved * fade + changed, 4)]
    return taste


def have(sets: dict[str, list[dict]], points: int = 0, figures: int = 0) -> dict[str, int]:
    """What the data can carry: {family: how many}."""
    out: dict[str, int] = {"points": points} if points else {}
    if figures:
        out["figures"] = figures
    for rows in sets.values():
        if len(rows) < 2:
            continue
        keys = list(rows[0])
        num = [k for k in keys[1:] if all(isinstance(r.get(k), (int, float)) for r in rows)]
        out["detail"] = max(out.get("detail", 0), len(rows))
        for k in keys[1:]:
            who = {str(r.get(k)) for r in rows}
            if num and k not in num and 2 <= len(who) <= 12:                      # the sites of a monthly table can be compared
                out["compare"] = max(out.get("compare", 0), len(who))
        if num:
            f = "trend" if V.TIME.match(str(rows[0][keys[0]])) else "compare"
            out[f] = max(out.get(f, 0), len({str(r[keys[0]]) for r in rows}))      # 4 sites in 6 months are 6 points in time, not 24
    return out


def fits(f: dict, got: dict[str, int]) -> bool:
    """Every part of the form has content of its kind, and enough of it: a table for eight rows is not filled with two."""
    return bool(f["needs"]) and all(got.get(k, 0) >= max(2, round(n * .5)) for k, n in f["needs"].items())


def pick(bank: list[dict], got: dict[str, int], n: int = 4, seed: int = 0, recent: list[str] = (), taste: dict | None = None, prefer: tuple = ()) -> list[dict]:
    """Forms the content can fill, drawn by the seed. Two of one parent never come together, nor two that look alike.
    What leans the draw: a form drawn for about as many parts as the data has, what this person kept, and the pages of the
    project's own samples (`prefer`: how their parents begin). One place in four is dealt without any of it, so new pages keep coming."""
    rng, taste = random.Random(f"forms:{seed}"), taste or {}
    ok = [f for f in bank if fits(f, got)]
    draw = {f["id"]: rng.betavariate(1 + taste.get(f["id"], (0, 0))[0], 1 + taste.get(f["id"], (0, 0))[1]) for f in ok}
    for f in ok:
        close = [min(got[k], v) / max(got[k], v) for k, v in f["needs"].items() if k not in ("figures", "detail") and got.get(k)]
        draw[f["id"]] *= .55 + .45 * (sum(close) / len(close) if close else 1)
        if prefer and str(f["parent"]).startswith(tuple(prefer)):
            draw[f["id"]] = 1 - (1 - draw[f["id"]]) * .45
    ok.sort(key=lambda f: (f["id"] in recent, -draw[f["id"]]))
    if n >= 4 and len(ok) > n:                              # the free place: any form that fits and is not known to be disliked
        free = [f for f in ok[n - 1:] if f["id"] not in recent and taste.get(f["id"], (0, 0))[1] <= taste.get(f["id"], (0, 0))[0]]
        if free:
            wild = rng.choice(free)
            ok = [*ok[:n - 1], wild, *(f for f in ok[n - 1:] if f is not wild)]
    out: list[dict] = []
    for f in ok:
        if len(out) == n:
            break
        if all(f["parent"] != g["parent"] and look.slide_distance(f["sig"], g["sig"]) >= look.CLEAR for g in out):
            out.append(f)
    return out


PLACED = """You fill in one finished page of a work presentation. Boxes, colours and places are fixed; you give the words and figures.
Language: LANG. Plain words, result first, no slogans, no long dashes.
Each line below is one box: its id, [left top width height, in % of the page], the most characters it holds (a Latin letter counts half) and what stood there: 字 for a character, 8 for a digit.
- Boxes in one row or column are of one kind: same sort of content, similar length. A box of mostly 8 takes a figure. TITLE takes the claim of the page as a full sentence with its figure.
- Use most of the room; never go over it. A box you cannot use: null.
- Every figure stands in the facts or is a plain sum, share or difference of them. Never invent one.
- PICTURE: say in 4 to 8 words which picture belongs there (what is on it), or null.
- A table: every row as a list of cells, same number of cells, fewer rows allowed. A chart: categories and series with one number per category.
JSON only: {"text": {"t3": ""}, "tables": {"g5": [["", ""]]}, "charts": {"c7": {"categories": [], "series": [{"name": "", "values": []}], "unit": ""}}}"""


def write_placed(f: dict, facts: str, ask, lang: str, rounds: int, find=None) -> tuple[dict, list[str]]:
    from . import kb_fill as K
    t, m = {"slide": f["slide"], "slots": K.slots_of(f["slide"])}, K.Masker(None)
    ok = K.Figures(facts)
    frames = {f"t{i}" for i, b in enumerate(f["slide"]["boxes"]) if b.get("role") == "picture"}
    lines = [re.sub(r"#", "8", x) for x in K.slot_lines(t, m).split("\n")]
    page = "Boxes:\n" + "\n".join(x.replace(" text [", " PICTURE [", 1) if x.split(" ")[0] in frames else x for x in lines) + f"\n\nFacts:\n{facts}"
    system, best, got = PLACED.replace("LANG", lang), None, {}
    for k in range(rounds + 1):
        again = "" if not k else f"Your answer:\n{json.dumps(got, ensure_ascii=False)}\n\nWrong, change only this and send all of it again:\n- " + "\n- ".join(best[1][:12]) + "\n\n"
        got = ask(system, again + page) or got
        s, bad = K.apply(t, got, lambda *_: None, m)
        bad += [f"the figure {x} is not in the data" for x in K.untraced(s, ok)]
        if best is None or len(bad) < len(best[1]):
            best = (s, bad)
        if not bad:
            break
    s, bad = best
    for b in s["boxes"]:                                 # what the writer left out holds only masks: an empty cell, and no table of nothing but masks
        for r in (b.get("table") or {}).get("rows", []):
            for c in r["cells"]:
                if c.get("t") and re.fullmatch(r"[字8x\W_]+", str(c["t"])) and re.search(r"字|xx", str(c["t"])):
                    c["t"] = ""
    s["boxes"] = [b for b in s["boxes"] if not b.get("table") or any(c.get("t") for r in b["table"]["rows"] for c in r["cells"])]
    for b in s["boxes"]:                                 # a picture somebody found, else the frame that says which one belongs there
        pic = find(b["text"], b["w"] * 16 / max(.01, b["h"] * 9)) if find and b.get("role") == "picture" else None
        if pic and pic.get("src") and pic.get("licence"):
            for k in ("text", "shape", "paras", "color", "size", "align", "valign", "fit_min"):
                b.pop(k, None)
            b["image"] = {"fit": "cover", **{k: pic[k] for k in ("src", "licence", "credit") if pic.get(k)}}
    kept = []                                            # a box whose figure is not proved is taken out, never shown
    for b in s["boxes"]:
        x = K.untraced({"boxes": [b]}, ok)
        if x and b.get("role") != "title":
            bad.append(f"taken out, not in the data: {', '.join(x)}")
        else:
            kept.append(b)
    s["boxes"] = kept
    return s, [b for b in bad if not b.endswith("is not in the data") or re.search(r"figure (\S+)", b)[1] in str(s.get("title"))]


def write(f: dict, facts: str, ask, sets: dict | None = None, brief: str = "", lang: str = "Simplified Chinese", rounds: int = 2, find=None, got: dict[str, int] | None = None, seed: int = 0) -> tuple[dict, list[str]]:
    """got: how many the data has (`have`): a form drawn for five that gets six is made for six first (fit.py). find(what, width / height) -> {src, licence, credit}: puts a picture in every frame of a PowerPoint page. None: the frames stay."""
    f = clean(f)
    if got:
        from .fit import fit
        f = fit(f, got, seed)
    left = [f"{k}: the data has {n}, this form shows {m}" for k, (m, n) in (f.get("short") or {}).items()]        # said, never dropped in silence
    if f["slide"].get("layout") == "canvas":
        s, bad = write_placed(f, facts + ("\n" + brief if brief else ""), ask, lang, rounds, find)
    else:
        s, bad = authored.write(f["slide"], facts, ask, sets, brief, lang, rounds, what=f["zh"] if lang.endswith("Chinese") else f["en"])
    return s, bad + left


# ---------------------------------------------------------------- command line

def read(p: Path, why: Counter | None = None) -> dict:
    """A finished deck as slides to learn from: JSON as it is (data bound), a PPTX page by page in place."""
    if p.suffix.lower() == ".pptx":
        spec, left = standing(p)
        if why is not None:
            why.update(left)
        return spec
    from .. import sources
    spec = json.loads(p.read_text("utf-8"))
    if not isinstance(spec, dict) or not isinstance(spec.get("slides"), list):
        raise FormError(f"{p.name}: no slides in it")
    spec = {k: v for k, v in spec.items() if k in ("kind", "meta", "style", "slides", "data")}
    return sources.resolve(spec, base_dir=p.parent)[0] if sources.wants(spec) else spec


def main(argv=None) -> int:
    a = list(argv if argv is not None else sys.argv[1:])
    to = Path(a.pop(a.index("--bank") + 1)) if "--bank" in a else None
    pics = Path(a.pop(a.index("--pictures") + 1)) if "--pictures" in a else None
    a = [x for x in a if x not in ("--bank", "--pictures")]
    if a[:1] in (["list"], ["count"]):
        bank = load(to) if to else load()
        if a[0] == "list":
            print("\n".join(f"{f['id']}  {f['zh']}" for f in bank))
        print(f"{len(bank)} forms from {len({f['parent'] for f in bank})} pages; {looks(bank)} clearly different looks")
        return 0
    if a[:1] == ["merge"] and len(a) == 2:
        n, why = merge(Path(a[1]), to)
        print(f"{n} new forms" + "".join(f"; {v} {k}" for k, v in why.most_common()))
        return 0
    if a[:1] == ["learn"] and len(a) > 1:
        to = to or home()
        bank, was = load(to), 0
        was = len(bank)
        for x in a[1:]:
            p = Path(x)
            try:
                left = Counter()
                forms, why = learn(read(p, left), (p.stem if p.stem != "golden" else p.parent.name) if to.resolve() == HOUSE else hashlib.sha1(p.read_bytes()).hexdigest()[:8], keep_words=to.resolve() == home().resolve())
            except (FormError, ValueError, OSError) as e:
                print(f"{p.name}: not learned, {str(e)[:160]}", file=sys.stderr)
                continue
            n = len(bank)
            why += left + gate(forms, bank, out_dir=pics, look_at=[] if to.resolve() == HOUSE else load(HOUSE))
            print(f"{p.name}: {len(bank) - n} new forms of {len(forms)} tried" + "".join(f"; {v} {k}" for k, v in why.most_common()), flush=True)
            save(bank, to)
        print(f"{len(bank)} forms in the bank, {len(bank) - was} new")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
