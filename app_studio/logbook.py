"""Record workbooks in the user's own look (日报, 周报, trackers): learn the template, add records, prove the file.

    learn(wb)                     per sheet: header row, columns, first data row, allowed values (data validation),
                                  value colours (from the cells and from conditional formats), band colours, the
                                  styles of the template's own rows, section rows (merged across), month tabs
                                  ("11月日报" is family 日报, month 11) and the table of contents sheet
    fill(src, records, dest)      each record goes to the tab its date (or _month / _sheet) belongs to; a missing
                                  month tab is cloned from the latest sibling (styles, column widths, conditional
                                  formats, data validation), its month label fixed and its old rows cleared; the
                                  table of contents gets a row per new tab; month tabs are put in month order.
                                  A record already in the tab is not written twice. Rows that are not records
                                  (scribbled notes, 1900 dates, another month's rows) are reported; with tidy they
                                  move to a 待整理 sheet, never deleted.
    check(path, records, rules)   the gates: every record present, allowed values only, dates in the tab's month,
                                  links land on a row that exists, no banned glyphs or words, no clipped rows,
                                  month label matches the tab, conditional formats cover the rows, formulas
                                  recalculated without errors (LibreOffice; when it is missing the report says
                                  so), and every 待确认 / 待补 listed for the human. fails > 0 is not shippable.
    notes_to_records(text, ...)   messy notes ("15/12 created 工勘表, 3d model") -> records in the tab's columns.
                                  The studio model writes them, check() sends repair lines back (up to `rounds`);
                                  without a model the floor splits dated lines into records marked 待确认.

The engine itself calls no model (law 3): notes_to_records takes the caller's ask(prompt, system) -> text.
Company content goes only to the intranet provider: the CLI asks intake.reach.check() first and splits by rules when it says no.

Not the same as studio/sheet_like.py (tab Same): that one makes a NEW workbook in a sample's format and drops the
sample's content; this one keeps the user's workbook and every row in it, and adds rows.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import openpyxl
from openpyxl.formatting.formatting import ConditionalFormattingList
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink

MONTH_TAB = re.compile(r"^\s*(\d{1,2})\s*月\s*(\S.*?)\s*$")
MONTH_LABEL = re.compile(r"^(\d{4})年(\d{1,2})月$")
TOC_NAMES = ("目录", "toc", "index", "contents")
TIDY = "待整理"
UNVERIFIED = ("待确认", "待补", "未核实", "TBC")
GLYPHS = {"—": "em dash", "“": "curly quote", "”": "curly quote"}
CF_EQ = re.compile(r'^\$?([A-Z]{1,3})\$?\d+\s*=\s*"(.+)"$')


def _norm(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def _rgb(fill) -> str | None:
    if fill is None or fill.fill_type != "solid":
        return None
    c = fill.fgColor
    v = c.rgb if c is not None and c.type == "rgb" else None
    return v[-6:].upper() if isinstance(v, str) else None


def _date(v):
    if isinstance(v, dt.datetime):
        return v.date() if v.year >= 2000 else None
    if isinstance(v, dt.date):
        return v if v.year >= 2000 else None
    if isinstance(v, str):
        for f in ("%Y-%m-%d", "%Y/%m/%d"):
            try:
                return dt.datetime.strptime(v.strip()[:10], f).date()
            except ValueError:
                pass
    return None


def _near_year(year: int, month: int, to: int) -> int:
    """The year of month `to` when a tab of `year`-`month` stands next to it: 12 -> 1 is the next year."""
    return year + (1 if to - month <= -6 else -1 if to - month >= 6 else 0)


def _units(text: str) -> float:
    return sum(1.75 if ord(ch) > 0x2E80 else 1.0 for ch in text)


def need_height(texts: list[tuple[str, float]], size: float = 10) -> float:
    """Row height (points) the wrapped texts need: (text, column width) pairs."""
    lines = 1
    for text, width in texts:
        n = 0
        for p in str(text or "").split("\n"):
            n += max(1, math.ceil(_units(p) * size / 10 / max(width * 0.95, 1)))
        lines = max(lines, n)
    return round(lines * size * 1.45 + 8, 1)


# ------------------------------------------------------------------ learn
def _header_row(ws) -> int | None:
    best, row = 0, None
    for r in range(1, min(ws.max_row, 12) + 1):
        n = sum(1 for c in ws[r] if isinstance(c.value, str) and c.value.strip() and c.font.b and _rgb(c.fill))
        if n >= 3 and n > best:
            best, row = n, r
    return row


def _section_rows(ws, hr: int, cols: dict) -> list[int]:
    span = max(cols.values()) - min(cols.values()) + 1 if cols else 0
    return sorted(m.min_row for m in ws.merged_cells.ranges
                  if m.min_row > hr and m.min_row == m.max_row and (m.max_col - m.min_col + 1) >= max(3, span // 2))


def learn_sheet(ws) -> dict | None:
    hr = _header_row(ws)
    if hr is None:
        return None
    cols = {}
    for c in ws[hr]:
        if isinstance(c.value, str) and c.value.strip() and not c.hyperlink:
            cols[c.value.strip()] = c.column
    if len(cols) < 3:
        return None
    date_col = next((ci for h, ci in cols.items() if "日期" in h or "date" in h.lower()), None)
    sections = _section_rows(ws, hr, cols)
    allowed = {}
    for dv in ws.data_validations.dataValidation:
        if dv.type == "list" and dv.formula1 and dv.formula1.startswith('"'):
            words = [w.strip() for w in dv.formula1.strip('"').split(",") if w.strip()]
            for rng in str(dv.sqref).split():
                col = openpyxl.utils.cell.coordinate_from_string(rng.split(":")[0])[0]
                allowed[openpyxl.utils.column_index_from_string(col)] = words
    value_fill: dict[int, dict] = {}
    for cf in ws.conditional_formatting:
        for rule in cf.rules:
            for f in rule.formula or []:
                m = CF_EQ.match(f.strip())
                if m and rule.dxf is not None and rule.dxf.fill is not None:
                    colr = rule.dxf.fill.fgColor.rgb if rule.dxf.fill.fgColor is not None else None
                    colr = colr or (rule.dxf.fill.bgColor.rgb if rule.dxf.fill.bgColor is not None else None)
                    if isinstance(colr, str):
                        ci = openpyxl.utils.column_index_from_string(m.group(1))
                        value_fill.setdefault(ci, {})[m.group(2)] = colr[-6:].upper()
    rows = [r for r in range(hr + 1, ws.max_row + 1)
            if r not in sections and any(ws.cell(r, ci).value not in (None, "") for ci in cols.values())]
    seen: dict[int, dict] = {}
    for r in rows:
        for ci in cols.values():
            v, f = ws.cell(r, ci).value, _rgb(ws.cell(r, ci).fill)
            if isinstance(v, str) and f and len(v) <= 8:
                seen.setdefault(ci, {}).setdefault(v, f)
    for ci, m in seen.items():     # a column is value-coloured when different words carry different fills
        if len(set(m.values())) >= 2 and (ci in allowed or ci in value_fill or len(m) <= 8):
            value_fill.setdefault(ci, {})
            for k, f in m.items():
                value_fill[ci].setdefault(k, f)
    good = [r for r in rows if (date_col is None or _date(ws.cell(r, date_col).value))]
    protos, band = {}, {}
    for r in good[:6]:
        protos.setdefault(r % 2, {ci: copy.copy(ws.cell(r, ci)._style) for ci in cols.values()})
        for ci in cols.values():
            if ci not in value_fill:
                band.setdefault(ci, {}).setdefault(r % 2, _rgb(ws.cell(r, ci).fill))
    if len(protos) == 1:
        protos[1 - next(iter(protos))] = next(iter(protos.values()))
    heights = [ws.row_dimensions[r].height for r in good if ws.row_dimensions[r].height]
    sec = None
    if sections:
        s0 = sections[0]
        sec = {"style": copy.copy(ws.cell(s0, min(cols.values()))._style),
               "fills": list(dict.fromkeys(f for f in (_rgb(ws.cell(s, min(cols.values())).fill) for s in sections) if f)),
               "height": ws.row_dimensions[s0].height or 24}
    m = MONTH_TAB.match(ws.title)
    label = next(((c.coordinate, c.value) for c in ws[1] if isinstance(c.value, str) and MONTH_LABEL.match(c.value.strip())), None)
    month = int(m.group(1)) if m else None
    years = [d.year for d in (_date(ws.cell(r, date_col).value) for r in good) if d.month == month] if date_col else []
    year = max(set(years), key=years.count) if years else int(MONTH_LABEL.match(label[1].strip()).group(1)) if label else None
    return {"sheet": ws.title, "year": year, "header_row": hr, "columns": cols, "date_col": date_col, "allowed": allowed,
            "value_fill": value_fill, "band": band, "protos": protos, "section": sec, "sections": sections,
            "rows": rows, "good": good, "min_height": min(heights) if heights else 24,
            "month": month, "family": m.group(2).strip() if m else None, "label": label}


def learn(wb) -> dict:
    sheets = {}
    for ws in wb.worksheets:
        p = learn_sheet(ws)
        if p:
            sheets[ws.title] = p
    toc = next((ws.title for ws in wb.worksheets if _norm(ws.title) in TOC_NAMES), None)
    return {"sheets": sheets, "toc": toc}


def describe(profile: dict) -> dict:
    """The profile without live style objects (for JSON, the prompt and the CLI)."""
    out = {"toc": profile["toc"], "sheets": {}}
    for n, p in profile["sheets"].items():
        cols = {h: get_column_letter(ci) for h, ci in p["columns"].items()}
        inv = {ci: h for h, ci in p["columns"].items()}
        out["sheets"][n] = {"family": p["family"], "month": p["month"], "header_row": p["header_row"], "columns": cols,
                            "date_column": inv.get(p["date_col"]), "records": len(p["good"]),
                            "allowed": {inv[ci]: w for ci, w in p["allowed"].items() if ci in inv},
                            "value_colours": {inv[ci]: m for ci, m in p["value_fill"].items() if ci in inv},
                            "sections": len(p["sections"])}
    return out


# ------------------------------------------------------------------ fill
def _col(p: dict, key: str) -> int | None:
    k = _norm(key)
    return next((ci for h, ci in p["columns"].items() if _norm(h) == k), None)


def _target(profile: dict, rec: dict, family: str | None) -> str:
    if rec.get("_sheet"):
        return str(rec["_sheet"]).strip()
    month = rec.get("_month")
    if month is None:
        for k, v in rec.items():
            if not k.startswith("_") and ("日期" in k or "date" in k.lower()):
                d = _date(v)
                month = d.month if d else None
    fam = rec.get("_family") or family
    if not fam:     # the family whose tabs have every column this record uses
        keys = {_norm(k) for k in rec if not k.startswith("_")}
        fams = {p["family"] for p in profile["sheets"].values()
                if p["family"] and keys <= {_norm(h) for h in p["columns"]}}
        fam = fams.pop() if len(fams) == 1 else None
    if month is None or not fam:
        raise ValueError(f"record has no tab: give _sheet, or a date / _month and a family ({rec})")
    return f"{int(month)}月{fam}"


def _key(p: dict, ws, r: int, keycols: list[int]):
    out = []
    for ci in keycols:
        v = ws.cell(r, ci).value
        d = _date(v) if ci == p["date_col"] else None
        out.append(str(d) if d else _norm(v))
    return tuple(out)


def _rec_key(p: dict, rec: dict, keycols: list[int]):
    inv = {ci: h for h, ci in p["columns"].items()}
    vals = {_norm(k): v for k, v in rec.items() if not k.startswith("_")}
    out = []
    for ci in keycols:
        v = vals.get(_norm(inv[ci]))
        d = _date(v) if ci == p["date_col"] else None
        out.append(str(d) if d else _norm(v))
    return tuple(out)


def _keycols(p: dict) -> list[int]:
    """What makes a record the same record: the first three columns (date or week, task or type, item)."""
    order = sorted(p["columns"].values())
    return order[:3]


def _clone_tab(wb, profile: dict, name: str, family: str, month: int, log: list, year: int | None = None) -> dict:
    sibs = [p for p in profile["sheets"].values() if p["family"] == family and wb[p["sheet"]].title == p["sheet"]]
    if not sibs:
        raise ValueError(f"no {family} tab to copy for {name}")
    src = max(sibs, key=lambda p: (p["year"] or 0, p["month"] or 0, len(p["good"])))
    if year is None and src["year"] and src["month"]:
        year = _near_year(src["year"], src["month"], month)
    sws = wb[src["sheet"]]
    ws = wb.copy_worksheet(sws)
    ws.title = name
    last = max(i for i, w in enumerate(wb.worksheets) if MONTH_TAB.match(w.title) and w is not ws)
    wb.move_sheet(ws, offset=last + 1 - wb.worksheets.index(ws))     # beside the other month tabs, not at the end
    hr = src["header_row"]
    for m in list(ws.merged_cells.ranges):
        if m.min_row > hr:
            ws.unmerge_cells(str(m))
    blank = openpyxl.Workbook().active["A1"]._style
    for r in range(hr + 1, ws.max_row + 1):
        for c in range(1, ws.max_column + 1):
            cell = ws.cell(r, c)
            cell.value = None
            cell.hyperlink = None
            cell._style = copy.copy(blank)
        ws.row_dimensions[r].height = None
    if not len(ws.conditional_formatting):
        for cf in sws.conditional_formatting:
            for rule in cf.rules:
                ws.conditional_formatting.add(str(cf.sqref), rule)
    if not ws.data_validations.dataValidation:
        for dv in sws.data_validations.dataValidation:
            ws.add_data_validation(copy.copy(dv))
    ws.freeze_panes = sws.freeze_panes
    if sws.sheet_properties.tabColor is not None:
        ws.sheet_properties.tabColor = copy.copy(sws.sheet_properties.tabColor)
    p = dict(src)
    p.update(sheet=name, month=month, year=year, rows=[], good=[], sections=[])
    if src["label"]:
        coord, text = src["label"]
        ws[coord] = f"{year or MONTH_LABEL.match(text.strip()).group(1)}年{month}月"
        p["label"] = (coord, ws[coord].value)
    profile["sheets"][name] = p
    log.append(f"new tab {name} (copied from {src['sheet']})")
    return p


def _fix_label(ws, p: dict, log: list):
    if p["label"] and p["month"]:
        coord, text = p["label"]
        m = MONTH_LABEL.match(str(text).strip())
        if m and int(m.group(2)) != p["month"]:
            if not p["good"]:     # an empty tab: its year follows from the old label
                p["year"] = _near_year(int(m.group(1)), int(m.group(2)), p["month"])
            ws[coord] = f"{p['year'] or m.group(1)}年{p['month']}月"
            p["label"] = (coord, ws[coord].value)
            log.append(f"{ws.title}!{coord}: month label {text} -> {ws[coord].value}")


def _strays(ws, p: dict) -> list[int]:
    out = []
    for r in p["rows"]:
        if p["date_col"] is None:
            continue
        d = _date(ws.cell(r, p["date_col"]).value)
        if d is None or (p["month"] and d.month != p["month"]):
            out.append(r)
    return out


def _move_to_tidy(wb, ws, rows: list[int], p: dict, log: list):
    if not rows:
        return
    t = wb[TIDY] if TIDY in wb.sheetnames else wb.create_sheet(TIDY)
    if t.cell(1, 1).value is None:
        for j, h in enumerate(["来自", "行"] + list(p["columns"].keys()), 1):
            t.cell(1, j, h)
    for r in rows:
        vals = [ws.cell(r, ci).value for ci in p["columns"].values()]
        t.append([ws.title, r] + vals)
        for ci in range(1, ws.max_column + 1):
            ws.cell(r, ci).value = None
            ws.cell(r, ci).hyperlink = None
    log.append(f"{ws.title}: moved {len(rows)} stray rows to {TIDY}")
    p["rows"] = [r for r in p["rows"] if r not in rows]
    p["good"] = [r for r in p["good"] if r not in rows]


def _width(ws, ci: int) -> float:
    d = ws.column_dimensions.get(get_column_letter(ci))
    return (d.width if d is not None and d.width else 8.43)


def _write(ws, p: dict, r: int, rec: dict, section_ix: list):
    inv = {_norm(h): ci for h, ci in p["columns"].items()}
    vals = {}
    for k, v in rec.items():
        if k.startswith("_"):
            continue
        ci = inv.get(_norm(k))
        if ci is None:
            raise ValueError(f"{ws.title}: no column called {k!r} (columns: {list(p['columns'])})")
        if ci == p["date_col"] and isinstance(v, str) and _date(v):
            d = _date(v)
            v = dt.datetime(d.year, d.month, d.day)
        vals[ci] = v
    for ci in p["columns"].values():
        cell = ws.cell(r, ci)
        cell._style = copy.copy(p["protos"][r % 2][ci])
        cell.value = vals.get(ci)
        cell.hyperlink = None
        vf = p["value_fill"].get(ci, {})
        if isinstance(cell.value, str) and cell.value in vf:
            cell.fill = PatternFill("solid", fgColor=vf[cell.value])
        elif ci in p["band"] and p["band"][ci].get(r % 2):
            cell.fill = PatternFill("solid", fgColor=p["band"][ci][r % 2])
    texts = [(str(vals.get(ci) or ""), _width(ws, ci)) for ci in p["columns"].values() if not isinstance(vals.get(ci), (dt.date, int, float))]
    ws.row_dimensions[r].height = max(p["min_height"] or 24, need_height(texts))


def _write_section(ws, p: dict, r: int, title: str, k: int):
    cols = sorted(p["columns"].values())
    sec = p["section"]
    ws.merge_cells(start_row=r, start_column=cols[0], end_row=r, end_column=cols[-1])
    colr = sec["fills"][k % len(sec["fills"])] if sec["fills"] else None
    for ci in cols:
        c = ws.cell(r, ci)
        c._style = copy.copy(sec["style"])
        if colr:
            c.fill = PatternFill("solid", fgColor=colr)
    ws.cell(r, cols[0]).value = title
    ws.row_dimensions[r].height = sec["height"]


def _last_row(ws, p: dict) -> int:
    rows = [r for r in list(p["rows"]) + list(p["sections"])
            if any(ws.cell(r, ci).value not in (None, "") for ci in p["columns"].values())]
    return max(rows) if rows else p["header_row"]


def _order_month_tabs(wb, profile: dict):
    """Year, then month, then family: January 2027 stands after December 2026."""
    known = {n: p["year"] for n, p in profile["sheets"].items() if p["month"] and p["year"]}
    by_month = {profile["sheets"][n]["month"]: y for n, y in known.items()}
    usual = max(known.values(), key=list(known.values()).count) if known else 0

    def year(ws):
        return known.get(ws.title) or by_month.get(int(MONTH_TAB.match(ws.title).group(1))) or usual
    tabs = [(i, ws) for i, ws in enumerate(wb.worksheets) if MONTH_TAB.match(ws.title)]
    if not tabs:
        return
    fam_order = []
    for _i, ws in tabs:
        f = MONTH_TAB.match(ws.title).group(2)
        if f not in fam_order:
            fam_order.append(f)
    slots = [i for i, _ws in tabs]
    ranked = sorted((ws for _i, ws in tabs), key=lambda ws: (year(ws), int(MONTH_TAB.match(ws.title).group(1)),
                                                              fam_order.index(MONTH_TAB.match(ws.title).group(2))))
    sheets = list(wb._sheets)
    for slot, ws in zip(slots, ranked):
        sheets[slot] = ws
    wb._sheets = sheets


def _toc_rows(wb, toc: str) -> list[tuple[int, str]]:
    ws = wb[toc]
    out = []
    for row in ws.iter_rows():
        for c in row:
            if c.hyperlink is not None and c.hyperlink.location:
                tgt = c.hyperlink.location.split("!")[0].strip("'")
                if tgt in wb.sheetnames:
                    out.append((c.row, tgt))
                break
    return out


def _toc_add(wb, profile: dict, log: list):
    toc = profile["toc"]
    if not toc:
        return
    ws = wb[toc]
    linked = _toc_rows(wb, toc)
    have = {t for _r, t in linked}
    month_rows = [(r, t) for r, t in linked if MONTH_TAB.match(t)]
    if not month_rows:
        return
    for name in [w.title for w in wb.worksheets if MONTH_TAB.match(w.title) and w.title not in have]:
        fam, mon = MONTH_TAB.match(name).group(2), int(MONTH_TAB.match(name).group(1))
        same = [(r, t) for r, t in month_rows if MONTH_TAB.match(t).group(2) == fam] or month_rows
        pr, pt = same[-1]
        omon = int(MONTH_TAB.match(pt).group(1))
        at = max(r for r, _t in month_rows) + 1
        if any(ws.cell(at, c).value not in (None, "") for c in range(1, ws.max_column + 1)):
            ws.move_range(f"A{at}:{get_column_letter(ws.max_column)}{ws.max_row}", rows=1, translate=True)
            for row in ws.iter_rows(min_row=at + 1):     # a moved cell keeps its link, but the link keeps its old ref
                for c in row:
                    if c.hyperlink is not None:
                        c.hyperlink.ref = c.coordinate
        for c in range(1, ws.max_column + 1):
            s, d = ws.cell(pr, c), ws.cell(at, c)
            d._style = copy.copy(s._style)
            v = s.value
            if isinstance(v, str):
                v = v.replace(pt, name)
                y = (profile["sheets"].get(name) or {}).get("year")
                if y:
                    v = re.sub(rf"\d{{4}}(\s*年\s*){omon}(\s*)月", rf"{y}\g<1>{omon}\g<2>月", v)
                v = re.sub(rf"(?<!\d){omon}(\s*)月", rf"{mon}\g<1>月", v)
                if v.startswith("="):
                    v = re.sub(rf"([A-Z]{{1,3}}){pr}(?!\d)", rf"\g<1>{at}", v)
            d.value = v
            if s.hyperlink is not None and s.hyperlink.location:
                d.hyperlink = Hyperlink(ref=d.coordinate, location=f"'{name}'!A1")
        ws.row_dimensions[at].height = ws.row_dimensions[pr].height
        month_rows.append((at, name))
        month_rows.sort()
        log.append(f"{toc}: row {at} links {name}")


def _resolve_links(wb, profile: dict, pending: list, log: list, issues: list):
    for sheet, r, link in pending:
        ws = wb[sheet]
        p = profile["sheets"][sheet]
        ci = _col(p, link["col"])
        d = _date(link.get("date"))
        tab = link.get("sheet") or (f"{d.month}月{link['family']}" if d and link.get("family") else None)
        row = None
        if tab in wb.sheetnames and tab in profile["sheets"]:
            tp = profile["sheets"][tab]
            for rr in range(tp["header_row"] + 1, wb[tab].max_row + 1):
                if _date(wb[tab].cell(rr, tp["date_col"]).value) == d:
                    row = rr
                    break
        cell = ws.cell(r, ci)
        if row is None:
            issues.append({"level": "fail", "rule": "link", "where": f"{sheet}!{cell.coordinate}",
                           "fix": f"no row dated {link.get('date')} in {tab}; drop the link or add that day first"})
            continue
        cell.value = link.get("text") or f"{link.get('family', '')} {d:%m-%d}".strip()
        cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'{tab}'!{get_column_letter(tp['date_col'])}{row}")


def _borrow(profile: dict):
    """A month tab with no record rows yet takes its row styles and colours from the fullest sibling of its family."""
    for p in profile["sheets"].values():
        if p["family"] and not p["protos"]:
            sib = max((q for q in profile["sheets"].values() if q["family"] == p["family"] and q["protos"]),
                      key=lambda q: len(q["good"]), default=None)
            if sib:
                for k in ("protos", "band", "min_height"):
                    p[k] = sib[k]
                for k in ("value_fill", "allowed"):
                    p[k] = p[k] or sib[k]
                p["section"] = p["section"] or sib["section"]


def _rec_year(rec: dict) -> int | None:
    d = next((_date(v) for k, v in rec.items() if not k.startswith("_") and ("日期" in k or "date" in k.lower())), None)
    return d.year if d else None


PARTS = {"chart": r"xl/charts/chart\d+\.xml$", "picture": r"xl/media/", "macro": r"xl/vbaProject\.bin$", "pivot table": r"xl/pivotTables/[^/]+\.xml$",
         "slicer": r"xl/slicers/[^/]+\.xml$", "threaded comment": r"xl/threadedComments/[^/]+\.xml$"}


def lost(src: Path, dest: Path) -> list[str]:
    """What the source workbook had and the written one does not: openpyxl drops drawn shapes, macros and slicers."""
    def count(path):
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            n = {k: sum(1 for x in names if re.match(rx, x)) for k, rx in PARTS.items()}
            n["drawn shape"] = sum(len(re.findall(rb"<xdr:(?:sp|cxnSp|grpSp)[ >]", z.read(x))) for x in names if re.match(r"xl/drawings/drawing\d+\.xml$", x))
        return n
    a, b = count(src), count(dest)
    return [f"{a[k] - b[k]} {k}(s)" for k in a if b[k] < a[k]]


def fill(src: Path, records: list[dict], dest: Path, *, family: str | None = None, tidy: bool = False) -> dict:
    if Path(src).resolve() == Path(dest).resolve():
        raise ValueError("write to a new file (-o): the user's workbook is never overwritten")
    wb = openpyxl.load_workbook(src)
    log: list[str] = []
    for ws in wb.worksheets:      # "12月日报 " with a trailing space is the 12月日报 tab
        if ws.title != ws.title.strip() and ws.title.strip() not in wb.sheetnames:
            log.append(f"renamed {ws.title!r} -> {ws.title.strip()!r}")
            ws.title = ws.title.strip()
    profile = learn(wb)
    _borrow(profile)
    issues: list[dict] = []
    for name, p in list(profile["sheets"].items()):
        if p["month"]:
            _fix_label(wb[name], p, log)
            rows = _strays(wb[name], p)
            if rows and tidy:
                _move_to_tidy(wb, wb[name], rows, p, log)
    by_tab: dict[str, list] = {}
    for rec in records:
        by_tab.setdefault(_target(profile, rec, family), []).append(rec)
    added, skipped, pending, written = 0, 0, [], []
    for tab, recs in by_tab.items():
        if tab not in wb.sheetnames:
            m = MONTH_TAB.match(tab)
            if not m:
                raise ValueError(f"no tab {tab}")
            years = [y for y in map(_rec_year, recs) if y]
            _clone_tab(wb, profile, tab, m.group(2).strip(), int(m.group(1)), log, max(set(years), key=years.count) if years else None)
        ws, p = wb[tab], profile["sheets"][tab]
        other = [rec for rec in recs if p["month"] and p["year"] and _rec_year(rec) not in (None, p["year"])]
        if other:     # 1月日报 of last year is not this year's January
            issues.append({"level": "fail", "rule": "wrong-year", "where": tab, "fix": f"{len(other)} record(s) of {_rec_year(other[0])} do not belong "
                           f"in {tab} ({p['year']}): start a new workbook for the year, or rename the old tab"})
            recs = [rec for rec in recs if rec not in other]
        kc = _keycols(p)
        have = {_key(p, ws, r, kc) for r in p["rows"]}
        r = _last_row(ws, p) + 1
        sec_k, last_sec = len(p["sections"]), None
        for rec in recs:
            if _rec_key(p, rec, kc) in have:
                skipped += 1
                continue
            if rec.get("_section") and rec["_section"] != last_sec and p["section"]:
                if r > p["header_row"] + 1 and any(ws.cell(r - 1, ci).value not in (None, "") for ci in p["columns"].values()):
                    r += 1
                _write_section(ws, p, r, rec["_section"], sec_k)
                p["sections"].append(r)
                sec_k += 1
                last_sec = rec["_section"]
                r += 1
            _write(ws, p, r, rec, [])
            p["rows"].append(r)
            written.append(f"{tab}!{r}")
            if rec.get("_link"):
                pending.append((tab, r, rec["_link"]))
            have.add(_rec_key(p, rec, kc))
            added += 1
            r += 1
        if ws.auto_filter.ref:
            ws.auto_filter.ref = f"{get_column_letter(min(p['columns'].values()))}{p['header_row']}:{get_column_letter(max(p['columns'].values()))}{max(r - 1, p['header_row'])}"
    _resolve_links(wb, profile, pending, log, issues)
    _order_month_tabs(wb, profile)
    _toc_add(wb, profile, log)
    wb.save(dest)
    gone = lost(src, dest)
    if gone:
        issues.append({"level": "fail", "rule": "lost", "where": Path(dest).name, "fix": "the copy lost " + ", ".join(gone) + " of the original: "
                       "copy the new rows into the original in Excel"})
    return {"added": added, "already_there": skipped, "written": written, "log": log, "issues": issues}


# ------------------------------------------------------------------ check
def recalc(path: Path) -> dict:
    """Formula errors after a LibreOffice recalculation, or {'ran': False} when LibreOffice is not installed."""
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        return {"ran": False}
    with tempfile.TemporaryDirectory() as td:
        try:
            subprocess.run([office, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", td, str(path)],
                           capture_output=True, timeout=180, check=True)
        except (subprocess.SubprocessError, OSError) as e:
            return {"ran": False, "why": str(e)[:200]}
        out = Path(td) / Path(path).name
        if not out.exists():
            return {"ran": False, "why": "LibreOffice wrote no file"}
        wb = openpyxl.load_workbook(out, data_only=True)
        bad = ("#REF!", "#VALUE!", "#NAME?", "#DIV/0!", "#N/A", "#NUM!", "#NULL!")
        errs = [f"{ws.title}!{c.coordinate}={c.value}" for ws in wb.worksheets for row in ws.iter_rows() for c in row
                if isinstance(c.value, str) and c.value.strip() in bad]
        return {"ran": True, "errors": errs}


def check(path: Path, records: list[dict] | None = None, *, banned: list[str] = (), family: str | None = None,
          run_office: bool = True, touched: list[str] | None = None) -> dict:
    """touched: the rows a fill just wrote ("tab!row"). Then layout findings on rows it did not write
    (clipped, stray) are listed as pre_existing instead of counting against this fill."""
    wb = openpyxl.load_workbook(path)
    profile = learn(wb)
    issues: list[dict] = []
    before: list[dict] = []
    mine = set(touched or [])

    def add(level, rule, where, fix, row_of=None):
        item = {"level": level, "rule": rule, "where": where, "fix": fix}
        if touched is not None and row_of is not None and row_of not in mine:
            before.append(item)
        else:
            issues.append(item)

    for ws in wb.worksheets:
        if ws.title != ws.title.strip():
            add("fail", "tab-name", ws.title, f"rename the tab {ws.title!r} to {ws.title.strip()!r}")
    for name, p in profile["sheets"].items():
        ws = wb[name]
        inv = {ci: h for h, ci in p["columns"].items()}
        if p["label"] and p["month"]:
            m = MONTH_LABEL.match(str(p["label"][1]).strip())
            if m and (int(m.group(2)) != p["month"] or p["year"] and int(m.group(1)) != p["year"]):
                add("fail", "month-label", f"{name}!{p['label'][0]}", f"label says {p['label'][1]} on the {name} tab")
        for r in p["rows"]:
            if p["date_col"]:
                v = ws.cell(r, p["date_col"]).value
                d = _date(v)
                if d is None:
                    add("warn", "stray", f"{name}!{get_column_letter(p['date_col'])}{r}",
                        f"not a record (date cell {v!r}): turn it into records or run with tidy", f"{name}!{r}")
                    continue
                if p["month"] and (d.month != p["month"] or p["year"] and d.year != p["year"]):
                    add("fail", "wrong-month", f"{name}!{get_column_letter(p['date_col'])}{r}",
                        f"{d} belongs in the {d.month}月 tab of {d.year}, not {name}" + (f" ({p['year']})" if p["year"] else ""))
            for ci, words in p["allowed"].items():
                v = ws.cell(r, ci).value
                if v not in (None, "") and str(v) not in words:
                    add("fail", "allowed", f"{name}!{get_column_letter(ci)}{r}",
                        f"{inv.get(ci, ci)} must be one of {'/'.join(words)}, not {v!r}")
            texts = []
            for ci in p["columns"].values():
                c = ws.cell(r, ci)
                v = c.value
                if isinstance(v, str) and not v.startswith("="):
                    for g, what in GLYPHS.items():
                        if g in v:
                            add("fail", "glyph", f"{name}!{c.coordinate}", f"remove the {what} ({g})")
                    for w in banned:
                        if w and w.lower() in v.lower():
                            add("fail", "banned", f"{name}!{c.coordinate}", f"{w!r} may not appear in this workbook")
                    if any(u in v for u in UNVERIFIED):
                        add("info", "unverified", f"{name}!{c.coordinate}", v[:80])
                    texts.append((v, _width(ws, ci)))
            h = ws.row_dimensions[r].height
            needed = need_height(texts)
            if h is not None and needed > h * 1.25 + 6:
                add("warn", "clipped", f"{name}!{r}", f"row {r} is {h}pt but its text needs about {needed}pt", f"{name}!{r}")
        # conditional formats must reach the last row
        last = max(p["rows"]) if p["rows"] else p["header_row"]
        for ci in p["value_fill"]:
            letter = get_column_letter(ci)
            ends = []
            for cf in ws.conditional_formatting:
                for rng in str(cf.sqref).split():
                    a, _, b = rng.partition(":")
                    if re.sub(r"\d", "", a.replace("$", "")) == letter:
                        ends.append(int(re.sub(r"\D", "", (b or a))))
            if ends and max(ends) < last:
                add("warn", "cf-range", f"{name}!{letter}", f"colour rules stop at row {max(ends)}, data runs to {last}")
    # links
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                hl = c.hyperlink
                if hl is None or not hl.location:
                    continue
                sh, _, ref = hl.location.partition("!")
                sh = sh.strip("'")
                if sh not in wb.sheetnames:
                    add("fail", "link", f"{ws.title}!{c.coordinate}", f"link to missing tab {sh}")
                elif ref:
                    rr = int(re.sub(r"\D", "", ref) or 1)
                    if rr > 1 and all(x.value in (None, "") for x in wb[sh][rr]):
                        add("fail", "link", f"{ws.title}!{c.coordinate}", f"link to empty row {hl.location}")
    # every month tab in the table of contents
    if profile["toc"]:
        have = {t for _r, t in _toc_rows(wb, profile["toc"])}
        for ws in wb.worksheets:
            if MONTH_TAB.match(ws.title) and ws.title not in have:
                add("warn", "toc", profile["toc"], f"{ws.title} has no row in {profile['toc']}")
    # every record present
    if records:
        for rec in records:
            try:
                tab = _target(profile, rec, family)
            except ValueError as e:
                add("fail", "record", "-", str(e))
                continue
            if tab not in profile["sheets"]:
                add("fail", "record", tab, f"tab {tab} missing")
                continue
            p = profile["sheets"][tab]
            kc = _keycols(p)
            if _rec_key(p, rec, kc) not in {_key(p, wb[tab], r, kc) for r in p["rows"]}:
                add("fail", "record", tab, f"record not found: {[rec.get(h) for h in list(p['columns'])[:2]]}")
    office = recalc(Path(path)) if run_office else {"ran": False, "why": "not asked"}
    if not office["ran"]:
        add("warn", "formulas", "-", "formulas not recalculated: " + office.get("why", "LibreOffice not installed"))
    for e in office.get("errors", []):
        add("fail", "formula", e, "fix the formula")
    fails = sum(1 for i in issues if i["level"] == "fail")
    warns = sum(1 for i in issues if i["level"] == "warn")
    return {"shippable": fails == 0, "fails": fails, "warns": warns, "score": max(0, 100 - 10 * fails - 2 * warns),
            "unverified": [i["where"] + " " + i["fix"] for i in issues if i["rule"] == "unverified"],
            "issues": [i for i in issues if i["level"] != "info"], "pre_existing": before}


def repair_lines(report: dict) -> list[str]:
    return [f"[{i['rule']}] {i['where']}: {i['fix']}" for i in report["issues"]]


# ------------------------------------------------------------------ notes -> records
RULES = """Write records for a work log in the user's own workbook.
- One record per piece of work. A day with three things is three records with the same date.
- Use exactly the column names given. Values in a column with allowed values must be one of them.
- Dates as YYYY-MM-DD. Never invent a date, a number, a name or a result: what the notes do not say is
  left out or written as 待确认.
