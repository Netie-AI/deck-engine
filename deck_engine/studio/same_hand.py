"""Hands for a deck in the format of a sample: the finished file is changed where the person points, the rest is not written again.

"Add a row" used to mean: ask the model for the whole deck once more. What was right in the last version could be gone in the
next. Here the file stays and a model (any) gets tools: words, line (and sub line), row (and sub row), card, lane, page. Everything is
found by the words a person sees, never by a number or a code. A step is measured in the file (text over text, words out of
their box, a table past the page) and taken back when it does harm. A figure has to stand in the papers, the page or the wish.
What only the person knows is asked, one question at a time."""
from __future__ import annotations

import copy
import io
import json
import re
import secrets
from collections.abc import Callable
from types import SimpleNamespace

from . import page_flaws, same_map
from .deck_like import EMU, A, Sample, _side, height, width

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
ROUNDS, CALLS = 6, 24
NARROW = 50.0                                               # points: no card is made narrower
SMALL = 8.5                                                 # points: no text is set smaller to make room


WHEN = re.compile(r"\bQ[1-4]\b|\b20\d\d\b|\d{1,2}[-/.]\d{1,2}|\d+ ?月")


class HandError(ValueError):
    pass


TOOLS: dict[str, dict] = {}


def tool(about: str, args: dict[str, str]):
    def keep(f):
        TOOLS[f.__name__] = {"about": about, "args": args, "run": f}
        return f
    return keep


# ------------------------------------------------------------------ paragraphs

def _flat(t: str) -> str:
    return re.sub(r"[\s*=]+", "", str(t)).lower()


def _text(p) -> str:
    return "".join(t.text or "" for t in p.iter(A + "t")).strip()


