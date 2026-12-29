"""Your data in, named datasets out: CSV, TSV, pasted cells (Excel, Sheets), Markdown tables, JSON, XLSX.

A dataset is {name, label, rows, columns, units}. Numbers are converted per column: a column whose
filled cells are numbers (with one shared unit such as %, $ or RM) becomes numeric and keeps the
unit; anything else stays text. Nothing is rounded, filled in or guessed.
"""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any

from .. import sources

MAX_ROWS = sources.MAX_ROWS
MAX_SETS = sources.MAX_SETS
MAX_COLS = 60
MAX_BYTES = 8 * 1024 * 1024
GRID_ROWS, GRID_COLS = 300, 40   # the raw sheet kept for form-like layouts (a payslip, a report page)

# A number with an optional unit on either side: "12.5%", "RM 1,200", "$3.4", "-7", "1 234,5" is not handled.
CUR = r"(?:RM|USD|SGD|MYR|EUR|GBP|CNY|RMB|S\$|US\$|\$|€|£|¥)"
NUMBER = re.compile(rf"^\s*(?P<pre>{CUR})?\s*(?P<num>[-+−]?\(?\d[\d,]*(?:\.\d+)?\)?|[-+−]?\.\d+)\s*(?P<post>%|％|{CUR}|pp|pts?|kg|x)?\s*$", re.I)
DOTNUM = re.compile(r"^\d+\.\d+$")
DATE = re.compile(r"^\d{4}[-/.]\d{1,2}([-/.]\d{1,2})?([ T]\d{1,2}:\d{2}(:\d{2})?)?$|^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}$")


class DataInputError(ValueError):
    pass


def slug(name: str, taken: set[str]) -> str:
    s = re.sub(r"[^A-Za-z0-9_]+", "_", Path(str(name)).stem.lower()).strip("_")[:40] or "data"
    if not s[0].isalpha():
        s = "t_" + s
    base, n = s, 2
    while s in taken:
        s = f"{base}_{n}"
        n += 1
    taken.add(s)
    return s


def _datey(v: Any) -> bool:
    """Text that reads as a date or a year.month (2026.01); a stored number, or 4402.75, does not."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return False
    s = str(v).strip()
    if not DATE.match(s):
        return False
    m = re.match(r"^(\d{4})[-/.](\d{1,2})(?:$|[-/.])", s)
    return not m or (1900 <= int(m.group(1)) <= 2100 and 1 <= int(m.group(2)) <= 12)


def _number(v: Any) -> tuple[float | int | None, str]:
    """('12.5%') -> (12.5, '%'); ('(1,200)') -> (-1200, ''); text -> (None, '')."""
    if isinstance(v, bool) or v is None:
        return None, ""
    if isinstance(v, (int, float)):
        return v, ""
    s = str(v).strip()
    # 2026-11 and 11/30/2026 are dates; 1511.5 is a number even though it reads like yyyy.m (the column decides, see finish)
    if not s or (DATE.match(s) and not DOTNUM.match(s)):
        return None, ""
    m = NUMBER.match(s)
    if not m:
        return None, ""
    raw = m.group("num").replace(",", "").replace("−", "-")
    neg = raw.startswith("(") and raw.endswith(")")
    raw = raw.strip("()")
    # a code with leading zeros (007, 0123) is an identifier, not a number
    if re.fullmatch(r"[-+]?0\d+", raw):
        return None, ""
    try:
        x = float(raw)
    except ValueError:
        return None, ""
    if neg:
        x = -x
    unit = (m.group("pre") or m.group("post") or "").replace("％", "%")
    if "." not in raw and abs(x) < 1e15:
        x = int(x)
    return x, unit


def _clean_header(h: Any, i: int, seen: set[str]) -> str:
    s = re.sub(r"\s+", " ", str(h if h is not None else "")).strip() or f"col_{i + 1}"
    base, n = s, 2
    while s in seen:
        s = f"{base} {n}"
        n += 1
    seen.add(s)
    return s


TOTAL_ROW = re.compile(r"^\s*(合计|总计|小计|共计|总和|(grand |sub)?total|sum)\b", re.I)


def _filled(r: list) -> list:
    return [c for c in r if c is not None and str(c).strip()]


def _header_at(grid: list[list]) -> int:
    """Where the header row is. Report sheets often open with a title line (one filled cell) and a
    blank line above the real header; the header is the first top row that fills most of the width
    with short labels and no numbers. A dense row before any such row means the table has no title
    lines: the first row is the header, as before."""
    width = max((len(_filled(r)) for r in grid[:12]), default=0)
    for i, r in enumerate(grid[:8]):
        cells = _filled(r)
        if len(cells) >= max(2, round(0.6 * width)) and all(isinstance(c, str) and len(c.strip()) <= 60 for c in cells):
            return i
        if len(cells) >= 2:
            return 0
    return 0


def _table(header: list, body: list[list], name: str, taken: set[str], label: str | None = None) -> dict:
    seen: set[str] = set()
    keys = [_clean_header(h, i, seen) for i, h in enumerate(header)]
    if len(keys) > MAX_COLS:
        raise DataInputError(f"{label or name}: {len(keys)} columns; the limit is {MAX_COLS}")
    rows = []
    for r in body:
        cells = _filled(r)
        if not cells:
            continue
        if isinstance(cells[0], str) and TOTAL_ROW.match(cells[0]) and len(cells) > 1:
            continue   # a total row would count every figure twice; the sum is still derivable from the rows
        cells = list(r) + [None] * (len(keys) - len(r))
        rows.append({k: (c.strip() if isinstance(c, str) else c) for k, c in zip(keys, cells)})
    return finish(name, rows, taken, label)


def _titled(grid: list[list], name: str, taken: set[str], label: str | None = None) -> dict:
    """The table under its real header; the title lines above it become the dataset's caption."""
    h = _header_at(grid)
    ds = _table(grid[h], grid[h + 1:], name, taken, label)
    title = " ".join(str(c).strip() for r in grid[:h] for c in _filled(r))
    if title:
        ds["caption"] = re.sub(r"\s+", " ", title)
    return ds


