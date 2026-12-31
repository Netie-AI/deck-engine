"""What the request asked for, checked on the finished file.

The gate reads the request: named steps or pillars as their own slots, quarters
rather than dates, a number on every line, banned names absent, the tool that
was named. A miss is a fail; the caller repairs or refuses.
"""
from __future__ import annotations

import io
import re

CN = {c: i for i, c in enumerate("零一二三四五六七八九十")}
DATE = re.compile(
    r"20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}日?|20\d{2}-\d{2}-\d{2}"
    r"|(?<![A-Za-z0-9])\d{1,2}[-/.]\d{1,2}(?![A-Za-z0-9])"
)
QUARTER = re.compile(r"Q[1-4]|第?[一二三四1-4]季度|[一二三四]季度", re.I)
XLSX = re.compile(r"excel|xlsx|工作簿|表格", re.I)
PPTX = re.compile(r"pptx?|胶片|幻灯|slides?", re.I)
# inside one clause: "do not scatter it. Keep the names" is no ban, and a clause that says keep is none either
NO_NAMES = re.compile(r"不(?:要|出现|写|带)(?:(?!保留|去掉|删)[^。！？!?；;，,\n]){0,8}?(?:姓名|人名|名字|名称)|无人名|\bno names?\b|without names?", re.I)
NUM_LINE = re.compile(r"每[一行条页].{0,8}(?:数字|个数|一个数)|a number (?:on|per) (?:every|each) line|number on every line", re.I)
QUARTERS = re.compile(r"季度|quarters?", re.I)
STEPS_N = re.compile(r"(?<!每)(\d{1,2}|[一二三四五六七八九十])\s*(?:步|个步骤|个阶段|个支柱|steps?|pillars?)", re.I)
NAMED = re.compile(r"(?:步骤|阶段|支柱|steps?|pillars?)\s*[:：]\s*([^\n。]+)", re.I)
NAMED_N = re.compile(r"(?:\d{1,2}|[一二三四五六七八九十两])\s*步\s*[:：]\s*([^\n。]+)", re.I)
COLS = re.compile(r"(?:Excel\s*)?(?:列|columns?)\s*[:：]\s*([^\n。]+)", re.I)
SLASH_STEPS = re.compile(
    r"(?:按\s*)?([^\s、,，。：:]{1,12}(?:\s*/\s*[^\s、,，。：:]{1,12}){1,8})\s*(?:\d{1,2}|[一二三四五六七八九十两])?\s*步",
    re.I,
)
TABLE_COLS = re.compile(r"第\s*\d+\s*张表\s*[:：]?\s*([^\n。]+)", re.I)
PAGES = re.compile(r"([两二三四五六七八九十]|\d{1,2})\s*(?:页|pages?|slides?)", re.I)
PAGE_CN = {"两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _n(tok: str) -> int:
    if tok.isdigit():
        return int(tok)
    if tok in PAGE_CN:
        return PAGE_CN[tok]
    if "十" in tok:
        a, _, b = tok.partition("十")
        return (CN.get(a, 1) if a else 1) * 10 + CN.get(b, 0)
    return CN.get(tok, 0)


def _split_terms(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"[、,，/]|和|与", text or "") if 0 < len(p.strip()) < 20]


def _parse_rules(request: str) -> dict:
    t = request or ""
    named = []
    stop = re.compile(r"^(用|再给|列|不要|每行|Excel|excel)")
    for m in list(NAMED.finditer(t)) + list(NAMED_N.finditer(t)):
        for bit in _split_terms(m.group(1)):
            if not bit or stop.search(bit) or not (1 < len(bit) < 20):
                if named:
                    break
                continue
            named.append(bit)
    m = SLASH_STEPS.search(t)
    if m:
        for bit in _split_terms(m.group(1)):
            if bit and 0 < len(bit) < 20:
                named.append(bit)
    named = list(dict.fromkeys(named))
    cols = []
    m = COLS.search(t) or TABLE_COLS.search(t)
    if m:
        cols = [p.strip() for p in re.split(r"[、,，/]", m.group(1)) if 0 < len(p.strip()) < 16]
        cols = [c for c in cols if not re.match(r"^(用|再给|不要|每行)", c)]
    n_steps = None
    m = STEPS_N.search(t)
    if m:
        n_steps = _n(m.group(1)) or None
    pages = None
    m = PAGES.search(t)
    if m:
        pages = _n(m.group(1)) or None
    tool = "xlsx" if XLSX.search(t) else "pptx" if PPTX.search(t) else ""
    return {
        "named": named,
        "n_steps": n_steps,
        "quarters": bool(QUARTERS.search(t)),
        "number_line": bool(NUM_LINE.search(t)),
        "no_names": bool(NO_NAMES.search(t)),
        "wants_xlsx": bool(XLSX.search(t)),
        "wants_pptx": bool(PPTX.search(t)) or not XLSX.search(t),
        "tool": tool,
        "pages": pages,
        "xlsx_cols": cols,
        "terms": named[:] + [c for c in cols if c not in named],
        "raw": t,
    }