def _write(p, text: str) -> None:
    """New words in the runs a paragraph has. A bold name before a colon stays the bold name."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)          # what is bold is decided by the runs that are there, stars are no words
    runs = p.findall(A + "r")
    for x in [*p.findall(A + "br"), *p.findall(A + "fld")]:
        p.remove(x)
    if not runs:
        r = p.makeelement(A + "r", {})
        end = p.find(A + "endParaRPr")
        if end is not None:
            look = copy.deepcopy(end)
            look.tag = A + "rPr"
            r.append(look)
            end.addprevious(r)
        else:
            p.append(r)
        r.append(r.makeelement(A + "t", {}))
        runs = [r]
    first = runs[0].find(A + "t").text or ""
    cut = re.match(r".{1,24}?[：:]\s*", text)
    if len(runs) > 1 and cut and re.search(r"[：:]\s*$", first):
        parts = [cut[0], text[cut.end():]]
    else:
        parts = [text]
        if len(runs) > 1:                                   # no name in front: the look of the longest run is the look of the line
            runs = [max(runs, key=lambda r: len(r.find(A + "t").text or "")), *[r for r in runs]]
    keep = runs[:len(parts)]
    for r in p.findall(A + "r"):
        if not any(r is k for k in keep):
            p.remove(r)
    for r, t in zip(keep, parts, strict=True):
        r.find(A + "t").text = t


def _paras(body) -> list:
    return [p for p in body.findall(A + "p") if _text(p)]


def _fill(body, lines: list[str]) -> None:
    """A box or a cell says these lines. Line n looks like line n of before; a last line that looks different stays last."""
    was = _paras(body) or body.findall(A + "p")
    looks = [copy.deepcopy(p) for p in was]
    lines = [str(t).strip() for t in lines if str(t).strip()] or [""]
    for p in body.findall(A + "p"):
        body.remove(p)
    ends = len(lines) >= len(looks) or bool(WHEN.search(lines[-1])) and bool(WHEN.search(_text(looks[-1])))
    for i, t in enumerate(lines):
        k = len(looks) - 1 if i == len(lines) - 1 and i and ends else min(i, max(0, len(looks) - (2 if len(looks) > 2 else 1)))
        p = copy.deepcopy(looks[k])
        _write(p, t)
        body.append(p)


def _sizes(body, factor: float) -> None:
    for r in body.iter(A + "rPr", A + "endParaRPr"):
        if r.get("sz"):
            r.set("sz", str(max(int(SMALL * 100), int(int(r.get("sz")) * factor))))


# ------------------------------------------------------------------ places

def _xf(el):
    if el.tag == P + "graphicFrame":
        return el.find(P + "xfrm")
    pr = el.find(P + "grpSpPr") if el.tag == P + "grpSp" else el.find(P + "spPr")
    return pr.find(A + "xfrm") if pr is not None else None


def _box(el) -> tuple:
    x = _xf(el)
    if x is None or x.find(A + "off") is None:
        raise HandError("this part takes its place from the layout and cannot be moved")
    o, e = x.find(A + "off"), x.find(A + "ext")
    return int(o.get("x")) / EMU, int(o.get("y")) / EMU, int(e.get("cx")) / EMU, int(e.get("cy")) / EMU


def _move(el, x0: float, w0: float, x1: float, w1: float) -> None:
    """What stood in x0..x0+w0 stands in x1..x1+w1, with its share of the width."""
    x, _, w, _ = _box(el)
    k, f = w1 / w0, _xf(el)
    f.find(A + "off").set("x", str(int((x1 + (x - x0) * k) * EMU)))
    f.find(A + "ext").set("cx", str(int(w * k * EMU)))


def _top(shape):
    el = shape._element
    while el.getparent().tag != P + "spTree":
        el = el.getparent()
    return el


def _twin(els: list) -> list:
    """Copies on top of the originals, with ids of their own."""
    tree = els[0].getparent()
    ids = [int(x.get("id")) for x in tree.iter(P + "cNvPr") if (x.get("id") or "").isdigit()]
    n, out, last = max(ids or [1]) + 1, [], max(els, key=lambda e: tree.index(e))
    for e in sorted(els, key=lambda e: tree.index(e)):
        c = copy.deepcopy(e)
        for x in c.iter(P + "cNvPr"):
            x.set("id", str(n))
            n += 1
        last.addnext(c)
        last = c
        out.append(c)
    return out


class Hand:
    """A finished file, what may be said in it, and the steps so far."""

    def __init__(self, blob: bytes, lang: str = "zh", known: str = "", wish: str = ""):
        self.blob, self.lang = blob, lang
        self.steps, self.tried, self.past = [], [], []
        self.known = known + "\n" + wish
        self.load()

    def load(self) -> None:
        self.s = Sample(self.blob)

    def save(self) -> None:
        b = io.BytesIO()
        self.s.prs.save(b)
        self.blob = b.getvalue()
        self.load()

    def page(self, n) -> dict:
        try:
            n = int(n)
        except (TypeError, ValueError):
            n = 0
        if not 1 <= n <= len(self.s.pages):
            raise HandError(f"pages 1 to {len(self.s.pages)}")
        return self.s.pages[n - 1]

    # ---- finding things by their words
    def spots(self, n: int) -> list[tuple[str, str, object, object]]:
        """(name, all words, text body, slot) of every box and every cell."""
        out = []
        for x in self.page(n)["slots"]:
            if x.kind == "text":
                body = x.shape.text_frame._txBody
                ps = _paras(body)
                out.append((_text(ps[0]) if ps else "", "\n".join(map(_text, ps)), body, x))
            elif x.kind == "table":
                for row in x.shape.table.rows:
                    for tc in row._tr.findall(A + "tc"):
                        body = tc.find(A + "txBody")
                        ps = _paras(body)
                        if ps:
                            out.append((_text(ps[0]), "\n".join(map(_text, ps)), body, x))
        return out

    def find(self, n: int, words: str) -> tuple:
        w = _flat(words)
        if not w:
            raise HandError("say which words on the page you mean")
        for same in (lambda a, b: _flat(a) == w, lambda a, b: any(_flat(t) == w for t in b.split("\n")), lambda a, b: _flat(a).startswith(w), lambda a, b: w in _flat(b)):
            hit = [q for q in self.spots(n) if same(q[0], q[1])]
            if len(hit) == 1:
                return hit[0]
            if hit:
                raise HandError(f"\"{words}\" stands in {len(hit)} places on page {n}: " + "; ".join(q[1].replace("\n", " / ")[:40] for q in hit[:5]) + ". Use words that stand in one")
        raise HandError(f"\"{words}\" is not on page {n}. There is: " + "; ".join(q[0][:16] for q in self.spots(n)[:40]))

    # ---- lanes and cards
    def lanes(self, n: int) -> list[dict]:
        page = self.page(n)
        m, by = page.get("map"), {x.id: x for x in page["slots"]}
        if not m or not m["columns"]:
            return []
        pair, out = dict(m["cards"]), []
        tree = self.s.prs.slides[n - 1].shapes._spTree
        for h, c in sorted(m["columns"].items(), key=lambda q: by[q[0]].rect[0]):
            head = by[h]
            cards = [{"name": by[a], "body": by[pair[a]], "els": list(dict.fromkeys([_top(by[a].shape), _top(by[pair[a]].shape)]))} for a in c["cards"]]
            under = [by[i] for i in c["under"]]
            els, mine = list(dict.fromkeys([_top(head.shape), *[_top(x.shape) for x in under]])), {id(e) for q in cards for e in q["els"]}
            low = max([head.rect[1] + head.rect[3], *[x.rect[1] + x.rect[3] for x in under]])
            taken = {id(_top(x.shape)) for x in page["slots"]}
            for e in tree:                                  # plain boxes that belong to the drawing of a card or of the lane
                if e.tag in (P + "sp", P + "pic", P + "grpSp", P + "cxnSp") and id(e) not in taken | mine and e not in els and _xf(e) is not None and _xf(e).find(A + "off") is not None:
                    x, y, w, ht = _box(e)
                    if head.rect[0] - 2 <= x and x + w <= head.rect[0] + head.rect[2] + 2 and head.rect[1] - 2 <= y and y + ht <= low + 2:
                        of = next((q for q in cards if q["name"].rect[0] - 2 <= x and x + w <= q["name"].rect[0] + q["name"].rect[2] + 2), None)
                        (of["els"] if of else els).append(e)
            out.append({"head": head, "els": els, "cards": cards, "under": under, "x": head.rect[0], "w": head.rect[2]})
        return out

    def lane(self, n: int, words: str) -> dict:
        got, w = self.lanes(n), _flat(words)
        if not got:
            raise HandError(f"page {n} has no lanes with cards")
        for same in (lambda t: t == w, lambda t: t.startswith(w), lambda t: w in t):
            hit = [q for q in got if same(_flat(q["head"].was[0]))]
            if len(hit) == 1:
                return hit[0]
        raise HandError(f"no lane \"{words}\". Lanes: " + "; ".join(q["head"].was[0] for q in got))

    def card(self, n: int, words: str) -> tuple[dict, dict]:
        w, all_ = _flat(words), [(q, c) for q in self.lanes(n) for c in q["cards"]]
        for same in (lambda t: t == w, lambda t: t.startswith(w), lambda t: w in t):
            hit = [(q, c) for q, c in all_ if w and same(_flat("".join(c["name"].was)))]
            if len(hit) == 1:
                return hit[0]
        raise HandError(f"no card \"{words}\" on page {n}. Cards: " + "; ".join("".join(c["name"].was) for _, c in all_))

    # ---- is the page still whole
    def harm(self) -> dict[tuple, tuple[float, str]]:
        """Everything that is wrong, one by one: (page, what, where) -> (points, in words). A step may add nothing here."""
        out: dict[tuple, tuple[float, str]] = {}
        for n, a, b, deep in same_map.clashes(self.s, height, width, _side):
            if deep >= 1:
                out[(n, "over", a, b)] = (deep * 12, f"\"{a}\" and \"{b}\" are printed over each other")
        for n, page in enumerate(self.s.pages, 1):
            for x in page["slots"]:
                if x.kind == "table":
                    over = x.rect[1] + sum(max(row.height / EMU, _need(x, i)) for i, row in enumerate(x.shape.table.rows)) - self.s.H * .995
                    if over > 0:
                        out[(n, "table", x.at)] = (over, f"the table runs {over:.0f} pt past the page")
                elif x.kind == "text" and not x.vertical and (q := same_map.ink(x, height, width, _side)):
                    if q[3] > x.rect[3] + 3:
                        out[(n, "tall", x.was[0][:16])] = (q[3] - x.rect[3], f"\"{x.was[0][:16]}\" needs {q[3]:.0f} pt and has {x.rect[3]:.0f}")
                    if q[2] > x.rect[2] + 4 and x.shape.text_frame._txBody.find(A + "bodyPr").get("wrap") == "none":
                        out[(n, "wide", x.was[0][:16])] = (q[2] - x.rect[2], f"\"{x.was[0][:16]}\" is {q[2]:.0f} pt wide in a box of {x.rect[2]:.0f}")
        for f in page_flaws.flaws(self.blob):
            if f["kind"] != "hollow":
                out[(f["page"], *f["key"])] = (99, f"\"{f['words'][:16]}\": {f['why']}")
        return out


def _need(x, i: int) -> float:
    """Points the words of row i need."""
    t, tall = x.shape.table, 0.0
    cols = [c.width / EMU for c in t.columns]
    for k, tc in enumerate(t.rows[i]._tr.findall(A + "tc")):
        if tc.get("vMerge") or tc.get("hMerge") or int(tc.get("rowSpan", 1)) > 1:
            continue
        pr = tc.find(A + "tcPr")
        mar = [int((pr.get(q) if pr is not None else None) or d) / EMU for q, d in (("marL", 91440), ("marR", 91440), ("marT", 45720), ("marB", 45720))]
        w = sum(cols[k:k + int(tc.get("gridSpan", 1))]) - mar[0] - mar[1]
        h = 0.0
        for p in tc.find(A + "txBody").findall(A + "p"):
            z = max([int(r.get("sz")) / 100 for r in p.iter(A + "rPr", A + "endParaRPr") if r.get("sz")] or [12])
            pp = p.find(A + "pPr")
            fix = pp.find(f"{A}lnSpc/{A}spcPts") if pp is not None else None
            ind = int(pp.get("marL", 0)) / EMU if pp is not None else 0
            n = max(1, -(-width(_text(p), z) * 1.03 // max(w - ind, z)))
            h += n * (int(fix.get("val")) / 100 if fix is not None else z * 1.25)
        tall = max(tall, h + mar[2] + mar[3])
    return tall


def _settle(d: Hand, x) -> None:
    """Rows give back the air they do not need, so the table ends on the page."""
    rows = list(x.shape.table.rows)
    need, have = [_need(x, i) for i in range(len(rows))], [r.height / EMU for r in rows]
    room = min(d.s.H * .985 - x.rect[1], max(x.rect[3], sum(have)))
    want = [max(n, h) for n, h in zip(need, have, strict=True)]
    if rows and rows[0]._tr.find(f"{A}tc/{A}tcPr/{A}noFill") is not None:      # arrows are drawn behind this head: it keeps its height
        need[0] = want[0]
    spare, over = sum(w - n for w, n in zip(want, need, strict=True)), sum(want) - room
    if over > 0 and spare > 0:
        k = min(1, over / spare)
        want = [w - (w - n) * k for w, n in zip(want, need, strict=True)]
    for r, w in zip(rows, want, strict=True):
        r.height = int(w * EMU)


# ------------------------------------------------------------------ the tools

@tool("Other words in one place. old: words that stand there now, new: what stands there after. The look stays.", {"page": "int", "old": "str", "new": "str"})
def words(d: Hand, page, old, new):
    w = _flat(old)
    hit = [p for _, _, body, _ in d.spots(page) for p in _paras(body) if w and w in _flat(_text(p))]
    exact = [p for p in hit if _flat(_text(p)) == w]
    hit = exact or hit
    if len(hit) != 1:
        raise HandError(f"\"{old}\" stands in {len(hit)} lines of page {page}: name a whole line that stands there once" if hit else d.find(page, old) and "")
    t = _text(hit[0])
    _write(hit[0], new if exact else t.replace(old, new) if old in t else new)
    return f"「{old}」改成「{new}」" if d.lang == "zh" else f"\"{old}\" is now \"{new}\""


@tool("Many lines of a page at once, for another language, shorter words or another tone. lines: [{old: a whole line as it stands there, new: what stands there after}]. Leave out what stays.", {"page": "int", "lines": "[{old, new}]"})
def lines(d: Hand, page, lines):
    by: dict[str, list] = {}
    for _, _, body, _ in d.spots(page):
        for p in _paras(body):
            by.setdefault(_flat(_text(p)), []).append(p)
    pairs = [(str(q.get("old") or ""), str(q.get("new") or "")) for q in lines if isinstance(q, dict)]
    lost = [a for a, b in pairs if _flat(a) not in by or not b]
    if lost or not pairs:
        raise HandError("these are not whole lines of the page: " + "; ".join(q[:30] for q in lost[:6]))
    for a, b in pairs:
        for p in by[_flat(a)]:
            _write(p, b)
    return f"改了 {len(pairs)} 行文字" if d.lang == "zh" else f"{len(pairs)} lines have other words"


SHADES = {"red": "C00000", "blue": "0070C0", "green": "2E7D32", "orange": "D9730D", "grey": "7F7F7F", "gray": "7F7F7F", "black": "1A1A1A", "white": "FFFFFF", "yellow": "FFF2CC", "light red": "FDECEA", "light blue": "E3F0FB",
          "light green": "E6F4EA", "light grey": "F0F0F0", "main": "accent1", "light main": "accent1+80"}


@tool("How something looks, its words stay: bold, colour, size, colour behind it. in: words that stand in it. part: line, box (a box or a cell), row or column of a table. color, fill: main or light main (colours of this deck), red, blue, green, orange, "
      "grey, black, white, yellow, light red, light blue, light green, light grey, or #RRGGBB when the person names it. size: larger or smaller.", {"page": "int", "in": "str", "part": "str?", "bold": "bool?", "color": "str?", "fill": "str?", "size": "str?"})
def look(d: Hand, page, part="line", bold=None, color="", fill="", size="", **k):
    from .edit import EditError, slides_steps as S
    where, shade = k["in"], lambda c: SHADES.get(str(c).strip().lower(), str(c).strip())
    _, _, body, x = d.find(page, where)
    tcs = []
    if part in ("row", "column") and x.kind == "table":
        rows = [r._tr.findall(A + "tc") for r in x.shape.table.rows]
        i, j = next((i, j) for i, r in enumerate(rows) for j, tc in enumerate(r) if tc.find(A + "txBody") is body)
        tcs = rows[i] if part == "row" else [r[j] for r in rows]
    elif x.kind == "table" and part != "line":
        tcs = [body.getparent()]
    held = [tc.find(A + "txBody") for tc in tcs] or [body]
    ps = [p for b in held for p in b.findall(A + "p")] if part != "line" else [p for p in _paras(body) if _flat(where) in _flat(_text(p))]
    want = {q: v for q, v in (("b", bold), ("color", shade(color) if color else None), ("grow", {"larger": 2, "smaller": -1}.get(size))) if v is not None}
    try:
        for p in ps if want else []:
            for r in S.each_run(p):
                S.dress(r, want, 12)
        if fill and tcs:
            for tc in tcs:
                S.put(S.tcpr(tc), S.fill_of(shade(fill)), S.TCPR, S.D.FILLS)
        elif fill and x.kind == "text":
            S.put(x.shape._element.spPr, S.fill_of(shade(fill)), S.SPPR, S.D.FILLS)
    except EditError as e:
        raise HandError(str(e).split(" | ")[-1]) from None
    if not want and not fill:
        raise HandError("say what changes: bold, color, fill or size")
    return f"「{where}」换了样子" if d.lang == "zh" else f"\"{where}\" looks different"


@tool("A line inside a box, a card or a cell. do: add | set | drop. in: words of that box or its name. at: the line it follows (add) or the line meant (set, drop). sub true: a smaller line that belongs under line `at`.",
      {"page": "int", "in": "str", "do": "str", "text": "str?", "at": "str?", "sub": "bool?"})
def line(d: Hand, page, do, text="", at="", sub=False, **k):
    where = k["in"]
    try:
        body = d.card(page, where)[1]["body"].shape.text_frame._txBody
    except HandError:
        body = d.find(page, where)[2]
    ps = _paras(body)
    ref = next((p for p in ps if at and _flat(at) in _flat(_text(p))), None)
    if at and ref is None:
        raise HandError(f"\"{at}\" is not a line there: " + "; ".join(map(_text, ps)))
    if do == "add":
        if not text:
            raise HandError("the new line has no text")
        if ref is None:
            ref = ps[-1] if ps else body.findall(A + "p")[-1]
        new = copy.deepcopy(ref)
        _write(new, text)
        if sub:
            _under(new, _centred(body, ref))
        while (nxt := ref.getnext()) is not None and nxt.tag == A + "p" and _level(nxt) > _level(ref) and sub:      # after the sub lines that are there
            ref = nxt
        ref.addnext(new)
        return (f"「{where}」加了一{'个子' if sub else ''}行：{text}") if d.lang == "zh" else f"\"{where}\" has a new {'sub ' if sub else ''}line: {text}"
    if ref is None:
        raise HandError("say which line with at")
    if do == "set":
        _write(ref, text)
        return f"「{where}」里「{at}」改成「{text}」" if d.lang == "zh" else f"in \"{where}\", \"{at}\" is now \"{text}\""
    if do == "drop":
        if len(ps) < 2:
            raise HandError("the last line of a box stays: change its words or drop the card")
        body.remove(ref)
        return f"「{where}」去掉了「{at}」" if d.lang == "zh" else f"\"{at}\" left \"{where}\""
    raise HandError("do: add, set or drop")


def _level(p) -> int:
    pp = p.find(A + "pPr")
    return int(pp.get("lvl", 0)) if pp is not None else 0


def _centred(body, p) -> bool:
    pp, up = p.find(A + "pPr"), body.find(f"{A}lstStyle/{A}lvl1pPr")
    how = (pp.get("algn") if pp is not None else None) or (up.get("algn") if up is not None else None)
    if how is None and (sp := body.getparent()) is not None and sp.tag == P + "sp" and sp.find(P + "style") is not None:
        how = "ctr"                                         # a drawn shape sets its words in the middle unless it says otherwise
    return how == "ctr"


def _under(p, centred: bool = False) -> None:
    pp = p.find(A + "pPr")
    if pp is None:
        pp = p.makeelement(A + "pPr", {})
        p.insert(0, pp)
    z = max([int(r.get("sz")) for r in p.iter(A + "rPr") if r.get("sz")] or [1200])
    pp.set("lvl", str(min(8, _level(p) + 1)))
    if centred:
        pp.set("algn", "ctr")
        pp.set("marL", "0")
        pp.set("indent", "0")
    else:
        pp.set("marL", str(int(pp.get("marL", 0)) + int(z * 127 * 1.2)))
    for q in list(pp):
        if q.tag in (A + "buNone", A + "buChar", A + "buAutoNum"):
            pp.remove(q)
    if not centred:
        bu = pp.makeelement(A + "buChar", {"char": "-"})
        k = next((i for i, c in enumerate(pp) if c.tag in (A + "tabLst", A + "defRPr", A + "extLst")), len(pp))
        pp.insert(k, bu)
    for r in p.iter(A + "rPr"):
        r.set("sz", str(max(int(SMALL * 100), int(int(r.get("sz") or z) * .9))))
        r.set("b", "0")


@tool("A row of a table. do: add | set | drop. at: words of the row it follows (add) or of the row meant. cells: {column title: text}, only the columns you change; several lines in a cell with \\n. "
      "A new row belongs to the merged group it follows (a sub row); give the group column a text of its own to start a new group.", {"page": "int", "do": "str", "at": "str", "cells": "{column: text}?"})
def row(d: Hand, page, do, at, cells=None):
    tables = [x for x in d.page(page)["slots"] if x.kind == "table"]
    if not tables:
        raise HandError(f"page {page} has no table")
    w, hits = _flat(at), []
    for x in tables:
        for i, r in enumerate(x.shape.table.rows):
            t = [_flat(_text_of(tc)) for tc in r._tr.findall(A + "tc") if not tc.get("vMerge")]
            if any(w and w in q for q in t):
                hits.append((x, i, any(q == w for q in t)))
    hits = [h for h in hits if h[2]] or hits
    if len(hits) != 1:
        raise HandError(f"\"{at}\" stands in {len(hits)} rows. Name words of one row")
    x, i, _ = hits[0]
    tr, trs = x.shape.table.rows[i]._tr, [r._tr for r in x.shape.table.rows]
    head = [_text_of(tc) for tc in trs[0].findall(A + "tc")]
    put = {}
    for k, v in (cells or {}).items():
        c = next((j for j, h in enumerate(head) if _flat(h) == _flat(k)), None)
        if c is None:
            c = next((j for j, h in enumerate(head) if _flat(k) and _flat(k) in _flat(h)), None)
        if c is None:
            raise HandError(f"no column \"{k}\". Columns: {', '.join(head)}")
        put[c] = str(v)
    tcs = lambda r: r.findall(A + "tc")      # noqa: E731
    top = lambda r, c: next(q for q in range(trs.index(r), -1, -1) if not tcs(trs[q])[c].get("vMerge"))      # noqa: E731
    if do == "drop":
        if len(trs) < 3:
            raise HandError("the last row of a table stays")
        if i == 0:
            raise HandError("the title row stays")
        for c, tc in enumerate(tcs(tr)):
            if tc.get("vMerge"):
                o = tcs(trs[top(tr, c)])[c]
                o.set("rowSpan", str(int(o.get("rowSpan", 1)) - 1))
            elif int(tc.get("rowSpan", 1)) > 1:             # the group keeps its name on the next row
                nx = tcs(trs[i + 1])[c]
                nx.attrib.pop("vMerge", None)
                nx.set("rowSpan", str(int(tc.get("rowSpan")) - 1))
                nx.replace(nx.find(A + "txBody"), copy.deepcopy(tc.find(A + "txBody")))
                _look_of(nx, tc)
        tr.getparent().remove(tr)
        told = f"去掉了「{at}」这一行" if d.lang == "zh" else f"the row \"{at}\" is gone"
    elif do in ("add", "set"):
        if not put:
            raise HandError("cells say what stands in the row: {column title: text}")
        if do == "add":
            new = copy.deepcopy(tr)
            for e in new.iter():
                if e.tag.endswith("}rowId"):
                    e.set("val", str(secrets.randbelow(4 * 10 ** 9)))
            for c, tc in enumerate(tcs(new)):
                own, group = c in put, tcs(tr)[c]
                if group.get("vMerge") or int(group.get("rowSpan", 1)) > 1:
                    o = tcs(trs[top(tr, c)])[c]
                    last = trs.index(tr) == top(tr, c) + int(o.get("rowSpan", 1)) - 1
                    if own and not last:
                        raise HandError(f"a new group has to follow the last row of \"{_text_of(o)[:20]}\"")
                    tc.attrib.pop("rowSpan", None)
                    if own:
                        if tc.attrib.pop("vMerge", None):
                            _look_of(tc, o)
                        if not _paras(tc.find(A + "txBody")):
                            tc.replace(tc.find(A + "txBody"), copy.deepcopy(o.find(A + "txBody")))
                    else:
                        tc.set("vMerge", "1")
                        o.set("rowSpan", str(int(o.get("rowSpan", 1)) + 1))
                if not own and not tc.get("vMerge"):
                    _fill(tc.find(A + "txBody"), [""])
            tr.addnext(new)
            tr = new
        for c, t in put.items():
            tc = tcs(tr)[c]
            if tc.get("vMerge"):
                tc = tcs(trs[top(tr, c)])[c]
            _fill(tc.find(A + "txBody"), t.split("\n"))
        what = " | ".join(t.replace("\n", " / ") for t in put.values())[:80]
        told = (f"「{at}」下面加了一行：{what}" if do == "add" else f"「{at}」这一行改成：{what}") if d.lang == "zh" else (f"new row under \"{at}\": {what}" if do == "add" else f"row \"{at}\": {what}")
    else:
        raise HandError("do: add, set or drop")
    _settle(d, x)
    return told


def _look_of(tc, seen) -> None:
    """A cell that was covered by the one above it has a fill and lines nobody ever saw: it takes those of a cell that was seen."""
    for old in tc.findall(A + "tcPr"):
        tc.remove(old)
    if (new := seen.find(A + "tcPr")) is not None:
        tc.append(copy.deepcopy(new))


def _text_of(tc) -> str:
    return "\n".join(map(_text, _paras(tc.find(A + "txBody"))))


def _lay(lanes: list[dict], gap: float, right: float, left: float | None = None) -> None:
    """All lanes and cards side by side in the width they had together: every card as wide as the others."""
    was = [c for q in lanes for c in q["cards"]]
    first = next(q for q in lanes if len(q["cards"]) > 1) if any(len(q["cards"]) > 1 for q in lanes) else lanes[0]
    a = first["cards"]
    pad = max(2.0, a[0]["name"].rect[0] - first["x"])
    cg = max(1.0, a[1]["name"].rect[0] - a[0]["name"].rect[0] - a[0]["name"].rect[2]) if len(a) > 1 else 3.0
    left = min(q["x"] for q in lanes) if left is None else left
    pad = min(pad, 10.0)
    n = sum(len(q["cards"]) for q in lanes)
    cw = (right - left - gap * (len(lanes) - 1) - 2 * pad * len(lanes) - cg * (n - len(lanes))) / n
    if cw < max(NARROW, 4.2 * max(max(k["size"] for k in c["body"].looks.values()) for c in was)):      # four or five characters on a line
        raise HandError(f"{n} cards side by side are too narrow to read. Make it a line inside a card, or merge two cards")
    x = left
    for q in lanes:
        w = 2 * pad + cw * len(q["cards"]) + cg * (len(q["cards"]) - 1)
        for e in q["els"]:
            _move(e, q["x"], q["w"], x, w)
        for k, c in enumerate(q["cards"]):
            r = c["name"].rect
            for e in c["els"]:
                _move(e, r[0], r[2], x + pad + k * (cw + cg), cw)
        x += w + gap


def _span(lanes: list[dict]) -> tuple[float, float]:
    gaps = [b["x"] - a["x"] - a["w"] for a, b in zip(lanes, lanes[1:], strict=False)]
    return (max(1.0, min(gaps)) if gaps else 4.0), max(q["x"] + q["w"] for q in lanes)


def _say(els: list, slots: list, lines: list[list[str]], was: list) -> None:
    """Words into copies: the copy of a slot's shape stands where the shape stood."""
    for slot, t in zip(slots, lines, strict=True):
        top = _top(slot.shape)
        c = els[was.index(top)]
        path, e = [], slot.shape._element
        while e is not top:
            path.append(e.getparent().index(e))
            e = e.getparent()
        for k in reversed(path):
            c = c[k]
        _fill(c.find(P + "txBody"), t)