def finish(name: str, rows: list[dict], taken: set[str], label: str | None = None) -> dict:
    """Type the columns of a list of row objects and return a dataset."""
    if not rows:
        raise DataInputError(f"{label or name}: no rows under the header")
    if len(rows) > MAX_ROWS:
        raise DataInputError(f"{label or name}: {len(rows):,} rows; the studio reads at most {MAX_ROWS:,}")
    keys: list[str] = []
    for r in rows:
        keys.extend(k for k in r if k not in keys)
    # Original cell text, captured before numbers are typed (24.50 stays "24.50").
    # Catalogs print this; other formats keep reading typed rows.
    texts = []
    for r in rows:
        texts.append({k: ("" if r.get(k) in (None, "") else
                          (r[k] if isinstance(r[k], str) else str(r[k]))) for k in keys})
    units, columns = {}, []
    for k in keys:
        filled = [r.get(k) for r in rows if r.get(k) not in (None, "")]
        parsed = [_number(v) for v in filled]
        nums = [p for p in parsed if p[0] is not None]
        kinds = {u for _, u in nums}
        dates = all(_datey(v) for v in filled)   # 2026.01, 2026.02 ... is a month column; 4402.75 is not
        numeric = bool(filled) and len(nums) == len(filled) and len(kinds) <= 1 and not dates
        if numeric:
            unit = next(iter(kinds)) if kinds else ""
            for r in rows:
                v = r.get(k)
                r[k] = None if v in (None, "") else _number(v)[0]
            if unit:
                units[k] = unit
            vals = [r[k] for r in rows if r[k] is not None]
            columns.append({"key": k, "type": "number", "unit": unit, "filled": len(vals),
                            "min": min(vals), "max": max(vals), "sum": _round(sum(vals))})
        else:
            for r in rows:
                v = r.get(k)
                r[k] = "" if v is None else (v if isinstance(v, str) else str(v))
            distinct = list(dict.fromkeys(str(v) for v in filled))
            kind = "date" if filled and all(DATE.match(str(v)) for v in filled) else "text"
            columns.append({"key": k, "type": kind, "filled": len(filled), "distinct": len(distinct),
                            "examples": distinct[:4]})
    for r in rows:
        for k in keys:
            r.setdefault(k, None)
    return {"name": slug(name, taken), "label": label or str(name), "rows": rows, "columns": columns,
            "units": units, "texts": texts}


def _round(x):
    return int(x) if float(x).is_integer() else round(x, 6)


def _delimited(text: str, name: str, taken: set[str], label=None) -> dict:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise DataInputError(f"{label or name}: empty")
    if all(ln.lstrip().startswith("|") for ln in lines[:3]):  # Markdown table
        cells = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
        cells = [r for r in cells if not all(re.fullmatch(r":?-{2,}:?", c) for c in r if c)]
        return _table(cells[0], cells[1:], name, taken, label)
    sample = "\n".join(lines[:20])
    if "\t" in sample:
        delim = "\t"
    else:
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",;|").delimiter
        except csv.Error:
            delim = ","
    rows = [r for r in csv.reader(io.StringIO("\n".join(lines)), delimiter=delim) if _filled(r)]
    if max((len(r) for r in rows), default=0) < 2:
        raise DataInputError(f"{label or name}: one column only; send a header row and at least two columns")
    ds = _titled(rows, name, taken, label)
    ds.update(file=str(label or name), sheet="")
    if untidy(ds):
        ds["grid"] = _grid(rows)
    return ds


