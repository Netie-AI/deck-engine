"""Hard Excel files made tidy by rules, before any model sees them (a weak model cannot untangle them).

Real monthly files (the 资源管控 pack is the reference, examples/inputs/hc-hard-zh fakes its shapes) break a
reader that takes row 1 as the header:

- a summary block and blank lines above the real header        -> header found by score, not by position
- a two-row header (安排 over 系统部/NA, 项目名称 ...)              -> the two rows joined
- a sheet with no header at all (Sheet2 of the 工签 list)        -> columns named by what they hold, borrowing the
                                                                   name of the column in another table with the
                                                                   same values (工号, 姓名), else by type (日期)
- one column per month (202601（人月）... 202612（人月）)            -> unpivoted to 月份 + 人月 (+ 状态 实际/预测:
                                                                   months before the snapshot are settled)
- one sheet per snapshot (各BU汇总202609, 202610, 202611)          -> stacked with a 快照 column, and the latest
                                                                   snapshot kept as its own table
- numbers typed as text, header cells with line breaks, a header repeated twice

read(name, blob, taken) returns datasets in the same shape as data.parse (name, label, columns, rows, file, sheet,
about), so everything downstream (intent, apps, decks, exports) works unchanged. Each dataset's `shaped` says
what was done, so the user (and the model) can see it.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from collections import defaultdict

from . import data as D

MONTH = re.compile(r"^\s*(20\d{2})\s*[-/年.]?\s*(0?[1-9]|1[0-2])\s*(?:月)?\s*[\n\s]*(?:[（(]\s*([^）)]{1,6})\s*[）)])?\s*$")
SNAP = re.compile(r"(20\d{2})(0[1-9]|1[0-2])(?!\d)")
SCAN = 40


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _is_num(v) -> bool:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return True
    return bool(re.fullmatch(r"-?\d+(\.\d+)?%?", _s(v)))


def _headerness(row: list) -> float:
    """How much a row looks like a header: text cells that are not numbers, dates or long sentences."""
    cells = [c for c in row if _s(c)]
    if len(cells) < 2:
        return 0.0
    texty = sum(1 for c in cells if not _is_num(c) and not isinstance(c, (dt.date, dt.datetime)) and len(_s(c)) <= 24)
    months = sum(1 for c in cells if MONTH.match(_s(c)))
    return (texty + months) / max(1, len(row)) * min(1.0, len(cells) / 4)


def _datalike(rows: list[list], width: int) -> float:
    if not rows:
        return 0.0
    return sum(sum(1 for c in r[:width] if _s(c)) / max(1, width) for r in rows) / len(rows)


def find_header(grid: list[list]) -> tuple[int, int] | None:
    """(header row index, rows it spans: 1 or 2), or None when the sheet has no header row."""
    best, at = 0.0, None
    for i, row in enumerate(grid[:SCAN]):
        h = _headerness(row)
        if h <= 0:
            continue
        width = max((j for j, c in enumerate(row) if _s(c)), default=0) + 1
        below = [r for r in grid[i + 1:i + 6] if any(_s(c) for c in r)]
        if len(below) < 2 and len([r for r in grid if any(_s(c) for c in r)]) > 3:
            continue          # a header has data under it
        score = h * (0.4 + _datalike(below, width))
        # the header of the data, not the summary block: prefer rows with many filled cells
        score *= min(1.0, sum(1 for c in row if _s(c)) / 6)
        # a header's words do not come back in its column below (data values do: 工程, 在岗 ...)
        texts = [(j, _s(c)) for j, c in enumerate(row) if _s(c) and not _is_num(c)]
        later = grid[i + 1:i + 31]
        novel = sum(1 for j, t in texts if not any(j < len(r) and _s(r[j]) == t for r in later)) / max(1, len(texts))
        nums = sum(1 for c in row if _s(c) and (_is_num(c) or isinstance(c, (dt.date, dt.datetime)))) / max(1, sum(1 for c in row if _s(c)))
        score *= (0.15 + 0.85 * novel) * (1 - nums) ** 3
        if score > best + 0.02:
            best, at = score, i
    if at is None or best < 0.15:
        return None
    # a second header row: mostly text, fills gaps of the first, and the row after it is data
    if at + 2 < len(grid):
        r1, r2 = grid[at], grid[at + 1]
        gaps = [j for j, c in enumerate(r1) if not _s(c)]
        fills = [j for j in gaps if j < len(r2) and _s(r2[j]) and not _is_num(r2[j])]
        if len(fills) >= 2 and _headerness(r2) > 0.1 and sum(1 for c in r2 if _is_num(c)) <= 1:
            return at, 2
    return at, 1


def joined_header(grid: list[list], at: int, span: int) -> list[str]:
    top = list(grid[at])
    if span == 1:
        return [_s(c).replace("\n", "") for c in top]
    sub = list(grid[at + 1]) + [None] * max(0, len(top) - len(grid[at + 1]))
    out, carry = [], ""
    for j, c in enumerate(top + [None] * max(0, len(sub) - len(top))):
        t = _s(c).replace("\n", "")
        if t:
            carry = t
        s = _s(sub[j]).replace("\n", "") if j < len(sub) else ""
        out.append(s if s else (t or ""))
        if s and not t and carry and carry not in s:
            out[-1] = s          # the spanning group name (安排) is kept in `shaped`, the leaf name is the column
    return out


def _rows_under(grid, at, span, header) -> list[dict]:
    out = []
    keys = header
    for r in grid[at + span:]:
        if not any(_s(c) for c in r):
            continue
        rec = {}
        for j, k in enumerate(keys):
            if not k:
                continue
            v = r[j] if j < len(r) else None
            rec[k] = v
        if any(_s(v) for v in rec.values()):
            out.append(rec)
    return out


def _dedupe(header: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for j, h in enumerate(header):
        h = h or ""
        if not h:
            out.append("")
            continue
        seen[h] = seen.get(h, 0) + 1
        out.append(h if seen[h] == 1 else f"{h} {seen[h]}")
    return out


IDS = re.compile(r"工号|编号|单号|凭证|编码|code|(^|\W)id($|\W)|Employee ID|S/N", re.I)


def _numbers(rows: list[dict]) -> None:
    """Text that is a number becomes the number (a column is numeric if most filled cells are). Identifier
    columns (工号, 编码 ...) stay text, and whole numbers stay whole, so keys join across tables."""
    keys = {k for r in rows for k in r}
    for k in keys:
        if IDS.search(k or ""):
            for r in rows:
                v = r.get(k)
                if isinstance(v, float) and v.is_integer():
                    r[k] = str(int(v))
                elif isinstance(v, int):
                    r[k] = str(v)
            continue
        vals = [r.get(k) for r in rows if _s(r.get(k))]
        if vals and sum(1 for v in vals if _is_num(v)) >= 0.8 * len(vals):
            for r in rows:
                v = r.get(k)
                if isinstance(v, str) and _is_num(v):
                    x = float(v.rstrip("%")) / (100 if v.endswith("%") else 1)
                    r[k] = int(x) if x.is_integer() and "." not in v else x


def unpivot(rows: list[dict], snap_ym: int | None) -> tuple[list[dict], dict] | None:
    """One column per month -> one row per month. Returns (rows, note) or None when there are fewer than 4 month
    columns. 状态 is 实际 for months before the snapshot (settled), 预测 from it on; without a snapshot, a value
    with decimals is 实际 and a whole number 预测 (how the files mark it)."""
    if not rows:
        return None
    mcols = {}
    for k in rows[0]:
        m = MONTH.match(k or "")
        if m:
            mcols[k] = (int(m.group(1)), int(m.group(2)), m.group(3) or "")
    if len(mcols) < 4:
        return None
    unit = next((u for _y, _m, u in mcols.values() if u), "")
    val_name = unit or "值"
    out = []
    for r in rows:
        base = {k: v for k, v in r.items() if k not in mcols}
        for k, (y, mo, _u) in mcols.items():
            v = r.get(k)
            if v in (None, "") or not _is_num(v):
                continue
            v = float(v)
            if v == 0:
                continue
            ym = y * 100 + mo
            if snap_ym:
                state = "实际" if ym < snap_ym else "预测"
            else:
                state = "实际" if abs(v - round(v)) > 1e-9 else "预测"
            out.append({**base, "月份": f"{y}-{mo:02d}", val_name: round(v, 4), "状态": state})
    return out, {"unpivoted": len(mcols), "value": val_name, "months": f"{min(mcols.values())[:2]}..{max(mcols.values())[:2]}"}


def _grid(ws) -> list[list]:
    rows = []
    for r in ws.iter_rows(values_only=True, max_row=20000):
        rows.append(list(r))
    while rows and not any(_s(c) for c in rows[-1]):
        rows.pop()
    return rows


def _name_headerless(rows_raw: list[list], others: list[dict]) -> list[str]:
    """Columns of a sheet with no header: borrowed from another table's column with the same values, else by type."""
    width = max((len(r) for r in rows_raw), default=0)
    names = []
    pools = []
    for ds in others:
        for c in ds["columns"]:
            vals = {str(r.get(c["key"])).strip() for r in ds["rows"] if _s(r.get(c["key"]))}
            if 5 <= len(vals) <= 50000:
                pools.append((c["key"], vals))
    used = set()
    for j in range(width):
        col = [_s(r[j]) for r in rows_raw if j < len(r) and _s(r[j])]
        name = ""
        if col:
            best = max(((len(set(col) & vals) / len(set(col)), k) for k, vals in pools), default=(0, ""))
            if best[0] >= 0.6 and best[1] not in used:
                name = best[1]
            elif all(isinstance(r[j], (dt.date, dt.datetime)) for r in rows_raw if j < len(r) and r[j] is not None):
                name = "日期"
            elif all(_is_num(c) for c in col):
                name = "数值"
        name = name or f"列{j + 1}"
        if name in used:
            name = f"{name}{j + 1}"
        used.add(name)
        names.append(name)
    return names