def parse(request: str, ask=None) -> dict:
    """Named steps and xlsx columns. Rules first; a model answer is kept only when every named term is in it."""
    rules = _parse_rules(request)
    if ask is None:
        return rules
    from . import ask_schema
    prompt = (
        "Read the user request. Return the named steps and the Excel columns.\n"
        + (request or "") + "\n" + ask_schema.prompt_of("request")
    )
    try:
        raw = ask("Parse the request into JSON. Do not invent steps or columns.", prompt, "request")
    except TypeError:
        try:
            raw = ask("Parse the request into JSON. Do not invent steps or columns.", prompt, "request", None)
        except Exception:
            return rules
    except Exception:
        return rules
    got = ask_schema.unwrap(raw, "request")
    if not isinstance(got, dict):
        return rules
    named = [str(x).strip() for x in (got.get("named") or []) if str(x).strip()]
    cols = [str(x).strip() for x in (got.get("xlsx_cols") or []) if str(x).strip()]
    blob = " ".join(named + cols)
    missing = [t for t in (rules.get("named") or []) + (rules.get("xlsx_cols") or []) if t and t not in blob]
    if missing:
        named = list(dict.fromkeys(named + [t for t in rules["named"] if t not in named]))
        cols = list(dict.fromkeys(cols + [t for t in rules["xlsx_cols"] if t not in cols]))
        blob = " ".join(named + cols)
        missing = [t for t in (rules.get("named") or []) + (rules.get("xlsx_cols") or []) if t and t not in blob]
        if missing:
            return rules
    out = dict(rules)
    if named:
        out["named"] = named
    if cols:
        out["xlsx_cols"] = cols
    out["terms"] = list(dict.fromkeys((out.get("named") or []) + (out.get("xlsx_cols") or [])))
    return out


def _pptx_shapes(shapes):
    for sh in shapes:
        yield sh
        if getattr(sh, "shape_type", None) == 6 and hasattr(sh, "shapes"):
            yield from _pptx_shapes(sh.shapes)


def pptx_pages(blob: bytes) -> list[str]:
    from pptx import Presentation
    pages = []
    for sl in Presentation(io.BytesIO(blob)).slides:
        lines = []
        for sh in _pptx_shapes(sl.shapes):
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    lines.append(" ".join(c.text.strip() for c in row.cells if c.text.strip()))
            elif sh.has_text_frame:
                t = sh.text_frame.text.strip()
                if t:
                    lines.append(t)
        pages.append("\n".join(lines))
    return pages


def pptx_text(blob: bytes) -> str:
    return "\n".join(pptx_pages(blob))


def xlsx_text(blob: bytes) -> str:
    import openpyxl
    from openpyxl.utils import get_column_letter
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=False)
    lines = []
    for ws in wb.worksheets:
        hidden = {c for c, dim in ws.column_dimensions.items() if dim.hidden}
        for row in ws.iter_rows():
            cells = []
            for c in row:
                letter = get_column_letter(c.column)
                if letter in hidden or c.value in (None, ""):
                    continue
                cells.append(str(c.value))
            if cells:
                lines.append(" ".join(cells))
    return "\n".join(lines)


