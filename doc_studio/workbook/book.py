"""Spec and values -> .xlsx (XlsxWriter). Formula cells stay formulas and carry their value, so the file reads
right in a phone preview and recalculates in Excel. Charts are native and read the cells."""
from __future__ import annotations

import datetime as dt
import math
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

from . import calc
from .resolve import Book, BookError

SERIES = ["#257DE0", "#F47230", "#00B894", "#F2A600", "#EE7FAC", "#008A17", "#6A4CE2", "#EC4647"]
INK, SOFT, GRID, HEAD, BAND, PAGE = "#191919", "#666666", "#D9D9D9", "#F1F3F6", "#E3E7ED", "#FFFFFF"
STATE = {"bad": ("#FBE3E3", "#A32021"), "warn": ("#FFF1CC", "#7A5200"), "good": ("#DFF3E2", "#0B5C1E"), "info": ("#E3EEFB", "#174F93"), "muted": ("#F1F3F6", "#666666")}
WORD = {"zh": {"bad": "红", "warn": "黄", "good": "好", "info": "提示", "index": "目录", "params": "参数", "back": "回目录", "asks": "这页回答什么", "page": "页", "group": "给谁看",
               "param": "参数", "value": "值", "note": "说明", "edit": "黄底的格子可以改，改完全表跟着变", "checks": "对数", "a": "甲", "b": "乙", "diff": "差", "ok": "对", "off": "不对", "check": "对什么",
               "level": "级别", "title": "结论", "text": "数据", "act": "建议", "who": "谁来做", "made": "生成于", "rows": "行", "res": "结果"},
        "en": {"bad": "Red", "warn": "Amber", "good": "Good", "info": "Note", "index": "Index", "params": "Parameters", "back": "Index", "asks": "What the page answers", "page": "Page", "group": "For",
               "param": "Parameter", "value": "Value", "note": "Note", "edit": "Yellow cells can be changed; the workbook follows", "checks": "Checks", "a": "A", "b": "B", "diff": "Difference", "ok": "match", "off": "off", "check": "What",
               "level": "Level", "title": "Finding", "text": "Data", "act": "Do", "who": "Owner", "made": "Made", "rows": "rows", "res": "Result"}}
NUM = {"int": "#,##0;-#,##0;0", "num": "#,##0.##", "num1": "#,##0.0;-#,##0.0;0.0", "num2": "#,##0.00;-#,##0.00;0.00", "num3": "0.000", "pct": "0%", "pct1": "0.0%", "dpct": "+0%;-0%;0%", "dnum": "+#,##0.0;-#,##0.0;0.0", "dint": "+#,##0;-#,##0;0",
       "ym": '0000"-"00', "date": "yyyy-mm-dd", "text": "General", "code": "@"}
ROW_PX, PT = 22, .75
LEFT = {"text", "code", "date"}


def wide(v) -> float:
    """Width in characters: a Chinese character takes two."""
    return sum(1.95 if ord(ch) > 0x2E7F else 1.05 for ch in str(v))


def _half_up(v: float, n: int) -> Decimal:
    """Excel's rounding: the 15 digits it keeps, and a half goes away from zero. Python's own takes 2.5 to 2, and 210.49999999999997 (one
    SQLite's sum) and 210.5 (another's) to two different figures."""
    return Decimal(f"{v:.15g}").quantize(Decimal(1).scaleb(-n), ROUND_HALF_UP) + 0        # + 0: never "-0"


def shown(v, fmt) -> str:
    """The value the way Excel prints it, for widths, tiles and the dashboard."""
    if v is None or v == "":
        return ""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return str(v)
    if fmt == "ym":
        return f"{int(v) // 100}-{int(v) % 100:02d}"
    if fmt in ("pct", "pct1", "dpct"):
        n = 1 if fmt == "pct1" else 0
        d = _half_up(v * 100, n)
        return f"{d:{'+' if fmt == 'dpct' and d else ''},.{n}f}%" if d or n else "0%"
    if fmt == "int":
        return f"{_half_up(v, 0):,.0f}"
    if fmt == "dint":
        return f"{d:+,.0f}" if (d := _half_up(v, 0)) else "0"
    if fmt == "dnum":
        return f"{_half_up(v, 1):+,.1f}"
    if fmt in ("num1", "num2", "num3"):
        return f"{_half_up(v, int(fmt[-1])):,.{fmt[-1]}f}"
    return f"{_half_up(v, 2):,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def lines(v, width) -> int:
    """Rows of text a wrapped cell needs."""
    return sum(max(1, math.ceil(wide(p) / max(1.0, width - .7))) for p in str(v).split("\n")) if v not in (None, "") else 1


