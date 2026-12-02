"""Tidy tables out of form-like sheets, cell by cell.

A payslip, an invoice or a one-page report is a layout, not a table: "BASIC WAGE" sits in column A
and its amount in column K, and the row moves when a line is added. The extractor reads such sheets
by label: a column is "the first number to the right of BASIC WAGE" (or below it), resolved on each
sheet separately, so every value it returns is a real cell with its address. Nothing is typed by a
model: a model may only choose the labels, the extractor reads the numbers.

Without a model the same reader runs on its own: every "label ... number" pair on a sheet becomes a
field, and sheets of one workbook that share their labels become one table, a row per sheet.
"""
from __future__ import annotations

import re

from . import data as D


def col_letter(c: int) -> str:
    s = ""
    c += 1
    while c:
        c, r = divmod(c - 1, 26)
        s = chr(65 + r) + s
    return s


def a1(r: int, c: int) -> str:
    return f"{col_letter(c)}{r + 1}"


def norm(s) -> str:
    return re.sub(r"[\s:：#.()<>\[\]]+", " ", str(s or "")).strip().lower()


def _num(v):
    if v in (None, "") or isinstance(v, bool):
        return None, ""
    return D._number(v)


def good_label(s) -> bool:
    """A cell that names the number next to it: has letters, is not a bracketed aside or a sentence."""
    if not isinstance(s, str):
        return False
    t = s.strip()
    return bool(t) and t[0] not in "(<[" and bool(re.search(r"[A-Za-z一-鿿]", t)) and len(t) <= 60


IDENT = re.compile(r"#|\bno\b\.?|number|\bid\b|i/?c\b|nric|tax|epf|socso|kwsp|perkeso|account|acc\b|code|ref", re.I)


def is_identifier(label: str, value) -> bool:
    return bool(IDENT.search(label or "")) and isinstance(value, (int, float)) and float(value).is_integer() and abs(value) >= 1e5


# ---------------------------------------------------------------- reading by label

def find_anchor(grid: list[list], label: str) -> tuple[int, int] | None:
    """The cell that holds `label`: exact (normalised) match first, then starts-with, then contains;
    reading order breaks ties."""
    want = norm(label)
    if not want:
        return None
    exact = starts = contains = None
    for r, row in enumerate(grid):
        for c, v in enumerate(row):
            if not isinstance(v, str):
                continue
            n = norm(v)
            if n == want and exact is None:
                exact = (r, c)
            elif n.startswith(want) and starts is None:
                starts = (r, c)
            elif want in n and contains is None:
                contains = (r, c)
    return exact or starts or contains


def pick(grid: list[list], at: tuple[int, int], direction: str = "right", nth: int = 1, kind: str = "number"):
    """(value, address) of the nth number (or text) right of / below the anchor cell, or (None, None)."""
    r0, c0 = at
    cells = ([(r0, c) for c in range(c0 + 1, len(grid[r0]))] if direction != "below"
             else [(r, c0) for r in range(r0 + 1, len(grid))])
    k = 0
    for r, c in cells:
        v = grid[r][c] if c < len(grid[r]) else None
        if v in (None, ""):
            continue
        if kind == "text":
            k += 1
            if k == max(nth, 1):
                return (v if isinstance(v, str) else str(v)), a1(r, c)
            continue
        x, _ = _num(v)
        if x is None:
            continue
        k += 1
        if k == max(nth, 1):
            return x, a1(r, c)
    return None, None


# ---------------------------------------------------------------- with no model: label/number pairs

def pairs(grid: list[list]) -> list[tuple[str, float, str, str]]:
    """[(label, value, unit, address)] for every number that has a label on its row: the nearest good
    label to its left since the previous number. A second number in the same stretch is "label (2)"."""
    out = []
    for r, row in enumerate(grid):
        seg: list[str] = []
        label, k = None, 0
        for c, v in enumerate(row):
            if v in (None, ""):
                continue
            x, unit = _num(v)
            if x is None:
                if isinstance(v, str):
                    seg.append(v)
                continue
            if seg:
                label = next((t for t in reversed(seg) if good_label(t)), seg[0]).strip()
                k = 0
                seg = []
            if label is None:
                continue
            if is_identifier(label, x):
                continue
            k += 1
            out.append((label if k == 1 else f"{label} ({k})", x, unit, a1(r, c)))
    return out


def key_of(label: str, taken: set[str]) -> str:
    k = re.sub(r"[^0-9a-zA-Z]+", "_", label).strip("_").lower() or "field"
    if k[0].isdigit():
        k = "f_" + k
    base, n = k[:40], 2
    k = base
    while k in taken:
        k = f"{base}_{n}"
        n += 1
    taken.add(k)
    return k


