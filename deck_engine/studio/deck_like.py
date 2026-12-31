"""Make it like this deck: one finished PPTX teaches the format, your own papers and pictures fill it.

The sample may be a finished deck of somebody else (a poster set, a review) or an empty company form. Its slides are copied, so
backgrounds, frames, fonts and tables stay; its words, tables, photos, notes and author do not travel.

cut      code: every slide becomes slots. text (its looks, the room it has), table (rows to copy), photo (size, caption beside
         it). What repeats on most slides (logo, background, page frame) is left alone.
collect  the papers become numbered lines; the model collects facts from every part of them, each with its lines. A spreadsheet of
         300 rows is read to the end.
plan     the model gives every sample page a job for the new subject: use it once, leave it out, or add a page.
write    page by page: words for the text slots, rows for the tables, and for every photo slot one of: a picture of the person, a
         drawing from their facts (chart, flow, cards, table: native, editable), a marked frame that says which photo belongs there.
prove    code: a figure must stand in the facts it names. What does not fit its room or is not proved goes back once.
build    copy, fill, draw, check again: every approved line stands in the file, nothing of the sample's own content is left.

The model is the caller's ask(system, prompt, needed key) -> dict; this file calls none itself.
"""
from __future__ import annotations

import ast
import copy
import io
import json
import math
import os
import re
from dataclasses import dataclass, field

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Pt

from .. import visuals
from . import spend
from .cases.teach import _clean_package, _drop_dead_parts, _gone, _no_links
from .rows import rows_of

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
EMU = 12700
KINDS = ("person", "result", "work", "training", "award", "view", "plan", "open", "info")
CONFIRM = {"zh": "待确认", "en": "to be confirmed"}
GUIDE = re.compile(r"(X{2,}|x{2,}[-/ ]|\b(dd|mm|yy)[-/]|20xx|MMM|职责描述参考|Reference:|请(在此)?(填写|输入)|click to add|suggestive duration)", re.I)


BLANK = re.compile(r"[xX×]{2,}|[.…_]{2,}|待填|待补充|TBD|N/?A")


class DeckLikeError(ValueError):
    pass


# ------------------------------------------------------------------ measuring

def width(t: str, size: float) -> float:
    """Points a text takes on one line. CJK is one em; Latin about half."""
    return sum(size if ord(c) > 0x2E80 else size * (.3 if c in " .,:;|il'" else .62 if c.isupper() or c in "mw%" else .54) for c in t)


LINE = 1.32                         # line height of YaHei and Noto CJK over the size