- Plain, specific language in the language of the examples. No em dash, no curly quotes.
- Return JSON only: {"records": [ {column: value, ...}, ... ]}"""

STAGE_WORDS = [("学习", ("考试", "exam", "learn", "study", "学", "复习", "预习", "hcie", "课程", "培训")),
               ("分享", ("分享", "share", "teach", "教程", "小课堂", "sharing")),
               ("对标", ("consult", "请教", "对标", "沟通", "讨论", "meeting", "会")),
               ("应用", ("工勘", "部署", "build", "create", "建", "做", "实验", "模型", "model")),
               ("事务", ("请假", "报销", "flight", "出差", "bta"))]
DATE_HEAD = re.compile(r"^\s*(?:(\d{4})[-/.年])?(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?\s*[:：,，]?\s*(.*)$")


def floor_records(text: str, columns: list[str], allowed: dict, *, year: int, month_first: bool = False) -> list[dict]:
    """No model: each dated line (16/12 ..., 2026-12-16 ..., 12月16日 ...) splits on ；; and new lines into records,
    status 进行中 when that is allowed, stage guessed from keywords, marked 待确认 for the human."""
    find = lambda *names: next((c for c in columns if any(n in c for n in names)), None)
    c_date, c_task = find("日期", "date"), find("任务", "事项", "task")
    c_stage, c_status, c_note = find("阶段", "stage"), find("状态", "status"), find("备注", "note")
    out, cur = [], None
    for raw in text.splitlines():
        m = DATE_HEAD.match(raw)
        body = raw.strip()
        if m:
            y = int(m.group(1)) if m.group(1) else year
            a, b = int(m.group(2)), int(m.group(3))
            if "月" in raw[:8] or m.group(1):
                mon, day = a, b
            else:
                mon, day = (a, b) if month_first else (b, a)
            try:
                cur = dt.date(y, mon, day)
            except ValueError:
                cur = None
            body = m.group(4).strip()
        if not cur or not body:
            continue
        for part in re.split(r"[；;]|\s{2,}|(?<=[a-z）)])\s*,\s*(?=[a-z一-鿿])", body):
            part = part.strip(" ,，。")
            if len(part) < 2:
                continue
            rec = {c_date: cur.isoformat(), c_task: part}
            if c_stage:
                low = part.lower()
                stage = next((s for s, ws in STAGE_WORDS if any(w in low for w in ws)), None)
                if stage and (not allowed.get(c_stage) or stage in allowed[c_stage]):
                    rec[c_stage] = stage
            if c_status and (not allowed.get(c_status) or "进行中" in allowed[c_status]):
                rec[c_status] = "进行中"
            if c_note:
                rec[c_note] = "待确认（从笔记自动拆分）"
            out.append({k: v for k, v in rec.items() if k})
    return out


def notes_to_records(text: str, template: Path, sheet: str, ask=None, *, rounds: int = 2, year: int | None = None) -> dict:
    """Records for `sheet` from free notes. ask(prompt, system) -> text is the caller's model; None uses the floor.
    Each round's records are checked against the tab (columns, allowed values, dates, glyphs); problems go back."""
    wb = openpyxl.load_workbook(template)
    prof = learn(wb)
    name = sheet if sheet in prof["sheets"] else next((n for n in prof["sheets"] if n.strip() == sheet.strip()), None)
    if name is None:
        fam_tabs = [p for p in prof["sheets"].values() if MONTH_TAB.match(sheet) and p["family"] == MONTH_TAB.match(sheet).group(2)]
        if not fam_tabs:
            raise ValueError(f"no tab {sheet} and no sibling to learn from")
        p = max(fam_tabs, key=lambda q: q["month"] or 0)
    else:
        p = prof["sheets"][name]
    ws = wb[p["sheet"]]
    columns = list(p["columns"])
    allowed = {h: p["allowed"][ci] for h, ci in p["columns"].items() if ci in p["allowed"]}
    year = year or dt.date.today().year
    examples = []
    for r in p["good"][:3]:
        examples.append({h: (str(_date(ws.cell(r, ci).value)) if ci == p["date_col"] else ws.cell(r, ci).value)
                         for h, ci in p["columns"].items() if ws.cell(r, ci).value not in (None, "")})
    if ask is None:
        recs = floor_records(text, columns, allowed, year=year)
        return {"records": recs, "by": "floor", "rounds": 0, "problems": validate(recs, columns, allowed, sheet)}
    prompt = (f"Tab: {sheet}\nColumns: {json.dumps(columns, ensure_ascii=False)}\n"
              f"Allowed values: {json.dumps(allowed, ensure_ascii=False)}\n"
              f"Rows already in the workbook (copy their style of writing, not their facts):\n"
              f"{json.dumps(examples, ensure_ascii=False, default=str, indent=1)}\n\nNotes:\n{text}")
    problems, recs = [], []
    for k in range(rounds + 1):
        reply = ask(prompt + ("\n\nFix these and return all records again:\n" + "\n".join(problems) if problems else ""), RULES)
        try:
            from deck_engine.studio.jsonfix import json_from
            recs = json_from(reply).get("records") or []
        except Exception as e:      # an unreadable answer is a problem like any other
            recs, problems = [], [f"answer was not JSON with a records list ({str(e)[:80]})"]
            continue
        problems = validate(recs, columns, allowed, sheet)
        if not problems:
            return {"records": recs, "by": "model", "rounds": k, "problems": []}
    return {"records": recs, "by": "model", "rounds": rounds, "problems": problems}


