"""Scattered plan papers plus a 2-slide template: one clean deck and one workbook.

SAME MODE takes this path when a 2-slide pptx is the format and a docx holds a plan
spread over several tables (goals, phases, deadlines, criteria, courses, exams, done work).

The model reads the whole source (headings and every table row) and returns the action list.
Rules extract only as a fallback, and that fallback is logged. Dates, evidence quotes and
deadline coverage are then checked without a model. Dense pages are filled through same_map.

    python -m deck_engine.studio.plan_pack --demo -o out/plan-pack
    python -m deck_engine.studio.plan_pack plan.docx template.pptx -o out/plan-pack
    python -m deck_engine.studio.plan_pack --eval <dir>
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

PLACEHOLDER = re.compile(r"^(x{2,}|X{2,}|xx+|待填|TBD|TODO|placeholder|\.+)$", re.I)
HAS_XX = re.compile(r"(?<![A-Za-z])x{2,}(?![A-Za-z])|待填|\bTBD\b|\bTODO\b", re.I)
DATE_TOKEN = re.compile(
    r"(20\d{2})\s*[./年-]\s*(\d{1,2})\s*[./月-]\s*(\d{1,2})\s*日?"
    r"|(\d{1,2})\s*月\s*(\d{1,2})\s*日"
    r"|(20\d{2})-(\d{2})-(\d{2})"
    r"|(?<![A-Za-z0-9])(\d{1,2})[./-](\d{1,2})(?![A-Za-z0-9])"
)
CONDITIONAL = re.compile(r"通过后|通过之后|合格后|完成后开始|笔试通过后|after .{0,12}pass", re.I)
PLAN_HEAD = re.compile(
    r"目标|阶段|截止|期限|完成标准|验收|课程|培训|考试|考核|已完成|衡量|证据|负责人|步骤|"
    r"goal|phase|deadline|due|criteria|course|exam|owner|evidence|step",
    re.I,
)
DONE_WORD = re.compile(r"已完成|已通过|通过|合格|完成|done|passed|complete", re.I)
DATE_ONLY = re.compile(
    r"^(?:20\d{2}\s*[./年-]\s*\d{1,2}\s*[./月-]\s*\d{1,2}\s*日?|\d{1,2}\s*月\s*\d{1,2}\s*日|20\d{2}-\d{2}-\d{2}|\d{1,2}[./-]\d{1,2})$"
)
HEADER_MEANING = (
    ("id", ("编号", "序号", "id", "no")),
    ("phase", ("阶段", "phase")),
    ("step", ("步骤", "类别", "step")),
    ("item", ("事项", "工作", "任务", "item", "课程", "考试")),
    ("action", ("行动", "动作", "action")),
    ("target", ("可衡量目标", "目标", "衡量", "标准", "target", "criteria")),
    ("due", ("截止", "期限", "日期", "季度", "due", "quarter")),
    ("status", ("状态", "结果", "status", "result")),
    ("owner", ("负责", "owner")),
    ("evidence", ("证据", "证明", "evidence")),
    ("capability", ("能力", "capability")),
)
ROLE_LINE = re.compile(r"(新人|姓名|岗位|导师|主管|学员|name|role|mentor|manager)\s*[:：]\s*([^\s，,；;]+)", re.I)
YEAR_IN = re.compile(r"20\d{2}")

PLAN_COLS = ("ID", "阶段", "能力", "事项", "行动", "可衡量目标", "证据", "截止日期", "负责人")
PLAN_COLS_EN = ("ID", "Phase", "Capability", "Item", "Action", "Measurable target", "Evidence", "Due date", "Owner")
TRACK_COLS = ("ID", "事项", "截止日期", "状态", "完成日期", "结果", "证据", "是否按时")
TRACK_COLS_EN = ("ID", "Item", "Due date", "Status", "Done on", "Result", "Evidence", "On time")
STATUSES = ("未开始", "进行中", "已完成", "有条件")
STATUSES_EN = ("Not started", "In progress", "Done", "Conditional")

SCHEMA = {
    "type": "object",
    "required": ["title", "people", "capabilities", "scenarios", "actions", "support", "wording"],
    "properties": {
        "title": {"type": "string"},
        "people": {"type": "array"},
        "capabilities": {"type": "array"},
        "scenarios": {"type": "array"},
        "actions": {"type": "array"},
        "support": {"type": "array"},
        "groups": {"type": "array"},
        "wording": {"type": "object"},
    },
}

SYSTEM = (
    "You read a source plan and the user's request. Return JSON only. Do not invent dates, "
    "names, figures or evidence. Quote evidence from the source. A condition such as "
    "笔试通过后开始 is not done. Do not put a long course list in one Excel cell; summarize "
    "with a count. Do not use an ellipsis. Status must follow the source."
)
EXTRACT_SYSTEM = (
    "Read the whole source document and the user request. Return the action list as JSON. "
    "Every source table row or paragraph that holds a deadline becomes one action. "
    "Assign each action a step from the user request. Quote evidence from the source. "
    "Keep the quarter the source supports. Status is one of done, partial, not_started, conditional. "
    "部分完成, 未完成, 待完成 and 完成后 are not done. Keep paragraph facts such as totals and dated presentations. "
    "A step name alone, a section heading, a phase row, or 每月都做 is not an action. Do not invent rows. "
    "A done item inside a section headed 已完成 or 已经完成 may quote that section plus the row. "
    "A section name alone is not proof; quote the row. "
    "Do not put a long course list in one cell; summarize with a count. Do not use an ellipsis. "
    "Status must follow the source."
)


class PlanPackError(ValueError):
    pass


# ------------------------------------------------------------------ dates, papers, detect

def iso_date(text: str, year: int | None = None) -> str:
    """One date as YYYY-MM-DD. Empty when the text holds none. A range yields its end."""
    t = (text or "").strip()
    if not t:
        return ""
    found = _dates_in(t, year)
    return found[-1] if found else ""


def _one_date(m: re.Match, year: int | None) -> str:
    if m.group(1):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    elif m.group(4):
        y, mo, d = int(year or 0), int(m.group(4)), int(m.group(5))
        if not y:
            return ""
    elif m.group(6):
        y, mo, d = int(m.group(6)), int(m.group(7)), int(m.group(8))
    else:
        y, mo, d = int(year or 0), int(m.group(9)), int(m.group(10))
        if not y:
            return ""
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return ""


def _shift_dec(iso: str, extracted: dict | None) -> str:
    """Oct-Dec items before a January-onward plan stay in the earlier year."""
    if not iso or not extracted:
        return iso
    start, _end = _period_of(extracted)
    if not start:
        return iso
    year = int(start[:4])
    if int(start[5:7]) <= 3 and int(iso[5:7]) >= 10 and iso[:4] == start[:4]:
        return f"{year - 1}{iso[4:]}"
    return iso


def _dates_in(text: str, year: int | None) -> list[str]:
    t = text or ""
    out = []
    for src in (t.replace(" ", ""), t):
        carry = year
        prev_month = 0
        for m in DATE_TOKEN.finditer(src):
            iso = _one_date(m, carry)
            if not iso:
                continue
            month = int(iso[5:7])
            explicit = bool(m.group(1) or m.group(6))
            if not explicit and prev_month and month < prev_month:
                try:
                    iso = date(int(iso[:4]) + 1, month, int(iso[8:10])).isoformat()
                except ValueError:
                    pass
            if iso not in out:
                out.append(iso)
            carry = int(iso[:4])
            prev_month = int(iso[5:7])
        if out:
            break
    return out


WEEKDAY = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
RANGE_SPLIT = re.compile(r"\s*(?:至|到|~)\s*")
WEEKLY = re.compile(r"每周([一二三四五六日天])")
DAILY = re.compile(r"每天|每日")
MILESTONE = re.compile(r"转正前|转正|入职前|试用期满|结束前")
QUALITY_FORMULA = "quality-v2"
UNKNOWN_STATUS = re.compile(r"^(未知|未标注|不明|unknown|n/?a|)$", re.I)


def _period_of(extracted: dict) -> tuple[str, str]:
    blob = source_text(extracted) if extracted else ""
    year = _year_of((extracted.get("paragraphs") or []) + [blob]) if extracted else date.today().year
    m = re.search(r"(?:周期|期间|起止)[:：]?\s*([^\n]{4,40})", blob)
    bit = m.group(1) if m else blob
    found = _dates_in(bit, year)
    if len(found) >= 2:
        return found[0], found[-1]
    if found:
        return found[0], found[0]
    return "", ""


def _section_period(extracted: dict, hint: str = "") -> tuple[str, str]:
    """A weekly item ends at its section range, not the document end."""
    year = _doc_year(extracted)
    hint = hint or ""
    for t in extracted.get("tables") or []:
        heads = " ".join(str(h) for h in (t.get("headers") or []))
        if not re.search(r"起止|阶段|步骤", heads):
            continue
        for row in t.get("rows") or []:
            blob = " ".join(str(c) for c in row)
            if hint and hint not in blob:
                continue
            found = []
            for c in row:
                found.extend(_dates_in(str(c), year))
            if len(found) >= 2:
                return found[0], found[-1]
    return "", ""


def _conversion_of(extracted: dict) -> str:
    blob = source_text(extracted)
    year = _year_of((extracted.get("paragraphs") or []) + [blob])
    m = re.search(r"转正(?:日期|日)?\s*[:：]?\s*([^\s，,；;\n]{4,20})", blob)
    if m:
        got = iso_date(m.group(1), year)
        if got:
            return got
    return ""


def _norm_quarter(text: str, year: int | None = None) -> str:
    """One quarter form: 2027Q1. Ranges stay ranges: 2026Q4-2027Q1."""
    t = str(text or "").strip()
    if not t:
        return ""

    def cn(m):
        q = {"一": "1", "二": "2", "三": "3", "四": "4"}.get(m.group(2), m.group(2))
        return f"{m.group(1)}Q{q}"

    t = re.sub(r"(20\d{2})\s*年\s*([1-4一二三四])\s*季度", cn, t)
    t = re.sub(
        r"(20\d{2}Q[1-4])\s*[-–—~至到]+\s*(20\d{2}Q[1-4])",
        r"\1-\2",
        t,
    )
    t = re.sub(
        r"(20\d{2})\s*[-/]?\s*[Qq]\s*([1-4])\s*[-–—~至到]+\s*(20\d{2})\s*[-/]?\s*[Qq]\s*([1-4])",
        lambda m: f"{m.group(1)}Q{m.group(2)}-{m.group(3)}Q{m.group(4)}",
        t,
    )
    t = re.sub(r"(20\d{2})\s*[-/]?\s*[Qq]\s*([1-4])", lambda m: f"{m.group(1)}Q{m.group(2)}", t)
    t = re.sub(r"(?<!\d)[Qq]\s*([1-4])\s*(20\d{2})", lambda m: f"{m.group(2)}Q{m.group(1)}", t)
    t = re.sub(r"(20\d{2}Q[1-4])\s*[-–—~至到]+\s*(20\d{2}Q[1-4])", r"\1-\2", t)
    if year and re.fullmatch(r"[Qq]\s*[1-4]", t):
        t = f"{int(year)}Q{t[-1]}"
    return t


def parse_due(text: str, year: int | None = None, extracted: dict | None = None, section: str = "",
              target: str = "") -> dict:
    """Due date, raw text and quarter. Unparsed text never fails the row."""
    from . import require as RQ
    raw = (text or "").strip()
    out = {"due": "", "due_raw": raw, "due_show": "", "due_first": "", "due_last": ""}
    if not raw:
        return out
    extracted = extracted or {}
    start, end = _period_of(extracted) if extracted else ("", "")
    year = (int(start[:4]) if start else None) or year
    weekly = None if MILESTONE.search(raw) else (WEEKLY.search(raw) or WEEKLY.search(target or ""))
    daily = None if MILESTONE.search(raw) else (DAILY.search(raw) or DAILY.search(target or ""))
    iso_keep = re.findall(r"20\d{2}-\d{2}-\d{2}", raw)
    if iso_keep and (weekly or daily):
        due = iso_keep[-1] if len(iso_keep) > 1 else iso_keep[0]
        out.update(due=due, due_first=iso_keep[0], due_last=due, due_show=_norm_quarter(RQ.quarter_of(due)))
        return out
    listed_src = " ".join(x for x in (raw, target or "", section or "") if x)
    listed = [_shift_dec(x, extracted) for x in _dates_in(listed_src, year)] if (weekly or daily) else []
    if (weekly or daily) and listed:
        due = listed[-1]
        out.update(due=due, due_first=listed[0], due_last=due, due_show=_norm_quarter(RQ.quarter_of(due)))
        return out
    if daily:
        return out
    if weekly:
        return out
    if MILESTONE.search(raw):
        conv = _conversion_of(extracted) if extracted else ""
        if conv and "转正" in raw:
            out.update(due=conv, due_show=_norm_quarter(RQ.quarter_of(conv)))
            return out
        return out
    parts = RANGE_SPLIT.split(raw)
    if len(parts) >= 2:
        a = _dates_in(parts[0], year)
        end_year = int(a[0][:4]) if a else year
        b = _dates_in(parts[-1], end_year)
        if a and b and b[-1] < a[0] and not re.search(r"20\d{2}", parts[-1]):
            try:
                b = [date(int(b[-1][:4]) + 1, int(b[-1][5:7]), int(b[-1][8:10])).isoformat()]
            except ValueError:
                pass
        if a and b:
            end_iso = b[-1]
            if a[0][5:] > end_iso[5:] and end_iso[:4] == a[0][:4]:
                try:
                    end_iso = date(int(end_iso[:4]) + 1, int(end_iso[5:7]), int(end_iso[8:10])).isoformat()
                except ValueError:
                    pass
            end_iso = _shift_dec(end_iso, extracted)
            out.update(due=end_iso, due_first=_shift_dec(a[0], extracted), due_last=end_iso,
                       due_show=_norm_quarter(RQ.quarter_of(end_iso)))
            return out
    iso_keep = re.findall(r"20\d{2}-\d{2}-\d{2}", raw)
    if iso_keep:
        due = iso_keep[0] if (weekly or daily) else iso_keep[-1]
        out.update(due=due, due_show=_norm_quarter(RQ.quarter_of(due)))
        return out
    found = [_shift_dec(x, extracted) for x in _dates_in(raw, year)]
    if found:
        due = found[-1] if len(found) > 1 else found[0]
        out.update(due=due, due_show=_norm_quarter(RQ.quarter_of(due)))
        return out
    q = ""
    m = re.search(r"(\d{1,2})\s*月", raw)
    ym = re.match(r"(20\d{2})[-/.](\d{1,2})$", raw)
    if ym:
        q = _norm_quarter(RQ.quarter_of(f"{ym.group(1)}-{int(ym.group(2)):02d}-01"))
        out["due_show"] = f"{raw} {q}".strip()
        return out
    if m and year and not re.search(r"\d{1,2}\s*月\s*\d{1,2}", raw):
        q = _norm_quarter(RQ.quarter_of(f"{year}-{int(m.group(1)):02d}-01"))
        out["due_show"] = f"{raw} {q}".strip()
        return out
    return out


def _year_of(texts: list[str]) -> int:
    years = [int(y) for t in texts for y in YEAR_IN.findall(t or "")]
    return years[0] if years else date.today().year


def _doc_year(extracted: dict | None) -> int:
    extracted = extracted or {}
    start, _end = _period_of(extracted) if extracted else ("", "")
    if start:
        return int(start[:4])
    return _year_of((extracted.get("paragraphs") or []) + [source_text(extracted) if extracted else ""])


def source_text(extracted: dict) -> str:
    """Headings plus every table as rows. The model reads this, not a classified subset."""
    lines = ["HEADINGS:"]
    lines.extend(extracted.get("paragraphs") or [])
    for i, t in enumerate(extracted.get("tables") or [], 1):
        lines.append(f"TABLE {i}: {t.get('title') or ''}")
        lines.append(" | ".join(str(h) for h in (t.get("headers") or [])))
        for row in t.get("rows") or []:
            lines.append(" | ".join(str(c) for c in row))
    return "\n".join(lines)


def _open_deadlines(rows: list[dict], items: list[dict]) -> list[dict]:
    """Deadlines that still belong on the open plan. Done rows stay mapped, not counted twice."""
    done_iso = {r.get("due") for r in items if r.get("done") and r.get("due")}
    open_iso = {r.get("due") for r in items if not r.get("done") and r.get("due")}
    out, seen = [], set()
    for d in rows:
        iso = d.get("iso") or ""
        if not iso or iso in seen:
            continue
        if iso in done_iso and iso not in open_iso:
            continue
        seen.add(iso)
        out.append({"raw": d["raw"], "iso": iso})
    return out


def deadline_rows(extracted: dict) -> list[dict]:
    """Every table row that holds a date, with the row text kept for coverage checks."""
    year = _doc_year(extracted)
    out = []
    for i, t in enumerate(extracted.get("tables") or [], 1):
        headers = t.get("headers") or []
        for r_i, row in enumerate(t.get("rows") or [], 1):
            raw = next((c for c in row if _looks_date(c) or (parse_due(c, year, extracted).get("due") and not re.search(r"[A-Za-z]", c or ""))), "")
            if not raw:
                continue
            heads = " ".join(str(h) for h in headers)
            if re.search(r"起止", heads) and not re.search(r"截止|期限|日期|due|deadline", heads, re.I):
                continue
            parsed = parse_due(raw, year, extracted)
            item = next((c for c in row if c and not iso_date(c, year) and not _looks_date(c)), "")
            out.append({"table": i, "row": r_i, "raw": raw, "iso": parsed.get("due") or iso_date(raw, year),
                        "item": item, "text": " | ".join(row), "headers": headers})
    return out


def _model_name() -> str:
    try:
        from . import provider
        return provider.direct_model() or "studio"
    except Exception:
        return "studio"


ASK_CAP = 60
ASK_RESERVE = 0


def _track_ask(ask, calls: list):
    if ask is None:
        return None

    def wrapped(system, prompt, need, images=None):
        rec = {"n": len(calls) + 1, "need": need or "", "model": _model_name(), "error": "", "raw": ""}
        if len(calls) >= ASK_CAP:
            raise PlanPackError("ask cap reached")
        try:
            got = _call_ask(ask, system, prompt, need, images)
            rec["raw"] = got if isinstance(got, str) else json.dumps(got, ensure_ascii=False)
            return got
        except Exception as e:
            rec["error"] = str(e)
            raise
        finally:
            if rec not in calls:
                calls.append(rec)
    return wrapped


def _norm_src(text: str) -> str:
    t = re.sub(r"\s+", "", text or "")
    t = t.replace("|", "").replace("｜", "")
    t = re.sub(r"[：:]", "", t)
    return t


def _quote_in(quote: str, src: str) -> bool:
    if not quote:
        return False
    if quote in src:
        return True
    nq, ns = _norm_src(quote), _norm_src(src)
    if nq and nq in ns:
        return True
    bare = re.sub(r"^[^:：]{1,12}[:：]", "", quote).strip()
    return bool(bare) and (bare in src or _norm_src(bare) in ns)


def _repair_action(raw: dict, i: int, src: str, year: int, extracted: dict) -> tuple[dict | None, list[str]]:
    """Keep the model values. Flag a field that the source does not support. Never invent a replacement date or quarter."""
    issues = []
    due_raw = str(raw.get("due") or raw.get("due_raw") or "")
    kept_iso = ""
    for bit in (raw.get("due"), raw.get("due_raw"), due_raw):
        found = re.findall(r"20\d{2}-\d{2}-\d{2}", str(bit or ""))
        if found:
            kept_iso = found[-1] if len(found) > 1 else found[0]
            break
    parsed = parse_due(due_raw, year, extracted, section=str(raw.get("step") or raw.get("phase") or ""),
                       target=str(raw.get("target") or raw.get("evidence_quote") or ""))
    due = kept_iso or (due_raw if re.match(r"20\d{2}-\d{2}-\d{2}$", due_raw) else (parsed.get("due") or ""))
    span = " ".join(str(raw.get(k) or "") for k in ("due", "due_raw", "target", "evidence_quote"))
    span_dates = re.findall(r"20\d{2}-\d{2}-\d{2}", span)
    if len(span_dates) >= 2 and (RANGE_SPLIT.search(span) or WEEKLY.search(span) or DAILY.search(span)):
        due = span_dates[-1]
        parsed = parse_due(span, year, extracted, section=str(raw.get("step") or raw.get("phase") or ""),
                           target=str(raw.get("target") or ""))
        if parsed.get("due"):
            due = parsed.get("due") or due
    if not due:
        for bit in (raw.get("target"), raw.get("evidence_quote")):
            found = re.findall(r"20\d{2}-\d{2}-\d{2}", str(bit or ""))
            if len(found) == 1 and found[0] in src:
                due = found[0]
                break
    if not due and not WEEKLY.search(due_raw):
        again = parse_due(due_raw or str(raw.get("target") or ""), year, extracted,
                          section=str(raw.get("step") or raw.get("phase") or ""),
                          target=str(raw.get("target") or raw.get("evidence_quote") or ""))
        due = again.get("due") or due
        if again.get("due"):
            parsed = again
    if due and due not in src and due_raw not in src and not (WEEKLY.search(due_raw) or DAILY.search(due_raw)):
        issues.append(f"action {i} due {due} is not in the source; ask again, do not replace")
    quote = str(raw.get("evidence_quote") or raw.get("quote") or "")
    evidence = str(raw.get("evidence") or "")
    if not quote.strip():
        issues.append(f"action {i} blank proof")
    elif quote and _section_only_quote(quote, extracted):
        issues.append(f"action {i} proof is a section name, need the row quote")
    elif evidence and not _quote_in(quote, src):
        issues.append(f"action {i} evidence without a source quote")
    status = str(raw.get("status") or "")
    status_quote = str(raw.get("status_quote") or "")
    kind = _status_kind(status)
    unknown = bool(UNKNOWN_STATUS.match(status.strip())) or status.strip() in ("未知", "未标注")
    section_done = _section_supports_done(extracted, str(raw.get("item") or ""), str(raw.get("action") or ""))
    quote_ok = bool(status_quote) and (_quote_in(status_quote, src) or section_done)
    if unknown:
        issues.append(f"action {i} status is not one of done, partial, not_started, conditional")
    elif kind == "done" and not quote_ok:
        issues.append(f"action {i} done without a source quote")
    elif status_quote and not _quote_in(status_quote, src) and not section_done:
        issues.append(f"action {i} status quote is not in the source")
    quote_done = quote_ok and (_is_done_status(status_quote) or section_done)
    done = kind == "done"
    if kind in ("partial", "not_started", "conditional") or NOT_DONE.search(status) or "完成后" in status:
        done = False
    if (CONDITIONAL.search(status) or CONDITIONAL.search(status_quote)
            or CONDITIONAL.search(str(raw.get("action") or "")) or CONDITIONAL.search(quote)):
        done = False
        kind = "conditional"
    if kind == "done" and not quote_done:
        issues.append(f"action {i} done is not supported; ask again, do not downgrade")
    item = str(raw.get("item") or raw.get("action") or "").strip()
    if not item:
        issues.append(f"action {i} has no item")
        return None, issues
    row = {
        "id": str(raw.get("id") or f"P{i:02d}"),
        "step": str(raw.get("step") or ""),
        "phase": str(raw.get("step") or raw.get("phase") or ""),
        "item": item,
        "action": str(raw.get("action") or item),
        "target": str(raw.get("target") or item),
        "due": due,
        "due_raw": due_raw,
        "due_show": _due_show_of(raw, parsed, due, due_raw, year),
        "due_first": parsed.get("due_first") or "",
        "due_last": parsed.get("due_last") or "",
        "status": status or kind,
        "status_kind": kind if not done else "done",
        "evidence": evidence,
        "evidence_quote": quote,
        "owner": str(raw.get("owner") or ""),
        "capability": str(raw.get("capability") or ""),
        "done": done,
        "done_on": due if done else "",
        "result": ("已完成" if done and str(status or "").strip().lower() in ("done", "已完成", "已通过", "")
                   else (status if done else "")),
    }
    return row, issues


def _month_only(text: str) -> bool:
    t = str(text or "").strip()
    if re.match(r"20\d{2}[-/.]\d{1,2}$", t):
        return True
    return bool(re.search(r"\d{1,2}\s*月", t) and not re.search(r"\d{1,2}\s*月\s*\d{1,2}", t))


def _row_year(raw: dict, due: str, due_raw: str) -> int | None:
    for bit in (due, due_raw, raw.get("due"), raw.get("due_raw"), raw.get("start"),
                raw.get("evidence_quote"), raw.get("target")):
        m = re.search(r"(20\d{2})", str(bit or ""))
        if m:
            return int(m.group(1))
    return None


def _month_num(text: str) -> int:
    m = re.search(r"(\d{1,2})\s*月", text or "")
    if m:
        return int(m.group(1))
    m = re.search(r"20\d{2}[-/.](\d{1,2})(?!\d)", text or "")
    return int(m.group(1)) if m else 0


def _due_show_of(raw: dict, parsed: dict, due: str, due_raw: str, year: int | None = None) -> str:
    """Keep a model quarter only when the source supports a date. Never invent one for 转正前."""
    explicit = _row_year(raw, due, due_raw)
    if due and re.match(r"20\d{2}", due):
        year = int(due[:4])
    elif explicit:
        year = explicit
    model_q = _norm_quarter(str(raw.get("quarter") or "").strip(), year)
    parsed_show = _norm_quarter(str(parsed.get("due_show") or ""), year)
    if MILESTONE.search(due_raw or "") and "转正" in (due_raw or "") and not due:
        return ""
    if due:
        from . import require as RQ
        filled = _norm_quarter(RQ.quarter_of(due), year)
        if model_q and re.search(r"20\d{2}Q[1-4]", model_q) and model_q[:4] == str(due)[:4]:
            return model_q
        if filled:
            return filled
    if explicit and _month_only(due_raw):
        from . import require as RQ
        month = _month_num(due_raw) or _month_num(str(raw.get("start") or ""))
        if month:
            return _norm_quarter(RQ.quarter_of(f"{explicit}-{month:02d}-01"))
    if model_q and re.search(r"20\d{2}Q[1-4]", model_q):
        return model_q
    if due:
        from . import require as RQ
        filled = _norm_quarter(RQ.quarter_of(due), year)
        if filled:
            return filled
    if _month_only(due_raw):
        q = parsed_show
        if q and due_raw and due_raw not in q:
            return f"{due_raw} {q}".strip()
        return q or due_raw
    if due or _month_only(due_raw):
        return parsed_show
    return ""


def _plan_of(items: list[dict], extracted: dict) -> dict:
    src = source_text(extracted)
    year = _doc_year(extracted)
    used = set()
    n = 1
    for row in items:
        rid = str(row.get("id") or "")
        if re.fullmatch(r"P\d{2}", rid) and rid not in used:
            used.add(rid)
            continue
        while f"P{n:02d}" in used:
            n += 1
        row["id"] = f"P{n:02d}"
        used.add(row["id"])
        n += 1
    items.sort(key=lambda r: int(re.sub(r"\D", "", str(r.get("id") or "0")) or 0))
    # IDs are assigned only here, before any slide is filled.
    people = _people(extracted)
    steps = list(dict.fromkeys(r["step"] for r in items if r.get("step")))
    return {
        "year": year,
        "people": people,
        "goals": [],
        "phases": [{"name": s, "start": "", "end": "", "focus": "", "step": s} for s in steps],
        "steps": steps,
        "items": items,
        "done": [r for r in items if r.get("done")],
        "scenarios": [],
        "support": [f"{p['role']} {p['name']}" for p in people if p["role"] in ("导师", "主管", "mentor", "manager")],
        "source_deadlines": _open_deadlines(deadline_rows(extracted), items),
        "paragraphs": extracted.get("paragraphs") or [],
        "title": next((p for p in extracted.get("paragraphs") or [] if "计划" in p or "plan" in p.lower()), "计划"),
        "source": src,
    }


def _plain_head(text: str) -> str:
    t = str(text or "").strip()
    t = re.sub(r"^[\[【(（]+|[\]】)）]+$", "", t)
    t = re.sub(r"^[一二三四五六七八九十\d]+[、.．]\s*", "", t)
    return t.strip(" ：:.-")


def _section_only_quote(quote: str, extracted: dict) -> bool:
    t = str(quote or "").strip()
    if not t:
        return False
    if re.search(r"本文档|这份计划|文档描述|计划全文|如下表", t):
        return True
    heads = {str(p).strip() for p in extracted.get("paragraphs") or [] if _short_head(str(p))}
    for table in extracted.get("tables") or []:
        title = str(table.get("title") or "").strip()
        if title:
            heads.add(title)
        heads.add(_section_of(extracted, table))
    plain = {_plain_head(h) for h in heads if h}
    return t in heads or _plain_head(t) in plain


def _section_supports_done(extracted: dict, item: str, action: str) -> bool:
    needle = (item or action or "").strip()
    if not needle:
        return False
    for table in extracted.get("tables") or []:
        section = _section_of(extracted, table) + " " + str(table.get("title") or "")
        if not re.search(r"已完成|已经完成", section):
            continue
        for row in table.get("rows") or []:
            blob = " ".join(str(c) for c in row)
            if needle in blob:
                return True
    blob = source_text(extracted)
    return bool(re.search(r"已完成|已经完成", blob) and needle in blob and re.search(
        r"(已完成|已经完成)[^\n]{0,40}" + re.escape(needle), blob))


def _cover_gaps(items: list[dict], extracted: dict) -> tuple[list[dict], list[str]]:
    """Flag source deadline rows the model left uncovered. Do not invent replacement rows."""
    covered = " ".join(f"{r['item']} {r['action']} {r['due']} {r['due_raw']} {r.get('evidence_quote')}" for r in items)
    gaps = []
    for d in deadline_rows(extracted):
        needle = d["item"] or d["raw"]
        if needle and needle not in covered and d["iso"] not in covered and d["raw"] not in covered:
            gaps.append(d)
    return items, [f"deadline row not mapped: {d['text'][:40]}" for d in gaps]


def validate_actions(got: dict | None, extracted: dict) -> tuple[dict | None, list[str]]:
    """Keep every usable action. Repair or flag bad fields. Never drop the whole list for content issues."""
    issues = []
    if not isinstance(got, dict):
        return None, ["not an object"]
    rows = got.get("actions") if isinstance(got.get("actions"), list) else None
    if not rows:
        return None, ["missing actions"]
    src = source_text(extracted)
    year = _doc_year(extracted)
    items = []
    for i, raw in enumerate(rows, 1):
        if not isinstance(raw, dict):
            issues.append(f"action {i} is not an object")
            continue
        if _is_heading(str(raw.get("item") or ""), extracted, row=raw) or _phase_row(raw):
            issues.append(f"section heading is not an action: {raw.get('item')}")
            continue
        row, bad = _repair_action(raw, i, src, year, extracted)
        issues.extend(bad)
        if row:
            items.append(row)
    if not items:
        return None, issues or ["missing actions"]
    uniq = []
    merges = []
    for row in items:
        twin = next((u for u in uniq if _near_act(u, row) or (_norm_act(u) and _norm_act(u) == _norm_act(row))), None)
        if twin is not None:
            kept = _keep_done(twin, row)
            if twin.get("id") and not kept.get("id"):
                kept["id"] = twin["id"]
            merges.append({"kept": twin.get("id") or twin.get("item"), "dropped": row.get("id") or row.get("item"),
                           "item": row.get("item") or ""})
            uniq[uniq.index(twin)] = kept
            continue
        uniq.append(row)
    items = uniq
    items, gaps = _cover_gaps(items, extracted)
    issues.extend(gaps)
    plan = _plan_of(items, extracted)
    plan["merges"] = merges
    return plan, issues


def _short_head(text: str) -> bool:
    t = str(text or "").strip()
    return bool(t) and (len(t) <= 24 or bool(re.match(r"^[一二三四五六七八九十\d]+[、.]", t)))


def _section_of(extracted: dict, table: dict) -> str:
    title = str(table.get("title") or "").strip()
    if _short_head(title):
        return title
    last = ""
    for p in extracted.get("paragraphs") or []:
        t = str(p).strip()
        if t == title:
            break
        if _short_head(t):
            last = t
    return last or title[:24]


def _outline(extracted: dict) -> str:
    heads = []
    for p in extracted.get("paragraphs") or []:
        t = str(p).strip()
        if _short_head(t):
            heads.append(t)
    for i, t in enumerate(extracted.get("tables") or [], 1):
        title = _section_of(extracted, t)
        if title:
            heads.append(f"{i}. {title}")
    return "OUTLINE:\n" + "\n".join(f"- {h}" for h in heads[:24])


def _table_chunk(extracted: dict, table: dict, n: int) -> str:
    section = _section_of(extracted, table)
    lines = [_outline(extracted), f"SECTION: {section}", f"TABLE {n}: {section}"]
    lines.append(" | ".join(str(h) for h in (table.get("headers") or [])))
    for row in table.get("rows") or []:
        lines.append(" | ".join(str(c) for c in row))
    return "\n".join(lines)


def _norm_phrase(text: str) -> str:
    t = re.sub(r"\s+", "", str(text or ""))
    t = re.sub(r"[，,。．.；;、:：]", "", t)
    t = re.sub(r"^(完成|进行|开展|参加)", "", t)
    return t


def _norm_act(row: dict) -> str:
    return _norm_phrase(row.get("item") or "") + "|" + _norm_phrase(row.get("action") or "")


def _phase_row(raw: dict) -> bool:
    item = str(raw.get("item") or "").strip()
    action = str(raw.get("action") or "").strip()
    due = str(raw.get("due") or raw.get("due_raw") or "").strip()
    if re.match(r"^第?[一二三四五六七八九十\d]+阶段", item) and (not action or action == item):
        return True
    if item and item == str(raw.get("step") or "") and not due and (not action or action == item):
        return True
    return False


def _course_total(row: dict) -> str:
    blob = " ".join(str(row.get(k) or "") for k in ("item", "action", "target", "evidence_quote"))
    if not re.search(r"课", blob):
        return ""
    m = re.search(r"(\d{2,6})\s*门", blob)
    return m.group(1) if m else ""


def _near_act(a: dict, b: dict) -> bool:
    da, db = str(a.get("due") or ""), str(b.get("due") or "")
    if da and db and da != db:
        return False
    ta, tb = _norm_phrase(a.get("target") or ""), _norm_phrase(b.get("target") or "")
    if ta and tb and ta != tb:
        return False
    ia, ib = _norm_phrase(a.get("item") or ""), _norm_phrase(b.get("item") or "")
    aa, ab = _norm_phrase(a.get("action") or ia), _norm_phrase(b.get("action") or ib)
    ca, cb = _course_total(a), _course_total(b)
    if ca and ca == cb:
        return True
    if aa and ab and (aa == ab or _similar(aa, ab) >= 0.72):
        return True
    if _similar(ia, ib) >= 0.72 and _similar(aa, ab) >= 0.72:
        return True
    if ia and ib and (ia in ib or ib in ia) and _similar(aa, ab) >= 0.72:
        short, long = (ia, ib) if len(ia) <= len(ib) else (ib, ia)
        if short and long and len(short) / max(1, len(long)) >= 0.8:
            return True
    return False


def _keep_done(old: dict, new: dict) -> dict:
    old_done = str(old.get("status") or "") in ("done", "已完成", "已通过") or bool(old.get("done"))
    new_done = str(new.get("status") or "") in ("done", "已完成", "已通过") or bool(new.get("done"))
    if old_done and not new_done:
        return old
    if new_done and not old_done:
        return new
    return new


def _is_heading(text: str, extracted: dict, named: list[str] | None = None, row: dict | None = None) -> bool:
    t = str(text or "").strip()
    if not t:
        return False
    if row:
        action = str(row.get("action") or "").strip()
        due = str(row.get("due") or "").strip()
        heading_para = any(t == str(p).strip() for p in extracted.get("paragraphs") or [])
        period_head = t.startswith(("周期", "说明", "新人"))
        if heading_para and (not action or action == t):
            return True
        if (due or action) and not (heading_para and period_head and not action):
            return False
    if t in ("每月都做",) or (named and t in named):
        return True
    for p in extracted.get("paragraphs") or []:
        if t == str(p).strip() and (len(t) <= 40 or re.match(r"^[一二三四五六七八九十\d]+[、.]", t)
                                    or t.startswith(("周期", "说明", "新人"))):
            return True
    return bool(re.match(r"^[一二三四五六七八九十\d]+[、.]", t) and len(t) <= 40)


def _near_step(step: str, named: list[str]) -> str:
    if not named:
        return step
    if step in named:
        return step
    for name in named:
        if name and (name in step or step in name):
            return name
    return ""


def ask_actions(extracted: dict, request: str, ask, log=lambda t: None) -> tuple[dict | None, list[str]]:
    """Ask per source table so a long document does not truncate. Merge, then validate."""
    from . import ask_schema
    tables = extracted.get("tables") or []
    para = _outline(extracted) + "\nPARAGRAPHS:\n" + "\n".join(extracted.get("paragraphs") or [])
    chunks = ([para] if (extracted.get("paragraphs") or []) else []) + [_table_chunk(extracted, t, i) for i, t in enumerate(tables, 1)]
    if not chunks:
        chunks = [source_text(extracted)]
    merged = []
    issues = []
    id_offset = 0
    for i, chunk in enumerate(chunks, 1):
        prompt = (
            "User request:\n" + (request or "") + "\n\nSource document:\n" + chunk
            + f"\nIDs are global. Start this chunk at P{id_offset + 1:02d}. Do not restart at P01.\n"
            + "A dated work row is an action. A phase heading is not an action unless that row is itself a dated work item with its own action.\n"
            + "Do not turn every phase row into an action.\n"
            + "Each step must be one of the named steps in the request.\n"
            + ask_schema.prompt_of("actions")
        )
        try:
            raw = _call_ask(ask, EXTRACT_SYSTEM, prompt, "actions")
        except Exception as e:
            issues.append(f"table {i} ask failed: {e}")
            continue
        got = raw
        if isinstance(raw, str):
            try:
                got = ask_schema.read(raw)
            except Exception:
                got = _as_obj(raw)
        obj = ask_schema.unwrap(got, "actions")
        rows = obj.get("actions") if isinstance(obj, dict) else (obj if isinstance(obj, list) else None)
        if not isinstance(rows, list):
            issues.append(f"table {i} missing actions")
            continue
        merged.extend(rows)
        id_offset += len([r for r in rows if isinstance(r, dict)])
    seen = set()
    uniq = []
    merges = []
    named = []
    try:
        from . import require as RQ
        named = [s for s in (RQ.parse(request).get("named") or []) if s]
    except Exception:
        named = []
    for row in merged:
        if not isinstance(row, dict):
            continue
        if _is_heading(str(row.get("item") or ""), extracted, named, row):
            issues.append(f"section heading is not an action: {row.get('item')}")
            continue
        key = _norm_act(row) or str(row.get("item") or "")
        twin = next((u for u in uniq if _near_act(u, row) or (_norm_act(u) and _norm_act(u) == key)), None)
        if twin is not None:
            kept = _keep_done(twin, row)
            merges.append({"kept": twin.get("id") or twin.get("item"), "dropped": row.get("id") or row.get("item"),
                           "item": row.get("item") or ""})
            uniq[uniq.index(twin)] = kept
            continue
        if key:
            seen.add(key)
        step = str(row.get("step") or "")
        if named and step and step not in named:
            issues.append(f"step {step} is not one of the named steps")
        uniq.append(row)
    dated = []
    for d in deadline_rows(extracted):
        needle = d.get("item") or d.get("raw") or ""
        blob = " ".join(f"{r.get('item')} {r.get('action')} {r.get('due')} {r.get('evidence_quote')}" for r in uniq)
        if needle and needle not in blob and (d.get("iso") or "") not in blob and (d.get("raw") or "") not in blob:
            dated.append(d)
            issues.append(f"dated source row dropped: {str(d.get('text') or needle)[:40]}")
    merged = uniq
    if not merged:
        return None, issues or ["missing actions"]
    plan, bad = validate_actions({"actions": merged}, extracted)
    failing = [x for x in (bad + [x for x in issues if x.startswith("dated source row") or "named steps" in x])
               if not x.startswith("deadline row not mapped")]
    if plan and failing:
        rows_all = [r for r in merged if isinstance(r, dict)]
        chunks = [rows_all[i:i + 12] for i in range(0, len(rows_all), 12)] or [rows_all]
        try:
            by = {str(r.get("item") or ""): r for r in rows_all}
            src_doc = source_text(extracted)
            for chunk in chunks:
                chunk_blob = json.dumps(chunk, ensure_ascii=False)
                chunk_issues = [x for x in failing if any(
                    str(r.get("item") or "") and str(r.get("item") or "") in x for r in chunk
                ) or any(str(r.get("id") or "") and str(r.get("id") or "") in x for r in chunk)]
                if not chunk_issues:
                    chunk_issues = [x for x in failing if x in chunk_blob or any(
                        tok and tok in x for r in chunk for tok in (str(r.get("item") or ""), str(r.get("due") or ""))
                    )]
                if not chunk_issues:
                    chunk_issues = [x for x in failing if re.search(r"action \d+|blank proof|named steps|dated source", x)]
                if not chunk_issues:
                    continue
                retry = (
                    "Fix only these failing actions. Keep every other action as it was. "
                    "Return JSON with an actions array of the repaired rows only.\n"
                    "User request:\n" + (request or "") + "\n\nSource document:\n" + src_doc + "\n"
                    "Issues:\n" + "\n".join(f"- {x}" for x in chunk_issues) + "\n"
                    "Failing actions:\n" + chunk_blob
                    + "\n" + ask_schema.prompt_of("actions")
                )
                raw = _call_ask(ask, EXTRACT_SYSTEM, retry, "actions")
                got = raw
                if isinstance(raw, str):
                    try:
                        got = ask_schema.read(raw)
                    except Exception:
                        got = _as_obj(raw)
                obj = ask_schema.unwrap(got, "actions")
                rows = obj.get("actions") if isinstance(obj, dict) else (obj if isinstance(obj, list) else None)
                if isinstance(rows, list) and rows:
                    for r in rows:
                        if isinstance(r, dict) and r.get("item"):
                            key = str(r["item"])
                            by[key] = _keep_done(by[key], r) if key in by else r
            merged = list(by.values())
            plan, bad = validate_actions({"actions": merged}, extracted)
        except Exception as e:
            issues.append(f"content retry failed: {e}")
    if not plan:
        return None, issues + bad
    plan["merges"] = list(merges) + list(plan.get("merges") or [])
    return plan, issues + [x for x in bad if x]


def make_plan(extracted: dict, request: str = "", ask=None, log=lambda t: None) -> tuple[dict, dict]:
    """Model reads the whole source. Rules fill only source rows with zero model coverage."""
    if ask is not None:
        plan, issues = ask_actions(extracted, request, ask, log)
        if plan:
            log("计划行动已从全文核对")
            return plan, {"extract": "model", "ok": True, "issues": issues}
        log("RULES FALLBACK: model extract failed: " + "; ".join(issues[:8]))
        plan = build_plan(extracted)
        plan["source"] = source_text(extracted)
        return plan, {"extract": "rules-fallback", "ok": False, "issues": issues or ["rules fallback"]}
    log("RULES FALLBACK: no model for extract")
    plan = build_plan(extracted)
    plan["source"] = source_text(extracted)
    return plan, {"extract": "rules-fallback", "ok": False, "issues": ["rules fallback"]}


def extract_docx(blob: bytes) -> dict:
    """Paragraphs and tables of a docx. Rules only."""
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = Document(io.BytesIO(blob))
    paras, tables, pending = [], [], ""
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:p"):
            t = Paragraph(el, d).text.strip()
            if t:
                paras.append(t)
                pending = t
        elif el.tag == qn("w:tbl"):
            rows = []
            for r in Table(el, d).rows:
                cells, last = [], None
                for c in r.cells:
                    if c._tc is not last:
                        cells.append(c.text.replace("\n", " ").strip())
                    last = c._tc
                if any(cells):
                    rows.append(cells)
            if rows:
                tables.append({"title": pending, "headers": rows[0], "rows": rows[1:]})
    return {"paragraphs": paras, "tables": tables, "text": "\n".join(paras)}


def _looks_date(text: str) -> bool:
    t = (text or "").strip()
    return bool(t) and (bool(DATE_ONLY.match(t.replace(" ", ""))) or bool(iso_date(t)))


NOT_DONE = re.compile(r"部分完成|未完成|待完成|完成后|未开始|未通过")
STATUS_ENUM = {
    "done": "done", "已完成": "done", "已通过": "done", "完成": "done",
    "partial": "partial", "部分完成": "partial",
    "not_started": "not_started", "未开始": "not_started", "未完成": "not_started", "待完成": "not_started",
    "conditional": "conditional",
}


def _status_kind(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return "not_started"
    if t in STATUS_ENUM:
        return STATUS_ENUM[t]
    if CONDITIONAL.search(t) or "完成后" in t:
        return "conditional"
    if NOT_DONE.search(t) or re.search(r"未|待", t):
        return "not_started" if "部分" not in t else "partial"
    if t in ("done",) or t in ("已完成", "已通过"):
        return "done"
    return "not_started"


def _is_done_status(text: str) -> bool:
    t = (text or "").strip()
    if not t or "标准" in t or "目标" in t or CONDITIONAL.search(t) or NOT_DONE.search(t) or "完成后" in t:
        return False
    if _status_kind(t) == "done":
        return True
    return bool(DONE_WORD.search(t)) and not re.search(r"未|不|待", t)


def _kind_of(table: dict) -> str:
    headers = [str(h or "") for h in (table.get("headers") or [])]
    title = table.get("title") or ""
    heads = " ".join(headers)
    blob = heads + " " + title
    # Headers decide first. A date column is a date, never an action list.
    if re.search(r"已完成|完成日|done work|completed", blob, re.I) and not re.search(r"完成标准", heads):
        return "done"
    if re.search(r"考试|考核|及格|exam", heads, re.I):
        return "exam"
    if re.search(r"课程|学时|培训|course|training", heads, re.I):
        return "course"
    if re.search(r"完成标准|验收|证据|criteria", heads, re.I):
        return "criteria"
    if re.search(r"阶段|起止|phase", heads, re.I):
        return "phase"
    if re.search(r"步骤|step", heads, re.I) and not re.search(r"截止|期限", heads):
        return "step"
    if re.search(r"截止|期限|deadline|due", heads, re.I):
        return "deadline"
    if re.search(r"目标|能力|衡量|goal|capability", heads, re.I):
        return "goal"
    # Title only when headers are mute. Dates in a title still do not make actions.
    if re.search(r"已完成|完成日", title) and not re.search(r"完成标准", title):
        return "done"
    if re.search(r"考试|考核", title):
        return "exam"
    if re.search(r"课程|培训", title):
        return "course"
    if re.search(r"阶段", title):
        return "phase"
    if re.search(r"步骤", title):
        return "step"
    if PLAN_HEAD.search(heads):
        return "other"
    return "other"


def looks_like_plan(extracted: dict) -> bool:
    tables = extracted.get("tables") or []
    if not tables:
        return False
    year = _year_of(extracted.get("paragraphs") or [])
    dated = sum(1 for t in tables for r in (t.get("rows") or []) for c in r if iso_date(c, year))
    hits = sum(1 for t in tables if PLAN_HEAD.search(" ".join(t.get("headers") or []) + " " + (t.get("title") or "")))
    kinds = {_kind_of(t) for t in tables}
    return dated >= 1 or hits >= 1 or len(kinds - {"other"}) >= 1 or len(tables) >= 2


def slide_count(blob: bytes) -> int:
    from pptx import Presentation
    try:
        return len(Presentation(io.BytesIO(blob)).slides)
    except Exception:
        return 0


def fits(sample_blob: bytes, papers: list[tuple[str, bytes]], request: str = "", kind: str = "deck") -> bool:
    """True when SAME MODE should build a plan pack rather than fill the sample slot by slot."""
    if kind != "deck" or slide_count(sample_blob) != 2:
        return False
    docs = [(n, b) for n, b in papers if n.lower().endswith(".docx")]
    if not docs:
        return False
    plans = []
    for name, blob in docs:
        try:
            got = extract_docx(blob)
        except Exception:
            continue
        if looks_like_plan(got):
            plans.append(got)
    if not plans:
        return False
    return True  # a 2-slide template plus a scattered plan docx is this scenario


def paper_files(folder: Path, project: dict) -> list[tuple[str, bytes]]:
    out = []
    for f in project.get("files") or []:
        if f.get("role") == "sample":
            continue
        ext = Path(f["name"]).suffix.lower()
        path = folder / "files" / f"{f['id']}{ext if ext != '.txt' else '.orig'}"
        if path.is_file():
            out.append((f["name"], path.read_bytes()))
    return out


# ------------------------------------------------------------------ plan rows (deterministic)

def _col(headers: list[str], *needles: str) -> int:
    for i, h in enumerate(headers):
        if any(n.lower() in (h or "").lower() for n in needles):
            return i
    return -1


def _header_map(headers: list[str]) -> dict[str, int]:
    """Map each column to a meaning. First unused header that matches wins."""
    used, out = set(), {}
    for key, needles in HEADER_MEANING:
        for i, h in enumerate(headers):
            if i in used:
                continue
            low = (h or "").lower()
            if any(n.lower() in low for n in needles):
                out[key] = i
                used.add(i)
                break
    return out


def _item_of(row: list[str], headers: list[str], prefer: int) -> str:
    """The item name. A date cell is never the action."""
    if 0 <= prefer < len(row) and row[prefer].strip() and not _looks_date(row[prefer]):
        return row[prefer].strip()
    for i, cell in enumerate(row):
        t = (cell or "").strip()
        if not t or _looks_date(t):
            continue
        head = headers[i] if i < len(headers) else ""
        if re.search(r"截止|期限|日期|due|date", head, re.I):
            continue
        return t
    return ""


def _cell(row: list[str], i: int) -> str:
    return row[i].strip() if 0 <= i < len(row) else ""


JOB_WORD = re.compile(r"学员|工程师|经理|主管岗|岗位|站点|开发|测试|产品|客户经理|专员")


def _people(extracted: dict, ask=None) -> list[dict]:
    """Tag person, customer and organization names. A job title is a role, never a person."""
    found, seen = [], set()
    blob = source_text(extracted) if extracted else ""
    labels = {"新人": "新人", "姓名": "新人", "岗位": "岗位", "导师": "导师", "主管": "主管",
              "学员": "新人", "name": "name", "role": "role", "mentor": "mentor", "manager": "manager",
              "客户": "客户"}
    if ask is not None:
        from . import ask_schema
        chunks = [blob[i:i + 3500] for i in range(0, max(len(blob), 1), 3500)] or [blob]
        for chunk in chunks:
            prompt = (
                "Tag person names, customer names and organization names in this plan. "
                "Do not tag job titles or business terms. kind is person, customer or org.\n"
                + chunk + "\n" + ask_schema.prompt_of("people")
            )
            try:
                raw = _call_ask(ask, SYSTEM, prompt, "people")
                rows = raw.get("people") if isinstance(raw, dict) else None
                if isinstance(rows, list):
                    for row in rows:
                        if not isinstance(row, dict):
                            continue
                        name = str(row.get("name") or "").strip()
                        role = str(row.get("role") or "").strip()
                        kind = str(row.get("kind") or "person")
                        if not name or JOB_WORD.search(name) or name == role:
                            continue
                        if kind not in ("org", "customer") and _course_code(name, blob):
                            continue
                        if re.search(r"[部组科室]$", name) and (row.get("kind") or "person") != "customer":
                            continue
                        key = (role, name)
                        if key in seen:
                            continue
                        seen.add(key)
                        tagged = labels.get(role, role) if role else ""
                        found.append({"role": tagged, "name": name, "kind": row.get("kind") or "person"})
            except Exception:
                pass
    for m in ROLE_LINE.finditer(blob):
        role, name = m.group(1), m.group(2)
        if role in ("岗位", "role") or JOB_WORD.search(name) or _course_code(name, blob):
            if role in ("岗位", "role"):
                found.append({"role": "岗位", "name": "岗位"})
            continue
        key = (role, name)
        if key in seen:
            continue
        seen.add(key)
        found.append({"role": labels.get(role, role), "name": name})
    for m in re.finditer(r"(客户|单位|公司|组织)\s*[:：]\s*([^\s，,；;]+)", blob):
        kind, name = m.group(1), m.group(2)
        role = "客户" if kind == "客户" else "组织"
        if name and (role, name) not in seen and not any(p.get("name") == name for p in found):
            if re.search(r"[部组科室]$", name) and kind != "客户":
                continue
            seen.add((role, name))
            found.append({"role": role, "name": name, "kind": "customer" if kind == "客户" else "org"})
    return found


def _phase_of(due: str, phases: list[dict]) -> str:
    if not due:
        return phases[0]["name"] if phases else ""
    for p in phases:
        if p.get("start") and p.get("end") and p["start"] <= due <= p["end"]:
            return p["name"]
    return phases[-1]["name"] if phases else ""


def _capability_of(item: str, goals: list[dict]) -> str:
    for g in goals:
        cap, goal = g.get("capability") or "", g.get("goal") or ""
        if cap and (cap in item or item in cap or any(w and w in item for w in (cap, goal) if len(w) >= 2)):
            return cap
    keys = (("安全", "安全作业"), ("巡检", "设备巡检"), ("故障", "故障处理"), ("客户", "客户沟通"),
            ("备件", "设备巡检"), ("答辩", "客户沟通"), ("跟站", "设备巡检"))
    for needle, cap in keys:
        if needle in item:
            return cap
    return goals[0]["capability"] if goals else ""


def build_plan(extracted: dict) -> dict:
    """Join the scattered tables into one list of plan rows with stable IDs."""
    year = _year_of(extracted.get("paragraphs") or [])
    tables = extracted.get("tables") or []
    goals, phases, deadlines, criteria, courses, exams, done, steps = [], [], [], {}, [], [], [], []
    source_deadlines = []

    for t in tables:
        kind, headers, rows = _kind_of(t), t.get("headers") or [], t.get("rows") or []
        if kind == "goal":
            ic, ig, im = _col(headers, "能力", "capability"), _col(headers, "目标", "goal"), _col(headers, "衡量", "measure")
            for r in rows:
                goals.append({"capability": _cell(r, ic if ic >= 0 else 0), "goal": _cell(r, ig if ig >= 0 else 1),
                              "measure": _cell(r, im if im >= 0 else 2)})
        elif kind == "phase":
            ins, ir, iw = _col(headers, "阶段", "phase"), _col(headers, "起止", "时间", "when"), _col(headers, "重点", "focus")
            ist = _col(headers, "步骤", "step")
            iac = _col(headers, "行动", "action")
            for r in rows:
                span = _cell(r, ir if ir >= 0 else 1)
                if _looks_date(_cell(r, 0)) and not iso_date(span, year):
                    span = _cell(r, 0)
                parts = re.split(r"\s*(?:至|到|~)\s*", span)
                start = iso_date(parts[0], year) if parts else ""
                end = iso_date(parts[-1], year) if len(parts) > 1 else start
                name = _cell(r, ins if ins >= 0 else 0)
                if _looks_date(name):
                    name = _item_of(r, headers, ins if ins >= 0 else 0) or name
                step = _cell(r, ist) if ist >= 0 else ""
                phases.append({"name": name, "start": start, "end": end,
                               "focus": _cell(r, iw if iw >= 0 else 2), "step": step,
                               "action": _cell(r, iac) if iac >= 0 else ""})
                if step:
                    steps.append(step)
        elif kind == "step":
            ist, ii, idu = _col(headers, "步骤", "step"), _col(headers, "事项", "item", "工作"), _col(headers, "截止", "日期", "due")
            for r in rows:
                step = _cell(r, ist if ist >= 0 else 0)
                if step and not _looks_date(step):
                    steps.append(step)
                item = _item_of(r, headers, ii if ii >= 0 else 1)
                raw = _cell(r, idu) if idu >= 0 else ""
                if item:
                    deadlines.append({"item": item, "due": iso_date(raw, year), "due_raw": raw, "owner": "",
                                      "action": step, "phase": "", "status": ""})
                    if raw and iso_date(raw, year):
                        source_deadlines.append(raw)
        elif kind == "deadline":
            ii, idu, io_ = _col(headers, "事项", "item", "工作"), _col(headers, "截止", "期限", "日期", "due"), _col(headers, "负责", "owner")
            iac, ist, iph = _col(headers, "行动", "action"), _col(headers, "步骤", "step"), _col(headers, "阶段", "phase")
            for r in rows:
                raw = _cell(r, idu if idu >= 0 else 1)
                if not iso_date(raw, year):
                    raw = next((c for c in r if iso_date(c, year)), raw)
                due = iso_date(raw, year)
                item = _item_of(r, headers, ii if ii >= 0 else 0)
                if not item:
                    continue
                if raw and due:
                    source_deadlines.append(raw)
                deadlines.append({"item": item, "due": due, "due_raw": raw if due else "",
                                  "owner": _cell(r, io_ if io_ >= 0 else 2) if io_ >= 0 else "",
                                  "action": _cell(r, iac) if iac >= 0 else "",
                                  "phase": _cell(r, iph) if iph >= 0 else "",
                                  "status": ""})
        elif kind == "criteria":
            ii, ic, ie = _col(headers, "事项", "item"), _col(headers, "标准", "criteria"), _col(headers, "证据", "evidence")
            for r in rows:
                name = _item_of(r, headers, ii if ii >= 0 else 0)
                if name:
                    criteria[name] = {"target": _cell(r, ic if ic >= 0 else 1),
                                      "evidence": _cell(r, ie if ie >= 0 else 2)}
        elif kind == "course":
            ii, ih, idu = _col(headers, "课程", "course"), _col(headers, "学时", "hours"), _col(headers, "截止", "日期", "due")
            istatus = _col(headers, "状态", "结果", "status", "result")
            for r in rows:
                raw = _cell(r, idu if idu >= 0 else 2)
                status = _cell(r, istatus) if istatus >= 0 else ""
                courses.append({"item": _item_of(r, headers, ii if ii >= 0 else 0), "hours": _cell(r, ih if ih >= 0 else 1),
                                "due": iso_date(raw, year), "due_raw": raw, "status": status,
                                "done": _is_done_status(status)})
                if raw and iso_date(raw, year) and not _is_done_status(status):
                    source_deadlines.append(raw)
        elif kind == "exam":
            ii, ip, idu = _col(headers, "考试", "exam"), _col(headers, "及格", "pass"), _col(headers, "截止", "日期", "due")
            istatus = _col(headers, "状态", "结果", "成绩", "status", "result")
            for r in rows:
                raw = _cell(r, idu if idu >= 0 else 2)
                status = _cell(r, istatus) if istatus >= 0 else ""
                score = _cell(r, ip if ip >= 0 else 1)
                passed = _is_done_status(status) or (score.isdigit() and ip >= 0 and "及格" not in (headers[ip] if ip < len(headers) else ""))
                exams.append({"item": _item_of(r, headers, ii if ii >= 0 else 0), "pass": score,
                              "due": iso_date(raw, year), "due_raw": raw, "status": status, "done": passed})
                if raw and iso_date(raw, year) and not passed:
                    source_deadlines.append(raw)
        elif kind == "done":
            ii, idn, ir = _col(headers, "事项", "item", "课程", "考试"), _col(headers, "完成", "日期", "done"), _col(headers, "结果", "状态", "result")
            for r in rows:
                name = _item_of(r, headers, ii if ii >= 0 else 0)
                if not name:
                    continue
                done.append({"item": name, "done": iso_date(_cell(r, idn if idn >= 0 else 1), year),
                             "result": _cell(r, ir if ir >= 0 else 2) or "完成"})
        elif kind == "other":
            ii = _col(headers, "事项", "item", "工作", "任务", "步骤")
            idu = _col(headers, "截止", "期限", "日期", "due")
            if ii < 0:
                continue
            for r in rows:
                item = _item_of(r, headers, ii)
                raw = _cell(r, idu) if idu >= 0 else next((c for c in r if iso_date(c, year)), "")
                if item:
                    deadlines.append({"item": item, "due": iso_date(raw, year), "due_raw": raw if iso_date(raw, year) else "",
                                      "owner": "", "action": "", "phase": "", "status": ""})
                    if raw and iso_date(raw, year):
                        source_deadlines.append(raw)

    by_item = {d["item"]: d for d in deadlines if d["item"]}
    done_names = {d["item"] for d in done if d.get("item")}
    for extra in courses + exams:
        name = extra.get("item") or ""
        if not name:
            continue
        finished = bool(extra.get("done")) or name in done_names
        if finished:
            if name not in done_names:
                done.append({"item": name, "done": extra.get("due") or "", "result": extra.get("status") or "已完成"})
                done_names.add(name)
            if name in by_item:
                by_item[name]["done"] = True
                by_item[name]["result"] = extra.get("status") or "已完成"
            continue
        if name not in by_item:
            by_item[name] = {"item": name, "due": extra["due"], "due_raw": extra["due_raw"], "owner": "",
                             "action": "", "phase": "", "status": extra.get("status") or ""}
            deadlines.append(by_item[name])
        elif extra.get("due") and not by_item[name].get("due"):
            by_item[name]["due"] = extra["due"]

    people = _people(extracted)
    owner_default = next((p["name"] for p in people if p["role"] in ("新人", "name", "学员")), "")
    items = []
    seen = set()
    for d in deadlines:
        name = d["item"]
        if not name or name in seen or _looks_date(name):
            continue
        seen.add(name)
        crit = criteria.get(name) or {}
        course = next((c for c in courses if c["item"] == name), None)
        exam = next((e for e in exams if e["item"] == name), None)
        finished = bool(d.get("done")) or name in done_names or bool(course and course.get("done")) or bool(exam and exam.get("done"))
        target = crit.get("target") or ""
        if course and course.get("hours") and course["hours"] not in target:
            target = (target + "；" if target else "") + f"{course['hours']} 学时"
        if exam and exam.get("pass") and exam["pass"] not in target and not finished:
            target = (target + "；" if target else "") + f"不低于 {exam['pass']} 分"
        if not target:
            g = next((g for g in goals if g["capability"] and g["capability"][:2] in name), None)
            target = (g or {}).get("measure") or name
        action = d.get("action") or ""
        if not action:
            if finished:
                action = f"完成{name}"
            elif course:
                action = f"参加{name}并签到"
            elif exam:
                action = f"参加{name}并达到及格线"
            else:
                action = f"完成{name}"
        phase = d.get("phase") or _phase_of(d["due"], phases)
        items.append({
            "id": "",
            "phase": phase,
            "capability": _capability_of(name, goals),
            "item": name,
            "action": action,
            "target": target,
            "evidence": crit.get("evidence") or ("成绩单" if exam else "签到表" if course else "记录"),
            "evidence_quote": name,
            "due": d["due"],
            "due_raw": d.get("due_raw") or "",
            "owner": d.get("owner") or owner_default,
            "done": finished,
            "done_on": next((x.get("done") or "" for x in done if x["item"] == name), d.get("due") if finished else ""),
            "result": d.get("result") or next((x.get("result") or "" for x in done if x["item"] == name), "已完成" if finished else ""),
            "status": "已完成" if finished else "未开始",
        })

    for d in done:
        if d["item"] in seen:
            for row in items:
                if row["item"] == d["item"]:
                    row["done"] = True
                    row["done_on"] = d.get("done") or row.get("done_on") or ""
                    row["result"] = d.get("result") or row.get("result") or "完成"
                    row["status"] = "已完成"
            continue
        seen.add(d["item"])
        items.append({
            "id": "",
            "phase": phases[0]["name"] if phases else "",
            "capability": _capability_of(d["item"], goals),
            "item": d["item"],
            "action": f"完成{d['item']}",
            "target": d.get("result") or "完成",
            "evidence": "入职记录",
            "evidence_quote": d["item"],
            "due": d.get("done") or "",
            "due_raw": d.get("done") or "",
            "owner": owner_default,
            "done": True,
            "done_on": d.get("done") or "",
            "result": d.get("result") or "完成",
            "status": "已完成",
        })

    items.sort(key=lambda r: (r["due"] or "9999", r["item"]))
    for i, row in enumerate(items, 1):
        row["id"] = f"P{i:02d}"

    scenarios = []
    m = re.search(r"场景草稿：([^。\n]+)", extracted.get("text") or "")
    if m:
        scenarios = [s.strip() for s in re.split(r"[、,，]", m.group(1)) if s.strip()]
    support = []
    m = re.search(r"支持草稿：([^。\n]+)", extracted.get("text") or "")
    if m:
        support = [s.strip() for s in re.split(r"[，,]", m.group(1)) if s.strip()]
    if not support:
        support = [f"{p['role']} {p['name']}" for p in people if p["role"] in ("导师", "主管", "mentor", "manager")]

    # unique source deadlines: course/exam dates that also sit on the deadline table count once
    uniq, seen_iso = [], set()
    for raw in source_deadlines:
        iso = iso_date(raw, year)
        key = iso or raw
        if key in seen_iso:
            continue
        seen_iso.add(key)
        uniq.append({"raw": raw, "iso": iso})

    return {
        "year": year,
        "people": people,
        "goals": goals,
        "phases": phases,
        "steps": list(dict.fromkeys(s for s in steps if s)),
        "items": items,
        "done": done,
        "scenarios": scenarios,
        "support": support,
        "source_deadlines": uniq,
        "paragraphs": extracted.get("paragraphs") or [],
        "title": next((p for p in extracted.get("paragraphs") or [] if "计划" in p or "plan" in p.lower()), "试用期计划"),
    }


def fallback_wording(plan: dict) -> dict:
    people = [f"{p['role']} {p['name']}" for p in plan["people"]]
    caps = [g["capability"] for g in plan["goals"] if g.get("capability")]
    actions = [f"{r['id']} {r['item']} ({r['due']})" for r in plan["items"] if not r.get("done")][:6]
    wording = {r["id"]: {"item": r["item"], "action": r["action"], "target": r["target"]} for r in plan["items"]}
    groups = []
    by = defaultdict(list)
    for r in plan["items"]:
        by[r["phase"]].append(r["id"])
    for phase, ids in by.items():
        groups.append({"phase": phase, "ids": ids})
    return {
        "title": re.sub(r"（虚构）|\(invented\)", "", plan["title"]).strip() or "试用期计划",
        "people": people,
        "capabilities": caps,
        "scenarios": plan["scenarios"] or ["现场作业"],
        "actions": actions,
        "support": plan["support"] or ["导师复盘"],
        "groups": groups,
        "wording": wording,
    }


# ------------------------------------------------------------------ model: word and group only

def _as_obj(answer) -> dict | None:
    if isinstance(answer, dict):
        return answer
    if not isinstance(answer, str) or not answer.strip():
        return None
    try:
        from . import jsonfix
        return jsonfix.json_from(answer)
    except Exception:
        try:
            o = json.loads(answer)
            return o if isinstance(o, dict) else None
        except ValueError:
            return None


def _lines(val) -> list[str]:
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    if isinstance(val, list):
        out = []
        for x in val:
            if isinstance(x, str) and x.strip():
                out.append(x.strip())
            elif isinstance(x, dict):
                bit = " ".join(str(x.get(k) or "") for k in ("role", "name", "text", "item") if x.get(k))
                if bit.strip():
                    out.append(bit.strip())
        return out
    return []


def validate_wording(got: dict | None, plan: dict) -> tuple[dict | None, list[str]]:
    """Keep only wording that names known IDs and invents no date. Missing parts come from the fallback."""
    issues = []
    if not isinstance(got, dict):
        return None, ["not an object"]
    for key in SCHEMA["required"]:
        if key not in got:
            issues.append(f"missing {key}")
    ids = {r["id"] for r in plan["items"]}
    allowed_dates = {r["due"] for r in plan["items"] if r.get("due")} | {d["iso"] for d in plan["source_deadlines"] if d.get("iso")}
    base = fallback_wording(plan)
    wording = dict(base["wording"])
    raw_w = got.get("wording") if isinstance(got.get("wording"), dict) else {}
    for i, w in raw_w.items():
        if i not in ids:
            issues.append(f"unknown id {i}")
            continue
        if not isinstance(w, dict):
            issues.append(f"wording {i} is not an object")
            continue
        row = dict(wording[i])
        for k in ("item", "action", "target"):
            val = str(w.get(k) or "").strip()
            if not val:
                continue
            dates = [iso_date(m.group(0), plan["year"]) for m in DATE_TOKEN.finditer(val)]
            if any(d and d not in allowed_dates for d in dates):
                issues.append(f"{i} invented a date")
                continue
            row[k] = val[:80]
        wording[i] = row
    groups = []
    seen = set()
    for g in got.get("groups") or []:
        if not isinstance(g, dict):
            continue
        ids_g = [i for i in (g.get("ids") or []) if i in ids and i not in seen]
        seen.update(ids_g)
        if ids_g:
            groups.append({"phase": str(g.get("phase") or "")[:40], "ids": ids_g})
    if not groups:
        groups = base["groups"]
    out = {
        "title": str(got.get("title") or base["title"]).strip()[:40] or base["title"],
        "people": _lines(got.get("people")) or base["people"],
        "capabilities": _lines(got.get("capabilities")) or base["capabilities"],
        "scenarios": _lines(got.get("scenarios")) or base["scenarios"],
        "actions": _lines(got.get("actions")) or base["actions"],
        "support": _lines(got.get("support")) or base["support"],
        "groups": groups,
        "wording": wording,
    }
    if HAS_XX.search(json.dumps(out, ensure_ascii=False)):
        issues.append("placeholder left in wording")
        out = base
    hard = [x for x in issues if x.startswith("missing") or x == "not an object"]
    if hard and not any(k in got for k in ("title", "wording", "people")):
        return None, issues
    return out, issues


def _call_ask(ask, system, prompt, need, images=None):
    if ask is None:
        return None
    try:
        return ask(system, prompt, need, images) if images else ask(system, prompt, need)
    except TypeError:
        return ask(system, prompt, need)


def ask_wording(plan: dict, ask=None, log=lambda t: None, request: str = "") -> tuple[dict, dict]:
    """Model words and groups. Two tries, then the rules. Returns (wording, report)."""
    base = fallback_wording(plan)
    report = {"model": "fallback", "tries": 0, "issues": []}
    if ask is None:
        return base, report
    ids = [{"id": r["id"], "phase": r["phase"], "item": r["item"], "action": r["action"],
            "target": r["target"], "due": r["due"], "owner": r["owner"], "status": r.get("status") or ""}
           for r in plan["items"]]
    chunks = [ids[i:i + 16] for i in range(0, len(ids), 16)] or [ids]
    from . import ask_schema
    merged_words = dict(base)
    last_issues = []
    any_ok = False
    for chunk in chunks:
        payload = {
            "request": request or "",
            "ids": chunk,
            "people": plan["people"],
            "goals": plan["goals"],
            "phases": plan.get("phases") or [],
            "steps": plan.get("steps") or [],
            "scenarios": plan["scenarios"],
            "support": plan["support"],
            "schema": SCHEMA,
        }
        prompt = (
            "Word and group this plan. Do not change IDs, dates, owners or figures.\n"
            + (f"User request:\n{request}\n\n" if request else "")
            + json.dumps(payload, ensure_ascii=False)
            + "\n" + ask_schema.prompt_of("wording")
        )
        got = None
        for n in range(2):
            report["tries"] = report.get("tries", 0) + 1
            try:
                raw = _call_ask(ask, SYSTEM, prompt if n == 0 else prompt + "\nLast answer failed: " + "; ".join(last_issues[:6]), "wording")
            except Exception as e:
                last_issues = [f"ask failed: {e}"]
                continue
            obj = raw.get("plan") if isinstance(raw, dict) and isinstance(raw.get("plan"), dict) else raw
            got, issues = validate_wording(_as_obj(obj) if not isinstance(obj, dict) else obj, plan)
            last_issues = issues
            if got:
                break
        if got:
            any_ok = True
            merged_words["title"] = got.get("title") or merged_words.get("title")
            merged_words["wording"] = {**(merged_words.get("wording") or {}), **(got.get("wording") or {})}
            for k in ("people", "capabilities", "scenarios", "actions", "support", "groups"):
                if got.get(k):
                    merged_words[k] = got.get(k)
    if any_ok:
        report.update(model="model" if not last_issues else "model-repaired", issues=last_issues)
        log("计划用语已核对")
        return merged_words, report
    report["issues"] = last_issues
    log("模型回答不可用，改用规则用语")
    return base, report


def apply_wording(plan: dict, words: dict) -> dict:
    items = []
    for r in plan["items"]:
        w = (words.get("wording") or {}).get(r["id"]) or {}
        items.append({**r,
                      "item": w.get("item") or r["item"],
                      "action": w.get("action") or r["action"],
                      "target": w.get("target") or r["target"]})
    return {**plan, "items": items, "words": words}


# ------------------------------------------------------------------ pptx fill, keep layout

def _shape_text(sh) -> str:
    if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
        return sh.text_frame.text.strip()
    return ""


def _set_runs(tf, text: str) -> None:
    text = text or ""
    first = True
    for p in tf.paragraphs:
        if first:
            if p.runs:
                p.runs[0].text = text
                for r in p.runs[1:]:
                    r.text = ""
            else:
                p.text = text
            first = False
        else:
            for r in p.runs:
                r.text = ""
            if not p.runs:
                p.text = ""


def _all_shapes(slide):
    def walk(shapes):
        for sh in shapes:
            yield sh
            if sh.shape_type == 6:
                yield from walk(sh.shapes)
    yield from walk(slide.shapes)


def _fit_size(text: str, width_emu: int, height_emu: int, size_pt: float, floor: float = 9.0) -> float:
    """Shrink until the estimate fits. Floor is 9 pt."""
    size = float(size_pt or 14)
    w_in, h_in = width_emu / 914400, height_emu / 914400
    while size > floor:
        # CJK ~ 1em, latin ~ 0.5em
        em = size / 72
        cols = max(1, int(w_in / max(em, 0.08)))
        lines_needed = 0
        for para in (text or "").split("\n"):
            n = 0
            for ch in para:
                n += 1 if ord(ch) > 0x2E80 else 0.55
            lines_needed += max(1, int((n + cols - 1) // cols))
        if lines_needed * em * 1.25 <= h_in + 0.02:
            return size
        size -= 0.5
    return floor


def _paint(sh, text: str) -> None:
    if not (getattr(sh, "has_text_frame", False) and sh.has_text_frame):
        return
    size = 14.0
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                size = r.font.size.pt
                break
    title = _is_title_shape(sh) or size >= 20
    _set_runs(sh.text_frame, text)
    if title:
        from pptx.util import Pt
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(size)
        return
    new = _fit_size(text, sh.width or 1, sh.height or 1, size)
    if new < size:
        from pptx.util import Pt
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(new)


def _card_key(text: str) -> str:
    t = text.strip()
    mapping = (("人员", "people"), ("people", "people"), ("能力", "capabilities"), ("capabilit", "capabilities"),
               ("场景", "scenarios"), ("scenario", "scenarios"), ("关键行动", "actions"), ("行动", "actions"),
               ("action", "actions"), ("支持", "support"), ("support", "support"),
               ("步骤", "actions"), ("阶段", "phases"))
    low = t.lower()
    for needle, key in mapping:
        if needle in t or needle in low:
            return key
    return ""


def action_list(plan: dict) -> list[dict]:
    """One consolidated action per plan item, or one per requested step."""
    words = plan.get("words") or fallback_wording(plan)
    steps = list(words.get("actions") or [])
    out = []
    for r in plan.get("items") or []:
        due = r.get("due_show") or r.get("due") or ""
        out.append({"id": r["id"], "name": r["item"], "line": f"{r['id']} {r['action']} {due}".strip(),
                    "target": r.get("target") or "", "due": due, "phase": r.get("phase") or ""})
    asked = [str(s) for s in steps if re.search(r"第[一二三四五六七八九十\d]+步|step\s*\d", str(s), re.I)]
    if asked and len(asked) < len(out):
        return [{"id": f"S{i + 1}", "name": step, "line": step, "target": "", "due": "", "phase": ""}
                for i, step in enumerate(asked)]
    return out


def _cap_9pt(width_pt: float, height_pt: float) -> dict:
    """How many 9 pt characters and lines a box holds."""
    chars = max(2, int(max(8.0, width_pt) / 9.0))
    lines = max(1, int(max(9.0, height_pt) / (9.0 * 1.2)))
    return {"lines_max": lines, "chars_per_line": chars, "name_max_chars": chars}


def _clip_word(text: str, cap: int) -> str:
    t = str(text or "").strip()
    if len(t) <= cap:
        return t
    cut = t[: max(1, cap - 1)]
    if re.search(r"[A-Za-z0-9]$", cut) and re.search(r"[A-Za-z0-9]", t[len(cut):len(cut) + 1] or ""):
        sp = max(cut.rfind(" "), cut.rfind("-"), cut.rfind("/"))
        if sp >= 2:
            cut = cut[:sp]
    return cut.rstrip() + "…"


def _fit_lines(lines: list[str], spec: dict) -> list[str]:
    """Keep as many lines as the box holds at the 9 pt floor. Extra items fold into the last line."""
    cap = max(1, int(spec.get("lines_max") or 1))
    width = max(4, int(spec.get("chars_per_line") or 16))
    clean = [_clip_word(t, width) for t in lines if str(t).strip()]
    if len(clean) <= cap:
        return clean[:cap]
    kept = clean[: cap - 1] if cap > 1 else []
    rest = clean[len(kept):]
    summary = "；".join(rest)
    if len(summary) > width:
        summary = _clip_word(summary, width)
    kept.append(summary)
    return kept[:cap]


def _card_lines(key: str, words: dict, plan: dict, actions: list, used: set[str], limit: int) -> list[str]:
    if key == "actions":
        pool = [str(x.get("line") or x.get("name") or "") for x in actions]
    elif key == "phases":
        pool = [p.get("name") or "" for p in plan.get("phases") or []]
    else:
        pool = [str(x) for x in (words.get(key) or [])]
    out = []
    for t in pool:
        t = str(t).strip()
        if not t or t in used:
            continue
        used.add(t)
        out.append(t)
    if len(out) > max(1, limit):
        return _fit_lines(out, {"lines_max": limit, "chars_per_line": 24})
    return out[: max(1, limit)]


def _unused_lines(plan: dict, words: dict, used: set[str], limit: int) -> list[str]:
    pool = []
    for r in plan.get("items") or []:
        pool.append(f"{r['id']} {r['item']}")
    pool.extend(str(x) for x in (words.get("actions") or []))
    pool.extend(p.get("name") or "" for p in plan.get("phases") or [])
    pool.extend(plan.get("steps") or [])
    out = []
    for t in pool:
        t = str(t).strip()
        if not t or t in used or t == words.get("title"):
            continue
        used.add(t)
        out.append(t)
        if len(out) >= max(1, limit):
            break
    return out


def _clip_slot(text: str, spec: dict, key: str) -> str:
    cap = int(spec.get("name_max_chars") or 12) if key == "name" else int(spec.get("chars_per_line") or 16)
    return _clip_word(text, max(1, cap)).rstrip("…") if len(str(text or "").strip()) <= cap else _clip_word(text, max(1, cap))


def _llm_cards(ask, page, asked, plan, words, log=lambda t: None, request: str = "") -> dict:
    if ask is None:
        return {}
    from . import ask_schema
    from . import same_map
    _, _, say = same_map.ask(page)
    facts = [{"id": r["id"], "item": r["item"], "action": r["action"], "phase": r["phase"],
              "due": r.get("due_show") or r.get("due"), "status": r.get("status")} for r in plan.get("items") or []]
    prompt = (
        "Fill these template cards from the plan. Do not keep the template's old sentences. "
        "No two cards share the same lines. Do not repeat the title on every card. "
        "Side labels stay short. Each line must fit the box.\n"
        + (f"User request:\n{request}\n" if request else "")
        + say + "\nCards:\n" + json.dumps(asked, ensure_ascii=False)
        + "\nSource:\n" + (plan.get("source") or "")[:6000]
        + "\nPlan:\n" + json.dumps({"title": words.get("title"), "facts": facts,
                                    "people": words.get("people"), "steps": plan.get("steps")}, ensure_ascii=False)
        + "\n" + ask_schema.prompt_of("cards")
    )
    try:
        raw = _call_ask(ask, SYSTEM, prompt, "cards")
    except Exception as e:
        log(f"card fill failed: {e}")
        return {}
    if isinstance(raw, dict) and isinstance(raw.get("cards"), dict):
        return raw["cards"]
    return {}


def _slot_capacity(slot) -> dict:
    """Chars that fit: box width and height, font, line spacing, CJK width about 1 em."""
    rect = getattr(slot, "rect", (0, 0, 120, 24, 120))
    look = {}
    if getattr(slot, "looks", None) and getattr(slot, "order", None):
        look = slot.looks.get(slot.order[0]) or {}
    size = float(look.get("size") or 14)
    w = float(rect[2] if len(rect) > 2 else 120)
    h = float(rect[3] if len(rect) > 3 else 24)
    pad = 4.0
    spacing = float(look.get("spacing") or look.get("line") or 1.2)

    def chars(pt):
        em = max(pt, 9.0)
        cols = max(1, int(max(1.0, w - pad) / em))
        rows = max(1, int(max(1.0, h - pad) / (em * spacing)))
        return cols * rows

    measured = chars(size)
    floor = chars(9.0)
    if getattr(slot, "cap", 0):
        measured = min(measured, int(slot.cap))
        floor = min(floor, max(int(slot.cap), measured))
    # never claim more than the box holds at 9 pt
    floor = min(floor, chars(9.0))
    measured = min(measured, floor)
    return {"font": size, "chars": measured, "chars_9pt": floor,
            "role": slot.kind}


def _slot_role(page, slot) -> tuple[str, str, str, str]:
    """Role, form-only example, group, part. Original template text is not a hint."""
    mapped = page.get("map") or {}
    title_id = page.get("title")
    if slot.id == title_id:
        return "page title", "short plan title", "title", "title"
    for a, b in mapped.get("cards") or []:
        if slot.id == a:
            return "card heading", "short step name", f"{a}+{b}", "heading"
        if slot.id == b:
            return "card body", "ID plus one action", f"{a}+{b}", "body"
    was = " ".join(slot.was) if slot.was else ""
    if len(was) <= 8:
        return "short label", "short heading", slot.id, "heading"
    return "body text", "one source action", slot.id, "body"


def _slot_map(sample) -> list[dict]:
    out = []
    for page in sample.pages:
        for x in page.get("slots") or []:
            if x.kind != "text":
                continue
            cap = _slot_capacity(x)
            role, example, group, part = _slot_role(page, x)
            chars, floor = cap["chars"], cap["chars_9pt"]
            if part == "heading":
                chars, floor = max(chars, 8), max(floor, 8)
            if part == "body":
                chars, floor = max(4, chars - 4), max(4, floor - 4)
            out.append({"id": x.id, "page": page["n"], "role": role, "example": example,
                        "example_note": "form only, never copy",
                        "group": group, "part": part,
                        "was": " ".join(x.was) if x.was else "",
                        "chars": chars, "chars_9pt": floor, "font": cap["font"]})
    return out


def _slot_public(slot_map: list[dict]) -> list[dict]:
    return [{k: v for k, v in s.items() if k != "was"} for s in slot_map]


def _region_groups(sample) -> list[dict]:
    """Slot groups and positions. The model assigns each group to a step."""
    out = []
    slot_map = _slot_map(sample)
    by_page = {}
    for spec in slot_map:
        by_page.setdefault(spec["page"], []).append(spec)
    for page in sample.pages:
        seen = []
        for spec in by_page.get(page["n"]) or []:
            group = spec.get("group") or spec["id"]
            if group in seen:
                continue
            seen.append(group)
            mates = [s for s in slot_map if s.get("group") == group and s["page"] == page["n"]]
            slot = next((x for x in page.get("slots") or [] if x.id == mates[0]["id"]), None)
            rect = getattr(slot, "rect", (0, 0, 0, 0)) if slot is not None else (0, 0, 0, 0)
            out.append({"page": page["n"], "group": group, "order": len(seen),
                        "role": mates[0].get("role"), "part": mates[0].get("part"),
                        "x": round(float(rect[0]), 1) if rect else 0,
                        "y": round(float(rect[1]), 1) if len(rect) > 1 else 0})
    return out


def _ask_regions(ask, sample, plan: dict, request: str) -> list[dict]:
    from . import ask_schema
    from . import require as RQ
    groups = _region_groups(sample)
    named = [s for s in (RQ.parse(request).get("named") or plan.get("steps") or []) if s]
    if ask is None:
        return groups
    compact = [{"page": g.get("page"), "group": g.get("group"), "order": g.get("order"),
                "x": g.get("x"), "y": g.get("y")} for g in groups]
    prompt = (
        "Assign each region to one named step. Reply with regions only.\n"
        "Named steps:\n" + json.dumps(named, ensure_ascii=False) + "\n"
        "Regions:\n" + json.dumps(compact, ensure_ascii=False)
        + "\n" + ask_schema.prompt_of("regions")
    )
    for _try in range(2):
        try:
            raw = _call_ask(ask, SYSTEM, prompt, "regions")
            rows = raw.get("regions") if isinstance(raw, dict) else None
            if isinstance(rows, list) and rows:
                return [r for r in rows if isinstance(r, dict)]
        except Exception:
            pass
        prompt = prompt + "\nLast answer was truncated. Return the full regions array."
    return groups


def _step_regions(sample, plan: dict, request: str, ask=None) -> list[dict]:
    return _ask_regions(ask, sample, plan, request)


def _similar(a: str, b: str) -> float:
    from difflib import SequenceMatcher
    a, b = re.sub(r"\s+", "", a or ""), re.sub(r"\s+", "", b or "")
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _slot_text(got) -> str:
    if isinstance(got, str):
        return got.strip()
    if isinstance(got, dict):
        if got.get("text"):
            return str(got.get("text") or "").strip()
        lines = got.get("lines") or []
        if isinstance(lines, list):
            return "\n".join(str(x).strip() for x in lines if str(x).strip())
    if isinstance(got, list):
        bits = []
        for x in got:
            if isinstance(x, dict):
                t = str(x.get("text") or "").strip()
            else:
                t = str(x).strip()
            if t:
                bits.append(t)
        return "\n".join(bits)
    return ""


_SLOT_SYN = {
    "考试": ("考核", "认证", "exam"),
    "阅读": ("学习", "研读", "自学"),
    "签字": ("签阅", "确认", "签署"),
    "培训": ("训练", "课程", "学习"),
    "复盘": ("回顾", "总结"),
    "交付": ("验收", "上线"),
    "作战": ("实战", "项目"),
    "行业": ("业务", "客户"),
    "战略": ("规划", "目标"),
}


def _slot_fragment(text: str, part: str = "", named: list[str] | None = None, items: list[dict] | None = None) -> bool:
    """A card or body slot needs a complete phrase, not an ID or a cut-off stub."""
    raw = str(text or "").strip()
    if not raw or part == "title":
        return False
    body = re.sub(r"P\d{2}", "", raw)
    body = re.sub(r"[\s:：,，。．.、]+", "", body)
    if not body:
        return True
    if named and body in named:
        return False
    keys = []
    for row in items or []:
        keys.extend(str(row.get(k) or "") for k in ("item", "action", "step") if row.get(k))
    if body in keys:
        return False
    cjk = re.findall(r"[\u4e00-\u9fff]", body)
    if part == "body" and len(cjk) < 3 and len(re.sub(r"[^A-Za-z0-9]", "", body)) < 8:
        return True
    if part in ("body", "heading") and (body == "试" or re.search(r"(过后约|约)$", body)):
        return True
    if body in ("初稿", "应考") or re.fullmatch(r"P\d{2}(初稿|应考)", raw.replace(" ", "")):
        return True
    if part == "heading" and named and body in ("作战", "战略") and body not in named:
        return True
    return False


def _slot_fits_row(text: str, row: dict) -> bool:
    blob = re.sub(r"P\d{2}", "", str(text or ""))
    keys = [str(row.get(k) or "") for k in ("item", "action", "step", "capability", "phase") if row.get(k)]
    if not keys:
        return True
    for key in keys:
        if key and (key in blob or blob in key or _similar(blob, key) >= 0.25):
            return True
        grams = [key[i:i + 2] for i in range(max(0, len(key) - 1))]
        if grams and sum(1 for g in grams if g in blob) >= max(1, len(grams) // 3):
            return True
        for src, alts in _SLOT_SYN.items():
            if src in key and any(alt in blob for alt in alts):
                return True
            if any(alt in key for alt in alts) and src in blob:
                return True
    return False


def _check_slots(filled: dict, slot_map: list[dict], plan: dict, request: str) -> list[str]:
    src = (plan.get("source") or "") + "\n" + (request or "")
    fails = []
    by = {s["id"]: s for s in slot_map}
    for sid, spec in by.items():
        text = _slot_text(filled.get(sid))
        if not text:
            fails.append(f"slot {sid} empty")
            continue
        if spec.get("part") != "title" and len(text.replace("\n", "")) > int(spec.get("chars_9pt") or 8):
            fails.append(f"slot {sid} over capacity {spec.get('chars_9pt')}")
        if HAS_XX.search(text) or "模板旧句" in text:
            fails.append(f"slot {sid} leftover template")
        if spec.get("part") not in ("title",) and _slot_fragment(
                text, spec.get("part") or "", [str(s) for s in (plan.get("steps") or []) if s],
                plan.get("items") or []):
            fails.append(f"slot {sid} fragment is not a complete phrase")
        was = spec.get("was") or ""
        if (spec.get("part") != "title" and was and len(was) >= 4 and _similar(text, was) >= 0.5
                and text not in src and was not in src and not re.search(r"P\d{2}", text)):
            fails.append(f"slot {sid} too similar to the template")
        bits = [b for b in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", text) if b not in ("计划", "步骤")]
        if spec.get("part") not in ("title", "heading") and bits and not any(
                b in src or b in json.dumps(plan.get("items") or [], ensure_ascii=False) for b in bits[:4]):
            fails.append(f"slot {sid} has no source support")
        ids = re.findall(r"P\d{2}", text)
        if spec.get("part") == "body" and not ids:
            fails.append(f"slot {sid} missing item ID")
        for hid in ids:
            row = next((r for r in (plan.get("items") or []) if r.get("id") == hid), None)
            if not row:
                fails.append(f"slot {sid} ID {hid} is not on the action list")
                continue
            if not _slot_fits_row(text, row):
                fails.append(f"slot {sid} ID {hid} does not match its row")
            regions = plan.get("step_regions") or []
            group = spec.get("group") or ""
            region = next((r for r in regions if r.get("group") == group), None)
            section = str((region or {}).get("step") or "")
            heading = ""
            mates = [s for s in slot_map if s.get("group") == group and s.get("part") == "heading"]
            if mates:
                heading = _slot_text(filled.get(mates[0]["id"]))
            section = section or heading
            named = [str(s) for s in (plan.get("steps") or []) if s]
            headed = bool(named) and any(s in (section or "") or s in (heading or "") for s in named)
            quartered = bool(re.search(r"20\d{2}Q[1-4]|Q[1-4]", _norm_quarter(section + " " + heading)))
            completed = bool(re.search(r"已完成", section or ""))
            if section and (headed or quartered or completed):
                if re.search(r"已完成", section) and not row.get("done"):
                    fails.append(f"slot {sid} future task under completed section")
                meaning = " ".join(str(row.get(k) or "") for k in ("item", "action", "step", "capability", "phase"))
                head_bits = [b for b in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", section + " " + heading)
                             if b not in ("计划", "步骤", "阶段", "工作", "已完成")]
                if headed and head_bits and meaning and not any(b in meaning or _similar(b, meaning) >= 0.3 for b in head_bits[:4]):
                    fails.append(f"slot {sid} ID {hid} meaning does not match group {section}")
                row_q = re.findall(r"20\d{2}Q[1-4]", _norm_quarter(str(row.get("due_show") or "")))
                if not row_q and row.get("due"):
                    from . import require as RQ
                    row_q = re.findall(r"20\d{2}Q[1-4]", _norm_quarter(RQ.quarter_of(str(row.get("due") or ""))))
                sec_q = re.findall(r"20\d{2}Q[1-4]", _norm_quarter(section + " " + heading))
                slot_q = re.findall(r"20\d{2}Q[1-4]", _norm_quarter(text))
                if row_q and sec_q and row_q[0] not in sec_q:
                    fails.append(f"slot {sid} quarter {row_q[0]} does not match section {sec_q[0]}")
                if row_q and slot_q and row_q[0] not in slot_q:
                    fails.append(f"slot {sid} quarter {slot_q[0]} does not match row dates {row_q[0]}")
        if re.search(r"用季度|不用时间线|不要人名|工具叫", text):
            fails.append(f"slot {sid} copied a request instruction")
    groups = []
    for spec in slot_map:
        group = spec.get("group") or spec["id"]
        if group not in groups:
            groups.append(group)
    for group in groups:
        mates = [s for s in slot_map if (s.get("group") or s["id"]) == group]
        blob_g = "\n".join(_slot_text(filled.get(s["id"])) for s in mates)
        if (mates and group != "title" and any(s.get("part") == "body" for s in mates)
                and not re.search(r"P\d{2}", blob_g)):
            fails.append(f"card {group} missing item ID")
    return fails


def _ask_slots(ask, sample, plan, request, log) -> dict:
    from . import ask_schema
    slot_map = _slot_map(sample)
    public = _slot_public(slot_map)
    actions = [{"id": r["id"], "step": r.get("step"), "item": r["item"],
                "action": r["action"], "quarter": r.get("due_show"),
                "status": r.get("status")} for r in plan.get("items") or []]
    regions = _step_regions(sample, plan, request, ask)
    plan["step_regions"] = regions
    prompt = (
        "Fill every template slot. The model decides the words. Stay within chars_9pt. "
        "Each slot needs a complete phrase. Do not write an ID alone, and do not cut a phrase short. "
        "A short label is still a complete action. Good: P02 完成初稿. Bad: P02初稿, P20应考. "
        "Page 1 headings must be the named steps exactly. "
        "Do not keep template sentences. Do not stack a list over another card. "
        "Fill each card heading and body together as a pair. "
        "Assign each body slot an ID from the action list. Do not invent IDs. "
        "Assign each page region to a named step from the group and position. "
        "Do not copy request instructions onto the slide. "
        "Keep required request terms and source totals on the slides. "
        "Do not put a long course list in one cell; summarize with a count. "
        "Do not use an ellipsis. Status must follow the source. "
        "The example is form only; never copy it.\n"
        "User request:\n" + (request or "") + "\n"
        "Page regions by step:\n" + json.dumps(regions, ensure_ascii=False) + "\n"
        "Source plan:\n" + (plan.get("source") or "")[:6000] + "\n"
        "Slot map:\n" + json.dumps(public, ensure_ascii=False) + "\n"
        "Actions:\n" + json.dumps(actions, ensure_ascii=False)
        + "\n" + ask_schema.prompt_of("slots")
    )
    def _slots_of(raw):
        filled_now = raw.get("slots") if isinstance(raw, dict) and isinstance(raw.get("slots"), dict) else {}
        if isinstance(raw, dict) and isinstance(raw.get("cards"), dict):
            from . import same_map
            for page in sample.pages:
                spread = same_map.spread(page, {"slots": filled_now, "cards": raw.get("cards") or {}})
                for sid, val in (spread.get("slots") or {}).items():
                    if sid not in filled_now:
                        filled_now[sid] = val
        return filled_now

    def _thin(got):
        if not got:
            return True
        missing = sum(1 for s in slot_map if not _slot_text(got.get(s["id"])))
        return missing > max(1, len(slot_map) // 3)

    reuse = bool(plan.get("reuse_slots") and plan.get("model_slots"))
    if reuse:
        filled = dict(plan.get("model_slots") or {})
    else:
        filled = {}
        for _try in range(3):
            try:
                raw = _call_ask(ask, SYSTEM, prompt, "slots")
            except Exception as e:
                log(f"slot plan failed: {e}")
                continue
            filled = _slots_of(raw)
            if not _thin(filled):
                break
            log("slot plan empty or truncated; asking again")
    for _round in range(2):
        missing = [s["id"] for s in slot_map if not _slot_text(filled.get(s["id"]))]
        fails_missing = [f"slot {sid} empty" for sid in missing]
        fails = fails_missing + _check_slots(filled, slot_map, plan, request)
        blob_slots = "\n".join(_slot_text(filled.get(s["id"])) for s in slot_map)
        for term in _required_terms(request, plan):
            if term and term not in blob_slots:
                fails.append(f"required term {term} missing from slides")
        page1 = "\n".join(_slot_text(filled.get(s["id"])) for s in slot_map if s.get("page") == 1)
        if page1 and _quarters_on_slide(page1, plan):
            fails.append("page 1 quarters not dates")
        if plan.get("shorten_slots"):
            over = [str(x) for x in (plan.get("overflow_slots") or []) if x]
            if over:
                for sid in over:
                    fails.append(f"slot {sid} overflow: return shorter text")
            else:
                fails.append("overflow: return shorter text for overflowing slots")
        if not fails:
            break
        bad = []
        for line in fails:
            m = re.search(r"slot (\S+)", line)
            if m and m.group(1) not in bad:
                bad.append(m.group(1))
        if not bad:
            ranked = sorted(slot_map, key=lambda s: int(s.get("chars_9pt") or 0), reverse=True)
            bad = missing or [s["id"] for s in ranked[:4]]
        retry = (
            "Fix only these failing slots. Keep every other slot as it was. Stay within capacity. "
            "If a slot overflowed, return shorter text for that slot. Do not change titles. "
            "Fill each card heading and body together as a pair. "
            "Do not copy request instructions. Put required named terms on the slides.\n"
            "Issues:\n" + "\n".join(f"- {x}" for x in fails[:20]) + "\n"
            "User request:\n" + (request or "") + "\n"
            "Page regions by step:\n" + json.dumps(plan.get("step_regions") or _region_groups(sample), ensure_ascii=False) + "\n"
            "Actions:\n" + json.dumps(actions, ensure_ascii=False) + "\n"
            "Failing slots:\n" + json.dumps({k: filled.get(k) for k in bad}, ensure_ascii=False)
            + "\nSlot map:\n" + json.dumps(_slot_public([s for s in slot_map if s["id"] in bad] or slot_map), ensure_ascii=False)
            + "\n" + ask_schema.prompt_of("slots")
        )
        try:
            raw = _call_ask(ask, SYSTEM, retry, "slots")
            again = _slots_of(raw)
            if _thin(again) and bad:
                raw = _call_ask(ask, SYSTEM, retry, "slots")
                again = _slots_of(raw)
            filled = {**filled, **again}
        except Exception as e:
            log(f"slot retry failed: {e}")
            continue
    plan["model_slots"] = filled
    return filled


def fill_deck(template: bytes, plan: dict, ask=None, log=lambda t: None, request: str = "") -> bytes:
    """The model fills each slot. Code checks capacity and fits. It does not restore template labels."""
    from . import deck_like as DL
    from . import same_map

    sample = DL.Sample(template)
    if not any(p.get("map") for p in sample.pages):
        return fill_pptx(template, plan)
    words = plan.get("words") or fallback_wording(plan)
    actions = plan.get("actions") or action_list(plan)
    model_slots = _ask_slots(ask, sample, plan, request or plan.get("request") or "", log) if ask is not None else {}
    pages = []
    used: set[str] = set()
    for page in sample.pages:
        slots = {}
        mapped = page.get("map") or {}
        by = {x.id: x for x in page["slots"]}
        if ask is not None:
            for x in page["slots"]:
                look = x.order[0] if x.order else "a"
                if x.kind == "text":
                    text = _slot_text(model_slots.get(x.id))
                    slots[x.id] = [{"look": look, "text": text}]
                elif x.kind == "table":
                    slots[x.id] = [{"like": i, "keep": True} for i in range(len(x.was))]
        else:
            if mapped:
                _, asked, _ = same_map.ask(page)
                cards = {}
                steps = [str(s) for s in (plan.get("steps") or []) if s]
                for i, (spec, (a, _b)) in enumerate(zip(asked, mapped["cards"])):
                    label = " ".join(by[a].was).strip()
                    key = _card_key(label)
                    lines = _card_lines(key, words, plan, actions, used, spec["lines_max"]) if key else []
                    if not lines:
                        lines = _unused_lines(plan, words, used, spec["lines_max"])
                    if not any(re.search(r"P\d{2}", str(x)) for x in lines):
                        extra = _unused_lines(plan, words, used, spec["lines_max"])
                        lines = (extra or lines)
                    name = steps[i % len(steps)] if steps else (label if key else (lines[0] if lines else label))
                    if not steps and name == label:
                        name = "计划" if "计划" in (plan.get("source") or "") else (lines[0] if lines else name)
                    name = _clip_slot(name, spec, "name")
                    if len(str(name).replace("\n", "")) > 6:
                        name = str(name).replace("\n", "")[:6]
                    lines = _fit_lines(lines or [name], spec)
                    if not any(re.search(r"P\d{2}", str(x)) for x in lines):
                        extra = _unused_lines(plan, words, set(), spec["lines_max"])
                        lines = extra or [f"{r['id']} {r['item']}" for r in (plan.get("items") or [])[:1]]
                    cards[spec["card"]] = {"name": name, "lines": lines, "src": []}
                slots = same_map.spread(page, {"slots": {}, "cards": cards}).get("slots") or {}
            for x in page["slots"]:
                if x.id in slots:
                    continue
                look = x.order[0] if x.order else "a"
                if x.kind == "text":
                    was = (x.was[0] if x.was else "")
                    rect = getattr(x, "rect", (0, 0, 120, 24, 120))
                    cap = _cap_9pt(float(rect[2] if len(rect) > 2 else 120), float(rect[3] if len(rect) > 3 else 24))
                    if x.id == page.get("title") or "计划" in was or "plan" in was.lower() or was.lower().startswith("xx") or HAS_XX.search(was):
                        text = words["title"] if page["n"] == 1 else words["title"] + " · 计划"
                    elif _card_key(was):
                        text = was
                    elif "模板" in was or "请在此填写" in was:
                        extra = _unused_lines(plan, words, used, cap["lines_max"])
                        fitted = _fit_lines(extra or [words.get("title") or was], cap)
                        text = "\n".join(fitted)
                    else:
                        text = was
                    slots[x.id] = [{"look": look, "text": _clip_word(text, cap["chars_per_line"] * cap["lines_max"])}]
                elif x.kind == "table":
                    slots[x.id] = [{"like": i, "keep": True} for i in range(len(x.was))]
        pages.append({"like": page["n"], "new": False, "slots": slots, "add": [], "notes": ""})
    return _swap_table(DL.build(sample, pages, {}, "zh"), plan, ask)


def _cell_write(cell, text: str, size_pt: float) -> None:
    """Replace every paragraph. Template residue does not stay."""
    from pptx.util import Pt
    cell.text = text or ""
    for p in cell.text_frame.paragraphs:
        for run in p.runs:
            run.font.size = Pt(max(9.0, size_pt))


def _split_fit(text: str, width_emu: int, height_emu: int, size_pt: float) -> tuple[str, float]:
    size = _fit_size(text, width_emu, height_emu, size_pt, 9.0)
    if size > 9.0 or not text:
        return text, size
    # still tight at 9 pt: break long lines so the cell can wrap
    w_in = max(0.3, width_emu / 914400)
    cols = max(4, int(w_in / (9.0 / 72)))
    parts, buf, n = [], [], 0.0
    tokens = re.findall(r"[A-Za-z0-9]+|[^A-Za-z0-9]", text)
    for tok in tokens:
        add = sum(1 if ord(ch) > 0x2E80 else 0.55 for ch in tok)
        if n and n + add > cols:
            parts.append("".join(buf))
            buf, n = [], 0.0
        buf.append(tok)
        n += add
    if buf:
        parts.append("".join(buf))
    return "\n".join(parts), 9.0


def _row_vals(row: dict) -> dict:
    due = row.get("due_show") or row.get("due") or ""
    return {
        "id": row.get("id") or "",
        "phase": row.get("phase") or "",
        "step": row.get("step") or row.get("phase") or "",
        "item": row.get("item") or "",
        "action": row.get("action") or "",
        "target": row.get("target") or "",
        "due": due,
        "status": row.get("status") or ("已完成" if row.get("done") else "未开始"),
        "owner": row.get("owner") or "",
        "evidence": row.get("evidence") or "",
        "capability": row.get("capability") or "",
    }


_MEANINGS = {k for k, _n in HEADER_MEANING}


def _check_header_map(heads: list[str], got: dict | None) -> dict[str, int] | None:
    """Keep a model map only when every header is on the template and every meaning is known."""
    if not isinstance(got, dict):
        return None
    rows = got.get("columns") if isinstance(got.get("columns"), list) else None
    if not rows:
        return None
    by = {h: i for i, h in enumerate(heads)}
    out, used = {}, set()
    for raw in rows:
        if not isinstance(raw, dict):
            return None
        header, meaning = str(raw.get("header") or "").strip(), str(raw.get("meaning") or "").strip()
        if header not in by or meaning not in _MEANINGS or meaning in out or by[header] in used:
            return None
        out[meaning] = by[header]
        used.add(by[header])
    return out or None


def _ask_header_map(heads: list[str], ask) -> dict[str, int]:
    rules = _header_map(heads)
    if ask is None:
        return rules
    from . import ask_schema
    prompt = (
        "Map each template table header to one meaning: "
        + ", ".join(sorted(_MEANINGS))
        + ".\nHeaders: " + json.dumps(heads, ensure_ascii=False)
        + "\n" + ask_schema.prompt_of("headers")
    )
    try:
        raw = _call_ask(ask, SYSTEM, prompt, "headers")
        got = _check_header_map(heads, ask_schema.unwrap(raw, "headers") if isinstance(raw, dict) else None)
        if got:
            return got
    except Exception:
        pass
    return rules


def _fill_unmapped(heads: list[str], mapped: dict[str, int], vals: dict) -> dict[str, int]:
    """A column with no meaning still gets a source field that has data. Nothing is invented."""
    out = dict(mapped)
    used_cols = set(out.values())
    used_keys = set(out)
    spare = [k for k in ("item", "action", "due", "status", "id", "step", "phase", "target", "evidence", "owner", "capability")
             if k not in used_keys and str(vals.get(k) or "").strip()]
    for i, _h in enumerate(heads):
        if i in used_cols or not spare:
            continue
        out[spare.pop(0)] = i
        used_cols.add(i)
    return out


def _theme_scheme(prs) -> dict:
    out = {}
    try:
        master = prs.slide_masters[0]
        theme = None
        for rel in master.part.rels.values():
            if "theme" in str(getattr(rel, "reltype", "")).lower():
                theme = rel.target_part
                break
        if theme is None:
            return out
        from lxml import etree
        root = getattr(theme, "_element", None)
        if root is None:
            root = etree.fromstring(theme.blob)
        ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
        scheme = root.find(".//a:clrScheme", ns)
        if scheme is None:
            return out
        for child in scheme:
            name = child.tag.split("}")[-1]
            srgb = child.find(".//a:srgbClr", ns)
            sys = child.find(".//a:sysClr", ns)
            val = (srgb.get("val") if srgb is not None else None) or (sys.get("lastClr") if sys is not None else None)
            if val:
                out[name] = val
                if name == "dk1":
                    out["dk1"] = val
                    out["tx1"] = val
                if name == "lt1":
                    out["lt1"] = val
                    out["bg1"] = val
                if name == "dk2":
                    out["tx2"] = val
                if name == "lt2":
                    out["bg2"] = val
    except Exception:
        return out
    return out


def _scheme_rgb(cell, scheme: dict) -> tuple[int, int, int] | None:
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    solid = None
    try:
        tc_pr = cell._tc.find(ns + "tcPr")
        if tc_pr is not None:
            solid = tc_pr.find(ns + "solidFill")
    except Exception:
        solid = None
    if solid is None:
        return None
    srgb = solid.find("{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr")
    if srgb is not None and srgb.get("val"):
        v = srgb.get("val")
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    sch = solid.find("{http://schemas.openxmlformats.org/drawingml/2006/main}schemeClr")
    if sch is None or not sch.get("val"):
        return None
    hexv = scheme.get(sch.get("val") or "")
    if not hexv:
        return None
    rgb = [int(hexv[0:2], 16), int(hexv[2:4], 16), int(hexv[4:6], 16)]
    for tag, attr in (("lumMod", "val"), ("lumOff", "val"), ("tint", "val"), ("shade", "val")):
        node = sch.find("{http://schemas.openxmlformats.org/drawingml/2006/main}" + tag)
        if node is None or not node.get(attr):
            continue
        pct = int(node.get(attr)) / 100000
        if tag == "lumMod":
            rgb = [max(0, min(255, int(c * pct))) for c in rgb]
        elif tag == "lumOff":
            rgb = [max(0, min(255, int(c + 255 * pct))) for c in rgb]
        elif tag == "tint":
            rgb = [max(0, min(255, int(c + (255 - c) * pct))) for c in rgb]
        elif tag == "shade":
            rgb = [max(0, min(255, int(c * pct))) for c in rgb]
    return rgb[0], rgb[1], rgb[2]


def _cell_fill_luma(cell, scheme: dict | None = None) -> float:
    got = _scheme_rgb(cell, scheme or {})
    if got:
        return _luma(got)
    try:
        rgb = cell.fill.fore_color.rgb
        return _luma((int(str(rgb)[0:2], 16), int(str(rgb)[2:4], 16), int(str(rgb)[4:6], 16)))
    except Exception:
        pass
    return 1.0


def _table_contrast(tbl, prs=None) -> None:
    """Keep template merges. Pick ink from the resolved cell or theme fill luminance."""
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    scheme = _theme_scheme(prs) if prs is not None else {}
    seen = set()
    for r_i, row in enumerate(tbl.rows):
        for cell in row.cells:
            tc = cell._tc
            if tc in seen:
                continue
            seen.add(tc)
            luma = _cell_fill_luma(cell, scheme)
            if luma >= 0.99 and r_i == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor.from_string("1F4E79")
                luma = _cell_fill_luma(cell, scheme)
            ink = "222222" if luma >= 0.55 else "FFFFFF"
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.color.rgb = RGBColor.from_string(ink)
                    if run.font.size is None:
                        run.font.size = Pt(11 if r_i else 12)


def _table_schema(heads: list[str], n_rows: int) -> dict:
    cells = {h: "" for h in heads}
    return {"columns": list(heads), "rows": n_rows, "item": {"category": "", "cells": cells}}


def _drop_request_copy(text: str) -> str:
    t = str(text or "")
    t = re.sub(r"用季度不用时间线|用季度|不要人名|再给一份\s*Excel", "", t)
    return re.sub(r"\s{2,}", " ", t).strip()


FREQ_WORD = re.compile(r"每天|每周|每月")


def _quarters_on_slide(text: str, plan: dict) -> list[str]:
    """List exact dates that still sit on a slide. Code does not rewrite the model's words."""
    from . import require as RQ
    t = str(text or "")
    found = []
    for m in RQ.DATE.finditer(t):
        raw = m.group(0)
        start = max(0, m.start() - 4)
        if FREQ_WORD.search(t[start:m.end()]):
            continue
        found.append(raw)
    return found


