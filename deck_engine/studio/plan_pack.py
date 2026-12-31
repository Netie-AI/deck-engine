"""Scattered plan papers plus a 2-slide template: one clean deck and one workbook.

SAME MODE takes this path when a 2-slide pptx is the format and a docx holds a plan
spread over several tables (goals, phases, deadlines, criteria, courses, exams, done work).

Deterministic: table extraction, date normalisation, IDs, the action list, xlsx build, formulas.
Dense pages are filled through same_map. The model only words and groups. Bad JSON is retried,
then the rules' wording stands.

    python -m deck_engine.studio.plan_pack --demo -o out/plan-pack
    python -m deck_engine.studio.plan_pack plan.docx template.pptx -o out/plan-pack
"""
from __future__ import annotations

import argparse
import io
import json
import re
import tempfile
from collections import defaultdict
from copy import deepcopy
from datetime import date
from pathlib import Path

from .provider import NobodyAnswers

PLACEHOLDER = re.compile(r"^(x{2,}|X{2,}|xx+|待填|TBD|TODO|placeholder|\.+)$", re.I)
HAS_XX = re.compile(r"(?<![A-Za-z])x{2,}(?![A-Za-z])|待填|\bTBD\b|\bTODO\b", re.I)
DATE_TOKEN = re.compile(
    r"(20\d{2})\s*[./年-]\s*(\d{1,2})\s*[./月-]\s*(\d{1,2})\s*日?"
    r"|(\d{1,2})\s*月\s*(\d{1,2})\s*日"
    r"|(20\d{2})-(\d{2})-(\d{2})"
)
PLAN_HEAD = re.compile(
    r"目标|阶段|截止|期限|完成标准|验收|课程|培训|考试|考核|已完成|衡量|证据|负责人|"
    r"goal|phase|deadline|due|criteria|course|exam|owner|evidence",
    re.I,
)
ROLE_LINE = re.compile(r"(新人|姓名|岗位|导师|主管|学员|name|role|mentor|manager)\s*[:：]\s*([^\s，,；;]+)", re.I)
YEAR_IN = re.compile(r"20\d{2}")

PLAN_COLS = ("ID", "阶段", "能力", "事项", "行动", "可衡量目标", "证据", "截止日期", "负责人")
PLAN_COLS_EN = ("ID", "Phase", "Capability", "Item", "Action", "Measurable target", "Evidence", "Due date", "Owner")
TRACK_COLS = ("ID", "事项", "截止日期", "状态", "完成日期", "结果", "证据", "是否按时")
TRACK_COLS_EN = ("ID", "Item", "Due date", "Status", "Done on", "Result", "Evidence", "On time")
STATUSES = ("未开始", "进行中", "已完成", "延期")
STATUSES_EN = ("Not started", "In progress", "Done", "Late")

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
    "You word and group a plan that rules already extracted. Do not invent dates, names, IDs, "
    "owners or figures. Keep every ID. JSON only, matching the schema. Short lines that fit a slide."
)


class PlanPackError(ValueError):
    pass


# ------------------------------------------------------------------ dates, papers, detect

def iso_date(text: str, year: int | None = None) -> str:
    """One date as YYYY-MM-DD. Empty when the text holds none."""
    t = (text or "").strip()
    if not t:
        return ""
    m = DATE_TOKEN.search(t.replace(" ", ""))
    if not m:
        m = DATE_TOKEN.search(t)
    if not m:
        return ""
    if m.group(1):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    elif m.group(4):
        y, mo, d = int(year or 0), int(m.group(4)), int(m.group(5))
        if not y:
            return ""
    else:
        y, mo, d = int(m.group(6)), int(m.group(7)), int(m.group(8))
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return ""


def _year_of(texts: list[str]) -> int:
    years = [int(y) for t in texts for y in YEAR_IN.findall(t or "")]
    return years[0] if years else date.today().year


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


def _kind_of(table: dict) -> str:
    blob = " ".join(table.get("headers") or []) + " " + (table.get("title") or "")
    rules = (
        ("done", r"已完成|完成日|done work|completed"),
        ("exam", r"考试|考核|及格|exam"),
        ("course", r"课程|学时|培训|course|training"),
        ("criteria", r"完成标准|验收|证据|criteria"),
        ("deadline", r"截止|期限|deadline|due"),
        ("phase", r"阶段|起止|phase"),
        ("goal", r"目标|能力|衡量|goal|capability"),
    )
    for kind, pat in rules:
        if re.search(pat, blob, re.I):
            return kind
    heads = " ".join(table.get("headers") or [])
    if PLAN_HEAD.search(heads):
        return "other"
    return "other"