def height(paras: list[tuple], w: float, gap: float = LINE) -> float:
    """paras: (text, size) or (text, size, line factor, points before and after, indent)."""
    tot = 0.0
    for t, z, *more in paras:
        n = max(1, -(-width(t, z) * 1.03 // max(w - (more[2] if len(more) > 2 else 0), z)))
        tot += n * z * gap * (more[0] if more else 1) + (more[1] if len(more) > 1 else 0)
    return tot


def _plain(t: str) -> str:
    return re.sub(r"\*\*", "", t)


HOW = re.compile(r"\s*（系统按 .+? 算出）\s*|\s*\(worked out: .+?\)\s*")


def _slide_text(t: str) -> str:
    """Drop the internal how-it-was-worked-out note; it must not appear on a slide."""
    return HOW.sub(" ", t or "").strip()


MARK = re.compile(r"内部资料|内部公开|机密|秘密|confidential|proprietary|restricted|internal use", re.I)


def _hold_frame(t: str) -> bool:
    """A sample footer or confidentiality mark stays on every rebuilt slide."""
    return bool(MARK.search(t or ""))


def _clip_title(t: str, n: int = 60) -> str:
    """Shorten a chart title at a word or clause, never in the middle of a word."""
    t = _slide_text(t)
    if len(t) <= n:
        return t
    cut = t[:n]
    for sep in (" ", "，", ",", "、", "：", ":"):
        i = cut.rfind(sep)
        if i > n // 2:
            return cut[:i].rstrip()
    return cut.rstrip()


# ------------------------------------------------------------------ cutting

@dataclass
class Slot:
    id: str
    kind: str                       # text | table | photo
    shape: object
    rect: tuple                     # x, y, w, h on the slide, points
    was: list = field(default_factory=list)
    looks: dict = field(default_factory=dict)
    order: list = field(default_factory=list)      # look of each paragraph of the sample
    room: float = 0                 # points of height the words may take
    cap: int = 0                    # characters that fit at the size of the sample
    near: str = ""
    guide: bool = False
    parts: list = field(default_factory=list)       # a wall or a diagram: the shapes that go when it is filled
    vertical: bool = False
    airs: dict = field(default_factory=dict)        # table: line spacing of each row of the sample
    trim: float = 0                 # narrower than its box, because a logo stands in the corner
    scale: float = 1                # the sample's own shrink on overflow
    wide: float = 0                 # points until the next thing on the right
    least: float = 9                # points: no text of this box is set smaller
    head: bool = False              # another box with words of its own lies on it: its words stay above that box
    at: int = 0                     # which shape of the slide it is, counted through the groups


def _all(shapes, m=(1, 0, 1, 0)):
    """Every leaf shape with its place on the slide; groups are scaled the way PowerPoint does."""
    for x in shapes:
        if x.shape_type == 6:
            xf = x._element.grpSpPr.find(A + "xfrm")
            if xf is None or xf.find(A + "chExt") is None:
                yield from _all(x.shapes, m)
                continue
            o, e, co, ce = (xf.find(A + n) for n in ("off", "ext", "chOff", "chExt"))
            sx, sy = int(e.get("cx")) / max(1, int(ce.get("cx"))), int(e.get("cy")) / max(1, int(ce.get("cy")))
            yield from _all(x.shapes, (m[0] * sx, m[1] + m[0] * (int(o.get("x")) - int(co.get("x")) * sx), m[2] * sy, m[3] + m[2] * (int(o.get("y")) - int(co.get("y")) * sy)))
        else:
            l, t, w, h = (v or 0 for v in (x.left, x.top, x.width, x.height))
            yield x, ((m[0] * l + m[1]) / EMU, (m[2] * t + m[3]) / EMU, m[0] * w / EMU, m[2] * h / EMU)


def _size(p, frame, default: float) -> float:
    for r in p.runs:
        if r.font.size:
            return r.font.size.pt
    for el in (p._p.find(A + "pPr"),):
        d = el.find(A + "defRPr") if el is not None else None
        if d is not None and d.get("sz"):
            return int(d.get("sz")) / 100
    e = p._p.find(A + "endParaRPr")
    if e is not None and e.get("sz"):
        return int(e.get("sz")) / 100
    lvl = p._p.find(A + "pPr")
    n = int(lvl.get("lvl", 0)) + 1 if lvl is not None else 1
    ls = frame._txBody.find(f"{A}lstStyle/{A}lvl{n}pPr/{A}defRPr")
    return int(ls.get("sz")) / 100 if ls is not None and ls.get("sz") else default


def _air(p, frame) -> tuple[float, float, float]:
    """(line factor, points before and after, indent) of a paragraph."""
    lvl = p._p.find(A + "pPr")
    n = int(lvl.get("lvl", 0)) + 1 if lvl is not None else 1
    k, extra, ind = 1.0, 0.0, 0.0
    for el in (frame._txBody.find(f"{A}lstStyle/{A}lvl{n}pPr"), lvl):
        if el is None:
            continue
        ind = int(el.get("marL")) / EMU if el.get("marL") else ind
        a = el.find(f"{A}lnSpc/{A}spcPct")
        if a is not None:
            k = int(a.get("val")) / 100000
        a = el.find(f"{A}lnSpc/{A}spcPts")
        if a is not None:
            k = int(a.get("val")) / 100 / (LINE * max(6, _size(p, frame, 18)))
        for tag in ("spcBef", "spcAft"):
            a = el.find(f"{A}{tag}/{A}spcPts")
            extra += int(a.get("val")) / 100 if a is not None else 0
    return k, extra, ind


def _marked(p) -> str:
    """The words of a paragraph with its bold lead-in as **x**, when only a part is bold."""
    rs = [(r.text, bool(r.font.bold)) for r in p.runs if r.text]
    if not rs or len({b for t, b in rs if t.strip()}) < 2:
        return "".join(t for t, _ in rs)
    return re.sub(r"\*\*\*\*", "", "".join(f"**{t}**" if b and t.strip() else t for t, b in rs))


def _look(p, size: float) -> tuple:
    pr = p._p.find(A + "pPr")
    dot = pr is not None and any(pr.find(A + n) is not None for n in ("buChar", "buAutoNum", "buBlip"))
    first = next((r for r in p.runs if r.text.strip()), None)
    c = first._r.find(f"{A}rPr/{A}solidFill") if first is not None else None
    return (int(pr.get("lvl", 0)) if pr is not None else 0, dot, bool(first is not None and first.font.bold), size, etree.tostring(c[0])[-60:] if c is not None and len(c) else b"")


def _right(rect, others, end) -> float:
    """Width from the left edge of a box to the next thing beside it."""
    x, y, w, h = rect
    beside = [o[0] for o in others if o[0] > x + min(w * .5, 12) and o[0] >= x + w - max(6, w * .15) and min(y + h, o[1] + o[3]) - max(y, o[1]) > min(h, o[3]) * .3]
    return max(w, min(beside + [end]) - x - 3)


def _free(rect, others, H) -> float:
    """Empty height under a box: until the next shape that stands under it."""
    x, y, w, h = rect
    below = [o[1] for o in others if o[1] >= y + h - 2 and o[0] < x + w - 4 and o[0] + o[2] > x + 4]
    return max(0.0, min(below + [H * .985]) - (y + h))


def _side(frame) -> str:
    pr, up = frame.paragraphs[0]._p.find(A + "pPr"), frame._txBody.find(f"{A}lstStyle/{A}lvl1pPr")
    return (pr.get("algn") if pr is not None else None) or (up.get("algn") if up is not None else None) or "l"


class Sample:
    def __init__(self, blob: bytes):
        try:
            self.prs = Presentation(io.BytesIO(blob))
        except Exception:
            raise DeckLikeError("this is not a PowerPoint file (.pptx). Save an old .ppt as .pptx first") from None
        if not len(self.prs.slides):
            raise DeckLikeError("this deck has no slides")
        self.W, self.H = self.prs.slide_width / EMU, self.prs.slide_height / EMU
        self.pages, self.slots = [], {}
        seen: dict = {}
        flat = [[(s, r) for s, r in _all(sl.shapes)] for sl in self.prs.slides]
        for page in flat:
            for k in {self._sign(s, r) for s, r in page} - {None}:
                seen[k] = seen.get(k, 0) + 1
        frame = {k for k, n in seen.items() if n >= max(3, len(flat) * .5)} if len(flat) > 3 else set()
        for page in flat:
            for s, r in page:
                t = s.text_frame.text.strip() if s.has_text_frame else ""
                if t and MARK.search(t) and r[1] > self.H * .82:
                    k = self._sign(s, r)
                    if k:
                        frame.add(k)
        self.frame = {f"F{i}": t for i, t in enumerate(dict.fromkeys(k[1] for k in seen if k in frame and k[0] == "text" and len(k[1]) > 3), 1)}      # the same line on most pages
        # pictures of the layout and the master (a logo in the corner) are not on the slide, but words must not run into them
        self.under = [[q for y in (sl.slide_layout, sl.slide_layout.slide_master) for x, q in _all(y.shapes) if x.shape_type == 13 and q[2] * q[3] < self.W * self.H * .1] for sl in self.prs.slides]
        for n, page in enumerate(flat, 1):
            self.pages.append(self._page(n, page, frame))

    def _sign(self, s, r):
        """The same thing in the same place on many pages is the frame of the deck."""
        place = tuple(round(v / 6) for v in r)
        if s.shape_type == 13:
            try:
                return ("pic", s.image.sha1, place)
            except Exception:
                return None
        if s.has_text_frame and s.text_frame.text.strip():
            return ("text", s.text_frame.text.strip()[:80], place)
        return None

    def _page(self, n: int, page: list, frame: set) -> dict:
        spot = {id(s): i for i, (s, _) in enumerate(page)}
        slots, rects = [], [r for s, r in page if not (r[2] > self.W * .9 and r[3] > self.H * .9)]
        texts = [(s, r) for s, r in page if s.has_text_frame and s.text_frame.text.strip()]
        boxes = [(s, r) for s, r in page if s.shape_type != 13 and not getattr(s, "has_table", False) and r[2] * r[3] < self.W * self.H * .5 and r[3] > self.H * .02 and self._filled(s)]
        pics, small, number = 0, [], None
        nums = {s.text_frame.text.strip() for s, _ in texts}
        order = {str(i) for i in range(1, 30) if all(str(k) in nums for k in range(1, max(i, 3) + 1))}      # 1, 2, 3 on one page are steps; a lone 6 is a figure
        for s, r in page:
            if self._sign(s, r) in frame or r[1] > self.H or r[0] > self.W or r[1] + r[3] < 0 or r[0] + r[2] < 0:      # the frame of the deck, or parked beside the page
                continue
            sid = f"{'g' if getattr(s, 'has_table', False) else 't'}{len(self.slots) + 1}"
            if getattr(s, "has_table", False) and s.has_table:
                slot = Slot(sid, "table", s, r, was=[self._row(row) for row in s.table.rows], room=max(r[3], min(r[3] + _free(r, [o for o in rects if o is not r], self.H), (self.H * .87 if self.W > self.H else self.H * .97) - r[1])))
                slot.room = max(slot.room * .8, min(slot.room, self.H * .965 - r[1]))      # a sample that runs to the very edge is no reason to do the same
                slot.airs = {i: max([_air(p, c.text_frame)[0] for c in row.cells for p in c.text_frame.paragraphs] or [1]) for i, row in enumerate(s.table.rows)}
                slot.looks = {i: round(min([_size(p, c.text_frame, 12) for p in c.text_frame.paragraphs] or [12]), 1) for i, row in enumerate(s.table.rows) for c in list(row.cells)[:1]}
            elif s.has_text_frame and s.text_frame.text.strip():
                t = s.text_frame.text.strip()
                if t in (str(n), f"{n:02d}") and r[1] > self.H * .88:        # a page number typed by hand
                    number = spot[id(s)]
                    continue
                if re.fullmatch(r"[\W_]{0,3}|[A-Z]|0\d", t) or t in order:         # 01, >, S: belongs to the drawing
                    continue
                hold = [q for o, q in boxes if o is not s and q[0] - 6 <= r[0] + r[2] / 2 <= q[0] + q[2] + 6 and q[1] - 4 <= r[1] + min(r[3], q[3]) / 3 <= q[1] + q[3] and q[2] * q[3] > r[2] * min(r[3], q[3]) * .5]
                slot = self._text(sid, s, r, rects, pics=[q for o, q in page if o.shape_type == 13 and q[2] * q[3] < self.W * self.H * .1] + self.under[n - 1], hold=min(hold, key=lambda q: q[2] * q[3], default=None))
            elif s.shape_type == 13 and r[2] * r[3] > self.W * self.H * .004 and not (r[2] > self.W * .9 and r[3] > self.H * .6):
                if min(r[2], r[3]) < min(self.W, self.H) * .06:
                    small.append((spot[id(s)], r))
                    continue
                pics += 1
                near = sorted(((abs(o[1] - r[1] - r[3]) if o[1] > r[1] + r[3] / 2 else abs(o[1] - r[1])) + abs(o[0] + o[2] / 2 - r[0] - r[2] / 2) / 4, x.text_frame.text.strip()[:40]) for x, o in texts)
                slot = Slot(sid.replace("t", "p"), "photo", s, r, near=near[0][1] if near and near[0][0] < self.H * .06 else "")
            elif getattr(s, "has_chart", False) and s.has_chart:
                slot = self._chart(sid.replace("t", "c"), s, r)
                slot.parts = [spot[id(o)] for o, q in page if o is not s and q[2] * q[3] < r[2] * r[3] * .5 and r[0] <= q[0] + q[2] / 2 <= r[0] + r[2] and r[1] <= q[1] + q[3] / 2 <= r[1] + r[3] and self._sign(o, q) not in frame]
            elif s._element.tag.endswith("}graphicFrame"):              # SmartArt or an embedded object: its words cannot be changed one by one
                slot = Slot(sid.replace("t", "p"), "photo", s, r, near="diagram")
            else:
                if s.shape_type == 13 and r[2] * r[3] <= self.W * self.H * .004:
                    small.append((spot[id(s)], r))
                continue
            slot.at = spot[id(s)]
            slots.append(slot)
            self.slots[slot.id] = slot
        over = {i for x in slots if x.kind == "chart" for i in x.parts}      # legends, notes and lines drawn over a chart belong to its old numbers
        slots = self._join([x for x in slots if x.at not in over], page, spot, small)
        slots.sort(key=lambda x: (round(x.rect[1] / (self.H * .02)), x.rect[0]))
        empty = any(x.kind == "table" and sum(not any(q["c"]) for q in x.was) >= 3 for x in slots)
        title = max((x for x in slots if x.kind == "text" and x.rect[1] < self.H * .45), key=lambda x: (max(v["size"] for v in x.looks.values()), -x.rect[1]), default=None)
        for x in slots:                                 # the text beside the empty table of a form says how to fill it
            if empty and x.kind == "text" and x is not title and len("".join(x.was)) > 60:
                x.guide = True
        from . import same_map
        top = lambda x: int(x.shape.text_frame._txBody.find(A + "bodyPr").get("tIns", 45720)) / EMU if x.shape is not None and x.shape.has_text_frame else 4      # noqa: E731
        return {"n": n, "slots": slots, "title": title.id if title else None, "photos": pics, "number": number, "map": same_map.kin(slots, top)}

    @staticmethod
    def _chart(sid, s, r) -> "Slot":
        c = s.chart
        out = Slot(sid, "chart", s, r)
        try:
            ser = [q for p in c.plots for q in p.series]
            hidden = any(q._element.find(f"{C}spPr/{A}noFill") is not None for q in ser)
            kind = str(c.chart_type).split(" ")[0].split(".")[-1].lower()
            out.looks = {"type": kind, "labels": [str(x) for x in c.plots[0].categories][:40], "series": [str(q.name or "") for q in ser], "plain": len(c.plots) == 1 and not hidden and len(ser) < 8 and bool(re.match(r"bar|column|line|pie|doughnut|area", kind))}
        except Exception:                           # a chart type the library does not read
            out.looks = {"type": "other", "labels": [], "series": [], "plain": False}
        return out

    @staticmethod
    def _filled(s) -> bool:
        sp = s._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}spPr")
        if sp is None:
            return False
        ln = sp.find(A + "ln")
        return any(sp.find(A + n) is not None for n in ("solidFill", "gradFill", "blipFill", "pattFill")) or s._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}style") is not None or ln is not None and ln.find(A + "solidFill") is not None

    def _join(self, slots: list, page: list, spot: dict, small: list) -> list:
        """Three or more photos side by side are one wall, and a drawing of small labelled boxes with connectors is one diagram:
        new content rarely has the same number of photos or boxes. Labels that lie on them go with them."""
        def union(rs):
            x, y = min(r[0] for r in rs), min(r[1] for r in rs)
            return x, y, max(r[0] + r[2] for r in rs) - x, max(r[1] + r[3] for r in rs) - y

        def inside(a, b, m=0.0):
            cx, cy = a[0] + a[2] / 2, a[1] + a[3] / 2
            return b[0] - m <= cx <= b[0] + b[2] + m and b[1] - m <= cy <= b[1] + b[3] + m
        photos, groups, m = [x for x in slots if x.kind == "photo"], [], min(self.W, self.H) * .022
        for x in photos:
            near = [g for g in groups if any(x.rect[0] < q.rect[0] + q.rect[2] + m and q.rect[0] < x.rect[0] + x.rect[2] + m and x.rect[1] < q.rect[1] + q.rect[3] + m and q.rect[1] < x.rect[1] + x.rect[3] + m for q in g)]
            for g in near:
                groups.remove(g)
            groups.append([x] + [q for g in near for q in g])
        for g in groups:
            r = union([x.rect[:4] for x in g])
            first = g[0]
            if len(g) > 2:
                on = [x for x in slots if x.kind == "text" and inside(x.rect, r)]
                first.kind, first.rect, first.parts = "wall", r, [x.at for x in g + on]
                first.was = [t for x in on for t in x.was]
                slots = [x for x in slots if x not in g[1:] and x not in on]
            # the small pictures of a legend belong to the picture they stand beside
            first.parts += [i for i, q in small if inside(q, r, self.W * .08)]
            if self._big(r):
                first.parts += [spot[id(s)] for s, q in page if s.has_text_frame and q[2] * q[3] < r[2] * r[3] * .02 and inside(q, r, self.W * .08) and spot[id(s)] not in first.parts and not inside(q, r)]
                gone = set(first.parts)
                slots = [x for x in slots if x is first or x.at not in gone]
        lines = [(spot[id(s)], r) for s, r in page if s.shape_type == 9 or s._element.tag.endswith("}cxnSp")]
        little = [x for x in slots if x.kind == "text" and x.rect[2] < self.W * .3 and x.rect[3] < self.H * .08 and len("".join(x.was)) < 40 and self._filled(x.shape)]
        if len(little) > 5 and len(lines) > 4:
            r = union([x.rect[:4] for x in little])
            if len([1 for _, q in lines if inside(q, r, 8)]) > 4 and r[3] < self.H * .4:
                on = [x for x in slots if x.kind == "text" and inside(x.rect, r, 4)]
                first = little[0]
                first.kind, first.was, first.rect = "diagram", [t for x in on for t in x.was], r
                first.parts = [x.at for x in on] + [i for i, q in lines if inside(q, r, 12)]
                slots = [x for x in slots if x is first or x not in on]
        return slots

    def _big(self, r) -> bool:
        return r[2] * r[3] > self.W * self.H * .1

    def _row(self, row) -> dict:
        cells = list(row.cells)
        return {"c": [("" if c.is_spanned else re.sub(r"\s*\n\s*", " / ", c.text).strip()) for c in cells], "open": [not c.is_spanned for c in cells]}

    def _text(self, sid, s, r, rects, hold=None, pics=()) -> Slot:
        out = Slot(sid, "text", s, r, guide=bool(GUIDE.search(s.text_frame.text)))
        base = 28 if s.is_placeholder and "TITLE" in str(s.placeholder_format.type) else 18
        names, tall = {}, []
        fit = s.text_frame._txBody.find(f"{A}bodyPr/{A}normAutofit")
        out.scale = int(fit.get("fontScale", 100000)) / 100000 if fit is not None else 1
        for p in s.text_frame.paragraphs:
            t = _marked(p).strip()
            if not t:
                continue
            size = _size(p, s.text_frame, base) * out.scale
            air = _air(p, s.text_frame)
            k = _look(p, size)
            if k not in names:
                names[k] = "abcdefghijkl"[min(len(names), 11)]
                out.looks[names[k]] = {"el": p._p, "size": size, "bullet": k[1], "air": air}
            out.was.append(t)
            out.order.append(names[k])
            tall.append((_plain(t), size, *air))
        body = s.text_frame._txBody.find(A + "bodyPr")
        self_w = r[2] - (int(body.get("lIns", 91440)) + int(body.get("rIns", 91440))) / EMU
        others = [o for o in rects if o is not r]
        out.wide = _right(r, others, hold[0] + hold[2] - min(14, max(3, r[0] - hold[0])) if hold and hold[0] + hold[2] > r[0] + 30 else self.W * .97)
        if body.get("wrap") == "none":
            self_w = out.wide if _side(s.text_frame) == "l" else max(self_w, r[2])
        if body.get("vert") in ("eaVert", "vert", "vert270", "wordArtVertRtl"):
            self_w, out.vertical = r[3] - 8, True
        if hold:
            self_w = min(self_w, hold[0] + hold[2] - r[0] - 4) if hold[0] + hold[2] > r[0] + 30 else self_w
        logo = min((q[0] for q in pics if q[0] > r[0] + r[2] * .5 and q[0] < r[0] + r[2] and q[1] < r[1] + r[3] and q[1] + q[3] > r[1] and q[2] * q[3] < r[2] * r[3]), default=0)
        top = min((q[1] for q in pics if q[0] == logo), default=0)
        if logo and not out.vertical and _side(s.text_frame) in ("l", "just") and logo - r[0] - 8 < self_w and top < r[1] + min(r[3], height(tall, max(20, self_w)) * 1.05):      # a logo stands in the corner of the box: the words stop before it
            self_w = out.trim = logo - r[0] - 8
        out.rect = (*r, max(20, self_w))
        need = height(tall, out.rect[4])
        if hold:                                        # it lies on a card: the card is its room, however long the sample's text ran
            out.room = max(min(r[3], hold[1] + hold[3] - r[1]), min(hold[1] + hold[3] - r[1] - 4, r[3] + _free(r, others, self.H) * .95))
        else:
            out.room = max(r[3], min(need, r[3] * 1.6)) + (0 if self._filled(s) else _free(r, [o for o in rects if o is not r], self.H) * .6)
        z = max(set(q[1] for q in tall), key=[q[1] for q in tall].count)
        k = max(1, sum(q[2] for q in tall) / len(tall))
        ind = sum(q[4] for q in tall) / len(tall)
        out.cap = max(4, int(int((out.rect[4] - ind) // z) * max(1, int((out.room - sum(q[3] for q in tall)) // (z * LINE * k))) * .92))
        if not hold:                                    # what the words may take when they are placed ends at the next shape
            gap = _free(r, [o for o in rects if o is not r], self.H)
            out.room = max(r[3], min(out.room, r[3] + gap * .95))
        n0 = len(_plain(out.was[0]))
        blank = all(BLANK.fullmatch(_plain(t).strip()) or re.search(r"(?<![a-z])x{2,}(?![a-z])", t, re.I) for t in out.was[-1:])       # "xx", alone or in a title, stands for whatever fits the box
        if len(tall) == 1 and not blank and (need <= z * LINE * 1.2 * k or n0 < 14 and r[3] < z * LINE * 1.9):      # a one-line label stays one line, and about as long
            out.cap = max(n0, min(int(out.rect[4] // z), int(n0 * 1.2)))
            out.room = z * LINE * 1.1 * k + tall[0][3]
            out.rect = (*out.rect[:4], max(out.rect[4], width(_plain(out.was[0]), z) * 1.04))
        return out

    def outline(self, page: dict) -> list[dict]:
        out = []
        for x in page["slots"]:
            d = {"id": x.id, "kind": x.kind, "at": [round(x.rect[0] / self.W, 2), round(x.rect[1] / self.H, 2)]}
            if x.kind == "text":
                d["was"] = [f"[{k}] {t[:160]}" for k, t in zip(x.order, x.was)]
                d["max_chars"] = x.cap
                if x.id == page["title"]:
                    d["title"] = True
                    d["role"] = "title"
                elif _kpi_slot(x):
                    d["role"] = "kpi"
                elif x.cap and x.cap < 24:
                    d["role"] = "label"
                elif x.rect[1] < self.H * 0.18:
                    d["role"] = "kicker"
                else:
                    d["role"] = "body"
                if x.guide:
                    d["instructions"] = True
            elif x.kind == "table":
                d["rows"] = [{"row": i, "c": [c[:80] if o else None for c, o in zip(r["c"], r["open"])]} for i, r in enumerate(x.was)]
                d["fits_rows"] = max(len(x.was), int(x.room // 30))
            elif x.kind == "chart":
                d.update(type=x.looks["type"], was={"labels": x.looks["labels"][:12], "series": x.looks["series"][:8]} if x.looks["plain"] else {"labels": x.looks["labels"][:12]})
                if not x.looks["plain"]:
                    d["redraw"] = True
                d["size"] = f"{round(x.rect[2] / self.W * 100)}% x {round(x.rect[3] / self.H * 100)}% of the page"
            else:
                if x.was:
                    d["was"] = " / ".join(x.was)[:200]
                z = 22 if self.H > self.W * 1.2 else 12
                d["words"] = f"a drawing here has room for about {max(20, round(x.rect[2] * x.rect[3] / (z * z * 3.4) / 10) * 10)} characters: use most of it"
                d["size"] = f"{round(x.rect[2] / self.W * 100)}% x {round(x.rect[3] / self.H * 100)}% of the page, width/height {x.rect[2] / max(1, x.rect[3]):.1f}"
                if page["n"] == 1 and x.kind == "photo" and x.rect[3] > x.rect[2] * 1.1:
                    d["portrait"] = True
                if x.near:
                    d["caption"] = x.near
            out.append(d)
        from .learnkit import hook as LK
        return LK.after_outline(out)


def learn(blob: bytes, name: str = "") -> dict:
    s = Sample(blob)
    k = [x.kind for x in s.slots.values()]
    return {"name": re.sub(r"\.pptx$", "", name, flags=re.I)[:80] or "sample", "pages": len(s.pages), "shape": "tall" if s.H > s.W * 1.2 else "wide",
            "form": sum(x.guide for x in s.slots.values()) >= 3 or sum(not any(r["c"]) for x in s.slots.values() if x.kind == "table" for r in x.was) >= 6,
            "counts": {"texts": k.count("text"), "tables": k.count("table"), "photos": k.count("photo") + k.count("wall") + k.count("diagram"), "charts": k.count("chart")},
            "titles": [" ".join(s.slots[p["title"]].was)[:60] if p["title"] else "" for p in s.pages]}


# ------------------------------------------------------------------ what the model is told

COLLECT = """You read somebody's papers line by line and collect the facts a presentation needs. Lines are numbered L1, L2 ...
Subject of the presentation: SUBJECT
Types: person (names, ids, roles, department, school), result (what came out, with its figures), work (what was done, for whom, how), training (course, dates, score), award (honour, praise, with who gave it), view (feedback, lesson, reflection), plan (next step with its measure or date), open (not settled, not known), info (anything else the subject needs).
One item per thing, in one or two full sentences a stranger understands. Keep figures, names, units and dates exactly as they stand; put the date in "when". Say so when it is an estimate, a plan or not finished. The same thing told twice in the papers is one item with all its lines. Leave out small admin (tickets, hotels, forms) unless the subject needs it.
JSON only: {"items": [{"type": "", "text": "", "when": "", "src": ["L3"]}]}"""

PLAN = """You plan a new presentation that uses the pages of a sample deck. The sample gives the FORMAT and the kind of page; its subject and words belong to somebody else and never appear.
Language: LANG.
You get the request, the pages of the sample, the collected facts (H1, H2 ...) and the pictures the person has (P1, P2 ...).
RULES
- Keep the order and the purpose of the sample's pages where the new subject has something for them. "like" is a sample page number 1..N only. Each sample page is used at most once, or left out when the facts have nothing for it. Do not invent page numbers of your own. A form of the company (instructions, empty tables) keeps every page and its headings.
- Stay within the sample's page count. "new": true is a page the sample does not have; at most EXTRA of them, and only when the request asks for more pages. Merge overflow onto an existing page instead of adding one.
- A last page that only says thank you stays as it is: give it "facts": []. Every other page needs facts, or it is left out.
- One message per page: "point" is a full sentence with the strongest figure. No fact on two pages, except the one line summary.
- "facts": all facts the page should use, the strongest first. Give every page enough to be full. Every award, every result with a figure and every project has a page.
- "pics": pictures that belong to the message of that page. A real picture beats a drawing: give every picture that proves or shows something a page; a picture is used once.
- Honest: a plan is a plan, an estimate is an estimate, a failed first try is said the way the papers say it or left out, never hidden behind "all passed at once".
- "frame": lines that stand on most pages of the sample (F1, F2 ...). A label that is true for any subject stays: null. A line about the old subject (source, project, period, author, team) gets new words from the facts, or "" to take it off.
"asks": at most 6 things only the person knows and the presentation needs (a photo, a date, a name).
JSON only: {"story": "", "frame": {"F1": null}, "pages": [{"like": 1, "new": false, "title": "", "point": "", "facts": ["H1"], "pics": ["P1"]}], "asks": [""]}"""

WRITE = """You fill one page of a new presentation. The page is copied from a sample: background, frames and fonts stay, you give the words and choose what goes where a photo was. The sample's own content belongs to somebody else and never appears.
Language: LANG. Write well inside this format: the sample's structure, boxes and chart kinds stay; wording, emphasis and composition inside those boxes are yours. The result before the activity, figures where the facts have them. No slogans, no long dashes, no padding with leftover facts. Empty is better than unrelated.
You get the page's job, its slots, the facts it may use (H1 ...) and the pictures (P1 ...).
"slots": answer EVERY slot id once.
- text: a JSON array of {"look": "a", "text": "", "src": ["H1"]} objects, never a string, never a string that contains that array. "was" shows the sample's lines with their look in brackets: choose the look by its role (heading, bullet, body). "**x**" makes x bold, as in the sample. Do not type bullets that the look has. Use the room the sample gives; do not pad. A slot marked "instructions" tells you what the form wants: answer it, never repeat it.
  {"keep": true} only for a short general heading that is still true for the new subject word by word. Never keep a title or sentence that names the sample's own subject. {"drop": true} when the new page needs no such text.
  A figure keeps the words the facts give it. A year or season alone is not a KPI figure.
- table: a list of {"like": 2, "c": ["", ...], "src": ["H4"]}: "like" is the row of the sample whose form it takes; null in c where the sample shows null. Header rows: {"like": 0, "keep": true}. Cite the facts; the engine fills cells from those facts. Do not leave a header with no data rows.
  Only what the facts say goes into a cell. A cell that somebody else fills in (review, comment, signature) and a value nobody asks about (hours) stay "". Do not print CONFIRM, "Not in the papers" or "Not specified" on the page; list those gaps in asks. Header rows: rewrite the sample's header words into LANG.
- chart: {"labels": ["Jan", ...], "series": [{"name": "", "values": [0]}], "title": "what and in which unit", "src": ["H3"]}: new numbers for the same kind of chart, one value per label, every value in the facts. A chart marked "redraw" cannot take new numbers: {"draw": BLOCK, "src": []} instead. {"drop": true} when the facts have no such numbers. The text beside a chart says what the new numbers show.
  Dropping a chart or a large photo leaves an empty panel on the page: give a drawing instead whenever the facts have one.
- photo or diagram: one of
  {"pic": "P1"} first choice when a picture is listed for this page
  {"draw": BLOCK, "src": ["H2"]} something true and useful drawn from the facts; think of the shape of the slot
  {"need": "which photo belongs here, in 4 to 12 characters"} when only a real photo will do and the person has none here (portrait, team photo, certificate)
  {"drop": true} when the page is better without it
  A slot marked "portrait" shows the person: {"need"} unless the person has a portrait here.
- wall: the place where the sample had many photos side by side: {"items": [ ... ]} with 1 to 6 of the four forms above (pic, draw, need), laid out side by side; mix them, at most 2 of them "need", prefer drawings with real figures.
BLOCK, one of (use the fields exactly as shown, choose the one that fits what the facts say, not the first one)
FORMS
A drawing with much room and few words looks empty: whole sentences in cards and steps, 4 to 6 items, a table with 3 or more columns.
"add": blocks (each with "src" and a "head", or {"pic": "P2", "head": ""}) for the empty part of a body page under the last slot, FREE; [] on a cover, and [] when the sample has no such part. A "new" page has only a title slot: give it 2 to 4 blocks that fill it.
"notes": what the speaker says, 2 to 4 sentences.
Every text, row and block names its facts in src. Every figure stands in those facts.
A goal, a plan or a date to come is never written as done: "pass the exam by May" is not "exam passed".
Never add a currency, unit or country code the facts do not name.
JSON only: {"slots": {"t3": [], "g5": [], "p7": {}}, "add": [], "notes": ""}"""


FORMS = ("tiles", "column", "hbar", "line", "donut", "timeline", "roadmap", "swimlane", "decision", "org", "fishbone", "versus", "layers", "matrix", "marks", "cards", "icons", "table", "process")


def together(fn, items: list) -> list:
    """The questions that do not depend on each other go out side by side (DECK_STUDIO_PARALLEL, 3)."""
    n = max(1, min(8, int(os.environ.get("DECK_STUDIO_PARALLEL") or 3)))
    if n == 1 or len(items) < 2:
        return [fn(x) for x in items]
    with spend.Pool(n) as pool:
        return list(pool.map(fn, items))


def collect(lines: dict[str, str], subject: str, ask, log=lambda t: None, part: int = 14_000) -> list[dict]:
    parts, cur, size = [], [], 0
    for i, t in lines.items():
        cur.append(i)
        size += len(t)
        if size > part:
            parts.append(cur)
            cur, size = cur[-3:], 0
    if size or not parts:
        parts.append(cur)
    out, seen = [], set()
    done = [0]

    def read(p):
        got = ask(COLLECT.replace("SUBJECT", subject[:400] or "a presentation"), "\n".join(f"{i} {lines[i]}" for i in p), "items").get("items") or []
        done[0] += 1
        log(f"read {done[0]} of {len(parts)} parts")
        return got
    log(f"reading {len(parts)} part(s)")
    for got in together(read, parts):
        for x in got:
            src = [s for s in (x.get("src") or []) if s in lines] if isinstance(x, dict) else []
            t = str(x.get("text") or "").strip() if src else ""
            if t and (key := (src[0], re.sub(r"\W", "", t)[:20])) not in seen:
                seen.add(key)
                out.append({"id": f"H{len(out) + 1}", "type": x.get("type") if x.get("type") in KINDS else "info", "text": t, "when": str(x.get("when") or ""), "src": src})
    return out


SUMS = """You check whether readers of a document miss figures that the papers do not state but that follow from them: a total, a price with tax, a difference, a share, a rate, how much is short. Subject: SUBJECT
You get the facts. Give at most 10 results, only those a decision needs. Bring offers to the same basis before you compare them.
"expr": plain arithmetic with the figures exactly as they stand in the facts you name: + - * / ( ). A tax rate of 13% is (1 + 13/100). No other number.
"text": one sentence with {x} where the result goes, its unit, and what it covers.
"decimals": 0 to 2. Nothing to work out: {"items": []}.
JSON only: {"items": [{"text": "", "expr": "24*38600", "decimals": 0, "src": ["H3"]}]}"""


def worked(expr: str, known: set[str]) -> float | None:
    """The value of plain arithmetic whose every number is known. None for anything else."""
    ops = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}

    def go(n):
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.Constant) and type(n.value) in (int, float) and (_num(n.value).lstrip("0") or "0") in known | {"1", "100"}:
            return n.value
        raise ValueError
    try:
        return go(ast.parse(expr.replace(",", "").replace("×", "*").replace("÷", "/").strip(), mode="eval").body) if len(expr) < 200 else None
    except (ValueError, SyntaxError, ZeroDivisionError, RecursionError, OverflowError):
        return None


def derive(facts: list[dict], subject: str, ask) -> list[dict]:
    """Facts worked out from facts by code; the model only says which sum. The way it was worked out stands in the text."""
    if sum(len(_figs(f["text"])) for f in facts) < 6:
        return []
    had, out = {f["id"]: f for f in facts}, []
    got = ask(SUMS.replace("SUBJECT", subject[:400]), "\n".join(f"{f['id']} {f['text']}" for f in facts)[:24_000], "items").get("items") or []
    for x in got[:10]:
        src = [s for s in x.get("src") or [] if s in had] if isinstance(x, dict) else []
        expr, text = str(x.get("expr") or "") if src else "", str(x.get("text") or "") if src else ""
        v = worked(expr, set().union(*(_figs(had[s]["text"]) for s in src))) if src else None
        if v is None or "{x}" not in text or not re.search(r"[-+*/]", expr) or _figs(text.replace("{x}", "")) - set().union(*(_figs(had[s]["text"]) for s in src)):
            continue
        if re.search(r"[*×]", expr) and not re.search(r"\bderiv|\bcalculat|算出|推算", subject, re.IGNORECASE):
            continue
        d = min(2, max(0, int(x["decimals"]))) if str(x.get("decimals")).isdigit() else 1
        shown = f"{v:,.{d}f}"
        zh = bool(re.search("[\u3400-\u9fff]", text))
        out.append({"id": f"H{len(facts) + len(out) + 1}", "type": "sum", "text": text.replace("{x}", shown) + (f"（系统按 {expr} 算出）" if zh else f" (worked out: {expr})"), "when": "", "src": sorted({ln for s in src for ln in had[s]["src"]}), "expr": expr})
    return out


# ------------------------------------------------------------------ proof

def _num(v: float) -> str:
    return f"{v:.12g}"


_SCALE = {"k": 1_000.0, "m": 1_000_000.0, "bn": 1_000_000_000.0, "万": 10_000.0, "亿": 100_000_000.0}
MONEY = re.compile(
    r"\b(?:GBP|USD|EUR|CNY|RMB|SGD|MYR|AUD|HKD|JPY|CAD|CHF|RM)\b"
    r"|[£€¥]|US\$|S\$"
    r"|(?<![A-Za-z0-9])RM(?=\s*\d)"
    r"|(?<![A-Za-z0-9])\$(?=\s*\d)"
)
_FILLER = re.compile(
    r"^(not in the papers|to be confirmed|not specified|n/?a|"
    r"---+|\.{2,}|"
    r"待确认|未注明|资料未提及|暂无)$",
    re.I,
)


def _figs(t: str) -> set[str]:
    """Digit runs, plus a scaled form only when the suffix is a whole token (k, m, bn, thousand, million, 万, 亿)."""
    out = set()
    for m in re.finditer(
        r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)(?:\s*(k|m|bn|thousand|million)\b|\s*(万|亿))?",
        str(t), re.I,
    ):
        raw = m[1].replace(",", "").lstrip("0") or "0"
        out.add(raw)
        suf = (m[2] or m[3] or "").lower()
        key = {"thousand": "k", "million": "m"}.get(suf, suf)
        if key in _SCALE:
            out.add(f"{float(raw) * _SCALE[key]:.12g}")
    return out


def _held_nums(held: set[str]) -> list[float]:
    out = []
    for x in held:
        try:
            out.append(float(x))
        except ValueError:
            pass
    return out


def _derived(fig: str, held: list[float]) -> bool:
    """True when fig is the difference or percent of two held figures (no invented sums)."""
    try:
        v = float(fig)
    except ValueError:
        return False
    held = [x for x in held if not (1900 <= x <= 2100)]
    for i, a in enumerate(held):
        for b in held[i + 1:]:
            lo, hi = (a, b) if a <= b else (b, a)
            d = abs(a - b)
            if d < 1e-9:
                continue
            if abs(d - v) <= 0.51 or abs(d / 1000.0 - v) <= 0.051 or abs(d / 1e6 - v) <= 0.051:
                return True
            if lo and hi / lo <= 20 and _pct_close(100.0 * (hi - lo) / lo, v):
                return True
            if hi and lo and hi / lo <= 20 and _pct_close(100.0 * (hi - lo) / hi, v):
                return True
    return False


def _pct_close(computed: float, v: float) -> bool:
    if abs(computed - v) <= 0.051:
        return True
    if abs(v - round(v)) < 1e-9 and abs(computed - v) < 0.5:
        return abs(round(computed) - v) < 1e-9
    return False


def _is_filler(t: str) -> bool:
    return bool(_FILLER.fullmatch(_plain(t).strip()))


def _shown_nums(text: str) -> list[tuple[str, str]]:
    """(as written, raw) non-year numbers in the order they appear."""
    out = []
    for m in re.finditer(
        r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)(?:\s*(k|m|bn|thousand|million)\b|\s*(万|亿))?",
        str(text), re.I,
    ):
        raw = m[1].replace(",", "").lstrip("0") or "0"
        if _yearish(raw) and not m[2] and not m[3]:
            continue
        out.append((m[0].strip(), raw))
    return out


def _table_blocks(lines: dict[str, str]) -> list[tuple[list[list[float]], list[str]]]:
    """Runs of consecutive lines with the same numeric arity, treated as one table."""
    items, out, i = list(lines.items()), [], 0
    while i < len(items):
        nums = [float(r) for _, r in _shown_nums(items[i][1])]
        if len(nums) < 2:
            i += 1
            continue
        block, ids = [nums], [items[i][0]]
        j = i + 1
        while j < len(items):
            n2 = [float(r) for _, r in _shown_nums(items[j][1])]
            if len(n2) != len(nums):
                break
            block.append(n2)
            ids.append(items[j][0])
            j += 1
        if len(block) >= 2:
            out.append((block, ids))
        i = j if j > i + 1 else i + 1
    return out


def _fix_table_totals(facts: list[dict], lines: dict[str, str]) -> list[dict]:
    """Do not rewrite figures. Use _table_total_flags to report a disagreeing total."""
    _ = lines
    return facts


def _table_total_flags(facts: list[dict], lines: dict[str, str]) -> list[str]:
    """A stated total that is not the sum of its cited rows, and is not a cell or a difference."""
    flags = []
    for block, ids in _table_blocks(lines):
        body = block
        prev = [sum(row[c] for row in block[:-1]) for c in range(len(block[0]))]
        if len(block) >= 3 and all(abs(block[-1][c] - prev[c]) <= 0.51 or abs(block[-1][c]) < 1e-9 for c in range(len(block[0]))):
            body, sums = block[:-1], prev
        else:
            sums = [sum(row[c] for row in body) for c in range(len(block[0]))]
        cells = {round(v, 6) for row in body for v in row}
        held = _held_nums({f"{v:.12g}" for v in cells})
        idset = set(ids)
        for f in facts:
            if not set(f.get("src") or []) & idset:
                continue
            if not re.search(r"\btotal\b|across|合计|总计", f.get("text") or "", re.IGNORECASE):
                continue
            for shown, raw in _shown_nums(f["text"]):
                try:
                    v = float(raw)
                except ValueError:
                    continue
                if round(v, 6) in cells or _derived(raw, held):
                    continue
                if any(abs(v - s) <= 0.51 for s in sums):
                    continue
                flags.append(f"{f.get('id')}: {shown} is not the row total")
    return flags


def _strip_page_inventory(text: str) -> str:
    """Drop a run of numbered short lines so a kind guide cannot add its own 1..N."""
    out, run = [], []

    def flush():
        if len(run) < 3:
            out.extend(run)
        run.clear()

    for ln in str(text or "").splitlines():
        if re.match(r"^\s*\d{1,2}[\.、)\]:]\s+\S", ln) and len(ln.strip()) <= 80:
            run.append(ln)
        else:
            flush()
            out.append(ln)
    flush()
    return "\n".join(out)


def _page_role(page: dict) -> str:
    kinds = [x.kind for x in page.get("slots") or []]
    if "chart" in kinds:
        return "chart"
    if "table" in kinds:
        return "table"
    return "cover" if page.get("n") == 1 else "page"


def _series_facts(facts: list[dict]) -> list[dict]:
    return [f for f in facts if sum(1 for x in _figs(f["text"]) if not _yearish(x)) >= 2]


def _row_facts(facts: list[dict]) -> list[dict]:
    return [f for f in facts if f.get("type") in ("plan", "open", "work", "result") or len(f.get("src") or []) > 1]


def _take_plan(plan: dict, s, facts: list[dict], extra: int, pages: int | None) -> tuple[list, list]:
    """Sample pages 1..N once. A second use or a new page spends extra. Out-of-range likes are reported."""
    n = len(s.pages)
    bad, kept, extras, seen = [], [], [], set()
    spare = extra
    for p in plan.get("pages") or []:
        if not isinstance(p, dict):
            continue
        if p.get("new"):
            extras.append(p)
            continue
        like = p.get("like")
        if not isinstance(like, int) or like < 1 or like > n:
            bad.append(like)
            continue
        if like in seen:
            if spare <= 0:
                continue
            spare -= 1
            kept.append(p)
            continue
        seen.add(like)
        kept.append(p)
    for i, page in enumerate(s.pages, 1):
        if i in seen:
            continue
        role = _page_role(page)
        hit = _series_facts(facts) if role == "chart" else _row_facts(facts) if role == "table" else []
        if hit:
            kept.append({"like": i, "new": False, "title": "", "point": "", "facts": [f["id"] for f in hit][:12], "pics": []})
            seen.add(i)
    kept.sort(key=lambda p: (p["like"], 0))
    cap = pages if pages else n + extra
    todo = kept + extras[: max(0, spare)]
    return todo[: max(1, cap)], bad


def _kpi_slot(x: Slot) -> bool:
    """True when the sample slot held the big figure, not a caption that mentions one."""
    if x.kind != "text" or not x.was:
        return False
    blob = _plain(" ".join(x.was)).strip()
    figs = [f for f in _figs(blob) if not _yearish(f)]
    if not figs:
        return False
    rest = blob
    for f in sorted(figs, key=len, reverse=True):
        rest = re.sub(re.escape(f), "", rest, count=1)
    rest = re.sub(r"[%\s,.\-+/()]", "", rest)
    size = max((v.get("size") or 0) for v in (x.looks or {}).values()) if x.looks else 0
    return size >= 22 and len(rest) <= 8


def _fat_pairs(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Prefer measures over short period indexes when both appear in the same fact."""
    fat = []
    for s, r in pairs:
        try:
            v = float(r)
        except ValueError:
            continue
        if abs(v) >= 100 or "." in s.replace(",", ""):
            fat.append((s, r))
    return fat or list(pairs)


def _figure_from_src(pr: "Proof", src: list[str]) -> str:
    for i in src or []:
        if i not in pr.facts:
            continue
        shown = [(s, r) for s, r in _shown_nums(pr.facts[i]["text"]) if not _yearish(r)]
        shown = _fat_pairs(shown)
        if shown:
            return shown[0][0]
    return ""


def _cited_texts(pr: Proof, src: list) -> list[str]:
    out = []
    for i in src or []:
        if i not in pr.facts:
            continue
        out.append(pr.facts[i]["text"])
        for s in pr.facts[i].get("src") or []:
            if s in pr.lines:
                out.append(pr.lines[s])
    return out


def _as_float(n) -> float | None:
    if isinstance(n, bool) or n is None:
        return None
    if isinstance(n, (int, float)):
        return float(n)
    got = _shown_nums(str(n))
    if len(got) != 1:
        return None
    try:
        return float(got[0][1])
    except ValueError:
        return None


def _period_raws(text: str) -> set[str]:
    """Month, week, day and quarter indexes written next to their unit, not measures."""
    out = set()
    for m in re.finditer(r"(?:第\s*)?(\d{1,2})\s*(?:个月|月|周|星期|日|号|天|季)", str(text)):
        out.add(str(int(m[1])))
    for m in re.finditer(r"\bQ([1-4])\b", str(text), re.I):
        out.add(m[1])
    for m in re.finditer(r"\b(?:week|wk)\s*(\d{1,2})\b", str(text), re.I):
        out.add(str(int(m[1])))
    for m in re.finditer(r"\b(\d{1,2})\s+(?:weeks?|months?|days?)\b", str(text), re.I):
        out.add(str(int(m[1])))
    return out


def _num_seqs(pr: Proof, src: list) -> list[list[float]]:
    """Number sequences from cited facts: one list per table row or prose line, in order."""
    out = []
    for t in _cited_texts(pr, src):
        cells = _split_row(t)
        if cells:
            nums = _row_nums(cells)
            if nums:
                out.append(nums)
                continue
        skip = _period_raws(t)
        nums = []
        for _s, raw in _shown_nums(t):
            fig = raw.lstrip("0") or "0"
            if _yearish(raw) or fig in skip:
                continue
            try:
                nums.append(float(raw))
            except ValueError:
                pass
        if len(nums) >= 2:
            out.append(nums)
    return out


def _seq_match(got: list[float], seq: list[float], *, whole: bool = False) -> bool:
    """True when got equals seq, or (unless whole) is an in-order subsequence. No reuse."""
    if not got or not seq or (whole and len(got) != len(seq)):
        return False
    if len(got) == len(seq) and all(abs(a - b) < 1e-6 for a, b in zip(got, seq)):
        return True
    if whole:
        return False
    i = 0
    for x in seq:
        if i < len(got) and abs(got[i] - x) < 1e-6:
            i += 1
    return i == len(got)


def _col_seqs(pr: Proof, src: list) -> list[list[float]]:
    """One list per numeric column across cited pipe/tab rows. Needs two or more rows."""
    rows, seen = [], set()
    for t in _cited_texts(pr, src):
        if t in seen:
            continue
        seen.add(t)
        cells = _split_row(t)
        if not cells:
            continue
        nums = _row_nums(cells)
        if nums:
            rows.append(nums)
    if len(rows) < 2:
        return []
    n = min(len(r) for r in rows)
    return [[r[i] for r in rows] for i in range(n)]


def _per_fact_nums(pr: Proof, src: list) -> list[float]:
    """First non-year number of each cited fact, in cite order."""
    out = []
    for i in src or []:
        if i not in pr.facts:
            continue
        blob = pr.facts[i]["text"]
        for s in pr.facts[i].get("src") or []:
            if s in pr.lines and pr.lines[s] != pr.facts[i]["text"]:
                blob += " " + pr.lines[s]
        skip = _period_raws(blob)
        for _s, raw in _shown_nums(blob):
            fig = raw.lstrip("0") or "0"
            if _yearish(raw) or fig in skip:
                continue
            try:
                out.append(float(raw))
            except ValueError:
                continue
            break
    return out


def _series_held(pr: Proof, src: list, series: list) -> bool:
    """True when each series is held by one cited source sequence, in that order.

    Held: the whole list of one cited fact, an in-order subsequence of one fact, one
    column across cited table rows, or one value per cited fact. Mixed or repeated
    values that no single source sequence holds are not enough (8100/8900/8900 is not
    Market Square's 7800/8100/8900).
    """
    seqs = _num_seqs(pr, src)
    cols = _col_seqs(pr, src)
    per = _per_fact_nums(pr, src)
    if not series:
        return False
    for s in series:
        if not isinstance(s, dict):
            return False
        vals = [_as_float(n) for n in (s.get("values") or [])]
        if len(vals) < 2 or any(v is None for v in vals):
            return False
        if any(_seq_match(vals, seq) for seq in seqs):
            continue
        if any(_seq_match(vals, col, whole=True) for col in cols):
            continue
        if _seq_match(vals, per, whole=True):
            continue
        return False
    return True


def _split_row(t: str) -> list[str] | None:
    if "|" in t:
        return [p.strip() for p in t.split("|") if p.strip()]
    if "\t" in t:
        return [p.strip() for p in t.split("\t") if p.strip()]
    return None


def _row_nums(cells: list[str]) -> list[float] | None:
    nums = []
    for p in cells[1:]:
        got = [r for _s, r in _shown_nums(p) if not _yearish(r)]
        if len(got) != 1:
            return None
        try:
            nums.append(float(got[0]))
        except ValueError:
            return None
    return nums if len(nums) >= 2 else None


def _chart_from_table(pr: Proof, src: list, labels: list[str], names: list[str]) -> list[dict]:
    """Fill from a pipe or tab table in the cited facts, matched by row name. All series or none."""
    n = len(labels)
    if n < 2:
        return []
    rows = []
    for t in _cited_texts(pr, src):
        cells = _split_row(t)
        if not cells or len(cells) < 3:
            continue
        nums = _row_nums(cells)
        if not nums or len(nums) != n:
            continue
        rows.append((cells[0], nums))
    if not rows:
        return []
    if names:
        by = {name.lower(): vals for name, vals in rows}
        out = []
        for nm in names:
            hit = by.get(nm.lower())
            if hit is None:
                return []
            out.append({"name": nm, "values": hit})
        return out
    return [{"name": name, "values": vals} for name, vals in rows]


def _cells(c) -> list:
    """A row's cells. A string is one cell, never split into characters."""
    return list(c) if isinstance(c, list) else []


def _fragment_row(c) -> bool:
    cells = [str(x or "") for x in _cells(c)]
    if len(cells) < 3:
        return False
    ones = sum(1 for x in cells if len(x) == 1)
    return ones >= 2 and ones >= (len(cells) + 1) // 2


def _rows_from_src(pr: "Proof", src: list[str], x: Slot) -> list[dict]:
    n_cols = len(x.was[0]["c"]) if x.was else 0
    proto = next((i for i, r in enumerate(x.was) if i and any(r.get("c") or [])), 1 if len(x.was) > 1 else 0)
    out = []
    for i in src or []:
        if i not in pr.facts:
            continue
        t = _slide_text(pr.facts[i]["text"])
        parts = [p.strip() for p in re.split(r"\s*[|]\s*|\t", t) if p.strip()] or [t]
        c = [_slide_text(p) for p in ((parts + [""] * n_cols)[:n_cols] if n_cols else parts)]
        if any(c) and pr.ok(" ".join(str(q) for q in c if q), [i], "table"):
            out.append({"like": proto if proto < len(x.was) else 0, "c": c})
    return out


def _keep_ok(x: Slot, page: dict | None = None) -> bool:
    """True for a short heading with no figures. Sample titles never stay."""
    was = " ".join(x.was).strip()
    if not was or _figs(was):
        return False
    if page and x.id == page.get("title"):
        return False
    return len(was) <= 20


def _yearish(fig: str) -> bool:
    try:
        v = float(fig)
    except ValueError:
        return False
    return 1900 <= v <= 2100


def _money_invented(text: str, blob: str) -> str:
    """A currency token in the text that the papers never named."""
    for m in MONEY.finditer(text):
        tok = m[0]
        if tok not in blob and tok.upper() not in blob.upper():
            return tok
    return ""


class Proof:
    def __init__(self, facts: list[dict], lines: dict[str, str], lang: str):
        self.facts = {f["id"]: f for f in facts}
        self.lines, self.sure = lines, CONFIRM[lang]
        self.held = {f["id"]: _figs(f["text"] + " " + f["when"]) | _figs(" ".join(lines[i] for i in f["src"] if i in lines)) for f in facts}
        self.off: list[dict] = []

    def _anchor(self, figs: set[str], src: list[str]) -> list[str]:
        """Fact ids that hold these figures. Keep the named ones, add any other that actually has the number.
        A fact of the knowledge shelf ("how") proves only when it is named: how things are done is no proof of what happened."""
        held = {fid: h for fid, h in self.held.items() if self.facts[fid].get("type") != "how"}
        src = [i for i in src if i in self.facts]
        have = set().union(*(self.held[i] for i in src)) if src else set()
        extra: list[str] = []
        for fig in figs - have:
            hit = next((fid for fid, h in held.items() if fig in h), None)
            if hit:
                extra.append(hit)
                continue
            hit = next((fid for fid, h in held.items() if _derived(fig, _held_nums(h))), None)
            if hit:
                extra.append(hit)
        return list(dict.fromkeys(src + extra))

    def _nearest(self, t: str) -> list[str]:
        figs = _figs(t)
        if figs:
            a = self._anchor(figs, [])
            if a:
                return a
        words = set(re.findall(r"[A-Za-z\u3400-\u9fff]{4,}", t.lower()))
        if not words:
            return []
        best, bid = 0, None
        for f in self.facts.values():
            if f.get("type") == "how":
                continue
            fw = set(re.findall(r"[A-Za-z\u3400-\u9fff]{4,}", f["text"].lower()))
            n = len(words & fw)
            if n > best:
                best, bid = n, f["id"]
        return [bid] if bid and best >= 2 else []

    def ok(self, text: str, src, where: str, small: int = 12) -> bool:
        src = [i for i in (src or []) if i in self.facts]
        t = _plain(str(text)).strip()
        if not t:
            return False
        if t == self.sure or _is_filler(t):
            self.off.append({"where": where, "text": t[:160], "why": "leave empty, do not print a placeholder"})
            return False
        blob = " ".join(f["text"] for f in self.facts.values()) + " " + " ".join(self.lines.values())
        extra = _money_invented(t, blob)
        if extra:
            self.off.append({"where": where, "text": t[:160], "why": f"{extra} is not in the facts it names"})
            return False
        f = {x for x in _figs(t) if not _yearish(x)}
        if re.search(r"kpi|value", where, re.I) and re.fullmatch(r"[A-Za-z]{1,4}\s*\d{1,2}", t):
            self.off.append({"where": where, "text": t[:160], "why": "a figure is needed here"})
            return False
        if re.search(r"kpi|value", where, re.I) and not f:
            self.off.append({"where": where, "text": t[:160], "why": "a figure is needed here"})
            return False
        src = self._anchor(f, src)
        held = set().union(*(self.held[i] for i in src)) if src else set()
        nums = _held_nums(held)
        bad = f - held if src else f
        bad = {x for x in bad if not _derived(x, nums)}
        _ = small
        if bad:
            self.off.append({"where": where, "text": t[:160], "why": f"{'、'.join(sorted(bad))} is not in the facts it names"})
            return False
        if not src and len(t) > 24:
            if self._nearest(t):
                return True
            self.off.append({"where": where, "text": t[:160], "why": "names no fact"})
            return False
        return True


def _block(b, src, pr: Proof, where: str) -> dict | None:
    """A drawing that may be drawn: a block of the engine, every figure proved. Shapes a small model falls back to are read too."""
    from . import pagewise
    if not isinstance(b, dict):
        return None
    it = [x if isinstance(x, dict) else {"h": str(x)} for x in b.get("items") or b.get("steps") or []] if b.get("type") in ("numbers", "flow", "cards") else []
    if b.get("type") == "numbers":
        b = {"type": "kpis", "title": b.get("title") or "", "items": [{"value": str(x.get("n") or x.get("value") or ""), "label": str(x.get("t") or x.get("label") or "")} for x in it]}
    elif b.get("type") == "flow":
        b = {"type": "diagram", "diagram": "process", "title": b.get("title") or "", "steps": [{"label": str(x.get("h") or x.get("label") or ""), "items": [str(x["t"])] if x.get("t") else x.get("items") or []} for x in it]}
    elif b.get("type") == "cards" and any("h" in x or "t" in x for x in it):
        b = {**b, "items": [{"title": str(x.get("h") or x.get("title") or ""), "text": str(x.get("t") or x.get("text") or "")} for x in it]}
    elif b.get("type") == "chart" and "labels" in b and isinstance(b["labels"], list):
        b = {**{k: v for k, v in b.items() if k != "labels"}, "categories": b["labels"], "chart": b.get("chart") or "column"}
    pg = {"blocks": [{**b, "src": src or b.get("src")}]}
    pagewise.prove(pg, pr, where, True)
    out = pagewise.tidy(pg["blocks"][0], {}) if pg["blocks"] else None
    drawn = pagewise.drawable({k: v for k, v in out.items() if k != "facts"}) if out else None
    if isinstance(drawn, dict) and drawn.get("type") == "kpis":
        kept = []
        for x in drawn.get("items") or []:
            if not isinstance(x, dict):
                continue
            val = str(x.get("value") or "")
            figs = [f for f in _figs(val) if not _yearish(f)]
            if figs and pr.ok(val, src or b.get("src"), where + " kpi"):
                kept.append(x)
        if not kept:
            return None
        drawn = {**drawn, "items": kept}
    return drawn


def _unpack_slot(v) -> list:
    """A slot answer: a list of items, or a string the model wrote as a Python/JSON list."""
    if v is None or v is False:
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                out.append(x)
            else:
                out.extend(_unpack_slot(x))
        return out
    if isinstance(v, dict):
        return [v]
    s = str(v).strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
    s = re.sub(r"\s*```$", "", s)
    if s[:1] in "[{":
        obj = None
        try:
            obj = json.loads(s)
        except Exception:
            try:
                obj = ast.literal_eval(s)
            except Exception:
                obj = None
        if isinstance(obj, (list, dict)):
            return _unpack_slot(obj)
    return [{"text": s}] if s else []


def _items(v) -> list[dict]:
    """Readable items. A structured value is flattened to look/text/src, never dropped as raw text."""
    out = []
    for x in _unpack_slot(v):
        if not isinstance(x, dict):
            out.append({"text": str(x)})
            continue
        if "items" in x and not str(x.get("text") or "").strip():
            out.extend(_items(x["items"]))
            continue
        raw = x.get("text")
        if isinstance(raw, dict):
            out.extend(_items([raw]))
            continue
        if isinstance(raw, list):
            out.extend(_items(raw))
            continue
        if isinstance(raw, str) and raw.strip()[:1] in "[{":
            inner = _unpack_slot(raw)
            if inner and not (len(inner) == 1 and inner[0].get("text") == raw):
                for u in inner:
                    if isinstance(u, dict):
                        u.setdefault("look", x.get("look"))
                        u.setdefault("src", x.get("src"))
                out.extend(_items(inner))
                continue
        out.append(x)
    return out


def _table_items(v, cols: list | None = None) -> list[dict]:
    """Table rows. Lists of lists, row objects and nested c are the same shape."""
    got = rows_of(v, cols)
    return got if got else [y for y in _items(v) if isinstance(y, dict)]


def _shape(got: dict) -> dict:
    """Slot values as arrays or objects, never a string that hides a list."""
    got = dict(got or {})
    slots = dict(got.get("slots") or {})
    skip = ("keep", "drop", "labels", "series", "pic", "draw", "need", "c", "like", "chart")
    for k, v in list(slots.items()):
        if isinstance(v, str):
            slots[k] = _unpack_slot(v)
        elif isinstance(v, dict) and isinstance(v.get("text"), (str, list)) and not any(v.get(q) for q in skip):
            slots[k] = _items(v)
    got["slots"] = slots
    return got


def prove(s: Sample, page: dict, got: dict, pr: Proof, pics: dict, new: bool, job: dict | None = None) -> tuple[dict, list[str]]:
    """(the answer as it may be built, what the model should put right)."""
    from . import same_map
    got = _shape(same_map.spread(page, got) if not new else got)
    vals, fix, a = {}, [], got.get("slots") if isinstance(got.get("slots"), dict) else {}
    for x in page["slots"]:
        if new and x.id != page["title"]:
            continue
        v, at = a.get(x.id), f"page {page['n']} {x.id}"
        if v is None:
            fix.append(f"{x.id}: no answer")
            vals[x.id] = {"drop": True}
        elif x.kind == "text":
            it = _items(v)
            kpi = _kpi_slot(x)
            where = at + (" kpi" if kpi else "")
            if it and it[0].get("keep"):
                if _keep_ok(x, page) and not x.guide:
                    vals[x.id] = {"keep": True}
                    continue
                fix.append(f"{x.id}: do not keep the sample's own words; write new ones")
                it = []
            if it and it[0].get("drop"):
                vals[x.id] = {"drop": True}
                continue
            n0 = len(pr.off)
            good = []
            for y in it:
                t = _slide_text(str(y.get("text") or "").strip())
                src = y.get("src")
                if kpi and (not t or _is_filler(t) or not pr.ok(t, src, where)):
                    t = _figure_from_src(pr, src)
                if t and not _is_filler(t) and pr.ok(t, src, where):
                    good.append({"look": y.get("look") if y.get("look") in x.looks else x.order[0], "text": t})
            if kpi and not good:
                t = _figure_from_src(pr, (job or {}).get("facts") or [])
                if t and pr.ok(t, (job or {}).get("facts") or [], where):
                    good.append({"look": x.order[0], "text": t})
            good = [y for y in good if not _is_filler(y.get("text") or "")]
            fix += [f"{x.id}: \"{o['text'][:60]}\" {o['why']}" for o in pr.off[n0:]]
            used = fits(x, good)
            if used > 1:
                fix.append(f"{x.id}: too long, {sum(len(_plain(y['text'])) for y in good)} characters where about {max(4, int(x.cap * .95))} fit: shorten")
            elif len(good) and x.cap > 60 and sum(len(_plain(y["text"])) for y in good) < x.cap * .35 and not new:
                fix.append(f"{x.id}: half empty, there is room for about {x.cap} characters: add facts")
            vals[x.id] = good or {"drop": True}
        elif x.kind == "table":
            rows, n0, saw_frag = [], len(pr.off), False
            srcs = []
            cols = list((x.was[0].get("c") or []) if x.was else [])
            for y in _table_items(v, cols):
                k = y.get("like")
                k = k if isinstance(k, int) and 0 <= k < len(x.was) else None
                if k is None and y.get("c"):
                    k = next((i for i, r in enumerate(x.was) if i and any(r.get("c") or [])), 1 if len(x.was) > 1 else 0)
                    k = k if k < len(x.was) else None
                if k is None:
                    continue
                srcs.extend(y.get("src") or [])
                raw_c = _cells(y.get("c"))
                if _fragment_row(raw_c):
                    saw_frag = True
                    fix.append(f"{x.id}: table cells look like fragments of one cell")
                    continue
                if y.get("keep") or (k == 0 and not raw_c):
                    rows.append({"like": k, "keep": True} if y.get("keep") or k == 0 else {"like": k, "c": [None if not o else str(t if t is not None else "").strip() for t, o in zip((raw_c + [""] * 20), x.was[k]["open"])]})
                    continue
                c = [None if not o else _slide_text(str(t if t is not None else "").strip()) for t, o in zip((raw_c + [""] * 20), x.was[k]["open"])]
                intended = list(c)
                c = [t if not t or pr.ok(t, y.get("src"), at) else "" for t in c]
                if any(str(a or "").strip() and not str(b or "").strip() for a, b in zip(intended, c)):
                    fix.append(f"{x.id}: empty cell the notes still hold")
                if any(c):
                    rows.append({"like": k, "c": c})
            if not saw_frag and not any(not r.get("keep") and any(str(c or "").strip() for c in _cells(r.get("c"))) for r in rows):
                rows = [r for r in rows if r.get("keep")] + _rows_from_src(pr, srcs or (job or {}).get("facts") or [], x)
            fix += [f"{x.id}: \"{o['text'][:60]}\" {o['why']}" for o in pr.off[n0:]]
            if x.shape is not None:
                z = float(min(x.looks.values(), default=11))
                over = table_height(x, rows, max(min(9.0, z), z * .9)) / max(1, x.room)      # a step smaller is allowed, as in a box
                if over > 1.02:
                    fix.append(f"{x.id}: the table is {over:.1f} times as tall as its room, about {max(1, round((over - 1) * x.room / (z * LINE)))} lines too many: shorter cells or fewer lines in the tallest rows")
            data = [r for r in rows if not r.get("keep") and r.get("like") and any(str(c or "").strip() for c in _cells(r.get("c")))]
            wanted = [y for y in _table_items(v, cols) if y.get("like") != 0 and y.get("c") and any(str(c or "").strip() for c in _cells(y.get("c")))]      # a head in new words is not a row of data
            if wanted and len(data) < len(wanted):
                fix.append(f"{x.id}: table dropped rows the notes still hold")
            vals[x.id] = rows if (data or any(r.get("keep") for r in rows)) else {"drop": True}
            if not data:
                fix.append(f"{x.id}: table has no data rows")
        elif x.kind == "chart" and isinstance(v, dict) and x.looks.get("plain") and not v.get("drop"):
            model_lab = [str(q)[:24] for q in v.get("labels") or [] if str(q).strip()][:40]
            lab = model_lab or [str(q)[:24] for q in (x.looks.get("labels") or [])][:40]
            src = v.get("src") or (job or {}).get("facts") or []
            n0 = len(pr.off)
            model_ser = [q for q in (v.get("series") or [])[:8] if isinstance(q, dict)]
            sample_names = [str((q or {}).get("name") or "")[:40] for q in (x.looks.get("series") or [])[:8] if isinstance(q, dict)]
            model_names = [str(q.get("name") or "")[:40] for q in model_ser]
            if _series_held(pr, src, model_ser) or _series_held(pr, list(pr.facts), model_ser):
                ser = [{"name": str(q.get("name") or "")[:40], "values": list(q.get("values") or [])} for q in model_ser]
            else:
                ser = _chart_from_table(pr, src, lab, sample_names or model_names)
            fix += [f"{x.id}: \"{o['text'][:60]}\" {o['why']}" for o in pr.off[n0:]]
            want = len(x.looks.get("series") or [])
            if want >= 2 and len(ser) < 2:
                fix.append(f"{x.id}: keep the sample's {want} series, not one combined series")
            if not ser or not lab or any(len(q.get("values") or []) != len(lab) for q in ser):
                fix.append(f"{x.id}: needs labels and series with one value per label")
                vals[x.id] = {"drop": True}
            else:
                t = _clip_title(str(v.get("title") or ""), 60)
                vals[x.id] = {"chart": {"labels": lab, "series": ser, "title": t if t and pr.ok(t, src, at) else ""}}
        else:
            v = v if isinstance(v, dict) else {"items": v} if isinstance(v, list) else {}
            many = [q for q in (v.get("items") if isinstance(v.get("items"), list) else [v]) if isinstance(q, dict)]
            good = []
            for q in many[:6]:
                b = _block(q.get("draw"), q.get("src") or v.get("src"), pr, at)
                if q.get("pic") in pics:
                    good.append({"pic": q["pic"]})
                elif b:
                    good.append({"draw": b})
                elif q.get("need"):
                    good.append({"need": str(q["need"])[:28]})
                elif q.get("draw"):
                    fix.append(f"{x.id}: this drawing has too few proved values")
            vals[x.id] = {"drop": True} if not good else good[0] if x.kind != "wall" else {"items": good}
            if not good and x.kind != "text" and x.rect[2] * x.rect[3] > s.W * s.H * .06:
                fix.append(f"{x.id}: without it this page has a large empty panel: give a drawing from the facts")
    add = []
    cover = page.get("n") == 1 and not new
    if not cover:
        for b in got.get("add") or []:
            if isinstance(b, dict) and b.get("pic") in pics:
                add.append({"pic": b["pic"], "head": str(b.get("head") or "")[:40]})
            elif isinstance(b, dict) and b.get("type") == "table":
                proved = _block(b, b.get("src"), pr, f"page {page['n']} add")
                add.append(proved if proved else b)
            elif c := _block(b, b.get("src") if isinstance(b, dict) else None, pr, f"page {page['n']} add"):
                h = str(b.get("head") or "")[:40]
                add.append({**c, "head": h if pr.ok(h, b.get("src"), "head") else ""})
    for x in page["slots"]:
        if x.kind != "table" or not _slot_empty(x, vals.get(x.id)):
            continue
        for i, b in enumerate(list(add)):
            if b.get("type") != "table":
                continue
            rows = _rows_from_add(b, x)
            if rows:
                vals[x.id] = rows
                add.pop(i)
                break
    facts = (job or {}).get("facts") or []
    title_id = page.get("title")
    for x in page["slots"]:
        look = x.order[0] if x.order else next(iter(x.looks or {"a": 0}), "a")
        if x.id == title_id and _slot_empty(x, vals.get(x.id)):
            plan_t = str((job or {}).get("title") or "").strip()
            if plan_t:
                vals[x.id] = [{"look": look, "text": plan_t}]
                fix = [f for f in fix if not f.startswith(f"{x.id}:")]
        if page.get("n") == 1 and _kpi_slot(x) and _slot_empty(x, vals.get(x.id)):
            t = _figure_from_src(pr, facts)
            if t:
                vals[x.id] = [{"look": look, "text": t}]
                fix = [f for f in fix if not f.startswith(f"{x.id}:")]
    fix += same_map.odd(page, a, pr.facts, pr.lines) if not new else []
    note = str(got.get("notes") or "")[:900]
    all_src = [i for i in pr.facts]
    return {"slots": vals, "add": add[:4], "notes": note if not note or pr.ok(note, all_src, "notes") else ""}, fix


def _rows_from_add(b: dict, x: Slot) -> list[dict]:
    """Rows of an added table block, fitted to the sample table so a second table is not drawn."""
    cols = b.get("columns") or b.get("cols") or []
    keys = [c.get("key", f"k{i}") if isinstance(c, dict) else f"k{i}" for i, c in enumerate(cols)]
    proto = next((i for i, r in enumerate(x.was) if i and any(r.get("c") or [])), 1 if len(x.was) > 1 else 0)
    n = len(x.was[0]["c"]) if x.was else len(keys)
    out = [{"like": 0, "keep": True}] if x.was else []
    for r in b.get("rows") or []:
        if isinstance(r, dict):
            c = [str(r[k]) if k in r else str(r.get(f"k{i}", "")) for i, k in enumerate(keys)]
            if not any(str(q).strip() for q in c):
                c = [str(v) for v in r.values() if not isinstance(v, (list, dict))]
        elif isinstance(r, list):
            c = [str(v) if v is not None else "" for v in r]
        else:
            continue
        c = (c + [""] * n)[:n]
        if any(str(q).strip() for q in c):
            out.append({"like": proto if proto < len(x.was) else 0, "c": c})
    return out if any(not r.get("keep") for r in out) else []


def _thin_page(pg: dict) -> bool:
    """A leftover fragment: one table row or almost nothing, and no extra blocks."""
    if pg.get("as_is") or pg.get("more") or pg.get("add"):
        return False
    filled, rows = 0, 0
    for v in (pg.get("slots") or {}).values():
        if v in ({"drop": True}, {"keep": True}) or v is None:
            continue
        if isinstance(v, list) and v and isinstance(v[0], dict) and "c" in v[0]:
            rows += sum(1 for r in v if not r.get("keep") and any(str(c or "").strip() for c in r.get("c") or []))
            filled += 1
        elif isinstance(v, list) and any(str(i.get("text") or "").strip() for i in v if isinstance(i, dict) and not i.get("keep")):
            filled += 1
        elif isinstance(v, dict) and not v.get("drop"):
            filled += 1
    return filled <= 1 and rows <= 1


def _chart_has_bars(blob: bytes, slide_i: int) -> bool:
    """True when the slide's native chart has one value per category."""
    try:
        sl = Presentation(io.BytesIO(blob)).slides[slide_i]
    except (IndexError, KeyError, ValueError, OSError):
        return False
    for sh in sl.shapes:
        if not (getattr(sh, "has_chart", False) and sh.has_chart):
            continue
        try:
            plot = sh.chart.plots[0]
            cats = list(plot.categories)
            nums = [v for q in plot.series for v in (q.values or []) if v is not None]
        except (AttributeError, IndexError, TypeError, ValueError):
            return False
        return len(cats) >= 2 and len(nums) >= len(cats)
    return False


def _header_only(x: Slot, v) -> bool:
    """A sample table that still shows only its header, with or without a keep flag."""
    if x.kind != "table" or not isinstance(v, list) or not v:
        return False
    has_body = any(i and any(str(c or "").strip() for c in _cells(r.get("c"))) for i, r in enumerate(x.was))
    data = [r for r in v if not r.get("keep") and r.get("like") and any(str(c or "").strip() for c in _cells(r.get("c")))]
    return has_body and not data


def _slot_empty(x: Slot, v) -> bool:
    if v is None or v == {"drop": True} or v == []:
        return True
    if x.kind == "table" and isinstance(v, list):
        return not any(not r.get("keep") and any(str(c or "").strip() for c in _cells(r.get("c"))) for r in v)
    if x.kind == "chart":
        ch = v.get("chart") if isinstance(v, dict) else None
        if not ch:
            return True
        return not any((s.get("values") or []) for s in ch.get("series") or [])
    if x.kind == "text" and isinstance(v, list):
        return not any(str(i.get("text") or "").strip() for i in v if not i.get("keep") and not i.get("drop"))
    return False


def _proved_score(x: Slot, v) -> int:
    """How much proved content a slot holds. Higher wins when rounds disagree."""
    if v is None or v == {"drop": True} or v == []:
        return 0
    if x.kind == "table" and isinstance(v, list):
        return sum(1 for r in v if not r.get("keep")
                   for c in _cells(r.get("c")) if str(c or "").strip())
    if x.kind == "chart":
        ch = v.get("chart") if isinstance(v, dict) else None
        if not isinstance(ch, dict):
            ch = v if isinstance(v, dict) else None
        if not isinstance(ch, dict):
            return 0
        return sum(1 for s in ch.get("series") or [] for q in (s.get("values") or []) if q is not None)
    if x.kind == "text" and isinstance(v, list):
        return sum(1 for i in v if str(i.get("text") or "").strip() and not i.get("drop"))
    if isinstance(v, dict) and v.get("type") == "kpis":
        return len(v.get("items") or [])
    return 0 if _slot_empty(x, v) else 1


def _prefer_proved(page: dict, old: dict, new: dict) -> dict:
    """The slots of the second answer, but a proved table or chart is never replaced by a poorer one."""
    out = dict(new or {})
    for x in page.get("slots") or []:
        if x.kind in ("table", "chart") and _proved_score(x, (old or {}).get(x.id)) > _proved_score(x, out.get(x.id)):
            out[x.id] = old[x.id]
    return out


HARD = re.compile(r": (too long|its lines are not about|says the same as|this card is empty|these boxes are empty)")


def fits(x: Slot, items: list[dict], shrink: float = .8) -> float:
    """Height the words take at the smallest size allowed, over the room they have."""
    paras = [(_plain(y["text"]), max(min(9, x.looks[y["look"]]["size"]), x.looks[y["look"]]["size"] * shrink), *x.looks[y["look"]]["air"]) for y in items]
    return height(paras, x.rect[4]) / max(1, x.room) if paras else 0


def table_height(x: Slot, rows: list[dict], size: float | None = None) -> float:
    t, tot = x.shape.table, 0.0
    ws = [c.width / EMU for c in t.columns]
    for r in rows:
        z = size if size is not None else float(x.looks.get(r["like"], 12) or 12)
        cs = x.was[r["like"]]["c"] if r.get("keep") else r["c"]
        tall = 0.0
        for i, c in enumerate(cs):
            if not c:
                continue
            n = 1
            while i + n < len(cs) and not x.was[r["like"]]["open"][i + n]:
                n += 1
            tall = max(tall, sum(height([(_plain(q), z, x.airs.get(r["like"], 1), 0, 0)], (sum(ws[i:i + n]) - 15) * .96) for q in str(c).split("\n")))
        own = t.rows[r["like"]].height / EMU
        tot += max(tall + 8, own if r.get("keep") else min(own, 26))
    return tot


# ------------------------------------------------------------------ building

LONG = {"process", "timeline", "steps", "band", "stairs", "roadmap", "swimlane"}         # read from left to right


def _accent(prs) -> str:
    """The strong colour a deck uses most, so a drawing looks like a part of it."""
    named = {}
    try:
        theme = next(r.target_part for r in prs.slide_masters[0].part.rels.values() if r.reltype.endswith("/theme"))
        named = {m[0]: m[1] for m in re.findall(r"<a:(accent\d)>\s*<a:srgbClr val=\"(\w{6})\"", theme.blob.decode("utf-8", "ignore"))}
    except Exception:
        pass
    seen: dict = {}
    for sl in prs.slides:
        for kind, v in re.findall(r"<a:(srgbClr|schemeClr) val=\"(\w+)\"", etree.tostring(sl._element).decode()):
            v = (named.get(v, "") if kind == "schemeClr" else v).upper()
            if len(v) == 6:
                c = [int(v[i:i + 2], 16) for i in (0, 2, 4)]
                if max(c) - min(c) > 90 and sum(c) < 520:
                    seen[v] = seen.get(v, 0) + 1
    return "#" + (max(seen, key=seen.get) if seen else "C7000B")


class Ink:
    """Colours of the drawings: the accent of the sample, on a panel when the page has a picture behind it."""

    def __init__(self, s: Sample):
        self.poster = any(x.shape_type == 13 and r[2] > s.W * .9 and r[3] > s.H * .9 for x, r in _all(s.prs.slides[min(1, len(s.pages) - 1)].shapes))
        self.dark, self.accent = RGBColor(0x26, 0x26, 0x26), _accent(s.prs)
        self.base = 22 if self.poster else 12
        self.todo: list[tuple] = []             # drawings waiting for the engine
        self.drawn: list[dict] = []             # where each one stands, for whoever wants to change it later
        self.at = 0
        self.s = s


def _rect(sl, x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE, dash=False):
    q = sl.shapes.add_shape(shape, Pt(x), Pt(y), Pt(max(1, w)), Pt(max(1, h)))
    q.shadow.inherit = False
    if fill is None:
        q.fill.background()
    else:
        q.fill.solid()
        q.fill.fore_color.rgb = fill
    if line is None:
        q.line.fill.background()
    else:
        q.line.color.rgb = line
        q.line.width = Pt(1.25)
        if dash:
            q.line.dash_style = 4
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        q.adjustments[0] = min(.5, 6 / max(12, min(w, h)))
    return q


def _room(paras, w, h, grow: float = 1.0) -> float:
    """How much larger or smaller the words can be and still fit the box."""
    k = grow
    while k > .55 and height([(_plain(t), z * k) for t, z, *_ in paras], w) > h:
        k -= .05
    return k


def _say(sl, x, y, w, h, paras, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, scale=None):
    """paras: (text, size, bold, colour). The size gives way until the words fit the box."""
    k = _room(paras, w, h) if scale is None else scale
    b = sl.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
    f = b.text_frame
    f.word_wrap, f.vertical_anchor = True, anchor
    f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
    for n, (t, z, bold, col) in enumerate(paras):
        p = f.paragraphs[0] if not n else f.add_paragraph()
        p.alignment = align
        for m, piece in enumerate(re.split(r"\*\*(.+?)\*\*", t)):
            if piece:
                r = p.add_run()
                r.text = piece
                _font(r, round(z * k * 2) / 2, bold or bool(m % 2), col)
    return b


def _font(r, size, bold, col):
    r.font.size, r.font.bold, r.font.color.rgb = Pt(size), bold, col
    pr = r._r.get_or_add_rPr()
    if re.search(r"[\u3400-\u9fff]", r.text):
        pr.set("lang", "zh-CN")
    for tag in ("latin", "ea"):
        e = pr.find(A + tag)
        if e is None:
            e = etree.SubElement(pr, A + tag)
        e.set("typeface", "Microsoft YaHei")


WHITE = RGBColor(255, 255, 255)


def suited(b: dict, w: float, base: float, h: float = 0) -> dict:
    """The same content in a form this width can carry: steps side by side with one character a line, or a date set as a giant figure,
    become cards under each other. Nothing is added or left out."""
    kind = b.get("diagram") if b.get("type") == "diagram" else b.get("type")
    it = b.get("steps") if kind == "process" else b.get("items") if kind in ("timeline", "kpis") else None
    if not isinstance(it, list) or len(it) < 2 or not all(isinstance(x, dict) for x in it):
        return b
    col = w / len(it)
    said = lambda v: "；".join(str(q.get("text") or q.get("label") or "") if isinstance(q, dict) else str(q) for q in v if q) if isinstance(v, list) else str(v or "")          # noqa: E731
    if kind == "kpis":
        if all(width(f"{x.get('value', '')}", base * 2.6) + width(str(x.get("unit") or ""), base) < col - base * 2.5 for x in it):
            return b
        cards = [{"title": f"{x.get('value', '')}{x.get('unit') or ''}", "text": "，".join(t for t in (said(x.get(k)) for k in ("label", "foot", "delta", "note")) if t)} for x in it]
    else:
        if col >= base * 7.5 and h <= w * .9:                    # a tall place left half empty is no better
            return b
        cards = [{"title": " ".join(t for t in (said(x.get(k)) for k in ("when", "date", "time", "label", "title")) if t), "text": "；".join(t for t in (said(x.get(k)) for k in ("text", "items", "desc", "body", "note")) if t)} for x in it]
    if not all(c["title"] for c in cards):
        return b
    return {**{k: v for k, v in b.items() if k in ("uid", "head", "title", "src")}, "type": "cards", "cols": 1 if w < base * 34 else 2, "items": [{k: v for k, v in c.items() if v} for c in cards]}


def draw(sl, rect, b: dict, ink: Ink, head: str = "") -> None:
    """Queues a block for this box; graft.put draws them all at once when the pages are made."""
    x, y, w, h = rect
    if ink.poster:
        _rect(sl, x, y, w, h, WHITE, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
        x, y, w, h = x + 10, y + 10, w - 20, h - 20
    b = suited(b, w, ink.base, h)
    uid, b = b.get("uid"), {**{k: v for k, v in b.items() if k not in ("uid", "head")}, "title": head or b.get("title") or ""}
    if b["type"] == "table":
        b["grow"] = True
    if b["type"] == "cards" and "cols" not in b:
        n = len(b["items"])
        b["cols"] = min(range(1, n + 1), key=lambda q: (n % q > 0 and -(-n // q) > 1) + abs((w / q) / max(1, h / -(-n // q)) - 2.0) * .5 + (w / q < ink.base * 11) * 3)
    ink.todo.append((sl, (x, y, w, h), {k: v for k, v in b.items() if v != ""}, ink.base * .9))
    ink.drawn.append({"uid": uid, "slide": ink.at, "at": [round(v / d, 4) for v, d in zip((x, y, w, h), (ink.s.W, ink.s.H, ink.s.W, ink.s.H))]})


def _set_par(p, text: str, scale: float = 1.0) -> None:
    """New words in the format the paragraph has; **x** takes the bold run of the sample."""
    runs = [r for r in p.runs if r.text.strip()] or list(p.runs)
    plain = next((r for r in runs if not r.font.bold), runs[0] if runs else None)
    bold = next((r for r in runs if r.font.bold), None)
    fm = {False: copy.deepcopy(plain._r.find(A + "rPr")) if plain is not None else None, True: copy.deepcopy((bold or plain)._r.find(A + "rPr")) if (bold or plain) is not None else None}
    for c in [c for c in p._p if not c.tag.endswith(("}pPr", "}endParaRPr"))]:
        p._p.remove(c)
    parts = [(t, bool(n % 2)) for n, t in enumerate(re.split(r"\*\*(.+?)\*\*", text)) if t]
    whole = len(parts) == 1
    for t, b in parts:
        r = p.add_run()
        r.text = t
        src = fm[b] if not whole or b else fm[False] if plain is not None and (bold is None or plain is runs[0] or len(runs) == 1 or not runs[0].font.bold) else fm[True] if all(q.font.bold for q in runs) else fm[False]
        if src is not None:
            old = r._r.find(A + "rPr")
            if old is not None:
                r._r.remove(old)
            r._r.insert(0, copy.deepcopy(src))
        if b:
            r.font.bold = True
        if re.search(r"[\u3400-\u9fff]", t):
            q = r._r.get_or_add_rPr()
            q.set("lang", "zh-CN")
            q.attrib.pop("altLang", None)
        if scale < .995:
            r.font.size = Pt(max(9, round((r.font.size.pt if r.font.size else 18) * scale * 2) / 2))
    pr = p._p.find(A + "pPr")
    if pr is not None and pr.get("algn") in ("dist", "just", "justLow", "thaiDist"):
        pr.set("algn", "l")                     # stretched lines were set by hand for the old words
    _no_links(p)


def _wider(sl, shape, x: Slot, items: list[dict], W: float) -> None:
    """A line that would break for a few characters gets the empty space on its right."""
    r, bp = x.rect, shape.text_frame._txBody.find(A + "bodyPr")
    if bp.get("wrap") == "none":
        long = max((width(_plain(y["text"]), x.looks[y["look"]]["size"]) for y in items), default=0) * 1.12
        if long > max(x.wide, r[2]) and _side(shape.text_frame) == "l" and x.room > x.looks[items[0]["look"]]["size"] * LINE * 1.9:       # it runs on without wrapping: now it wraps before its neighbour
            bp.set("wrap", "square")
            shape.width = Pt(max(x.wide, r[2]))
        return
    most = max((width(_plain(y["text"]), x.looks[y["look"]]["size"]) for y in items), default=0) * 1.06 + 4
    if x.shape.rotation or not r[4] < most < r[4] * 1.7 or Sample._filled(shape) or shape._element.getparent().tag.endswith("}grpSp"):
        return
    pr = shape.text_frame.paragraphs[0]._p.find(A + "pPr")
    if pr is not None and pr.get("algn") in ("ctr", "r"):
        return
    by = [q[0] for o, q in _all(sl.shapes) if o._element is not shape._element and q[0] >= r[0] + r[2] - 4 and q[1] < r[1] + r[3] and q[1] + q[3] > r[1]]
    grow = min(most - r[4], min([*by, W * .95]) - r[0] - r[2] - 6)
    if grow >= most - r[4] - 1:
        shape.width = Pt(r[2] + grow)
        x.rect = (*r[:4], r[4] + grow)


def _fill_text(shape, x: Slot, items: list[dict]) -> None:
    f = shape.text_frame
    if x.trim and not shape._element.getparent().tag.endswith("}grpSp"):
        bp0 = f._txBody.find(A + "bodyPr")
        shape.width = Pt(x.trim + (int(bp0.get("lIns", 91440)) + int(bp0.get("rIns", 91440))) / EMU)
    k, longest = 1.0, max((width(_plain(y["text"]), x.looks[y["look"]]["size"]) for y in items), default=0)
    box_w = max(x.wide, x.rect[4] if len(x.rect) > 4 else x.rect[2])
    wrap = longest > box_w > 0 and not x.vertical
    if len(items) == 1 and x.room < x.looks[items[0]["look"]]["size"] * LINE * 1.9 and longest > box_w > 0 and not x.vertical and not wrap:
        k = max(.5, box_w / (longest * 1.03))
    own = fits(x, [{"text": t, "look": n} for t, n in zip(x.was, x.order)], 1)      # a label the sample itself sets in a low box: as tall as that is no fault
    while k > .5 and fits(x, items, k) * (1.1 if len(items) > 1 else 1) > max(1, own * 1.01):      # stay inside the region's height
        k -= .03
    was = [p._p for p in f.paragraphs]
    proto = {}
    for (name, _), el in zip([(n, 0) for n in x.order], [p for p in was if "".join(t.text or "" for t in p.iter(A + "t")).strip()]):
        proto.setdefault(name, copy.deepcopy(el))
    body = f._txBody
    for p in was:
        body.remove(p)
    for y in items:
        body.append(copy.deepcopy(proto[y["look"]]))
    bp = body.find(A + "bodyPr")
    for c in list(bp):
        if c.tag.endswith(("normAutofit", "spAutoFit")):
            bp.remove(c)
    if wrap or (bp.get("wrap") == "none" and longest * k > box_w > 0 and not x.vertical):
        bp.set("wrap", "square")
    tall = fits(x, items, k) * x.room * 1.05
    if (tall > max(x.rect[3], own * x.room * 1.07) or x.head) and bp.get("anchor") in ("ctr", "b"):       # more lines than the box is high: they grow down, not up over the title
        bp.set("anchor", "t")
    for p, y in zip(f.paragraphs, items):
        _set_par(p, y["text"])
        if k * x.scale < .995:
            for r in p.runs:
                r.font.size = Pt(max(min(x.least, x.looks[y["look"]]["size"]), round(x.looks[y["look"]]["size"] * k * 2) / 2))


def _widths(t, x: Slot, rows: list[dict]) -> None:
    """When one column wraps three times and more while others stand empty, the columns share the width again."""
    ws = [c.width / EMU for c in t.columns]
    need = [0.0] * len(ws)
    for r in rows:
        cs, op = (x.was[r["like"]]["c"] if r.get("keep") else r["c"]), x.was[r["like"]]["open"]
        for i, c in enumerate(cs):
            if c and op[i] and not (i + 1 < len(op) and not op[i + 1]):
                need[i] = max(need[i], max(width(_plain(q), 11) for q in str(c).split("\n")) + 16)
    if max((n / w for n, w in zip(need, ws)), default=0) < 1.9:
        return
    want = [max(w * .45, (n or w * .5) ** .75) for n, w in zip(need, ws)]
    k = sum(ws) / sum(want)
    for c, v in zip(t.columns, want):
        c.width = Pt(v * k)


def _heat(t, rows: list[dict], proto: list) -> None:
    """A table coloured by its numbers gets its colours from the new numbers."""
    def tint(tc):
        f = tc.find(f"{A}tcPr/{A}solidFill/{A}srgbClr")
        return f.get("val") if f is not None else None
    data = {r["like"] for r in rows if not r.get("keep") and r["like"]}
    grey = lambda v: max(int(v[i:i + 2], 16) for i in (0, 2, 4)) - min(int(v[i:i + 2], 16) for i in (0, 2, 4)) < 6      # noqa: E731
    seen = [v for i in data for tc in proto[i].findall(A + "tc") if (v := tint(tc)) and not grey(v)]
    pal = sorted(set(seen), key=lambda v: -sum(int(v[i:i + 2], 16) * w for i, w in ((0, .3), (2, .59), (4, .11))))
    if len(pal) < 4 or not all(int(v[:2], 16) >= max(int(v[2:4], 16), int(v[4:], 16)) for v in pal) and not all(int(v[4:], 16) >= int(v[:2], 16) for v in pal):
        return

    def num(c):
        m = re.fullmatch(r"\s*([+-]?[\d,]+(?:\.\d+)?)\s*%?\s*", c.text)
        return float(m[1].replace(",", "")) if m else None
    cells = [[(c, num(c)) for c in r.cells] for r, y in zip(t.rows, rows) if not y.get("keep") and y["like"]]
    hot = [j for j in range(len(t.columns)) if sum(tint(tr.findall(A + "tc")[j]) is not None for tr in (proto[i] for i in data)) >= len(data) * .5]
    col = {j: [r[j][1] for r in cells if r[j][1] is not None] for j in hot}
    mid = [sum(map(abs, v)) / len(v) for v in col.values() if v]
    apart = bool(mid) and max(mid) > 4 * max(min(mid), 1e-9)                 # columns of different units are compared each on its own
    every = [v for q in col.values() for v in q]
    for r in cells:
        for j, (c, v) in enumerate(r):
            if j in hot:
                val = col[j] if apart else every
                if v is None or not val or max(val) == min(val):
                    c.fill.background()
                else:
                    c.fill.solid()
                    c.fill.fore_color.rgb = RGBColor.from_string(pal[round((v - min(val)) / (max(val) - min(val)) * (len(pal) - 1))])


def _names_row(r: dict, x: Slot) -> bool:
    """True when this row is column names, so it must take the sample's header (row 0)."""
    cs = list(r.get("c") or [])
    if r.get("keep") and int(r.get("like") or 0) == 0:
        return True
    if not cs or not x.was:
        return False
    fig = re.compile(r"^\s*[+-]?[\d,]+(?:\.\d+)?\s*%?\s*$")
    nums = sum(1 for c in cs if fig.match(str(c or "")))
    head = x.was[0].get("c") or []
    head_n = sum(1 for c in head if fig.match(str(c or "")))
    return nums * 2 <= len(cs) and head_n * 2 <= max(1, len(head))


def _spans(t) -> None:
    """Rows were left out, used twice or put in another order: a merged cell covers the cells under it that belong to it and no more, a covered
    cell without one stands on its own again, and nothing is written where nobody sees it."""
    trs = [r._tr.findall(A + "tc") for r in t.rows]
    for c in range(max(map(len, trs), default=0)):
        top = None
        for tcs in trs:
            tc = tcs[c] if c < len(tcs) else None
            if tc is None:
                top = None
            elif tc.get("vMerge") and top is not None:
                top.set("rowSpan", str(int(top.get("rowSpan", 1)) + 1))
                for w in tc.iter(A + "t"):
                    w.text = ""
            else:
                if tc.attrib.pop("vMerge", None):           # it was covered: it takes the look of a cell of its column that was seen
                    seen = next((q[c] for q in trs[1:] if c < len(q) and q[c] is not tc and not q[c].get("vMerge") and q[c].find(A + "tcPr") is not None), None)
                    if seen is not None:
                        if tc.find(A + "tcPr") is not None:
                            tc.remove(tc.find(A + "tcPr"))
                        tc.append(copy.deepcopy(seen.find(A + "tcPr")))
                top = tc if int(tc.get("rowSpan", 1)) > 1 else None
                tc.attrib.pop("rowSpan", None)
                if top is not None:
                    top.set("rowSpan", "1")
        for tcs in trs:
            if c < len(tcs) and tcs[c].get("rowSpan") == "1":
                tcs[c].attrib.pop("rowSpan")


def _fill_table(shape, x: Slot, rows: list[dict]) -> float:
    """Rows of the sample copied and filled. Returns the height the table takes."""
    t = shape.table
    proto = [copy.deepcopy(r._tr) for r in t.rows]
    if rows and _names_row(rows[0], x):
        rows = [{**rows[0], "like": 0}, *rows[1:]]
    body = [i for i in range(1, len(proto))] or ([0] if proto else [])
    if body and len(rows) > len(proto):
        head = 1 if rows and int(rows[0].get("like") or 0) == 0 else 0
        rows = [{**r, "like": body[(i - head) % len(body)]} if i >= len(proto) else r for i, r in enumerate(rows)]
    size = None
    if table_height(x, rows) > x.room:
        size = next((z for z in (11, 10.5, 10, 9.5, 9) if table_height(x, rows, z) <= x.room), 9)
    for r in list(t.rows):
        t._tbl.remove(r._tr)
    _widths(t, x, rows)
    for r in rows:
        t._tbl.append(copy.deepcopy(proto[r["like"]]))
    _spans(t)
    spare = max(0.0, min(x.rect[3], x.room) - table_height(x, rows, size))      # a form keeps its height
    loose = min(spare / max(1, sum(not r.get("keep") for r in rows)), 16)
    for i, r in enumerate(rows):
        row = t.rows[i]
        base = size if size is not None else float(x.looks.get(r["like"], 12) or 12)
        one = [r]
        row.height = Pt(max(18, table_height(x, one, base)) + (0 if r.get("keep") else loose))
        if r.get("keep"):
            continue
        cs = list(r.get("c") or [])
        for i, c in enumerate(row.cells):
            v = cs[i] if i < len(cs) else None
            if v is None or c.is_spanned:
                continue
            f = c.text_frame
            f.word_wrap = True
            first = f.paragraphs[0]
            pr = first._p.find(A + "pPr")
            for el in [e for e in (pr if pr is not None else []) if e.tag.endswith(("buAutoNum", "buChar"))] if "\n" not in v else []:
                pr.remove(el)                   # a lone "1." in a cell of one line
                pr.set("marL", "0")
                pr.set("indent", "0")
            for p in f.paragraphs[1:]:
                f._txBody.remove(p._p)
            look = copy.deepcopy(first._p)
            for _ in v.split("\n")[1:]:                     # every line of a cell has the look of the first, letters and all
                f._txBody.append(copy.deepcopy(look))
            for p, ln in zip(f.paragraphs, v.split("\n")):
                _set_par(p, ln)
                for run in p.runs:
                    run.font.size = Pt(base)
                    run.font.italic = False
                    if x.guide or GUIDE.search(" ".join(x.was[r["like"]]["c"])):
                        run.font.color.rgb = RGBColor(0x26, 0x26, 0x26)
    _heat(t, rows, proto)
    return table_height(x, rows, size) * 1.04 + loose * sum(not r.get("keep") for r in rows)


def _under(q, shape) -> None:
    """Same place in the stack as the photo it replaces."""
    if shape is not None:
        el = shape._element
        while el.getparent().tag.endswith("}grpSp"):
            el = el.getparent()
        el.addprevious(q._element)


def _picture(sl, shape, rect, blob: bytes, whole: bool) -> None:
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(blob)))
    im = im.convert("RGB") if im.mode != "RGBA" else Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
    x, y, w, h = rect
    if whole:
        k = min(w / im.width, h / im.height)
        nw, nh = im.width * k, im.height * k
        x, y, w, h = x + (w - nw) / 2, y + (h - nh) / 2, nw, nh
    else:
        im = ImageOps.fit(im, (max(1, int(1400 * min(1, w / h))), max(1, int(1400 * min(1, h / w)))))
    im.thumbnail((1800, 1800))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    b.seek(0)
    pic = sl.shapes.add_picture(b, Pt(x), Pt(y), Pt(w), Pt(h))
    _under(pic, shape)


def _tiles(rect, items: list[dict], pics: dict, gap: float) -> list[tuple]:
    """Rows of tiles over a wall: a drawing takes more width than a photo, a photo about its own shape."""
    x, y, w, h = rect
    if len(items) == 1:
        return [rect]

    def share(q):
        if "pic" in q:
            a, b = (float(v) for v in re.match(r"(\d+)x(\d+)", pics[q["pic"]]["size"]).groups())
            return min(2.2, max(.7, a / b))
        return (2.6 if visuals.form(q["draw"]) in LONG else {"kpis": 1.6, "chart": 1.9}.get(q["draw"]["type"], 2.3)) if "draw" in q else 1.1
    n = len(items)
    rows = min(range(1, n + 1), key=lambda k: abs(w / (h / k) - sum(map(share, items)) / k))
    per, out, cur, target = [], [], [], sum(map(share, items)) / rows
    for q in items:
        if cur and len(per) < rows - 1 and sum(map(share, cur)) + share(q) / 2 > target:
            per.append(cur)
            cur = []
        cur.append(q)
    per.append(cur)
    rh = (h - gap * (len(per) - 1)) / len(per)
    for i, row in enumerate(per):
        tot, cx = sum(map(share, row)), x
        for q in row:
            cw = (w - gap * (len(row) - 1)) * share(q) / tot
            out.append((cx, y + i * (rh + gap), cw, rh))
            cx += cw + gap
    return out


def _need(sl, rect, text: str, ink: Ink, lang: str) -> None:
    x, y, w, h = rect
    q = _rect(sl, x, y, w, h, RGBColor(0xFF, 0xF7, 0xE6), RGBColor(0xD4, 0x88, 0x06), dash=True)
    q.name = "photo to add: " + text
    z = max(9, min(ink.base, w / 7))
    _say(sl, x + 4, y + 4, w - 8, h - 8, [("放照片" if lang == "zh" else "Photo", z, True, RGBColor(0xAD, 0x6A, 0x00)), (text, z * .8, False, RGBColor(0x7A, 0x4A, 0x00))], PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)


def _chart_part(old):
    from pptx.opc.packuri import PackURI
    from pptx.parts.chart import ChartPart
    root = etree.fromstring(old.blob)
    for tag in ("externalData", "userShapes"):                      # the old workbook and the notes drawn on the old numbers stay behind
        for e in root.findall(C + tag):
            root.remove(e)
    return ChartPart.load(PackURI(str(old.package.next_partname("/ppt/charts/chart%d.xml"))), old.content_type, old.package, etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True))


ACCENTS = ["5B9BD5", "ED7D31", "A9D08E", "FFC000", "4472C4", "70AD47"]


def _theme_accents(shape) -> list[str]:
    """accent1..6 from the slide theme, else the Office defaults."""
    try:
        master = shape.part.slide_layout.slide_master
        theme = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
        named = {m[0]: m[1].upper() for m in re.findall(r"<a:(accent\d)>\s*<a:srgbClr val=\"(\w{6})\"", theme.blob.decode("utf-8", "ignore"), re.I)}
        out = [named[k] for k in sorted(named, key=lambda x: int(re.sub(r"\D", "", x) or 0))]
        if out:
            return out
    except Exception:
        pass
    return list(ACCENTS)


def _series_hex(s) -> str:
    sp = s._element.find(C + "spPr")
    if sp is None:
        return ""
    rgb = sp.find(f".//{A}srgbClr")
    return (rgb.get("val") or "").upper() if rgb is not None else ""


def _paint_series(s, hex6: str) -> None:
    """Give this series its own solid colour, including the line of a line chart."""
    val = hex6.lstrip("#").upper()
    el = s._element
    sp = el.find(C + "spPr")
    if sp is None:
        sp = etree.SubElement(el, C + "spPr")
    for tag in (A + "solidFill", A + "gradFill", A + "noFill", A + "pattFill"):
        for e in list(sp.findall(tag)):
            sp.remove(e)
    fill = etree.SubElement(sp, A + "solidFill")
    etree.SubElement(fill, A + "srgbClr").set("val", val)
    ln = sp.find(A + "ln")
    if ln is not None:
        for e in list(ln.findall(A + "solidFill")):
            ln.remove(e)
        lf = etree.SubElement(ln, A + "solidFill")
        etree.SubElement(lf, A + "srgbClr").set("val", val)


def _fill_chart(shape, v: dict, rect: tuple, poster: bool) -> None:
    """New numbers in the chart of the sample: its type, colours and fonts stay, whatever was set for the old numbers goes."""
    from pptx.chart.data import CategoryChartData
    c, cs = shape.chart, shape.chart._chartSpace
    n_old = len(list(c.plots[0].series)) if c.plots else 0
    pts = [p for p in cs.iter(C + "dPt")]
    tint = [etree.tostring(p.find(C + "spPr")) for p in pts if p.find(C + "spPr") is not None]
    first = next(iter(c.plots[0].series), None)
    old = [x if x is not None else 0 for x in first.values] if first is not None else []
    marked = [int(p.find(C + "idx").get("val")) for p in pts if p.find(C + "spPr") is not None and tint.count(etree.tostring(p.find(C + "spPr"))) == min(map(tint.count, tint))] if len(set(tint)) > 1 or len(tint) == 1 else []
    by = None
    if len(marked) == 1 and len(c.plots[0].series) == 1 and marked[0] < len(old):
        by = "max" if old[marked[0]] == max(old) else "min" if old[marked[0]] == min(old) else "last" if marked[0] == len(old) - 1 else None
    colour = {k: copy.deepcopy(p.find(C + "spPr")) for p in pts if p.find(C + "spPr") is not None for k in ["mark" if int(p.find(C + "idx").get("val")) in marked else "rest"]}
    for tag in ("dPt", "dLbl", "trendline", "errBars"):
        for e in list(cs.iter(C + tag)):
            e.getparent().remove(e)
    line, given = "LINE" in str(c.chart_type), [y for q in v["series"] for y in q["values"] if y is not None]
    for ax in cs.iter(C + "valAx"):
        sc = ax.find(C + "scaling")
        tight = line and sc is not None and sc.find(C + "min") is not None and float(sc.find(C + "min").get("val")) != 0
        for tag in ("max", "min"):
            if sc is not None and (e := sc.find(C + tag)) is not None and not (tag == "min" and float(e.get("val")) == 0):
                sc.remove(e)
        if (e := ax.find(C + "majorUnit")) is not None:
            ax.remove(e)
        if tight and max(given) > min(given) > 0:                    # the sample's axis did not start at 0; neither does this one
            step = 10 ** math.floor(math.log10(max(given) - min(given)))
            low = math.floor((min(given) - (max(given) - min(given)) * .3) / step) * step
            e = etree.SubElement(sc, C + "min")
            e.set("val", f"{max(0, low):g}")
    d = CategoryChartData()
    d.categories = v["labels"]
    for q in v["series"]:
        d.add_series(q["name"], q["values"])
    c.replace_data(d)
    ser = list(c.plots[0].series)
    if len(ser) > n_old:
        pal, used = _theme_accents(shape), {h for h in (_series_hex(s) for s in ser[:n_old]) if h}
        at = n_old
        for s in ser[n_old:]:
            pick = next((p for p in pal[at:] + pal[:at] if p not in used), pal[at % len(pal)])
            _paint_series(s, pick)
            used.add(pick)
            at += 1
    if by and colour.get("mark") is not None and len(ser) == 1:
        val = [x if x is not None else 0 for x in ser[0].values]
        at = val.index(max(val)) if by == "max" else val.index(min(val)) if by == "min" else len(val) - 1
        for i in range(len(val)):
            w = colour["mark"] if i == at else colour.get("rest")
            if w is not None:
                dpt = ser[0]._element.get_or_add_dPt_for_point(i)
                for e in dpt.findall(C + "spPr"):
                    dpt.remove(e)
                dpt.append(copy.deepcopy(w))
    plot, n = c.plots[0], len(v["labels"]) * len(ser)
    pie = bool(re.match(r"PIE|DOUGHNUT", str(c.chart_type)))
    if n <= 36 and rect[2] > n * 9:
        plot.has_data_labels = True
        plot.data_labels.show_value = True
        plot.data_labels.number_format, plot.data_labels.number_format_is_linked = "General", False
        if plot.data_labels.font.size is None:
            plot.data_labels.font.size = Pt(16 if poster else 10)
    c.has_legend = len(ser) > 1 or pie
    if c.has_legend:
        from pptx.enum.chart import XL_LEGEND_POSITION
        c.legend.position, c.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
        c.legend.font.size = Pt(16 if poster else 10)
    if v.get("title"):
        c.has_title = True
        c.chart_title.text_frame.text = v["title"]
        c.chart_title.text_frame.paragraphs[0].runs[0].font.size = Pt(18 if poster else 11)
    else:
        c.has_title = False


def _copy_slide(prs, src):
    new = prs.slides.add_slide(src.slide_layout)
    for s in list(new.shapes):
        s._element.getparent().remove(s._element)
    ids = {}
    for rid, rel in src.part.rels.items():
        if rel.reltype.endswith("/chart"):                       # a chart of its own, so two pages from one sample page can differ
            ids[rid] = new.part.relate_to(_chart_part(rel.target_part), rel.reltype)
        elif not rel.reltype.endswith(("/slideLayout", "/notesSlide")):
            ids[rid] = new.part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref) if rel.is_external else new.part.rels.get_or_add(rel.reltype, rel.target_part)
    bg = src._element.cSld.find("{http://schemas.openxmlformats.org/presentationml/2006/main}bg")
    if bg is not None:
        new._element.cSld.insert(0, copy.deepcopy(bg))
    for el in src.shapes._spTree:
        if not el.tag.endswith(("}nvGrpSpPr", "}grpSpPr")):
            new.shapes._spTree.append(copy.deepcopy(el))
    for el in new._element.iter():
        for k, v in list(el.attrib.items()):
            if k.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}") and v in ids:
                el.set(k, ids[v])
    return new


def build(s: Sample, pages: list[dict], pics: dict[str, dict], lang: str = "zh", frame: dict[str, str] | None = None) -> bytes:
    prs, ink = s.prs, Ink(s)
    src = list(prs.slides)
    ids = prs.slides._sldIdLst
    old, queue = list(ids), list(pages)
    while queue:
        pg = queue.pop(0)
        page = s.pages[pg["like"] - 1]
        sl = _copy_slide(prs, src[pg["like"] - 1])
        ink.at = len(prs.slides) - len(old)
        if pg.get("as_is"):
            _drop_dead_parts(sl)
            continue
        here = [x for x, _ in _all(sl.shapes)]
        low, dead = s.H * .12, []
        for q in here if frame else []:             # source line, period: the same new words on every page
            if q.has_text_frame and (t := q.text_frame.text.strip()[:80]) in frame:
                if frame[t]:
                    _set_par(q.text_frame.paragraphs[0], frame[t])
                    for extra in q.text_frame.paragraphs[1:]:
                        extra._p.getparent().remove(extra._p)
                else:
                    dead.append(q)
        if page["number"] is not None:
            _set_par(here[page["number"]].text_frame.paragraphs[0], str(len(prs.slides) - len(old)))
        for x in page["slots"]:
            sh, v = here[x.at], pg["slots"].get(x.id, {"drop": True})
            rect = x.rect[:4]
            if x.parts and (x.kind != "diagram" or v != {"keep": True}):
                dead += [here[i] for i in x.parts]
            if v == {"drop": True}:
                if x.kind == "text" and getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                    for para in sh.text_frame.paragraphs:
                        for run in para.runs:
                            run.text = ""
                continue
            if x.kind == "text":
                box = x.rect
                if v != {"keep": True}:
                    _wider(sl, sh, x, v, s.W)
                    _fill_text(sh, x, v)
                paras = [(_plain(y["text"]), x.looks[y["look"]]["size"], *x.looks[y["look"]]["air"]) for y in v] if isinstance(v, list) else [(_plain(t), x.looks[k]["size"], *x.looks[k]["air"]) for k, t in zip(x.order, x.was)]
                low = max(low, rect[1] + min(max(height(paras, x.rect[4]) + 8, 0), max(x.room, rect[3])))
                x.rect = box                    # the next page made from this sample page starts from the sample again
            elif x.kind == "table":
                low = max(low, rect[1] + _fill_table(sh, x, v))
            elif "chart" in v:
                _fill_chart(sh, v["chart"], rect, ink.poster)
                low = max(low, rect[1] + rect[3])
            else:
                many = v.get("items") or [v]
                for q, box in zip(many, _tiles(rect, many, pics, s.H * .006)):
                    if "pic" in q:
                        p = pics[q["pic"]]
                        if ink.poster and p.get("whole"):
                            _under(_rect(sl, *box, WHITE), sh if len(many) == 1 else None)
                        _picture(sl, sh if len(many) == 1 else None, box, p["blob"], bool(p.get("whole")))
                    elif "draw" in q:
                        draw(sl, box, q["draw"], ink)
                    else:
                        _need(sl, box, q["need"], ink, lang)
                low = max(low, rect[1] + rect[3])
                dead.append(sh)
        off = [x.rect for x in page["slots"] if x.kind == "text" and pg["slots"].get(x.id, {"drop": True}) == {"drop": True}]
        if off:                                     # the dot or number mark of a step that is not there any more goes with its words
            on = [x.rect for x in page["slots"] if x.kind == "text" and x.rect not in off]
            by = lambda o, r: r[0] - s.W * .02 <= o[0] + o[2] / 2 <= r[0] + r[2] and -s.H * .07 <= o[1] + o[3] / 2 - (r[1] + r[3] / 2) <= s.H * .07       # noqa: E731
            dead += [q for q, o in _all(sl.shapes) if o[2] < s.W * .03 and o[3] < s.H * .05 and q.shape_type != 13 and not (q.has_text_frame and q.text_frame.text.strip()) and any(by(o, r) for r in off) and not any(by(o, r) for r in on)]
        if pg.get("new"):
            keep = here[s.slots[page["title"]].at] if page["title"] else None
            mine = {x.at for x in page["slots"]}
            for i, (q, orig) in enumerate(zip(here, list(_all(src[pg["like"] - 1].shapes)))):
                r = orig[1]
                body = s.H * .1 < r[1] + r[3] / 2 < s.H * .935 and (s._sign(*orig) or ("",))[0] != "pic"
                if q is not keep and (i in mine or body) and q not in dead and not (r[2] > s.W * .9 and r[3] > s.H * .5):
                    dead.append(q)
        dead += [q for q, r in _all(sl.shapes) if r[1] > s.H or r[0] > s.W or r[1] + r[3] < 0 or r[0] + r[2] < 0]
        for q in dead:
            if q._element.getparent() is not None:
                _gone(q)
        for g in [g for g in sl.shapes if g.shape_type == 6 and not any(x.has_text_frame and x.text_frame.text.strip() or x.shape_type == 13 for x, _ in _all(g.shapes))]:
            if any(q._element is not None and pg.get("new") for q in dead):
                _gone(g)
        left = _add(sl, s, ink, pg["add"], low, pics, s.under[pg["like"] - 1])
        name = pg["slots"].get(page["title"]) if page["title"] else None
        if left and isinstance(name, list) and not pg.get("more") and (len(left) > 1 or "pic" in left[0]):      # too much for this page: it goes on, nothing is lost
            title = [{**name[0], "text": name[0]["text"] + ("（续）" if lang == "zh" else " (continued)")}, *name[1:]]
            queue.insert(0, {"like": pg["like"], "new": True, "more": True, "slots": {page["title"]: title}, "add": left, "notes": ""})
            left = []
        pg["no_room"] = [b.get("head") or b.get("title") or b.get("type") or b.get("pic") for b in left]
        if pg.get("notes"):
            sl.notes_slide.notes_text_frame.text = pg["notes"]
        _drop_dead_parts(sl)
        for q in sl.shapes:
            c = q._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr")
            if c is not None and c.get("descr"):
                del c.attrib["descr"]
        t = sl._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}timing")
        if t is not None:                       # animations name shapes that are gone
            sl._element.remove(t)
    from . import graft
    s.no_fit, s.drawn = graft.put(ink.todo, ink.accent, lang), ink.drawn
    for el in old:
        prs.part.drop_rel(el.rId)
        ids.remove(el)
    for sec in prs.part._element.findall(".//{*}sectionLst"):
        sec.getparent().getparent().remove(sec.getparent())
    cp = prs.core_properties
    cp.author = cp.last_modified_by = cp.comments = cp.keywords = cp.subject = cp.category = ""
    cp.title = ""
    b = io.BytesIO()
    from ..pptx_out import flat
    flat(prs)
    prs.save(b)
    return _clean_package(b.getvalue())


def blocks_of(pg: dict, n: int) -> list[tuple[dict, str]]:
    """Every drawing of a page with a name that lasts."""
    out = [(q["draw"], f"{n}-{i}-{k}") for i, v in pg["slots"].items() if isinstance(v, dict) for k, q in enumerate(v.get("items") or [v]) if "draw" in q]
    return out + [(b, f"{n}-add-{k}") for k, b in enumerate(pg["add"]) if "pic" not in b]


def free_below(s: Sample, low: float) -> tuple[float, float, float, float]:
    mx = s.W * .05
    return mx, low + s.H * .015, s.W - 2 * mx, s.H * (.855 if s.H < s.W else .9) - low - s.H * .015


def _empty(sl, s: Sample, z: float, taken: list) -> tuple | None:
    """The largest empty rectangle of the page, when a drawing fits it."""
    nx, ny = 48, 30
    cw, ch = s.W / nx, s.H / ny
    busy = [[y < 4 or y >= ny * .87 or x < 2 or x >= nx - 2 for x in range(nx)] for y in range(ny)]
    for q in [r for o, r in _all(sl.shapes) if o.shape_type != 6 and not (r[2] > s.W * .9 and r[3] > s.H * .7)] + [tuple(t) for t in taken]:
        for y in range(max(0, int((q[1] - z * .8) // ch)), min(ny, int((q[1] + q[3] + z * .8) // ch) + 1)):
            for x in range(max(0, int((q[0] - z) // cw)), min(nx, int((q[0] + q[2] + z) // cw) + 1)):
                busy[y][x] = True
    best, tall = (0, None), [0] * nx
    for y in range(ny):
        tall = [0 if busy[y][x] else tall[x] + 1 for x in range(nx)]
        for x in range(nx):
            lo = 99
            for e in range(x, nx):
                lo = min(lo, tall[e])
                if not lo:
                    break
                w, h = (e - x + 1) * cw, lo * ch
                if w > z * 13 and h > z * 7 and w * h > best[0]:
                    best = (w * h, (x * cw, (y - lo + 1) * ch, w, h))
    return best[1]


def _add(sl, s: Sample, ink: Ink, blocks: list[dict], low: float, pics: dict, under: list = ()) -> list[dict]:
    """Draws the blocks into the free part of the page; returns those that found no room."""
    x, y, w, h = free_below(s, low)
    left = []
    while blocks and h < (4.2 if len(blocks) == 1 and blocks[0].get("type") == "kpis" else 8) * ink.base * (1 if len(blocks) < 3 else 1.8):
        left, blocks = [blocks[-1], *left], blocks[:-1]
    z = ink.base
    for b in list(left):                        # no room under the last line: is there an empty part anywhere else?
        box = _empty(sl, s, z, [*under, *(r for q, r, *_ in ink.todo if q is sl), *([free_below(s, low)] if blocks else [])])
        if box and "pic" not in b:
            draw(sl, box, b, ink, b.get("head") or "")
            left.remove(b)
    if not blocks:
        return left
    if blocks and h < ink.base * 7:
        blocks = [{**b, "head": "", "title": ""} for b in blocks]
    want = {"cards": 1.4, "chart": 1.7, "table": 1.7}
    z, gap = ink.base, s.H * .02
    band = [b for b in blocks if "pic" not in b and (b["type"] == "kpis" or visuals.form(b) in LONG)][:1] if len(blocks) > 2 or w <= h * 1.3 else []
    rest = [b for b in blocks if b not in band]
    cols = (3 if len(rest) == 3 and w > h * 1.5 else 2) if len(rest) > 1 and w > h * 1.1 else 1
    rows = [rest[i:i + cols] for i in range(0, len(rest), cols)]
    tall = [max(want.get(b.get("type"), 1.6) for b in r) for r in rows]
    fixed = min(h * .45, z * (10.5 if band[0]["type"] == "kpis" else 11) + (z * 2 if ink.poster else 0)) if band else 0
    if not rows:
        fixed = h
    free = h - fixed - gap * (len(rows) - 1 + (1 if band and rows else 0))
    plan = [(r, free * t / sum(tall)) for r, t in zip(rows, tall)]
    if band:
        plan.insert(0 if band[0]["type"] == "kpis" else len(plan), (band, fixed))
    for r, rh in plan:
        cw = (w - gap * (len(r) - 1)) / len(r)
        for i, b in enumerate(r):
            box = (x + i * (cw + gap), y, cw, rh)
            if "pic" in b:
                if b.get("head"):
                    z = ink.base
                    _say(sl, box[0], box[1], box[2], z * 1.5, [(b["head"], z * 1.05, True, WHITE if ink.poster else ink.dark)])
                    box = (box[0], box[1] + z * 1.8, box[2], box[3] - z * 1.8)
                _picture(sl, None, box, pics[b["pic"]]["blob"], True)
            else:
                draw(sl, box, b, ink, b.get("head") or "")
        y += rh + gap
    return left


# ------------------------------------------------------------------ the finished file

def _words(blob: bytes) -> list[str]:
    out = []
    for sl in Presentation(io.BytesIO(blob)).slides:
        for x, _ in _all(sl.shapes):
            if getattr(x, "has_table", False) and x.has_table:
                out += [c.text for r in x.table.rows for c in r.cells]
            elif x.has_text_frame:
                out += [p.text for p in x.text_frame.paragraphs]
    return [t for t in out if t.strip()]


def check(s_was: list[str], kept: list[str], pages: list[dict], blob: bytes, lines: dict[str, str],
          frame: list[str] | None = None) -> dict:
    now = _words(blob)
    flat = re.sub(r"\s", "", "\n".join(now))
    mat = re.sub(r"\s", "", " ".join(lines.values()))
    said = [y["text"] for p in pages for v in p["slots"].values() if isinstance(v, list) for y in v if "text" in y] + [q for p in pages for v in p["slots"].values() if isinstance(v, list) for y in v if y.get("c") for c in y["c"] if c for q in c.split("\n")]
    lost = [t for t in dict.fromkeys(said) if len(q := re.sub(r"\s", "", _plain(t))) > 3 and q not in flat]
    mine = {re.sub(r"\s", "", _plain(t)) for t in said}
    held = list(kept) + [t for t in (frame or []) if t]
    foot = re.sub(r"\s", "", "".join(_plain(t) for t in (frame or []) if t))
    left = [t for t in dict.fromkeys(s_was) if re.sub(r"\s", "", _plain(t)) not in mine and not any(re.sub(r"\s", "", _plain(t)) in q for q in mine) and len(q := re.sub(r"\s", "", _plain(t))) >= 6 and q in flat and q not in mat and t not in held and q not in foot]
    return {"lost": lost, "left": left}


def pictures(files: list[tuple[str, bytes, str]]) -> dict[str, dict]:
    """(name, bytes, what it shows) -> P1 ... Screens, drawings and tables are shown whole; photos are cropped to their frame."""
    from PIL import Image
    out = {}
    for name, blob, about in files:
        try:
            im = Image.open(io.BytesIO(blob))
            w, h = im.size
        except Exception:
            continue
        small = im.convert("RGB").resize((64, 64))
        flat = im.format == "PNG" or max(small.quantize(24).histogram()) > 64 * 64 * .28
        out[f"P{len(out) + 1}"] = {"name": name, "blob": blob, "about": about, "size": f"{w}x{h}, width/height {w / h:.1f}", "whole": bool(flat)}
    return out


def _ask_slots(ask, system, prompt, images=None):
    try:
        return ask(system, prompt, "slots", images) if images else ask(system, prompt, "slots")
    except TypeError:
        return ask(system, prompt, "slots")


def _tongue(lang: str) -> str:
    return "Simplified Chinese, with the English beside a heading where the sample has both" if lang == "zh" else "English"


def brief(s: Sample, pr: Proof, plan: dict, todo: list[dict], n: int, lang: str, shown: str = "") -> tuple[str, str]:
    """(system, question) for page n of the plan: its slots with their measured room, how they hang together, its facts."""
    from . import same_map
    p = todo[n - 1]
    page, new = s.pages[p["like"] - 1], bool(p.get("new"))
    whole = " / ".join(f"{i}. {q.get('title')}" for i, q in enumerate(todo, 1))
    use = [f for f in p.get("facts") or [] if f in pr.facts]
    mine = "\n".join(f"{i} [{pr.facts[i]['type']}] {pr.facts[i]['when'] + ' ' if pr.facts[i]['when'] else ''}{pr.facts[i]['text']}" for i in dict.fromkeys(use + [i for i, f in pr.facts.items() if f["type"] == "person"][:8]))
    slots = [x for x in s.outline(page) if not new or x["id"] == page["title"]]
    low = max([x.rect[1] + (x.rect[3] if x.kind != "table" else max(x.rect[3], 8 * 30)) for x in page["slots"] if not x.guide or x.kind == "table"] or [0]) if not new else s.H * .15
    room = free_below(s, low)[3] / s.H
    gone, cards, say = same_map.ask(page) if not new else (set(), [], "")
    slots = [x for x in slots if x["id"] not in gone] + cards
    system = WRITE.replace("LANG", _tongue(lang)).replace("CONFIRM", CONFIRM[lang]).replace("FORMS\n", "\n".join(f"  {visuals.SHAPES[f]}" for f in FORMS) + "\n")
    base = (f"Deck: {plan.get('story')}\nPages: {whole}\nThis page: {n}. {p.get('title')}\nMessage: {p.get('point')}\n{'It is a new page.' if new else ''}\n\nSlots:\n" + "\n".join(json.dumps(x, ensure_ascii=False) for x in slots)
            + (f"\n\n{say}" if say else "") + f"\n\nFacts:\n{mine}\n\nPictures:\n" + ("\n".join(ln for ln in shown.split("\n") if ln.split(" ")[0] in (p.get("pics") or [])) or "none for this page"))
    return system.replace("FREE", f"about {round(room * 100)}% of the page height is empty there" if room > .12 else "there is no such part on this page"), base


def write(blob: bytes, files: list[tuple[str, str]], photos: list[tuple[str, bytes, str]], request: str, ask, lang: str = "zh", extra: int = 0, log=lambda t: None, facts: list[dict] | None = None, pages: int | None = None, prior: dict | None = None, only_pages: list[int] | None = None, shots: list | None = None) -> dict:
    """{"pptx", "report"}. facts: collected before (the same papers for a second deck), so they are not read twice.
    prior + only_pages: repair only those pages. shots: rendered pictures of the failing pages."""
    from doc_studio.like import number

    from . import same_map
    s = Sample(blob)
    lines, cut = number(files, "")
    if sum(map(len, lines.values())) < 20:
        raise DeckLikeError("add your own papers first: reports, a spreadsheet, notes, a CV")
    facts = facts or collect(lines, request, ask, log)
    if not facts:
        raise DeckLikeError("nothing in these papers fits the request: say in one line what the deck is for")
    pr, pics = Proof(facts, lines, lang), pictures(photos)
    told = "\n".join(f"{f['id']} [{f['type']}] {f['when'] + ' ' if f['when'] else ''}{f['text']}" for f in facts)
    shown = "\n".join(f"{k} {p['name']} ({p['size']}): {p['about']}" for k, p in pics.items()) or "none"
    log("planning the pages")
    sample = [{"page": p["n"], "role": _page_role(p), "title": " ".join(s.slots[p["title"]].was) if p["title"] else "", "texts": [t[:70] for x in p["slots"] if x.kind == "text" and x.id != p["title"] for t in x.was][:14],
               "charts": sum(x.kind == "chart" for x in p["slots"]), "tables": sum(x.kind == "table" for x in p["slots"]), "photos": sum(x.kind in ("photo", "wall") for x in p["slots"])} for p in s.pages]
    want = _strip_page_inventory(request)
    if prior and isinstance(prior.get("plan"), dict):
        plan = prior["plan"]
    else:
        plan = ask(PLAN.replace("LANG", _tongue(lang)).replace("EXTRA", str(extra)), f"Request: {want}\n\nSample pages:\n{json.dumps(sample, ensure_ascii=False)}\n\nLines on most pages:\n{json.dumps(s.frame, ensure_ascii=False)}\n\nFacts:\n{told}\n\nPictures:\n{shown}", "pages")
    todo, like_bad = _take_plan(plan, s, facts, extra, pages)
    if not todo:
        raise DeckLikeError("the plan names no page of the sample: try again")
    jobs: list[dict] = []
    for n, p in enumerate(todo, 1):
        page, new = s.pages[p["like"] - 1], bool(p.get("new"))
        bye = any(re.search(r"thank|谢谢|感谢|Q\s*&\s*A|the end", " ".join(x.was), re.I) and max(v["size"] for v in x.looks.values()) >= 20 for x in page["slots"] if x.kind == "text")
        if not new and not p.get("facts") and not bye and page["slots"]:        # nothing to say here: the page goes, its old words with it
            continue
        if not new and (page["n"] == len(s.pages) and not p.get("facts") and n == len(todo) or not page["slots"]):
            jobs.append({"n": n, "p": p, "done": {"like": p["like"], "new": False, "as_is": True, "slots": {}, "add": [], "notes": ""}})
            continue
        if only_pages and prior and n not in only_pages:
            old = (prior.get("pages") or [None] * n)[n - 1] if n <= len(prior.get("pages") or []) else None
            if isinstance(old, dict):
                jobs.append({"n": n, "p": p, "done": old})
                continue
        shot = shots[n - 1] if shots and n <= len(shots) else None
        sy, base = brief(s, pr, plan, todo, n, lang, shown)
        base += "\n\nThe attached picture is the rendered page. Fix only the slots that fail on it." if shot else ""
        jobs.append({"n": n, "p": p, "page": page, "new": new, "sy": sy, "base": base, "shot": shot})
    work, count = [j for j in jobs if "done" not in j], [0]

    def first(j):
        j["got"] = _ask_slots(ask, j["sy"], j["base"], [j["shot"]] if j.get("shot") else None)
        count[0] += 1
        log(f"wrote {count[0]} of {len(work)} pages: {j['p'].get('title')}")

    def second(j):
        j["again"] = _ask_slots(ask, j["sy"], j["base"] + "\n\nYour last answer:\n" + json.dumps(j["got"], ensure_ascii=False) + "\n\nReturn it again, complete, with these put right:\n" + "\n".join(f"- {f}" for f in j["fix"]), [j["shot"]] if j.get("shot") else None)
    together(first, work)
    for j in work:                                  # the proof runs in page order, so the report reads in page order
        mark = len(pr.off)
        j["val"], j["fix"] = prove(s, j["page"], j["got"], pr, pics, j["new"], j["p"])
        j["off"] = pr.off[mark:]
        del pr.off[mark:]
    bad = [j for j in work if j["fix"]]
    if bad:
        log(f"{len(bad)} page(s) to put right")
        together(second, bad)
    for j in bad:
        val, fix = prove(s, j["page"], j["again"], pr, pics, j["new"], j["p"])
        off = list(pr.off)
        pr.off.clear()
        val["slots"] = _prefer_proved(j["page"], j["val"]["slots"], val["slots"])
        pick = fix if len(fix) <= len(j["fix"]) else j["fix"]
        if len(fix) <= len(j["fix"]):
            j["off"] = off
        j["val"] = val
        j["fix"] = pick
    pages = [j["done"] if "done" in j else {"like": j["p"]["like"], "new": j["new"], **j["val"]} for j in jobs]
    while len(pages) > 1 and _thin_page(pages[-1]):
        pages.pop()
    pr.off = [o for j in work for o in j["off"]]
    open_ = [f"page {j['n']} {f}" for j in work for f in j["fix"]]
    given = [q for p in pages for v in [*p["slots"].values(), *p["add"]] if isinstance(v, dict) for q in v.get("items") or [v]]
    used = [v["pic"] for v in given if "pic" in v]
    whole = {p["like"] for p in pages if p.get("as_is") and s.pages[p["like"] - 1]["slots"]}
    was = [t for g in s.pages if g["n"] not in whole for x in g["slots"] for t in ([c for r in x.was for c in r["c"]] if x.kind == "table" else x.was)]
    kept = [t for p in pages for i, v in p["slots"].items() if v == {"keep": True} for t in s.slots[i].was] + [c for p in pages for i, v in p["slots"].items() if isinstance(v, list) for r in v if r.get("keep") for c in s.slots[i].was[r["like"]]["c"]]
    log("building")
    frame = {}
    for i, t in s.frame.items():
        if _hold_frame(t):
            continue
        new = (plan.get("frame") or {}).get(i)
        if isinstance(new, str) and new.strip() != t:
            frame[t] = new.strip() if not new.strip() or pr.ok(new, list(pr.facts), f"frame {i}") else ""
    for n, pg in enumerate(pages):
        for q, uid in blocks_of(pg, n):
            q["uid"] = uid
    changed = visuals.vary([[(q, 2.0) for q, _ in blocks_of(pg, n)] for n, pg in enumerate(pages)], len(facts), 1)
    for n, pg in enumerate(pages):              # a changed block is a new one: it gets its name and heading back
        for q, uid in blocks_of(pg, n):
            q["uid"] = uid
            q.setdefault("head", "")
    out = build(s, json.loads(json.dumps(pages)), pics, lang, frame)
    count = len(Presentation(io.BytesIO(out)).slides)
    frame_keep = [t for t in s.frame.values() if t not in frame]
    end = check(was, kept, pages, out, lines, frame_keep)
    need = [f"page {n}: {q['need']}" for n, p in enumerate(pages, 1) for v in p["slots"].values() if isinstance(v, dict) for q in v.get("items") or [v] if "need" in q]
    emptied = [f"page {n}: title empty" for n, p in enumerate(pages, 1)
               if n <= len(s.pages) and s.pages[n - 1].get("title")
               and (p.get("slots") or {}).get(s.pages[n - 1]["title"]) == {"drop": True}]
    thin = [f"page {n}: empty apart from title" for n, p in enumerate(pages, 1) if _thin_page(p) and not p.get("as_is")]
    header_only = []
    used_like = {p["like"] for p in pages}
    missing, no_bars = [], []
    for n, p in enumerate(pages, 1):
        sp = s.pages[p["like"] - 1] if p.get("like") else None
        if not sp:
            continue
        for x in sp["slots"]:
            v = (p.get("slots") or {}).get(x.id)
            if _header_only(x, v):
                header_only.append(f"page {n}: table has only its header")
            if x.kind == "chart" and not _slot_empty(x, v) and not _chart_has_bars(out, n - 1):
                no_bars.append(f"page {n}: chart has no bars")
            if isinstance(v, list) and any(_fragment_row(r.get("c")) for r in v if isinstance(r, dict)):
                header_only.append(f"page {n}: table cells look like fragments of one cell")
    for sp in s.pages:
        role = _page_role(sp)
        if role not in ("chart", "table"):
            continue
        if sp["n"] not in used_like:
            if (role == "chart" and _series_facts(facts)) or (role == "table" and _row_facts(facts)):
                missing.append(f"page {sp['n']}: {role} missing")
            continue
        pg = next(p for p in pages if p["like"] == sp["n"])
        for x in sp["slots"]:
            if x.kind in ("chart", "table") and _slot_empty(x, (pg.get("slots") or {}).get(x.id)):
                missing.append(f"page {sp['n']}: {x.kind} empty")
    for n, p in enumerate(pages, 1):
        sp = s.pages[p["like"] - 1] if p.get("like") and not p.get("as_is") else None
        if not sp:
            continue
        for x in sp["slots"]:
            if x.guide:
                continue
            v = (p.get("slots") or {}).get(x.id)
            if _slot_empty(x, v):
                emptied.append(f"page {n}: {x.id} empty")
    empty = emptied + thin + header_only + missing + no_bars
    over = [f"page {n}: \"{a}\" and \"{b}\" are printed over each other" for n, a, b, deep in same_map.clashes(Sample(out), height, width, _side) if deep >= 1]
    src_prs, out_prs = Presentation(io.BytesIO(blob)), Presentation(io.BytesIO(out))
    for n, p in enumerate(pages):
        like = p.get("like")
        if not like or like > len(src_prs.slides) or n >= len(out_prs.slides):
            continue
        want, got_n = len(list(src_prs.slides[like - 1].shapes)), len(list(out_prs.slides[n].shapes))
        if got_n < want:
            empty.append(f"page {n + 1}: shape count {got_n} is not the template {want}")
    like_out = [f"like {v} is not a sample page" for v in like_bad]
    total_off = _table_total_flags(facts, lines)
    return {"pptx": out, "facts": facts, "plan": plan, "pages": pages, "frame": frame, "drawn": s.drawn,
            "report": {"varied": len(changed), "over": over, "ok": not over and not [f for f in open_ if HARD.search(f)] and not end["lost"] and not end["left"] and not cut and not empty and not like_out, "pages": count, "facts": len(facts), "lines": len(lines), "lost": end["lost"], "left": end["left"], "kept": sorted(set(kept) - {""}),
                       "empty": empty, "like_bad": like_out, "totals_off": total_off,
                       "photos_needed": need, "pictures_unused": [p["name"] for k, p in pics.items() if k not in used], "dropped": pr.off, "no_room": [*s.no_fit, *(f"page {n}: {t}" for n, p in enumerate(pages, 1) for t in p.get("no_room") or [])], "open": open_, "frame": [t for t in s.frame.values() if t not in frame], "asks": [str(a)[:200] for a in plan.get("asks") or []][:6], "cut": cut}}