def _short_quote(text: str) -> str:
    t = re.sub(r"\b(?:TABLE|OUTLINE|HEADINGS|PARAGRAPHS|SECTION)\b[:\s\d.]*", "", str(text or ""))
    t = re.sub(r"^[\s:：|/\-–,，.。;；、]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^[\s:：|/\-–,，.。;；、]+", "", t)
    if len(t) <= 40:
        return t
    cut = t[:40]
    for sep in ("。", "，", ",", "；", ";", "、", " "):
        i = cut.rfind(sep)
        if i >= 12:
            return cut[:i].rstrip()
    return cut.rstrip()


def _logical_rows(tbl) -> list[dict]:
    """Merge groups from the template. A vertical merge is one logical row."""
    n = len(tbl.rows)
    cols = len(tbl.columns)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for r in range(1, n):
        for c in range(cols):
            tc = tbl.cell(r, c)._tc
            span = int(tc.get("rowSpan") or 1)
            if span > 1:
                for r2 in range(r + 1, min(n, r + span)):
                    union(r, r2)
            if tc.get("vMerge"):
                union(r - 1, r)
            for r2 in range(1, r):
                if tbl.cell(r2, c)._tc is tc:
                    union(r2, r)
    groups = {}
    for r in range(1, n):
        groups.setdefault(find(r), []).append(r)
    out = []
    for rows in groups.values():
        top = min(rows)
        cat = (tbl.cell(top, 0).text or "").split("\n")[0].strip()
        out.append({"rows": rows, "top": top, "category": cat})
    out.sort(key=lambda g: g["top"])
    return out


