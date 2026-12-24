"""Any sheet as a format: a quotation with totals and terms, two tables on one sheet, a form without a list, a list with notes.

sheet_like reads a sheet that is one list (with a form over it, or the same block repeated). Everything else comes here. The sheet is read as
lists   a header row and the rows under it, up to an empty row, a total or the next header
cells   every other cell with words: the model says for each one whether it stays (a label, a term that still holds) or what stands there now
Lists grow and shrink; what stands below moves, and formulas, merged cells, charts, colour rules and drop-down lists move with it."""
from __future__ import annotations

import copy
import datetime as dt
import json
import re

from openpyxl.cell.cell import MergedCell
from openpyxl.utils import get_column_letter as L

from .sheet_like import Sheet, _s, _sign, _tall

TOTAL = re.compile(r"^\W*(?:(?:合\s*计|总\s*计|小\s*计|总\s*额|累\s*计|平\s*均)|(?:total|sub-?total|grand total|sum|average)\b)", re.I)
REF = re.compile(r"((?:'[^']+'|[A-Za-z_][\w.]*)!)?(\$?)([A-Z]{1,3})(\$?)(\d{1,7})(?![\w(])")
MAX_CELLS = 160

PROMPT = """You fill one sheet of a new workbook. The sample gives the FORMAT: its layout, tables, labels and the way a cell is worded. Its content belongs to an old matter and goes away.
Language: LANG.
You get the request, the sheet (its cells with their addresses, its tables with columns and some old rows) and the facts (H1, H2 ...).
RULES
- "cells": an answer for EVERY address given, none left out: {"B2": {"v": "new text", "src": ["H1"]}}. A label, a column title or standard wording that is true for the new matter too stays: {"keep": true}. Names, dates, figures, places, products and sentences of the old matter never stay: write the new ones, or {"v": ""} when the facts do not know them.
- A cell that holds a label and a value together ("Customer: old name") keeps its label: write the whole cell.
- "lists": for each table its new rows, as many as the facts carry: {"T1": [{"c": ["one value per column"], "src": ["H2"]}]}. A column marked "formula" stays "": it calculates by itself. A column with "values" takes one of exactly those. A number column takes the plain number, without unit.
- Totals calculate by themselves: never write a sum.
- "cols": only when the column titles of a table are people, places or months of the old matter: {"T1": ["all titles"]}. As many as before.
- Every figure, name and date stands in the facts you name. Never guess: what is unknown stays "".
- Nothing in the facts fits this sheet: {"drop": "why"}.
JSON only: {"cells": {}, "lists": {}, "cols": {}, "drop": ""}"""