def _copy_card(c: dict, name: str, lines: list[str]) -> dict:
    tree = c["els"][0].getparent()
    was = sorted(c["els"], key=lambda e: tree.index(e))
    els = _twin(was)
    _say(els, [c["name"], c["body"]], [[name], lines], was)
    return {**c, "els": els}


@tool("A card in a lane. do: add | set | drop | move. name: the card. lane: where it goes (add, move). after: the card it follows. lines: what stands under its name, 2 to 4 short lines. new_name: another name (set). The cards share the width again.",
      {"page": "int", "do": "str", "name": "str", "lane": "str?", "after": "str?", "lines": "[str]?", "new_name": "str?"})
def card(d: Hand, page, do, name, lane="", after="", lines=None, new_name=""):
    lines = [str(t) for t in lines or []] if not isinstance(lines, str) else lines.split("\n")
    lanes = d.lanes(page)
    if not lanes:
        raise HandError(f"page {page} has no lanes with cards")
    gap, right = _span(lanes)
    at = lambda q: next(i for i, y in enumerate(lanes) if y["head"].id == q["head"].id)      # noqa: E731
    if do == "set":
        c = d.card(page, name)[1]
        if new_name:
            _fill(c["name"].shape.text_frame._txBody, [new_name])
        if lines:
            _fill(c["body"].shape.text_frame._txBody, lines)
        return f"卡片「{name}」改好了" if d.lang == "zh" else f"card \"{name}\" changed"
    if do == "add":
        if not lines or not name:
            raise HandError("a new card needs a name and 2 to 4 lines")
        if any(_flat("".join(c["name"].was)) == _flat(name) for q in lanes for c in q["cards"]):
            raise HandError(f"there is a card \"{name}\" already: set it, or use another name")
        q = lanes[at(d.lane(page, lane) if lane else d.card(page, after)[0])]
        k = next((i for i, c in enumerate(q["cards"]) if after and _flat(after) in _flat("".join(c["name"].was))), len(q["cards"]) - 1)
        q["cards"].insert(k + 1, _copy_card(q["cards"][k], name, lines))
        told = f"「{q['head'].was[0]}」加了卡片「{name}」" if d.lang == "zh" else f"new card \"{name}\" in \"{q['head'].was[0]}\""
    elif do in ("drop", "move"):
        src, c = d.card(page, name)
        q = lanes[at(src)]
        k = next(i for i, y in enumerate(q["cards"]) if y["name"].id == c["name"].id)
        if len(q["cards"]) < 2:
            raise HandError(f"\"{q['head'].was[0]}\" would have no card left: drop the lane instead")
        mine = q["cards"].pop(k)
        if do == "move":
            to = lanes[at(d.lane(page, lane))]
            j = next((i for i, y in enumerate(to["cards"]) if after and _flat(after) in _flat("".join(y["name"].was))), len(to["cards"]) - 1)
            to["cards"].insert(j + 1, mine)
            told = f"卡片「{name}」移到「{to['head'].was[0]}」" if d.lang == "zh" else f"card \"{name}\" is in \"{to['head'].was[0]}\" now"
        else:
            for e in mine["els"]:
                e.getparent().remove(e)
            told = f"去掉了卡片「{name}」" if d.lang == "zh" else f"card \"{name}\" is gone"
    else:
        raise HandError("do: add, set, drop or move")
    _lay(lanes, gap, right)
    return told