def _row_empty(row: dict) -> bool:
    cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
    return not any(str(v or "").strip() for v in cells.values()) and not str(row.get("action") or "").strip()


def _map_table_rows(ask, heads: list[str], cats: list[str], items: list[dict], rows_fit: int,
                    request: str = "", caps: list | None = None) -> list[dict]:
    """The model fills every physical row. Code does not restore template text."""
    n = max(1, rows_fit or len(cats))
    if ask is None:
        return []
    from . import ask_schema
    schema = _table_schema(heads, n)
    prompt = (
        "Fill every cell of this table from the actions. One row per physical template row. "
        "When a logical row spans several unmerged physical rows, give one distinct value per physical row. "
        "Do not duplicate the same unmerged cell text across those physical rows. "
        "A merged cell gets one value. Do not copy template cell text. "
        "Keep the template category labels. "
        "Put the action ID in every physical row. "
        "Do not copy request instructions onto the slide. "
        "Use quarters on the slide, never MM-DD. Leave no physical row empty.\n"
        "User request:\n" + (request or "") + "\n"
        "Columns:\n" + json.dumps(heads, ensure_ascii=False)
        + "\nCategories:\n" + json.dumps(cats[:n], ensure_ascii=False)
        + "\nCell capacity:\n" + json.dumps(caps or [], ensure_ascii=False)
        + "\nRows:\n" + json.dumps([{"n": i + 1, "category": cats[i] if i < len(cats) else ""} for i in range(n)], ensure_ascii=False)
        + "\nActions:\n" + json.dumps([{"id": r["id"], "step": r.get("step"), "item": r["item"],
                                        "action": r["action"], "quarter": r.get("due_show"),
                                        "status": r.get("status")} for r in items], ensure_ascii=False)
        + "\nJSON only: " + json.dumps({"rows": [schema["item"]]}, ensure_ascii=False)
        + "\n" + ask_schema.prompt_of("table")
    )
    try:
        raw = _call_ask(ask, SYSTEM, prompt, "table")
    except Exception:
        return []
    rows = raw.get("rows") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        return []
    out = []
    for i in range(n):
        got = rows[i] if i < len(rows) and isinstance(rows[i], dict) else {}
        cells = got.get("cells") if isinstance(got.get("cells"), dict) else {}
        if not cells:
            cells = {h: str(got.get(h) or "") for h in heads}
        cat = str(got.get("category") or (cells.get(heads[0]) if heads else "") or "")
        action = str(cells.get(heads[2]) if len(heads) > 2 else "") or str(got.get("action") or got.get("text") or "")
        item = str(cells.get(heads[1]) if len(heads) > 1 else "") or cat
        due = ""
        for h, v in cells.items():
            if h in ("季度", "Quarter", "截止日期", "截止") or "季" in str(h):
                due = str(v or "")
        rid = str(got.get("id") or "")
        if rid and not any(rid in str(v) for v in cells.values()):
            key = heads[1] if len(heads) > 1 else (heads[0] if heads else "")
            if key:
                cells[key] = (rid + " " + str(cells.get(key) or "")).strip()
        out.append({"id": rid, "item": item, "action": action, "step": cat, "phase": cat,
                    "due": "", "due_show": due, "status": str(cells.get("状态") or ""), "target": "", "evidence": "",
                    "owner": "", "capability": "", "done": False, "cells": cells, "category": cat})
    empty = [i + 1 for i, row in enumerate(out) if _row_empty(row)]
    missing_id = [i + 1 for i, row in enumerate(out)
                  if not _row_empty(row) and not re.search(r"P\d{2}", json.dumps(row.get("cells") or {}, ensure_ascii=False) + str(row.get("id") or ""))]
    if empty or missing_id:
        retry = (
            "These physical rows are empty or missing an ID. Fill every physical row. Do not drop a row. "
            "Put the action ID in every physical row. Do not copy template text. Do not duplicate unmerged cells.\n"
            "Empty rows: " + json.dumps(empty) + "\n"
            "Rows missing ID: " + json.dumps(missing_id) + "\n"
            + prompt
        )
        try:
            raw = _call_ask(ask, SYSTEM, retry, "table")
            again = raw.get("rows") if isinstance(raw, dict) else None
            if isinstance(again, list) and again:
                for i in range(n):
                    got = again[i] if i < len(again) and isinstance(again[i], dict) else {}
                    cells = got.get("cells") if isinstance(got.get("cells"), dict) else {}
                    if cells and not _row_empty({"cells": cells, "action": got.get("action")}):
                        rid = str(got.get("id") or out[i].get("id") or "")
                        if rid and not any(rid in str(v) for v in cells.values()):
                            key = heads[1] if len(heads) > 1 else (heads[0] if heads else "")
                            if key:
                                cells[key] = (rid + " " + str(cells.get(key) or "")).strip()
                        out[i]["cells"] = cells
                        out[i]["id"] = rid
                        out[i]["category"] = str(got.get("category") or out[i].get("category") or "")
        except Exception:
            pass
    return out