def auto(sets: list[dict], taken: set[str]) -> list[dict]:
    """Tidy datasets from the untidy ones, with no model. Sheets of one file that share most labels
    become one table (a row per sheet); a lone form becomes a field/value table."""
    groups: dict[str, list[dict]] = {}
    for ds in sets:
        if ds.get("grid") and not ds.get("extracted"):
            groups.setdefault(ds.get("file") or ds["name"], []).append(ds)
    out = []
    for file, group in groups.items():
        found = {ds["name"]: pairs(ds["grid"]) for ds in group}
        if len(group) >= 2:
            labels: dict[str, int] = {}
            for ps in found.values():
                for lab in dict.fromkeys(p[0] for p in ps):
                    labels[lab] = labels.get(lab, 0) + 1
            keep = [lab for lab, n in labels.items() if n >= max(2, 0.6 * len(group))]
            if len(keep) >= 2:
                cols = [{"key": "sheet", "label": "Sheet", "source": "sheet"}]
                seen = {"sheet"}
                cols += [{"key": key_of(lab, seen), "label": lab, "source": "anchor", "anchor": lab.split(" (")[0],
                          "nth": int(lab.rsplit("(", 1)[1].rstrip(")")) if lab.endswith(")") and "(" in lab else 1}
                         for lab in keep]
                out.append(build({"name": f"{_stem(file)}_fields", "label": f"{file}: fields by sheet",
                                  "about": f"One row per sheet of {file}; each value read from the cell next to its label.",
                                  "sheets": [ds["name"] for ds in group], "columns": cols}, sets, taken, "auto"))
                continue
        for ds in group:
            ps = found[ds["name"]]
            if len(ps) < 2:
                continue
            rows = [{"field": lab, "value": x, "unit": u} for lab, x, u, _ in ps]
            made = D.finish(f"{ds['name']}_fields", rows, taken, f"{ds['label']}: fields")
            made.update(about=f"Every labelled number on {ds['label']}.", role="data",
                        extracted={"from": [ds["name"]], "method": "auto",
                                   "cells": [{"value": addr} for _, _, _, addr in ps], "missing": []})
            out.append(made)
    return out


def _stem(file: str) -> str:
    return re.sub(r"[^0-9a-zA-Z]+", "_", re.sub(r"\.\w+$", "", file)).strip("_").lower() or "sheet"


# ---------------------------------------------------------------- a mapping (from the model or auto)

def build(m: dict, sets: list[dict], taken: set[str], method: str = "model") -> dict:
    """A dataset from a mapping {name, label, about, sheets: [dataset names], columns: [{key, label, unit,
    source: sheet|anchor, anchor, direction, nth, kind}]}. One row per sheet; every value is a cell."""
    by = {ds["name"]: ds for ds in sets}
    sheets = [by[n] for n in m.get("sheets") or [] if n in by and by[n].get("grid")]
    if not sheets:
        raise D.DataInputError(f"{m.get('name')}: none of its sheets {m.get('sheets')} is a form-like sheet")
    rows, cells, missing = [], [], []
    seen: set[str] = set()
    cols = []
    for c in m.get("columns") or []:
        if not isinstance(c, dict) or not (c.get("key") or c.get("label")):
            continue
        c = dict(c)
        c["key"] = key_of(c.get("key") or c.get("label"), seen)
        cols.append(c)
    units = {}
    for ds in sheets:
        row, addr = {}, {}
        for c in cols:
            if c.get("source") == "sheet":
                row[c["key"]] = ds.get("sheet") or ds["label"]
                addr[c["key"]] = "sheet name"
                continue
            at = find_anchor(ds["grid"], c.get("anchor") or c.get("label") or "")
            v, where = (pick(ds["grid"], at, c.get("direction") or "right", int(c.get("nth") or 1), c.get("kind") or "number")
                        if at else (None, None))
            row[c["key"]] = v
            addr[c["key"]] = f"{ds.get('sheet') or ds['name']}!{where}" if where else None
            if v is None:
                missing.append(f"{c.get('label') or c['key']} not found on {ds.get('sheet') or ds['label']}")
            if c.get("unit"):
                units[c["key"]] = str(c["unit"])[:8]
        rows.append(row)
        cells.append(addr)
    keep = [c for c in cols if any(r.get(c["key"]) is not None for r in rows)]
    rows = [{c["key"]: r.get(c["key"]) for c in keep} for r in rows]
    name = re.sub(r"[^0-9a-zA-Z_]+", "_", str(m.get("name") or "extracted")).strip("_").lower() or "extracted"
    ds = D.finish(name, rows, taken, str(m.get("label") or name))
    for col in ds["columns"]:
        lab = next((c.get("label") for c in keep if c["key"] == col["key"]), None)
        if lab:
            col["label"] = lab
        if col["key"] in units and col["type"] == "number":
            col["unit"] = units[col["key"]]
            ds["units"][col["key"]] = units[col["key"]]
    ds.update(about=str(m.get("about") or ""), role="data",
              extracted={"from": [s["name"] for s in sheets], "method": method, "cells": cells, "missing": missing})
    return ds


def coverage(ds: dict) -> float:
    """Share of filled cells in an extracted dataset."""
    rows = ds.get("rows") or []
    n = sum(len(r) for r in rows)
    return sum(1 for r in rows for v in r.values() if v not in (None, "")) / n if n else 0.0
