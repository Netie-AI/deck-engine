"""From scattered papers to one map: findings to actions, measurable goals, dates; a second page tracks them.

The workbook keeps the same ids on Plan and Track so the two sheets stay one list. No model is required.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from .. import schema
from .ontology import DATE, NUM, OWNER, _tokens

STATUS = re.compile(r"(?:status|状态)\s*[:：]\s*(未开始|进行中|已完成|open|doing|done|blocked)|\b(doing|done|blocked)\b|未开始|进行中|已完成", re.I)
SKIP = re.compile(r"^#|^\s*order\s*\|", re.I)


def _clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1] + "..."


def _when(text: str) -> str:
    hit = DATE.search(text)
    return hit.group(0) if hit else ""


def _measure(text: str) -> str:
    cleaned = DATE.sub(" ", text)
    hit = re.search(r"(?:at or under|under|at most|<=|不超过|低于)\s*\d+(?:\.\d+)?%?(?:\s+\w+){0,3}", cleaned, re.I)
    if hit:
        return hit.group(0).strip()
    nums = NUM.findall(cleaned)
    if not nums:
        return ""
    around = re.search(rf".{{0,18}}{re.escape(nums[0])}.{{0,18}}", cleaned)
    return (around.group(0).strip() if around else nums[0])[:40]


def _owner(text: str) -> str:
    m = OWNER.search(text)
    return m.group(0) if m else ""


def rows_of(onto: dict) -> list[dict]:
    facts = [f for f in (onto.get("facts") or []) if not SKIP.search(f.get("text") or "")]
    by_id = {f["id"]: f for f in facts}
    links = list(onto.get("links") or [])
    findings = [f for f in facts if f.get("kind") == "finding"]
    goals = [f for f in facts if f.get("kind") == "goal"]
    actions = [f for f in facts if f.get("kind") == "action"]
    seeds = actions or findings or [f for f in facts if f.get("kind") in ("goal", "date", "owner")] or facts[:8]

    def linked(fid: str, pool: list[dict]) -> dict | None:
        ids = {fid}
        for x in links:
            if x.get("a") == fid:
                ids.add(x.get("b"))
            elif x.get("b") == fid:
                ids.add(x.get("a"))
        pool_ids = {p["id"] for p in pool}
        hit = next((by_id[i] for i in ids if i != fid and i in pool_ids), None)
        if hit:
            return hit
        mine = _tokens((by_id.get(fid) or {}).get("text") or "")
        ranked = sorted(((len(mine & _tokens(p["text"])), p) for p in pool if p["id"] != fid), key=lambda x: -x[0])
        return ranked[0][1] if ranked and ranked[0][0] else (pool[0] if pool else None)

    out = []
    for i, f in enumerate(seeds[:10], 1):
        text = f["text"]
        finding = f if f.get("kind") == "finding" else linked(f["id"], findings) or (findings[0] if findings else None)
        goal_f = f if f.get("kind") == "goal" else linked(f["id"], goals) or (goals[0] if goals else None)
        linked_action = linked(f["id"], actions)
        action = text if f.get("kind") == "action" else ((linked_action or {}).get("text") or "Name the next step and the owner.")
        item = (finding or f)["text"]
        if item == action and finding:
            item = finding["text"]
        goal = (goal_f or {}).get("text") or ""
        blob = " ".join(x for x in (item, action, goal, text) if x)
        st = STATUS.search(text)
        status = "open"
        if st:
            status = next((g for g in st.groups() if g), st.group(0))
        owner = _owner(blob)
        if not owner:
            owners = [x for x in facts if x.get("kind") == "owner"]
            hit_o = linked(f["id"], owners)
            owner = _owner((hit_o or {}).get("text") or "")
        out.append({
            "id": f"A{i}",
            "finding": _clip(item, 90),
            "action": _clip(action, 90),
            "goal": _clip(goal, 80),
            "measure": _measure(goal or text),
            "owner": owner,
            "due": _when(blob),
            "status": status,
            "actual": "",
            "evidence": f"{f.get('name') or ''} {f.get('loc') or ''}".strip(),
            "quote": f.get("quote") or text,
            "fact": f["id"],
        })
    if not out:
        out.append({"id": "A1", "finding": "No action line was found in the papers.", "action": "Add minutes or a plan that names the next step.",
                    "goal": "", "measure": "", "owner": "", "due": "", "status": "open", "actual": "", "evidence": "", "quote": "", "fact": ""})
    return out


def spec_of(onto: dict, title: str, lang: str = "en", pack: str | None = None, look: dict | None = None) -> dict:
    rows = rows_of(onto)
    zh = lang == "zh"
    pack = (look or {}).get("pack") or pack or ("hw-report" if zh else "consult")
    src = "Invented project papers. Fictional data." if not zh else "项目资料（示例，虚构数据）。"
    plan_cols = ([{"key": "id", "label": "编号"}, {"key": "finding", "label": "事项"}, {"key": "action", "label": "要做的"},
                  {"key": "goal", "label": "可衡量目标"}, {"key": "due", "label": "时间"}, {"key": "owner", "label": "负责人"}]
                 if zh else
                 [{"key": "id", "label": "Id"}, {"key": "finding", "label": "Item"}, {"key": "action", "label": "Action"},
                  {"key": "goal", "label": "Measurable goal"}, {"key": "due", "label": "When"}, {"key": "owner", "label": "Owner"}])
    track_cols = ([{"key": "id", "label": "编号"}, {"key": "action", "label": "要做的"}, {"key": "measure", "label": "衡量"},
                   {"key": "status", "label": "状态"}, {"key": "actual", "label": "实际"}, {"key": "evidence", "label": "依据"}]
                  if zh else
                  [{"key": "id", "label": "Id"}, {"key": "action", "label": "Action"}, {"key": "measure", "label": "Measure"},
                   {"key": "status", "label": "Status"}, {"key": "actual", "label": "Actual"}, {"key": "evidence", "label": "Source"}])
    plan_rows = [{k: r[k] for k in ("id", "finding", "action", "goal", "due", "owner")} for r in rows]
    track_rows = [{k: r[k] for k in ("id", "action", "measure", "status", "actual", "evidence")} for r in rows]
    t1 = "从事项到要做的事：目标可衡量，时间写清" if zh else "From items to actions: measurable goals and dates"
    t2 = "同一编号跟踪是否做到" if zh else "The same ids track whether each action is done"
    spec = {
        "kind": "deck",
        "meta": {"title": title, "lang": lang, "label": "invented data" if not zh else "示例数据，非真实数据", "source": src},
        "style": {"pack": pack, "seed": int((look or {}).get("seed") or 3), "density": (look or {}).get("density") or "standard"},
        "slides": [
            {"layout": "table", "title": t1, "source": src,
             "blocks": [{"type": "table", "title": "Plan" if not zh else "行动", "columns": plan_cols, "rows": plan_rows}]},
            {"layout": "table", "title": t2, "source": src,
             "blocks": [{"type": "table", "title": "Track" if not zh else "跟踪", "columns": track_cols, "rows": track_rows}]},
        ],
    }
    if look:
        for k in ("title_style", "card", "variety"):
            if k in look:
                spec["style"][k] = look[k]
    errs = schema.validate(spec)
    if errs:
        raise ValueError("; ".join(errs[:6]))
    return spec


def workbook_bytes(onto: dict, title: str, lang: str = "en") -> bytes:
    import openpyxl
    from openpyxl.styles import Font
    rows = rows_of(onto)
    wb = openpyxl.Workbook()
    plan = wb.active
    plan.title = "Plan"
    zh = lang == "zh"
    heads = (["编号", "事项", "要做的", "可衡量目标", "衡量", "负责人", "时间", "状态", "实际", "依据", "原句", "事实"]
             if zh else
             ["id", "item", "action", "measurable goal", "measure", "owner", "when", "status", "actual", "source", "quote", "fact"])
    plan.append(heads)
    for c in plan[1]:
        c.font = Font(bold=True)
    for r in rows:
        plan.append([r["id"], r["finding"], r["action"], r["goal"], r["measure"], r["owner"], r["due"],
                     r["status"], r["actual"], r["evidence"], r["quote"], r["fact"]])
    track = wb.create_sheet("Track")
    track.append(["id", "action", "status", "actual", "checked", "note"] if not zh else ["编号", "要做的", "状态", "实际", "核对", "备注"])
    for c in track[1]:
        c.font = Font(bold=True)
    for i, r in enumerate(rows, 2):
        track.append([f"=Plan!A{i}", f"=Plan!C{i}", f"=Plan!H{i}", f"=Plan!I{i}", "", ""])
    src = wb.create_sheet("Sources")
    src.append(["fact", "file", "place", "quote"] if not zh else ["事实", "文件", "位置", "原句"])
    for f in onto.get("facts") or []:
        src.append([f["id"], f.get("name") or "", f.get("loc") or "", f.get("quote") or ""])
    plan.freeze_panes = "A2"
    track.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def write_map(onto: dict, out: Path, title: str, lang: str = "en", pack: str | None = None, look: dict | None = None, render: bool = True) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    spec = spec_of(onto, title, lang, pack, look)
    (out / "map.json").write_text(__import__("json").dumps(spec, ensure_ascii=False, indent=2), "utf-8")
    xlsx = workbook_bytes(onto, title, lang)
    (out / "map.xlsx").write_bytes(xlsx)
    files = {"spec": str(out / "map.json"), "xlsx": str(out / "map.xlsx")}
    report = {"slides": 2, "rows": len(rows_of(onto)), "fails": 0}
    if render:
        from ..engine import render as go
        try:
            res = go(spec, formats=("pptx", "png", "html"), out_dir=out)
            files.update({k: str(out / k) for k in res.get("files") or {}})
            report = res.get("report") or report
        except Exception as e:
            report = {"slides": 2, "rows": len(rows_of(onto)), "fails": 1, "error": str(e)[:200]}
    return {"files": files, "report": report, "spec": spec}