def _copy_cell_fill(src, dst) -> None:
    try:
        rgb = src.fill.fore_color.rgb
        dst.fill.solid()
        dst.fill.fore_color.rgb = rgb
    except Exception:
        pass


def _unmerge_table(tbl) -> bool:
    """Drop merge spans so each grid cell can hold its own row. Copy the origin fill first."""
    n, cols = len(tbl.rows), len(tbl.columns)
    origin = {}
    for r in range(n):
        for c in range(cols):
            tc = tbl.cell(r, c)._tc
            if tc not in origin:
                origin[tc] = (r, c)
            else:
                src_r, src_c = origin[tc]
                _copy_cell_fill(tbl.cell(src_r, src_c), tbl.cell(r, c))
    changed = False
    for tr in tbl._tbl.tr_lst:
        for tc in tr.tc_lst:
            for attr in ("gridSpan", "rowSpan", "hMerge", "vMerge"):
                if attr in tc.attrib:
                    del tc.attrib[attr]
                    changed = True
    return changed


def _group_by_step(items: list[dict], rows_fit: int) -> list[dict]:
    groups, by = [], []
    for r in items:
        key = r.get("step") or r.get("phase") or r.get("id")
        if key not in by:
            by.append(key)
            groups.append([])
        groups[by.index(key)].append(r)
    show = []
    for key, part in zip(by, groups):
        actions = [p.get("action") or p.get("item") or "" for p in part]
        joined = "；".join(actions)
        show.append({
            "id": part[0]["id"],
            "step": key,
            "phase": part[0].get("phase") or key,
            "item": key,
            "action": joined,
            "target": part[0].get("target") or "",
            "due": part[-1].get("due") or part[0].get("due") or "",
            "due_raw": part[-1].get("due_raw") or part[0].get("due_raw") or "",
            "due_show": part[-1].get("due_show") or part[0].get("due_show") or "",
            "status": "已完成" if all(p.get("done") for p in part) else (part[0].get("status") or "未开始"),
            "evidence": part[0].get("evidence") or "",
            "owner": part[0].get("owner") or "",
            "capability": part[0].get("capability") or "",
            "done": all(p.get("done") for p in part),
        })
    return show[: max(1, rows_fit)]


