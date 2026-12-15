"""One confirmed plan (intent.apply) and the user's tables -> the same answer as Excel, PPT and Word.

    compute(plan, sets)        the numbers every output shares: latest period by the main breakdown (actual,
                               target, gap, rate), the trend by period, the mix; each figure carries its
                               provenance (table, column, filter, how it was added up)
    to_xlsx(plan, sets, path)  a workbook a manager can trust: raw data as Excel tables, every summary cell an
                               Excel formula (SUMIFS over the data sheets, so the numbers are proven in the file
                               itself), native charts (clustered bars, lines, stacked mix), conditional colours,
                               a 口径与来源 sheet. Python's own figures are kept next to the formulas' results
                               for the check (verify_xlsx).
    fill_template(tpl, ...)    the user's own workbook as the template: their sheets, styles and charts stay;
                               our tables go under the matching header rows, chart ranges grow to the new rows,
                               and plain edit orders ("标题改成...", "单位改成...", "加一列执行率") are applied
    deck_spec / doc_spec       the same figures as an engine deck (or KB-template deck through kb_deck) and a
                               Word report; every number is a cell of compute()

No figure is typed: every number in every output is a sum of rows or a ratio of two such sums.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

RED, GREEN, INK, GREY = "C8102E", "2E7D32", "1F1F1F", "8C8C8C"


# ------------------------------------------------------------------ numbers
def _rows(sets: list[dict], name: str) -> list[dict]:
    return next((ds["rows"] for ds in sets if ds["name"] == name), [])


def _sum(rows, col, **flt) -> float:
    def ok(r, k, v):
        x = str(r.get(k))
        if isinstance(v, str) and v.endswith("*"):
            return x.startswith(v[:-1])
        if isinstance(v, (int, float)) or str(v).replace(".", "").isdigit():
            try:
                return float(x) == float(v)
            except ValueError:
                return False
        return x == str(v)
    return round(sum(float(r.get(col) or 0) for r in rows if all(ok(r, k, v) for k, v in flt.items())), 4)


def _filtered(rows: list[dict], filters: list[dict], table: str) -> list[dict]:
    for f in filters or []:
        if f.get("table") != table:
            continue
        vals = set(f["values"])
        rows = [r for r in rows if (str(r.get(f["key"])) in vals) == (f["op"] == "in")]
    return rows


def tkey(plan: dict, key: str) -> str:
    """The target table's name for a column of the main table (需求系统部 -> 系统部), from the join pairs."""
    j = plan.get("join") or {}
    for a, b in j.get("pairs") or []:
        if key in (a, b):
            return b if a == key else a
    return key