@tool("A whole lane: its name, its cards and the boxes below it. do: add | drop. name: the lane. after: the lane it follows. take: names of cards that move into it. cards: [{name, lines}] new ones. below: one text for each box below, from top to bottom.",
      {"page": "int", "do": "str", "name": "str", "after": "str?", "take": "[str]?", "cards": "[{name, lines}]?", "below": "[str]?"})
def lane(d: Hand, page, do, name, after="", take=None, cards=None, below=None):
    lanes = d.lanes(page)
    if not lanes:
        raise HandError(f"page {page} has no lanes with cards")
    gap, right = _span(lanes)
    at = lambda q: next(i for i, y in enumerate(lanes) if y["head"].id == q["head"].id)      # noqa: E731
    if do == "drop":
        if len(lanes) < 2:
            raise HandError("the last lane stays")
        q = lanes.pop(at(d.lane(page, name)))
        for e in [*q["els"], *[e for c in q["cards"] for e in c["els"]]]:
            e.getparent().remove(e)
        left = min(q["x"], lanes[0]["x"]) if lanes else q["x"]
        _lay(lanes, gap, right, left)
        return f"去掉了「{name}」这一列" if d.lang == "zh" else f"the lane \"{name}\" is gone"
    if do != "add":
        raise HandError("do: add or drop")
    i = at(d.lane(page, after)) if after else len(lanes) - 1
    like = lanes[i]
    if len(below or []) != len(like["under"]):
        raise HandError(f"a lane has {len(like['under'])} boxes below its cards ({'; '.join(x.was[0][:16] for x in like['under'])}): give below one text for each")
    moved = []
    for t in take or []:
        src, c = d.card(page, t)
        q = lanes[at(src)]
        k = next(j for j, y in enumerate(q["cards"]) if y["name"].id == c["name"].id)
        if len(q["cards"]) < 2:
            raise HandError(f"\"{q['head'].was[0]}\" would have no card left")
        moved.append(q["cards"].pop(k))
    made = [_copy_card(like["cards"][-1], str(c.get("name") or ""), c.get("lines") if isinstance(c.get("lines"), list) else str(c.get("lines") or "").split("\n")) for c in cards or [] if isinstance(c, dict) and c.get("name") and c.get("lines")]
    if not moved and not made:
        raise HandError("a lane needs cards: take some that are there, or give new ones with name and lines")
    tree = like["els"][0].getparent()
    was = sorted(like["els"], key=lambda e: tree.index(e))
    els = _twin(was)
    _say(els, [like["head"], *like["under"]], [[name], *[str(t).split("\n") for t in below or []]], was)
    for e in [e for c in [*moved, *made] for e in sorted(c["els"], key=lambda e: tree.index(e))]:      # cards lie on their lane
        tree.append(e)
    lanes.insert(i + 1, {"head": like["head"], "els": els, "cards": [*moved, *made], "under": like["under"], "x": like["x"], "w": like["w"]})
    _lay(lanes, gap, right)
    return f"加了一列「{name}」" if d.lang == "zh" else f"new lane \"{name}\""


