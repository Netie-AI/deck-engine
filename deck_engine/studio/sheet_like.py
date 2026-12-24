"""Make it like this workbook: the sheets, columns, forms and look of a sample .xlsx, filled from somebody's own papers.

The sample is the format, never the content. A sheet is read as blocks: form rows (label and value), a header row,
data rows, closing rows. A model is asked once per sheet; every figure it writes must stand in the facts it names."""
from __future__ import annotations

import copy
import io
import json
import re

import openpyxl
from openpyxl.cell.cell import MergedCell
from openpyxl.formula.translate import Translator
from openpyxl.utils import get_column_letter as L

from .deck_like import Proof, collect, together, width


class SheetLikeError(ValueError):
    pass


SHEET = """You fill one sheet of a new workbook. The sample gives the FORMAT: the sheet's purpose, its columns, how fine the rows are, how a cell is worded (numbered points, two languages). Its content belongs to somebody else and never appears.
Language: LANG.
You get the request, the sheet (form cells, columns, some sample rows) and the facts (H1, H2 ...).
RULES
- First think what the sheet is FOR (an onboarding plan by process, a list of duties, a work instruction step by step, who does what) and build the same kind of sheet for the new subject.
- "rows": one row per activity, step or topic, in a sensible order, as many as the facts carry (5 to 40). "c" has one value per column, in order. Long cells use lines "1) ...\\n2) ...", concrete: what, how, with which result. Not one word where the sample has a paragraph.
- A column marked "grouped" holds the same value in neighbouring rows of one group: write it in every row, it is merged afterwards.
- A column with "values" takes one of exactly those values. A column marked "formula" stays "": it calculates by itself.
- Every column has its job: a person, department, system or document named in the facts goes into the column for it, not into the long text. The new subject's own name and role stand where he does the work.
- A cell the facts say nothing about stays "". Never guess a name, date, system or number.
- "form": the value for each form cell (address: value); "" when the facts do not know it.
- "blocks": a sheet marked "repeats" has one block (form and rows) per topic: 2 to 8 blocks. Any other sheet has exactly one.
- "cols": only when the sample's column names are people, places or months of the old subject: the full list of new names. Otherwise leave it out.
- A status is honest: done, in progress, planned, not started, with its date.
- "src": the facts behind the row. Every figure and date of the row stands in them.
- Nothing in the facts for this kind of sheet: {"drop": "why", "blocks": []}.
JSON only: {"title": "", "cols": [], "blocks": [{"form": {"B3": ""}, "rows": [{"c": [""], "src": ["H1"]}]}]}"""


def _s(v) -> str:
    return "" if v is None else str(v.date()) if hasattr(v, "date") and callable(v.date) else str(v).strip()


def _sign(c) -> tuple:
    f = c.fill.fgColor
    return bool(c.font.b), (f.rgb if isinstance(f.rgb, str) and f.type == "rgb" else (f.type, f.theme, round(f.tint or 0, 2))) if c.fill.fill_type else None