class Map:
    def __init__(self, ws):
        self.ws, self.name = ws, ws.title
        self.rows = {r[0].row: v for r in ws.iter_rows() if (v := {c.column: _s(c.value) for c in r if _s(c.value)})}
        self.inside = {(r, c) for m in ws.merged_cells.ranges for r in range(m.min_row, m.max_row + 1) for c in range(m.min_col, m.max_col + 1) if (r, c) != (m.min_row, m.min_col)}
        self.lists: list[dict] = []
        nums = sorted(self.rows)
        for r in nums:
            for cols in self._heads(r):
                if any(l["a"] - 1 <= r <= l["b"] and set(cols) & set(l["cols"]) for l in self.lists):
                    continue
                b = self._end(r, cols)
                if b > r:
                    self.lists.append({"id": f"T{len(self.lists) + 1}", "head": r, "cols": cols, "a": r + 1, "b": b})
        for l in self.lists:
            self._learn(l)
        used = {(r, c) for l in self.lists for r in range(l["head"], l["b"] + 1) for c in l["cols"]}
        self.cells = {f"{L(c)}{r}": t for r in nums for c, t in self.rows[r].items() if (r, c) not in used and not t.startswith("=")}
        self.fixed = {f"{L(c)}{r}" for r in nums for c, t in self.rows[r].items() if (r, c) not in used and t.startswith("=")}

    # ---- reading
    def _heads(self, r: int) -> list[list[int]]:
        """Runs of neighbouring marked cells that look alike and have rows under them."""
        ws, v, out, run = self.ws, self.rows[r], [], []
        for c in [*sorted(v), 10 ** 6]:
            if run and c == run[-1] + 1 and _sign(ws.cell(r, c)) == _sign(ws.cell(r, run[0])):
                run.append(c)
                continue
            if len(run) >= 2 and self._is_head(r, run):
                out.append(run)
            run = [c]
        return out

    def _is_head(self, r: int, run: list[int]) -> bool:
        ws, v, under = self.ws, self.rows[r], self.rows.get(r + 1) or {}
        if any(len(v[c].split("\n")[0]) > 40 or v[c].startswith("=") or re.fullmatch(r"[\d.,%\s-]+", v[c]) or re.search(r"[:：]$", v[c]) for c in run) or TOTAL.match(v[run[0]]):
            return False
        mark = _sign(ws.cell(r, run[0]))
        if sum(c in under for c in run) * 2 < len(run) or all(_sign(ws.cell(r + 1, c)) == mark for c in run if c in under):
            return False
        return mark != (False, None) or len(run) >= 3 and all(sum(c in (self.rows.get(q) or {}) for c in run) * 2 >= len(run) for q in (r + 1, r + 2))

    def _end(self, r: int, cols: list[int]) -> int:
        q = r + 1
        while True:
            v = {c: t for c, t in (self.rows.get(q) or {}).items() if c in cols}
            if not v and not any((q, c) in self.inside for c in cols):
                break
            first = v.get(min(v)) if v else ""
            head = lambda h: set(h) & set(cols) and (len(h) >= min(len(cols), 3) and (_sign(self.ws.cell(q, h[0]))[0] or _sign(self.ws.cell(q, h[0])) == _sign(self.ws.cell(r, cols[0]))))      # noqa: E731
            if v and (TOTAL.match(first) or q > r + 1 and any(head(h) for h in self._heads(q))):        # coloured cells of a rota are no header
                break
            if len(cols) > 2 and len(v) == 1 and q > r + 1 and not any((q, c) in self.inside for c in cols) and len(first) > 12:      # a remark under the list
                break
            q += 1
        return q - 1

    def _learn(self, l: dict) -> None:
        ws, seen = self.ws, range(l["a"], l["b"] + 1)
        l["names"] = [self.rows[l["head"]].get(c, "") for c in l["cols"]]
        l["grouped"] = {m.min_col for m in ws.merged_cells.ranges if m.min_col == m.max_col and m.min_row in seen and m.max_row > m.min_row and m.min_col in l["cols"]}
        l["fx"], l["values"], l["num"] = {}, {}, set()
        looks: dict[str, set] = {}
        for c in l["cols"]:
            t = [self.rows.get(r, {}).get(c, "") for r in seen]
            if sum(x.startswith("=") for x in t) * 2 >= max(1, sum(bool(x) for x in t)) and any(x.startswith("=") for x in t):
                l["fx"][c] = [str(ws.cell(r, c).value) if self.rows.get(r, {}).get(c, "").startswith("=") else "" for r in seen][:2]
            real = [ws.cell(r, c).value for r in seen if ws.cell(r, c).value is not None]
            if real and sum(isinstance(x, (int, float)) and not isinstance(x, bool) for x in real) * 2 > len(real):
                l["num"].add(c)
            for r in seen:
                if x := self.rows.get(r, {}).get(c, ""):
                    looks.setdefault(x, set()).add(_sign(ws.cell(r, c)))
        # a word that always has its own colour, wherever in the list it stands (早 green, 晚 orange)
        for c in l["cols"]:
            own = {t for r in seen if (t := self.rows.get(r, {}).get(c, ""))}
            tint = {t for t in own if len(looks[t]) == 1 and next(iter(looks[t]))[1]}
            if own and len(own) <= 8 and all(len(t) <= 12 and len(looks[t]) == 1 for t in own) and tint and len({next(iter(looks[t])) for t in own}) > 1 and c not in l["fx"]:
                l["values"][c] = {t: next(copy.copy(ws.cell(r, q)._style) for r in seen for q in l["cols"] if self.rows.get(r, {}).get(q) == t) for t in sorted(own)}

    def simple(self) -> bool:
        """One list and nothing under it: sheet_like does that, with its blocks that repeat."""
        s = Sheet(self.ws)
        if not s.ok or getattr(s, "repeats", False):
            return s.ok
        return len(self.lists) <= 1 and not any(int(re.sub(r"\D", "", k)) > s.heads[0] for k in [*self.cells, *self.fixed])

    def outline(self) -> dict:
        def some(l):
            rs = [r for r in range(l["a"], l["b"] + 1) if r in self.rows]
            return [["(formula)" if c in l["fx"] else self.rows[r].get(c, "")[:120] for c in l["cols"]] for r in rs[:4]]
        return {"sheet": self.name, "cells": {k: t[:300] for k, t in list(self.cells.items())[:MAX_CELLS]},
                "tables": [{"id": l["id"], "header_row": l["head"], "columns": [{"name": n, **({"formula": True} if c in l["fx"] else {}), **({"number": True} if c in l["num"] else {}), **({"grouped": True} if c in l["grouped"] else {}),
                            **({"values": list(l["values"][c])} if c in l["values"] else {})} for c, n in zip(l["cols"], l["names"])], "old_rows": some(l), "rows_in_sample": l["b"] - l["a"] + 1} for l in self.lists]}

    # ---- proving
    def prove(self, got: dict, pr) -> tuple[dict, list[str], list[str]]:
        """(what may be written, what to put right, labels and wording that stay)."""
        fix, stay, cells, lists = [], [], {}, {}
        ans = got.get("cells") if isinstance(got.get("cells"), dict) else {}
        for k, was in self.cells.items():
            x = ans.get(k)
            if isinstance(x, str):
                x = {"v": x}
            if not isinstance(x, dict):
                fix.append(f"{self.name}: no answer for cell {k} (\"{was[:40]}\")")
                cells[k] = None if self._names(k, was) else ""
                continue
            if x.get("keep") or _s(x.get("v")) == was:
                cells[k] = None
                if not self._names(k, was):
                    stay.append(f"{self.name} {k}: {was[:80]}")
                continue
            v = _s(x.get("v"))
            if v and not pr.ok(_nolabel(v, was), x.get("src"), f"{self.name} {k}"):
                fix.append(f"{self.name}: {k} \"{v[:80]}\" {pr.off[-1]['why'] if pr.off else 'is not in the facts it names'}")
                v = ""
            if not v and (m := re.match(r"^([^:：\n]{1,16}[:：]\s*)\S", was)):          # the value is unknown, its label is not
                v = m[1]
            cells[k] = v
        for l in self.lists:
            rows, n = [], len(l["cols"])
            for r in (got.get("lists") or {}).get(l["id"]) or []:
                c = r.get("c") if isinstance(r, dict) else None
                if not isinstance(c, list) or len(c) != n:
                    fix.append(f"{self.name} {l['id']}: a row needs exactly {n} cells: {str(c)[:80]}")
                    continue
                c = [_s(v) for v in c]
                for j, (q, v) in enumerate(zip(l["cols"], c)):
                    if q in l["fx"]:
                        c[j] = ""
                    elif v and not re.fullmatch(r"\d{1,2}|[^\d\s]{1,8}[-_ ]?\d{1,2}", v) and not pr.ok(re.sub(r"(?m)^\s*\d{1,2}\s*[).、]\s*", "", v), r.get("src"), f"{self.name} {l['id']}"):
                        fix.append(f"{self.name} {l['id']}: \"{v[:80]}\" {pr.off[-1]['why'] if pr.off else 'is not in the facts it names'}")
                        c[j] = ""
                if any(c):
                    rows.append(c)
            if not rows:
                fix.append(f"{self.name}: table {l['id']} ({', '.join(l['names'])[:60]}) has no row")
            lists[l["id"]] = rows
        cols = {k: [_s(t) for t in v] for k, v in (got.get("cols") or {}).items() if isinstance(v, list) and any(l["id"] == k and len(v) == len(l["cols"]) for l in self.lists)}
        return {"cells": cells, "lists": lists, "cols": cols}, fix, stay

    def _names(self, k: str, was: str) -> bool:
        """A label, and not the short answer in the plain cell beside one ("部门 | 旧部门")."""
        c, r = self.ws[k].column, self.ws[k].row
        before = [q for q in self.rows[r] if q < c]
        plain = _sign(self.ws[k]) == (False, None)
        return self._label(was) and not (before and plain and _sign(self.ws.cell(r, max(before))) != (False, None))

    @staticmethod
    def _label(t: str) -> bool:
        return len(t) <= 16 and not re.search(r"[。；，;]", t) and not re.search(r"\d{2,}", t) and not re.search(r"[:：]\s*\S", t)

    # ---- writing
    def fill(self, got: dict) -> int:
        ws = self.ws
        for k, v in got["cells"].items():
            if v is not None:
                c = ws[k]
                c.value = _typed(v, c.value) if v != "" else None
        # tables side by side share their rows: a band of rows is as long as its longest table
        bands: list[dict] = []
        for l in sorted(self.lists, key=lambda l: l["a"]):
            n = max(1, len(got["lists"].get(l["id"]) or []))
            b = next((b for b in bands if l["a"] <= b["b"] and l["b"] >= b["a"]), None)
            if b:
                b["a"], b["b"], b["ls"] = min(b["a"], l["a"]), max(b["b"], l["b"]), [*b["ls"], l]
                b["n"] = max(b["n"], l["a"] - b["a"] + n, *(x["a"] - b["a"] + max(1, len(got["lists"].get(x["id"]) or [])) for x in b["ls"]))
            else:
                bands.append({"a": l["a"], "b": l["b"], "n": n, "ls": [l]})
        old, last, wide = {}, ws.max_row, ws.max_column
        for r in range(1, last + 1):
            for c in range(1, wide + 1):
                q = ws.cell(r, c)
                if not isinstance(q, MergedCell):
                    old[r, c] = q.value
        look = {(r, c): copy.copy(ws.cell(r, c)._style) for r in range(1, last + 1) for c in range(1, wide + 1)}
        high = {r: ws.row_dimensions[r].height for r in range(1, last + 1)}
        merged = [(m.min_row, m.min_col, m.max_row, m.max_col) for m in ws.merged_cells.ranges]

        def to(r: int) -> int:
            """Where row r of the sample stands now; the first and last row of a list stay its first and last."""
            shift = 0
            for b in bands:
                if r > b["b"]:
                    shift += b["n"] - (b["b"] - b["a"] + 1)
                elif r >= b["a"]:
                    return b["a"] + shift + (b["n"] - 1 if r == b["b"] and b["b"] > b["a"] else min(r - b["a"], b["n"] - 1))
            return r + shift

        def moved(fx: str, here: tuple[int, int] | None = None) -> str:
            """A formula with its rows where they stand now. here (old row, new row): the formula of a list row, whose own rows go along."""
            def one(m):
                if m[1] and m[1].rstrip("!").strip("'") != ws.title:
                    return m[0]
                r = int(m[5])
                inside = here and not m[4] and any(b["a"] - 1 <= r <= b["b"] for b in bands if b["a"] <= here[0] <= b["b"])
                return f"{m[1] or ''}{m[2]}{m[3]}{m[4]}{r + here[1] - here[0] if inside else to(r)}"
            return "".join(t if i % 2 else REF.sub(one, t) for i, t in enumerate(re.split(r'("[^"]*")', fx)))
        for m in list(ws.merged_cells.ranges):
            ws.unmerge_cells(str(m))
        end = to(last)
        inband = lambda r: next((b for b in bands if b["a"] <= r <= b["b"]), None)       # noqa: E731
        for r in range(1, max(end, last) + 1):
            ws.row_dimensions[r].height = None
            for c in range(1, wide + 1):
                ws.cell(r, c).value = None
                ws.cell(r, c)._style = copy.copy(look[1, wide]) if (1, wide) not in old else type(look[1, wide])()
        back = {to(r): r for r in range(1, last + 1) if not inband(r)}
        for r, src in back.items():
            for c in range(1, wide + 1):
                q = ws.cell(r, c)
                q._style = copy.copy(look[src, c])
                v = old.get((src, c))
                q.value = moved(v) if isinstance(v, str) and v.startswith("=") else v
            ws.row_dimensions[r].height = high[src]
        total = 0
        for b in bands:
            top = to(b["a"])
            stripe = b["b"] - b["a"] >= 2 and any(_mark(ws, look[b["a"], c]) != _mark(ws, look[b["a"] + 1, c]) and _mark(ws, look[b["a"], c]) == _mark(ws, look[b["a"] + 2, c]) for l in b["ls"] for c in l["cols"] if c not in l["values"])
            for k in range(b["n"]):
                src = b["a"] + (k % 2 if stripe else 0)
                if k == b["n"] - 1 and b["b"] > b["a"] and not stripe:
                    src = b["b"]
                for c in range(1, wide + 1):
                    ws.cell(top + k, c)._style = copy.copy(look[src, c])
                ws.row_dimensions[top + k].height = high[src]
            for l in b["ls"]:
                rows, at = got["lists"].get(l["id"]) or [], to(l["a"]) if l["a"] != b["a"] else top
                plain = {c: next((look[r, c] for r in range(l["a"], l["b"] + 1) if not _mark(ws, look[r, c])[1]), look[l["a"], c]) for c in l["values"]}
                for k, row in enumerate(rows):
                    for c, v in zip(l["cols"], row):
                        q = ws.cell(at + k, c)
                        if c in l["fx"]:
                            f = l["fx"][c]
                            j = 1 if k and len(f) > 1 and f[1] else 0
                            q.value = moved(f[j], (l["a"] + j, at + k)) if f[j] else None
                            continue
                        q.value = _typed(v, next((old.get((r, c)) for r in range(l["a"], l["b"] + 1) if old.get((r, c)) is not None), None)) if v else None
                        if c in l["values"]:
                            q._style = copy.copy(l["values"][c].get(v) or plain[c])
                        if len(str(v)) > 14:
                            al = copy.copy(q.alignment)
                            al.wrap_text = True
                            q.alignment = al
                    ws.row_dimensions[at + k].height = max(ws.row_dimensions[at + k].height or 0, _tall(ws, at + k, l["cols"], {}))
                for c in l["grouped"]:
                    s = 0
                    for k in range(1, len(rows) + 1):
                        if k == len(rows) or rows[k][l["cols"].index(c)] != rows[s][l["cols"].index(c)]:
                            if k - s > 1:
                                ws.merge_cells(start_row=at + s, end_row=at + k - 1, start_column=c, end_column=c)
                            s = k
                if names := got["cols"].get(l["id"]):
                    for c, t in zip(l["cols"], names):
                        ws.cell(to(l["head"]), c).value = t or None
                total += len(rows)
        for a, c1, z, c2 in merged:
            if not inband(a):
                ws.merge_cells(start_row=to(a), end_row=to(z), start_column=c1, end_column=c2)
            elif a == z and c2 > c1:                                         # each row of the list joins the same cells
                b = inband(a)
                if a == b["a"]:
                    for k in range(b["n"]):
                        ws.merge_cells(start_row=to(a) + k, end_row=to(a) + k, start_column=c1, end_column=c2)
        for k, v in got["cells"].items():                                    # a longer text gets its height
            if v:
                r = to(int(re.sub(r"\D", "", k)))
                spans = {(m.min_row, m.min_col): m.max_col for m in ws.merged_cells.ranges if m.min_row == r}
                now, was = _tall(ws, r, list(range(1, wide + 1)), spans), len(self.cells[k])
                if len(v) > was * 1.3 and now > (ws.row_dimensions[r].height or 15):
                    ws.row_dimensions[r].height = now
        self._rest(to, moved)
        return total

    def _rest(self, to, moved) -> None:
        from openpyxl.formatting.formatting import ConditionalFormattingList
        ws = self.ws
        ref = lambda x: f"{L(x.min_col)}{to(x.min_row)}:{L(x.max_col)}{max(to(x.min_row), to(min(x.max_row, 100_000)))}"      # noqa: E731
        keep = [(ref(x), rule) for cf in ws.conditional_formatting for x in cf.sqref.ranges for rule in cf.rules]
        ws.conditional_formatting = ConditionalFormattingList()
        for at, rule in keep:
            rule.formula = [moved(f) for f in rule.formula or []]
            ws.conditional_formatting.add(at, rule)
        for dv in ws.data_validations.dataValidation if ws.data_validations else []:
            dv.sqref = type(dv.sqref)(" ".join(ref(x) for x in dv.sqref.ranges))
        if ws.auto_filter.ref and (l := next((l for l in self.lists), None)):
            ws.auto_filter.ref = f"{L(l['cols'][0])}{to(l['head'])}:{L(l['cols'][-1])}{to(l['b'])}"
        ws.print_area = None
        for ch in ws._charts:
            for s in getattr(ch, "ser", None) or getattr(ch, "series", []):
                for part in ("val", "cat", "xVal", "yVal", "tx"):
                    p = getattr(s, part, None)
                    for q in (getattr(p, "numRef", None), getattr(p, "strRef", None)) if p is not None else ():
                        if q is not None and q.f:
                            q.f = moved(q.f)
                            for cache in ("numCache", "strCache"):
                                if hasattr(q, cache):
                                    setattr(q, cache, None)
        for w in ws.parent.worksheets:                                       # other sheets that calculate with this one
            if w is not ws:
                for row in w.iter_rows():
                    for c in row:
                        if isinstance(c.value, str) and c.value.startswith("=") and ws.title in c.value:
                            c.value = re.sub(rf"((?:'{re.escape(ws.title)}'|{re.escape(ws.title)})!)(\$?[A-Z]{{1,3}}\$?)(\d+)(?::(\$?[A-Z]{{1,3}}\$?)(\d+))?",
                                             lambda m: f"{m[1]}{m[2]}{to(int(m[3]))}" + (f":{m[4]}{to(int(m[5]))}" if m[4] else ""), c.value)