def check(text: str, req: dict, names: list[str] | None = None, produced: list[str] | None = None,
          allow_dates: bool = False) -> list[str]:
    """Faults of the finished words against the parsed request. Empty means it holds."""
    fails, blob = [], text or ""
    produced = produced or []
    if req.get("quarters") and not allow_dates:
        if DATE.search(blob) and not QUARTER.search(blob):
            fails.append("quarters not dates")
        elif DATE.search(blob):
            fails.append("quarters not dates")
    if req.get("number_line"):
        heads = re.compile(r"^(编号|阶段|事项|行动|可衡量目标|截止日期|人员|能力|场景|关键行动|支持|步骤|状态|季度|ID|Phase|Item|Action|Target|Due|People|Capabilities|Scenarios|Actions|Support)\b")
        labels = {"人员", "能力", "场景", "关键行动", "支持", "步骤", "状态", "季度", "新人", "岗位", "导师", "主管"}
        lines = [ln.strip() for ln in blob.splitlines() if ln.strip() and not heads.search(ln.strip()) and ln.strip() not in labels]
        # short labels and role words are not work lines; do not invent a leading 1 to satisfy this
        work = [ln for ln in lines if re.search(r"第.+步|P\d{2}|行动", ln) or ln in ("跟站第一周", "行动 跟站第一周")]
        if not work:
            work = [ln for ln in lines if len(ln) >= 6]
        bare = [ln for ln in work if not re.search(r"\d", ln)]
        if bare:
            fails.append("a number on every line")
    if req.get("no_names"):
        for n in names or []:
            if n and len(n) >= 2 and n in blob:
                fails.append(f"name {n} is still there")
    for step in req.get("named") or []:
        if step and step not in blob:
            fails.append(f"step {step} missing")
    for term in req.get("terms") or []:
        if term and term not in blob and f"step {term} missing" not in fails:
            fails.append(f"required term {term} missing")
    if req.get("tool") and req["tool"] not in blob.lower() and req["tool"] not in (produced or []):
        fails.append(f"tool {req['tool']} missing")
    for col in req.get("xlsx_cols") or []:
        if col and col not in blob:
            fails.append(f"column {col} missing")
    if req.get("tool") == "xlsx" and produced and "xlsx" not in produced:
        if "Excel was asked for and was not made" not in fails:
            fails.append("Excel was asked for and was not made")
    if req.get("tool") == "pptx" and produced and "pptx" not in produced:
        fails.append("the named tool pptx was not made")
    n = req.get("n_steps")
    if n:
        hits = len(re.findall(r"第[一二三四五六七八九十\d]+步|step\s*\d", blob, re.I))
        named = [s for s in (req.get("named") or []) if s]
        named_ok = bool(named) and all(s in blob for s in named[:n])
        if hits < n and not named_ok:
            fails.append(f"{n} steps missing")
    if req.get("wants_xlsx") and "xlsx" not in produced:
        fails.append("Excel was asked for and was not made")
    if req.get("tool") == "xlsx" and "xlsx" not in produced and req.get("wants_xlsx"):
        if "Excel was asked for and was not made" not in fails:
            fails.append("Excel was asked for and was not made")
    return fails


def check_pages(pages: list[str], req: dict) -> list[str]:
    """Each named step sits on the slides. A step missing from every page is a fail."""
    fails = []
    blob = "\n".join(pages or [])
    for step in req.get("named") or []:
        if not step:
            continue
        hits = [i for i, p in enumerate(pages or [], 1) if step in (p or "")]
        if not hits:
            fails.append(f"step {step} missing from every page")
        elif req.get("step_pages") and isinstance(req.get("step_pages"), dict):
            want = req["step_pages"].get(step)
            if want and want not in hits:
                fails.append(f"step {step} missing from page {want}")
    for i, page in enumerate(pages or [], 1):
        if re.search(r"模板旧句|请在此填写|此处原是样例", page or ""):
            fails.append(f"page {i} leftover template sentence")
    if req.get("named") and not blob:
        fails.append("no page text")
    return fails


def quarter_of(iso: str) -> str:
    m = re.match(r"(20\d{2})-(\d{2})", iso or "")
    if not m:
        return iso or ""
    q = (int(m.group(2)) - 1) // 3 + 1
    return f"{m.group(1)}年{q}季度"


def facts_xlsx(facts: list[dict], title: str = "Facts") -> bytes:
    """A small workbook of the collected facts, when the request asked for Excel beside a deck."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "事实"
    ws["A1"] = title
    ws["A2"], ws["B2"], ws["C2"] = "编号", "事实", "出处"
    for i, f in enumerate(facts or [], 3):
        ws.cell(i, 1, f.get("id") or f"H{i - 2}")
        ws.cell(i, 2, f.get("text") or "")
        ws.cell(i, 3, " ".join(f.get("src") or []))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def missing_formats(request: str, produced: list[str]) -> list[str]:
    req = parse(request)
    miss = []
    if req.get("wants_xlsx") and "xlsx" not in produced:
        miss.append("xlsx")
    if req.get("wants_pptx") and PPTX.search(request or "") and "pptx" not in produced:
        miss.append("pptx")
    return miss