def compute(plan: dict, sets: list[dict]) -> dict:
    pr, tg, fc, by, tm = (plan.get(k) for k in ("primary", "target", "forecast", "by", "time"))
    if not pr:
        raise ValueError("the plan has no measure to add up")
    A = _filtered(_rows(sets, pr["table"]), plan.get("filters"), pr["table"])
    T = _rows(sets, tg["table"]) if tg else []
    F = _rows(sets, fc["table"]) if fc else []
    periods = sorted({str(r[tm["key"]]) for r in A}) if tm else []
    last = periods[-1] if periods else None
    cats = sorted({str(r[by["key"]]) for r in A if r.get(by["key"]) not in (None, "")}) if by else []
    grain = plan.get("target_grain")
    tb = tkey(plan, by["key"]) if by else None
    if grain and last:                 # target given per year: the whole year (settled + forecast) against it
        year = str(last)[:4]
        aflt, tflt_t = {tm["key"]: year + "*"}, {grain: int(year)}
        last = f"{year}年"
    else:
        aflt = {tm["key"]: last} if tm else {}
        tflt_t = {tkey(plan, tm["key"]): last} if tm else {}
    tflt = aflt
    states = {str(r.get("状态")) for r in A} if A and "状态" in A[0] else set()
    split = states and states <= {"实际", "预测"}
    alab = ("全年需求" if split else "全年") if grain else "实际"
    out = {"alab": alab, "split": bool(split), "unit": pr.get("unit") or (tg or {}).get("unit") or "", "period": last, "periods": periods, "by": by and by["label"],
           "measure": pr["label"], "target": tg and tg["label"], "forecast": fc and fc["label"], "prov": []}
    # by category, latest period
    rows = []
    for c in cats:
        a = _sum(A, pr["key"], **{by["key"]: c, **aflt})
        t = _sum(T, tg["key"], **{tb: c, **tflt_t}) if tg and tb in (T[0] if T else {}) else None
        r = {"cat": c, "actual": a}
        if t is not None:
            r.update(target=t, gap=round(a - t, 4), rate=round(a / t, 4) if t else None)
        rows.append(r)
    rows.sort(key=lambda r: -(r.get("gap") if r.get("gap") is not None else r["actual"]))
    out["by_cat"] = rows
    tot = {"actual": round(sum(r["actual"] for r in rows), 4)}
    if tg:
        tot["target"] = round(sum(r.get("target") or 0 for r in rows), 4) if by else _sum(T, tg["key"], **tflt_t)
        tot["gap"] = round(tot["actual"] - tot["target"], 4)
        tot["rate"] = round(tot["actual"] / tot["target"], 4) if tot["target"] else None
    if fc:
        tot["forecast"] = _sum(F, fc["key"], **tflt)
    out["total"] = tot
    # trend
    trend = []
    for p in periods:
        if split:      # settled months and forecast months are different things: two series, never one line
            r = {"period": p, "actual": _sum(A, pr["key"], **{tm["key"]: p, "状态": "实际"}),
                 "plan": _sum(A, pr["key"], **{tm["key"]: p, "状态": "预测"})}
        else:
            r = {"period": p, "actual": _sum(A, pr["key"], **{tm["key"]: p})}
        if tg and not grain:
            r["target"] = _sum(T, tg["key"], **{tkey(plan, tm["key"]): p})
        if fc:
            r["forecast"] = _sum(F, fc["key"], **{tm["key"]: p})
        trend.append(r)
    out["trend"] = trend
    # mix
    mixv = next((v for v in plan.get("views") or [] if v["view"] == "mix"), None)
    if mixv and tm:
        parts = sorted({str(r[mixv["by"]]) for r in A})
        out["mix"] = {"by": mixv["by"], "parts": parts,
                      "rows": [{"period": p, **{x: _sum(A, pr["key"], **{tm["key"]: p, mixv["by"]: x}) for x in parts}} for p in periods]}
    out["prov"] = [
        f"实际 = {pr['table']}.{pr['key']} 求和" + (f", {tm['key']} = 每一期" if tm else ""),
        *( [f"额度 = {tg['table']}.{tg['key']} 求和, 同一期同一{by['label'] if by else ''}"] if tg else []),
        *( [f"预测 = {fc['table']}.{fc['key']} 求和"] if fc else []),
        *([f"{alab} = 已结算的实际 + 需求表里的预测 (状态列区分)"] if split and grain else []),
        f"超额 = {alab} - 额度; 执行率 = {alab} / 额度 (比值来自两个求和, 不是各行比值的平均)",
        f"行数: {pr['table']} {len(A)} 行" + (f", {tg['table']} {len(T)} 行" if tg else ""),
    ]
    return out


def _n(v, d=1):
    return "" if v is None else (f"{v:,.{d}f}" if isinstance(v, (int, float)) else str(v))


def _pct(v, d=1):
    return "" if v is None else f"{v * 100:.{d}f}%"