def _nolabel(v: str, was: str) -> str:
    """The new part of a cell whose label stays."""
    m = re.match(r"^([^:：\n]{1,16}[:：]\s*)\S", was)
    return v[len(m[1]):] if m and v.startswith(m[1]) else v


def _mark(ws, style) -> tuple:
    f = ws.parent._fills[style.fillId]
    return bool(ws.parent._fonts[style.fontId].b), (f.fgColor.rgb if isinstance(f.fgColor.rgb, str) else f.fgColor.theme) if getattr(f, "fill_type", None) else None


def _typed(v: str, was):
    """The kind of value the sample had there: a number stays a number, a date a date."""
    t = str(v).strip()
    if isinstance(was, (int, float)) and not isinstance(was, bool) or was is None:
        if m := re.fullmatch(r"([+-]?)[¥￥$€]?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(%?)", t):
            if not (was is None and (len(m[2]) > 1 and m[2][0] == "0" or len(m[2]) > 9)):
                x = float(m[1] + m[2].replace(",", "") + (m[3] or ""))
                x = x / 100 if m[4] else x
                return int(x) if x.is_integer() and not m[4] else x
    if isinstance(was, (dt.datetime, dt.date)) and (m := re.search(r"(20\d\d)\D{1,2}(\d{1,2})\D{1,2}(\d{1,2})", t)):
        try:
            return dt.datetime(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return t
    return t if not t.startswith("=") else "'" + t


def system(lang: str) -> str:
    return PROMPT.replace("LANG", "Simplified Chinese (keep product names)" if lang == "zh" else "English")


def base(m: Map, request: str, names: str, told: str) -> str:
    return f"Request: {request}\nSheets of the workbook: {names}\n\nThis sheet:\n{json.dumps(m.outline(), ensure_ascii=False)}\n\nFacts:\n{told}"
