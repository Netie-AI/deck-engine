"""Reports from the catalog and the log, no model.

boss(week)     three lines: files received, auto-filed rate, estimated hours in the matched tasks
               (an estimate from tasks.json: minutes_per_run per matched file, not measured time)
team(week)     a digest to paste into WeLink: who gave what, and what still waits for one answer
mine(uploader) what I gave, where it is, how to delete it

A week is Monday 00:00 to the next Monday in local time; `day` picks the week (default today).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from . import classify, org, store


def week_of(day: date | None = None) -> tuple[datetime, datetime]:
    d = day or date.today()
    start = datetime.combine(d - timedelta(days=d.weekday()), datetime.min.time()).astimezone()
    return start, start + timedelta(days=7)


def _when(s: str | None) -> datetime | None:
    try:
        t = datetime.fromisoformat(s or "")
    except ValueError:
        return None
    return t if t.tzinfo else t.astimezone()


def in_week(recs, day: date | None = None) -> list[dict]:
    a, b = week_of(day)
    return [r for r in recs if (t := _when(r.get("received"))) and a <= t < b]


def _first_status(rid: str, lines: list[dict]) -> str | None:
    """How intake itself filed the file (before any person answered): filed or ask."""
    for ln in lines:
        if ln.get("id") == rid and ln.get("action") == "add":
            return (ln.get("labels") or {}).get("status")
    return None


def _label(artifact: str | None, lang: str) -> str:
    a = classify.types()["artifacts"].get(artifact or "other") or {}
    return a.get("zh" if lang == "zh" else "en") or str(artifact)


def numbers(day: date | None = None) -> dict:
    recs = in_week(store.catalog().values(), day)
    lines = store.log_lines()
    tasks = {t["id"]: t for t in org.load_tasks()}
    auto = sum(1 for r in recs if _first_status(r["id"], lines) == "filed")
    waiting = [r for r in recs if r.get("status") == "ask"]
    confirmed = sum(1 for r in recs if r.get("status") == "confirmed")
    matched = [r for r in recs if r.get("task") in tasks]
    minutes = sum(float(tasks[r["task"]].get("minutes_per_run") or 0) for r in matched)
    monthly = sum(float(t.get("minutes_per_run") or 0) * float(t.get("runs_per_month") or 0)
                  for t in {tasks[r["task"]]["id"]: tasks[r["task"]] for r in matched}.values())
    a, b = week_of(day)
    return {"week": [a.date().isoformat(), (b - timedelta(days=1)).date().isoformat()], "files": len(recs),
            "people": len({r.get("uploader") for r in recs if r.get("uploader")}),
            "auto_filed": auto, "auto_rate": round(auto / len(recs), 3) if recs else 0.0,
            "waiting": len(waiting), "confirmed": confirmed, "matched": len(matched),
            "tasks": len({r["task"] for r in matched}), "hours_est": round(minutes / 60, 1),
            "monthly_hours_est": round(monthly / 60, 1),
            "by_artifact": dict(Counter(r.get("artifact") or "other" for r in recs).most_common())}


def boss(day: date | None = None, lang: str = "zh") -> str:
    n = numbers(day)
    top = ", ".join(f"{_label(k, lang)} {v}" for k, v in list(n["by_artifact"].items())[:4]) or "-"
    pct = round(n["auto_rate"] * 100)
    if lang == "zh":
        return "\n".join([
            f"1. 本周 ({n['week'][0]} 至 {n['week'][1]}) 收到 {n['files']} 份文件，来自 {n['people']} 人：{top}。",
            f"2. 自动归档 {n['auto_filed']}/{n['files']} ({pct}%)，待确认 {n['waiting']} 份，人工确认 {n['confirmed']} 份。",
            f"3. 匹配到 {n['tasks']} 项作业的 {n['matched']} 份文件，约 {n['hours_est']} 小时工作量"
            f"（估算：tasks.json 的每次耗时 x 文件数，非实测；这些作业每月约 {n['monthly_hours_est']} 小时）。"])
    return "\n".join([
        f"1. Week {n['week'][0]} to {n['week'][1]}: {n['files']} files from {n['people']} "
        f"{'person' if n['people'] == 1 else 'people'} ({top}).",
        f"2. Auto-filed {n['auto_filed']} of {n['files']} ({pct}%); {n['waiting']} wait for one answer, "
        f"{n['confirmed']} confirmed by people.",
        f"3. {n['matched']} files matched {n['tasks']} tasks, about {n['hours_est']} h of work (estimate from "
        f"tasks.json: minutes_per_run x files, not measured; these tasks take about {n['monthly_hours_est']} h a month)."])


def team(day: date | None = None, lang: str = "zh") -> str:
    recs = in_week(store.catalog().values(), day)
    ups = org.load_org().get("uploaders") or {}
    by = defaultdict(list)
    for r in recs:
        by[r.get("uploader") or "-"].append(r)
    a, b = week_of(day)
    head = (f"【资料收集周报】{a.date().isoformat()} 至 {(b - timedelta(days=1)).date().isoformat()}，共 {len(recs)} 份"
            if lang == "zh" else
            f"Intake digest {a.date().isoformat()} to {(b - timedelta(days=1)).date().isoformat()}: {len(recs)} files")
    out = [head]
    for who, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        u = ups.get(who) or {}
        name = u.get("name") or who
        team_ = f" ({u['team']})" if u.get("team") else ""
        kinds = ", ".join(f"{_label(k, lang)} x{v}" for k, v in Counter(r.get("artifact") for r in rs).most_common())
        projects = sorted({r["project"] for r in rs if r.get("project")})
        proj = (f"；项目 {', '.join(projects)}" if lang == "zh" else f"; projects {', '.join(projects)}") if projects else ""
        out.append(f"- {name}{team_}: {len(rs)} {'份' if lang == 'zh' else 'files'}: {kinds}{proj}")
    waiting = [r for r in recs if r.get("status") == "ask"]
    if waiting:
        out.append((f"待确认 {len(waiting)} 份：" if lang == "zh" else f"Waiting for one answer ({len(waiting)}): ")
                   + "; ".join(f"{r['file']} ({r['id']}): {r.get('ask') or ''}" for r in waiting[:10]))
    if not recs:
        out.append("本周没有新文件。" if lang == "zh" else "No new files this week.")
    return "\n".join(out)


def mine(uploader: str, lang: str = "en") -> dict:
    """What I gave, where it is (catalog id, masked text file, my original's path), what was masked."""
    rs = sorted((r for r in store.catalog().values() if r.get("uploader") == uploader),
                key=lambda r: r.get("received") or "")
    items = [{"id": r["id"], "file": r.get("file"), "received": r.get("received"), "artifact": r.get("artifact"),
              "artifact_label": _label(r.get("artifact"), lang), "project": r.get("project"), "task": r.get("task"),
              "status": r.get("status"), "ask": r.get("ask"), "stored_text": str(store.root() / r["text"]),
              "original": r.get("path"), "masked": r.get("masked") or {},
              "numbers_to_check": len((r.get("ocr") or {}).get("unchecked") or [])} for r in rs]
    return {"uploader": uploader, "count": len(items), "items": items,
            "delete": f"python -m intake forget --uploader {uploader}  (or DELETE /api/intake/mine?uploader={uploader})",
            "kept": "masked text and labels only; your original files are not copied"}


def mine_text(uploader: str, lang: str = "en") -> str:
    m = mine(uploader, lang)
    out = [f"{m['count']} files from {uploader}. {m['kept']}."]
    for it in m["items"]:
        masked = ", ".join(f"{k} {v}" for k, v in it["masked"].items()) or "nothing"
        out.append(f"- {it['file']} [{it['id']}] {it['artifact_label']}, {it['status']}"
                   + (f", project {it['project']}" if it["project"] else "")
                   + f"; masked: {masked}; text: {it['stored_text']}")
    out.append(f"Delete all of it: {m['delete']}")
    return "\n".join(out)