# ------------------------------------------------------------------ Excel
def to_xlsx(plan: dict, sets: list[dict], path: Path, title: str = "") -> dict:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.table import Table, TableStyleInfo

    c = compute(plan, sets)
    pr, tg, fc, by, tm = (plan.get(k) for k in ("primary", "target", "forecast", "by", "time"))
    wb = Workbook()
    ov = wb.active
    ov.title = "总览"
    head = Font(bold=True, color="FFFFFF")
    hfill = PatternFill("solid", fgColor=RED)
    thin = Side(style="thin", color="D9D9D9")
    box = Border(top=thin, bottom=thin, left=thin, right=thin)
    # data sheets, each an Excel table
    ref_of = {}
    for ds in sets:
        if not ds.get("rows"):
            continue
        ws = wb.create_sheet(f"数据_{ds['name']}"[:31])
        cols = list(ds["rows"][0].keys())
        ws.append(cols)
        for r in ds["rows"]:
            ws.append([r.get(k) for k in cols])
        n = len(ds["rows"]) + 1
        t = Table(displayName=re.sub(r"\W", "_", f"T_{ds['name']}")[:250], ref=f"A1:{L(len(cols))}{n}")
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(t)
        for i, k in enumerate(cols, 1):
            ws.column_dimensions[L(i)].width = max(10, min(24, len(k) * 2 + 4))
        ws.freeze_panes = "A2"
        ref_of[ds["name"]] = {k: f"'{ws.title}'!${L(i)}$2:${L(i)}${n}" for i, k in enumerate(cols, 1)}

    grain = plan.get("target_grain")
    flt = [f for f in plan.get("filters") or [] if f.get("table") == pr["table"]]

    def sumifs(table, col, conds):
        """conds: [(column, cell or literal)]. The plan's filters on the main table ride along: one value is a
        plain criterion, several an array constant summed (SUM(SUMIFS(..., {"a","b"}))), an exclusion "<>v"."""
        r = ref_of[table]
        conds = list(conds)
        arr = None
        if table == pr["table"]:
            for f in flt:
                if f["op"] == "in" and len(f["values"]) == 1:
                    conds.append((f["key"], '"' + f["values"][0] + '"'))
                elif f["op"] == "in":
                    arr = (f["key"], "{" + ",".join('"' + v + '"' for v in f["values"]) + "}")
                else:
                    conds += [(f["key"], '"<>' + v + '"') for v in f["values"]]
        if arr:
            conds.append(arr)
        parts = [r[col]] + [x for k, v in conds for x in (r[k], v)]
        body = f"SUMIFS({','.join(parts)})" if conds else f"SUM({r[col]})"
        return f"SUM({body})" if arr else body

    sm = wb.create_sheet("汇总")
    unit = c["unit"]
    # block 1: latest period by category
    row = 1
    sm.cell(row, 1, f"{c['period'] or ''} 按{c['by'] or '类别'}: {c['measure']}" + (f" 对比 {c['target']}" if tg else "")).font = Font(bold=True, size=12)
    hdr = [c["by"] or "类别", f"{c['alab']}{('(' + unit + ')') if unit else ''}"] + ([f"{c['target']}", "超额", "执行率"] if tg else [])
    row = 3
    if tm:
        sm.cell(2, 1, "期间")
        sm.cell(2, 2, int(str(c["period"])[:4]) if grain else c["period"])
    for j, h in enumerate(hdr, 1):
        x = sm.cell(row, j, h)
        x.font, x.fill, x.alignment, x.border = head, hfill, Alignment(horizontal="center"), box
    first = row + 1
    for r in c["by_cat"]:
        row += 1
        sm.cell(row, 1, r["cat"]).border = box
        conds = [(by["key"], f"$A{row}")] + ([(tm["key"], '$B$2&"*"' if grain else "$B$2")] if tm else [])
        sm.cell(row, 2, "=" + sumifs(pr["table"], pr["key"], conds))
        if tg:
            tconds = [(tkey(plan, by["key"]), f"$A{row}")] + ([(grain, "$B$2")] if grain else [(tkey(plan, tm["key"]), "$B$2")] if tm else [])
            sm.cell(row, 3, "=" + sumifs(tg["table"], tg["key"], tconds))
            sm.cell(row, 4, f"=B{row}-C{row}")
            sm.cell(row, 5, f"=IF(C{row}=0,\"\",B{row}/C{row})")
    last_cat = row
    row += 1
    sm.cell(row, 1, "合计").font = Font(bold=True)
    sm.cell(row, 2, f"=SUM(B{first}:B{last_cat})").font = Font(bold=True)
    if tg:
        sm.cell(row, 3, f"=SUM(C{first}:C{last_cat})").font = Font(bold=True)
        sm.cell(row, 4, f"=B{row}-C{row}").font = Font(bold=True)
        sm.cell(row, 5, f"=IF(C{row}=0,\"\",B{row}/C{row})").font = Font(bold=True)
    total_row = row
    for rr in range(first, total_row + 1):
        for cc in range(2, 5):
            sm.cell(rr, cc).number_format = "#,##0.0"
            sm.cell(rr, cc).border = box
        sm.cell(rr, 5).number_format = "0.0%"
        sm.cell(rr, 5).border = box
    if tg:
        sm.conditional_formatting.add(f"D{first}:D{last_cat}", CellIsRule(operator="greaterThan", formula=["0"], font=Font(color=RED, bold=True)))
        sm.conditional_formatting.add(f"E{first}:E{last_cat}", CellIsRule(operator="greaterThan", formula=["1"], fill=PatternFill("solid", fgColor="FDE2E4")))
    # block 2: trend
    row = total_row + 3
    sm.cell(row, 1, f"按{tm['label'] if tm else '期间'}的趋势").font = Font(bold=True, size=12)
    row += 1
    split = c["split"]
    th = [tm["label"] if tm else "期间", "实际(已结算)" if split else "实际"] + (["预测(需求表)"] if split else []) \
        + (["额度"] if tg and not grain else []) + (["预测"] if fc else [])
    th = [h for h in th if h]
    for j, h in enumerate(th, 1):
        x = sm.cell(row, j, h)
        x.font, x.fill, x.border = head, hfill, box
    t_first = row + 1
    for p in c["periods"]:
        row += 1
        sm.cell(row, 1, p)
        if split:
            sm.cell(row, 2, "=" + sumifs(pr["table"], pr["key"], [(tm["key"], f"$A{row}"), ("状态", '"实际"')]))
            sm.cell(row, 3, "=" + sumifs(pr["table"], pr["key"], [(tm["key"], f"$A{row}"), ("状态", '"预测"')]))
            j = 4
        else:
            sm.cell(row, 2, "=" + sumifs(pr["table"], pr["key"], [(tm["key"], f"$A{row}")]))
            j = 3
        if tg and not grain:
            sm.cell(row, j, "=" + sumifs(tg["table"], tg["key"], [(tkey(plan, tm["key"]), f"$A{row}")]))
            j += 1
        if fc:
            sm.cell(row, j, "=" + sumifs(fc["table"], fc["key"], [(tm["key"], f"$A{row}")]))
        for cc in range(2, len(th) + 1):
            sm.cell(row, cc).number_format = "#,##0.0"
    t_last = row
    # block 3: mix
    mix = c.get("mix")
    m_first = m_last = None
    if mix:
        row += 3
        sm.cell(row, 1, f"按{mix['by']}的结构").font = Font(bold=True, size=12)
        row += 1
        for j, h in enumerate([tm["label"]] + mix["parts"], 1):
            x = sm.cell(row, j, h)
            x.font, x.fill, x.border = head, hfill, box
        m_hdr = row
        m_first = row + 1
        for p in c["periods"]:
            row += 1
            sm.cell(row, 1, p)
            for j, part in enumerate(mix["parts"], 2):
                sm.cell(row, j, "=" + sumifs(pr["table"], pr["key"], [(tm["key"], f"$A{row}"), (mix["by"], f"{L(j)}${m_hdr}")]))
                sm.cell(row, j).number_format = "#,##0.0"
        m_last = row
    for j in range(1, 8):
        sm.column_dimensions[L(j)].width = 14
    # overview: title, KPI tiles (formulas pointing at 汇总), charts
    ov["A1"] = title or plan.get("goal") or "数据看板"
    ov["A1"].font = Font(bold=True, size=18)
    ov["A2"] = f"数据期间 {c['periods'][0]} 至 {c['periods'][-1]}" if c["periods"] else ""
    ov["A2"].font = Font(color=GREY)
    tiles = [(c["alab"], f"=汇总!B{total_row}", "#,##0.0")]
    if tg:
        tiles += [(c["target"], f"=汇总!C{total_row}", "#,##0.0"), ("超额", f"=汇总!D{total_row}", "+#,##0.0;-#,##0.0"),
                  ("执行率", f"=汇总!E{total_row}", "0.0%")]
    for i, (lab, f, fmt) in enumerate(tiles):
        col = 1 + i * 3
        ov.cell(4, col, f"{c['period'] or ''} {lab}").font = Font(color=GREY)
        x = ov.cell(5, col, f)
        x.font, x.number_format = Font(bold=True, size=22, color=RED if lab in ("超额",) else INK), fmt
        ov.merge_cells(start_row=5, start_column=col, end_row=5, end_column=col + 1)
    for j in range(1, 13):
        ov.column_dimensions[L(j)].width = 11
    charts = []
    bar = BarChart()
    bar.type, bar.grouping = "col", "clustered"
    bar.title = f"{c['period'] or ''} 按{c['by'] or '类别'}: {c['alab']}" + (f" 对比 {c['target']}" if tg else "")
    bar.add_data(Reference(sm, min_col=2, max_col=3 if tg else 2, min_row=3, max_row=last_cat), titles_from_data=True)
    bar.set_categories(Reference(sm, min_col=1, min_row=first, max_row=last_cat))
    bar.y_axis.title = None
    bar.height, bar.width = 9, 24          # one chart per band, full width: side by side they overlapped in Excel
    ov.add_chart(bar, "A8")
    charts.append("bar")
    if c["periods"]:
        if split:      # settled and forecast months do not overlap: stacked columns, no line falling to zero
            line = BarChart()
            line.type, line.grouping, line.overlap = "col", "stacked", 100
            line.title = "每月: 已结算实际 + 需求表预测"
        else:
            line = LineChart()
            line.title = "趋势"
        line.add_data(Reference(sm, min_col=2, max_col=len(th), min_row=t_first - 1, max_row=t_last), titles_from_data=True)
        line.set_categories(Reference(sm, min_col=1, min_row=t_first, max_row=t_last))
        line.height, line.width = 9, 24
        ov.add_chart(line, "A27")
        charts.append("stacked-trend" if split else "line")
    if mix:
        st = BarChart()
        st.type, st.grouping, st.overlap = "col", "stacked", 100
        st.title = f"按{mix['by']}的结构"
        st.add_data(Reference(sm, min_col=2, max_col=1 + len(mix["parts"]), min_row=m_first - 1, max_row=m_last), titles_from_data=True)
        st.set_categories(Reference(sm, min_col=1, min_row=m_first, max_row=m_last))
        st.height, st.width = 9, 24
        ov.add_chart(st, "A46")
        charts.append("stacked")
    for ch in ov._charts:
        _paint(ch)
    for ws in (ov, sm):
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    src = wb.create_sheet("口径与来源")
    src["A1"] = "口径与来源"
    src["A1"].font = Font(bold=True, size=14)
    for i, line_ in enumerate(c["prov"] + ["汇总表每一格都是公式 (SUMIFS 指向数据表), 改数据后按 F9 重算, 数字会跟着变。"], 3):
        src.cell(i, 1, line_)
    src.column_dimensions["A"].width = 100
    for name, pos in (("汇总", 1), ("口径与来源", 2)):     # the answer first, the raw data after it
        wb.move_sheet(name, offset=pos - wb.sheetnames.index(name))
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return {"path": str(path), "charts": charts, "expected": _expected(c), "total_row": total_row,
            "rows": {"by_cat": [first, last_cat], "trend": [t_first, t_last]}}


