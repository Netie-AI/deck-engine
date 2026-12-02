"""Reading a pile of files with no model: what each table is, who it is about, what happened when.

People keep their work in sheets that a plain CSV reader gets wrong: a title row and a name row
above the real header, one sheet per week, a stats sheet of formulas, a timetable with hours per
session, review minutes with comments, actions and findings. This module finds the header row,
gives the columns canonical names (week, date, item, hours, status, owner...), says what each
table is (its role) and collects the facts a deck needs: the person, the team, the period, the
awards and the lines in their documents that are gaps, plans or results.

Nothing here invents a figure. A tidy table is the same cells under their real header; every
count or total a deck shows is a declared transform of those cells (sources.py), so the figure
guard and law 8 hold. Personal identifiers (staff numbers) are dropped from everything returned.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date

from . import data as D
from . import privacy

# canonical column names, most specific first; matched against the header text
CANON: list[tuple[str, re.Pattern]] = [(k, re.compile(p, re.I)) for k, p in [
    ("plans_done", r"计划已完成|plans? done|completed plans"),
    ("plan_rate", r"完成率|completion"),
    ("reflections_done", r"反思已落实|reflections? (applied|done)"),
    ("reflections", r"^反思$|^reflections?$"),
    ("summaries", r"^总结$|^summaries$"),
    ("plans", r"^计划$|^plans?$"),
    ("days_left", r"剩余天数|days left"),
    ("staff_id", r"工号|employee\s*id|staff\s*(id|no)"),
    ("week", r"^第?\s*周$|^week$|^wk$"),
    ("day", r"^天$|^day$"),
    ("measure", r"衡量|标准|measure|target|^kpi"),
    ("deadline", r"截止|deadline|^due"),
    ("date", r"日期|^date$|^时间$"),
    ("slot", r"时段|time\s*slot"),
    ("hours", r"学时|时长|^hours?\b|\(h\)|小时"),
    ("result", r"结果|^进展$|^result|outcome|^输出$|^output"),
    ("status", r"状态|^status|进展"),
    ("stage", r"阶段|^stage|^phase"),
    ("priority", r"优先级|priority"),
    ("severity", r"严重度|severity"),
    ("page", r"页码|^page"),
    ("conclusion", r"^结论$|conclusion|verdict"),
    ("response", r"回应|澄清|response"),
    ("suggestion", r"建议|suggest|recommend"),
    ("use", r"怎么用|how i (will )?use|apply it"),
    ("points", r"要点|收获|key points|takeaway"),
    ("concern", r"关注点|concern"),
    ("type", r"^类型$|^type$|^类别$|^category$|^领域$|^domain$"),
    ("item", r"事项|^议题$|^topic$|课程|环节|^item$|^task$|^课件$|^course|^module"),
    ("content", r"内容|^意见$|^发现$|^finding|^洞察$|^insight|描述|^detail|^issue"),
    ("owner", r"责任人|负责人|^owner|讲解人|提出人|主讲|trainer|教练|^人员$|^presenter"),
    ("helper", r"配合人|^support"),
    ("place", r"地点|location|venue"),
    ("basis", r"依据|^basis|^evidence|^source$"),
    ("name", r"^姓名$|^name$|^学员$"),
    ("role", r"^角色$|^role$"),
    ("unit", r"组别|单位|^team$|^dept"),
    ("seq", r"^#$|^序号$|^顺序$|^no\.?$|^编号$"),
]]
GLOSSARY = re.compile(r"^(中文|english|说明|术语|term|meaning)$", re.I)
ID_IN_TEXT = re.compile(r"(?<!\d)\d{8}(?!\d)")
ISO = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")
DMY = re.compile(r"(\d{1,2})/(\d{1,2})/(20\d{2})")
ZH = re.compile(r"[一-鿿]")

# labels on form-like sheets (cover blocks of weekly reports, report overviews)
KV = [("person", re.compile(r"^(人员|姓名|学员|name)\b|name\s*/\s*id", re.I)),
      ("team", re.compile(r"^(团队|部门|team|dept|department)", re.I)),
      ("mentors", re.compile(r"(主管|导师|supervisor|mentor)", re.I)),
      ("period", re.compile(r"(报告周期|培训时间|report period|period)", re.I)),
      ("place", re.compile(r"^(地点|location)", re.I)),
      ("meeting", re.compile(r"^会议$|^meeting$", re.I)),
      ("meeting_date", re.compile(r"^会议日期|meeting date", re.I)),
      ("recorder", re.compile(r"^记录人|minutes by|recorder", re.I)),
      ("position", re.compile(r"^(岗位|职位|position|role)\b", re.I))]

ORG = re.compile(r"代表处|部门|事业部|公司|dept|department|office|business|team", re.I)
PERSONAL = ("weekly", "minutes", "learning", "award")
AWARD = re.compile(r"\bbest\b|\bstar\b|award|honou?r|winner|荣誉|之星|优秀学员|最佳|获评|当选|荣获", re.I)
GAP = re.compile(r"不足|短板|问题|改进|待提升|教训|欠缺|没做到|未完成|\bgaps?\b|weakness|lesson|improve|shortfall", re.I)
PLAN = re.compile(r"下一步|计划|目标|将要|准备|next step|\bplan\b|goal|objective|will ", re.I)
WIN = re.compile(r"完成|通过|获评|当选|上线|交付|输出|分享|做了|搭建|achiev|complet|passed|delivered|built|launched|shared", re.I)

FILE_CLASSES = [
    ("courseware", re.compile(r"课件|courseware|introduction to|basic knowledge|overview presentation|指导书|guide|"
                              r"compendium|手册|manual|实践|原理|方案|deployment|architecture|operator|knowledge|彩页", re.I)),
    ("weekly", re.compile(r"周报|weekly|week\s*\d", re.I)),
    ("minutes", re.compile(r"会议纪要|纪要|minutes|meeting", re.I)),
    ("review", re.compile(r"DTRb|SRB|DRB|评审|review board", re.I)),
    ("exam", re.compile(r"考试|\bexams?\b|\bquiz|测试|题库|\btests?\b|上机", re.I)),   # not "example"
    ("learning", re.compile(r"学习总结|学习报告|复盘|总结|summary|lessons learned|learning report|reflection", re.I)),
    ("template", re.compile(r"模板|template", re.I)),
    ("award", AWARD),
]


def canon(header: str) -> str | None:
    h = re.sub(r"[\s_]+", " ", str(header or "")).strip()   # column keys arrive as plans_done
    if not h:
        return None
    for key, pat in CANON:
        if pat.search(h):
            return key
    return None


def _cells(r: dict) -> list:
    return list(r.values())


def _header_score(cells: list) -> int:
    seen = set()
    for c in cells:
        if isinstance(c, str) and 0 < len(c.strip()) <= 24:
            k = canon(c)
            if k and k not in seen:
                seen.add(k)
    return len(seen)


def _find_header(ds: dict) -> tuple[list[str], list[list]] | None:
    """(header cells, body rows) when a row inside the data is the real header; None when the columns are it."""
    keys = [c["key"] for c in ds["columns"]]
    rows = [[r.get(k) for k in keys] for r in ds["rows"]]
    own = _header_score(keys)
    best, at = own, -1
    for i, cells in enumerate(rows[:8]):
        s = _header_score(cells)
        if s > best and s >= 3:
            best, at = s, i
    if at < 0:
        return None
    return [str(c or "").strip() for c in rows[at]], rows[at + 1:]


def _ascii_keys(headers: list[str]) -> tuple[list[str], dict[str, str]]:
    keys, labels, seen = [], {}, set()
    for i, h in enumerate(headers):   # a column with no canonical name keeps its own header (考试成绩, not c4)
        k = canon(h) or re.sub(r"\W+", "_", str(h)).strip("_")[:40] or f"c{i + 1}"
        base, n = k, 2
        while k in seen:
            k = f"{base}{n}"
            n += 1
        seen.add(k)
        keys.append(k)
        labels[k] = re.sub(r"\s+", " ", h).strip() or k
    return keys, labels


def tidy(ds: dict, taken: set[str]) -> dict | None:
    """A copy of the table under its real header with canonical column keys, or None when there is
    nothing to fix or the table is not one this module reads."""
    found = _find_header(ds)
    if found:
        headers, body = found
    else:
        headers = [c["key"] for c in ds["columns"]]
        if _header_score(headers) < 2:
            return None
        body = [[r.get(h) for h in headers] for r in ds["rows"]]
    keys, labels = _ascii_keys(headers)
    rows = []
    for cells in body:
        vals = list(cells) + [None] * (len(keys) - len(cells))
        r = {k: v for k, v in zip(keys, vals)}
        if not any(str(v).strip() for v in r.values() if v is not None):
            continue
        if _header_score(vals) >= 3 and sum(1 for v in vals if isinstance(v, str) and canon(v)) >= 3:
            continue   # the header repeated lower down
        if _is_total(vals):
            continue   # a 合计 / total row would count everything twice
        rows.append(r)
    if len(rows) < 1:
        return None
    if not found and keys == headers and len(rows) == len(ds["rows"]):
        return None   # already tidy: the reader takes it as it is
    try:
        out = D.finish(f"{ds['name']}_t", rows, taken, f"{ds['label']} (tidy)")
    except D.DataInputError:
        return None
    taken.add(out["name"])
    role = role_of(out)
    if not role:
        return None
    out.update(file=ds.get("file") or ds["label"], sheet=ds.get("sheet"), heads=labels, kind=role,
               extracted={"from": [ds["name"]], "how": "header row and column names"})
    out["private"] = privacy.scan(out)
    return out


TOTAL = re.compile(r"^\s*(合计|总计|小计|共计|总和|total|sum|subtotal|grand total)", re.I)


def _is_total(vals: list) -> bool:
    texts = [v for v in vals if isinstance(v, str) and v.strip()]
    return bool(texts) and len(texts) <= 2 and any(TOTAL.match(t) for t in texts)


def role_of(ds: dict) -> str | None:
    cols = {c["key"]: c for c in ds["columns"]}
    has = lambda *ks: all(k in cols for k in ks)
    anyof = lambda *ks: any(k in cols for k in ks)
    num = lambda k: k in cols and cols[k]["type"] == "number"
    if has("name", "staff_id") or (has("staff_id") and anyof("role", "unit")):
        return "people"
    if any(GLOSSARY.match(str(h or "")) for h in (ds.get("heads") or {}).values()):
        return "glossary"
    if has("week") and sum(1 for k in ("plans", "plans_done", "summaries", "reflections") if num(k)) >= 2:
        return "stats"
    if num("hours") and anyof("item", "content"):
        return "schedule"
    if has("item") and anyof("content", "result") and anyof("type", "stage", "status") and anyof("week", "date"):
        return "ledger"
    if anyof("item", "content") and anyof("conclusion", "response"):
        return "review"
    if has("item") and has("owner") and anyof("deadline", "priority"):
        return "actions"
    if has("content") and has("suggestion") and anyof("severity", "page"):
        return "findings"
    if has("content") and has("use"):
        return "insights"
    if has("item") and has("status"):
        return "progress"
    if has("item") and anyof("points", "owner"):
        return "agenda"
    return None


def tidy_all(sets: list[dict], taken: set[str]) -> list[dict]:
    """Tidy tables for every upload this module can read; the source sheets they replace become raw."""
    out = []
    for ds in sets:
        if ds.get("extracted") or ds.get("kind"):
            continue
        t = tidy(ds, taken)
        if t and t["kind"] not in ("people", "glossary"):
            out.append(t)
            ds["role"] = "raw"
        elif t:
            ds["role"] = "raw"   # people and glossary sheets are not deck material
    return out


# ---------------------------------------------------------------- facts

def _clean(v) -> str:
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    return ID_IN_TEXT.sub("", s).strip(" /|,;")


def _names(v) -> list[str]:
    out = []
    for part in re.split(r"[\n;,、]+", str(v or "")):
        p = _clean(part)
        if p and not p.isdigit():
            out.append(p)
    return out


def kv_of(sets: list[dict]) -> dict[str, list[str]]:
    """Label-value pairs found in form-like sheets (raw grids and two-column sheets)."""
    found: dict[str, list[str]] = {}
    for ds in sets:
        rows = ds.get("grid") or [[r.get(c["key"]) for c in ds["columns"]] for r in ds["rows"][:40]]
        if not ds.get("grid"):
            rows = [[c["key"] for c in ds["columns"]]] + rows
        for cells in rows[:40]:
            cells = [c for c in cells if c not in (None, "")]
            for i, c in enumerate(cells[:-1]):
                if not isinstance(c, str) or len(c) > 40:
                    continue
                for key, pat in KV:
                    if pat.search(c.split("\n")[0].strip()) or pat.search(c.replace("\n", " ").strip()):
                        v = cells[i + 1]
                        if isinstance(v, str) and any(p.search(v.split("\n")[0]) for _, p in KV):
                            break
                        found.setdefault(key, []).append(str(v))
                        break
    return found


def _dates(sets: list[dict]) -> list[date]:
    out = []
    for ds in sets:
        if ds.get("role") == "raw":
            continue
        for c in ds["columns"]:
            if c["key"] != "date":
                continue
            for r in ds["rows"]:
                m = ISO.search(str(r.get(c["key"]) or ""))
                if m:
                    try:
                        out.append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
                    except ValueError:
                        pass
    return out


def person_of(sets: list[dict], kv: dict) -> dict:
    names = Counter(n for v in kv.get("person", []) for n in _names(v)[:1])
    teams = Counter(_clean(v) for v in kv.get("team", []) if _clean(v))
    mentors: list[str] = []
    for v in kv.get("mentors", []):
        for n in _names(v):
            if ORG.search(n) or len(n) > 40:
                continue
            if any(n in m for m in mentors):
                continue
            mentors = [m for m in mentors if m not in n] + [n]
    days = sorted(_dates(sets))
    return {"name": names.most_common(1)[0][0] if names else "",
            "team": teams.most_common(1)[0][0] if teams else "",
            "mentors": mentors[:4],
            "start": days[0].isoformat() if days else "", "end": days[-1].isoformat() if days else "",
            "weeks": round(((days[-1] - days[0]).days + 1) / 7) if len(days) > 1 else 0}


def classify(name: str, text: str = "") -> str:
    """By the file name; the opening text decides only when the name says nothing."""
    for probe in (name, text[:200]):
        for cls, pat in FILE_CLASSES:
            if pat.search(probe):
                return cls
    return "document"


def doc_lines(text: str, cap: int = 400) -> dict[str, list[str]]:
    """Lines of a document sorted into wins, gaps and plans (first match wins), headings kept."""
    out = {"heads": [], "wins": [], "gaps": [], "plans": []}
    for raw in text.splitlines()[:cap]:
        line = _clean(raw.lstrip("#-*0123456789.、)） ").strip())
        if not (8 <= len(line) <= 160) or line.startswith("[") or "|" in raw:
            continue
        if raw.startswith("#"):
            out["heads"].append(line)
        elif GAP.search(line):
            out["gaps"].append(line)
        elif PLAN.search(line):
            out["plans"].append(line)
        elif WIN.search(line):
            out["wins"].append(line)
    return out


def lang_of(sets: list[dict], texts: list[str]) -> str:
    sample = " ".join(texts)[:20000] + " ".join(str(v) for ds in sets[:12] for r in ds["rows"][:20] for v in r.values())[:20000]
    zh = len(ZH.findall(sample))
    return "zh" if zh > 0.15 * max(len(re.sub(r"\s", "", sample)), 1) else "en"


def dossier(sets: list[dict], notes: list[dict]) -> dict:
    """Everything the no-model writer knows: tables by role, the person, awards, document lines.
    notes: [{name, kind, text, images: [path]}]."""
    live = [ds for ds in sets if ds.get("role") != "raw"]
    kv = kv_of(sets)
    by: dict[str, list[dict]] = {}
    for ds in live:
        k = ds.get("kind") or role_of(ds)
        if k:
            by.setdefault(k, []).append(ds)
    files = [{"name": n["name"], "kind": n["kind"], "class": classify(n["name"], n.get("text", ""))} for n in notes]
    lines = {"heads": [], "wins": [], "gaps": [], "plans": []}
    texts = [(n["name"], n.get("text", "")) for n in notes if classify(n["name"], n.get("text", "")) in PERSONAL]
    for ds in sets:   # form-like sheets the tidy reader did not take (weekly report pages, achievement lists)
        if ds.get("grid") and classify(ds.get("file") or ds["label"]) in PERSONAL:
            cells = [str(c) for row in ds["grid"] for c in row if isinstance(c, str) and len(c) >= 8]
            texts.append((ds.get("file") or ds["label"], "\n".join(cells)))
    seen = set()
    for name, text in texts:
        got = doc_lines(text)
        for k in lines:
            for x in got[k]:
                if x not in seen:
                    seen.add(x)
                    lines[k].append((x, name))
    awards = []
    for n in notes:
        if n["kind"] == "picture" and AWARD.search(n["name"]):
            awards.append({"title": re.sub(r"\.(jpe?g|png|webp)$", "", n["name"], flags=re.I), "file": n["name"],
                           "images": n.get("images") or []})
    for v in kv.get("award", []):
        awards.append({"title": _clean(v), "file": "", "images": []})
    return {"tables": by, "person": person_of(sets, kv), "kv": {k: [_clean(x) for x in v][:6] for k, v in kv.items()},
            "files": files, "lines": lines, "awards": awards,
            "lang": lang_of(sets, [n.get("text", "") for n in notes])}


def summary(d: dict) -> str:
    """A plain-text reading for the model's prompt: what was found where (no values the user did not give)."""
    p = d["person"]
    out = ["## What the files hold (read with no model)"]
    if p.get("name") or p.get("team"):
        out.append(f"Person: {p.get('name') or '?'}; team: {p.get('team') or '?'}; mentors: {', '.join(p.get('mentors') or []) or '?'}; "
                   f"records from {p.get('start') or '?'} to {p.get('end') or '?'}")
    for role, sets in d["tables"].items():
        for ds in sets:
            heads = ds.get("heads") or {}
            out.append(f"- {role}: dataset `{ds['name']}` ({len(ds['rows'])} rows) from {ds.get('file') or ds['label']}; "
                       f"columns " + ", ".join(f"{k} ({heads.get(k, k)})" for k in [c['key'] for c in ds['columns']][:14]))
    cls = Counter(f["class"] for f in d["files"])
    if cls:
        out.append("Documents: " + ", ".join(f"{n} {c}" for c, n in cls.most_common()))
    if d["awards"]:
        out.append("Awards: " + "; ".join(a["title"] for a in d["awards"][:6]))
    return "\n".join(out)