def looks_like_plan(extracted: dict) -> bool:
    tables = extracted.get("tables") or []
    if len(tables) < 3:
        return False
    hits = sum(1 for t in tables if PLAN_HEAD.search(" ".join(t.get("headers") or []) + " " + (t.get("title") or "")))
    kinds = {_kind_of(t) for t in tables}
    return hits >= 2 or len(kinds - {"other"}) >= 2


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
        if any(n in (h or "") for n in needles):
            return i
    return -1


def _cell(row: list[str], i: int) -> str:
    return row[i].strip() if 0 <= i < len(row) else ""


def _people(extracted: dict) -> list[dict]:
    found, seen = [], set()
    blob = extracted.get("text") or ""
    labels = {"新人": "新人", "姓名": "新人", "岗位": "岗位", "导师": "导师", "主管": "主管",
              "学员": "新人", "name": "name", "role": "role", "mentor": "mentor", "manager": "manager"}
    for m in ROLE_LINE.finditer(blob):
        role, name = m.group(1), m.group(2)
        key = (role, name)
        if key in seen:
            continue
        seen.add(key)
        found.append({"role": labels.get(role, role), "name": name})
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
    goals, phases, deadlines, criteria, courses, exams, done = [], [], [], {}, [], [], []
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
            for r in rows:
                span = _cell(r, ir if ir >= 0 else 1)
                parts = re.split(r"\s*(?:至|到|~)\s*", span)
                start = iso_date(parts[0], year) if parts else ""
                end = iso_date(parts[-1], year) if len(parts) > 1 else start
                phases.append({"name": _cell(r, ins if ins >= 0 else 0), "start": start, "end": end,
                               "focus": _cell(r, iw if iw >= 0 else 2)})
        elif kind == "deadline":
            ii, idu, io_ = _col(headers, "事项", "item", "工作"), _col(headers, "截止", "期限", "日期", "due"), _col(headers, "负责", "owner")
            for r in rows:
                raw = _cell(r, idu if idu >= 0 else 1)
                due = iso_date(raw, year)
                item = _cell(r, ii if ii >= 0 else 0)
                if raw:
                    source_deadlines.append(raw)
                deadlines.append({"item": item, "due": due, "due_raw": raw, "owner": _cell(r, io_ if io_ >= 0 else 2)})
        elif kind == "criteria":
            ii, ic, ie = _col(headers, "事项", "item"), _col(headers, "标准", "criteria"), _col(headers, "证据", "evidence")
            for r in rows:
                criteria[_cell(r, ii if ii >= 0 else 0)] = {"target": _cell(r, ic if ic >= 0 else 1),
                                                            "evidence": _cell(r, ie if ie >= 0 else 2)}
        elif kind == "course":
            ii, ih, idu = _col(headers, "课程", "course"), _col(headers, "学时", "hours"), _col(headers, "截止", "日期", "due")
            for r in rows:
                raw = _cell(r, idu if idu >= 0 else 2)
                courses.append({"item": _cell(r, ii if ii >= 0 else 0), "hours": _cell(r, ih if ih >= 0 else 1),
                                "due": iso_date(raw, year), "due_raw": raw})
                if raw:
                    source_deadlines.append(raw)
        elif kind == "exam":
            ii, ip, idu = _col(headers, "考试", "exam"), _col(headers, "及格", "pass"), _col(headers, "截止", "日期", "due")
            for r in rows:
                raw = _cell(r, idu if idu >= 0 else 2)
                exams.append({"item": _cell(r, ii if ii >= 0 else 0), "pass": _cell(r, ip if ip >= 0 else 1),
                              "due": iso_date(raw, year), "due_raw": raw})
                if raw:
                    source_deadlines.append(raw)
        elif kind == "done":
            ii, idn, ir = _col(headers, "事项", "item"), _col(headers, "完成", "日期", "done"), _col(headers, "结果", "result")
            for r in rows:
                done.append({"item": _cell(r, ii if ii >= 0 else 0), "done": iso_date(_cell(r, idn if idn >= 0 else 1), year),
                             "result": _cell(r, ir if ir >= 0 else 2)})

    by_item = {d["item"]: d for d in deadlines if d["item"]}
    for extra in courses + exams:
        if extra["item"] and extra["item"] not in by_item:
            by_item[extra["item"]] = {"item": extra["item"], "due": extra["due"], "due_raw": extra["due_raw"], "owner": ""}
            deadlines.append(by_item[extra["item"]])
        elif extra["item"] in by_item and extra.get("due") and not by_item[extra["item"]].get("due"):
            by_item[extra["item"]]["due"] = extra["due"]

    people = _people(extracted)
    owner_default = next((p["name"] for p in people if p["role"] in ("新人", "name", "学员")), "")
    items = []
    seen = set()
    for d in deadlines:
        name = d["item"]
        if not name or name in seen:
            continue
        seen.add(name)
        crit = criteria.get(name) or {}
        course = next((c for c in courses if c["item"] == name), None)
        exam = next((e for e in exams if e["item"] == name), None)
        target = crit.get("target") or ""
        if course and course.get("hours") and course["hours"] not in target:
            target = (target + "；" if target else "") + f"{course['hours']} 学时"
        if exam and exam.get("pass") and exam["pass"] not in target:
            target = (target + "；" if target else "") + f"不低于 {exam['pass']} 分"
        if not target:
            g = next((g for g in goals if g["capability"] and g["capability"][:2] in name), None)
            target = (g or {}).get("measure") or name
        action = f"完成{name}"
        if course:
            action = f"参加{name}并签到"
        if exam:
            action = f"参加{name}并达到及格线"
        items.append({
            "id": "",
            "phase": _phase_of(d["due"], phases),
            "capability": _capability_of(name, goals),
            "item": name,
            "action": action,
            "target": target,
            "evidence": crit.get("evidence") or ("成绩单" if exam else "签到表" if course else "记录"),
            "due": d["due"],
            "due_raw": d.get("due_raw") or "",
            "owner": d.get("owner") or owner_default,
            "done": False,
            "done_on": "",
            "result": "",
        })

    for d in done:
        if d["item"] in seen:
            continue
        seen.add(d["item"])
        items.append({
            "id": "",
            "phase": phases[0]["name"] if phases else "入职与安全",
            "capability": _capability_of(d["item"], goals) or "安全作业",
            "item": d["item"],
            "action": f"完成{d['item']}",
            "target": d.get("result") or "完成",
            "evidence": "入职记录",
            "due": d.get("done") or "",
            "due_raw": d.get("done") or "",
            "owner": owner_default,
            "done": True,
            "done_on": d.get("done") or "",
            "result": d.get("result") or "完成",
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


def ask_wording(plan: dict, ask=None, log=lambda t: None) -> tuple[dict, dict]:
    """Model words and groups. Two tries, then the rules. Returns (wording, report)."""
    base = fallback_wording(plan)
    report = {"model": "fallback", "tries": 0, "issues": []}
    if ask is None:
        return base, report
    payload = {
        "ids": [{"id": r["id"], "phase": r["phase"], "item": r["item"], "action": r["action"],
                 "target": r["target"], "due": r["due"], "owner": r["owner"]} for r in plan["items"]],
        "people": plan["people"],
        "goals": plan["goals"],
        "scenarios": plan["scenarios"],
        "support": plan["support"],
        "schema": SCHEMA,
    }
    prompt = (
        "Word and group this plan. Do not change IDs, dates, owners or figures.\n"
        + json.dumps(payload, ensure_ascii=False)
        + '\nJSON only: {"title":"","people":[],"capabilities":[],"scenarios":[],"actions":[],'
        '"support":[],"groups":[{"phase":"","ids":[]}],"wording":{"P01":{"item":"","action":"","target":""}}}'
    )
    last_issues = []
    for n in range(2):
        report["tries"] = n + 1
        try:
            raw = ask(SYSTEM, prompt if n == 0 else prompt + "\nLast answer failed: " + "; ".join(last_issues[:6]), "plan")
        except Exception as e:
            last_issues = [f"ask failed: {type(e).__name__}"]
            if isinstance(e, NobodyAnswers):                # nobody to ask twice: the wording by rules
                break
            continue
        got, issues = validate_wording(_as_obj(raw) if not isinstance(raw, dict) else raw, plan)
        last_issues = issues
        if got:
            report.update(model="model" if not issues else "model-repaired", issues=issues)
            log("计划用语已核对")
            return got, report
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


def _fit_size(text: str, width_emu: int, height_emu: int, size_pt: float) -> float:
    """Shrink until the estimate fits. Floor 10.5 pt (about 14 px)."""
    size = float(size_pt or 14)
    w_in, h_in = width_emu / 914400, height_emu / 914400
    while size > 10.5:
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
    return 10.5


def _paint(sh, text: str) -> None:
    if not (getattr(sh, "has_text_frame", False) and sh.has_text_frame):
        return
    _set_runs(sh.text_frame, text)
    size = 14.0
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                size = r.font.size.pt
                break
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
               ("action", "actions"), ("支持", "support"), ("support", "support"))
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


def fill_deck(template: bytes, plan: dict) -> bytes:
    """Fill dense sample pages through same_map cards. The action list feeds the action cards."""
    from . import deck_like as DL
    from . import same_map

    sample = DL.Sample(template)
    if not any(p.get("map") for p in sample.pages):
        return fill_pptx(template, plan)
    words = plan.get("words") or fallback_wording(plan)
    actions = plan.get("actions") or action_list(plan)
    pages = []
    for page in sample.pages:
        slots = {}
        m = page.get("map")
        if m:
            _, asked, _ = same_map.ask(page)
            by = {x.id: x for x in page["slots"]}
            cards = {}
            for spec, (a, _b) in zip(asked, m["cards"]):
                label = " ".join(by[a].was).strip()
                key = _card_key(label)
                if key == "actions":
                    lines = [str(x.get("line") or x.get("name") or "") for x in actions]
                else:
                    lines = [str(x) for x in (words.get(key) or [])]
                lines = [t for t in lines if t][: max(1, spec["lines_max"])] or [words["title"]]
                cards[spec["card"]] = {"name": label[: spec["name_max_chars"]], "lines": lines, "src": []}
            slots = same_map.spread(page, {"slots": {}, "cards": cards}).get("slots") or {}
        for x in page["slots"]:
            if x.id in slots:
                continue
            look = x.order[0] if x.order else "a"
            if x.kind == "text":
                was = (x.was[0] if x.was else "")
                if x.id == page.get("title") or "计划" in was or "plan" in was.lower() or was.lower().startswith("xx"):
                    text = words["title"] if page["n"] == 1 else words["title"] + " · 计划"
                else:
                    text = was if was and not HAS_XX.search(was) else words["title"]
                slots[x.id] = [{"look": look, "text": text}]
            elif x.kind == "table":
                slots[x.id] = [{"like": i, "keep": True} for i in range(len(x.was))]
        pages.append({"like": page["n"], "new": False, "slots": slots, "add": [], "notes": ""})
    return _swap_table(DL.build(sample, pages, {}, "zh"), plan)


def _swap_table(blob: bytes, plan: dict) -> bytes:
    """Write plan rows into the template table. Row heights and fills stay as the sample."""
    from pptx import Presentation
    from pptx.util import Pt

    prs = Presentation(io.BytesIO(blob))
    items = plan.get("items") or []
    for sl in prs.slides:
        for sh in _all_shapes(sl):
            if not (getattr(sh, "has_table", False) and sh.has_table):
                continue
            tbl = sh.table
            heads = [c.text.strip() for c in tbl.rows[0].cells]

            def idx(*names, default):
                for i, h in enumerate(heads):
                    if any(n.lower() in h.lower() for n in names):
                        return i
                return default if default < len(heads) else 0

            cols = {
                "id": idx("编号", "id", default=0),
                "phase": idx("阶段", "phase", default=1),
                "item": idx("事项", "item", default=2),
                "action": idx("行动", "action", default=3),
                "target": idx("目标", "target", "衡量", default=4),
                "due": idx("截止", "日期", "due", default=5),
            }
            for r_i, row in enumerate(items, 1):
                if r_i >= len(tbl.rows):
                    break
                due = row.get("due_show") or row.get("due") or ""
                vals = {"id": row["id"], "phase": row["phase"], "item": row["item"], "action": row["action"],
                        "target": row["target"], "due": due}
                for key, c in cols.items():
                    cell = tbl.cell(r_i, c)
                    text = str(vals[key] or "")
                    if cell.text_frame.paragraphs and cell.text_frame.paragraphs[0].runs:
                        cell.text_frame.paragraphs[0].runs[0].text = text
                        for run in cell.text_frame.paragraphs[0].runs[1:]:
                            run.text = ""
                    else:
                        cell.text = text
                    for p in cell.text_frame.paragraphs:
                        for run in p.runs:
                            if run.font.size is None or run.font.size.pt < 9:
                                run.font.size = Pt(11)
            for r_i in range(len(items) + 1, len(tbl.rows)):
                for c in range(len(tbl.columns)):
                    cell = tbl.cell(r_i, c)
                    if cell.text_frame.paragraphs and cell.text_frame.paragraphs[0].runs:
                        cell.text_frame.paragraphs[0].runs[0].text = ""
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def fill_pptx(template: bytes, plan: dict) -> bytes:
    from pptx import Presentation
    from pptx.util import Pt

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

    def block(key):
        lines = words.get(key) or []
        return "\n".join(str(x) for x in lines[:8])

    for key, sh in bodies.items():
        _paint(sh, block(key) or words["title"])

    # leftover xx on page 1
    for sh in _all_shapes(slides[0]):
        t = _shape_text(sh)
        if t and (PLACEHOLDER.match(t) or HAS_XX.search(t)):
            _paint(sh, words["title"] if sh.top < prs.slide_height * 0.15 else block("actions"))

    # page 2: title + table
    table_sh = None
    for sh in _all_shapes(slides[1]):
        t = _shape_text(sh)
        if getattr(sh, "has_table", False) and sh.has_table:
            table_sh = sh
        elif t and (HAS_XX.search(t) or "计划" in t or "plan" in t.lower() or sh.top < prs.slide_height * 0.15):
            _paint(sh, words["title"] + " · 计划")

    items = plan["items"]
    if table_sh is not None:
        tbl = table_sh.table
        heads = [c.text.strip() for c in tbl.rows[0].cells]
        # grow rows if the template is short
        need = 1 + len(items)
        while len(tbl.rows) < need:
            tbl._tbl.append(deepcopy(tbl.rows[len(tbl.rows) - 1]._tr))
        # map columns
        def idx(*names, default):
            for i, h in enumerate(heads):
                if any(n.lower() in h.lower() for n in names):
                    return i
            return default if default < len(heads) else 0

        cols = {
            "id": idx("编号", "id", default=0),
            "phase": idx("阶段", "phase", default=1),
            "item": idx("事项", "item", default=2),
            "action": idx("行动", "action", default=3),
            "target": idx("目标", "target", "衡量", default=4),
            "due": idx("截止", "日期", "due", default=5),
        }
        for r_i, row in enumerate(items, 1):
            if r_i >= len(tbl.rows):
                break
            due = row.get("due_show") or row["due"]
            vals = {"id": row["id"], "phase": row["phase"], "item": row["item"], "action": row["action"],
                    "target": row["target"], "due": due}
            for key, c in cols.items():
                cell = tbl.cell(r_i, c)
                cell.text = str(vals[key] or "")
                for p in cell.text_frame.paragraphs:
                    for run in p.runs:
                        if run.font.size is None:
                            run.font.size = Pt(11)
        for r_i in range(len(items) + 1, len(tbl.rows)):
            for c in range(len(tbl.columns)):
                tbl.cell(r_i, c).text = ""
        n_rows = len(tbl.rows)
        room = min(table_sh.height, prs.slide_height - table_sh.top - 180000)
        row_h = max(180000, int(room / max(n_rows, 1)))
        for r in tbl.rows:
            r.height = row_h
        font_pt = 10.5 if n_rows > 10 else 12
        for r in tbl.rows:
            for cell in r.cells:
                for p in cell.text_frame.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(font_pt)

    for sh in _all_shapes(slides[1]):
        t = _shape_text(sh)
        if t and (PLACEHOLDER.match(t) or (HAS_XX.search(t) and "计划" not in t)):
            _paint(sh, "")

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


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
    cols = PLAN_COLS if zh else PLAN_COLS_EN
    tcols = TRACK_COLS if zh else TRACK_COLS_EN
    statuses = STATUSES if zh else STATUSES_EN
    done_word, late_word, on_word = (("已完成", "延期", "按时") if zh else ("Done", "Late", "On time"))
    open_word = "未开始" if zh else "Not started"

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
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(cols))
    for c, name in enumerate(cols, 1):
        cell = ws.cell(2, c, name)
        cell.font, cell.fill, cell.alignment, cell.border = head_font, head_fill, wrap, thin
    for i, row in enumerate(plan["items"], 3):
        vals = [row["id"], row["phase"], row["capability"], row["item"], row["action"],
                row["target"], row["evidence"], row["due"], row["owner"]]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(i, c, v)
            cell.font, cell.alignment, cell.border = body_font, wrap, thin
            if i % 2 == 0:
                cell.fill = pale
        if row.get("due"):
            ws.cell(i, 8).number_format = "YYYY-MM-DD"
            ws.cell(i, 8).value = row["due"]
    last = 2 + len(plan["items"])
    widths = (8, 14, 14, 18, 22, 28, 14, 14, 12)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.auto_filter.ref = f"A2:I{last}"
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
    n = len(plan["items"])
    for i, row in enumerate(plan["items"], 3):
        src = i  # plan sheet data starts at row 3 as well
        tr.cell(i, 1, f"={plan_name}!A{src}")
        tr.cell(i, 2, f"={plan_name}!D{src}")
        tr.cell(i, 3, f"={plan_name}!H{src}")
        status = done_word if row.get("done") else open_word
        tr.cell(i, 4, status)
        tr.cell(i, 5, row.get("done_on") or None)
        tr.cell(i, 6, row.get("result") or None)
        tr.cell(i, 7, row.get("evidence") if row.get("done") else None)
        # on-time: blank until a completion date is filled; done work already has a date
        tr.cell(i, 8, f'=IF(E{i}="","",IF(E{i}<=C{i},"{on_word}","{late_word}"))')
        for c in range(1, 9):
            cell = tr.cell(i, c)
            cell.font, cell.alignment, cell.border = body_font, wrap, thin
        tr.cell(i, 3).number_format = "YYYY-MM-DD"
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
    for row in plan["items"]:
        if row["phase"] and row["phase"] not in phases:
            phases.append(row["phase"])
    for i, phase in enumerate(phases, 3):
        tr.cell(i, 10, phase).font = body_font
        tr.cell(i, 10).border = thin
        # count done rows of this phase: plan phase col B, track status col D
        tr.cell(i, 11, f'=COUNTIFS({plan_name}!$B$3:$B${last},J{i},{track_name}!$D$3:$D${tlast},"{done_word}")')
        tr.cell(i, 12, f'=IF(COUNTIF({plan_name}!$B$3:$B${last},J{i})=0,"",K{i}/COUNTIF({plan_name}!$B$3:$B${last},J{i}))')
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