PALETTE = [RED, "7F7F7F", "1F4E79", "E08A00", "4F7F3F", "A5A5A5"]


def _paint(ch):
    """House colours: the actual series red, the target grey, the rest from the palette; forecast dashed.
    Axes are switched on explicitly (openpyxl 3.1 writes delete=1, and Excel then hides the category names
    and the value scale), and one series never gets a colour per point (Excel would list every month in
    the legend)."""
    from openpyxl.chart.data_source import AxDataSource, StrRef
    for ax in (getattr(ch, "x_axis", None), getattr(ch, "y_axis", None)):
        if ax is not None:
            ax.delete = False
    if getattr(ch, "x_axis", None) is not None:
        ch.x_axis.axPos = "b"
    ch.varyColors = False
    for s0 in ch.series:      # category names are text (系统部, 2026-01): a number reference shows 1, 2, 3 instead
        if s0.cat is not None and s0.cat.numRef is not None:
            s0.cat = AxDataSource(strRef=StrRef(f=s0.cat.numRef.f))
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties
    for i, s in enumerate(ch.series):
        col = PALETTE[i % len(PALETTE)]
        if s.graphicalProperties is None:
            s.graphicalProperties = GraphicalProperties()
        if ch.tagname == "lineChart":
            s.graphicalProperties.line = LineProperties(solidFill=col, w=28575, prstDash="dash" if i == 2 else "solid")
            s.smooth = False
        else:
            s.graphicalProperties.solidFill = col
            s.graphicalProperties.line = LineProperties(solidFill=col)
    ch.legend.position = "t"          # on top: at the bottom it sat on the category names
    ch.legend.overlay = False         # and never drawn over the title
    if ch.title is not None:
        ch.title.overlay = False


