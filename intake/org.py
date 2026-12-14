"""Who sent it and which task it belongs to.

STORE/intake/org.json
    {"regions": [...], "depts": [...], "teams": [...], "roles": [...],
     "uploaders": {"<id>": {"name", "region", "dept", "team", "role"}},
     "projects": [{"key", "name", "aliases": [...]}]}
STORE/intake/tasks.json
    {"tasks": [{"id", "name", "dept", "team", "role", "artifact", "minutes_per_run", "runs_per_month",
                "keywords": [...]}]}   (a bare list of tasks is read too)

When the JSON file is missing, org.xlsx / tasks.xlsx in the same folder are read. An xlsx is read by
its header text, Chinese or English (部门/Dept, 团队/Team, 角色/Role, 作业/Task, 每次耗时/minutes,
每月次数/runs ...), on whichever sheet and row the header sits, so the AI work replication kit's org
and task sheets can be dropped in as they are. `import_xlsx` turns one into the JSON files.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import classify, store

FIELDS = {
    "id": ["工号", "员工号", "员工编号", "账号", "w3", "w3账号", "id", "uploader", "uploaderid", "staffid",
           "employeeid", "上传人", "userid"],
    "name": ["姓名", "名字", "员工姓名", "name", "staffname", "employeename"],
    "region": ["区域", "地区", "代表处", "地区部", "region", "office", "country"],
    "dept": ["部门", "部门名称", "dept", "department"],
    "team": ["团队", "小组", "团队名称", "team", "group", "squad"],
    "role": ["角色", "岗位", "职位", "岗位角色", "role", "position", "jobrole", "title"],
    "task": ["作业", "作业名称", "任务", "任务名称", "作业项", "工作项", "task", "taskname", "activity", "workitem"],
    "task_id": ["作业编号", "任务编号", "作业id", "任务id", "编号", "taskid", "taskno", "no", "序号"],
    "minutes": ["每次耗时", "单次耗时", "耗时", "每次时长", "minutes", "minutesperrun", "timeperrun", "mins", "duration"],
    "runs": ["每月次数", "月频次", "频次", "每月频次", "次数", "runs", "runspermonth", "frequency", "permonth"],
    "artifact": ["产出物", "交付件", "输出", "产出", "材料", "交付物", "artifact", "output", "deliverable"],
    "keywords": ["关键词", "关键字", "keywords", "keyword", "tags"],
    "project": ["项目", "项目编码", "项目名称", "project", "projectkey"],
    "aliases": ["别名", "aliases", "alias"],
}


def org_file() -> Path:
    return store.home() / "org.json"


def tasks_file() -> Path:
    return store.home() / "tasks.json"


def _norm(h) -> str:
    s = re.sub(r"[（(\[].*?[)）\]]", "", str(h or ""))
    return re.sub(r"[\s_\-/:：.#*]+", "", s).lower()


def field_of(header) -> str | None:
    """The field a header cell names: exact (normalised) match first, then the longest alias it contains."""
    n = _norm(header)
    if not n:
        return None
    for f, names in FIELDS.items():
        if n in names:
            return f
    best = None
    for f, names in FIELDS.items():
        for a in names:
            if len(a) >= 2 and a in n and (best is None or len(a) > best[1]):
                best = (f, len(a))
    return best[0] if best else None


def _header(rows: list[list]) -> tuple[int, dict[int, str]] | None:
    for i, r in enumerate(rows[:12]):
        cols: dict[int, str] = {}
        for c, v in enumerate(r):
            if isinstance(v, str):
                f = field_of(v)
                if f and f not in cols.values():
                    cols[c] = f
        if len(cols) >= 2:
            return i, cols
    return None


def _num(v) -> float | None:
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        m = re.search(r"\d+(?:\.\d+)?", str(v))
        return float(m.group(0)) if m else None


def _words(v) -> list[str]:
    return [w for w in re.split(r"[,，;；、/|\s]+", str(v or "")) if w]


def read_xlsx(path: Path) -> dict:
    """{"uploaders": {...}, "tasks": [...], "projects": [...]} from any sheets whose header it knows."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out: dict = {"uploaders": {}, "tasks": [], "projects": []}
    for ws in wb.worksheets:
        rows = [list(r) for _, r in zip(range(5000), ws.iter_rows(values_only=True))]
        h = _header(rows)
        if not h:
            continue
        at, cols = h
        fields = set(cols.values())
        for r in rows[at + 1:]:
            rec = {f: (r[c] if c < len(r) else None) for c, f in cols.items()}
            if all(v in (None, "") for v in rec.values()):
                continue
            rec = {k: (v.strip() if isinstance(v, str) else v) for k, v in rec.items()}
            if "task" in fields:
                if not rec.get("task"):
                    continue
                n = len(out["tasks"]) + 1
                out["tasks"].append({
                    "id": str(rec.get("task_id") or f"T{n:03d}"), "name": str(rec["task"]),
                    "dept": rec.get("dept"), "team": rec.get("team"), "role": rec.get("role"),
                    "artifact": classify.artifact_of(rec.get("artifact")) if rec.get("artifact") else None,
                    "minutes_per_run": _num(rec.get("minutes")), "runs_per_month": _num(rec.get("runs")),
                    "keywords": _words(rec.get("keywords"))})
            elif "project" in fields and not fields & {"dept", "team", "role"}:
                if rec.get("project"):
                    out["projects"].append({"key": str(rec["project"]), "name": str(rec.get("name") or rec["project"]),
                                            "aliases": _words(rec.get("aliases"))})
            elif fields & {"dept", "team", "role", "region"} and (rec.get("id") or rec.get("name")):
                uid = str(rec.get("id") or rec.get("name"))
                out["uploaders"][uid] = {k: rec.get(k) for k in ("name", "region", "dept", "team", "role")
                                         if rec.get(k) not in (None, "")}
    wb.close()
    return out