class Writer:
    def __init__(self, book: Book, path):
        self.k, self.path, self.lang = book, Path(path), book.lang
        self.w = WORD.get(self.lang, WORD["en"])
        self.accent = book.spec.get("accent") or "#B3261E"
        self.font = book.spec.get("font") or ("Microsoft YaHei" if self.lang == "zh" else "Arial")
        self.wb = xlsxwriter.Workbook(str(path), {"strings_to_numbers": False, "strings_to_formulas": False, "strings_to_urls": False, "nan_inf_to_errors": True})
        self.wb.set_calc_mode("auto")
        self.wb.set_properties({"title": book.spec["title"], "comments": "Every figure is one SQL SELECT; formulas are live.", **({"created": dt.datetime.fromisoformat(book.spec["today"])} if book.spec.get("today") else {})})
        self.fmts: dict = {}
        self.formulas: list = []          # (sheet, cell, value): what verify.py compares after a recalculation
        self.pos: dict = {}               # table id -> where its cells are
        self.report = {"sheets": [], "formulas": 0, "charts": 0, "tables": 0, "rows": 0}

    def f(self, **kw):
        kw = {"font_name": self.font, "font_size": 10, "font_color": INK, "valign": "vcenter", **kw}
        key = tuple(sorted(kw.items()))
        if key not in self.fmts:
            self.fmts[key] = self.wb.add_format(kw)
        return self.fmts[key]

    # ---- layout: every table's place is settled before a cell is written, so a formula can point anywhere
    def plan(self):
        for s in self.k.sheets:
            widths: dict[int, float] = {}
            for b in s["blocks"]:
                t = b.get("table")
                if t:
                    for j, c in enumerate(t.cols):
                        widths[j] = max(widths.get(j, 0), self._width(t, c))
                elif b["type"] == "findings":
                    for j, w in enumerate(self._find_widths(b)):
                        widths[j] = max(widths.get(j, 0), w)
            for j in range(max(widths, default=-1) + 1, 8):
                widths[j] = 11
            s["widths"] = widths
            r = 3
            for b in s["blocks"]:
                b["row"] = r
                r = self._height(s, b, r)
            s["end"] = r

    def _width(self, t, c) -> float:
        if c.get("width"):
            return float(c["width"])
        vals = [shown(t.value(i, c["key"]), c["fmt"]) for i in range(min(len(t.rows), 400))]
        if t.has_total:
            vals.append(shown(t.value("T", c["key"]), c["fmt"]))
        body = max((wide(v) for v in vals), default=4)
        head = max((wide(p) for p in re.split(r"\n", str(shown(c["title"], c.get("title_fmt"))))), default=4)
        cap = 34 if c["fmt"] in LEFT else 16
        return min(cap, max(7.5, body + 2.2, min(head, 14) + 2.4))

    def _find_widths(self, b):
        return [7, 30, 46, 40, 16]

    def _heads(self, b) -> int:
        """Rows above the first data row: title, note, band, header."""
        t = b["table"]
        return bool(b.get("title")) + bool(b.get("note")) + any(c.get("band") for c in t.cols) + 1

    def _height(self, s, b, r) -> int:
        t, w = b["type"], s["widths"]
        if t == "text":
            b["h"] = max(1, lines(b["text"], sum(w.get(j, 9) for j in range(8))))
            return r + 2
        if t == "kpis":
            return r + (1 if b.get("title") else 0) + 4 * math.ceil(len(b["items"]) / len(self._tiles(s, len(b["items"])))) + 0
        if t == "findings":
            return r + bool(b.get("title")) + 1 + max(1, len(b["items"])) + 1
        if t == "chart":
            b["px"] = (b.get("rows") or (max(12, min(26, len(self.k.tables[b["of"]].rows) + 6)) if b["kind"] in ("bar", "stackedbar") else 14)) * ROW_PX
            mate = next((x for x in s["blocks"] if x.get("table") is not None and x["table"].id == b["of"]), None)
            if b.get("at") == "side" and mate is not None and "row" in mate:        # a table that comes later has no place yet: the chart goes below
                b["row"] = mate["row"]
                b["left"] = sum(self._px(w.get(j, 9)) for j in range(len(mate["table"].cols))) + 24 + sum(o["wpx"] + 12 for o in s["blocks"] if o.get("side_of") == b["of"])
                b["wpx"], b["side_of"] = b.get("wide") or 560, b["of"]
                return max(r, mate["row"] + math.ceil(b["px"] / ROW_PX) + 2)
            b["wpx"] = b.get("wide") or 620
            prev = s["blocks"][s["blocks"].index(b) - 1] if s["blocks"].index(b) else None
            if prev is not None and prev["type"] == "chart" and not prev.get("side_of") and b.get("at") == "beside":
                b["row"], b["left"] = prev["row"], prev["left"] + prev["wpx"] + 12
                return max(r, b["row"] + math.ceil(b["px"] / ROW_PX) + 1)
            b["left"] = 0
            return r + math.ceil(b["px"] / ROW_PX) + 1
        tab = b["table"]
        first = r + self._heads(b)
        self.pos[tab.id] = {"sheet": s["name"], "first": first, "last": first + max(1, len(tab.rows)) - 1, "cols": {k: j for j, k in enumerate(tab.order)}}
        return first + max(1, len(tab.rows)) + (1 if tab.has_total else 0) + 1

    @staticmethod
    def _px(w) -> int:
        return int(w * 7 + 5)

    def _tiles(self, s, want) -> list[tuple[int, int]]:
        """Column spans of about the same width, one for each tile when the page is wide enough."""
        w = s["widths"]
        last = max(len(w), 8)
        room = min(sum(w.get(j, 9) for j in range(last)), 150)
        n = max(1, min(want, 6, int(room // 16)))
        out, j = [], 0
        while j < last and len(out) < n:
            a, tot, goal = j, 0.0, max(16, room / n)
            while j < last + 4 and (tot < 16 or tot + w.get(j, 9) / 2 < goal):
                tot += w.get(j, 9)
                j += 1
            out.append((a, j - 1))
        return out

    # ---- formula text
    def text(self, f, tab, i) -> str:
        p = self.pos[tab.id] if tab else None
        row = (p["last"] + 1 if i == "T" else p["first"] + i) if tab else 0

        def rep(m):
            kind, name, end = (m[1] or "").rstrip(":"), m[2], m[3]
            if kind == "p":
                return f"p_{name}"
            if kind == "#":
                return self._range(tab.id, name, False)
            if kind == "t":
                t, k = name.rsplit(".", 1)
                return self._range(t, k, not tab or self.pos[t]["sheet"] != p["sheet"])
            a = xl_rowcol_to_cell(row, p["cols"][name])
            return f"{a}:{xl_rowcol_to_cell(row, p['cols'][end])}" if end else a
        return calc.REF.sub(rep, f if f.startswith("=") else "=" + f)

    def _range(self, tid, key, sheet) -> str:
        p = self.pos[tid]
        c = xl_col_to_name(p["cols"][key])
        r = f"${c}${p['first'] + 1}:${c}${p['last'] + 1}"
        return f"'{p['sheet']}'!{r}" if sheet else r

    # ---- write
    def write(self) -> dict:
        self.plan()
        used = {s["name"] for s in self.k.sheets}
        self.index_name = self.w["index"] if self.w["index"] not in used else "Index"
        self.param_name = self.w["params"] if self.w["params"] not in used else "Parameters"
        index = self.wb.add_worksheet(self.index_name)
        sheets = [(s, self.wb.add_worksheet(s["name"])) for s in self.k.sheets]
        if self.k.params:
            self._params(self.wb.add_worksheet(self.param_name))
        self._index(index)
        for s, ws in sheets:
            self._sheet(s, ws)
        self.wb.close()
        self.report.update(formulas=len(self.formulas), proved=self.k.proved, sheets=[s["name"] for s in self.k.sheets])
        return self.report

    def _page(self, ws, title, ask="", landscape=True, repeat=None):
        ws.hide_gridlines(2)
        ws.set_default_row(ROW_PX * PT)
        ws.set_row(0, 30)
        ws.write_string(0, 0, title, self.f(font_size=16, bold=True))
        ws.set_row(1, 20)
        ws.write_string(1, 0, ask or "", self.f(font_color=SOFT))
        ws.set_row(2, 6, self.f(top=5, top_color=self.accent))
        if landscape:
            ws.set_landscape()
        ws.set_paper(9)
        ws.fit_to_pages(1, 0)
        ws.set_margins(.4, .4, .5, .6)
        ws.set_footer(f"&L&8 {self.k.spec['title'].replace('&', '&&')}&C&8 &A&R&8 &P / &N")
        if repeat is not None:
            ws.repeat_rows(*repeat)

    def _params(self, ws):
        self._page(ws, self.param_name, self.w["edit"])
        for j, x in enumerate((30, 16, 80)):
            ws.set_column(j, j, x, self.f())
        for j, k in enumerate(("param", "value", "note")):
            ws.write_string(3, j, self.w[k], self.f(bold=True, bg_color=HEAD, bottom=1, bottom_color=GRID))
        for i, p in enumerate(self.k.spec["params"], 4):
            v, fm = self.k.params[p["id"]], p.get("fmt") or "num"
            cell = self.f(num_format=NUM.get(fm, "General"), align="right", bottom=1, bottom_color=GRID, **({"bg_color": "#FFF8D6", "font_color": "#0000FF"} if p.get("input") else {}))
            ws.write_string(i, 0, p.get("label") or p["id"], self.f(bottom=1, bottom_color=GRID))
            self._put(ws, i, 1, v, cell)
            ws.write_string(i, 2, p.get("note") or "", self.f(font_color=SOFT, text_wrap=True, bottom=1, bottom_color=GRID))
            n = lines(p.get("note") or "", 80)
            if n > 1:
                ws.set_row(i, n * 15 + 4)
            self.wb.define_name(f"p_{p['id']}", f"='{self.param_name}'!$B${i + 1}")
        ws.freeze_panes(4, 0)

    def _index(self, ws):
        sp = self.k.spec
        self._page(ws, sp["title"], sp.get("subtitle") or "")
        for j, x in enumerate((20, 24, 84, 12)):
            ws.set_column(j, j, x, self.f())
        r = 3
        if sp.get("note"):
            n = max(1, lines(sp["note"], 138))
            ws.merge_range(r, 0, r, 3, sp["note"], self.f(text_wrap=True, valign="top", font_color=SOFT))
            ws.set_row(r, n * 15 + 6)
            r += 2
        for j, k in enumerate(("group", "page", "asks", "rows")):
            ws.write_string(r, j, self.w[k], self.f(bold=True, bg_color=HEAD, bottom=1, bottom_color=GRID, align="right" if k == "rows" else "left"))
        last = None
        for s in self.k.sheets:
            r += 1
            g = s.get("group") or ""
            line = {"bottom": 1, "bottom_color": GRID}
            ws.write_string(r, 0, g if g != last else "", self.f(bold=True, **line))
            ws.write_url(r, 1, f"internal:'{s['name']}'!A1", self.f(font_color="#1757AC", underline=1, **line), s["name"])
            ws.write_string(r, 2, s.get("ask") or "", self.f(text_wrap=True, **line))
            ws.write_number(r, 3, sum(len(b["table"].rows) if b.get("table") is not None else len(b.get("items") or []) if b["type"] == "findings" else 0 for b in s["blocks"]), self.f(num_format="#,##0", font_color=SOFT, **line))
            n = lines(s.get("ask") or "", 84)
            if n > 1:
                ws.set_row(r, n * 15 + 6)
            last = g
        if self.k.checks:
            r += 2
            ws.write_string(r, 0, self.w["checks"], self.f(font_size=12, bold=True))
            r += 1
            for j, k in enumerate(("ok", "check", "note", "diff")):
                ws.write_string(r, j, {"ok": self.w["res"], "check": self.w["check"], "note": self.w["note"], "diff": self.w["diff"]}[k], self.f(bold=True, bg_color=HEAD, bottom=1, bottom_color=GRID, align="right" if k == "diff" else "left"))
            for c in self.k.checks:
                r += 1
                bg, ink = STATE["good" if c["ok"] else "bad"]
                ws.write_string(r, 0, self.w["ok"] if c["ok"] else self.w["off"], self.f(bg_color=bg, font_color=ink, bold=True))
                ws.write_string(r, 1, c["name"], self.f(text_wrap=True))
                t = f"{shown(c['a'], 'num2')} = {shown(c['b'], 'num2')}" if c["ok"] else f"{shown(c['a'], 'num2')} / {shown(c['b'], 'num2')}"
                ws.write_string(r, 2, t + (f"   {c['note']}" if c.get("note") else ""), self.f(text_wrap=True, font_color=SOFT))
                self._put(ws, r, 3, c["diff"], self.f(num_format="0.00"))
                n = max(lines(c["name"], 24), lines(t + "   " + (c.get("note") or ""), 84))
                if n > 1:
                    ws.set_row(r, n * 15 + 6)

    def _put(self, ws, r, c, v, fm):
        if v is None or v == "":
            ws.write_blank(r, c, None, fm)
        elif isinstance(v, bool) or not isinstance(v, (int, float)):
            ws.write_string(r, c, str(v)[:32000], fm)
        else:
            ws.write_number(r, c, v, fm)

    def _formula(self, ws, r, c, text, v, fm, sheet):
        ws.write_formula(r, c, text, fm, "" if v is None else v)
        self.formulas.append((sheet, xl_rowcol_to_cell(r, c), v))

    def _sheet(self, s, ws):
        tabs = [b for b in s["blocks"] if b.get("table") is not None]
        head = self.pos[tabs[0]["table"].id]["first"] - 1 if len(tabs) == 1 else None
        self._page(ws, s["name"], s.get("ask") or "", repeat=(head, head) if head is not None else None)
        for j, x in s["widths"].items():
            ws.set_column(j, j, x, self.f())
        end = max(len(s["widths"]) - 1, 7)
        ws.write_url(0, min(end, 7), f"internal:'{self.index_name}'!A1", self.f(font_color="#1757AC", underline=1, align="right"), self.w["back"])
        if s.get("color"):
            ws.set_tab_color(s["color"])
        if s.get("state") == "hidden":
            ws.hide()
        if s["end"] <= 62:
            ws.fit_to_pages(1, 1)
        if head is not None and len(tabs[0]["table"].rows) > 18:
            left = tabs[0].get("freeze", 1)
            ws.freeze_panes(head + 1, left)
        for b in s["blocks"]:
            getattr(self, f"_b_{b['type']}")(s, ws, b)
        flt = next((b for b in tabs if b.get("filter")), tabs[0] if len(tabs) == 1 and len(tabs[0]["table"].rows) > 8 and tabs[0].get("filter", True) else None)
        if flt:
            p = self.pos[flt["table"].id]
            ws.autofilter(p["first"] - 1, 0, p["last"], len(p["cols"]) - 1)

    def _title(self, ws, r, b) -> int:
        if b.get("title"):
            ws.write_string(r, 0, b["title"], self.f(font_size=12, bold=True))
            r += 1
        return r

    def _b_text(self, s, ws, b):
        ws.merge_range(b["row"], 0, b["row"], 7, b["text"], self.f(text_wrap=True, valign="top", font_color=SOFT))
        ws.set_row(b["row"], b["h"] * 15 + 6)

    def _b_kpis(self, s, ws, b):
        r = self._title(ws, b["row"], b)
        spans = self._tiles(s, len(b["items"]))
        for n, it in enumerate(b["items"]):
            a, z = spans[n % len(spans)]
            y = r + 4 * (n // len(spans))
            fm = it.get("fmt") or "num1"
            side = {"left": 5, "left_color": self.accent if it.get("state") not in STATE else STATE[it["state"]][1], "bg_color": "#F8F9FB", "indent": 1}
            ink = STATE[it["state"]][1] if it.get("state") in ("bad", "warn", "good") else INK

            def span(row, v, fmt, formula=None):
                if a != z:
                    ws.merge_range(row, a, row, z, "", fmt)
                if formula:
                    self._formula(ws, row, a, formula, v, fmt, s["name"])
                else:
                    self._put(ws, row, a, v, fmt)
            span(y, it.get("label") or "", self.f(font_color=SOFT, **side))
            span(y + 1, it.get("value"), self.f(font_size=18, bold=True, font_color=ink, align="left", num_format=NUM[fm], **side), self.text(it["f"], None, 0) if it.get("f") else None)
            sub = str(it.get("sub") or "")
            w = sum(s["widths"].get(j, 9) for j in range(a, z + 1))
            span(y + 2, sub, self.f(font_size=9, font_color=SOFT, text_wrap=True, align="left", valign="top", **side))
            it["subrows"] = lines(sub, w * .95)
            ws.set_row(y + 1, 30)
        for q in range(math.ceil(len(b["items"]) / len(spans))):
            most = max(it["subrows"] for it in b["items"][q * len(spans):(q + 1) * len(spans)])
            ws.set_row(r + 4 * q + 2, 13 * most + 6)
            ws.set_row(r + 4 * q + 3, 8)

    def _b_findings(self, s, ws, b):
        r = self._title(ws, b["row"], b)
        keys = ("level", "title", "text", "act", "who")
        for j, k in enumerate(keys):
            ws.write_string(r, j, self.w[k], self.f(bold=True, bg_color=HEAD, bottom=1, bottom_color=GRID))
        for it in b["items"]:
            r += 1
            lv = it.get("level") if it.get("level") in STATE else "info"
            bg, ink = STATE[lv]
            line = {"bottom": 1, "bottom_color": GRID, "text_wrap": True}
            ws.write_string(r, 0, self.w.get(lv, lv), self.f(bg_color=bg, font_color=ink, bold=True, align="center", **line))
            for j, k in enumerate(keys[1:], 1):
                self._put(ws, r, j, it.get(k), self.f(bold=k == "title", font_color=INK if k != "who" else SOFT, **line))
            n = max(lines(it.get(k) or "", s["widths"].get(j, 10)) for j, k in enumerate(keys[1:], 1))
            ws.set_row(r, max(22, n * 15 + 6))

    def _b_table(self, s, ws, b):
        t, r = b["table"], self._title(ws, b["row"], b)
        self.report["tables"] += 1
        self.report["rows"] += len(t.rows)
        if b.get("note"):
            ws.write_string(r, 0, b["note"], self.f(font_size=9, font_color=SOFT))
            r += 1
        if any(c.get("band") for c in t.cols):
            j = 0
            while j < len(t.cols):
                k = j
                while k + 1 < len(t.cols) and t.cols[k + 1].get("band") == t.cols[j].get("band"):
                    k += 1
                name = t.cols[j].get("band")
                if name:
                    fm = self.f(bold=True, bg_color=BAND, align="center", left=1, right=1, left_color=PAGE, right_color=PAGE)
                    ws.merge_range(r, j, r, k, name, fm) if k > j else ws.write_string(r, j, name, fm)
                j = k + 1
            r += 1
        tall = 1
        for j, c in enumerate(t.cols):
            h = shown(c["title"], c.get("title_fmt"))
            left = c["fmt"] in LEFT or j == 0 and c["fmt"] == "ym"
            fm = self.f(bold=True, bg_color=HEAD, text_wrap=True, align="left" if left else "right", **({"indent": 1} if left and j else {}), bottom=2, bottom_color="#8A919C", **({"font_color": "#7A5200"} if c.get("input") else {}))
            ws.write_string(r, j, h, fm)
            tall = max(tall, lines(h, s["widths"][j]))
        ws.set_row(r, tall * 15 + 8)
        p = self.pos[t.id]
        n = len(t.rows)
        if not n:
            ws.write_string(p["first"], 0, self.k.words["none"], self.f(font_color=SOFT, italic=True))
        for i in range(n):
            need = 1
            for j, c in enumerate(t.cols):
                v = t.value(i, c["key"])
                kw = {"num_format": NUM[c["fmt"]], "align": "left" if c["fmt"] in LEFT or j == 0 and c["fmt"] == "ym" else "right", "bottom": 1, "bottom_color": "#ECECEC"}
                if c["fmt"] in LEFT:
                    kw.update(text_wrap=True, **({"indent": 1} if j else {}))
                    if v not in (None, "") and len(str(v)) > 6:
                        need = max(need, lines(v, s["widths"][j] - (1 if j else 0)))
                if c.get("strong") or j == 0 and b.get("strong_first", True) and c["fmt"] == "text":
                    kw["bold"] = True
                if c.get("input") or t.rows[i].get("_new") and not c.get("f"):
                    kw.update(bg_color="#FFF8D6", font_color="#0000FF")
                if t.kinds.get((i, c["key"])) in ("forecast", "预测", "计划"):
                    kw.update(italic=True, font_color="#7D7D7D")
                fm = self.f(**kw)
                y, x = p["first"] + i, j
                if c.get("f"):
                    self._formula(ws, y, x, self.text(c["f"], t, i), v, fm, s["name"])
                elif c.get("link") and v not in (None, ""):
                    ws.write_url(y, x, f"internal:'{c['link']}'!A1", self.f(**{**kw, "font_color": "#1757AC", "underline": 1}), str(v))
                else:
                    self._put(ws, y, x, v, fm)
            if need > 1:
                ws.set_row(p["first"] + i, min(need, 8) * 15 + 5)
        if t.has_total:
            y = p["last"] + 1
            for j, c in enumerate(t.cols):
                fm = self.f(bold=True, top=1, top_color="#8A919C", bg_color="#F8F9FB", num_format=NUM[c["fmt"]], align="left" if c["fmt"] in LEFT else "right")
                f = c.get("total")
                if j == 0 and not f:
                    ws.write_string(y, 0, self.k.words["total"], fm)
                elif f == "sum":
                    self._formula(ws, y, j, f"=SUBTOTAL(109,{xl_rowcol_to_cell(p['first'], j)}:{xl_rowcol_to_cell(p['last'], j)})", t.value("T", c["key"]), fm, s["name"])
                elif f and f != "none":
                    self._formula(ws, y, j, self.text(f, t, "T"), t.value("T", c["key"]), fm, s["name"])
                else:
                    ws.write_blank(y, j, None, fm)
        if n:
            self._looks(ws, b, t, p)

    _b_matrix = _b_table

    def _looks(self, ws, b, t, p):
        a, z = p["first"], p["last"]
        for j, c in enumerate(t.cols):
            rng = (a, j, z, j)
            for fl in c.get("flags") or []:
                bg, ink = STATE[fl["style"]]
                fm = self.wb.add_format({"bg_color": bg, "font_color": ink, "bold": fl["style"] in ("bad", "warn")})
                first = xl_rowcol_to_cell(a, j, col_abs=True)
                if "has" in fl:
                    ws.conditional_format(*rng, {"type": "text", "criteria": "containing", "value": fl["has"], "format": fm, "stop_if_true": True})
                else:
                    v = fl["v"]
                    v = f"p_{v[2:]}" if isinstance(v, str) and v.startswith("p:") else v
                    ws.conditional_format(*rng, {"type": "formula", "criteria": f"=AND(ISNUMBER({first}),{first}{fl['op']}{v})", "format": fm, "stop_if_true": True})
            if c.get("bar"):
                ws.conditional_format(*rng, {"type": "data_bar", "bar_solid": True, "bar_color": "#B6D5F8", "min_type": "num", "min_value": 0})
            if c.get("list"):
                ws.data_validation(*rng, {"validate": "list", "source": c["list"]})
            elif c.get("input") and c["fmt"] not in LEFT:
                ws.data_validation(*rng, {"validate": "decimal", "criteria": ">=", "value": 0, "ignore_blank": True})
        if b.get("scale") and getattr(t, "heads", None):
            c0, c1 = p["cols"][t.heads[0]], p["cols"][t.heads[-1]]
            ws.conditional_format(a, c0, z, c1, {"type": "2_color_scale", "min_type": "num", "min_value": 0, "min_color": "#FFFFFF", "max_type": "percentile", "max_value": 95, "max_color": "#84B9F3"})

    def _b_chart(self, s, ws, b):
        t = self.k.tables[b["of"]]
        if not t.rows:
            return
        self.report["charts"] += 1
        p, kind = self.pos[t.id], b["kind"]
        lab, small = {"name": self.font, "size": 9, "color": SOFT}, {"name": self.font, "size": 8, "color": SOFT}
        base = {"column": ("column", None), "bar": ("bar", None), "line": ("line", None), "stacked": ("column", "stacked"), "stackedbar": ("bar", "stacked"),
                "combo": ("column", "stacked"), "waterfall": ("column", "stacked"), "doughnut": ("doughnut", None)}[kind]
        make = lambda k, sub=None: self.wb.add_chart({"type": k, **({"subtype": sub} if sub else {})})
        ch, over = make(*base), None
        xk = b["x"]
        cats = [p["sheet"], p["first"], p["cols"][xk], p["last"], p["cols"][xk]]
        n, shown_n = len(t.rows), 0
        for m, y in enumerate(b["y"]):
            j = p["cols"][y["key"]]
            col = y.get("color") or SERIES[m % 8]
            line = kind == "line" or y.get("line")
            se = {"name": y.get("name") or shown(t.by_key[y["key"]]["title"], t.by_key[y["key"]].get("title_fmt")), "categories": cats, "values": [p["sheet"], p["first"], j, p["last"], j]}
            fm = t.by_key[y["key"]]["fmt"]
            if kind == "waterfall" and y.get("hidden"):
                se.update(fill={"none": True}, border={"none": True})
            elif kind == "doughnut":
                se["points"] = [{"fill": {"color": SERIES[q % 8]}, "border": {"color": "#FFFFFF", "width": 1.5}} for q in range(n)]
                se["data_labels"] = {"percentage": True, "font": {**small, "color": "#FFFFFF", "bold": True}}
            elif line:
                se["line"] = {"color": col, "width": 2.25, **({"dash_type": "dash"} if y.get("dash") else {})}
                se["marker"] = {"type": "circle", "size": 5, "fill": {"color": col}, "border": {"color": "#FFFFFF"}} if n <= 16 else {"type": "none"}
            else:
                se.update(fill={"color": col}, border={"color": "#FFFFFF", "width": .75}, gap=y.get("gap", 60 if kind != "bar" else 45), **({"overlap": -5} if kind in ("column", "bar", "combo") and len(b["y"]) > 1 else {}))
            few = n * len(b["y"]) <= 16 or kind == "bar" and len(b["y"]) == 1
            if y.get("labels", few and not y.get("hidden")) and kind != "doughnut":
                se["data_labels"] = {"value": True, "font": small, "num_format": {"num1": "#,##0;;", "num2": "#,##0.0;;", "int": "#,##0;;"}.get(fm, NUM[fm]), **({"position": "above"} if line else {"position": "outside_end"} if base[1] is None else {})}
            if line and kind == "combo":
                over = over or make("line")
                over.add_series(se)
            else:
                ch.add_series(se)
            shown_n += not y.get("hidden")
        if over:
            ch.combine(over)
        ch.set_title({"name": b.get("title") or "", "overlay": False, "name_font": {"name": self.font, "size": 11, "bold": True, "color": INK}} if b.get("title") else {"none": True})
        if kind != "doughnut":
            fm = NUM[t.by_key[b["y"][0]["key"]]["fmt"]]
            val = {"num_font": lab, "major_gridlines": {"visible": True, "line": {"color": "#E7E7E7", "width": .75}}, "line": {"none": True}, "num_format": "0%" if "%" in fm else "#,##0", "min": b.get("min")}
            val = {k: v for k, v in val.items() if v is not None}
            cat = {"num_font": lab, "line": {"color": "#C2C2C2"}, "major_tick_mark": "none", **({"num_format": NUM["ym"]} if t.by_key[xk]["fmt"] == "ym" else {})}
            if kind in ("bar", "stackedbar"):
                ch.set_x_axis({**val, "major_gridlines": {"visible": False}, "visible": False} if shown_n == 1 else val)
                ch.set_y_axis({**cat, "reverse": True, "label_position": "low"})
            else:
                ch.set_x_axis({**cat, "label_position": "low"})
                ch.set_y_axis(val)
        hide = [i for i, y in enumerate(b["y"]) if y.get("hidden")]
        ch.set_legend({"none": True} if shown_n < 2 and kind != "doughnut" else {"position": "bottom" if kind != "doughnut" else "right", "font": lab, **({"delete_series": hide} if hide else {})})
        ch.set_size({"width": b["wpx"], "height": b["px"] - 8})
        ch.set_chartarea({"border": {"color": "#E3E3E3"}, "fill": {"color": "#FFFFFF"}})
        ch.show_blanks_as("gap")
        ws.insert_chart(b["row"], 0, ch, {"x_offset": b["left"] + 2, "y_offset": 4, "object_position": 2, "description": b.get("title") or ""})


def write(spec: dict, db, path, book: Book | None = None) -> dict:
    """The workbook file. A spec whose SQL or formulas do not hold is refused, with every reason."""
    own, k = book is None, book or Book(spec, db)
    try:
        if k.errors:
            raise BookError(k.errors)
        w = Writer(k, path)
        rep = w.write()
        rep.update(path=str(path), checks=[{x: c[x] for x in ("name", "a", "b", "diff", "ok")} for c in k.checks], cells=w.formulas, made=dt.datetime.now().isoformat(timespec="seconds"))
        return rep
    finally:
        if own:
            k.close()