def raster_pptx(blob: bytes, width: int = 1280) -> list[bytes]:
    """PNG per slide. LibreOffice when it is there, else a local drawing of shapes and text."""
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
    r, g, b = [x / 255 for x in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast_ratio(a, b) -> float:
    l1, l2 = _luma(a), _luma(b)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _png_contrast(png: bytes) -> list[str]:
    from PIL import Image
    import numpy as np
    im = Image.open(io.BytesIO(png)).convert("RGB")
    arr = np.asarray(im)
    h, w = arr.shape[:2]
    fails = []
    # sample a grid of patches: if a patch has both dark and light pixels, measure contrast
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
            # grid lines and pale fills are not text; only judge ink that is actually dark or light
            if _luma(dark) > 0.45 and _luma(light) < 0.7:
                continue
            patches += 1
            if _contrast_ratio(dark, light) < 3.0:
                weak += 1
    if patches and weak / patches > 0.35:
        fails.append("contrast")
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
                if area / min(aa, ba) > 0.45:
                    fails.append(f"overlap slide {i}")
                    break
    return fails


def _eval_xlsx(blob: bytes) -> list[str]:
    """Open the workbook, refuse formula errors, check ID links and dropdown."""
    import openpyxl
    fails = []
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    if len(wb.sheetnames) > 2:
        fails.append("more than two sheets")
    if len(wb.sheetnames) < 2:
        fails.append("tracking sheet missing")
        return fails
    plan, track = wb[wb.sheetnames[0]], wb[wb.sheetnames[1]]
    headers = [plan.cell(2, c).value for c in range(1, 10)]
    if headers[0] != "ID":
        fails.append("plan header")
    ids = []
    r = 3
    while plan.cell(r, 1).value:
        ids.append(str(plan.cell(r, 1).value))
        r += 1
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
        r += 1
    if n != len(ids):
        fails.append("track rows do not match plan IDs")
    # phase completion formulas
    if not (isinstance(track.cell(3, 12).value, str) and str(track.cell(3, 12).value).startswith("=")):
        fails.append("phase completion % missing")
    # evaluate ID links and on-time blanks
    for i, pid in enumerate(ids, 3):
        formula = str(track.cell(i, 1).value or "")
        if pid not in formula and f"A{i}" not in formula:
            fails.append(f"ID link {pid}")
        ontime = str(track.cell(i, 8).value or "")
        if not ontime.startswith("=IF("):
            fails.append("on-time formula missing")
    return fails


def deadline_once(plan: dict, xlsx: bytes) -> list[str]:
    """Every source deadline ISO appears exactly once on the plan sheet among open items."""
    import openpyxl
    fails = []
    wb = openpyxl.load_workbook(io.BytesIO(xlsx))
    ws = wb[wb.sheetnames[0]]
    dues = []
    r = 3
    while ws.cell(r, 1).value:
        dues.append(str(ws.cell(r, 8).value or "")[:10])
        r += 1
    open_dues = [row["due"] for row in plan["items"] if not row.get("done")]
    for d in plan.get("source_deadlines") or []:
        iso = d.get("iso") or ""
        if not iso:
            fails.append(f"unparsed deadline {d.get('raw')}")
            continue
        n = open_dues.count(iso)
        if n != 1:
            fails.append(f"deadline {iso} appears {n} times")
        if iso not in dues:
            fails.append(f"deadline {iso} missing from xlsx")
    return fails


def gate(pptx: bytes, xlsx: bytes, plan: dict, template: bytes | None = None) -> dict:
    """Metrology: PNG overflow/overlap/contrast, xlsx formulas, deadlines once, no xx."""
    from . import same_fidelity as F
    fails = []
    pngs = raster_pptx(pptx)
    if len(pngs) != 2:
        fails.append(f"expected 2 page pictures, got {len(pngs)}")
    pages = []
    for i, png in enumerate(pngs, 1):
        q = F.quality(png)
        extra = _png_contrast(png)
        page_fails = list(q.get("fails") or []) + extra
        pages.append({"n": i, "fails": page_fails, "ok": not page_fails})
        fails.extend(f"page {i} {f}" for f in page_fails)
    fails.extend(_shape_overflow(pptx))
    fails.extend(leftover_placeholders(pptx))
    fails.extend(_under_9pt(pptx))
    fails.extend(_kept_shapes(pptx, template))
    fails.extend(_eval_xlsx(xlsx))
    fails.extend(deadline_once(plan, xlsx))
    from . import deck_like as DL
    from . import same_map
    fails.extend(f"page {n}: \"{a}\" and \"{b}\" printed over each other"
                 for n, a, b, deep in same_map.clashes(DL.Sample(pptx), DL.height, DL.width, DL._side) if deep >= 1)
    return {"ok": not fails, "fails": fails, "pages": pages, "pngs": len(pngs)}


# ------------------------------------------------------------------ run

def default_ask():
    from .cases import ai
    if not ai.ready()[0]:
        return None

    def ask(system, prompt, need):
        from . import kb_fill
        return kb_fill.ask(system, prompt, 8000, need)
    return ask


def run(docx: bytes, template: bytes, request: str = "", ask=None, lang: str = "zh", log=lambda t: None) -> dict:
    extracted = extract_docx(docx)
    if not looks_like_plan(extracted):
        raise PlanPackError("this document does not look like a scattered plan")
    if slide_count(template) != 2:
        raise PlanPackError("the template needs 2 slides")
    plan = build_plan(extracted)
    if not plan["items"]:
        raise PlanPackError("no plan items found in the tables")
    words, model_rep = ask_wording(plan, ask, log)
    plan = apply_wording(plan, words)
    plan = apply_request(plan, request)
    plan["actions"] = action_list(plan)
    pptx = fill_deck(template, plan)
    xlsx = build_xlsx(plan, lang)
    report = gate(pptx, xlsx, plan, template)
    if not report["ok"]:
        # one deterministic repair: drop model wording, refill
        plan = apply_wording(build_plan(extracted), fallback_wording(build_plan(extracted)))
        plan = apply_request(plan, request)
        plan["actions"] = action_list(plan)
        pptx = fill_deck(template, plan)
        xlsx = build_xlsx(plan, lang)
        report = gate(pptx, xlsx, plan, template)
    from . import require as RQ
    names = [p["name"] for p in extracted_people(extracted)]
    faults = RQ.check(RQ.pptx_text(pptx), RQ.parse(request), names, ["pptx", "xlsx"])
    if faults:
        plan = apply_request(plan, request)
        plan["actions"] = action_list(plan)
        pptx = fill_deck(template, plan)
        xlsx = build_xlsx(plan, lang)
        report = gate(pptx, xlsx, plan, template)
        faults = RQ.check(RQ.pptx_text(pptx), RQ.parse(request), names, ["pptx", "xlsx"])
    if faults:
        report["ok"] = False
        report["fails"] = list(report.get("fails") or []) + faults
        report["require"] = faults
    report.update(model=model_rep, items=len(plan["items"]), request=request, formats=["pptx", "xlsx"])
    return {"pptx": pptx, "xlsx": xlsx, "plan": plan, "report": report, "pngs": raster_pptx(pptx)}


def extracted_people(extracted: dict) -> list[dict]:
    return _people(extracted)


def apply_request(plan: dict, request: str) -> dict:
    """Repair the plan so the request holds: quarters, no names, a number on every line, N steps."""
    from . import require as RQ
    need = RQ.parse(request)
    plan = dict(plan)
    items = [dict(r) for r in plan.get("items") or []]
    names = [p["name"] for p in plan.get("people") or [] if p.get("name")]
    if need.get("quarters"):
        for r in items:
            r["due_show"] = RQ.quarter_of(r.get("due") or "")
    if need.get("no_names"):
        def scrub(t):
            t = str(t or "")
            for n in names:
                t = t.replace(n, "")
            return re.sub(r"\s{2,}", " ", t).strip(" ，,")
        for r in items:
            for k in ("item", "action", "target", "owner", "phase", "capability"):
                r[k] = scrub(r.get(k))
            if not r.get("owner"):
                r["owner"] = "岗位"
        plan["people"] = [{"role": p["role"], "name": p["role"]} for p in plan.get("people") or []]
        plan["support"] = [scrub(s) or "导师复盘" for s in plan.get("support") or []]
        plan["title"] = scrub(plan.get("title") or "") or "发展计划"
    if need.get("number_line"):
        for r in items:
            if not re.search(r"\d", r.get("action") or ""):
                r["action"] = f"{r['id']} {r['action']}"
            if not re.search(r"\d", r.get("target") or ""):
                r["target"] = f"{r['id']} {r['target']}"
    words = dict(plan.get("words") or fallback_wording(plan))
    if need.get("no_names"):
        def scrub(t):
            t = str(t or "")
            for n in names:
                t = t.replace(n, "")
            return re.sub(r"\s{2,}", " ", t).strip(" ，,")
        words["title"] = scrub(words.get("title") or plan.get("title"))
        words["people"] = [p["role"] for p in plan.get("people") or []] or ["岗位"]
        words["support"] = [scrub(s) or "导师复盘" for s in words.get("support") or plan.get("support") or []]
    n = need.get("n_steps")
    if n:
        steps = []
        chunk = max(1, (len(items) + n - 1) // n)
        for i in range(n):
            part = items[i * chunk:(i + 1) * chunk]
            label = (need.get("named") or [None] * n)
            name = label[i] if i < len(label) and label[i] else f"第{i + 1}步"
            ids = " ".join(r["id"] for r in part) or f"{i + 1}"
            due = (part[0].get("due_show") or part[0].get("due") or "") if part else ""
            steps.append(f"{name} {ids} {due}".strip() if str(name).startswith("第") else f"第{i + 1}步 {name} {ids} {due}".strip())
        words["actions"] = steps
    elif need.get("quarters") or need.get("number_line"):
        words["actions"] = [f"{r['id']} {r['item']} ({r.get('due_show') or r['due']})" for r in items if not r.get("done")][:8]
    if need.get("number_line"):
        for key in ("people", "capabilities", "scenarios", "actions", "support"):
            lines = []
            for i, line in enumerate(words.get(key) or [], 1):
                t = str(line)
                lines.append(t if re.search(r"\d", t) else f"{i} {t}")
            words[key] = ["；".join(lines)] if key != "actions" and len(lines) > 1 else lines
        if words.get("title") and not re.search(r"\d", words["title"]):
            words["title"] = f"1 {words['title']}"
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
        "more": [{"name": "Excel（计划与跟踪）", "en": "Excel (plan and track)",
                  "url": f"/api/same/projects/{pid}/runs/{rd.name}/table?download=1"}],
        "formats": ["pptx", "xlsx"],
        "require": got["report"].get("require") or [],
    }
    run_meta = {"at": time.time(), "sample": s.get("name"), "kind": "deck", "ext": "pptx", "request": x.request,
                "seconds": round(time.time() - t0), "calls": 0 if ask is None else got["report"].get("model", {}).get("tries", 0),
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
        raise S.SameError("计划整理未通过检查：" + "；".join(report["fails"][:6]))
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Scattered plan docx + 2-slide template -> pptx and xlsx")
    ap.add_argument("docx", nargs="?", help="scattered plan .docx")
    ap.add_argument("pptx", nargs="?", help="2-slide template .pptx")
    ap.add_argument("-o", "--out", default="out/plan-pack")
    ap.add_argument("--demo", action="store_true", help="build the invented fixture, then run")
    ap.add_argument("--lang", default="zh")
    a = ap.parse_args(argv)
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