def read(name: str, blob: bytes, taken: set[str], others: list[dict] | None = None) -> list[dict]:
    """Tidy datasets from one workbook (see the module doc). Falls back to data.parse for anything else."""
    if not name.lower().endswith((".xlsx", ".xlsm")):
        return D.parse(name, blob, taken)
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(blob), data_only=True, read_only=False)
    stem = re.sub(r"\.[^.]+$", "", name)
    parts: dict[str, list] = defaultdict(list)      # snapshot family -> [(ym, sheet, rows, header)]
    singles, headerless = [], []
    for ws in wb.worksheets:
        grid = _grid(ws)
        if not grid:
            continue
        h = find_header(grid)
        if h is None:
            headerless.append((ws.title, [r for r in grid if any(_s(c) for c in r)]))
            continue
        at, span = h
        header = _dedupe(joined_header(grid, at, span))
        rows = _rows_under(grid, at, span, header)
        rows = [r for r in rows if not any(isinstance(v, str) and re.fullmatch(r"(合计|总计|小计|Total)", v.strip()) for v in r.values())]
        _numbers(rows)
        note = {"header_row": at + 1, "header_rows": span, "dropped_above": at}
        sm = SNAP.search(ws.title)
        fam = SNAP.sub("", ws.title).strip() if sm else None
        if sm and fam is not None:
            parts[fam].append((int(sm.group(1)) * 100 + int(sm.group(2)), ws.title, rows, note))
        else:
            singles.append((ws.title, rows, note, None))
    out: list[dict] = []

    def emit(label, rows, note, sheet):
        if not rows:
            return
        ds = D.finish(f"{stem}_{label}", rows, taken, label=f"{stem}.{label}")
        ds.update(file=name, sheet=sheet, shaped=note)
        ds["about"] = (ds.get("about") or "") + " ".join(f"{k}={v}" for k, v in note.items())
        out.append(ds)
    for title, rows, note, _ in singles:
        up = unpivot(rows, None)
        if up:
            emit(title, up[0], {**note, **up[1]}, title)
        else:
            emit(title, rows, note, title)
    for fam, snaps in parts.items():
        snaps.sort()
        # snapshots of different shapes (last year's sheet has an older header) are kept apart
        by_cols = defaultdict(list)
        for ym, title, rows, note in snaps:
            by_cols[tuple(sorted(rows[0].keys())) if rows else ()].append((ym, title, rows, note))
        for group in by_cols.values():
            stacked = []
            latest_ym = max(g[0] for g in group)
            for ym, title, rows, note in group:
                up = unpivot(rows, ym)
                long = up[0] if up else rows
                for r in long:
                    r["快照"] = f"{ym // 100}-{ym % 100:02d}"
                stacked += long
            fam_label = (fam or "快照") + (f"_{group[0][0]}" if len(by_cols) > 1 and len(group) == 1 else "")
            note = {**group[-1][3], "snapshots": [f"{g[0] // 100}-{g[0] % 100:02d}" for g in group]}
            if len(group) > 1:
                emit(f"{fam_label}全部快照", stacked, note, ",".join(g[1] for g in group))
            emit(f"{fam_label}最新" if len(group) > 1 else fam_label, [r for r in stacked if r["快照"] == f"{latest_ym // 100}-{latest_ym % 100:02d}"],
                 {**note, "latest": True}, group[-1][1])
    for title, raw in headerless:
        names = _name_headerless(raw, (others or []) + out)
        rows = [{n: (r[j] if j < len(r) else None) for j, n in enumerate(names)} for r in raw]
        _numbers(rows)
        emit(title, rows, {"header_row": None, "named_by": "values"}, title)
    if not out:
        return D.parse(name, blob, taken)
    return out


def read_many(files: list[tuple[str, bytes]]) -> list[dict]:
    """Several workbooks; headerless sheets borrow names from every other table, so read them last."""
    taken: set[str] = set()
    sets: list[dict] = []
    for n, b in files:
        sets += read(n, b, taken, sets)
    return sets
