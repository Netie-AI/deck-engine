"""A workbook without a sample: the model says which sheets and rows, code proves every figure and makes a clean Excel file
(header band, filters, frozen head, widths by content, status colours). Big tables go through app_studio's exporter instead."""
from __future__ import annotations

import io
import re

from .. import deck_like

BOOK = """You make a work spreadsheet for a company from collected facts. Rows people will read, sort and keep filling in.
Language: LANG. Short cells: one thing per cell, dates as 2026-11-30 when the fact has the full date, numbers as numbers without unit (the unit stands in the column head).
- 1 to 5 sheets, each with one kind of row. The first sheet is what the reader needs first. 4 to 9 columns per sheet, 5 to 60 rows: every fact that fits, nothing invented.
- An unknown cell stays "". Columns people fill in later (owner, date, remark) are welcome and stay "".
- "src" of every row names its facts; every figure in the row stands in them.
JSON only: {"title": "", "sheets": [{"name": "", "note": "one line: what this sheet is and as of when", "columns": [""], "rows": [{"c": [""], "src": ["H1"]}]}], "asks": [""]}"""
STATE = {"good": r"已完成|完成|通过|正常|是|done|passed|ok", "mid": r"进行中|待|计划|未开始|open|planned|in progress", "bad": r"未通过|不满足|高|高风险|逾期|阻塞|failed|late|blocked|high"}
FILL = {"good": "E3F1E6", "mid": "FFF3D6", "bad": "F9DCDC"}


def write(facts: list[dict], lines: dict[str, str], request: str, known: str, ask, lang: str = "zh", log=lambda t: None) -> dict:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    log("想好要几张表" if lang == "zh" else "planning the sheets")
    told = "\n".join(f"{f['id']} [{f['type']}] {f['when'] + ' ' if f['when'] else ''}{f['text']}" for f in facts)
    got = ask(BOOK.replace("LANG", "Simplified Chinese" if lang == "zh" else "English"), f"Request: {request}\n\nRemembered:\n{known or 'nothing'}\n\nFacts:\n{told}", "sheets")
    pr, wb, made = deck_like.Proof(facts, lines, lang), Workbook(), []
    wb.remove(wb.active)
    thin, face = Side(style="thin", color="D9D9D9"), "Microsoft YaHei"
    for s in [s for s in got.get("sheets") or [] if isinstance(s, dict)][:5]:
        cols = [str(c)[:30] for c in s.get("columns") or []][:12]
        rows = []
        for r in s.get("rows") or []:
            c = [("" if v is None else v) for v in (r.get("c") if isinstance(r, dict) else r) or []][:len(cols)]
            c = [v if v == "" or pr.ok(deck_like._num(v) if isinstance(v, (int, float)) else v, r.get("src") if isinstance(r, dict) else [], str(s.get("name"))) else "" for v in c]
            if any(v != "" for v in c):
                rows.append(c + [""] * (len(cols) - len(c)))
        if not cols or not rows:
            continue
        name = re.sub(r"[\[\]:*?/\\]", " ", str(s.get("name") or "表")).strip()[:28] or "表"
        ws = wb.create_sheet(name if name not in wb.sheetnames else f"{name} {len(wb.sheetnames) + 1}")
        ws.sheet_view.showGridLines = False
        ws["A1"], ws["A2"] = str(s.get("name") or name), str(s.get("note") or "")
        ws["A1"].font, ws["A2"].font = Font(name=face, size=15, bold=True, color="8B0000"), Font(name=face, size=10, color="666666")
        ws.row_dimensions[1].height = 26
        for j, c in enumerate(cols, 1):
            x = ws.cell(4, j, c)
            x.font, x.fill = Font(name=face, size=10.5, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="B5121B")
            x.alignment, x.border = Alignment(horizontal="center", vertical="center", wrap_text=True), Border(thin, thin, thin, thin)
        wide = [max(8, min(46, max(deck_like.width(str(v), 1) for v in [cols[j], *(r[j] for r in rows)]) * 1.9 + 3)) for j in range(len(cols))]
        short = [max([deck_like.width(str(r[j]), 1) for r in rows] + [0]) <= 6.5 for j in range(len(cols))]       # one way of standing per column
        for i, r in enumerate(rows, 5):
            for j, v in enumerate(r, 1):
                x = ws.cell(i, j, v if v != "" else None)
                x.font, x.border = Font(name=face, size=10.5), Border(thin, thin, thin, thin)
                num = isinstance(v, (int, float)) and not isinstance(v, bool)
                x.alignment = Alignment(vertical="center", wrap_text=True, horizontal="right" if num else "center" if short[j - 1] else "left", indent=0 if num or short[j - 1] else 1)
                if num and abs(v) >= 1000:
                    x.number_format = "#,##0.##" if isinstance(v, float) else "#,##0"
                if isinstance(v, str) and len(v) <= 6 and (k := next((k for k in ("bad", "mid", "good") if re.fullmatch(STATE[k], v, re.I)), None)):
                    x.fill = PatternFill("solid", fgColor=FILL[k])
                elif i % 2:
                    x.fill = PatternFill("solid", fgColor="FAFAFA")
            ws.row_dimensions[i].height = max(20, 16 * max(-(-deck_like.width(str(v), 1) * 1.9 // max(1, wide[j] - 2)) for j, v in enumerate(r)) + 6)
        for j, w in enumerate(wide, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
        ws.row_dimensions[4].height, ws.freeze_panes = 26, "B5"
        ws.auto_filter.ref = f"A4:{get_column_letter(len(cols))}{4 + len(rows)}"
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        made.append({"name": ws.title, "rows": len(rows)})
    if not made:
        raise deck_like.DeckLikeError("资料里没有能排成表格的内容" if lang == "zh" else "nothing in the papers can be set as rows")
    b = io.BytesIO()
    wb.save(b)
    return {"xlsx": b.getvalue(), "report": {"ok": True, "sheets": made, "facts": len(facts), "lines": len(lines), "dropped": pr.off[:20], "asks": [str(a)[:200] for a in got.get("asks") or []][:5]}}