def _expected(c: dict) -> dict:
    out = {"total_actual": c["total"]["actual"]}
    for k in ("target", "gap"):
        if k in c["total"]:
            out[f"total_{k}"] = c["total"][k]
    return out


def verify_xlsx(path: Path, expected: dict, total_row: int, work: Path | None = None) -> dict:
    """Recalculate the workbook in LibreOffice and compare the formulas' totals with python's. A mismatch
    is a fail, never a warning: the file must agree with the rows."""
    import shutil
    import subprocess
    import tempfile
    from openpyxl import load_workbook
    work = work or Path(tempfile.mkdtemp())
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return {"ok": None, "why": "no LibreOffice to recalculate: not verified"}
    subprocess.run([exe, "--headless", "--convert-to", "xlsx", "--outdir", str(work), str(path)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    f = work / Path(path).name
    if not f.exists():
        return {"ok": None, "why": "recalculation failed: not verified"}
    ws = load_workbook(f, data_only=True)["汇总"]
    got = {"total_actual": ws.cell(total_row, 2).value}
    if "total_target" in expected:
        got["total_target"] = ws.cell(total_row, 3).value
        got["total_gap"] = ws.cell(total_row, 4).value
    bad = {k: (expected[k], got.get(k)) for k in expected
           if got.get(k) is None or abs(float(got[k]) - float(expected[k])) > 0.05}
    return {"ok": not bad, "got": got, "expected": expected, "mismatch": bad}


# ------------------------------------------------------------------ the user's own workbook as the template
EDIT_OPS = {
    "title": re.compile(r"标题(?:改成|改为|换成|设为)[「“\"]?(?P<v>[^」”\"，。]+)"),
    "unit": re.compile(r"单位(?:改成|改为|换成)[「“\"]?(?P<v>[^」”\"，。]+)"),
    "add_rate": re.compile(r"加(?:一)?列.*(?:执行率|完成率|达成率)"),
    "sheet": re.compile(r"(?:工作表|sheet)(?:名)?(?:改成|改为)[「“\"]?(?P<v>[^」”\"，。]+)", re.I),
}


def parse_edits(text: str, ask=None) -> list[dict]:
    """Edit orders from one sentence. Rules first; a model may add ops only from the same list."""
    ops = []
    for op, rx in EDIT_OPS.items():
        m = rx.search(text or "")
        if m:
            ops.append({"op": op, **({"value": m.group("v").strip()} if "v" in rx.groupindex else {})})
    if ask and not ops and (text or "").strip():
        try:
            raw = ask("把这句话变成修改指令。只能用这些op: title(value), unit(value), add_rate, sheet(value)。"
                      "只输出JSON数组, 例如 [{\"op\":\"title\",\"value\":\"...\"}]。句子: " + text)
            m = re.search(r"\[.*\]", raw or "", re.S)
            for o in json.loads(m.group(0)) if m else []:
                if isinstance(o, dict) and o.get("op") in EDIT_OPS:
                    ops.append({"op": o["op"], **({"value": str(o["value"])[:60]} if o.get("value") else {})})
        except Exception:
            pass
    return ops


def _norm(s) -> str:
    return re.sub(r"[\s_()（）:：/]", "", str(s or "")).lower()


def fill_template(template: Path, plan: dict, sets: list[dict], dest: Path, edits: str = "", ask=None) -> dict:
    """Pour compute()'s by-category table and trend into the user's workbook. A header row is a row whose
    cells name our columns (类别/系统部, 实际/人月, 额度, 超额, 执行率, 月份 ...). Styles of the first data row
    are copied down; charts whose data sits under that header grow to the new rows. Nothing else changes."""
    from copy import copy as ccopy
    from openpyxl import load_workbook
    c = compute(plan, sets)
    wb = load_workbook(template)
    names = {     # specific words first: 额度(人月) is a target even though it says 人月
        "cat": {_norm(c["by"] or ""), "类别", "部门", "系统部", "名称", "category"},
        "period": {"月份", "期间", "月", "month", "period"},
        "target": {"额度", "目标", "预算", _norm(c["target"] or "额度"), "target", "quota"},
        "forecast": {"预测", "forecast"},
        "gap": {"超额", "差额", "差异", "gap", "variance"},
        "rate": {"执行率", "完成率", "达成率", "rate"},
        "actual": {"实际", _norm(c["measure"]), "结算", "actual", "实际人月"},
    }
    def field(v):
        n = _norm(v)
        for f, keys in names.items():
            if n and any(n == k or (len(k) > 1 and k in n) for k in keys if k):
                return f
        return None
    report = {"tables": [], "edits": [], "charts_grown": 0}
    for ws in wb.worksheets:
        for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 60)):
            fields = {cell.column: field(cell.value) for cell in row if cell.value is not None}
            fields = {k: v for k, v in fields.items() if v}
            vals = set(fields.values())
            if len(fields) < 2 or not ({"cat", "period"} & vals) or not ({"actual", "target", "rate", "gap"} & vals):
                continue
            hr = row[0].row
            data = ([{"cat": r["cat"], **{k: r.get(k) for k in ("actual", "target", "gap", "rate")}} for r in c["by_cat"]]
                    if "cat" in vals else [{"period": r["period"], **{k: r.get(k) for k in ("actual", "target", "forecast")}} for r in c["trend"]])
            style_row = hr + 1
            for i, rec in enumerate(data):
                r_i = hr + 1 + i
                for col, f in fields.items():
                    cell = ws.cell(r_i, col)
                    v = rec.get(f)
                    if f == "rate" and v is not None:
                        cell.number_format = "0.0%"
                    cell.value = v
                    src = ws.cell(style_row, col)
                    if r_i != style_row and src.has_style:
                        cell.font, cell.fill, cell.border, cell.alignment = ccopy(src.font), ccopy(src.fill), ccopy(src.border), ccopy(src.alignment)
                        if f != "rate":
                            cell.number_format = src.number_format
            end = hr + len(data)
            report["tables"].append({"sheet": ws.title, "header_row": hr, "rows": len(data), "fields": sorted(vals)})
            for ch in getattr(ws, "_charts", []):
                report["charts_grown"] += _grow_chart(ch, ws.title, hr, end)
            break
    ops = parse_edits(edits, ask)
    for o in ops:
        if o["op"] == "title":
            ws = wb.worksheets[0]
            ws["A1"].value = o["value"]
        elif o["op"] == "sheet":
            wb.worksheets[0].title = o["value"][:31]
        elif o["op"] == "unit":
            for ws in wb.worksheets:
                for row in ws.iter_rows(max_row=min(ws.max_row, 60)):
                    for cell in row:
                        if isinstance(cell.value, str) and re.search(r"[(（]\s*(人月|万元|元|个|人)\s*[)）]", cell.value):
                            cell.value = re.sub(r"([(（])\s*(人月|万元|元|个|人)\s*([)）])", rf"\g<1>{o['value']}\g<3>", cell.value)
        elif o["op"] == "add_rate":
            for t in report["tables"]:
                if "rate" in t["fields"] or "target" not in t["fields"]:
                    continue
                ws = wb[t["sheet"]]
                hr = t["header_row"]
                cols = {field(ws.cell(hr, j).value): j for j in range(1, ws.max_column + 1)}
                nc = ws.max_column + 1
                ws.cell(hr, nc, "执行率")
                ws.cell(hr, nc)._style = ccopy(ws.cell(hr, nc - 1)._style)
                from openpyxl.utils import get_column_letter as L
                for r_i in range(hr + 1, hr + 1 + t["rows"]):
                    ws.cell(r_i, nc, f"=IF({L(cols['target'])}{r_i}=0,\"\",{L(cols['actual'])}{r_i}/{L(cols['target'])}{r_i})").number_format = "0.0%"
        report["edits"].append(o)
    dest.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dest)
    report["path"] = str(dest)
    report["unmatched"] = not report["tables"]
    return report