def most_cards(lanes: list[dict], name: float = 0) -> int:
    """How many cards may stand side by side and still have six characters on a line, and a name of this many characters over them."""
    x, right = min(q["x"] for q in lanes), max(q["x"] + q["w"] for q in lanes)
    z = max(max(k["size"] for k in c["body"].looks.values()) for q in lanes for c in q["cards"])
    big = max(max(k["size"] for k in c["name"].looks.values()) for q in lanes for c in q["cards"])
    return int((right - x) * .94 // max(NARROW, 6.2 * z + 8, name * big * .95 + 1))


def relane(d: Hand, page: int, counts: list[int]) -> None:
    """The lanes of a page as many as the matter has, each with as many cards: before anything is written. The words are still the sample's."""
    lanes = d.lanes(page)
    if not lanes or [len(q["cards"]) for q in lanes] == counts:
        return
    if not 1 <= len(counts) <= 6 or min(counts) < 1:
        raise HandError("1 to 6 lanes, each with a card")
    was, (gap, right), left = d.blob, _span(lanes), min(q["x"] for q in lanes)
    tree = lanes[0]["els"][0].getparent()
    copies = lambda c: {**c, "els": _twin(c["els"])}      # noqa: E731
    try:
        for q in lanes[len(counts):]:
            for e in [*q["els"], *(e for c in q["cards"] for e in c["els"])]:
                e.getparent().remove(e)
        lanes = lanes[:len(counts)]
        while len(lanes) < len(counts):
            like = lanes[-1]
            new = {**like, "els": _twin(like["els"]), "cards": [copies(c) for c in like["cards"]]}
            for e in [*new["els"], *(e for c in new["cards"] for e in sorted(c["els"], key=lambda e: tree.index(e)))]:      # cards lie on their lane
                tree.append(e)
            lanes.append(new)
        for q, n in zip(lanes, counts, strict=True):
            for c in q["cards"][n:]:
                for e in c["els"]:
                    e.getparent().remove(e)
            q["cards"] = q["cards"][:n]
            while len(q["cards"]) < n:
                c = copies(q["cards"][-1])
                for e in sorted(c["els"], key=lambda e: tree.index(e)):
                    tree.append(e)
                q["cards"].append(c)
        _lay(lanes, gap, right, left)
        d.save()
        for x in [x for q in d.lanes(page) for x in (q["head"], *q["under"], *(c["name"] for c in q["cards"]))]:      # how many words fit is read from the words that stand there
            z = max(k["size"] for k in x.looks.values())
            for q in _paras(x.shape.text_frame._txBody):
                t = _text(q)
                while len(t) > 2 and width(t, z) > x.rect[2] - 6:
                    t = t[:-1]
                if t != _text(q):
                    _write(q, t)
        d.save()
        if [len(q["cards"]) for q in d.lanes(page)] != counts:
            raise HandError("the page does not read as these lanes any more")
    except HandError:
        d.blob = was
        d.load()
        raise


# ------------------------------------------------------------------ a page more

def _names(d: Hand) -> dict[str, tuple[str, object]]:
    """What the deck calls its things (cards, and the bold names before a colon), and the colour each name has."""
    out: dict[str, tuple[str, object]] = {}
    for n in range(1, len(d.s.pages) + 1):
        cards = [c["name"].shape.text_frame._txBody for q in d.lanes(n) for c in q["cards"]]
        for body, whole in [*((b, True) for b in cards), *((q[2], False) for q in d.spots(n) if q[3].kind == "table")]:
            for r in body.iter(A + "r"):
                t, pr = (r.find(A + "t").text or "").strip(), r.find(A + "rPr")
                if pr is not None and t and (whole or pr.get("b") == "1" and re.search(r"[：:]$", t)) and len(t) < 25:
                    out.setdefault(_flat(t.rstrip("：:")), (t.rstrip("：: "), pr.find(A + "solidFill")))
    return out


def _cell(like, lines: list[str], names: dict | None = None):
    """A cell that looks like another one. With names: a line may start with a name, which is bold and has the colour it has elsewhere."""
    tc = copy.deepcopy(like)
    for k in ("rowSpan", "gridSpan", "vMerge", "hMerge"):
        tc.attrib.pop(k, None)
    body = tc.find(A + "txBody")
    if names is None:
        _fill(body, lines)
        return tc
    ps = _paras(body) or body.findall(A + "p")
    look = next((p for p in ps if len(p.findall(A + "r")) > 1 and re.search(r"[：:]\s*$", p.find(A + "r").find(A + "t").text or "")), ps[0])
    for p in body.findall(A + "p"):
        body.remove(p)
    for t in lines or [""]:
        p, two = copy.deepcopy(look), t.split("\t")
        _write(p, two[0])
        lead = re.match(r"(.{1,24}?)[：:]\s*", two[0])
        rs = p.findall(A + "r")
        if lead and len(rs) == 1:                           # the words it was copied from had no name in front: the name is set bold here
            rs.append(copy.deepcopy(rs[0]))
            rs[0].addnext(rs[1])
            pr = rs[0].find(A + "rPr")
            if pr is None:
                pr = rs[0].makeelement(A + "rPr", {})
                rs[0].insert(0, pr)
            pr.set("b", "1")
            rs[0].find(A + "t").text, rs[1].find(A + "t").text = two[0][:lead.end()], two[0][lead.end():]
        elif not lead and len(two) > 1:
            rs[0].find(A + "t").text = t
        if lead and len(rs) > 1:
            for q in two[1:]:                               # a second thing on the same line, at the tab
                cut = (re.match(r".{1,24}?[：:]\s*", q) or re.match("", q)).end()
                for old, w in ((rs[0], "\t" + q[:cut]), (rs[1], q[cut:])):
                    rs.append(copy.deepcopy(old))
                    rs[-1].find(A + "t").text = w
                    rs[-2].addnext(rs[-1])
            for a, b in zip(rs[::2], rs[1::2], strict=True):
                known = [names[k] for q in re.split(r"[、,，]", a.find(A + "t").text.strip("\t：: ")) if (k := _flat(q)) in names]
                pr, plain = a.find(A + "rPr"), b.find(f"{A}rPr/{A}solidFill")
                fill = known[0][1] if known and known[0][1] is not None else plain
                if (old := pr.find(A + "solidFill")) is not None and fill is not None:
                    pr.replace(old, copy.deepcopy(fill))
        pp = p.find(A + "pPr")
        if len(lines) < 2 and not lead and pp is not None:                     # one line is not a list
            for q in [q for q in pp if q.tag in (A + "buChar", A + "buAutoNum", A + "buBlip")]:
                pp.remove(q)
            pp.set("marL", "0")
            pp.set("indent", "0")
        body.append(p)
    return tc


def _table_look(d: Hand):
    """The table of the deck that says most: its frame, a head cell, a cell with the name of a row, a cell with words."""
    best = max((x for p in d.s.pages for x in p["slots"] if x.kind == "table" and len(x.shape.table.rows) > 1 and len(x.shape.table.columns) > 1),
               key=lambda x: sum(len(c.text) for r in x.shape.table.rows for c in r.cells), default=None)
    if best is None:
        return None
    trs = [r._tr.findall(A + "tc") for r in best.shape.table.rows]
    words = max((c for r in trs[1:] for c in r[1:]), key=lambda c: len(_text_of(c)))
    return best, trs[0][0], trs[1][0], words


@tool("A new page in the look of this deck, or a page that goes. do: add | drop. page: the page it follows (add) or the page meant (drop). Use it when the person wants one page more, or the same things in another order: by time (stages one, two, three), by owner, by customer. "
      "columns: the stages or groups, 2 to 5; when: their dates (then they are drawn as arrows, one after the other). rows: name of the row and one text per column, several lines with \\n, each line best \"name：what\" with the names the deck uses; what runs through all columns is one single text. "
      "all true: it sorts everything the deck has, then nothing may be missing.",
      {"page": "int", "do": "str", "title": "str?", "columns": "[{name, when}]?", "rows": "[{name, cells: [str]}]?", "all": "bool?"})
def page(d: Hand, page, do, title="", columns=None, rows=None, **k):
    prs, ids = d.s.prs, d.s.prs.slides._sldIdLst
    if do == "drop":
        if len(ids) < 2:
            raise HandError("the last page stays")
        el = ids[page - 1]
        prs.part.drop_rel(el.rId)
        ids.remove(el)
        return "去掉了这一页" if d.lang == "zh" else "this page is gone"
    if do != "add":
        raise HandError("do: add or drop")
    cols = [{"name": str(c.get("name") or ""), "when": str(c.get("when") or "")} if isinstance(c, dict) else {"name": str(c), "when": ""} for c in columns or []]
    lines = [(str(r.get("name") or ""), [str(t) for t in r["cells"]] if isinstance(r.get("cells"), list) else [str(r.get("cells") or "")]) for r in rows or [] if isinstance(r, dict)]
    if not title or not 2 <= len(cols) <= 5 or not lines or not all(c["name"] for c in cols):
        raise HandError("a new page needs a title, 2 to 5 columns with names, and rows with name and cells")
    if bad := [n for n, c in lines if len(c) not in (1, len(cols))]:
        raise HandError(f"row \"{bad[0]}\" needs {len(cols)} texts, one per column, or one text for all")
    names, said = _names(d), _flat(title + "".join(n + "".join(c) for n, c in lines))
    if k.get("all") and (lost := [v[0] for q, v in names.items() if q not in said]):
        raise HandError(f"not on the new page: {', '.join(lost[:12])}. Put them where they belong, or in a row that runs through all columns")

    src, like = d.page(page), _table_look(d)
    was = prs.slides[page - 1]
    sl = prs.slides.add_slide(was.slide_layout)
    el = ids[-1]
    ids.remove(el)
    ids.insert(page, el)
    for x in list(sl.placeholders):
        x._element.getparent().remove(x._element)
    tree, back = sl.shapes._spTree, was._element.find(f"{P}cSld/{P}bg")
    if back is not None and not any("}embed" in q for e in back.iter() for q in e.attrib):
        tree.addprevious(copy.deepcopy(back))
    head = next((x for x in src["slots"] if x.id == src["title"]), None)
    if head is None:
        raise HandError(f"page {page} has no title to copy the look from: put the new page after another one")
    t = copy.deepcopy(head.shape._element)
    x0, y0, w0, h0 = head.rect[:4]
    _fill(t.find(P + "txBody"), [title])
    tree.append(t)
    if _xf(t) is None or _xf(t).find(A + "off") is None:    # its place came from the layout, or from the group it stood in
        sl.shapes[-1].left, sl.shapes[-1].top, sl.shapes[-1].width, sl.shapes[-1].height = (int(v * EMU) for v in (x0, y0, w0, h0))
    else:
        f = _xf(t)
        f.find(A + "off").set("x", str(int(x0 * EMU)))
        f.find(A + "off").set("y", str(int(y0 * EMU)))

    from pptx.enum.dml import MSO_THEME_COLOR
    from pptx.enum.shapes import MSO_SHAPE
    W, H = d.s.W, d.s.H
    x, w = (like[0].rect[0], like[0].rect[2]) if like and like[0].rect[2] > W * .7 else (W * .04, W * .92)
    y, low = max(H * .11, y0 + h0 + H * .01), H * .955
    first = max(W * .075, min(W * .16, max(width(q, 12) for n, _ in lines for q in n.split("\n")) + 18))
    each, when = (w - first) / len(cols), any(c["when"] for c in cols)
    frame = sl.shapes.add_table(len(lines) + 1, len(cols) + 1, *(int(v * EMU) for v in (x, y, w, low - y)))
    tbl = frame.table
    if like:
        old = like[0].shape.table._tbl
        tbl._tbl.replace(tbl._tbl.tblPr, copy.deepcopy(old.tblPr))
        heads, name, words = like[1:]
    else:                                                   # no table in the deck: the colours of its theme
        for c in (c for r in tbl.rows for c in r.cells):
            c.text = "x"
            c.text_frame.paragraphs[0].runs[0].font.size = 12 * EMU
        heads, name, words = tbl.cell(0, 0)._tc, tbl.cell(1, 0)._tc, tbl.cell(1, 1)._tc
        name.find(f"{A}txBody/{A}p/{A}r/{A}rPr").set("b", "1")
    heads, name, words = map(copy.deepcopy, (heads, name, words))
    for c, v in zip(tbl.columns, [first] + [each] * len(cols), strict=True):
        c.width = int(v * EMU)
    paint = heads.find(f"{A}tcPr/{A}solidFill")
    for i, r in enumerate(tbl.rows):
        tr, n = r._tr, lines[i - 1] if i else None
        for tc in tr.findall(A + "tc"):
            tr.remove(tc)
        if not i:
            cells = [_cell(heads, [q for q in (c["name"], c["when"]) if q]) for c in [{"name": "", "when": ""}, *cols]]
            if when:
                for tc in cells:
                    pr = tc.find(A + "tcPr")
                    pr = pr if pr is not None else tc.makeelement(A + "tcPr", {})
                    if pr.getparent() is None:
                        tc.append(pr)
                    for q in list(pr):
                        pr.remove(q)
                    pr.set("anchor", "ctr")
                    pr.extend([*(pr.makeelement(A + e, {"w": "0"}) for e in ("lnL", "lnR", "lnT", "lnB")), pr.makeelement(A + "noFill", {})])
                    for q in pr[:4]:
                        q.append(q.makeelement(A + "noFill", {}))
        else:
            said = [[q.strip() for q in t.split("\n") if q.strip()] for t in n[1]]
            if len(said) == 1 and len(said[0]) > 3 and all(re.match(r".{1,24}?[：:]", q) and width(q, 12) < (w - first) * .46 for q in said[0]):
                half = -(-len(said[0]) // 2)                # a row through all columns has the width for two things on a line
                said = [["\t".join(said[0][q::half]) for q in range(half)]]
            cells = [_cell(name, n[0].split("\n"))] + [_cell(words, t, names) for t in said]
            if len(n[1]) == 1:
                for pp in cells[1].iter(A + "pPr"):
                    for q in pp.findall(A + "tabLst"):
                        pp.remove(q)
                    tabs = pp.makeelement(A + "tabLst", {})
                    tabs.append(tabs.makeelement(A + "tab", {"pos": str(int((w - first) * .5 * EMU)), "algn": "l"}))
                    k_ = next((q for q, c in enumerate(pp) if c.tag in (A + "defRPr", A + "extLst")), len(pp))
                    pp.insert(k_, tabs)
                cells[1].set("gridSpan", str(len(cols)))
                for _ in cols[1:]:
                    cells.append(_cell(words, [""], {}))
                    cells[-1].set("hMerge", "1")
        for k_, tc in enumerate(cells):
            tr.insert(k_, tc)
    held = SimpleNamespace(shape=frame)

    def size(f: float) -> tuple[list[float], bool]:
        for tr in list(tbl._tbl.iter(A + "tr"))[f > 1:]:    # the head grows for nobody
            for body in tr.iter(A + "txBody"):
                _sizes(body, f)
                for q in body.iter(A + "spcPts"):
                    q.set("val", str(int(int(q.get("val")) * f)))
        got = [_need(held, i) for i in range(len(lines) + 1)]
        got[0] = max(got[0] + 4, H * .07) if when else got[0]
        return got, sum(got) <= low - y
    need, fits = size(1)
    for _ in range(14):                                     # down to SMALL when it has to be
        if fits:
            break
        need, fits = size(.96)
    top = max((int(r.get("sz")) for tr in list(tbl._tbl.iter(A + "tr"))[1:] for tc in tr.findall(A + "tc")[1:] for r in tc.iter(A + "rPr") if r.get("sz")), default=1200)
    while fits and top * 1.04 < 1150 and sum(need) < (low - y) * .8:      # up while there is room and no line breaks in two
        was_ = copy.deepcopy(tbl._tbl)
        more, ok = size(1.04)
        if not ok or any(b > a * 1.08 for a, b in zip(need, more, strict=True)):
            for a, b in zip(tbl._tbl.findall(A + "tr"), was_.findall(A + "tr"), strict=True):
                tbl._tbl.replace(a, b)
            break
        need, top = more, top * 1.04
    if not fits:
        raise HandError("too many words for one page: fewer or shorter lines")
    air = (low - y - sum(need)) / len(lines)
    air = min(air, H * .045)
    for i, r in enumerate(tbl.rows):
        r.height = int((need[i] + (air if i else 0)) * EMU)
    frame.height = sum(r.height for r in tbl.rows)
    for i in range(len(cols) if when else 0):               # behind the words of the head, so the table can still be changed like any other
        a = sl.shapes.add_shape(MSO_SHAPE.PENTAGON if not i else MSO_SHAPE.CHEVRON, *(int(v * EMU) for v in (x + first + i * each - (need[0] * .22 if i else 0), y, each + (need[0] * .22 if i else 0) - 2, need[0] - 3)))
        a.adjustments[0] = .3
        a.line.fill.background()
        a.shadow.inherit = False
        if paint is not None:
            sp = a._element.spPr
            sp.insert(2, copy.deepcopy(paint))
        else:
            a.fill.solid()
            a.fill.fore_color.theme_color = MSO_THEME_COLOR.ACCENT_1
        frame._element.addprevious(a._element)
    whole = _flat("".join(_text_of(tc) for tc in tbl._tbl.iter(A + "tc")))
    if lost := [q for _, c in lines for t_ in c for q in t_.split("\n") if _flat(q) not in whole]:
        raise HandError(f"these lines did not get onto the page: {'; '.join(lost[:4])}")
    return f"后面加了一页「{title}」" if d.lang == "zh" else f"a new page after it: \"{title}\""


# ------------------------------------------------------------------ one step, measured

NUM = re.compile(r"\d+(?:[.,]\d+)*")


def _new_figures(d: Hand, args: dict) -> list[str]:
    said = json.dumps({k: v for k, v in args.items() if k not in ("page", "at", "in", "old", "after", "take", "color", "fill", "size", "part")}, ensure_ascii=False)
    page = "\n".join(q[1] for n in range(1, len(d.s.pages) + 1) for q in d.spots(n))
    have = {x.replace(",", "").lstrip("0") for x in NUM.findall(d.known + "\n" + page)}
    return [x for x in dict.fromkeys(NUM.findall(said)) if x.replace(",", "").lstrip("0") not in have and x.strip("0")]


def call(d: Hand, name: str, args: dict | None) -> str:
    t = TOOLS.get(name)
    if not t:
        raise HandError(f"there is no tool {name}: {', '.join(TOOLS)}")
    args = {k: v for k, v in (args or {}).items() if k in t["args"] and v is not None}
    if miss := [k for k, v in t["args"].items() if not v.endswith("?") and k not in args]:
        raise HandError(f"{name} needs {', '.join(miss)}")
    d.page(args["page"])
    args["page"] = int(args["page"])
    if odd := _new_figures(d, args):
        raise HandError(f"{', '.join(odd[:4])} stands neither in the papers, nor on the pages, nor in what the person said. Leave it out or ask")
    was, before, order = d.blob, d.harm(), [s.slide_id for s in d.s.prs.slides]
    try:
        told = t["run"](d, **args)
        d.save()
        for _ in range(3):                                  # a little smaller first, then it is refused
            now, then = d.harm(), [order.index(s.slide_id) + 1 if s.slide_id in order else 0 for s in d.s.prs.slides]
            bad = [k for k in now if now[k][0] > before.get((then[k[0] - 1], *k[1:]), (0, ""))[0] + 2]      # a page may have moved
            if not bad or not _smaller(d, bad):
                break
    except HandError:
        d.blob = was
        d.load()
        raise
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, StopIteration) as e:
        d.blob = was
        d.load()
        raise HandError(f"these arguments do not work: {type(e).__name__}: {str(e)[:120]}") from None
    if bad:
        why = now[bad[0]][1]
        d.blob = was
        d.load()
        raise HandError(f"taken back, page {bad[0][0]} would break: {why}. Use fewer words, or put it somewhere else")
    d.past.append(was)
    d.steps.append((f"第 {args['page']} 页：" if d.lang == "zh" else f"page {args['page']}: ") + told)
    return told


def _smaller(d: Hand, bad: list[tuple]) -> bool:
    """The boxes that lost their room get type one step smaller. False when that cannot help."""
    did = False
    for n, what, *where in bad:
        for x in d.page(n)["slots"]:
            if what in ("tall", "wide") and x.kind == "text" and x.was[0][:16] == where[0] and min(k["size"] for k in x.looks.values()) > SMALL + .2:
                _sizes(x.shape.text_frame._txBody, .94)
                did = True
    if did:
        d.save()
    return did


# ------------------------------------------------------------------ what the model sees, and the loop

SYSTEM = """You change a finished presentation with tools. It is drawn below as a tree: lanes hold cards, cards hold lines, tables hold rows. Everything you do not touch stays exactly as it is.
Language of words on the page: LANG.
- First understand the whole: what the deck is for, what each lane and each row answers, what follows from the change elsewhere (a new card also belongs into the lists, sums and the table that name the others).
- Do all the person asks and nothing else. Never remove a project, a customer or a name they did not ask to remove: it is their work.
- Name things with the words on the page. Never invent codes or numbers for items.
- Pick the right size: a new thing is a card or a row, a detail of a thing is a sub line or a row in its group, a new kind of thing is a lane, another view of the whole (by time, by owner) is a page.
- Words are short, like the ones beside them. Every figure stands in the papers, on the page or in what the person said.
- When something only the person knows is missing and a wrong guess would show (a date, a target, which of two), send no calls and ask ONE question with 2 to 4 choices. Do not ask what you can read.
- A step that does harm is taken back and you are told why: do it another way.
- "again": true only when they want the whole deck written newly for another purpose or from other papers.
Tools:
TOOLS
JSON only: {"calls": [{"tool": "", "args": {}}], "ask": {"question": "", "choices": []}, "again": false, "say": "one short sentence for the person", "done": false}"""


def told() -> str:
    return "\n".join(f"- {n}({', '.join(f'{k}: {v}' for k, v in t['args'].items())}): {t['about']}" for n, t in TOOLS.items())


def view(d: Hand) -> str:
    out = []
    for n, page in enumerate(d.s.pages, 1):
        out.append(f"PAGE {n}")
        lanes, seen = d.lanes(n), set()
        for q in lanes:
            out.append(f"  lane \"{' / '.join(q['head'].was)}\"")
            seen |= {q["head"].id, *[x.id for x in q["under"]], *[c[k].id for c in q["cards"] for k in ("name", "body")]}
            out += [f"    card \"{''.join(c['name'].was)}\": " + " | ".join(c["body"].was) for c in q["cards"]]
            out += [f"    below: {' | '.join(x.was)}" for x in q["under"]]
        for x in page["slots"]:
            if x.id in seen:
                continue
            if x.kind == "text":
                out.append("  box: " + " | ".join(x.was))
            elif x.kind == "table":
                rows = [[_text_of(tc).replace("\n", " / ") if not tc.get("vMerge") else "(same)" for tc in r._tr.findall(A + "tc")] for r in x.shape.table.rows]
                out += [f"  table, columns: {' | '.join(rows[0])}", *[f"    row: {' | '.join(r)}" for r in rows[1:]]]
    return "\n".join(re.sub(r"\*\*|==", "", t) for t in out)


def work(d: Hand, wish: str, ask: Callable, facts: list[dict] | None = None, log=lambda t: None) -> dict:
    """-> {"steps", "tried", "say", "ask": {"question", "choices"} | None, "again"}"""
    system = SYSTEM.replace("LANG", {"zh": "Simplified Chinese"}.get(d.lang, "English" if d.lang == "en" else d.lang)).replace("TOOLS", told())
    past, say, n = [], "", 0
    for _ in range(ROUNDS):
        prompt = f"The person says: {wish}\n\n{view(d)}" + ("\n\nWhat the papers say:\n" + "\n".join(f"- {f['text'][:200]}" for f in facts[:80]) if facts else "") + ("\n\nWhat happened so far:\n" + "\n".join(past[-14:]) if past else "")
        got = ask(system, prompt, "calls")
        got = got if isinstance(got, dict) else {}
        say = str(got.get("say") or say)[:160]
        calls = [c for c in got.get("calls") or [] if isinstance(c, dict) and c.get("tool")][:6]
        q = got.get("ask") if isinstance(got.get("ask"), dict) else {}
        if not calls and str(q.get("question") or "").strip():
            return {"steps": d.steps, "tried": d.tried, "say": say, "ask": {"question": str(q["question"])[:200], "choices": [str(c)[:60] for c in q.get("choices") or []][:4]}, "again": False}
        if not calls and got.get("again") and not d.steps:
            return {"steps": [], "tried": d.tried, "say": say, "ask": None, "again": True}
        for c in calls:
            n += 1
            if n > CALLS:
                break
            log(f"用工具：{c['tool']}" if d.lang == "zh" else f"using {c['tool']}")
            short = json.dumps(c.get("args") or {}, ensure_ascii=False)[:200]
            try:
                past.append(f"{c['tool']}({short}): done, {call(d, str(c['tool']), c.get('args'))}")
            except HandError as e:
                past.append(f"{c['tool']}({short}): NOT done, {e}")
                d.tried.append(f"{c['tool']}: {e}")
        if not calls or n >= CALLS or got.get("done") and not any("NOT done" in x for x in past[-len(calls):]):
            break
    return {"steps": d.steps, "tried": d.tried, "say": say, "ask": None, "again": False}