def _swap_table(blob: bytes, plan: dict, ask=None) -> bytes:
    """Write plan rows into the template table. Map by header meaning. Fit down to 9 pt. No residue."""
    from pptx import Presentation

    prs = Presentation(io.BytesIO(blob))
    items = plan.get("items") or []
    H = prs.slide_height
    for sl in prs.slides:
        for sh in _all_shapes(sl):
            if not (getattr(sh, "has_table", False) and sh.has_table):
                continue
            tbl = sh.table
            heads = [c.text.strip() for c in tbl.rows[0].cells]
            mapped = _ask_header_map(heads, ask)
            if items:
                mapped = _fill_unmapped(heads, mapped, _row_vals(items[0]))
            room = min(int(sh.height or 0), int(H - (sh.top or 0) - 180000))
            data_rows = max(1, len(tbl.rows) - 1)
            logical = _logical_rows(tbl)
            rows_fit = max(1, data_rows)
            cats = [(tbl.cell(r, 0).text or "").split("\n")[0].strip() for r in range(1, len(tbl.rows))]
            for group in logical:
                label = group.get("category") or ""
                top = group.get("top") or 0
                if label and 1 <= top < len(tbl.rows) and not (tbl.cell(top, 0).text or "").strip():
                    tbl.cell(top, 0).text = label
            cats = [(tbl.cell(r, 0).text or "").split("\n")[0].strip() or (cats[r - 1] if r - 1 < len(cats) else "")
                    for r in range(1, len(tbl.rows))]
            caps = []
            for r in tbl.rows:
                caps.append([max(2, int(((c.width or 800000) / 12700 - 4) / 11)) for c in tbl.columns])
            show = items
            request = plan.get("request") or ""
            if ask is not None:
                kept = plan.get("table_rows") or []
                if plan.get("reuse_table") and kept:
                    show = kept
                else:
                    mapped_rows = _map_table_rows(ask, heads, cats, items, rows_fit, request, caps)
                    show = mapped_rows
                    filled_now = sum(1 for row in show if not _row_empty(row))
                    filled_kept = sum(1 for row in kept if not _row_empty(row))
                    if kept and filled_now < filled_kept:
                        show = kept
                plan["table_rows"] = show
                faults = [f"physical row {i + 1} empty" for i, row in enumerate(show) if _row_empty(row)]
                for group in logical:
                    rows = group.get("rows") or []
                    if len(rows) < 2:
                        continue
                    for c in range(1, len(tbl.columns)):
                        vals = []
                        for r_i in rows:
                            idx = r_i - 1
                            row = show[idx] if 0 <= idx < len(show) else {}
                            cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
                            head = heads[c] if c < len(heads) else ""
                            vals.append(str(cells.get(head) or "").strip())
                        filled_vals = [v for v in vals if v]
                        head = heads[c] if c < len(heads) else ""
                        skip_dup = bool(re.search(
                            r"季度|Quarter|截止|日期|时间|类别|步骤|阶段|category|due", str(head), re.I))
                        if (not skip_dup) and len(filled_vals) >= 2 and len(set(filled_vals)) < len(filled_vals):
                            faults.append(f"duplicate cell in logical row {group.get('top')}")
                for i, row in enumerate(show):
                    blob_r = json.dumps(row.get("cells") or {}, ensure_ascii=False) + str(row.get("id") or "")
                    if not _row_empty(row) and not re.search(r"P\d{2}", blob_r):
                        faults.append(f"physical row {i + 1} missing ID")
                plan["table_faults"] = faults
            elif len(items) > rows_fit:
                show = _group_by_step(items, rows_fit)
            n_rows = max(len(tbl.rows), 1)
            row_h = max(160000, int(room / n_rows)) if room > 0 else 200000
            if (sh.top or 0) + row_h * n_rows > H - 80000:
                row_h = max(140000, int((H - (sh.top or 0) - 80000) / n_rows))
            for r in tbl.rows:
                r.height = row_h
            col_w = [int(c.width or 800000) for c in tbl.columns]
            seen_cells = set()
            for r_i in range(1, len(tbl.rows)):
                idx = r_i - 1
                row = show[idx] if idx < len(show) else (show[min(idx, len(show) - 1)] if show else {})
                vals = _row_vals(row) if row else {}
                cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
                for c in range(len(tbl.columns)):
                    cell = tbl.cell(r_i, c)
                    tc = cell._tc
                    if tc.get("vMerge") or tc.get("hMerge") or tc in seen_cells:
                        continue
                    seen_cells.add(tc)
                    head = heads[c] if c < len(heads) else ""
                    if cells:
                        text = str(cells.get(head) or "")
                    else:
                        key = next((k for k, col in mapped.items() if col == c), "")
                        text = str(vals.get(key) or "") if key else ""
                    rid = str(row.get("id") or "")
                    row_blob = " ".join(str(v) for v in (cells or {}).values())
                    if rid and rid not in text and rid not in row_blob and c == 1:
                        text = (rid + " " + text).strip()
                    if c == 0 and not text:
                        text = cats[idx] if idx < len(cats) else (tbl.cell(r_i, 0).text or "").split("\n")[0].strip()
                    fitted, size = _split_fit(text, col_w[c] if c < len(col_w) else 800000, row_h, 11)
                    _cell_write(cell, fitted, size)
            # header residue: keep header words, drop xx
            for c, h in enumerate(heads):
                if HAS_XX.search(h) or PLACEHOLDER.match(h or ""):
                    _cell_write(tbl.cell(0, c), "", 12)
            _table_contrast(tbl, prs)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def fill_pptx(template: bytes, plan: dict) -> bytes:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(template))
    words = plan.get("words") or fallback_wording(plan)
    slides = list(prs.slides)
    if len(slides) < 2:
        raise PlanPackError("the template needs 2 slides")

    # page 1: title + cards
    bodies = {}
    last_key = ""
    for sh in _all_shapes(slides[0]):
        t = _shape_text(sh)
        if not t:
            continue
        key = _card_key(t)
        if key and (t == key or t in ("人员", "能力", "场景", "关键行动", "支持", "People", "Capabilities",
                                      "Scenarios", "Actions", "Support") or len(t) <= 8):
            last_key = key
            continue
        if PLACEHOLDER.match(t) or HAS_XX.search(t) or "计划" in t or "plan" in t.lower():
            if last_key and (PLACEHOLDER.match(t) or t in ("xx", "XXX")):
                bodies[last_key] = sh
                last_key = ""
            elif sh.top is not None and sh.top < prs.slide_height * 0.15:
                _paint(sh, words["title"])
            elif last_key:
                bodies[last_key] = sh
                last_key = ""
        elif last_key:
            bodies[last_key] = sh
            last_key = ""
        elif t and not _card_key(t) and sh.top is not None and sh.top >= prs.slide_height * 0.15:
            bodies.setdefault(f"slot-{len(bodies)}", sh)

    def block(key):
        lines = words.get(key) or []
        return "\n".join(str(x) for x in lines[:8])

    used_lines = set()
    spare = [f"{r['id']} {r['item']}" for r in plan.get("items") or []]
    for key, sh in bodies.items():
        text = block(key) if not str(key).startswith("slot-") else ""
        if not text:
            text = next((s for s in spare if s not in used_lines), "")
        if text:
            used_lines.add(text)
            _paint(sh, text)

    # leftover xx or old template sentences on page 1
    for sh in _all_shapes(slides[0]):
        t = _shape_text(sh)
        if t and (PLACEHOLDER.match(t) or HAS_XX.search(t)):
            _paint(sh, words["title"] if sh.top < prs.slide_height * 0.15 else (block("actions") or words["title"]))

    # page 2: title + table
    for sh in _all_shapes(slides[1]):
        t = _shape_text(sh)
        if getattr(sh, "has_table", False) and sh.has_table:
            continue
        if t and (HAS_XX.search(t) or "计划" in t or "plan" in t.lower() or sh.top < prs.slide_height * 0.15):
            _paint(sh, words["title"] + " · 计划")

    for sh in _all_shapes(slides[1]):
        t = _shape_text(sh)
        if t and (PLACEHOLDER.match(t) or (HAS_XX.search(t) and "计划" not in t)):
            _paint(sh, "")

    out = io.BytesIO()
    prs.save(out)
    return _swap_table(out.getvalue(), plan)


def _kept_shapes(pptx: bytes, tmpl: bytes | None) -> list[str]:
    """The filled deck keeps every template shape, and no slot that held words is left empty."""
    if not tmpl:
        return []
    from pptx import Presentation
    src, out = Presentation(io.BytesIO(tmpl)), Presentation(io.BytesIO(pptx))
    fails = []
    if len(src.slides) != len(out.slides):
        fails.append(f"page count {len(out.slides)} is not the template {len(src.slides)}")
    for i, (a, b) in enumerate(zip(src.slides, out.slides), 1):
        sa, sb = list(_all_shapes(a)), list(_all_shapes(b))
        if len(sa) != len(sb):
            fails.append(f"slide {i}: shape count {len(sb)} is not the template {len(sa)}")
            continue
        for old, new in zip(sa, sb):
            was, now = _shape_text(old), _shape_text(new)
            if was and not now:
                fails.append(f"slide {i}: empty slot")
                break
            if getattr(old, "has_table", False) and old.has_table and getattr(new, "has_table", False) and new.has_table:
                if any(c.text.strip() for r in old.table.rows for c in r.cells) and not any(c.text.strip() for r in new.table.rows for c in r.cells):
                    fails.append(f"slide {i}: empty table")
    return fails


def _template_runs(slide) -> list[str]:
    found = []
    for sh in _all_shapes(slide):
        frames = []
        if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
            frames.append(sh.text_frame)
        if getattr(sh, "has_table", False) and sh.has_table:
            frames.extend(c.text_frame for row in sh.table.rows for c in row.cells)
        for tf in frames:
            for p in tf.paragraphs:
                for r in p.runs:
                    t = (r.text or "").strip()
                    if t:
                        found.append(t)
    return found


def _rewritten_titles(pptx: bytes, template: bytes | None, plan: dict) -> list[str]:
    """A title that is still about half the template title is leftover, unless the source holds it."""
    if not template:
        return []
    from pptx import Presentation
    src, out = Presentation(io.BytesIO(template)), Presentation(io.BytesIO(pptx))
    blob = plan.get("source") or ""
    fails = []
    for i, (a, b) in enumerate(zip(src.slides, out.slides), 1):
        old = next((_shape_text(sh) for sh in a.shapes if _shape_text(sh)), "")
        now = next((_shape_text(sh) for sh in b.shapes if _shape_text(sh)), "")
        title = str((plan.get("words") or {}).get("title") or plan.get("title") or "")
        if (old and now and len(old) >= 6 and _similar(now, old) >= 0.5
                and old not in blob and now not in blob and now != title
                and not HAS_XX.search(old) and not PLACEHOLDER.match(old)):
            fails.append(f"slide {i}: rewritten template title")
    return fails


def _empty_table_cells(pptx: bytes) -> list[str]:
    from pptx import Presentation
    fails = []
    prs = Presentation(io.BytesIO(pptx))
    for i, sl in enumerate(prs.slides, 1):
        for sh in _all_shapes(sl):
            if not (getattr(sh, "has_table", False) and sh.has_table):
                continue
            tbl = sh.table
            cells, empty = 0, 0
            for r_i, row in enumerate(tbl.rows):
                if r_i == 0:
                    continue
                for cell in row.cells:
                    cells += 1
                    if not (cell.text or "").strip():
                        empty += 1
            if cells and empty / cells > 0.25:
                fails.append(f"slide {i}: table has more than 25% empty cells")
    return fails


def leftover_template(pptx: bytes, template: bytes | None, plan: dict) -> list[str]:
    """Every original template text run that is still on the filled deck."""
    if not template:
        return []
    from pptx import Presentation
    src, out = Presentation(io.BytesIO(template)), Presentation(io.BytesIO(pptx))
    keep = set()
    for r in plan.get("items") or []:
        keep.update(str(r.get(k) or "") for k in ("id", "item", "action", "phase", "step", "target", "status", "evidence"))
    words = plan.get("words") or {}
    keep.add(str(words.get("title") or plan.get("title") or ""))
    for key in ("people", "capabilities", "scenarios", "actions", "support"):
        keep.update(str(x) for x in (words.get(key) or []))
    src_blob = plan.get("source") or ""
    fails = []
    for i, (a, b) in enumerate(zip(src.slides, out.slides), 1):
        now = "\n".join(_template_runs(b))
        headers = set()
        cats = set()
        for sh in _all_shapes(a):
            if getattr(sh, "has_table", False) and sh.has_table and sh.table.rows:
                headers.update(c.text.strip() for c in sh.table.rows[0].cells)
                for r_i in range(1, len(sh.table.rows)):
                    cat = (sh.table.cell(r_i, 0).text or "").split("\n")[0].strip()
                    if cat:
                        cats.add(cat)
        for t in _template_runs(a):
            if t in keep or t in headers or t in cats or _card_key(t) or HAS_XX.search(t) or PLACEHOLDER.match(t):
                continue
            if len(t) <= 4:
                continue
            if t in src_blob:
                continue
            if t in now:
                fails.append(f"slide {i}: leftover template \"{t[:30]}\"")
            elif len(t) >= 8 and t[:12] in now:
                fails.append(f"slide {i}: leftover template sentence \"{t[:30]}\"")
    return fails


def invented_evidence(pptx: bytes, xlsx: bytes, plan: dict) -> list[str]:
    """Evidence words on the files that the source plan does not hold."""
    from . import require as RQ
    allowed = set()
    src = plan.get("source") or ""
    for r in plan.get("items") or []:
        for k in ("evidence", "evidence_quote", "target", "result", "item", "action"):
            if r.get(k):
                allowed.add(str(r[k]))
    blob = RQ.pptx_text(pptx) + "\n" + RQ.xlsx_text(xlsx)
    fails = []
    for m in re.finditer(r"证据[:：]\s*(\S+)", blob):
        bit = m.group(1)
        if not bit:
            continue
        in_plan = any(bit in a or a in bit for a in allowed)
        in_src = (not src) or bit in src or any(bit in a or a in bit for a in allowed if a and a in src)
        if not in_plan or not in_src:
            fails.append(f"invented evidence {bit}")
    return fails


def _name_gone(text: str, names: list[str]) -> bool:
    t = str(text or "").strip()
    return bool(t) and not any(n in t for n in names if n)


def _split_sents(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？\n])", str(text or ""))
    return [p for p in parts if p] or ([text] if text else [])


def _rewrite_sentence(ask, sentence: str, people: list[dict], names: list[str]) -> str:
    if ask is None:
        return sentence
    prompt = (
        "Rewrite this one sentence so every person, customer or organization name is gone. "
        "Use a short role: 客户, 导师, 同事. No nested descriptions. "
        "Keep department names, figures, IDs and dates. The sentence must stay non-empty. "
        "Return JSON {\"text\": \"...\"}.\n"
        "Names:\n" + json.dumps([{"name": p.get("name"), "role": p.get("role"), "kind": p.get("kind")}
                                 for p in people], ensure_ascii=False)
        + "\nText:\n" + (sentence or "")
    )
    for _try in range(2):
        try:
            raw = _call_ask(ask, SYSTEM, prompt, "unname")
            got = ""
            if isinstance(raw, dict):
                got = str(raw.get("text") or "")
            elif isinstance(raw, str):
                got = raw
            if _name_gone(got, names):
                return got
        except Exception:
            pass
    return sentence


def _awkward_rewrite(text: str) -> bool:
    t = str(text or "")
    if re.search(r"(客户|同事|导师)([、,，]\s*\1){1,}", t):
        return True
    if re.search(r"(同事|客户|导师)\s+试用期培养计划", t):
        return True
    return False


def _rewrite_name_batch(ask, texts: list[str], people: list[dict]) -> list[str]:
    """Ask the model to drop names from several texts. Code never substitutes a name itself."""
    names = [p.get("name") for p in people or [] if p.get("name") and p.get("name") != p.get("role")]
    out = list(texts)
    if ask is None or not names:
        return out
    pending = [i for i, t in enumerate(out) if t and any(n in t for n in names if n)]
    for start in range(0, len(pending), 4):
        chunk = pending[start:start + 4]
        payload = [{"i": i, "text": out[i]} for i in chunk]
        prompt = (
            "Rewrite each text so every person, customer or organization name is gone. "
            "Keep IDs, figures and dates. Return JSON {\"items\": [{\"i\": 0, \"text\": \"...\"}]}.\n"
            "Names:\n" + json.dumps([{"name": p.get("name"), "role": p.get("role"), "kind": p.get("kind")}
                                     for p in people], ensure_ascii=False)
            + "\nTexts:\n" + json.dumps(payload, ensure_ascii=False)
        )
        try:
            raw = _call_ask(ask, SYSTEM, prompt, "unname")
        except Exception:
            raw = None
        rows = raw.get("items") if isinstance(raw, dict) else None
        by = {}
        ordered = []
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and str(row.get("text") or "").strip():
                    ordered.append(str(row.get("text") or ""))
                    if "i" in row:
                        try:
                            by[int(row["i"])] = str(row.get("text") or "")
                        except (TypeError, ValueError):
                            pass
        elif isinstance(raw, dict) and raw.get("text") and len(chunk) == 1:
            by[chunk[0]] = str(raw.get("text") or "")
        for pos, i in enumerate(chunk):
            got = by.get(i) or (ordered[pos] if pos < len(ordered) and len(ordered) == len(chunk) else "")
            # A batch rewrite that already dropped the names is kept. Retry one text only when the name is still there.
            if _name_gone(got, names) and not _awkward_rewrite(got):
                out[i] = got
                continue
            if got and _name_gone(got, names):
                out[i] = got
                continue
            got = _rewrite_names(ask, out[i], people)
            if _name_gone(got, names) and not _awkward_rewrite(got):
                out[i] = got
    return out


