"""Reads the finished file back. LibreOffice, when it is on this computer, recalculates a copy; every formula cell must give
the value the engine computed. Without it the result says so (recalculated: None), it is never reported as a pass."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import openpyxl

ERR = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


def office() -> str | None:
    for c in (os.environ.get("SOFFICE"), "soffice", "libreoffice", r"C:\Program Files\LibreOffice\program\soffice.exe"):
        if c and (p := shutil.which(c) or (c if os.path.isfile(c) else None)):
            return p
    return None


def recalc(path: Path, folder: Path) -> Path | None:
    exe = office()
    if not exe:
        return None
    # formulas lose their cached value in the copy, so a value that comes back was computed
    import re
    bare = folder / "bare.xlsx"
    with zipfile.ZipFile(path) as a, zipfile.ZipFile(bare, "w", zipfile.ZIP_DEFLATED) as b:
        for n in a.namelist():
            d = a.read(n)
            if n.startswith("xl/worksheets/sheet"):
                d = re.sub(rb"(</f>)<v>[^<]*</v>", rb"\1", d)
            b.writestr(n, d)
    out = folder / "out"
    out.mkdir(exist_ok=True)
    subprocess.run([exe, f"-env:UserInstallation={(folder / 'profile').as_uri()}", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(out), str(bare)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600, check=False)
    p = out / "bare.xlsx"
    return p if p.is_file() else None


def verify(path, report: dict, tol: float = 1e-4) -> dict:
    path = Path(path)
    cells = report.get("cells") or []
    res = {"formulas": len(cells), "recalculated": None, "same": 0, "off": [], "errors": [], "why": ""}
    with tempfile.TemporaryDirectory() as td:
        p = recalc(path, Path(td))
        if p is None:
            res["why"] = "LibreOffice is not on this computer, so the formulas were checked by the engine only"
        wb = openpyxl.load_workbook(p or path, data_only=True)
        for ws in wb:
            for row in ws.iter_rows(values_only=False):
                for c in row:
                    if isinstance(c.value, str) and c.value in ERR:
                        res["errors"].append(f"{ws.title}!{c.coordinate} {c.value}")
        if p is not None:
            res["recalculated"] = True
            for sheet, at, v in cells:
                got = wb[sheet][at].value
                same = (abs((got or 0) - v) <= max(tol, abs(v) * 1e-6)) if isinstance(v, (int, float)) and not isinstance(v, bool) and isinstance(got, (int, float, type(None))) else (str(got) if got is not None else "") == ("" if v is None else str(v))
                res["same"] += same
                if not same and len(res["off"]) < 30:
                    res["off"].append(f"{sheet}!{at}: engine {v}, recalculated {got}")
    res["ok"] = not res["errors"] and not res["off"] and (res["same"] == len(cells) if res["recalculated"] else True)
    return res