def _grow_chart(ch, sheet: str, hr: int, end: int) -> int:
    """Charts that read rows under the header row now read to `end`. Returns 1 when changed."""
    changed = 0
    for s in getattr(ch, "series", []):
        for ref in (getattr(getattr(s, "val", None), "numRef", None), getattr(getattr(s, "cat", None), "strRef", None),
                    getattr(getattr(s, "cat", None), "numRef", None)):
            if ref is None or not getattr(ref, "f", None):
                continue
            m = re.match(r"^(.*)!\$?([A-Z]+)\$?(\d+):\$?([A-Z]+)\$?(\d+)$", ref.f)
            if m and int(m.group(3)) in (hr, hr + 1):
                ref.f = f"{m.group(1)}!${m.group(2)}${m.group(3)}:${m.group(4)}${end}"
                changed = 1
    return changed


# ------------------------------------------------------------------ the same dashboard as a deck and a doc
def deck_spec(plan: dict, sets: list[dict], title: str = "") -> dict:
    c = compute(plan, sets)
    u = c["unit"]
    tot = c["total"]
    t = title or plan.get("goal") or "数据分析"
    slides = [{"layout": "cover", "title": t, "subtitle": f"数据期间 {c['periods'][0]} 至 {c['periods'][-1]}" if c["periods"] else "",
               "kicker": "数据分析"}]
    k = [{"label": f"{c['period'] or ''}{c['alab']}", "value": _n(tot["actual"]), "unit": u}]
    if "target" in tot:
        k += [{"label": c["target"], "value": _n(tot["target"]), "unit": u},
              {"label": "超额", "value": _n(tot["gap"]), "unit": u},
              {"label": "执行率", "value": _n(tot["rate"] * 100 if tot.get("rate") else None), "unit": "%"}]
    over = [r for r in c["by_cat"] if (r.get("gap") or 0) > 0]
    head = (f"{c['period']}{c['alab']}{_n(tot['actual'])}{u}" + (f", 超{c['target']}{_n(tot['gap'])}{u}" if "gap" in tot else "")
            + (f", {len(over)}个{c['by']}超额" if over else ""))
    blocks = [{"type": "kpis", "style": "card", "items": k}]
    if c["by_cat"]:      # the page also says who drives it: four tiles alone left the page empty
        top = c["by_cat"][:5]
        cols = [{"key": "cat", "label": c["by"] or "类别"}, {"key": "actual", "label": c["alab"], "format": "num", "decimals": 1}]
        if "target" in tot:
            cols += [{"key": "target", "label": c["target"], "format": "num", "decimals": 1},
                     {"key": "gap", "label": "超额", "format": "delta", "decimals": 1, "unit": "", "higher_is_better": False}]
        blocks.append({"type": "table", "style": "lines", "title": f"超额最多的{len(top)}个{c['by'] or '类别'}" if "target" in tot
                       else f"最多的{len(top)}个{c['by'] or '类别'}", "columns": cols, "rows": top})
    slides.append({"layout": "auto", "title": head, "blocks": blocks, "source": "；".join(c["prov"][:3])})
    if c["trend"]:
        ser = [{"name": "实际(已结算)" if c["split"] else "实际", "values": [(r["actual"] or None) if c["split"] else r["actual"] for r in c["trend"]]}]
        if c["split"]:      # empty segments are left out, or PowerPoint labels them 0.0
            ser.append({"name": "预测(需求表)", "values": [r["plan"] or None for r in c["trend"]]})
        if "target" in c["trend"][0]:
            ser.append({"name": c["target"], "values": [r["target"] for r in c["trend"]]})
        if "forecast" in c["trend"][0]:
            ser.append({"name": c["forecast"], "values": [r["forecast"] for r in c["trend"]]})
        settled = [r for r in c["trend"] if r["actual"]] or c["trend"]
        a0, a1 = settled[0]["actual"], settled[-1]["actual"]
        slides.append({"layout": "auto", "title": f"已结算实际从{settled[0]['period']}的{_n(a0)}到{settled[-1]['period']}的{_n(a1)}{u}",
                       "blocks": [{"type": "chart", "chart": "stacked" if c["split"] else "line",
                                   "categories": [r["period"] for r in c["trend"]], "series": ser,
                                   "decimals": 1, "unit": u, "highlight": len(c["trend"]) - 1}]})
    if c["by_cat"]:
        cols = [{"key": "cat", "label": c["by"] or "类别"}, {"key": "actual", "label": c["alab"], "format": "num", "decimals": 1}]
        if "target" in tot:
            cols += [{"key": "target", "label": c["target"], "format": "num", "decimals": 1},
                     {"key": "gap", "label": "超额", "format": "delta", "decimals": 1, "unit": "", "higher_is_better": False},
                     {"key": "rate_pct", "label": "执行率", "format": "pct", "decimals": 1}]
        rows = [dict(r, rate_pct=round(r["rate"] * 100, 1) if r.get("rate") else None) for r in c["by_cat"]]
        top = c["by_cat"][0]
        slides.append({"layout": "auto", "title": f"{top['cat']}" + (f"超额{_n(top.get('gap'))}{u}最多" if top.get("gap") is not None else f"{_n(top['actual'])}{u}最多"),
                       "blocks": [{"type": "chart", "chart": "column", "categories": [r["cat"] for r in c["by_cat"]],
                                   "values": [r.get("gap", r["actual"]) for r in c["by_cat"]], "decimals": 1, "unit": u, "highlight": 0},
                                  {"type": "table", "style": "lines", "columns": cols, "rows": rows}]})
    if c.get("mix"):
        m = c["mix"]
        slides.append({"layout": "auto", "title": f"按{m['by']}的结构", "blocks": [{"type": "chart", "chart": "stacked",
                       "categories": [r["period"] for r in m["rows"]],
                       "series": [{"name": p, "values": [r[p] for r in m["rows"]]} for p in m["parts"]], "decimals": 1, "unit": u}]})
    return {"kind": "deck", "meta": {"title": t, "lang": "zh", "source": "用户上传的数据"}, "style": {"pack": "hw-report", "density": "dense"},
            "slides": slides}


def doc_spec(plan: dict, sets: list[dict], title: str = "") -> dict:
    c = compute(plan, sets)
    d = deck_spec(plan, sets, title)
    body = [{"type": "heading", "level": 1, "text": "结论"}]
    body.append({"type": "paragraph", "text": d["slides"][1]["title"] + "。"})
    body.append({"type": "kpis", "items": d["slides"][1]["blocks"][0]["items"]})
    for sl in d["slides"][2:]:
        body.append({"type": "heading", "level": 1, "text": sl["title"]})
        for b in sl["blocks"]:
            if b["type"] == "chart":
                body.append({**b, "caption": sl["title"], "ratio": 0.45})
            elif b["type"] == "table":
                body.append({**b, "caption": sl["title"]})
    body.append({"type": "heading", "level": 1, "text": "口径与来源"})
    body.append({"type": "bullets", "items": c["prov"]})
    return {"kind": "doc", "meta": {"lang": "zh", "title": d["meta"]["title"], "source": "用户上传的数据"},
            "style": {"pack": "report-blue"}, "body": body}