def _rewrite_names(ask, blob: str, people: list[dict]) -> str:
    names = [p.get("name") for p in people or [] if p.get("name") and p.get("name") != p.get("role")]
    if not names or not any(n in (blob or "") for n in names):
        return blob
    if ask is None:
        return blob
    prompt = (
        "Rewrite this text so every person, customer or organization name is gone. "
        "Use a short role only when the sentence needs a subject: 客户, 导师, 同事. "
        "Do not repeat the same role. A title must stay a natural title, for example 试用期培养计划. "
        "Do not write 同事 试用期培养计划. Keep figures, IDs and dates. The text must stay non-empty. "
        "Return JSON {\"text\": \"...\"}.\n"
        "Names:\n" + json.dumps([{"name": p.get("name"), "role": p.get("role"), "kind": p.get("kind")}
                                 for p in people], ensure_ascii=False)
        + "\nText:\n" + (blob or "")
    )
    for _try in range(2):
        try:
            raw = _call_ask(ask, SYSTEM, prompt, "unname")
            got = str(raw.get("text") or "") if isinstance(raw, dict) else str(raw or "")
            if _name_gone(got, names) and not _awkward_rewrite(got):
                return got
        except Exception:
            pass
    return blob


def _clear_name_text(text: str, names: list[str], people: list[dict] | None, ask=None) -> str:
    if not text or not any(n in text for n in names if n):
        return text
    return _rewrite_names(ask, text, people or [])


def _scrub_pptx(blob: bytes, names: list[str], people: list[dict] | None = None, ask=None) -> bytes:
    from pptx import Presentation
    if not names:
        return blob
    prs = Presentation(io.BytesIO(blob))
    spots = []
    texts = []
    for sl in prs.slides:
        for sh in _all_shapes(sl):
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        if cell.text and any(n in cell.text for n in names if n):
                            spots.append(("cell", cell))
                            texts.append(cell.text)
            elif sh.has_text_frame and sh.text_frame.text and any(n in sh.text_frame.text for n in names if n):
                spots.append(("shape", sh))
                texts.append(sh.text_frame.text)
        try:
            if sl.has_notes_slide:
                note = sl.notes_slide.notes_text_frame
                if note.text and any(n in note.text for n in names if n):
                    spots.append(("note", note))
                    texts.append(note.text)
        except Exception:
            pass
    props = prs.core_properties
    for key in ("author", "title", "subject", "keywords", "comments", "last_modified_by"):
        val = str(getattr(props, key, "") or "")
        if val and any(n in val for n in names if n):
            spots.append(("prop", key))
            texts.append(val)
    rewritten = _rewrite_name_batch(ask, texts, people or [])
    for (kind, obj), text in zip(spots, rewritten):
        if kind == "cell":
            _cell_write(obj, text, 11)
        elif kind == "note":
            obj.text = text
        elif kind == "prop":
            setattr(props, obj, text)
        else:
            _paint(obj, text)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _course_codes_of(source: str) -> set[str]:
    """Course codes are only the tokens the source lists as courses."""
    blob = source or ""
    codes = set()
    for m in re.finditer(r"(?:课程|课表|课)\s*[:：]?\s*([A-Z]{1,6})\b|\b([A-Z]{1,6})\s*(?:课程|课)", blob):
        codes.add(m.group(1) or m.group(2))
    return {c for c in codes if c}


def _course_code(name: str, source: str = "") -> bool:
    token = str(name or "").strip()
    return bool(token) and token in _course_codes_of(source)


def _org_named(plan: dict, name: str) -> bool:
    for p in plan.get("people") or []:
        if str(p.get("name") or "") != name:
            continue
        if str(p.get("kind") or "") in ("org", "customer") or str(p.get("role") or "") in ("客户", "组织", "单位", "公司"):
            return True
    return False


def _union_plan_names(plan: dict, people: list[dict] | None = None) -> list[str]:
    """Keep every name found in the run. A later tag never replaces the list."""
    merged = list(plan.get("people") or [])
    for p in people or []:
        name = str(p.get("name") or "").strip()
        if name and not any(str(x.get("name") or "") == name for x in merged):
            merged.append(p)
    plan["people"] = merged
    tagged = [str(n) for n in (plan.get("tagged_names") or []) if n]
    for p in merged:
        name = str(p.get("name") or "").strip()
        if name and name != p.get("role") and name not in tagged:
            tagged.append(name)
    plan["tagged_names"] = tagged
    return _all_plan_names(plan)


def _all_plan_names(plan: dict) -> list[str]:
    names = []
    for p in plan.get("people") or []:
        name = str(p.get("name") or "").strip()
        if name and name != p.get("role") and name not in names:
            names.append(name)
    for n in plan.get("tagged_names") or []:
        if n and n not in names:
            names.append(n)
    src = plan.get("source") or ""
    for m in re.finditer(r"(客户|单位|公司|组织)\s*[:：]\s*([^\s，,；;]+)", src):
        bit = m.group(2).strip()
        if bit and bit not in names and not re.search(r"^(如何|利用|大模型)", bit):
            names.append(bit)
    out, seen = [], set()
    for n in names:
        key = re.sub(r"\s+", "", n)
        if not key or key in seen:
            continue
        if re.search(r"如何利用|大模型|利用AI|与AI", n):
            continue
        if _course_code(n, src) and not _org_named(plan, n):
            continue
        seen.add(key)
        out.append(n)
    return out


def _xlsx_all_text(blob: bytes) -> str:
    """Every visible and hidden cell, sheet name and workbook property, for the name check."""
    import openpyxl
    if not blob:
        return ""
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=False)
    bits = []
    props = wb.properties
    for key in ("creator", "title", "subject", "keywords", "description", "lastModifiedBy"):
        val = getattr(props, key, None)
        if val:
            bits.append(str(val))
    for ws in wb.worksheets:
        bits.append(ws.title or "")
        for row in ws.iter_rows():
            for cell in row:
                if cell.value not in (None, ""):
                    bits.append(str(cell.value))
    return "\n".join(bits)


def _pptx_all_text(blob: bytes) -> str:
    """Slides, tables, notes and document properties."""
    from pptx import Presentation
    from . import require as RQ
    if not blob:
        return ""
    bits = [RQ.pptx_text(blob)]
    prs = Presentation(io.BytesIO(blob))
    props = prs.core_properties
    for key in ("author", "title", "subject", "keywords", "comments", "last_modified_by", "category"):
        val = getattr(props, key, None)
        if val:
            bits.append(str(val))
    for sl in prs.slides:
        try:
            notes = sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else ""
        except Exception:
            notes = ""
        if notes:
            bits.append(notes)
    return "\n".join(bits)


def _xlsx_hidden_text(blob: bytes) -> str:
    """Hidden columns and hidden rows, including the source quote."""
    import openpyxl
    from openpyxl.utils import get_column_letter
    if not blob:
        return ""
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=False)
    bits = []
    for ws in wb.worksheets:
        hidden = {c for c, dim in ws.column_dimensions.items() if dim.hidden}
        for row in ws.iter_rows():
            row_hidden = bool(ws.row_dimensions[row[0].row].hidden) if row else False
            for cell in row:
                letter = get_column_letter(cell.column)
                if (letter in hidden or row_hidden) and cell.value not in (None, ""):
                    bits.append(str(cell.value))
    return "\n".join(bits)


def _scrub_xlsx(blob: bytes, names: list[str], people: list[dict] | None = None, ask=None) -> bytes:
    import openpyxl
    if not names:
        return blob
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    spots, texts = [], []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and any(n in cell.value for n in names if n):
                    spots.append(cell)
                    texts.append(cell.value)
    props = wb.properties
    for key in ("creator", "title", "subject", "keywords", "description", "lastModifiedBy"):
        val = str(getattr(props, key, "") or "")
        if val and any(n in val for n in names if n):
            spots.append(("prop", key))
            texts.append(val)
    rewritten = _rewrite_name_batch(ask, texts, people or [])
    for spot, text in zip(spots, rewritten):
        if isinstance(spot, tuple) and spot[0] == "prop":
            setattr(props, spot[1], text)
        else:
            spot.value = text
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _is_title_shape(sh) -> bool:
    try:
        if getattr(sh, "is_placeholder", False):
            kind = str(sh.placeholder_format.type)
            if "TITLE" in kind.upper():
                return True
    except Exception:
        pass
    name = str(getattr(sh, "name", "") or "")
    if re.search(r"title|标题", name, re.I):
        return True
    if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if r.font.size and r.font.size.pt >= 19.5:
                    return True
    return False


def _text_overflows_box(sh) -> bool:
    if not (getattr(sh, "has_text_frame", False) and sh.has_text_frame):
        return False
    text = (sh.text_frame.text or "").strip()
    if not text or not sh.width or not sh.height:
        return False
    size = 12.0
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                size = max(size, float(r.font.size.pt))
    chars = max(1.0, (sh.width / 12700.0) / max(6.0, size * 0.62))
    lines = 0
    for part in text.split("\n"):
        lines += max(1, int((len(part) + chars - 1) // chars))
    need = lines * size * 1.35 * 12700
    return need > sh.height * 1.08


def _overflow_shape_ids(blob: bytes) -> list[tuple[int, int]]:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(blob))
    W, H = prs.slide_width, prs.slide_height
    hit = []
    for i, sl in enumerate(prs.slides, 1):
        shapes = list(_all_shapes(sl))
        boxes = []
        for j, sh in enumerate(shapes):
            if sh.left is None:
                continue
            off = sh.left < -20000 or sh.top < -20000 or sh.left + sh.width > W + 20000 or sh.top + sh.height > H + 20000
            if off or _text_overflows_box(sh):
                hit.append((i, j))
            t = _shape_text(sh)
            if t:
                boxes.append((j, sh.left, sh.top, sh.left + sh.width, sh.top + sh.height))
        for a_i, a in enumerate(boxes):
            for b in boxes[a_i + 1:]:
                ix = max(0, min(a[3], b[3]) - max(a[1], b[1]))
                iy = max(0, min(a[4], b[4]) - max(a[2], b[2]))
                area = ix * iy
                if area <= 0:
                    continue
                aa = max(1, (a[3] - a[1]) * (a[4] - a[2]))
                ba = max(1, (b[3] - b[1]) * (b[4] - b[2]))
                held = (a[1] <= b[1] and a[2] <= b[2] and a[3] >= b[3] and a[4] >= b[4]) or (
                    b[1] <= a[1] and b[2] <= a[2] and b[3] >= a[3] and b[4] >= a[4])
                if held:
                    continue
                limit = 0.25 if i == 1 else 0.45
                if area / min(aa, ba) > limit:
                    hit.append((i, a[0]))
                    hit.append((i, b[0]))
    return list(dict.fromkeys(hit))


def _shape_font(sh) -> float:
    size = 0.0
    if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if r.font.size:
                    size = max(size, float(r.font.size.pt))
    return size


def _set_shape_font(sh, size: float) -> None:
    from pptx.util import Pt
    if not (getattr(sh, "has_text_frame", False) and sh.has_text_frame):
        return
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            r.font.size = Pt(size)


def _is_vertical_label(sh, slide_w: int) -> bool:
    if sh.left is None or not sh.width or not sh.height:
        return False
    return sh.left < slide_w * 0.08 and sh.width < sh.height * 0.45


def _restore_title_sizes(blob: bytes, template: bytes | None) -> bytes:
    if not template:
        return blob
    from pptx import Presentation
    src = Presentation(io.BytesIO(template))
    prs = Presentation(io.BytesIO(blob))
    for sl, ts in zip(prs.slides, src.slides):
        got = list(_all_shapes(sl))
        want = list(_all_shapes(ts))
        for sh, th in zip(got, want):
            if not _is_title_shape(th):
                continue
            size = _shape_font(th)
            if size:
                _set_shape_font(sh, size)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _equalize_siblings(blob: bytes) -> bytes:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(blob))
    changed = False
    for sl in prs.slides:
        shapes = [sh for sh in _all_shapes(sl) if getattr(sh, "has_text_frame", False) and sh.has_text_frame
                  and not _is_title_shape(sh) and sh.top is not None]
        used = set()
        for i, a in enumerate(shapes):
            if i in used:
                continue
            mates = [a]
            for j, b in enumerate(shapes):
                if j <= i:
                    continue
                if abs((a.top or 0) - (b.top or 0)) < 120000 and abs((a.height or 0) - (b.height or 0)) < 240000:
                    mates.append(b)
                    used.add(j)
            if len(mates) < 2:
                continue
            sizes = [_shape_font(sh) for sh in mates if _shape_font(sh)]
            if not sizes or max(sizes) - min(sizes) < 0.4:
                continue
            keep = max(sizes)
            for sh in mates:
                if _shape_font(sh) and abs(_shape_font(sh) - keep) >= 0.4:
                    _set_shape_font(sh, keep)
                    changed = True
    if not changed:
        return blob
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _fit_after_render(blob: bytes, template: bytes | None = None) -> bytes:
    """Shrink only overflowing non-title shapes. Keep template sizes on every other run."""
    from pptx import Presentation
    from pptx.util import Pt
    blob = _restore_title_sizes(blob, template)
    for _ in range(12):
        bad = _overflow_shape_ids(blob)
        if not bad:
            break
        prs = Presentation(io.BytesIO(blob))
        shrunk = False
        want = set(bad)
        W = prs.slide_width
        for i, sl in enumerate(prs.slides, 1):
            shapes = list(_all_shapes(sl))
            for j, sh in enumerate(shapes):
                if (i, j) not in want or _is_title_shape(sh):
                    continue
                if i == 1 and _is_vertical_label(sh, W) and not _text_overflows_box(sh):
                    continue
                frames = []
                if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                    frames.append(sh.text_frame)
                if getattr(sh, "has_table", False) and sh.has_table:
                    frames.extend(c.text_frame for row in sh.table.rows for c in row.cells)
                for tf in frames:
                    for p in tf.paragraphs:
                        for r in p.runs:
                            if r.font.size and r.font.size.pt > 9:
                                r.font.size = Pt(max(9.0, r.font.size.pt - 1))
                                shrunk = True
            if i == 1:
                labels = [sh for sh in shapes if _is_vertical_label(sh, W)]
                for lab in labels:
                    for sh in shapes:
                        if sh is lab or sh.left is None or lab.left is None:
                            continue
                        ix = max(0, min(lab.left + lab.width, sh.left + sh.width) - max(lab.left, sh.left))
                        iy = max(0, min(lab.top + lab.height, sh.top + sh.height) - max(lab.top, sh.top))
                        if ix * iy <= 0 or _is_title_shape(sh):
                            continue
                        if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                            for p in sh.text_frame.paragraphs:
                                for r in p.runs:
                                    if r.font.size and r.font.size.pt > 9:
                                        r.font.size = Pt(max(9.0, r.font.size.pt - 1))
                                        shrunk = True
        if not shrunk:
            break
        out = io.BytesIO()
        prs.save(out)
        blob = out.getvalue()
    blob = _equalize_siblings(blob)
    return _restore_title_sizes(blob, template)


def leftover_placeholders(blob: bytes) -> list[str]:
    from pptx import Presentation
    found = []
    prs = Presentation(io.BytesIO(blob))
    for i, sl in enumerate(prs.slides, 1):
        for sh in _all_shapes(sl):
            t = _shape_text(sh)
            if t and HAS_XX.search(t):
                found.append(f"slide {i}: {t[:40]}")
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        if cell.text and HAS_XX.search(cell.text):
                            found.append(f"slide {i} table: {cell.text[:40]}")
    return found


# ------------------------------------------------------------------ xlsx

NAVY_HEX = "1F4E79"
PALE_HEX = "E8F0F8"


def _xlsx_cols(plan: dict, lang: str = "zh") -> tuple[tuple[str, ...], list[str]]:
    zh = lang != "en"
    asked = [str(c).strip() for c in (plan.get("xlsx_cols") or []) if str(c).strip()]
    if asked:
        vis = tuple(asked)
    else:
        vis = PLAN_COLS if zh else PLAN_COLS_EN
        if plan.get("show_quarter"):
            vis = tuple(("季度" if c in ("截止日期", "Due date") else c) for c in vis)
    hidden = []
    due_name = "截止日期" if zh else "Due date"
    if not any(h in ("截止日期", "Due date", "日期", "截止") or "截止" in str(h) for h in vis):
        hidden.append(due_name)
    quote_name = "原文" if zh else "Quote"
    hidden.append(quote_name)
    id_name = "编号" if zh else "ID"
    if not any(h in ("ID", "编号", "序号") for h in vis):
        hidden = [id_name] + hidden
    return vis, hidden


def _xlsx_result(row: dict, zh: bool = True) -> str:
    """Tracking result follows the sheet language. English done is written as Chinese."""
    raw = str(row.get("result") or "").strip()
    if not zh:
        return raw
    if raw.lower() in ("done", "complete", "completed", "passed"):
        return "已完成"
    if raw.lower() in ("partial", "in progress"):
        return "进行中"
    if not raw and row.get("done"):
        return "已完成"
    return raw


def _xlsx_status(row: dict, zh: bool = True) -> str:
    """Excel status matches the dropdown. Model status is mapped, not rewritten on the plan."""
    raw = str(row.get("status") or "").strip()
    kind = row.get("status_kind") or _status_kind(raw)
    if zh:
        if row.get("done") or raw in ("已完成", "已通过", "done", "Done"):
            return "已完成"
        if kind == "conditional" or "条件" in raw or CONDITIONAL.search(raw):
            return "有条件"
        if kind == "partial" or raw in ("进行中", "partial", "In progress"):
            return "进行中"
        if raw in STATUSES:
            return raw
        return "未开始"
    if row.get("done") or raw in ("已完成", "done", "Done"):
        return "Done"
    if kind == "conditional":
        return "Conditional"
    if kind == "partial":
        return "In progress"
    return "Not started"


def _xlsx_value(row: dict, header: str, plan: dict):
    h = header or ""
    due = row.get("due") or ""
    show = row.get("due_show") or due
    if h in ("ID", "编号", "序号"):
        return row.get("id") or ""
    if h in ("阶段", "Phase"):
        return row.get("phase") or ""
    if h in ("步骤", "Step"):
        return row.get("step") or row.get("phase") or ""
    if h in ("能力", "Capability"):
        return row.get("capability") or ""
    if h in ("事项", "Item"):
        return row.get("item") or ""
    if h in ("行动", "Action"):
        return row.get("action") or ""
    if h in ("可衡量目标", "Measurable target", "目标"):
        return row.get("target") or ""
    if h in ("原文", "Quote"):
        return str(row.get("evidence_quote") or "")
    if h in ("证据", "Evidence", "证明") or "证明" in h:
        return _short_quote(row.get("evidence") or row.get("evidence_quote") or "")
    if h in ("季度", "Quarter"):
        q = _norm_quarter(str(show or ""))
        if not q and due:
            from . import require as RQ
            q = _norm_quarter(RQ.quarter_of(str(due)))
        return q or None
    if h in ("截止日期", "Due date", "日期", "截止") or "截止" in h:
        if due:
            return due
        raw = str(row.get("due_raw") or "")
        iso = re.findall(r"20\d{2}-\d{2}-\d{2}", raw)
        if iso:
            return iso[-1]
        if _month_only(raw) or (MILESTONE.search(raw) and "转正" in raw):
            return raw or None
        return None
    if h in ("负责人", "Owner"):
        return row.get("owner") or ""
    if h in ("状态", "Status"):
        return _xlsx_status(row, h != "Status")
    return row.get("item") or ""