def _json(text: str, name: str, taken: set[str]) -> list[dict]:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        raise DataInputError(f"{name}: not valid JSON ({e.msg}, line {e.lineno})") from None
    if isinstance(obj, dict) and isinstance(obj.get("rows"), list):
        obj = obj["rows"]
    if isinstance(obj, list):
        if not all(isinstance(r, dict) for r in obj):
            raise DataInputError(f"{name}: a JSON list of objects, one per row")
        return [finish(name, [dict(r) for r in obj], taken)]
    if isinstance(obj, dict) and obj and all(isinstance(v, list) for v in obj.values()):
        return [finish(k, [dict(r) for r in v if isinstance(r, dict)], taken, k) for k, v in obj.items()]
    raise DataInputError(f"{name}: send a list of row objects, {{rows: [...]}}, or {{name: [rows]}}")


def _cell(c):
    if hasattr(c, "isoformat"):
        return c.isoformat()[:10]
    if isinstance(c, str):
        c = c.strip()
        return c or None
    return c


def _grid(rows: list[list]) -> list[list]:
    """The sheet as it is laid out (empty rows kept, so A1 addresses stay true), trimmed."""
    g = [[_cell(c) for c in r[:GRID_COLS]] for r in rows[:GRID_ROWS]]
    while g and not any(c not in (None, "") for c in g[-1]):
        g.pop()
    width = max((i + 1 for r in g for i, c in enumerate(r) if c not in (None, "")), default=0)
    return [r[:width] + [None] * (width - len(r[:width])) for r in g]


def untidy(ds: dict) -> bool:
    """A sheet laid out as a form or a report page rather than a table: most headers are blank or
    look like labels ("NAME:", "EPF #"), or the numbers are scattered thinly across the columns."""
    cols = ds.get("columns") or []
    if not cols:
        return False
    auto = sum(1 for c in cols if re.fullmatch(r"col_\d+", c["key"]))
    labels = sum(1 for c in cols if re.search(r"[:#]\s*$|(?<![a-z])(sdn|bhd|ltd)(?![a-z])", c["key"], re.I))
    if (auto + labels) / len(cols) >= 0.4:
        return True
    nums = [c for c in cols if c["type"] == "number"]
    n = max(len(ds.get("rows") or []), 1)
    if not auto and not labels and n >= 2 and sum(c.get("filled", 0) for c in cols) >= 0.85 * n * len(cols):
        return False        # every column named and nearly every cell filled: a register (tasks, owners, dates), not a form
    full = sum(1 for c in cols if c.get("filled", 0) >= 0.9 * n)
    if not auto and not labels and n >= 5 and full >= max(4, 0.5 * len(cols)):
        return False        # the same register with columns people fill in later (notes, done on)
    return len(cols) >= 6 and not nums and n <= 60


def _xlsx(blob: bytes, name: str, taken: set[str]) -> list[dict]:
    try:
        import openpyxl
    except ImportError:
        raise DataInputError("Excel files need openpyxl (pip install openpyxl), or save the sheet as CSV") from None
    try:
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    except Exception:
        raise DataInputError(f"{name}: not a readable .xlsx workbook") from None
    out = []
    for ws in wb.worksheets:
        raw = [list(r) for _, r in zip(range(max(GRID_ROWS, MAX_ROWS + 1)), ws.iter_rows(values_only=True))]
        grid = [r for r in raw if any(c not in (None, "") for c in r)]
        if len(grid) < 2:
            continue
        width = max(i + 1 for r in grid for i, c in enumerate(r) if c not in (None, ""))
        grid = [[(c.isoformat()[:10] if hasattr(c, "isoformat") else c) for c in r[:width]] for r in grid]
        ds = _titled(grid, f"{Path(name).stem}_{ws.title}", taken, f"{Path(name).name} / {ws.title}")
        ds.update(file=Path(name).name, sheet=ws.title)
        if untidy(ds):
            ds["grid"] = _grid(raw)
        out.append(ds)
    if not out:
        raise DataInputError(f"{name}: no sheet with a header row and data")
    return out