def _lists(org: dict) -> dict:
    for k, f in (("regions", "region"), ("depts", "dept"), ("teams", "team"), ("roles", "role")):
        seen = list(org.get(k) or [])
        for u in (org.get("uploaders") or {}).values():
            if u.get(f) and u[f] not in seen:
                seen.append(u[f])
        org[k] = seen
    return org


def import_xlsx(path: Path) -> dict:
    """Merge an xlsx into org.json / tasks.json. Returns counts."""
    got = read_xlsx(Path(path))
    org = load_org()
    if got["uploaders"] or got["projects"]:
        org.setdefault("uploaders", {}).update(got["uploaders"])
        keys = {p["key"] for p in got["projects"]}
        org["projects"] = [p for p in org.get("projects") or [] if p["key"] not in keys] + got["projects"]
        store.write_json(org_file(), _lists(org))
    if got["tasks"]:
        ids = {t["id"] for t in got["tasks"]}
        tasks = [t for t in load_tasks() if t["id"] not in ids] + got["tasks"]
        store.write_json(tasks_file(), {"tasks": tasks})
    return {"uploaders": len(got["uploaders"]), "tasks": len(got["tasks"]), "projects": len(got["projects"])}


def load_org() -> dict:
    d = store.read_json(org_file(), None)
    if d is None:
        x = store.home() / "org.xlsx"
        if x.is_file():
            got = read_xlsx(x)
            d = _lists({"uploaders": got["uploaders"], "projects": got["projects"]})
    d = d or {}
    for k in ("regions", "depts", "teams", "roles", "projects"):
        d.setdefault(k, [])
    d.setdefault("uploaders", {})
    return d


def load_tasks() -> list[dict]:
    d = store.read_json(tasks_file(), None)
    if d is None:
        x = store.home() / "tasks.xlsx"
        d = {"tasks": read_xlsx(x)["tasks"]} if x.is_file() else {"tasks": []}
    tasks = d.get("tasks") if isinstance(d, dict) else d
    out = []
    for t in tasks or []:
        if not isinstance(t, dict) or not t.get("id"):
            continue
        t = dict(t)
        if t.get("artifact") and t["artifact"] not in classify.artifact_keys():
            t["artifact"] = classify.artifact_of(t["artifact"])
        kw = t.get("keywords")
        t["keywords"] = _words(kw) if isinstance(kw, str) else list(kw or [])
        out.append(t)
    return out


def profile(uploader: str | None, org: dict | None = None) -> dict:
    """{region, dept, team, role, name} of an uploader; empty when unknown."""
    if not uploader:
        return {}
    o = org if org is not None else load_org()
    return dict((o.get("uploaders") or {}).get(str(uploader)) or {})


def find_project(name: str, text: str, org: dict | None = None) -> str | None:
    """A project whose key, name or alias appears in the file name (first) or the text."""
    o = org if org is not None else load_org()
    hay_name, hay_text = name.lower(), (text or "")[:20_000].lower()
    for hay in (hay_name, hay_text):
        for p in o.get("projects") or []:
            for a in [p.get("key"), p.get("name")] + list(p.get("aliases") or []):
                if a and len(str(a)) >= 3 and str(a).lower() in hay:
                    return p["key"]
    return None


def _eq(a, b) -> bool:
    return bool(a) and bool(b) and str(a).strip().lower() == str(b).strip().lower()


def match_task(artifact: str, prof: dict, name: str, text: str, tasks: list[dict] | None = None) -> tuple[str | None, float]:
    """(task id, score). score = 0.5 artifact + 0.2 role + 0.3 x share of the task's keywords found
    (in the file name or text); a task of another dept or team keeps 80%. A task needs 0.5 to match."""
    hay = (name + "\n" + (text or "")[:20_000]).lower()
    best: tuple[str | None, float] = (None, 0.0)
    for t in tasks if tasks is not None else load_tasks():
        s = 0.5 if t.get("artifact") and t["artifact"] == artifact else 0.0
        if _eq(t.get("role"), prof.get("role")):
            s += 0.2
        kws = [k.lower() for k in t.get("keywords") or [] if k]
        if kws:
            s += 0.3 * sum(1 for k in kws if k in hay) / len(kws)
        for f in ("dept", "team"):
            if t.get(f) and prof.get(f) and not _eq(t[f], prof[f]):
                s *= 0.8
        if s > best[1]:
            best = (t["id"], round(s, 3))
    return best if best[1] >= 0.5 else (None, best[1])