def build_xlsx(plan: dict, lang: str = "zh") -> bytes:
    """One workbook: plan sheet, then one tracking sheet linked by ID formulas."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.workbook.properties import CalcProperties

    zh = lang != "en"
    plan_name, track_name = ("计划", "跟踪") if zh else ("Plan", "Track")
    cols, hidden = _xlsx_cols(plan, lang)
    tcols = TRACK_COLS if zh else TRACK_COLS_EN
    statuses = STATUSES if zh else STATUSES_EN
    done_word, late_word, on_word = (("已完成", "延期", "按时") if zh else ("Done", "Late", "On time"))

    wb = openpyxl.Workbook()
    wb.calculation = CalcProperties(calcMode="auto", fullCalcOnLoad=True)
    ws = wb.active
    ws.title = plan_name
    thin = Border(
        left=Side(style="thin", color="B0B0B0"), right=Side(style="thin", color="B0B0B0"),
        top=Side(style="thin", color="B0B0B0"), bottom=Side(style="thin", color="B0B0B0"),
    )
    head_font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF", size=11)
    body_font = Font(name="Microsoft YaHei", size=11)
    head_fill = PatternFill("solid", fgColor=NAVY_HEX)
    pale = PatternFill("solid", fgColor=PALE_HEX)
    wrap = Alignment(wrap_text=True, vertical="center")

    ws["A1"] = plan.get("words", {}).get("title") or plan.get("title") or ("计划" if zh else "Plan")
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=16, color=NAVY_HEX)
    all_cols = list(cols) + hidden
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, len(cols)))
    for c, name in enumerate(all_cols, 1):
        cell = ws.cell(2, c, name)
        cell.font, cell.fill, cell.alignment, cell.border = head_font, head_fill, wrap, thin
    due_col = next((i for i, h in enumerate(all_cols, 1) if h not in ("季度", "Quarter") and (h in ("截止日期", "Due date", "日期", "截止") or "截止" in h)), 0)
    iso_col = next((i for i, h in enumerate(all_cols, 1) if h not in ("季度", "Quarter") and (h in ("截止日期", "Due date", "截止") or "截止" in h) and i > len(cols)), 0) or due_col
    rows = sorted(plan.get("items") or [], key=lambda r: int(re.sub(r"\D", "", str(r.get("id") or "0")) or 0))
    for i, row in enumerate(rows, 3):
        for c, name in enumerate(all_cols, 1):
            v = _xlsx_value(row, name, plan)
            if name not in ("季度", "Quarter") and (name in ("截止日期", "Due date", "截止") or "截止" in name):
                v = _xlsx_value(row, name, plan)
            cell = ws.cell(i, c, v if v not in ("",) else (None if name in ("截止日期", "Due date", "日期", "截止") or "截止" in name else v))
            cell.font, cell.alignment, cell.border = body_font, wrap, thin
            if i % 2 == 0:
                cell.fill = pale
        if due_col and row.get("due") and all_cols[due_col - 1] not in ("季度", "Quarter"):
            ws.cell(i, due_col).number_format = "YYYY-MM-DD"
            ws.cell(i, due_col).value = row["due"]
        elif due_col and not row.get("due"):
            raw = str(row.get("due_raw") or "")
            if _month_only(raw) or (MILESTONE.search(raw) and "转正" in raw):
                ws.cell(i, due_col).value = raw
                ws.cell(i, due_col).number_format = "@"
        if iso_col and iso_col != due_col:
            ws.cell(i, iso_col).value = row.get("due") or None
            if row.get("due"):
                ws.cell(i, iso_col).number_format = "YYYY-MM-DD"
    last = 2 + len(rows)
    for i, name in enumerate(all_cols, 1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = 14 if i > 1 else 8
        if i > len(cols):
            ws.column_dimensions[letter].hidden = True
            ws.column_dimensions[letter].outlineLevel = 1
    ws.sheet_properties.outlinePr.summaryRight = True
    ws.auto_filter.ref = f"A2:{get_column_letter(len(cols))}{last}"
    ws.freeze_panes = "A3"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.oddHeader.left.text = "虚构测试数据" if zh else "Invented test data"
    ws.print_title_rows = "1:2"
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    tr = wb.create_sheet(track_name)
    tr["A1"] = ("跟踪：状态、完成日、是否按时。完成比例按阶段。" if zh
                else "Track status, done date and on-time flag. Completion % by phase.")
    tr["A1"].font = Font(name="Microsoft YaHei", bold=True, size=14, color=NAVY_HEX)
    tr.merge_cells("A1:H1")
    for c, name in enumerate(tcols, 1):
        cell = tr.cell(2, c, name)
        cell.font, cell.fill, cell.alignment, cell.border = head_font, head_fill, wrap, thin
    n = len(rows)
    id_letter = get_column_letter(next((i for i, h in enumerate(all_cols, 1) if h in ("ID", "编号", "序号")), 1))
    item_letter = get_column_letter(next((i for i, h in enumerate(all_cols, 1) if h in ("行动", "Action")), 0)
                                   or next((i for i, h in enumerate(all_cols, 1) if h in ("事项", "Item")), 4 if len(all_cols) >= 4 else 1))
    phase_letter = get_column_letter(next((i for i, h in enumerate(all_cols, 1) if h in ("阶段", "Phase", "步骤", "Step")), 2 if len(all_cols) >= 2 else 1))
    evid_col = next((i for i, h in enumerate(all_cols, 1) if h in ("证据", "Evidence", "证明") or "证明" in h), 0)
    iso_letter = get_column_letter(iso_col or due_col or 8)
    for i, row in enumerate(rows, 3):
        src = i  # plan sheet data starts at row 3 as well
        tr.cell(i, 1, f"={plan_name}!{id_letter}{src}")
        tr.cell(i, 2, f"={plan_name}!{item_letter}{src}")
        tr.cell(i, 3, f"={plan_name}!{iso_letter}{src}" if iso_letter else (row.get("due") or row.get("due_raw") or None))
        status = _xlsx_status(row, zh)
        tr.cell(i, 4, status)
        done_on = row.get("done_on") or None
        tr.cell(i, 5, done_on)
        tr.cell(i, 6, _xlsx_result(row, zh) or None)
        evid = (_short_quote(row.get("evidence") or "") or None) if row.get("done") else None
        if evid_col and row.get("done"):
            evid = _short_quote(row.get("evidence") or "") or None
        tr.cell(i, 7, evid)
        # on-time: blank until a completion date is filled; empty due stays blank, never 0
        tr.cell(i, 8, f'=IF(OR(E{i}="",C{i}=""),"",IF(E{i}<=C{i},"{on_word}","{late_word}"))')
        for c in range(1, 9):
            cell = tr.cell(i, c)
            cell.font, cell.alignment, cell.border = body_font, wrap, thin
        if row.get("due"):
            tr.cell(i, 3).number_format = "YYYY-MM-DD"
        else:
            tr.cell(i, 3).value = f'=IF({plan_name}!{iso_letter}{src}="","",{plan_name}!{iso_letter}{src})'
        if row.get("done_on"):
            tr.cell(i, 5).number_format = "YYYY-MM-DD"
    tlast = 2 + n
    dv = DataValidation(type="list", formula1='"' + ",".join(statuses) + '"', allow_blank=False)
    dv.error = "Pick a status from the list"
    dv.errorTitle = "Status"
    dv.add(f"D3:D{tlast}")
    tr.add_data_validation(dv)

    # phase completion % : columns J-L
    tr["J2"] = "阶段" if zh else "Phase"
    tr["K2"] = "完成数" if zh else "Done"
    tr["L2"] = "完成比例" if zh else "Completion %"
    for col in ("J", "K", "L"):
        tr[f"{col}2"].font, tr[f"{col}2"].fill, tr[f"{col}2"].border = head_font, head_fill, thin
    phases = []
    for row in rows:
        if row["phase"] and row["phase"] not in phases:
            phases.append(row["phase"])
    for i, phase in enumerate(phases, 3):
        tr.cell(i, 10, phase).font = body_font
        tr.cell(i, 10).border = thin
        # count done rows of this phase: plan phase col B, track status col D
        tr.cell(i, 11, f'=COUNTIFS({plan_name}!${phase_letter}$3:${phase_letter}${last},J{i},{track_name}!$D$3:$D${tlast},"{done_word}")')
        tr.cell(i, 12, f'=IF(COUNTIF({plan_name}!${phase_letter}$3:${phase_letter}${last},J{i})=0,"",K{i}/COUNTIF({plan_name}!${phase_letter}$3:${phase_letter}${last},J{i}))')
        tr.cell(i, 11).font = tr.cell(i, 12).font = body_font
        tr.cell(i, 11).border = tr.cell(i, 12).border = thin
        tr.cell(i, 12).number_format = "0%"
    tr.conditional_formatting.add(
        f"H3:H{tlast}",
        FormulaRule(formula=[f'H3="{late_word}"'], fill=PatternFill("solid", fgColor="F4CCCC")),
    )
    for i, w in enumerate((8, 18, 14, 12, 14, 16, 14, 12, 4, 14, 10, 12), 1):
        tr.column_dimensions[get_column_letter(i)].width = w
    tr.freeze_panes = "A3"
    tr.page_setup.orientation = "landscape"
    tr.page_setup.fitToPage = True
    tr.page_setup.fitToWidth = 1
    tr.page_setup.fitToHeight = 1
    tr.sheet_properties.pageSetUpPr.fitToPage = True

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ------------------------------------------------------------------ raster and metrology

def _font(size: int):
    from PIL import ImageFont
    for name in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
                 "NotoSansCJK-Regular.ttc", "msyh.ttc", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


_RASTER_CACHE: dict[tuple[str, int], list[bytes]] = {}


def raster_pptx(blob: bytes, width: int = 1280) -> list[bytes]:
    """PNG per slide. LibreOffice when it is there, else a local drawing of shapes and text."""
    key = (hashlib.sha256(blob).hexdigest(), width)
    hit = _RASTER_CACHE.get(key)
    if hit is not None:
        return list(hit)
    pngs = _raster_pptx(blob, width)
    if len(_RASTER_CACHE) >= 32:
        _RASTER_CACHE.clear()
    _RASTER_CACHE[key] = pngs
    return list(pngs)


def _raster_pptx(blob: bytes, width: int = 1280) -> list[bytes]:
    from . import refs
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp) / "d.pptx", Path(tmp) / "p"
        src.write_bytes(blob)
        out.mkdir()
        n = refs.render_pptx(src, out, 8)
        pngs = [(out / f"{i:02d}.png").read_bytes() for i in range(1, n + 1) if (out / f"{i:02d}.png").is_file()]
        if pngs:
            return pngs
    return _raster_local(blob, width)


def _raster_local(blob: bytes, width: int = 1280) -> list[bytes]:
    from PIL import Image, ImageDraw
    from pptx import Presentation

    prs = Presentation(io.BytesIO(blob))
    sw, sh = int(prs.slide_width), int(prs.slide_height)
    height = max(1, int(width * sh / sw))
    pngs = []
    for sl in prs.slides:
        im = Image.new("RGB", (width, height), (255, 255, 255))
        dr = ImageDraw.Draw(im)
        sx, sy = width / sw, height / sh

        def box(shape):
            return [shape.left * sx, shape.top * sy, (shape.left + shape.width) * sx, (shape.top + shape.height) * sy]

        for shape in _all_shapes(sl):
            try:
                fill = None
                if shape.fill and shape.fill.type is not None:
                    try:
                        rgb = shape.fill.fore_color.rgb
                        fill = (rgb[0], rgb[1], rgb[2])
                    except Exception:
                        fill = None
                b = box(shape)
                if fill:
                    dr.rectangle(b, fill=fill)
                if getattr(shape, "has_table", False) and shape.has_table:
                    tbl = shape.table
                    rows, cols = len(tbl.rows), len(tbl.columns)
                    cw, ch = (b[2] - b[0]) / max(cols, 1), (b[3] - b[1]) / max(rows, 1)
                    for r in range(rows):
                        for c in range(cols):
                            x0, y0 = b[0] + c * cw, b[1] + r * ch
                            dr.rectangle([x0, y0, x0 + cw, y0 + ch], outline=(180, 180, 180),
                                         fill=(31, 78, 121) if r == 0 else (255, 255, 255))
                            txt = tbl.cell(r, c).text
                            dr.text((x0 + 4, y0 + 3), txt[:40], fill=(255, 255, 255) if r == 0 else (34, 34, 34),
                                    font=_font(12))
                    continue
                t = _shape_text(shape)
                if t:
                    color = (34, 34, 34)
                    try:
                        run = shape.text_frame.paragraphs[0].runs[0]
                        rgb = run.font.color.rgb
                        color = (rgb[0], rgb[1], rgb[2])
                    except Exception:
                        pass
                    size = 14
                    try:
                        size = int(shape.text_frame.paragraphs[0].runs[0].font.size.pt)
                    except Exception:
                        pass
                    dr.text((b[0] + 6, b[1] + 4), t[:200], fill=color, font=_font(max(10, size)))
            except Exception:
                continue
        buf = io.BytesIO()
        im.save(buf, "PNG")
        pngs.append(buf.getvalue())
    return pngs


def _luma(rgb) -> float:
    def lin(channel):
        c = channel / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast_ratio(a, b) -> float:
    l1, l2 = _luma(a), _luma(b)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _png_contrast_ratio(png: bytes) -> float:
    from PIL import Image
    import numpy as np
    im = Image.open(io.BytesIO(png)).convert("RGB")
    arr = np.asarray(im)
    h, w = arr.shape[:2]
    step_y, step_x = max(8, h // 24), max(8, w // 32)
    weak = 0
    patches = 0
    for y in range(0, h - step_y, step_y):
        for x in range(0, w - step_x, step_x):
            patch = arr[y:y + step_y, x:x + step_x].reshape(-1, 3)
            if patch.size == 0:
                continue
            luma = 0.2126 * patch[:, 0] + 0.7152 * patch[:, 1] + 0.0722 * patch[:, 2]
            if luma.max() - luma.min() < 40:
                continue
            dark = tuple(int(v) for v in patch[luma.argmin()])
            light = tuple(int(v) for v in patch[luma.argmax()])
            if _luma(dark) > 0.45 and _luma(light) < 0.7:
                continue
            patches += 1
            if _contrast_ratio(dark, light) < 3.0:
                weak += 1
    return (weak / patches) if patches else 0.0


def _png_contrast(png: bytes, template_png: bytes | None = None) -> list[str]:
    """Page averages miss a bad table. Cell contrast is checked on the deck."""
    return []


def _rgb_of(color) -> tuple[int, int, int] | None:
    try:
        rgb = color.rgb
        text = str(rgb)
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except Exception:
        return None


def _cell_contrast_fails(blob: bytes) -> list[str]:
    from pptx import Presentation
    if not blob:
        return []
    prs = Presentation(io.BytesIO(blob))
    scheme = _theme_scheme(prs)
    fails = []
    for i, sl in enumerate(prs.slides, 1):
        for sh in _all_shapes(sl):
            if not (getattr(sh, "has_table", False) and sh.has_table):
                continue
            seen = set()
            for row in sh.table.rows:
                for cell in row.cells:
                    tc = cell._tc
                    if tc in seen or not (cell.text or "").strip():
                        continue
                    seen.add(tc)
                    fill = _scheme_rgb(cell, scheme)
                    if not fill:
                        try:
                            fill = _rgb_of(cell.fill.fore_color)
                        except Exception:
                            fill = None
                    fill = fill or (255, 255, 255)
                    ink = None
                    for p in cell.text_frame.paragraphs:
                        for run in p.runs:
                            ink = _rgb_of(run.font.color) or ink
                    ink = ink or (34, 34, 34)
                    if _contrast_ratio(ink, fill) < 3.0:
                        fails.append(f"page {i} contrast")
                        return fails
    return fails


def _under_9pt(blob: bytes) -> list[str]:
    from pptx import Presentation
    fails = []
    for i, sl in enumerate(Presentation(io.BytesIO(blob)).slides, 1):
        for sh in _all_shapes(sl):
            frames = []
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                frames.append(sh.text_frame)
            if getattr(sh, "has_table", False) and sh.has_table:
                frames.extend(c.text_frame for row in sh.table.rows for c in row.cells)
            for tf in frames:
                for p in tf.paragraphs:
                    for r in p.runs:
                        if r.font.size and r.font.size.pt < 9 and (r.text or "").strip():
                            fails.append(f"slide {i}: text under 9pt")
                            return fails
    return fails


def _shape_overflow(blob: bytes) -> list[str]:
    from pptx import Presentation
    fails = []
    prs = Presentation(io.BytesIO(blob))
    W, H = prs.slide_width, prs.slide_height
    for i, sl in enumerate(prs.slides, 1):
        boxes = []
        for sh in _all_shapes(sl):
            if sh.left is None:
                continue
            if sh.left < -20000 or sh.top < -20000 or sh.left + sh.width > W + 20000 or sh.top + sh.height > H + 20000:
                fails.append(f"overflow slide {i}")
            if getattr(sh, "has_table", False) and sh.has_table:
                total = sum(int(r.height or 0) for r in sh.table.rows)
                if sh.top + total > H + 20000:
                    fails.append(f"overflow slide {i} table")
            t = _shape_text(sh)
            if t:
                boxes.append((sh.left, sh.top, sh.left + sh.width, sh.top + sh.height, t[:20]))
        for a_i, a in enumerate(boxes):
            for b in boxes[a_i + 1:]:
                ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
                iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
                area = ix * iy
                if area <= 0:
                    continue
                aa = max(1, (a[2] - a[0]) * (a[3] - a[1]))
                ba = max(1, (b[2] - b[0]) * (b[3] - b[1]))
                # a same_map card is a name box that holds its lines box
                held = (a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]) or (b[0] <= a[0] and b[1] <= a[1] and b[2] >= a[2] and b[3] >= a[3])
                if held:
                    continue
                limit = 0.25 if i == 1 else 0.45
                if area / min(aa, ba) > limit:
                    fails.append(f"overlap slide {i}")
                    break
    return fails


def _eval_xlsx(blob: bytes) -> list[str]:
    """Open the workbook, refuse formula errors, check ID links and dropdown."""
    import openpyxl
    from openpyxl.utils import get_column_letter
    fails = []
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    if len(wb.sheetnames) > 2:
        fails.append("more than two sheets")
    if len(wb.sheetnames) < 2:
        fails.append("tracking sheet missing")
        return fails
    plan, track = wb[wb.sheetnames[0]], wb[wb.sheetnames[1]]
    headers = [plan.cell(2, c).value for c in range(1, 16) if plan.cell(2, c).value]
    id_col = next((i for i, h in enumerate(headers, 1) if h in ("ID", "编号", "序号")), 0)
    if not headers or not id_col:
        fails.append("plan header")
        id_col = 1
    ids = []
    r = 3
    while plan.cell(r, id_col).value or plan.cell(r, 1).value:
        if plan.cell(r, id_col).value:
            ids.append(str(plan.cell(r, id_col).value))
        r += 1
        if r > 500:
            break
    if not ids:
        fails.append("plan empty")
    dvs = list(track.data_validations.dataValidation) if track.data_validations else []
    if not dvs:
        fails.append("status dropdown missing")
    r = 3
    n = 0
    while track.cell(r, 1).value:
        n += 1
        for c in range(1, 9):
            v = track.cell(r, c).value
            if isinstance(v, str) and v.startswith("="):
                if any(err in v for err in ("#REF!", "#VALUE!", "#NAME?", "#DIV/0!", "#N/A")):
                    fails.append(f"formula error {v}")
                if c in (1, 2, 3) and wb.sheetnames[0] not in v:
                    fails.append(f"track row {r} does not reference the plan")
        st = track.cell(r, 4).value
        if st and str(st) not in STATUSES and str(st) not in STATUSES_EN:
            fails.append(f"status {st} is not a dropdown value")
        r += 1
    if n != len(ids):
        fails.append("track rows do not match plan IDs")
    # phase completion formulas
    if not (isinstance(track.cell(3, 12).value, str) and str(track.cell(3, 12).value).startswith("=")):
        fails.append("phase completion % missing")
    # evaluate ID links and on-time blanks
    for i, pid in enumerate(ids, 3):
        formula = str(track.cell(i, 1).value or "")
        id_letter = get_column_letter(id_col)
        if pid not in formula and f"{id_letter}{i}" not in formula:
            fails.append(f"ID link {pid}")
        ontime = str(track.cell(i, 8).value or "")
        if not ontime.startswith("=IF("):
            fails.append("on-time formula missing")
        due = track.cell(i, 3).value
        if due in (0, "0"):
            fails.append("empty deadline written as 0")
    return fails


def deadline_once(plan: dict, xlsx: bytes) -> list[str]:
    """Every source deadline ISO appears exactly once on the plan sheet among open items."""
    import openpyxl
    fails = []
    wb = openpyxl.load_workbook(io.BytesIO(xlsx))
    ws = wb[wb.sheetnames[0]]
    heads = [str(ws.cell(2, c).value or "") for c in range(1, 20)]
    due_cols = [i for i, h in enumerate(heads, 1) if h not in ("季度", "Quarter") and (h in ("截止日期", "Due date", "日期", "截止") or "截止" in h)]
    if not due_cols:
        due_cols = [i for i, h in enumerate(heads, 1) if h in ("季度", "Quarter")]
    dues = []
    id_col = next((i for i, h in enumerate(heads, 1) if h in ("ID", "编号", "序号")), 1)
    r = 3
    while ws.cell(r, id_col).value or ws.cell(r, 1).value:
        for c in due_cols or [8]:
            v = ws.cell(r, c).value
            if v not in (None, "", 0, "0"):
                dues.append(str(v)[:10] if re.match(r"20\d{2}-\d{2}-\d{2}", str(v)) else str(v))
        r += 1
    open_dues = [row["due"] for row in plan["items"] if not row.get("done")]
    for d in plan.get("source_deadlines") or []:
        iso = d.get("iso") or ""
        if not iso:
            fails.append(f"unparsed deadline {d.get('raw')}")
            continue
        n = open_dues.count(iso)
        if n < 1:
            fails.append(f"deadline {iso} appears {n} times")
        shown = iso
        if plan.get("show_quarter"):
            from . import require as RQ
            shown = _norm_quarter(RQ.quarter_of(iso))
        if iso not in dues and shown not in dues and iso[:10] not in dues:
            fails.append(f"deadline {iso} missing from xlsx")
    if any(v in (0, "0") for v in dues):
        fails.append("empty deadline written as 0")
    return fails


def _required_terms(request: str, plan: dict | None = None) -> list[str]:
    """The named or quoted term itself, never the instruction phrase around it."""
    terms = []
    t = request or ""
    for m in re.finditer(r"[「『\"“']([^」』\"”']{2,40})[」』\"”']", t):
        bit = m.group(1).strip()
        if bit and bit not in terms:
            terms.append(bit)
    for m in re.finditer(
            r"(?:工具叫|工具是|工具名称|名为|写上|写明|叫做|叫)\s*[「『\"“':：]?\s*([^\s，,。；;」』\"”']{2,40})", t):
        bit = re.sub(r"^(工具叫|工具是|工具名称)", "", m.group(1).strip())
        if bit and bit not in terms and not re.search(r"^(季度|人名|Excel|胶片|幻灯片)$", bit):
            terms.append(bit)
    src = (plan or {}).get("source") or ""

    def keep(num: str) -> bool:
        return bool(num) and len(num) >= 2 and not num.startswith("0")

    for m in re.finditer(r"(?:共|合计|总计|一共|总数|共计)\s*(\d{2,6})", src):
        if keep(m.group(1)) and m.group(1) not in terms:
            terms.append(m.group(1))
    for m in re.finditer(r"(\d{2,6})\s*门\s*课", src):
        if keep(m.group(1)) and m.group(1) not in terms:
            terms.append(m.group(1))
    for m in re.finditer(r"(?:共|合计|总计|一共|总数|共计|total of)?\s*(\d{2,6})\s*(?:门|项)?\s*课程", src, re.I):
        if keep(m.group(1)) and m.group(1) not in terms:
            terms.append(m.group(1))
    for m in re.finditer(r"(?:total of\s*)?(\d{2,6})\s*courses?", src, re.I):
        if keep(m.group(1)) and m.group(1) not in terms:
            terms.append(m.group(1))
    return terms


HARD_MARKS = (
    "leftover", "template", "required term", "missing from", "empty", "duplicate",
    "name ", "still present", "invalid step", "named steps", "quarters not dates",
    "overflow", "off-slide", "instruction phrasing", "placeholder", "xx",
    "overlap", "over each other", "contrast", "unreadable", "blank proof",
    "slot ", "ID ", "region", "shared step",
)


def _hard_faults(fails: list) -> list[str]:
    out = []
    for f in fails or []:
        t = str(f).lower()
        if any(m in t or m in str(f) for m in HARD_MARKS):
            out.append(str(f))
    return out


def quality_of(fid_score, fails: list) -> float | None:
    """One score: fidelity, then hard faults cap it below 80. Missing fidelity is None, never 0."""
    if fid_score is None:
        return None
    try:
        score = float(fid_score)
    except (TypeError, ValueError):
        return None
    hard = _hard_faults(fails)
    if hard:
        score = min(79.0, score - min(30.0, 3.0 * len(hard)))
    return round(max(0.0, score), 1)


def _excel_ids(xlsx: bytes) -> set[str]:
    return set(re.findall(r"P\d{2}", _xlsx_all_text(xlsx)))


def _slide_ids(pptx: bytes) -> set[str]:
    from . import require as RQ
    return set(re.findall(r"P\d{2}", RQ.pptx_text(pptx)))


def _id_mismatch(pptx: bytes, xlsx: bytes) -> list[str]:
    excel = _excel_ids(xlsx)
    fails = []
    for hid in sorted(_slide_ids(pptx)):
        if hid not in excel:
            fails.append(f"ID {hid} on slides is missing from Excel")
    return fails


def _overflow_slot_ids(pptx: bytes, template: bytes | None) -> list[str]:
    """Slots whose text is over capacity, plus the longest body slots when shapes overflow."""
    texts, slot_map = _filled_from_pptx(pptx, template)
    bad = []
    for spec in slot_map:
        text = texts.get(spec["id"]) or ""
        if spec.get("part") != "title" and len(text.replace("\n", "")) > int(spec.get("chars_9pt") or 8):
            bad.append(spec["id"])
    if _overflow_shape_ids(pptx):
        bodies = [s for s in slot_map if s.get("part") == "body"]
        bodies.sort(key=lambda s: len((texts.get(s["id"]) or "").replace("\n", "")), reverse=True)
        for spec in bodies:
            if spec["id"] not in bad:
                bad.append(spec["id"])
            if len(bad) >= 6:
                break
    return bad


def _filled_from_pptx(pptx: bytes, template: bytes | None) -> tuple[dict, list[dict]]:
    from . import deck_like as DL
    sample = DL.Sample(template or pptx)
    slot_map = _slot_map(sample)
    filled_sample = DL.Sample(pptx)
    texts = {}
    for page in filled_sample.pages:
        for x in page.get("slots") or []:
            if x.kind != "text":
                continue
            texts[x.id] = "\n".join(x.was) if x.was else ""
    return texts, slot_map


def _page1_shapes(pptx: bytes) -> list[tuple[str, float, float, float, float]]:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(pptx))
    if not prs.slides:
        return []
    out = []
    for sh in _all_shapes(prs.slides[0]):
        if _is_title_shape(sh) or sh.left is None:
            continue
        text = _shape_text(sh).strip()
        if not text:
            continue
        out.append((text, float(sh.left), float(sh.top), float(sh.left + sh.width), float(sh.top + sh.height)))
    return out


def _page1_step_regions(pptx: bytes, named: list[str], plan: dict) -> list[str]:
    """Each named step owns the page 1 section under its exact heading. Cards follow geometry."""
    if not named:
        return []
    shapes = _page1_shapes(pptx)
    if not shapes:
        return [f"step {s} missing from its own page 1 region" for s in named]
    from pptx import Presentation
    slide_w = float(Presentation(io.BytesIO(pptx)).slide_width)
    fails = []
    heads = []
    order = sorted((s for s in named if s), key=len, reverse=True)

    def step_of(text):
        t = (text or "").strip()
        for step in order:
            if t == step or t.startswith(step):
                return step
        return ""

    for step in named:
        if not any(s[0].strip() == step for s in shapes):
            fails.append(f"step {step} missing from its own page 1 region")
    for shape in shapes:
        step = step_of(shape[0])
        if step and not re.search(r"P\d{2}", shape[0]):
            heads.append((step, shape))
    if len({h[0] for h in heads}) < len(named) and not fails:
        fails.append("named steps share one page 1 region")
    by_id = {str(r.get("id") or ""): r for r in (plan.get("items") or [])}
    ordered = sorted(heads, key=lambda h: (h[1][2], h[1][1]))

    def _contains(outer, inner):
        return (outer[1] <= inner[1] and outer[2] <= inner[2]
                and outer[3] >= inner[3] and outer[4] >= inner[4]
                and (outer[3] - outer[1]) * (outer[4] - outer[2]) > (inner[3] - inner[1]) * (inner[4] - inner[2]))

    sections = []
    for step, head in ordered:
        holders = [s for s in shapes if _contains(s, head)]
        rect = min(holders, key=lambda s: (s[3] - s[1]) * (s[4] - s[2])) if holders else None
        left, top, right, bot = (rect[1], rect[2], rect[3], rect[4]) if rect else (head[1], head[2], head[3], head[4])
        same_row = [h for _s, h in ordered if abs(h[2] - head[2]) < 400000]
        lefts = sorted(h[1] for h in same_row)
        rights = sorted(h[3] for h in same_row)
        if not rect:
            prev = [x for x in rights if x < head[1]]
            nxt = [x for x in lefts if x > head[3]]
            left = ((prev[-1] + head[1]) / 2) if prev else 0
            right = ((head[3] + nxt[0]) / 2) if nxt else slide_w
            below = [h[2] for _s, h in ordered if h[2] > head[2] + 200000 and not (h[3] < left or h[1] > right)]
            bot = min(below) if below else max(s[4] for s in shapes)
        sections.append((step, left, top, right, bot, head[2]))

    def section_of(card):
        cx = (card[1] + card[3]) / 2
        cy = (card[2] + card[4]) / 2
        best = ""
        best_dy = None
        for step, left, top, right, bot, head_top in sections:
            if cy + 2 < head_top:
                continue
            if not (left <= cx <= right and top - 20000 <= cy <= bot + 20000):
                continue
            dy = cy - head_top
            if best_dy is None or dy < best_dy:
                best, best_dy = step, dy
        return best

    for card in shapes:
        ids = re.findall(r"P\d{2}", card[0])
        if not ids or card[0].strip() in named:
            continue
        step = section_of(card)
        if not step:
            fails.append(f"card {ids[0]} is not in a page 1 region")
            continue
        for hid in ids:
            row = by_id.get(hid) or {}
            row_step = str(row.get("step") or "")
            if row_step and row_step != step and step not in row_step and row_step not in step:
                fails.append(f"card {hid} is not under step {step}")
    return fails


def _page2_structure(pptx: bytes, plan: dict, named: list[str], template: bytes | None = None) -> list[str]:
    """Page 2 keeps the template step labels and does not repeat an action ID."""
    from . import require as RQ
    pages = RQ.pptx_pages(pptx)
    if len(pages) < 2:
        return ["page 2 missing"]
    page = pages[1] or ""
    fails = []
    steps = []
    if template:
        tmpl_pages = RQ.pptx_pages(template)
        tmpl = tmpl_pages[1] if len(tmpl_pages) > 1 else ""
        for step in list(named) + [str(r.get("step") or "") for r in (plan.get("items") or [])]:
            if step and step in tmpl and step not in steps:
                steps.append(step)
        if not steps:
            for step in ("学", "训", "战"):
                if step in tmpl:
                    steps.append(step)
    for step in steps:
        if step and step not in page:
            fails.append(f"step {step} missing from page 2")
    seen = {}
    for line in page.splitlines():
        for hid in set(re.findall(r"P\d{2}", line)):
            seen[hid] = seen.get(hid, 0) + 1
            if seen[hid] > 1:
                fails.append(f"ID {hid} appears twice on page 2")
    return fails


def _page1_text_overflow(blob: bytes) -> list[str]:
    from pptx import Presentation
    if not blob:
        return []
    prs = Presentation(io.BytesIO(blob))
    if not prs.slides:
        return []
    for sh in _all_shapes(prs.slides[0]):
        if _is_title_shape(sh):
            continue
        if _text_overflows_box(sh):
            return ["overflow slide 1"]
    return []


def _title_count_fails(plan: dict, xlsx: bytes) -> list[str]:
    n = len(plan.get("items") or [])
    titles = [
        str(plan.get("title") or ""),
        str((plan.get("words") or {}).get("title") or ""),
    ]
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(xlsx), data_only=False)
        titles.append(str(wb.active["A1"].value or ""))
    except Exception:
        pass
    fails = []
    for title in titles:
        m = re.search(r"(\d+)\s*项", title or "")
        if m and int(m.group(1)) != n:
            fails.append(f"title action count {m.group(1)} is not {n}")
    return fails


def _repair_blank_proof(plan: dict, extracted: dict, ask, request: str) -> dict:
    blanks = [r for r in (plan.get("items") or []) if not str(r.get("evidence_quote") or "").strip()]
    if not blanks or ask is None:
        return plan
    prompt = (
        "Repair only the blank proof on these rows. Keep every ID, date, status and other field. "
        "Return JSON with an actions array of the repaired rows only.\n"
        "User request:\n" + (request or "") + "\n\nSource document:\n" + source_text(extracted) + "\n"
        "Rows:\n" + json.dumps(blanks, ensure_ascii=False)
    )
    try:
        raw = _call_ask(ask, EXTRACT_SYSTEM, prompt, "actions")
        rows = raw.get("actions") if isinstance(raw, dict) else None
        by = {str(r.get("id") or ""): r for r in (rows or []) if isinstance(r, dict)}
        items = []
        for row in plan.get("items") or []:
            got = by.get(str(row.get("id") or ""))
            if got and str(got.get("evidence_quote") or "").strip() and not str(row.get("evidence_quote") or "").strip():
                row = dict(row)
                row["evidence_quote"] = str(got.get("evidence_quote") or "")
                if got.get("evidence") and not row.get("evidence"):
                    row["evidence"] = got.get("evidence")
            items.append(row)
        plan["items"] = items
        plan["actions"] = action_list(plan)
    except Exception:
        pass
    return plan


def _rewrite_plan_fields(ask, plan: dict, people: list[dict]) -> dict:
    names = [p.get("name") for p in people or [] if p.get("name") and p.get("name") != p.get("role")]
    if ask is None or not names:
        return plan
    rows = list(plan.get("items") or [])
    chunks = [rows[i:i + 4] for i in range(0, max(len(rows), 1), 4)] or [[]]
    for chunk in chunks:
        payload = {
            "title": plan.get("title") or "",
            "words_title": (plan.get("words") or {}).get("title") or "",
            "items": [{k: r.get(k) for k in ("id", "item", "action", "target", "owner", "evidence",
                                             "evidence_quote", "phase", "capability")}
                      for r in chunk],
        }
        blob = json.dumps(payload, ensure_ascii=False)
        if not any(n in blob for n in names):
            continue
        prompt = (
            "Rewrite every person, customer or organization name out of this JSON. "
            "Keep the same keys and IDs. A title must stay a natural title, for example 试用期培养计划. "
            f"The action list has {len(rows)} rows. If the title names a count, that count must be {len(rows)}. "
            "Do not write 同事 试用期培养计划 or 客户、客户、客户. "
            "Return JSON with the same keys.\n"
            "Names:\n" + json.dumps([{"name": p.get("name"), "role": p.get("role"), "kind": p.get("kind")}
                                     for p in people], ensure_ascii=False)
            + "\nText:\n" + blob
        )
        for _try in range(2):
            try:
                raw = _call_ask(ask, SYSTEM, prompt, "unname")
                got = raw if isinstance(raw, dict) else {}
                if got.get("text") and not got.get("items"):
                    try:
                        parsed = json.loads(str(got.get("text") or ""))
                        if isinstance(parsed, dict):
                            got = parsed
                    except ValueError:
                        pass
                text = json.dumps(got, ensure_ascii=False)
                if not got or not _name_gone(text, names) or _awkward_rewrite(text):
                    continue
                if got.get("title"):
                    title = str(got.get("title"))
                    hit = re.search(r"(\d+)\s*项", title)
                    if hit and int(hit.group(1)) != len(rows):
                        continue
                    plan["title"] = title
                words = dict(plan.get("words") or {})
                if got.get("words_title"):
                    words["title"] = str(got.get("words_title"))
                    plan["words"] = words
                by = {str(r.get("id") or ""): r for r in (got.get("items") or []) if isinstance(r, dict)}
                items = []
                for row in plan.get("items") or []:
                    nxt = dict(row)
                    src = by.get(str(row.get("id") or ""))
                    if src:
                        for k in ("item", "action", "target", "owner", "evidence", "evidence_quote", "phase", "capability"):
                            if src.get(k):
                                nxt[k] = src.get(k)
                    items.append(nxt)
                plan["items"] = items
                plan["actions"] = action_list(plan)
                break
            except Exception:
                pass
    return plan


def gate(pptx: bytes, xlsx: bytes, plan: dict, template: bytes | None = None, request: str = "") -> dict:
    """Metrology: PNG overflow/overlap/contrast, xlsx formulas, deadlines once, no xx."""
    from . import require as RQ
    from . import same_fidelity as F
    fails = []
    pngs = raster_pptx(pptx)
    tmpl_pngs = raster_pptx(template) if template else []
    if len(pngs) != 2:
        fails.append(f"expected 2 page pictures, got {len(pngs)}")
    pages = []
    for i, png in enumerate(pngs, 1):
        q = F.quality(png)
        extra = _png_contrast(png, tmpl_pngs[i - 1] if i - 1 < len(tmpl_pngs) else None)
        page_fails = list(q.get("fails") or []) + extra
        pages.append({"n": i, "fails": page_fails, "ok": not page_fails})
        fails.extend(f"page {i} {f}" for f in page_fails)
    fails.extend(_cell_contrast_fails(pptx))
    fails.extend(_shape_overflow(pptx))
    fails.extend(_page1_text_overflow(pptx))
    fails.extend(_title_count_fails(plan, xlsx))
    fails.extend(leftover_placeholders(pptx))
    fails.extend(leftover_template(pptx, template, plan))
    fails.extend(_rewritten_titles(pptx, template, plan))
    fails.extend(_empty_table_cells(pptx))
    fails.extend(invented_evidence(pptx, xlsx, plan))
    fails.extend(_under_9pt(pptx))
    fails.extend(_kept_shapes(pptx, template))
    fails.extend(_eval_xlsx(xlsx))
    fails.extend(deadline_once(plan, xlsx))
    fails.extend(_id_mismatch(pptx, xlsx))
    if template:
        try:
            filled, slot_map = _filled_from_pptx(pptx, template)
            if slot_map:
                fails.extend(_check_slots(filled, slot_map, plan, request))
        except Exception:
            pass
    from . import deck_like as DL
    from . import same_map
    fails.extend(f"page {n}: \"{a}\" and \"{b}\" printed over each other"
                 for n, a, b, deep in same_map.clashes(DL.Sample(pptx), DL.height, DL.width, DL._side) if deep >= 1)
    if request:
        parsed = RQ.parse(request)
        pages_txt = RQ.pptx_pages(pptx)
        fails.extend(RQ.check(RQ.pptx_text(pptx) + "\n" + RQ.xlsx_text(xlsx), parsed, [], ["pptx", "xlsx"], allow_dates=True))
        fails.extend(RQ.check_pages(pages_txt, parsed))
        slides = "\n".join(pages_txt)
        for term in _required_terms(request, plan):
            if term and term not in slides:
                fails.append(f"required term {term} missing from slides")
        for fault in plan.get("table_faults") or []:
            fails.append(fault)
        book = RQ.xlsx_text(xlsx)
        for col in parsed.get("xlsx_cols") or []:
            if col and col not in book:
                fails.append(f"column {col} missing")
        for i, page in enumerate(pages_txt, 1):
            leftover = _quarters_on_slide(page or "", plan)
            if parsed.get("quarters") and leftover:
                fails.append(f"page {i} quarters not dates")
        if parsed.get("tool") == "xlsx" and not xlsx:
            fails.append("tool xlsx missing")
        if parsed.get("tool") == "pptx" and not pptx:
            fails.append("tool pptx missing")
        named = [s for s in (parsed.get("named") or []) if s]
        if named:
            book = RQ.xlsx_text(xlsx)
            for step in named:
                if step not in slides:
                    fails.append(f"step {step} missing from slides")
            fails.extend(_page1_step_regions(pptx, named, plan))
            fails.extend(_page2_structure(pptx, plan, named, template))
            for r in plan.get("items") or []:
                step = str(r.get("step") or "")
                if step and step not in named:
                    fails.append(f"invalid step {step}")
            if re.search(r"(?<![\u4e00-\u9fff])[学训](?![\u4e00-\u9fff])", book) and not set(named) & {"学", "训"}:
                fails.append("invalid step in Excel")
        slides_all = "\n".join(pages_txt)
        if re.search(r"工具叫|用季度|不用时间线|不要人名", slides_all):
            fails.append("instruction phrasing on slides")
        fails.extend(_page2_structure(pptx, plan, named, template))
    for r in plan.get("items") or []:
        if not str(r.get("evidence_quote") or "").strip():
            fails.append(f"blank proof {r.get('id') or ''}".strip())
    fid = {"score": None, "ok": True}
    if template and pngs:
        try:
            fid = F.compare_pages(tmpl_pngs or raster_pptx(template), pngs, see=None)
        except Exception as e:
            fid = {"score": None, "ok": False, "why": str(e)}
    fails = list(dict.fromkeys(str(f) for f in fails))
    hard = _hard_faults(fails)
    score = quality_of((fid or {}).get("score"), fails)
    return {"ok": not fails, "fails": fails, "pages": pages, "pngs": len(pngs), "fidelity": fid,
            "score": score, "hard": hard, "quality": {"score": score, "hard": hard, "fidelity": (fid or {}).get("score")}}


# ------------------------------------------------------------------ run

def default_ask():
    from .cases import ai
    if not ai.ready()[0]:
        return None

    def ask(system, prompt, need, images=None):
        from . import kb_fill
        # need="plan" is not a key the wording prompt asks for. Accept title/wording/cards.
        from . import ask_schema
        # wording historically used need plan/title; the schema for title is the wording object
        want = None if need in (None, "plan") else ("wording" if need in ("title", "wording") else need)
        tokens = {"wording": 24000, "title": 12000, "cards": 16000, "slots": 20000, "actions": 20000,
                  "headers": 4000, "people": 4000, "facts": 8000, "regions": 4000, "unname": 4000,
                  "table": 12000}.get(want or "", 8000)
        if images:
            tokens = max(tokens, 16000)
        got = kb_fill.ask(system, prompt, tokens, want, images)
        if want:
            got = ask_schema.unwrap(got, want)
        elif isinstance(got, dict) and isinstance(got.get("plan"), dict):
            got = got["plan"]
        return got
    return ask


def run(docx: bytes, template: bytes, request: str = "", ask=None, lang: str = "zh", log=lambda t: None) -> dict:
    from . import require as RQ
    extracted = extract_docx(docx)
    if not looks_like_plan(extracted):
        raise PlanPackError("this document does not look like a scattered plan")
    if slide_count(template) != 2:
        raise PlanPackError("the template needs 2 slides")
    calls: list[dict] = []
    ask_t = _track_ask(ask, calls)
    parsed = RQ.parse(request, ask_t)
    plan, extract_rep = make_plan(extracted, request, ask_t, log)
    if not plan["items"]:
        raise PlanPackError("no plan items found in the tables")
    plan["people"] = _people(extracted)
    tagged_names = [p["name"] for p in plan.get("people") or [] if p.get("name") and p.get("name") != p.get("role")]
    plan["tagged_names"] = tagged_names
    plan["request"] = request
    words, model_rep = ask_wording(plan, ask_t, log, request)
    plan = apply_wording(plan, words)
    plan = apply_request(plan, request)
    if parsed.get("named"):
        plan["steps"] = list(parsed["named"])
    if parsed.get("xlsx_cols"):
        plan["xlsx_cols"] = list(parsed["xlsx_cols"])
    plan["actions"] = action_list(plan)
    pptx = fill_deck(template, plan, ask_t, log, request)
    plan["slides_filled"] = True
    over = _overflow_slot_ids(pptx, template)
    if ask_t is not None and (over or _overflow_shape_ids(pptx)):
        plan["reuse_slots"] = True
        plan["shorten_slots"] = True
        plan["overflow_slots"] = over
        try:
            pptx = fill_deck(template, plan, ask_t, log, request)
        except Exception:
            pass
        plan["shorten_slots"] = False
        plan["overflow_slots"] = []
    pptx = _fit_after_render(pptx, template)
    xlsx = build_xlsx(plan, lang)
    report = gate(pptx, xlsx, plan, template, request)
    if any(("overflow" in str(f) or "over capacity" in str(f) or "overlap" in str(f)
            or "over each other" in str(f)) for f in (report.get("fails") or [])) and ask_t is not None:
        plan["reuse_slots"] = True
        plan["shorten_slots"] = True
        plan["overflow_slots"] = _overflow_slot_ids(pptx, template)
        pptx = fill_deck(template, plan, ask_t, log, request)
        pptx = _fit_after_render(pptx, template)
        report = gate(pptx, xlsx, plan, template, request)
        plan["shorten_slots"] = False
    repaired = False
    kept_pptx, kept_xlsx, kept_report, kept_plan = pptx, xlsx, report, plan
    kept_table = list(plan.get("table_rows") or [])
    kept_slots = dict(plan.get("model_slots") or {})
    if not report["ok"] and ask_t is not None:
        plan = dict(plan)
        plan["reuse_slots"] = True
        plan["model_slots"] = kept_slots
        fails_now = [str(f) for f in (report.get("fails") or [])]
        table_bad = any(("table" in f or "empty" in f or "duplicate" in f or "leftover" in f) for f in fails_now)
        if table_bad:
            plan["reuse_table"] = False
            plan["table_rows"] = []
        else:
            plan["reuse_table"] = True
            plan["table_rows"] = kept_table
        if any(("section" in f or "region" in f or "quarter" in f) for f in fails_now):
            plan.pop("step_regions", None)
        try:
            pptx = fill_deck(template, plan, ask_t, log, request)
            pptx = _fit_after_render(pptx, template)
            xlsx = build_xlsx(plan, lang)
            report = gate(pptx, xlsx, plan, template, request)
            model_rep = {**model_rep, "repair": "slots"}
        except Exception as e:
            model_rep = {**model_rep, "repair_error": str(e)}
            pptx, xlsx, report, plan = kept_pptx, kept_xlsx, kept_report, kept_plan
        before = kept_report.get("score")
        after = report.get("score")
        filled_now = sum(1 for row in (plan.get("table_rows") or []) if not _row_empty(row))
        filled_kept = sum(1 for row in kept_table if not _row_empty(row))
        worse = after is None or (before is not None and after <= before) or filled_now < filled_kept
        if worse:
            pptx, xlsx, report, plan = kept_pptx, kept_xlsx, kept_report, kept_plan
            repaired = False
        else:
            repaired = True
    targeted = [str(f) for f in (report.get("fails") or [])
                if "required term" in str(f) or "quarters not dates" in str(f) or "blank proof" in str(f)]
    if targeted and ask_t is not None:
        plan = dict(plan)
        plan["reuse_slots"] = True
        plan["model_slots"] = dict(plan.get("model_slots") or kept_slots)
        if any("quarters not dates" in f or "required term" in f for f in targeted):
            plan["shorten_slots"] = False
        try:
            if any("blank proof" in f for f in targeted):
                plan = _repair_blank_proof(plan, extracted, ask_t, request)
            pptx = fill_deck(template, plan, ask_t, log, request)
            pptx = _fit_after_render(pptx, template)
            xlsx = build_xlsx(plan, lang)
            report = gate(pptx, xlsx, plan, template, request)
            model_rep = {**model_rep, "repair": "targeted"}
        except Exception as e:
            model_rep = {**model_rep, "repair_error": str(e)}
    if not report["ok"] and not repaired and ask is None:
        kept = plan.get("words")
        plan = apply_wording(build_plan(extracted), kept or fallback_wording(build_plan(extracted)))
        plan = apply_request(plan, request)
        plan["source"] = source_text(extracted)
        plan["actions"] = action_list(plan)
        pptx = fill_deck(template, plan, ask_t, log, request)
        pptx = _fit_after_render(pptx, template)
        xlsx = build_xlsx(plan, lang)
        report = gate(pptx, xlsx, plan, template, request)
    if ask_t is not None and any("required term" in str(f) for f in (report.get("fails") or [])):
        plan = dict(plan)
        plan["reuse_slots"] = True
        try:
            pptx = fill_deck(template, plan, ask_t, log, request)
            pptx = _fit_after_render(pptx, template)
            xlsx = build_xlsx(plan, lang)
            report = gate(pptx, xlsx, plan, template, request)
        except Exception:
            pass
    faults = RQ.check(RQ.pptx_text(pptx) + "\n" + RQ.xlsx_text(xlsx), parsed, [], ["pptx", "xlsx"], allow_dates=True)
    report["merges"] = list(plan.get("merges") or [])
    if parsed.get("quarters"):
        for i, page in enumerate(RQ.pptx_pages(pptx), 1):
            if _quarters_on_slide(page or "", plan):
                faults.append(f"page {i} quarters not dates")
    slides = "\n".join(RQ.pptx_pages(pptx))
    for term in _required_terms(request, plan):
        if term and term not in slides:
            faults.append(f"required term {term} missing from slides")
    if faults:
        report["ok"] = False
        report["fails"] = list(dict.fromkeys(list(report.get("fails") or []) + faults))
        report["require"] = faults
        report["hard"] = _hard_faults(report["fails"])
        report["score"] = quality_of((report.get("fidelity") or {}).get("score"), report["fails"])
        report["quality"] = {"score": report["score"], "hard": report["hard"],
                             "fidelity": (report.get("fidelity") or {}).get("score")}
    if ask is not None and extract_rep.get("extract") == "rules-fallback":
        report["ok"] = False
        report["fails"] = list(dict.fromkeys(list(report.get("fails") or []) + ["规则回退：模型没有抽出行动清单"]))
    errors = [c["error"] for c in calls if c.get("error")]
    raws = []
    try:
        from . import kb_fill
        raws = kb_fill.take_raw()
    except Exception:
        raws = []
    for c in calls:
        if c.get("raw"):
            raws.append({"need": c.get("need"), "raw": c.get("raw"), "ok": not c.get("error"), "error": c.get("error") or ""})
    slots_ok = bool(plan.get("model_slots"))
    cards_ok = any(c.get("need") == "cards" and not c.get("error") for c in calls) or slots_ok
    wording_ok = (model_rep.get("model") != "fallback") if ask is not None else False
    model_rep = {
        "extract": {"ok": extract_rep.get("ok", extract_rep.get("extract") == "model"),
                    "extract": extract_rep.get("extract"), "issues": extract_rep.get("issues") or []},
        "wording": {"ok": wording_ok, "model": model_rep.get("model"), "issues": model_rep.get("issues") or []},
        "cards": {"ok": cards_ok or ask is None, "calls": sum(1 for c in calls if c.get("need") == "cards")},
        "slots": {"ok": bool(plan.get("model_slots")) or ask is None,
                  "calls": sum(1 for c in calls if c.get("need") == "slots")},
        "repair": {"ok": repaired, "error": model_rep.get("repair_error") or ""},
        "calls": len(calls),
        "name": _model_name() if ask is not None else "",
        "errors": errors,
        "model": model_rep.get("model"),
    }
    report.update(model=model_rep, items=len(plan["items"]), request=request, formats=["pptx", "xlsx"],
                  calls=calls, extract=extract_rep, raw=raws, model_slots=plan.get("model_slots") or {})
    return {"pptx": pptx, "xlsx": xlsx, "plan": plan, "report": report, "pngs": raster_pptx(pptx)}


def extracted_people(extracted: dict) -> list[dict]:
    return _people(extracted)


def _group_faults(fails: list) -> str:
    groups: dict[str, list[str]] = {}
    for f in fails or []:
        t = str(f)
        if "规则回退" in t:
            key = "规则回退"
        elif "leftover" in t or "template" in t or "xx" in t.lower() or "placeholder" in t:
            key = "模板残留"
        elif "invented" in t or "evidence" in t:
            key = "证据"
        elif "step" in t or "步骤" in t or "quarter" in t or "Excel" in t or "xlsx" in t:
            key = "请求"
        elif "xlsx" in t or "formula" in t or "deadline" in t or "sheet" in t:
            key = "表格"
        elif "page" in t or "slide" in t or "overflow" in t or "overlap" in t or "9pt" in t:
            key = "页面"
        else:
            key = "其他"
        groups.setdefault(key, []).append(t)
    return "；".join(f"{k}：{'、'.join(v)}" for k, v in groups.items())


def apply_request(plan: dict, request: str) -> dict:
    """Repair the plan so the request holds: quarters, no names, named steps, asked columns."""
    from . import require as RQ
    need = RQ.parse(request)
    plan = dict(plan)
    items = [dict(r) for r in plan.get("items") or []]
    if need.get("quarters"):
        for r in items:
            if r.get("due_show"):
                r["due_show"] = _norm_quarter(str(r.get("due_show") or ""))
                continue
            if r.get("due"):
                r["due_show"] = _norm_quarter(RQ.quarter_of(r.get("due") or ""))
            elif r.get("due_raw"):
                r["due_show"] = r.get("due_raw")
    words = dict(plan.get("words") or fallback_wording(plan))
    named = [s for s in (need.get("named") or []) if s]
    source_steps = [s for s in (plan.get("steps") or []) if s]
    n = need.get("n_steps") or (len(named) if named else 0)
    if n or named:
        labels = named or source_steps
        steps = []
        by = []
        for r in items:
            key = r.get("step") or r.get("phase") or ""
            if key and key not in by:
                by.append(key)
        labels = labels or by
        for i, name in enumerate(labels):
            part = [r for r in items if (r.get("step") or r.get("phase") or "") == name]
            if not part and not any(r.get("step") for r in items):
                part = []
            ids = " ".join(r["id"] for r in part)
            due = (part[0].get("due_show") or part[0].get("due") or "") if part else ""
            line = f"第{i + 1}步 {name} {ids} {due}".strip() if not str(name).startswith("第") else f"{name} {ids} {due}".strip()
            steps.append(line)
        words["actions"] = steps
        plan["steps"] = labels
    elif need.get("quarters"):
        words["actions"] = [f"{r['id']} {r['item']} ({r.get('due_show') or r.get('due') or ''})".strip()
                            for r in items if not r.get("done")][:8]
    if need.get("xlsx_cols"):
        plan["xlsx_cols"] = list(need["xlsx_cols"])
    plan["items"] = items
    plan["words"] = words
    plan["show_quarter"] = bool(need.get("quarters"))
    return plan


def into_same(store, pid, x, d, sd, s, p, blob, papers, t0, log, known, more) -> dict:
    """Write a SAME MODE run: 2-page pptx plus the workbook as the companion table."""
    import time
    from . import same as S

    docs = [(n, b) for n, b in papers if n.lower().endswith(".docx")]
    if not docs:
        raise S.SameError("计划整理需要一份 Word 计划")
    ask = default_ask()
    lang = getattr(x, "lang", "zh") or "zh"
    got = run(docs[0][1], blob, x.request, ask, lang, log)
    rd = d / "runs" / __import__("secrets").token_hex(6)
    rd.mkdir(parents=True)
    (rd / "out.pptx").write_bytes(got["pptx"])
    (rd / "out.xlsx").write_bytes(got["xlsx"])
    raw_dir = rd / "model"
    raw_dir.mkdir(exist_ok=True)
    for i, rec in enumerate(got["report"].get("raw") or [], 1):
        (raw_dir / f"{i:02d}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), "utf-8")
    n = S._previews(rd, "pptx", got["pptx"])
    if not n:
        for i, png in enumerate(got.get("pngs") or [], 1):
            from PIL import Image
            im = Image.open(io.BytesIO(png)).convert("RGB")
            im.save(rd / f"p{i:02d}.jpg", "JPEG", quality=82)
            n = i
    report = {
        "ok": bool(got["report"].get("ok")),
        "kind": "plan-pack",
        "fails": got["report"].get("fails") or [],
        "model": got["report"].get("model"),
        "items": got["report"].get("items"),
        "fidelity": got["report"].get("fidelity") or {},
        "score": got["report"].get("score"),
        "hard": got["report"].get("hard") or [],
        "more": [{"name": "Excel（计划与跟踪）", "en": "Excel (plan and track)",
                  "url": f"/api/same/projects/{pid}/runs/{rd.name}/table?download=1"}],
        "formats": ["pptx", "xlsx"],
        "require": got["report"].get("require") or [],
        "pages": got["report"].get("pages") or [],
        "calls": got["report"].get("calls") or [],
        "extract": got["report"].get("extract") or {},
        "model_slots": got["report"].get("model_slots") or {},
    }
    run_meta = {"at": time.time(), "sample": s.get("name"), "kind": "deck", "ext": "pptx", "request": x.request,
                "seconds": round(time.time() - t0), "calls": len(got["report"].get("calls") or []),
                "previews": n, "report": report, "how": "same", "sample_id": x.sample, "lang": lang, **(more or {})}
    S._write(rd / "run.json", run_meta)
    S._write(rd / "plan.json", {"items": [{k: r[k] for k in r if k != "due_raw"} for r in got["plan"]["items"]],
                                "deadlines": got["plan"]["source_deadlines"]})
    (rd / "record.md").write_text(
        f"# plan pack\n\nrequest: {x.request}\nitems: {report['items']}\nok: {report['ok']}\nfails: {report['fails']}\n",
        "utf-8")
    s["requests"] = [x.request, *[q for q in s.get("requests") or [] if q != x.request]][:5]
    s["used"] = time.time()
    S._write(sd / "sample.json", s)
    if not report["ok"]:
        why = _group_faults(report["fails"])
        if any("规则回退" in str(f) for f in report["fails"]):
            raise S.SameError("规则回退：模型没有抽出行动清单。" + why)
        raise S.SameError("计划整理未通过检查：" + why)
    return {**run_meta, "id": rd.name}


def demo_files(folder: Path) -> tuple[Path, Path]:
    """Write the invented fixture into folder."""
    import sys
    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from tests.plan_pack_fixture import plan_docx, template_pptx
    folder.mkdir(parents=True, exist_ok=True)
    docx, pptx = folder / "plan.docx", folder / "template.pptx"
    docx.write_bytes(plan_docx())
    pptx.write_bytes(template_pptx())
    return docx, pptx


def _git_sha() -> str:
    import subprocess
    try:
        got = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
        return (got.stdout or "").strip() or "unknown"
    except Exception:
        return "unknown"


def _eval_pair(folder: Path) -> tuple[Path, Path, str]:
    docs = sorted(folder.glob("*.docx"))
    decks = sorted(folder.glob("*.pptx"))
    req = folder / "request.txt"
    if not docs or not decks or not req.is_file():
        raise PlanPackError("eval dir needs a .docx, a .pptx and request.txt")
    return docs[0], decks[0], req.read_text("utf-8").strip()


def eval_dir(folder: Path) -> dict:
    """Run one local pair through the front page and append the score. The dir stays off the repo."""
    import os
    from . import same
    from .work import desk

    folder = Path(folder)
    docx, pptx, request = _eval_pair(folder)
    store = Path(tempfile.mkdtemp(prefix="plan-eval-"))
    old = os.environ.get("DECK_STUDIO_STORE")
    os.environ["DECK_STUDIO_STORE"] = str(store)
    try:
        ch = desk.new_chat(store)
        pid, cid = ch["pid"], ch["cid"]
        same.add_file(store, pid, docx.name, docx)
        same.add_file(store, pid, pptx.name, pptx)
        plan = desk.send(store, pid, cid, request, [])
        err = ""
        run_id = ""
        try:
            out = desk.go(store, pid, cid, plan["id"], {})
            run_id = out.get("run") or ""
        except Exception as e:
            err = str(e)
            runs = sorted((store / "same" / "projects" / pid / "runs").glob("*/run.json"),
                          key=lambda p: p.stat().st_mtime)
            run_id = runs[-1].parent.name if runs else ""
        rd = store / "same" / "projects" / pid / "runs" / run_id
        meta = json.loads((rd / "run.json").read_text("utf-8")) if run_id and (rd / "run.json").is_file() else {}
        report = meta.get("report") or {}
        fails = list(report.get("fails") or [])
        score = report.get("score")
        if score is None:
            score = quality_of((report.get("fidelity") or {}).get("score"), fails)
        row = {"sha": _git_sha(), "score": score, "ok": bool(report.get("ok")),
               "faults": fails, "hard": list(report.get("hard") or _hard_faults(fails)),
               "formula": QUALITY_FORMULA}
        if score is None:
            row["error"] = err or "missing score"
            row["ok"] = False
        elif err:
            row["error"] = err
        log = folder / "scores.jsonl"
        best = None
        if log.is_file():
            for line in log.read_text("utf-8").splitlines():
                try:
                    prev = json.loads(line)
                except ValueError:
                    continue
                if prev.get("score") is None:
                    continue
                if prev.get("formula") != QUALITY_FORMULA:
                    continue
                best = prev["score"] if best is None else max(best, prev["score"])
        with log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        row["best"] = best
        row["dropped"] = bool(score is not None and best is not None and float(score) < float(best))
        return row
    finally:
        if old is None:
            os.environ.pop("DECK_STUDIO_STORE", None)
        else:
            os.environ["DECK_STUDIO_STORE"] = old


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Scattered plan docx + 2-slide template -> pptx and xlsx")
    ap.add_argument("docx", nargs="?", help="scattered plan .docx")
    ap.add_argument("pptx", nargs="?", help="2-slide template .pptx")
    ap.add_argument("-o", "--out", default="out/plan-pack")
    ap.add_argument("--demo", action="store_true", help="build the invented fixture, then run")
    ap.add_argument("--eval", dest="eval_dir", default="", help="local dir with docx, pptx and request.txt")
    ap.add_argument("--lang", default="zh")
    a = ap.parse_args(argv)
    if a.eval_dir:
        got = eval_dir(Path(a.eval_dir))
        print(json.dumps(got, ensure_ascii=False))
        return 1 if got.get("dropped") or got.get("error") or got.get("score") is None else 0
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.demo:
        docx, pptx = demo_files(out)
    else:
        if not a.docx or not a.pptx:
            ap.error("give plan.docx and template.pptx, or --demo")
        docx, pptx = Path(a.docx), Path(a.pptx)
    got = run(docx.read_bytes(), pptx.read_bytes(), "整理这份试用期计划", default_ask(), a.lang, print)
    (out / "out.pptx").write_bytes(got["pptx"])
    (out / "out.xlsx").write_bytes(got["xlsx"])
    for i, png in enumerate(got.get("pngs") or [], 1):
        (out / f"p{i:02d}.png").write_bytes(png)
    (out / "report.json").write_text(json.dumps({k: v for k, v in got["report"].items() if k != "pngs"},
                                                ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps({"ok": got["report"]["ok"], "fails": got["report"]["fails"], "out": str(out)}, ensure_ascii=False))
    return 0 if got["report"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