def parse(filename: str, blob: bytes, taken: set[str]) -> list[dict]:
    """One upload -> one or more datasets."""
    if len(blob) > MAX_BYTES:
        raise DataInputError(f"{filename}: {len(blob) / 1e6:.1f} MB; the limit is {MAX_BYTES // 1_000_000} MB")
    ext = Path(filename).suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        return _xlsx(blob, filename, taken)
    if ext == ".xls":
        raise DataInputError(f"{filename}: old .xls workbooks are not read; save as .xlsx or CSV")
    text = blob.decode("utf-8-sig", errors="replace")
    if ext == ".json" or text.lstrip()[:1] in ("[", "{"):
        return _json(text, filename, taken)
    return [_delimited(text, filename, taken, Path(filename).name)]


def paste(text: str, name: str, taken: set[str]) -> list[dict]:
    if text.lstrip()[:1] in ("[", "{"):
        return _json(text, name or "pasted", taken)
    return [_delimited(text, name or "pasted", taken, name or "Pasted table")]


def public(ds: dict, preview: int = 8) -> dict:
    """What the browser sees: profile and the first rows. Private values never leave the server."""
    hide = {p["value"]: p["masked"] for p in ds.get("private") or [] if len(p["value"]) >= 4}
    rows = [{k: _hide(v, hide) for k, v in r.items()} for r in ds["rows"][:preview]] if hide else ds["rows"][:preview]
    cols = ([{**c, "examples": [_hide(x, hide) for x in c.get("examples") or []]} for c in ds["columns"]] if hide
            else ds["columns"])
    out = {"name": ds["name"], "label": ds["label"], "rows": len(ds["rows"]), "columns": cols,
           "units": ds["units"], "preview": rows, "untidy": bool(ds.get("grid")),
           "file": ds.get("file", ""), "sheet": ds.get("sheet", ""), "about": ds.get("about", ""),
           "role": ds.get("role", "data"), "private": [{"kind": p["kind"], "masked": p["masked"]} for p in ds.get("private") or []]}
    if ds.get("extracted"):
        x = ds["extracted"]
        out["extracted"] = {"from": x.get("from", []), "method": x.get("method", ""), "cells": x.get("cells", [])[:preview],
                            "missing": x.get("missing", [])[:20]}
    if ds.get("grid"):
        from .privacy import masked_grid
        out["grid"] = [r[:16] for r in masked_grid(ds["grid"][:max(preview * 3, 40)], ds.get("private") or [])]
    return out


def for_prompt(sets: list[dict], cap_rows: int = 300, cap_chars: int = 60_000, full_rows: int | None = None, sample: int = 6) -> str:
    """Datasets as the model reads them: a profile, then the rows as CSV (all of them when they fit).
    Raw form-like sheets that a tidy table was extracted from are left out: the model binds the tidy one."""
    parts, used = [], 0
    for ds in sets:
        if ds.get("role") == "raw":
            continue
        hide = {p["value"]: p["masked"] for p in ds.get("private") or [] if len(p["value"]) >= 4}
        cols = []
        for c in ds["columns"]:
            if c["type"] == "number":
                cols.append(f"  - {c['key']}: number{(' (' + c['unit'] + ')') if c['unit'] else ''}, "
                            f"min {c['min']}, max {c['max']}, sum {c['sum']}, filled {c['filled']}")
            else:
                cols.append(f"  - {c['key']}: {c['type']}, {c['distinct']} distinct, "
                            f"e.g. {', '.join(str(_hide(x, hide)) for x in c['examples'][:3])}")
        keys = [c["key"] for c in ds["columns"]]
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(keys)
        n = 0
        row_cap = sample if (full_rows is not None and len(ds["rows"]) > full_rows) else cap_rows   # a long table: its columns and a sample
        for r in ds["rows"]:
            if n >= row_cap or used + buf.tell() > cap_chars:
                break
            w.writerow(["" if r.get(k) is None else _hide(r.get(k), hide) for k in keys])
            n += 1
        body = buf.getvalue()
        used += len(body)
        more = "" if n == len(ds["rows"]) else (f"\n(first {n} of {len(ds['rows'])} rows shown; the engine holds all of them and binds the "
                                                 "numbers: aggregate with a derived dataset rather than reading figures off the sample)")
        about = f"\nWhat it is: {ds['about']}" if ds.get("about") else ""
        made = (f"\nExtracted cell by cell from {', '.join(ds['extracted']['from'])}: every value is a cell of those sheets."
                if ds.get("extracted") else "")
        parts.append(f"### Dataset `{ds['name']}` ({ds['label']}): {len(ds['rows'])} rows{about}{made}\nColumns:\n" + "\n".join(cols)
                     + f"\nRows (CSV):\n{body}{more}")
    return "\n\n".join(parts)


def _hide(v, hide: dict):
    """A cell with any personal value in it masked (the model never reads identifiers)."""
    if not hide or not isinstance(v, str):
        return v
    for x, m in hide.items():
        if x in v:
            v = v.replace(x, m)
    return v