class Sheet:
    """Where the form, the header and the rows of a sheet are."""

    def __init__(self, ws):
        self.ws, self.name = ws, ws.title
        rows = {}
        for r in ws.iter_rows():
            v = {c.column: _s(c.value) for c in r if _s(c.value)}
            if v:
                rows[r[0].row] = v
        self.rows, nums = rows, sorted(rows)
        self.values, self.formulas = {}, {}
        self.last = nums[-1] if nums else 0
        self.heads = []
        skip = self._form_row(nums)
        for r in nums:
            if r in skip:
                continue
            v = rows[r]
            if self.heads:
                if list(v.values()) == list(rows[self.heads[0]].values()):
                    self.heads.append(r)
                continue
            cols = sorted(v)
            if len(v) > 2 and cols[-1] - cols[0] == len(v) - 1 and all(len(t.split("\n")[0]) < 45 for t in v.values()) and len({_sign(ws.cell(r, c)) for c in v}) == 1 and any(n > r and len(rows[n]) > 1 for n in nums):
                self.heads.append(r)
        self.ok = bool(self.heads)
        if not self.ok:
            return
        h = self.heads[0]
        self.cols = list(range(1 if any(1 in rows[n] for n in nums if n > h) else min(rows[h]), max(rows[h]) + 1))
        # the same header again: a new block when a few form rows stand over it, else only the header of a second part
        self.repeats = len(self.heads) > 1 and all(any(k not in rows for k in range(max(1, r - 4), r)) for r in self.heads[1:])
        again = set() if self.repeats else set(self.heads[1:])
        self.heads = self.heads if self.repeats else self.heads[:1]
        self.tops, self.ends, self.tails = [], [], []
        for i, r in enumerate(self.heads):
            top = r
            while top > 1 and (top - 1 in rows if self.repeats else True) and top - 1 >= (self.heads[i - 1] + 1 if i else 1):
                top -= 1
            self.tops.append(top)
        for i, r in enumerate(self.heads):
            stop = self.tops[i + 1] - 1 if i + 1 < len(self.heads) else self.last
            end = r + 1
            while end <= stop and (not self.repeats or end in rows):
                end += 1
            self.ends.append(end - 1)
            self.tails.append([n for n in range(end, stop + 1)] if self.repeats else [])
        self.data = [n for r, e in zip(self.heads, self.ends) for n in range(r + 1, e + 1) if n not in again]
        span = [m for m in ws.merged_cells.ranges if m.min_col == m.max_col and m.min_row in self.data]
        self.grouped = sorted({m.min_col for m in span if m.min_col in self.cols})
        self._columns()

    def _row_like_head(self, r: int) -> bool:
        v, ws = self.rows[r], self.ws
        cols = sorted(v)
        return len(v) > 2 and cols[-1] - cols[0] == len(v) - 1 and all(len(t.split("\n")[0]) < 45 for t in v.values()) and len({_sign(ws.cell(r, c)) for c in v}) == 1

    def _form_row(self, nums: list[int]) -> set[int]:
        """Form lines (项目经理 | 黄示例 | 版本 | V3) that would pass for a header: plain, while a marked header with as many cells or more stands right under them."""
        like = [r for r in nums[:14] if self._row_like_head(r)]
        for i, r in enumerate(like[:4]):
            c = min(self.rows[r])
            if _sign(self.ws.cell(r, c)) != (False, None):
                return set(like[:i])
            if not any(_sign(self.ws.cell(q, min(self.rows[q]))) != (False, None) and len(self.rows[q]) >= len(self.rows[r]) for q in like[i + 1:i + 4]):
                return set(like[:i])
        return set()

    def _columns(self) -> None:
        """What a column does besides holding text: a colour per value (高 red, 低 green), or a formula that every row repeats."""
        ws, seen = self.ws, [n for n in self.data if n in self.rows]
        for c in self.cols:
            by: dict[str, list] = {}
            for n in seen:
                v = self.rows[n].get(c, "")
                if v:
                    by.setdefault(v, []).append(n)
            looks = {v: {_sign(ws.cell(n, c)) for n in ns} for v, ns in by.items()}
            if 1 < len(by) <= 8 and all(len(v) <= 12 and not v.startswith("=") for v in by) and all(len(x) == 1 for x in looks.values()) and len({next(iter(x)) for x in looks.values()}) > 1 \
                    and any(next(iter(x))[1] for x in looks.values()) and len(by) <= max(3, len(seen) * .67) \
                    and any(_sign(ws.cell(n, c)) != _sign(ws.cell(n, q)) for n in seen for q in self.cols if q != c):
                self.values[c] = {v: copy.copy(ws.cell(ns[0], c)._style) for v, ns in by.items()}
            fs = [n for n in seen if self.rows[n].get(c, "").startswith("=")]
            if not self.repeats and len(fs) * 2 >= max(1, len(seen)) and re.search(rf"[A-Z]{fs[0]}(?!\d)", str(ws.cell(fs[0], c).value)):
                self.formulas[c] = (fs[0], str(ws.cell(fs[0], c).value))

    def form(self, i: int = 0) -> tuple[dict[str, tuple[str, str]], str]:
        """({value cell: (label, old value)}, title cell) of the rows over header i."""
        out, title = {}, ""
        for r in range(self.tops[i], self.heads[i]):
            v = self.rows.get(r) or {}
            cs = sorted(v)
            if len(cs) == 1 and not title and not out:
                title = f"{L(cs[0])}{r}"
                continue
            for a, b in zip(cs[::2], [*cs[1::2], None]):
                if b:
                    out[f"{L(b)}{r}"] = (v[a], v[b])
        return out, title

    def outline(self) -> dict:
        h, ws = self.heads[0], self.ws
        form, title = self.form()
        rows = [n for n in self.data if n <= self.ends[0] and n in self.rows]
        pick = rows[:4] + rows[4::max(1, len(rows) // 5)][:4]
        return {"sheet": self.name, **({"title": ws[title].value} if title else {}), "form": {k: {"label": a, "was": b[:60]} for k, (a, b) in form.items()},
                "columns": [{"name": self.rows[h].get(c, ""), **({"grouped": True} if c in self.grouped else {}), **({"values": list(self.values[c])} if c in self.values else {}), **({"formula": True} if c in self.formulas else {})} for c in self.cols], "sample_rows": [[self.rows[n].get(c, "")[:260] for c in self.cols] for n in pick], "rows_in_sample": len(self.data),
                **({"repeats": True, "topics_in_sample": [next(iter(self.form(i)[0].values()), ("", ""))[1][:60] for i in range(len(self.heads))][:8]} if self.repeats else {})}


def _style(a, b) -> None:
    if a.has_style:
        b._style = copy.copy(a._style)


def _colours(sh: Sheet) -> tuple[int, list] | None:
    """The column whose value decides the colour of a row in the sample, and the colours in use."""
    ws, seen = sh.ws, [n for n in sh.data if n in sh.rows]
    fills = {n: _sign(ws.cell(n, sh.cols[0]))[1] for n in seen}
    many = list(fills.values())
    real = {v for v in many if many.count(v) >= max(2, len(many) * .15)}       # one marked row is a remark, not a colour code
    if len(real) < 2 or len(seen) < 4:
        return None
    seen = [n for n in seen if fills[n] in real]
    for c in reversed(sh.cols):
        m: dict = {}
        for n in seen:
            m.setdefault(sh.rows[n].get(c, ""), set()).add(fills[n])
        if 1 < len(m) <= len(seen) * .67 and sum(len(v) == 1 for v in m.values()) >= len(m) * .7:
            keep = {}
            for n in seen:
                keep.setdefault(str(fills[n]), copy.copy(ws.cell(n, sh.cols[0]).fill))
            return c, list(keep.values())
    return None


def _tall(ws, r: int, cols: list[int], spans: dict) -> float:
    most = 1.0
    for c in cols:
        q = ws.cell(r, c)
        if isinstance(q, MergedCell) or q.value is None:
            continue
        z = q.font.sz or 11
        w = sum((ws.column_dimensions[L(k)].width or 9) for k in range(c, spans.get((r, c), c) + 1)) * 5.4
        most = max(most, sum(max(1, -(-width(t, z) * 1.14 // max(20, w - 6))) for t in str(q.value).split("\n")) * z * 1.36 + 6)
    return min(409, max(18, most))


def fill(sh: Sheet, got: dict) -> int:
    """The sheet of the sample with the new blocks in it. Returns the number of rows written."""
    ws, h0, n = sh.ws, sh.heads[0], 0
    wide = range(1, max(ws.max_column, sh.cols[-1]) + 1)
    first, last = sh.tops[0], ws.max_row
    grid = {(r, c): copy.copy(ws.cell(r, c)._style) for r in range(first, last + 1) for c in wide}
    text = {(r, c): ws.cell(r, c).value for r in range(first, last + 1) for c in wide if not isinstance(ws.cell(r, c), MergedCell)}
    high = {r: ws.row_dimensions[r].height for r in range(first, last + 1)}
    needed = {r: _tall(ws, r, list(wide), {(r, m.min_col): m.max_col for m in ws.merged_cells.ranges if m.min_row == r}) for r in range(first, h0)}
    hue, merges = _colours(sh), [m for m in ws.merged_cells.ranges]
    flat = [(m.min_row, m.min_col, m.max_row, m.max_col) for m in merges if not (m.min_row in sh.data and m.min_col in sh.cols)]
    for m in merges:
        ws.unmerge_cells(str(m))
    white = openpyxl.Workbook().active["A1"]
    for r in range(first, last + 1):
        ws.row_dimensions[r].height = None
        for c in wide:
            q = ws.cell(r, c)
            q.value, q.comment, q.hyperlink = None, None, None
            q._style = copy.copy(white._style)
    ws._images, ws._charts = [], []
    # the plainest data row of the sample is the pattern of a row
    seen = [r for r in sh.data if r in sh.rows] or [h0]
    proto = {c: max((grid[r, c] for r in seen), key=[grid[r, c] for r in seen].count) for c in sh.cols}
    # merged cells of the sample carry half a frame each: a full frame is taken from its neighbour
    full = [ws.parent._borders[proto[c].borderId] for c in sh.cols]
    full = [b for b in full if all(getattr(b, k) is not None and getattr(b, k).style for k in ("left", "right", "top", "bottom"))]
    edge = copy.copy(full[0]) if len(full) * 2 >= len(sh.cols) else None
    names = got.get("cols") if got.get("cols") and _count(sh, got) == len(got["cols"]) else None
    if names:                                       # more or fewer names than in the sample: the last column is the pattern
        end = sh.cols[-1]
        for c in range(end + 1, sh.cols[0] + len(names)):
            ws.column_dimensions[L(c)].width = ws.column_dimensions[L(end)].width or 13
            proto[c] = proto[end]
            for q in range(first, last + 1):
                grid[q, c] = grid[q, end]
        sh.cols = list(range(sh.cols[0], sh.cols[0] + len(names)))
        wide = range(1, max(ws.max_column, sh.cols[-1]) + 1)
    at, hues, rules = first, {}, _rules(ws, sh)
    plain = {}
    for c in sh.values:                                         # the look of the column without a colour: a neighbour's
        near = min((q for q in sh.cols if q not in sh.values), key=lambda q: abs(q - c), default=None)
        if near is not None:
            plain[c] = proto[near]
    form0, title = sh.form()

    def row(src: int, dst: int, cells: dict):
        for c in wide:
            q = ws.cell(dst, c)
            q._style = copy.copy(grid.get((src, c), white._style))
            q.value = cells.get(c)
        ws.row_dimensions[dst].height = high[src]
        for a, b, x, y in flat:
            if a == src and x == a and y > b:
                ws.merge_cells(start_row=dst, start_column=b, end_row=dst, end_column=y)

    for i, b in enumerate(got["blocks"]):
        if i and not sh.repeats:
            break
        values = {k: v for k, v in (b.get("form") or {}).items()}
        for r in range(sh.tops[0], h0):
            cells = {c: text.get((r, c)) for c in wide}
            for k in form0:
                if k.endswith(str(r)) and re.fullmatch(r"[A-Z]+" + str(r), k):
                    cells[ws[k].column] = values.get(k) or None
            if title and re.fullmatch(r"[A-Z]+" + str(r), title) and got.get("title"):
                cells[ws[title].column] = got["title"]
            row(r, at, cells)
            if any(cells.get(ws[k].column) for k in form0 if re.fullmatch(r"[A-Z]+" + str(r), k)):
                spans = {(at, m.min_col): m.max_col for m in ws.merged_cells.ranges if m.min_row == at}
                now = _tall(ws, at, list(wide), spans)
                ws.row_dimensions[at].height = high[r] if now <= needed[r] else max(high[r] or 0, now)          # it grows only when the new words need more than the old ones did
            at += 1
        row(h0, at, {c: (names[c - sh.cols[0]] if c in sh.cols else None) if names else text.get((h0, c)) for c in wide})
        at += 1
        top = at
        for q in b["rows"]:
            for j, c in enumerate(sh.cols):
                k = ws.cell(at, c)
                k._style = copy.copy(proto[c])
                v = q["c"][j]
                k.value = int(v) if re.fullmatch(r"[1-9]\d{0,3}", v) else v or None
                al = copy.copy(k.alignment)
                al.wrap_text = True
                if c in sh.grouped:
                    al.vertical = "center"
                k.alignment = al
                if edge is not None:
                    k.border = copy.copy(edge)
                if c in sh.values:                          # a value of the sample brings its colour; a new one stays plain
                    k._style = copy.copy(sh.values[c].get(v) or plain.get(c) or k._style)
                    al = copy.copy(k.alignment)
                    al.wrap_text = True
                    k.alignment = al
                if c in sh.formulas:
                    r0, fx = sh.formulas[c]
                    k.value = Translator(fx, origin=f"{L(c)}{r0}").translate_formula(f"{L(c)}{at}")
                if hue:
                    val = q["c"][hue[0] - sh.cols[0]]
                    k.fill = hue[1][hues.setdefault(val, len(hues)) % len(hue[1])]
            at += 1
            n += 1
        # neighbours of one group become one cell, as in the sample
        for g, c in enumerate(sh.grouped):
            s = top
            for r in range(top + 1, at + 1):
                same = r < at and b["rows"][r - top]["c"][c - sh.cols[0]] == b["rows"][s - top]["c"][c - sh.cols[0]] != "" and (not g or b["rows"][r - top]["c"][sh.grouped[0] - sh.cols[0]] == b["rows"][s - top]["c"][sh.grouped[0] - sh.cols[0]])
                if not same:
                    if r - s > 1:
                        for k in range(s + 1, r):
                            ws.cell(k, c).value = None
                        ws.merge_cells(start_row=s, start_column=c, end_row=r - 1, end_column=c)
                    s = r
        for r in range(top, at):
            ws.row_dimensions[r].height = _tall(ws, r, [c for c in sh.cols], {})
        for r in sh.tails[0]:
            row(r, at, {c: v if (v := text.get((r, c))) and len(_s(v)) < 12 else None for c in wide})
            at += 1
    froze = ws.freeze_panes
    keep = froze and not sh.repeats and int(re.sub(r"\D", "", str(froze)) or 1) <= h0 + 1
    ws.print_area = None
    if not keep:
        ws.freeze_panes = None
    if ws.auto_filter.ref:
        ws.auto_filter.ref = f"{L(sh.cols[0])}{h0}:{L(sh.cols[-1])}{at - 1}" if not sh.repeats else None
    if not sh.repeats:
        _again(ws, rules, h0, at - 1)
    if keep:
        return n
    ws.sheet_view.topLeftCell = "A1"
    for s in ws.sheet_view.selection:
        s.activeCell = s.sqref = "A1"
    return n


def _rules(ws, sh: Sheet) -> list:
    """Colour rules and drop-down lists that stand on data rows: (kind, first column, last column, rule)."""
    out, lo, hi = [], sh.data[0] if sh.data else 0, sh.data[-1] if sh.data else 0
    for cf in ws.conditional_formatting:
        for rng in cf.sqref.ranges:
            if rng.max_row >= lo and rng.min_row <= hi:
                out += [("cf", rng.min_row, rng.min_col, rng.max_col, rule) for rule in cf.rules]
    for dv in ws.data_validations.dataValidation if ws.data_validations else []:
        for rng in dv.sqref.ranges:
            if rng.max_row >= lo and rng.min_row <= hi:
                out.append(("dv", rng.min_row, rng.min_col, rng.max_col, dv))
    return out


def _again(ws, rules: list, h0: int, last: int) -> None:
    """The same rules over the new rows, however many there are now."""
    from openpyxl.formatting.formatting import ConditionalFormattingList
    from openpyxl.worksheet.datavalidation import DataValidationList
    if not rules:
        return
    ws.conditional_formatting, ws.data_validations = ConditionalFormattingList(), DataValidationList()
    for kind, top, a, b, x in rules:
        ref = f"{L(a)}{top}:{L(b)}{max(last, h0 + 1)}"
        if kind == "cf":
            ws.conditional_formatting.add(ref, copy.copy(x))
        else:
            y = copy.copy(x)
            y.sqref = type(x.sqref)(ref)
            ws.data_validations.append(y)


def likeness(sample: bytes, out: bytes, names: list[str], maps: dict | None = None) -> tuple[int, list[str]]:
    """How much of the sample's look the new workbook has, 0 to 100, measured on the two files: header words, looks (font, size, bold, fill)
    that carry the sample, column widths. The text that is missing is named."""
    a, b = (openpyxl.load_workbook(io.BytesIO(x)) for x in (sample, out))
    marks, miss = [], []

    def look(c):
        return (c.font.name, c.font.sz, *_sign(c))
    for n in names:
        if n not in a.sheetnames or n not in b.sheetnames:
            continue
        x, y = Sheet(a[n]), b[n]
        have = {_s(c.value) for r in y.iter_rows() for c in r if c.value is not None}
        head = [t for l in maps[n].lists for t in l["names"] if t] if n in (maps or {}) else [v for v in x.rows[x.heads[0]].values()] if x.ok else []
        gone = [v for v in head if v not in have]
        looks: dict = {}
        for r in a[n].iter_rows():
            for c in r:
                if c.value is not None:
                    looks[look(c)] = looks.get(look(c), 0) + 1
        now = {look(c) for r in y.iter_rows() for c in r if c.value is not None}
        lost = [k for k in looks if k not in now]
        wide = [L(c) for c in (x.cols if x.ok else [])]
        same = sum(abs((a[n].column_dimensions[c].width or 9) - (y.column_dimensions[c].width or 9)) < .6 for c in wide) / max(1, len(wide))
        marks.append(40 * (1 - len(gone) / max(1, len(head))) + 45 * (1 - len(lost) / max(1, len(looks))) + 15 * same)
        miss += [f"{n}: {v}" for v in gone[:6]]
    return round(sum(marks) / max(1, len(marks))), miss


def _count(sh: Sheet, got: dict) -> int:
    """New people or places are rarely as many as in the sample: then the sheet gets as many columns as the new names."""
    c = got.get("cols")
    return len(c) if isinstance(c, list) and 2 < len(c) < 13 and any(_s(v) for v in c) else len(sh.cols)


def prove(sh: Sheet, got: dict, pr: Proof) -> tuple[dict, list[str]]:
    fix, out = [], []
    n = _count(sh, got)
    form = sh.form()[0]
    for b in (got.get("blocks") or [])[:12 if sh.repeats else 1]:
        if not isinstance(b, dict):
            continue
        rows = []
        for r in b.get("rows") or []:
            c = r.get("c") if isinstance(r, dict) else None
            if not isinstance(c, list) or len(c) != n:
                fix.append(f"{sh.name}: a row needs exactly {n} cells: {str(c)[:80]}")
                continue
            c = [_s(v) for v in c]
            bad = [v for v in c if v and not re.fullmatch(r"\d{1,3}(\.\d{1,2})?|[^\d\s]{1,8}[-_ ]?\d{1,2}", v) and not pr.ok(re.sub(r"(?m)^\s*\d{1,2}(\.\d{1,2})?\s*[).、:：|]?\s*", "", v), r.get("src"), sh.name)]
            if bad:
                fix.append(f"{sh.name}: \"{bad[0][:90]}\" {pr.off[-1]['why'] if pr.off else 'is not in the facts it names'}")
                c = [("" if v in bad else v) for v in c]
            rows.append({"c": c, "src": r.get("src")})
        f = {k: _s(v) for k, v in (b.get("form") or {}).items() if k in form}
        if rows:
            out.append({"form": f, "rows": rows})
    every = [r["c"] for b in out for r in b["rows"]]
    was = [sh.rows[r] for r in sh.data if r in sh.rows]
    if len(every) > 4 and n == len(sh.cols):        # a column the sample fills and the answer leaves empty
        for j, c in enumerate(sh.cols):
            if c not in sh.grouped and c not in sh.formulas and sum(bool(w.get(c)) for w in was) > len(was) * .5 and sum(bool(r[j]) for r in every) < len(every) * .3:
                fix.append(f"{sh.name}: column \"{sh.rows[sh.heads[0]].get(c, '')[:40]}\" is almost empty: fill it wherever the facts name who, where or with which system it was done")
        for c in sh.grouped:
            if sum(bool(r[sh.cols.index(c)]) for r in every) < len(every) * .3:
                fix.append(f"{sh.name}: column \"{sh.rows[sh.heads[0]].get(c, '')[:40]}\" is almost empty: fill it wherever the facts name who, where or with which system it was done")
    old = {v for r in sh.data for v in (sh.rows.get(r) or {}).values() if len(v) > 5}
    for b in out:
        for r in b["rows"]:
            for v in r["c"]:
                if v in old and len(v) > 12:
                    fix.append(f"{sh.name}: \"{v[:60]}\" is the sample's own content")
    return {**got, "blocks": out}, fix


def write(blob: bytes, files: list[tuple[str, str]], request: str, ask, lang: str = "zh", log=lambda t: None, facts: list[dict] | None = None) -> dict:
    """{"xlsx", "facts", "report"}"""
    from doc_studio.like import number
    try:
        wb = openpyxl.load_workbook(io.BytesIO(blob))
    except Exception:
        raise SheetLikeError("this is not an Excel file (.xlsx). Save an old .xls as .xlsx first") from None
    lines, cut = number(files, "")
    if sum(map(len, lines.values())) < 8:
        raise SheetLikeError("add your own papers first: reports, notes, a CV")
    facts = facts or collect(lines, request, ask, log)
    if not facts:
        raise SheetLikeError("nothing in these papers fits the request: say in one line what the workbook is for")
    pr = Proof(facts, lines, lang)
    told = "\n".join(f"{f['id']} [{f['type']}] {f['when'] + ' ' if f['when'] else ''}{f['text']}" for f in facts)
    system = SHEET.replace("LANG", "Simplified Chinese, with the English beside it where the sample has both" if lang == "zh" else "English")
    sheets = [Sheet(ws) for ws in wb.worksheets if ws.sheet_state == "visible"]
    names = " / ".join(s.name for s in sheets)
    from . import sheet_map
    maps = {s.name: m for s in sheets if not (m := sheet_map.Map(s.ws)).simple() and (m.lists or m.cells)}
    kept: list[str] = []
    done, dropped, open_, pics = {}, [], [], sum(len(ws._images) for ws in wb.worksheets)

    def first(sh):
        if sh.name in maps:
            base = sheet_map.base(maps[sh.name], request, names, told)
            got = ask(sheet_map.system(lang), base, "cells")
            log(f"wrote sheet {sh.name}")
            return base, got
        if not sh.ok:
            return None, None
        base = f"Request: {request}\nSheets of the workbook: {names}\n\nThis sheet:\n{json.dumps(sh.outline(), ensure_ascii=False)}\n\nFacts:\n{told}"
        got = ask(system, base, "blocks")
        log(f"wrote sheet {sh.name}")
        return base, got
    for sh, (base, got) in zip(sheets, together(first, sheets)):
        if sh.name in maps:
            m = maps[sh.name]
            if got.get("drop") and not got.get("cells") and not got.get("lists"):
                dropped.append(f"{sh.name}: {str(got['drop'])[:160]}")
                continue
            val, fix, stay = m.prove(got, pr)
            if fix:
                log(f"sheet {sh.name}: {len(fix)} thing(s) to put right")
                mark = len(pr.off)
                again = ask(sheet_map.system(lang), base + "\n\nYour last answer:\n" + json.dumps(got, ensure_ascii=False) + "\n\nReturn it again, complete, with these put right:\n" + "\n".join(f"- {f}" for f in fix[:30]), "cells")
                val2, fix2, stay2 = m.prove(again, pr)
                if len(fix2) <= len(fix):
                    val, fix, stay = val2, fix2, stay2
                del pr.off[mark:]
            open_ += fix
            kept += stay
            done[sh.name] = m.fill(val)
            continue
        if not sh.ok:
            dropped.append(f"{sh.name}: no table found on this sheet")
            continue
        if got.get("drop") and not got.get("blocks"):
            dropped.append(f"{sh.name}: {str(got['drop'])[:160]}")
            continue
        val, fix = prove(sh, got, pr)
        if fix:
            log(f"sheet {sh.name}: {len(fix)} thing(s) to put right")
            mark = len(pr.off)
            again = ask(system, base + "\n\nYour last answer:\n" + json.dumps(got, ensure_ascii=False) + "\n\nReturn it again, complete, with these put right:\n" + "\n".join(f"- {f}" for f in fix[:30]), "blocks")
            val2, fix2 = prove(sh, again, pr)
            if val2["blocks"] and len(fix2) <= len(fix):
                val, fix = val2, fix2
            del pr.off[mark:]
        open_ += fix
        if val["blocks"]:
            done[sh.name] = fill(sh, val)
        else:
            dropped.append(f"{sh.name}: no row could be written")
    if not done:
        raise SheetLikeError("no sheet of the sample could be filled from these papers")
    for ws in list(wb.worksheets):
        if ws.title not in done:
            wb.remove(ws)
    for k in list(wb.defined_names):
        del wb.defined_names[k]
    wb._external_links = []
    wb.active = 0
    wb.properties = openpyxl.packaging.core.DocumentProperties()
    b = io.BytesIO()
    wb.save(b)
    out = b.getvalue()
    now = {_s(c.value) for ws in openpyxl.load_workbook(io.BytesIO(out)).worksheets for r in ws.iter_rows() for c in r if c.value is not None}
    mat = re.sub(r"\s", "", " ".join(lines.values()))
    sheets = [s for s in sheets if s.name not in maps]
    heads = {v for s in sheets if s.ok for r in s.heads for v in s.rows[r].values()} | {a for s in sheets if s.ok for a, _ in s.form()[0].values()}
    left = sorted({v for s in sheets if s.ok for r in s.data for v in (s.rows.get(r) or {}).values() if len(v) > 5 and v in now and v not in heads and re.sub(r"\s", "", v) not in mat} | {b for s in sheets if s.ok for a, b in s.form()[0].values() if len(b) > 3 and b in now and b not in mat})
    empty = [f"{s.name}: {a}" for s in sheets if s.name in done and not s.repeats for k, (a, _) in s.form()[0].items() if wb[s.name][k].value is None]
    stays = " ".join(kept)
    left += sorted({t for n, m in maps.items() if n in done for t in [*m.cells.values(), *(m.rows.get(r, {}).get(c, "") for l in m.lists for r in range(l["a"], l["b"] + 1) for c in l["cols"])]
                    if len(t) > 5 and t in now and not m._label(t) and t[:80] not in stays and re.sub(r"\s", "", t) not in mat and not t.startswith("=")})
    alike, gone = likeness(blob, out, [n for n in done], maps)
    return {"xlsx": out, "facts": facts, "report": {"ok": not left and not cut and alike >= 70, "like": alike, "like_missing": gone, "kept": kept, "rows": done, "facts": len(facts), "left": left, "sheets_left_out": dropped, "form_empty": empty, "open": open_, "pictures_removed": pics, "cut": cut}}