def validate(recs: list[dict], columns: list[str], allowed: dict, sheet: str) -> list[str]:
    out = []
    norm = {_norm(c): c for c in columns}
    m = MONTH_TAB.match(sheet)
    for i, rec in enumerate(recs, 1):
        for k, v in rec.items():
            if k.startswith("_"):
                continue
            col = norm.get(_norm(k))
            if col is None:
                out.append(f"record {i}: unknown column {k!r}; use {columns}")
                continue
            if col in allowed and v not in (None, "") and str(v) not in allowed[col]:
                out.append(f"record {i}: {col} must be one of {'/'.join(allowed[col])}, not {v!r}")
            if isinstance(v, str):
                for g, what in GLYPHS.items():
                    if g in v:
                        out.append(f"record {i}: remove the {what} in {col}")
            if ("日期" in col or "date" in col.lower()):
                d = _date(v)
                if d is None:
                    out.append(f"record {i}: {col} {v!r} is not a YYYY-MM-DD date")
                elif m and d.month != int(m.group(1)):
                    out.append(f"record {i}: {d} is not in {sheet}")
    return out


# ------------------------------------------------------------------ CLI
def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m app_studio logbook", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("learn", help="what the workbook looks like (JSON)")
    a.add_argument("xlsx")
    a = sub.add_parser("fill", help="add records (JSON list) in the workbook's own look")
    a.add_argument("xlsx"); a.add_argument("records"); a.add_argument("-o", "--out", required=True)
    a.add_argument("--family"); a.add_argument("--tidy", action="store_true"); a.add_argument("--ban", default="")
    a = sub.add_parser("check", help="the gates; exit 1 when not shippable")
    a.add_argument("xlsx"); a.add_argument("--records"); a.add_argument("--family"); a.add_argument("--ban", default="")
    a = sub.add_parser("notes", help="notes (text file) -> records JSON for one tab")
    a.add_argument("xlsx"); a.add_argument("notes"); a.add_argument("--sheet", required=True)
    a.add_argument("-o", "--out", required=True); a.add_argument("--no-model", action="store_true")
    args = ap.parse_args(argv)
    ban = [w.strip() for w in getattr(args, "ban", "").split(",") if w.strip()]
    if args.cmd == "learn":
        print(json.dumps(describe(learn(openpyxl.load_workbook(args.xlsx))), ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "fill":
        recs = json.loads(Path(args.records).read_text(encoding="utf-8"))
        res = fill(Path(args.xlsx), recs, Path(args.out), family=args.family, tidy=args.tidy)
        rep = check(Path(args.out), recs, banned=ban, family=args.family, touched=res["written"])
        rep["pre_existing"] = len(rep["pre_existing"])
        print(json.dumps({"fill": res, "check": rep}, ensure_ascii=False, indent=1))
        return 0 if rep["shippable"] and not res["issues"] else 1
    if args.cmd == "check":
        recs = json.loads(Path(args.records).read_text(encoding="utf-8")) if args.records else None
        rep = check(Path(args.xlsx), recs, banned=ban, family=args.family)
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0 if rep["shippable"] else 1
    if args.cmd == "notes":
        ask = None
        if not args.no_model:     # a work log is company content: only a provider on the intranet list may read it
            from deck_engine.studio import harness
            from intake import reach
            ok, why = reach.check()
            if ok:
                ask = harness.asker("fast", role="studio", max_tokens=8000)
            else:
                print(f"no model: {why}. The notes are split by rules.", file=sys.stderr)
        res = notes_to_records(Path(args.notes).read_text(encoding="utf-8"), Path(args.xlsx), args.sheet, ask)
        Path(args.out).write_text(json.dumps(res["records"], ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({k: v for k, v in res.items() if k != "records"} | {"records": len(res["records"])}, ensure_ascii=False))
        return 0 if not res["problems"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
