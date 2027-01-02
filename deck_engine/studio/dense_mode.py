"""Dense mode: a deck at the density of the authored house examples, from ordinary notes.

read      code: the papers as sections, lines and tables, word for word (no summary in between)
metrics   model names each figure with its baseline and target; code checks they stand on that line and works out every delta
exhibits  code: charts and tables built from the tables and the metrics, each used once
plan      model orders the story; code makes sure every section and every table has a page
write     model fills the words of one page inside a skeleton measured from the authored decks
assemble  code: the engine slide, icons on every peer, figures proved against the page's own lines
repair    the engine's governance; a page that overflows is trimmed, a thin page gets more evidence
"""
from __future__ import annotations

import copy
import json
import random
import re
import statistics
import time
from pathlib import Path

from .. import engine, iconpick, icons, schema
from ..blocks import TONES
from ..util import is_cjk, plain
from . import deck_like, kb_fill as K

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ("examples/hw-iron-triangle.json", "examples/hw-five-level-review.json", "examples/hw-digital-transformation.json",
            "examples/hc-review-zh.json", "deck_engine/house.json")
STYLE = {"pack": "hw-report", "density": "dense", "card": "outline", "msg_style": "bar", "bg_tone": "white", "variety": False}      # said in full: a page made again later must measure the same
DENSE_DESIGNS = (
    {"pack": "hw-report", "density": "dense", "card": "outline", "msg_style": "bar", "bg_tone": "white", "variety": True, "stage": "tray"},
    {"pack": "hw-vivid", "density": "dense", "card": "top", "msg_style": "rail", "bg_tone": "warm", "variety": True, "stage": "shelf"},
    {"pack": "huawei-review", "density": "dense", "card": "outline", "msg_style": "line", "bg_tone": "cool", "variety": True, "stage": "side"},
    {"pack": "consult", "density": "dense", "card": "filled", "msg_style": "plain", "bg_tone": "white", "variety": True, "stage": "fold"},
)


def style_for(seed: int = 0, request: str = "") -> dict:
    """One dense design for the deck, chosen by seed. Packing stays dense; the look is not one frozen recipe."""
    if re.search(r"hw-report|华为汇报|按华为汇报", request or "", re.I):
        return dict(DENSE_DESIGNS[0])
    return dict(DENSE_DESIGNS[int(seed) % len(DENSE_DESIGNS)])
NOT_CONTENT = ("cover", "section", "agenda", "closing", "statement", "quote")
ICON_MENU = ("target", "trophy", "money", "coin", "wallet", "receipt", "chart-bar", "chart-line", "chart-pie", "trend-up", "trend-down", "gauge",
             "percent", "clock", "calendar", "hourglass", "users", "user", "user-check", "team", "handshake", "shield", "shield-check", "lock",
             "alert", "check-circle", "x-circle", "flag", "rocket", "gear", "wrench", "sliders", "sync", "cycle", "process", "flow", "layers",
             "network", "server", "database", "cloud", "chip", "cpu", "robot", "brain", "code", "api", "dashboard", "search", "eye", "lightbulb",
             "document", "clipboard", "checklist", "contract", "book", "graduation", "chat", "phone", "mail", "bell", "megaphone", "map-pin",
             "globe", "route", "truck", "ship", "plane", "warehouse", "box", "factory", "building", "home", "cart", "briefcase", "bank", "leaf",
             "bolt", "battery", "plug", "signal", "wifi", "heart", "star", "medal", "key", "link", "puzzle", "compass", "scale", "funnel",
             "milestone", "kanban", "org", "headset", "info", "question", "recycle", "drop", "laptop")
ICON_MENU = tuple(i for i in ICON_MENU if i in icons.PATHS)
NEUTRAL = ("target", "chart-bar", "gauge", "flag", "layers", "compass", "star", "puzzle", "checklist", "info")

T = {
    "zh": dict(before="之前", after="之后", target="目标", base="基线", now="本期", change="变化", metric="指标", status="状态", met="达标",
               missed="未达", diff="差值", conclusion="结论", contents="目录", decide="下一步", source="资料来源", share="占比", value="数值",
               item="事项", detail="说明", owner="责任人", date="时间", scorecard="指标完成情况", vs="对比"),
    "en": dict(before="Before", after="After", target="Target", base="Baseline", now="Current", change="Change", metric="Metric", status="Status",
               met="Met", missed="Missed", diff="Gap", conclusion="Takeaway", contents="Contents", decide="Next steps", source="Source",
               share="Share", value="Value", item="Item", detail="Detail", owner="Owner", date="When", scorecard="Scorecard", vs="Comparison"),
}

# 11 authored page forms from examples/hw-iron-triangle.json (slide number, what it is for, the facts it needs).
SAMPLE = ROOT / "examples" / "hw-iron-triangle.json"
PAGE_CHARS = (497, 711)
FORMS = {
    "summary": (2, "one page of results: 3 to 5 key figures, what worked, what is still short, the ask", "3 to 5 metrics with a current and a comparison value"),
    "causes": (3, "a ranking of causes: which kinds are the bulk, and how each happened", "counts or shares for each cause"),
    "roles": (4, "three groups around one matter, who owns what", "three named groups with a count and a duty"),
    "flow": (5, "an end-to-end flow plus four levers", "each step's owner, output and time"),
    "rhythm": (6, "a meeting calendar and a closed-loop rate over time", "a list of events and a series of at least 4 periods"),
    "scorecard": (7, "a metric matrix with targets and actuals", "each metric's target and actual"),
    "trend": (9, "two series side by side, when it changed and why", "two metrics of 4 or more periods each"),
    "case": (10, "one case: background, three steps, result", "one subject with a process and a result"),
    "versus": (11, "two sides compared on the same measures", "the same measures on both sides"),
    "problems": (12, "three problems, each with a figure, a cause and a next step", "three problems each with a figure"),
    "plan": (13, "next-period targets and four actions", "target values, four actions, owners and dates when the notes give them"),
}
NEEDS = {
    "summary": {"kpis": 3}, "causes": {"ranking": 1}, "roles": {"groups": 3}, "flow": {"steps": 3},
    "rhythm": {"series": 1, "events": 3}, "scorecard": {"targets": 3}, "trend": {"series2": 1},
    "case": {"narrative": 1}, "versus": {"compare": 1}, "problems": {"issues": 3}, "plan": {"actions": 3},
}
FORM_RECIPE = {
    "overview": "summary", "evidence": None, "trend": "trend", "compare": "versus",
    "process": "flow", "case": "case", "issues": "problems", "plan": "plan", "ask": "plan",
}
RECIPE_FORM = {
    "summary": "overview", "causes": "evidence", "roles": "evidence", "flow": "process",
    "rhythm": "evidence", "scorecard": "evidence", "trend": "trend", "case": "case",
    "versus": "compare", "problems": "issues", "plan": "plan",
}

# ------------------------------------------------------------------ measured patterns


def _len(s) -> int:
    return len(str(s).replace("==", "").replace("**", ""))


HANG = re.compile(r"(?:^|[\s(\-])(at|to|from|of|the|a|an|and|or|for|with|while|than|by|as|in|on|vs|per|next|into|onto)\s*$", re.I)
LINE_ID = re.compile(r"(?<![A-Za-z0-9])(?:依据|来源|见|see|from)\s*L\d+(?![A-Za-z0-9])", re.I)
_ID_TOKEN = re.compile(r"(?<![A-Za-z0-9])((?:依据|来源|见|see|from)\s*)?(L\d+)(?![A-Za-z0-9])", re.I)


def drop_ids(s: str, ids=(), notes: str = "") -> str:
    """Strip a line id that exists in this deck and is not in the source notes, plus a fixed lead-in."""
    ids = set(ids or ())
    def sub(m):
        if m[2] in ids and not re.search(rf"(?<![A-Za-z0-9]){re.escape(m[2])}(?![A-Za-z0-9])", notes or ""):
            return ""
        return m[0]
    return _ID_TOKEN.sub(sub, str(s or ""))


_OWN_KW = r"owner|负责人|责任人"
_DATE_KW = r"due|截止日期|完成时间|期限"
_DATE = r"\d{1,2}\s+[A-Za-z]+\s+\d{4}|[A-Za-z]+\s+\d{1,2},?\s+\d{4}|\d{4}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}\s*日?|\d{1,2}\s*月|[A-Za-z]+\s+\d{4}"
_CUT_KW = rf"{_OWN_KW}|{_DATE_KW}"


def _own_date(ln: str) -> tuple[str, str]:
    o = re.search(rf"(?:{_OWN_KW})\s*[:：]\s*([^,，;；。]+)", ln, re.I)
    owner = re.sub(r"[\s。.;；,，:：]+$", "", (o[1] if o else "").strip())
    d = re.search(rf"(?:{_DATE_KW})\s*[:：]?\s*({_DATE})", ln, re.I)
    if not d:
        tail = ln[o.end():] if o else ""
        d = re.search(rf"(?:^|[,，;；]\s*)({_DATE})", tail, re.I)
    if not d:
        d = re.match(r"^\s*(?:[-*•]\s*)?(Q[1-4]|H[12]|\d{1,2}\s*月)\s*[:：]", ln, re.I)
    return owner, (d[1].strip() if d else "")


def _cut_plain(s: str, n: int) -> str:
    """Cut at n, but never inside a number (186 must not become 18)."""
    s = str(s or "")
    if n >= len(s) or n <= 0:
        return s[: max(n, 0)]
    if s[n - 1].isdigit() and s[n].isdigit():
        i = n
        while i > 0 and s[i - 1].isdigit():
            i -= 1
        if i >= max(2, n // 3):
            return s[:i]
        j = n
        while j < len(s) and (s[j].isdigit() or s[j] in ".%"):
            j += 1
        return s[:j]
    return s[:n]


def clip_label(s: str, n: int) -> str:
    """Cut a label at a word boundary. Never leave a hanging phrase; if it cannot fit, keep the original."""
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    cut = _cut_plain(s, n)
    while True:
        sp = max(cut.rfind(" "), cut.rfind("-"))
        if sp < max(4, n // 3):
            return s
        cut = cut[:sp].rstrip(" -(")
        if not HANG.search(cut) and not cut.endswith("("):
            return cut


_PAT: dict = {}


def patterns() -> dict:
    """What the authored dense decks measure: text lengths per slot, counts per page, and content-free skeletons."""
    if _PAT:
        return _PAT
    L: dict[str, list[int]] = {}
    skels = []

    def add(k, v):
        if isinstance(v, str) and v.strip():
            L.setdefault(k, []).append(_len(v))

    def strip(o, k=None):
        if isinstance(o, dict):
            return {a: strip(b, a) for a, b in o.items() if a not in ("tones", "image", "exemplar", "tab", "notes") or a == "notes" and isinstance(b, list)}
        if isinstance(o, list):
            if o and all(isinstance(x, (int, float)) for x in o):
                return f"<{len(o)} numbers>"
            return [strip(x, k) for x in o[:3]] + ([f"<{len(o)} in all>"] if len(o) > 3 else [])
        if isinstance(o, str):
            if k in ("type", "layout", "chart", "diagram", "style", "tone", "format", "align", "connect", "value_labels"):
                return o
            if k == "icon":
                return "<icon>"
            if k == "key":
                return "k"
            return f"<{_len(o)} chars>"
        if isinstance(o, (int, float)) and not isinstance(o, bool) and k not in ("col", "col_weight", "cols", "weight", "width", "at", "from", "to"):
            return "<n>"
        return o

    for f in EXAMPLES:
        p = ROOT / f
        if not p.is_file():
            continue
        for s in json.loads(p.read_text("utf-8")).get("slides") or []:
            if s.get("layout") in NOT_CONTENT or not s.get("blocks"):
                continue
            for k in ("title", "subtitle", "message", "source"):
                add(k, s.get(k))
            for b in K.walk_blocks(s):
                t = b.get("type")
                for x in b.get("items") or []:
                    if t == "kpis" and isinstance(x, dict):
                        add("kpi_label", x.get("label")); add("kpi_foot", x.get("foot"))
                    if t == "cards" and isinstance(x, dict):
                        for k in ("title", "label", "text", "foot"):
                            add("card_" + k, x.get(k))
                        for q in x.get("points") or []:
                            add("card_point", q)
                    if t == "bullets":
                        add("note", x if isinstance(x, str) else str(x.get("title", "")) + str(x.get("text", "")))
                if t == "callout":
                    add("callout", b.get("text"))
                if t == "chart":
                    add("chart_title", b.get("title")); add("chart_takeaway", b.get("takeaway"))
            skels.append({"ref": Path(f).stem, "kinds": [b.get("type") for b in K.walk_blocks(s)], "slide": strip(s)})
    budget = {}
    for k, v in L.items():
        v = sorted(v)
        budget[k] = (v[len(v) // 4], int(statistics.median(v)), v[min(len(v) - 1, int(len(v) * 0.9))])
    _PAT.update(budget=budget, skels=skels)
    return _PAT


def fewshot(kinds: set[str], n: int = 2) -> str:
    sk = sorted(patterns()["skels"], key=lambda s: -len(kinds & set(s["kinds"])))
    return "\n".join(json.dumps(s["slide"], ensure_ascii=False)[:2600] for s in sk[:n])


DENSE_FLOOR = {
    "title": 36, "subtitle": 52, "message": 80, "card_title": 16, "card_label": 16,
    "card_text": 80, "card_point": 40, "card_foot": 24, "note": 48, "callout": 60,
    "chart_takeaway": 40, "chart_title": 18, "kpi_label": 12, "kpi_foot": 22,
}


def cap(k: str, lang: str, dflt: int = 30, recipe: str | None = None) -> int:
    b = patterns()["budget"].get(k)
    v = b[2] if b else dflt
    v = max(v, DENSE_FLOOR.get(k, 0))
    if recipe and recipe in FORMS:
        v = max(v, recipe_caps(recipe).get(k, 0))
    return v if lang == "zh" else int(v * 2.2)


def aim(k: str, lang: str) -> str:
    b = patterns()["budget"].get(k, (10, 15, 20))
    f = 1 if lang == "zh" else 2.2
    return f"{int(b[0] * f)}-{int(b[2] * f)}"


# ------------------------------------------------------------------ reading


NUM = r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-+]?\d+(?:\.\d+)?"
CELL = re.compile(rf"^\s*([¥$€£]?)\s*({NUM})\s*([^\d]{{0,6}}?)\s*$")
HEAD = re.compile(r"^(#{1,4}\s+.+|[一二三四五六七八九十]+[、.．].{1,40}|第[一二三四五六七八九十\d]+[部分章节].{0,30}|[（(][一二三四五六七八九十\d]+[)）].{1,40}|\d{1,2}(\.\d{1,2})*\s*[、．]\s*\S.{0,40}|(Part|Section|Chapter)\s+\w+.{0,50})$", re.I)
BULLET = re.compile(r"^\s*([-*•·▪●]|\d{1,2}[.、)）]|[（(]\d{1,2}[)）])\s*")
TIME = re.compile(r"(19|20)\d{2}|^Q[1-4]|^[1-4]Q|\d{2}Q[1-4]|^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)|^\d{1,2}月|^W\d+|^H[12]$|^M\d+|第\d+[周月季天年]|^(Week|Month|Day|Year)\s*\d+|^\d{1,2}[/-]\d{1,2}", re.I)


def num(s) -> float | None:
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return float(s)
    m = re.search(NUM, str(s or ""))
    return float(m[0].replace(",", "")) if m else None


def cell(s: str):
    m = CELL.match(str(s))
    if not m:
        return None
    unit = (m[1] + m[3]).strip()
    return float(m[2].replace(",", "")), unit, len(m[2].split(".")[1]) if "." in m[2] else 0


def fmt(v: float, d: int | None = None) -> str:
    if d is None:
        d = 0 if abs(v - round(v)) < 1e-9 else (1 if abs(v) >= 10 else 2)
    s = f"{v:,.{d}f}"
    return s


def signed(v: float, d: int) -> str:
    return ("+" if v > 0 else "") + fmt(v, d)


def _cells(line: str) -> list[str]:
    s = line.strip().strip("|")
    return [c.strip() for c in s.split("|")]


def _thousands(parts: list[str]) -> list[str]:
    """Join 1,020 and 1,234,567 so a thousands comma is not a column."""
    out, i = [], 0
    while i < len(parts):
        if re.fullmatch(r"\d{1,3}", parts[i] or ""):
            j = i + 1
            while j < len(parts) and re.fullmatch(r"\d{3}(\.\d+)?", parts[j] or ""):
                j += 1
            if j > i + 1:
                out.append(",".join(parts[i:j]))
                i = j
                continue
        out.append(parts[i])
        i += 1
    return out


def _header(cells: list[str]) -> bool:
    """A header is labels, not a data row and not comma-separated prose."""
    if not cells or len(cells) < 2:
        return False
    if any(re.search(r"[:：]", c or "") for c in cells):
        return False
    vals = 0
    for c in cells:
        c = (c or "").strip()
        if re.fullmatch(r"(19|20)\d{2}", c):
            continue
        if CELL.match(c) or re.fullmatch(NUM, c):
            vals += 1
    return vals < 2


def _row(ln: str, sep: str, width: int | None = None) -> list[str] | None:
    """One table row. Join thousands only when the plain split misses the header width."""
    ln = ln.strip()
    if not ln or ln.startswith(("- ", "* ", "#")):
        return None
    if sep == "|":
        if ln.count("|") < 1:
            return None
        return _cells(ln)
    parts = [p.strip() for p in ln.split(sep)]
    if sep == "," and width and len(parts) != width:
        joined = _thousands(parts)
        if len(joined) == width:
            parts = joined
    return parts if len(parts) >= 3 else None


def read(files: list[tuple[str, str]]) -> dict:
    """Sections of lines and tables, as written."""
    secs, tables, lines = [], {}, {}
    title = ""
    for name, text in files:
        raw = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
        if not raw:
            continue
        if not title and len(raw[0]) <= 80 and "|" not in raw[0]:
            title = raw[0].lstrip("# ").strip()
            raw = raw[1:]
        cur = {"head": "", "lines": [], "tables": [], "file": name}
        secs.append(cur)
        i = 0
        while i < len(raw):
            ln = raw[i].strip()
            sep = "|" if ln.count("|") >= 1 and not ln.startswith(("- ", "* ")) else (
                "\t" if "\t" in ln and ln.count("\t") >= 2 else ("," if ln.count(",") >= 2 else None))
            if sep:
                j, rows = i, []
                while j < len(raw):
                    c = _row(raw[j].strip(), sep, len(rows[0]) if rows else None)
                    if not c:
                        break
                    if sep == "|" and all(re.fullmatch(r":?-{2,}:?", x or "--") for x in c):
                        j += 1
                        continue
                    if rows and len(c) != len(rows[0]):
                        break
                    if rows and len(rows) >= 3 and sum(bool(re.search(NUM, x)) for x in c) < 2:
                        break
                    rows.append(c)
                    j += 1
                w = len(rows[0]) if rows else 0
                body = [r for r in rows[1:] if len(r) == w]
                if w >= 2 and len(body) >= 2 and _header(rows[0]):
                    tid = f"T{len(tables) + 1}"
                    tables[tid] = {"id": tid, "cols": rows[0], "rows": body, "text": "\n".join(" | ".join(r) for r in [rows[0]] + body)}
                    cur["tables"].append(tid)
                    i = j
                    continue
            nxt = raw[i + 1].strip() if i + 1 < len(raw) else ""
            data_row = sep and _row(ln, sep) and sum(bool(re.search(NUM, c)) for c in _row(ln, sep)) >= 2
            plain_head = (not data_row and len(ln) <= 32 and not BULLET.match(ln) and not re.search(r"[。；;，,.!！?？]$", ln) and nxt
                          and (BULLET.match(nxt) or "|" in nxt or len(nxt) > 2 * len(ln)) and not re.search(r"\d\s*(%|元|万|亿)", ln))
            if HEAD.match(ln) and not re.search(r"[。；;]$", ln) or plain_head:
                cur = {"head": re.sub(r"^([一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十\d]+[)）]|\d{1,2}(\.\d{1,2})*\s*[、．])\s*", "", ln.lstrip("# ")).strip(),
                       "lines": [], "tables": [], "file": name}
                secs.append(cur)
            else:
                lid = f"L{len(lines) + 1}"
                lines[lid] = BULLET.sub("", ln).strip()
                cur["lines"].append(lid)
            i += 1
    out = []
    for s in secs:
        if not s["lines"] and not s["tables"]:
            continue
        # a long run without headings is cut into page-sized parts
        if len(s["lines"]) > 10:
            k = (len(s["lines"]) + 6) // 7
            size = -(-len(s["lines"]) // k)
            for q in range(k):
                out.append({**s, "head": s["head"] + (f" ({q + 1})" if q else ""), "lines": s["lines"][q * size:(q + 1) * size], "tables": s["tables"] if q == 0 else []})
        else:
            out.append(s)
    for n, s in enumerate(out, 1):
        s["id"] = f"S{n}"
        for t in s["tables"]:
            tables[t]["sec"] = s["id"]
            tables[t]["head"] = s["head"]
    return {"title": title, "secs": out, "tables": tables, "lines": lines}


def sec_text(inv: dict, s: dict) -> str:
    return "\n".join([s["head"]] + [inv["tables"][t]["text"] for t in s["tables"]] + [inv["lines"][li] for li in s["lines"]])


def all_text(inv: dict) -> str:
    """Every line and table in the notes, so a split page can still prove a figure."""
    return "\n".join([inv.get("title") or ""] + list(inv["lines"].values()) + [t["text"] for t in inv["tables"].values()])


# ------------------------------------------------------------------ metrics

METRICS = """You list the measured figures in these notes. Lines are numbered L1, L2 ...
For each figure that measures something, give one item. Copy every number exactly as it stands on that line. Never calculate.
"label": what is measured, at most 8 Chinese characters or 3 English words.
"value": the current or main figure. "unit": its unit as written (%, 亿元, days ...).
"base": the earlier figure of the same measure for the same subject on the same line, if any (last year, before, from X to Y). Never another region's or group's figure. "base_label": what base is (2025, 上线前, before).
"target": the goal of the same measure on the same line, if any.
"better": "up" when a higher value is good, "down" when lower is good.
Skip dates, years, counts that only number a list, and figures that are themselves a change (增长15%).
At most 60 items. JSON only: {"metrics": [{"line": "L3", "label": "", "value": "", "unit": "", "base": "", "base_label": "", "target": "", "better": "up"}]}"""


def _on(v: float, line: str) -> bool:
    return any(abs(float(m.replace(",", "").lstrip("+-")) - abs(v)) < 1e-9 for m in re.findall(NUM, line))


def _dec(s) -> int:
    m = re.search(r"\d\.(\d+)", str(s))
    return len(m[1]) if m else 0


def metric(label, value, unit, base=None, base_label="", target=None, better="up", line="", d=0) -> dict:
    m = {"label": label, "value": value, "unit": unit, "base": base, "base_label": base_label, "target": target,
         "better": "down" if better == "down" else "up", "line": line, "d": d}
    if base is not None:
        diff = value - base
        if unit == "%":
            m["delta"] = signed(diff, max(d, 0)) + "pt"
        elif base and abs(diff / base) >= 0.005 and unit not in ("pt",):
            m["delta"] = signed(diff / abs(base) * 100, 1) + "%"
        else:
            m["delta"] = signed(diff, d) + unit
        m["diff"] = diff
    if target is not None:
        m["met"] = value >= target - 1e-9 if m["better"] == "up" else value <= target + 1e-9
        gap = abs(value - target)
        m["gap"] = fmt(gap, d) + ("pt" if unit == "%" else unit)
    return m


def show(m: dict, k: str = "value") -> str:
    u = m["unit"]
    v = fmt(m[k], m["d"])
    return v + u if u in ("%", "‰") or re.match(r"[\u4e00-\u9fff]", u or "") or not u else (u + v if u in "$€£¥" else f"{v} {u}")


def metrics_from(got: list, inv: dict) -> list[dict]:
    out, seen = [], set()
    for x in got or []:
        if not isinstance(x, dict):
            continue
        lid = str(x.get("line") or "")
        line = inv["lines"].get(lid)
        v = num(x.get("value"))
        if not line or v is None or not _on(v, line):
            continue
        unit = str(x.get("unit") or "").strip()
        if unit in ("pct", "percent", "％"):
            unit = "%"
        if unit and unit not in line:
            unit = "%" if "%" in line and re.search(re.escape(str(x.get("value"))) + r"\s*%", line) else ""
        label = clip_label(str(x.get("label") or "").strip(), 24)
        if not label or (lid, v) in seen:
            continue
        seen.add((lid, v))
        b, t = num(x.get("base")) if x.get("base") not in (None, "") else None, num(x.get("target")) if x.get("target") not in (None, "") else None
        if not unit and 1900 <= v <= 2100 and float(v).is_integer():
            continue
        b = b if b is not None and _on(b, line) and b != v else None
        if b is not None and unit:
            bs = str(x.get("base")).strip()
            if not re.search(re.escape(bs) + r"\s*" + re.escape(unit), line) and not re.search(re.escape(unit) + r"\s*" + re.escape(bs), line):
                b = None
        t = t if t is not None and _on(t, line) else None
        if t is not None and abs(t - v) < 1e-9:
            occ = sum(1 for n in re.findall(NUM, line) if abs(float(n.replace(",", "").lstrip("+-")) - v) < 1e-9)
            if occ <= 1:
                t = None
        bl = clip_label(str(x.get("base_label") or "").strip(), 12)
        if b is not None and not re.search(r"(19|20)\d{2}|去年|上年|上期|上月|上季|同期|前|原|初|基线|from|before|prior|last|previous|baseline|orig", bl + " " + line, re.I):
            b = None
        if b is not None and bl and not re.search(r"\d|前|原|初|上|去|基|before|prior|last|prev|base|orig|old", bl, re.I):
            b = None
        d = max(_dec(x.get("value")), _dec(x.get("base")) if b is not None else 0)
        if bl and any(not _on(float(n.replace(",", "").lstrip("+-")), line) for n in re.findall(NUM, bl)):
            bl = ""
        out.append(metric(label, v, unit, b, bl, t, str(x.get("better") or "up"), lid, d))
    for i, m in enumerate(out, 1):
        m["id"] = f"M{i}"
    return out


def metrics_code(inv: dict) -> list[dict]:
    """Fallback when no model answered: the plain shapes 'from A to B' and 'label V, <year> B, target T'."""
    got = []
    U = r"\s*(%|亿元|万元|元|分钟|小时|天|周|个月|家|人|辆|起|个|次|台|座|条|票|件|分|吨|ms|s|days?|hours?|minutes?|users?|k|M)?"
    for lid, ln in inv["lines"].items():
        for m in re.finditer(rf"([\u4e00-\u9fffA-Za-z ]{{2,16}}?)\s*(?:从|由|from)\s*({NUM}){U}\s*(?:降到|降至|升到|升至|提高到|提升到|到|至|to)\s*({NUM}){U}", ln):
            got.append({"line": lid, "label": m[1].strip()[-8:], "value": m[4], "unit": m[5] or m[3] or "", "base": m[2], "better": "down" if re.search("降|fell|drop", m[0]) else "up"})
        for part in re.split(r"[；;，。]|,(?!\d{3})", ln):
            m = re.match(rf"\s*([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z /]{{1,20}}?)\s*[:：]?\s*({NUM}){U}", part)
            if not m or re.search(r"从|由|from", m[1]):
                continue
            b = re.search(rf"((?:19|20)\d{{2}})\s*年?[^\d，,；;]{{0,6}}({NUM})", part[m.end():])
            t = re.search(rf"(?:目标|target)\s*[:：为]?\s*({NUM})", part, re.I)
            down = bool(t and b and float(t[1].replace(",", "")) < float(b[2].replace(",", "")))
            got.append({"line": lid, "label": m[1].strip(), "value": m[2], "unit": m[3] or "", "base": b[2] if b else "",
                        "base_label": b[1] if b else "", "target": t[1] if t else "", "better": "down" if down else "up"})
    return metrics_from(got, inv)


def told(m: dict, lang: str) -> str:
    w = T[lang]
    s = f"{m['id']} {m['label']} = {show(m)}"
    if m["base"] is not None:
        s += f"; {m['base_label'] or w['base']} {show(m, 'base')}; change {m['delta']}"
    if m["target"] is not None:
        s += f"; {w['target']} {show(m, 'target')} -> {w['met'] if m['met'] else w['missed']} (gap {m['gap']})"
    return s + f" [{m['line']}]"


# ------------------------------------------------------------------ exhibits


def _colinfo(t: dict, c: int):
    vals = [cell(r[c]) for r in t["rows"]]
    if not all(vals):
        return None
    units = {v[1] for v in vals}
    if len(units) != 1:
        return None
    u = units.pop()
    head = t["cols"][c]
    hm = re.search(r"[（(]([^)）]{1,10})[)）]\s*$", head)
    if not u and hm:
        u = hm[1]
    name = re.sub(r"\s*[（(][^)）]{1,10}[)）]\s*$", "", head) if hm else head
    return {"c": c, "name": name, "unit": u, "vals": [v[0] for v in vals], "d": max(v[2] for v in vals)}


def _short(s: str, n: int) -> str:
    s = str(s)
    s = re.sub(r"^(19|20)(\d{2})\s*(Q[1-4]|H[12]|M\d+)", r"\2\3", s)
    return s if len(s) <= n else clip_label(s, n)


def series_from(cats: list) -> int:
    """Compare the last point to the same period a year earlier, else the previous point. Not first-to-last when years differ."""
    n = len(cats)
    if n < 2:
        return 0
    last = str(cats[-1])
    y = re.search(r"(?:19|20)\d{2}", last)
    if not y:
        return 0
    want = last[:y.start()] + str(int(y[0]) - 1) + last[y.end():]
    for i, c in enumerate(cats[:-1]):
        if str(c) == want:
            return i
    tail = re.sub(r"(?:19|20)\d{2}", "", last)
    hits = [i for i, c in enumerate(cats[:-1]) if tail.strip() and re.sub(r"(?:19|20)\d{2}", "", str(c)) == tail]
    return hits[-1] if hits else n - 2


def chart_of(name, cats, vals, unit, d, kind, lang, target=None, delta=False) -> dict:
    n = len(vals)
    hi = max(range(n), key=lambda i: vals[i])
    b = {"type": "chart", "chart": kind, "title": name, "note": unit or " ", "categories": [_short(c, 10 if lang == "zh" else 18) for c in cats],
         "values": [round(v, max(d, 0)) for v in vals], "unit": unit, "decimals": d, "value_labels": "all" if n <= 8 else "highlight",
         "highlight": [n - 1] if delta else [hi]}
    if not unit:
        b.pop("unit")
    if delta and n >= 2:
        b["delta"] = {"from": series_from(cats), "to": n - 1}
    if target is not None:
        b["target"] = {"value": target, "label": f"{T[lang]['target']} {fmt(target, d)}{unit}"}
    return b


def table_exhibits(t: dict, ms: list[dict], lang: str) -> list[dict]:
    w = T[lang]
    cats = [r[0] for r in t["rows"]]
    cols = [ci for c in range(1, len(t["cols"])) if (ci := _colinfo(t, c))]
    out = []
    temporal = sum(bool(TIME.search(c)) for c in cats) >= max(2, len(cats) - 1)
    # metrics in rows, two things compared in columns
    rownum = [[cell(x) for x in r[1:]] for r in t["rows"]]
    mixed = len(t["cols"]) == 3 and all(all(r) for r in rownum) and len({r[0][1] for r in rownum}) > 1 or (
        len(t["cols"]) == 3 and all(all(r) for r in rownum) and not temporal and
        max(r[0][0] for r in rownum) > 20 * max(1e-9, min(abs(r[0][0]) for r in rownum)) and not any(re.search(r"[（(]", h) for h in t["cols"][1:]))
    if mixed:
        rows, pairs = [], []
        for r, (a, b) in zip(t["rows"], rownum):
            d = max(a[2], b[2])
            u = a[1] or b[1]
            gap = signed(a[0] - b[0], d) + ("pt" if u == "%" else u)
            rows.append({"k": r[0], "a": r[1], "b": r[2], "g": gap})
            pairs.append((r[0], a[0], b[0], u, d))
        out.append({"kind": "table", "block": {"type": "table", "title": t["head"] or w["vs"], "style": "lines",
                    "columns": [{"key": "k", "label": t["cols"][0], "width": 1.4}, {"key": "a", "label": t["cols"][1], "align": "right"},
                                {"key": "b", "label": t["cols"][2], "align": "right"}, {"key": "g", "label": w["diff"], "align": "right"}],
                    "rows": rows, "highlight_rows": [0]}, "about": f"comparison table {t['cols'][1]} vs {t['cols'][2]} with computed gap"})
        pct = [p for p in pairs if p[3] == "%"]
        if len(pct) >= 2:
            out.append({"kind": "chart", "block": {"type": "chart", "chart": "column", "title": f"{t['cols'][1]} vs {t['cols'][2]}", "note": "%", "unit": "%",
                        "categories": [_short(p[0], 8 if lang == "zh" else 14) for p in pct], "decimals": max(p[4] for p in pct), "value_labels": "all",
                        "series": [{"name": t["cols"][1], "values": [p[1] for p in pct]}, {"name": t["cols"][2], "values": [p[2] for p in pct]}]},
                        "about": "grouped comparison of the % rows"})
        for p in [p for p in pairs if p[3] != "%"][:2]:
            out.append({"kind": "chart", "small": True, "block": chart_of(p[0], [t["cols"][2], t["cols"][1]], [p[2], p[1]], p[3], p[4], "column", lang, delta=True),
                        "about": f"{p[0]}: {t['cols'][2]} vs {t['cols'][1]}"})
        return out
    # the table itself
    columns = [{"key": "c0", "label": t["cols"][0], "width": 1.3}]
    info = {ci["c"]: ci for ci in cols}
    barred = False
    for c in range(1, len(t["cols"])):
        ci = info.get(c)
        col = {"key": f"c{c}", "label": ci["name"] if ci else t["cols"][c]}
        if ci:
            col.update(unit=ci["unit"], decimals=ci["d"])
            if not barred and not temporal and len(cats) >= 3 and len(t["cols"]) <= 4:
                col["format"], barred = "bar", True
            elif len(cols) >= 3 and len(cats) >= 3:
                col["format"] = "heat"
            else:
                col["format"] = "num"
        columns.append(col)
    rows = [{f"c{c}": (info[c]["vals"][i] if c in info else r[c]) for c in range(len(r))} for i, r in enumerate(t["rows"][:12])]
    tab = {"kind": "table", "block": {"type": "table", "title": t["head"] or w["metric"], "style": "lines", "columns": columns, "rows": rows},
           "about": f"table of {len(cats)} rows: {', '.join(t['cols'])}"}
    charts = []
    keep = []
    for ci in cols:
        if any(abs(sum(o["vals"])) > 0 and all(abs(a / (sum(o["vals"]) or 1) - b / (sum(ci["vals"]) or 1)) < 0.006 for a, b in zip(o["vals"], ci["vals"])) for o in keep):
            continue
        keep.append(ci)
    if not temporal and len(keep) == 1 and len(cols) == 2 and cols[1]["unit"] == "%":
        keep = [cols[1]]
    for k, ci in enumerate(keep):
        if len(cats) < 2:
            continue
        lo_, hi_ = min(ci["vals"]), max(ci["vals"])
        tg = next((m["target"] for m in ms if m["target"] is not None and m["unit"] == ci["unit"] and m["label"] == ci["name"]
                   and lo_ - (hi_ - lo_) <= m["target"] <= hi_ + (hi_ - lo_) and lo_ * 0.8 <= m["value"] <= hi_ * 1.2), None)
        if temporal:
            kind = "line" if len(cats) >= 5 and k % 2 == 0 else "column"
        else:
            kind = "hbar" if len(cats) >= 5 or max(len(c) for c in cats) > (5 if lang == "zh" else 10) else "column"
            if k % 2 and kind == "column":
                kind = "hbar"
        charts.append({"kind": "chart", "block": chart_of(ci["name"], cats[:12], ci["vals"][:12], ci["unit"], ci["d"], kind, lang, tg, delta=temporal),
                       "about": f"{'trend' if temporal else 'ranking'} of {ci['name']} ({ci['unit']}) over {len(cats)} {t['cols'][0]}"})
    if temporal:
        return charts + [tab]
    if len(cols) >= 3:
        return [tab] + charts
    return charts + [tab]


def metric_exhibits(ms: list[dict], lang: str, head: str, ctx: list[str] = ()) -> list[dict]:
    w = T[lang]
    out = []
    paired = [m for m in ms if m["base"] is not None]
    if len(paired) >= 3 or sum(m["target"] is not None for m in ms) >= 2 and len(ms) >= 3:
        has_t = any(m["target"] is not None for m in ms)
        cols = [{"key": "k", "label": w["metric"], "width": 1.4}, {"key": "b", "label": w["base"], "align": "right"},
                {"key": "v", "label": w["now"], "align": "right"}, {"key": "d", "label": w["change"], "align": "right"}]
        if has_t:
            cols += [{"key": "t", "label": w["target"], "align": "right"}, {"key": "s", "label": w["status"], "format": "status", "tones": {w["met"]: "good", w["missed"]: "warn"}}]
        rows = []
        for m in [m for m in ms if m["base"] is not None or m["target"] is not None][:9]:
            r = {"k": m["label"], "b": show(m, "base") if m["base"] is not None else "—", "v": show(m), "d": m.get("delta", "—")}
            if has_t:
                r["t"] = show(m, "target") if m["target"] is not None else "—"
                r["s"] = (w["met"] if m["met"] else w["missed"]) if m["target"] is not None else "—"
            rows.append(r)
        out.append({"kind": "table", "block": {"type": "table", "title": w["scorecard"], "style": "lines", "columns": cols, "rows": rows},
                    "about": f"scorecard of {len(rows)} metrics with computed change"})
    by: dict[str, list] = {}
    for m in ms:
        by.setdefault(m["unit"], []).append(m)
    for u, g in by.items():
        # only parts of one whole share an axis: amounts on separate lines whose sum the notes state
        tot = sum(m["value"] for m in g)
        whole = len({m["line"] for m in g}) == len(g) and u != "%" and any(_on(round(tot, 6), ln) for ln in ctx)
        if len(g) >= 3 and u and whole:
            vs = [m["value"] for m in g]
            if min(vs) >= 0 and max(vs) <= 25 * max(min(vs), 1e-9):
                g = g[:8]
                pp = [m for m in g if m["base"] is not None]
                if len(pp) >= 3:
                    out.append({"kind": "chart", "block": {"type": "chart", "chart": "column", "title": head or w["vs"], "note": u, "unit": u,
                                "categories": [_short(m["label"], 7 if lang == "zh" else 14) for m in pp], "decimals": max(m["d"] for m in pp), "value_labels": "all",
                                "series": [{"name": pp[0]["base_label"] or w["base"], "values": [m["base"] for m in pp]}, {"name": w["now"], "values": [m["value"] for m in pp]}]},
                                "about": f"before/after of {len(pp)} metrics in {u}"})
                else:
                    out.append({"kind": "chart", "block": chart_of(head or w["value"], [m["label"] for m in g], [m["value"] for m in g], u, max(m["d"] for m in g), "hbar", lang),
                                "about": f"{len(g)} figures in {u}"})
    for m in paired[:3]:
        cats, vals = [m["base_label"] or w["before"], w["now"]], [m["base"], m["value"]]
        out.append({"kind": "chart", "small": True, "block": chart_of(m["label"], cats, vals, m["unit"], m["d"], "column", lang, m["target"], delta=True),
                    "about": f"{m['label']} before and after"})
    return out


def exhibits(inv: dict, ms: list[dict], lang: str) -> dict:
    ex = {}
    for s in inv["secs"]:
        mine = [m for m in ms if m["line"] in s["lines"]]
        s["metrics"] = [m["id"] for m in mine]
        s["exhibits"] = []
        got = []
        for t in s["tables"]:
            for e in table_exhibits(inv["tables"][t], ms, lang):
                got.append({**e, "table": t})
        got += metric_exhibits(mine, lang, s["head"], [s["head"]] + [inv["lines"][li] for li in s["lines"]])
        for e in got:
            e["id"], e["sec"] = f"E{len(ex) + 1}", s["id"]
            ex[e["id"]] = e
            s["exhibits"].append(e["id"])
    return ex


# ------------------------------------------------------------------ recipes (authored forms; code fills every figure)


def glyph_size(t) -> float:
    return sum(1.0 if is_cjk(ch) else 0.5 for ch in plain(t))


def room(t: str) -> int:
    """Length a box takes: what the authored page put there, plus a little."""
    return max(6, round(glyph_size(t) * 1.15 + 1))


def recipe_slide(name: str) -> dict:
    slides = json.loads(SAMPLE.read_text("utf-8"))["slides"]
    return copy.deepcopy(slides[FORMS[name][0] - 1])


_RCAPS: dict[str, dict] = {}


def recipe_caps(name: str) -> dict:
    """Per-box length from the authored page, the longest peer in a row."""
    if name in _RCAPS:
        return _RCAPS[name]
    s = recipe_slide(name)
    out = {k: room(s[k]) for k in ("title", "subtitle", "message") if isinstance(s.get(k), str) and s[k]}
    for b in s.get("blocks") or []:
        t = b.get("type")
        if t == "callout" and b.get("text"):
            out["callout"] = max(out.get("callout", 0), room(b["text"]))
        if t == "chart":
            if b.get("takeaway"):
                out["chart_takeaway"] = max(out.get("chart_takeaway", 0), room(b["takeaway"]))
            if b.get("title"):
                out["chart_title"] = max(out.get("chart_title", 0), room(b["title"]))
        for x in b.get("items") or []:
            if not isinstance(x, dict):
                if t == "bullets" and isinstance(x, str):
                    out["note"] = max(out.get("note", 0), room(x))
                continue
            if t == "kpis":
                if x.get("label"):
                    out["kpi_label"] = max(out.get("kpi_label", 0), room(x["label"]))
                if x.get("foot"):
                    out["kpi_foot"] = max(out.get("kpi_foot", 0), room(x["foot"]))
            if t == "cards":
                for k in ("title", "label", "text", "foot"):
                    if x.get(k):
                        out["card_" + k] = max(out.get("card_" + k, 0), room(x[k]))
                for q in x.get("points") or []:
                    out["card_point"] = max(out.get("card_point", 0), room(q))
            if t == "bullets" and (x.get("text") or x.get("title")):
                out["note"] = max(out.get("note", 0), room(str(x.get("title") or "") + str(x.get("text") or "")))
    _RCAPS[name] = out
    return out


def is_temporal(t: dict) -> bool:
    cats = [r[0] for r in t["rows"]]
    return sum(bool(TIME.search(str(c))) for c in cats) >= max(2, len(cats) - 1)


def numeric_n(t: dict) -> int:
    return sum(1 for c in range(1, len(t["cols"])) if _colinfo(t, c))


def is_compare(t: dict) -> bool:
    return (not is_temporal(t)) and (numeric_n(t) >= 2 or (len(t["cols"]) == 3 and numeric_n(t) >= 1))


def colon_or_num(ln: str) -> bool:
    return bool(re.match(r"^.{2,24}?[:：]\s*.+$", ln) or re.match(r"^\d{1,2}[.、)）]", ln))


def held(inv: dict, p: dict, ms: list) -> dict:
    """Which generic facts a page's notes can fill. No domain words."""
    secs = {s["id"]: s for s in inv["secs"]}
    lines = [inv["lines"][li] for li in p["lines"] if li in inv["lines"]]
    tables = [inv["tables"][t] for s in p["secs"] if s in secs for t in secs[s]["tables"]]
    mine = [m for m in ms if m.get("line") in p["lines"]]
    n_series = sum(1 for t in tables if is_temporal(t) and len(t["rows"]) >= 4)
    n_series2 = sum(1 for t in tables if is_temporal(t) and len(t["rows"]) >= 4 and numeric_n(t) >= 2)
    ranking = sum(1 for t in tables if not is_temporal(t) and numeric_n(t) >= 1)
    compare = sum(1 for t in tables if is_compare(t))
    steps = sum(1 for ln in lines if colon_or_num(ln))
    events = sum(1 for ln in lines if TIME.search(ln)) + sum(1 for t in tables for r in t["rows"] if TIME.search(str(r[0])))
    groups = len(mine) if len(mine) >= 3 else max((len(t["rows"]) for t in tables if not is_temporal(t)), default=0)
    narrative = 1 if ranking == 0 and n_series == 0 and (len(lines) >= 3 or (len(lines) >= 1 and sum(len(ln) for ln in lines) >= 80)) else 0
    issues = len(lines) if (ranking == 0 and steps < 3) or p.get("form") == "issues" else 0
    actions = sum(1 for ln in lines if re.search(r"责任人|负责人|owner|due|deadline|(19|20)\d{2}|Q[1-4]|\d{1,2}\s*月", ln, re.I))
    if p.get("form") in ("plan", "ask"):
        actions = max(actions, len(lines))
    if p.get("form") == "issues":
        issues = max(issues, len(lines))
    return {
        "kpis": len(mine), "ranking": ranking, "groups": groups, "steps": steps, "series": n_series,
        "series2": n_series2, "events": events, "targets": sum(1 for m in mine if m.get("target") is not None),
        "narrative": narrative, "compare": compare, "issues": issues, "actions": actions,
    }


def missing_needs(name: str, got: dict) -> list[str]:
    return [k for k, n in NEEDS[name].items() if got.get(k, 0) < n]


def fits(name: str, got: dict) -> bool:
    return name in NEEDS and not missing_needs(name, got)


def pick_recipe(p: dict, inv: dict, ms: list, recent: list[str], seed: int) -> str | None:
    """A recipe is offered only when the notes can fill it. It sets form, which assemble lays out."""
    got = held(inv, p, ms)
    ok = [n for n in FORMS if fits(n, got)]
    hinted = FORM_RECIPE.get(p.get("form"))
    if hinted and hinted in ok:
        return hinted
    if not ok:
        return None
    rng = random.Random(f"dense:{seed}:{p.get('title')}")
    mass = got["kpis"] + got["steps"] + got["issues"] + got["actions"] + len(p.get("lines") or [])
    ok.sort(key=lambda n: (n in recent, sum(NEEDS[n].values()) if mass < 8 else 0, rng.random()))
    return ok[0]


def assign_recipes(pages: list, inv: dict, ms: list, seed: int) -> list:
    recent: list[str] = []
    for i, p in enumerate(pages):
        name = pick_recipe(p, inv, ms, recent, seed + i)
        p["recipe"] = name
        if name:
            p["form"] = RECIPE_FORM.get(name, p.get("form") or "evidence")
            recent.append(name)
            recent = recent[-4:]
    return pages


def bind_writer_fields(block: dict, writer: dict) -> dict:
    """Keep code-built figures. Take highlight and notes; never replace the code's target or axis."""
    w = writer if isinstance(writer, dict) else {}
    if block.get("type") == "chart":
        vals = block.get("values")
        if not isinstance(vals, list):
            ser = block.get("series") or []
            vals = (ser[0].get("values") if ser and isinstance(ser[0], dict) else []) or []
        n = len(vals)
        hl = w.get("highlight")
        if isinstance(hl, list):
            hl = [i for i in hl if isinstance(i, int) and 0 <= i < n]
            if hl:
                block["highlight"] = hl
        cats = block.get("categories") or []
        timed = sum(bool(TIME.search(str(c))) for c in cats) >= max(2, len(cats) - 1)
        one = not block.get("series") or len([s for s in (block.get("series") or []) if isinstance(s, dict)]) <= 1
        if timed and one and isinstance(w.get("delta"), dict) and all(isinstance(w["delta"].get(e), int) and 0 <= w["delta"][e] < n for e in ("from", "to")):
            block["delta"] = {"from": w["delta"]["from"], "to": w["delta"]["to"]}
        if isinstance(w.get("notes"), list):
            notes = [x for x in w["notes"] if isinstance(x, dict) and isinstance(x.get("at"), int) and 0 <= x["at"] < n and str(x.get("text") or "").strip()]
            if notes:
                block["notes"] = notes[:4]
    if block.get("type") == "table":
        tones = w.get("tones") if isinstance(w.get("tones"), dict) else {}
        clean = {str(k): v for k, v in tones.items() if v in TONES}
        if clean:
            for c in block.get("columns") or []:
                if c.get("format") == "status":
                    c["tones"] = clean
        hl = w.get("highlight_rows")
        if isinstance(hl, list):
            block["highlight_rows"] = [i for i in hl if isinstance(i, int) and 0 <= i < len(block.get("rows") or [])]
    return block




def box_faults(sl: dict, recipe: str | None, lang: str) -> list[str]:
    caps = recipe_caps(recipe) if recipe and recipe in FORMS else {}
    bad = []
    for k in ("title", "subtitle", "message"):
        t = sl.get(k) or ""
        if not t:
            if k == "title":
                bad.append("title: missing")
            continue
        lim = caps.get(k) or cap(k, lang)
        if glyph_size(t) > lim * 1.2:
            bad.append(f"{k}: {glyph_size(t):g} characters, room for {lim}")
    if not sl.get("title"):
        bad.append("title: missing")
    return list(dict.fromkeys(bad))


def page_cjk(s: dict) -> int:
    """Chinese characters on a content page. Digits and Latin do not count toward the dense floor."""
    blob = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("src", "uri", "licence", "icon", "layout", "type", "chart", "diagram", "style", "format"):
                    continue
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str):
            blob.append(o)

    walk({k: s[k] for k in ("title", "subtitle", "message", "source", "blocks", "items") if k in s})
    return len(re.findall(r"[\u3400-\u9fff]", "".join(blob)))


def below_floor(sl: dict, lang: str = "zh") -> bool:
    if lang == "zh" or page_cjk(sl):
        return page_cjk(sl) < PAGE_CHARS[0]
    return page_chars(sl) < PAGE_CHARS[0]


_NOTE_ID = re.compile(r"(?:(?<=^)|(?<=[\s。；;]))(?:L|H|M|E)\d+\b[:：.\-]?\s*")


def _plain_notes(notes: str) -> list[str]:
    """Paper sentences only. Internal line ids such as L1 never go on a page."""
    bits = []
    for ln in re.split(r"[\n。；;]", notes or ""):
        ln = re.sub(r"^#+\s*", "", ln).strip()
        ln = _NOTE_ID.sub("", ln).strip(" ：:.-")
        if len(ln) >= 8 and not re.fullmatch(r"(?:L|H|M|E)\d+", ln):
            bits.append(ln)
    return bits


def _page_keys(sl: dict) -> list[str]:
    blob = json.dumps({k: sl.get(k) for k in ("title", "subtitle", "message") if sl.get(k)}, ensure_ascii=False)
    return [w for w in re.findall(r"[\u3400-\u9fff]{2}|\d+(?:\.\d+)?", blob)]



def _repeats_known(line: str, used: str) -> bool:
    """True when the sentence wording is already on the page. Shared figures alone are not a repeat."""
    a = re.sub(r"[\W_]+", "", line or "")
    b = re.sub(r"[\W_]+", "", used or "")
    if len(a) < 12:
        return False
    if a in b:
        return True
    grams = {a[i:i+8] for i in range(len(a) - 7)}
    return bool(grams) and sum(g in b for g in grams) / len(grams) >= 0.95


def lift_page(sl: dict, notes: str, lang: str = "zh") -> dict:
    """Bring a thin dense page up to PAGE_CHARS with prose from the papers. No new figures, no line ids."""
    sl = copy.deepcopy(sl)
    if not below_floor(sl, lang):
        return sl
    bits = _plain_notes(notes)
    if not bits:
        return sl
    keys = _page_keys(sl)
    ranked = sorted(bits, key=lambda ln: -sum(1 for k in keys if k in ln))
    extra = []
    used = json.dumps(sl, ensure_ascii=False)
    for ln in ranked:
        if ln in used or _repeats_known(ln, used):
            continue
        extra.append(ln)
        used += ln
        probe = {**sl, "blocks": [*(sl.get("blocks") or []), {"type": "text", "text": "。".join(extra) + "。"}]}
        if not below_floor(probe, lang):
            break
    if extra:
        prose = "。".join(extra) + "。"
        blocks = [copy.deepcopy(b) for b in sl.get("blocks") or []]
        for b in blocks:
            if b.get("type") == "text":
                b["text"] = (str(b.get("text") or "").rstrip("。") + "。" + prose).strip("。") + "。"
                extra = []
                break
        if extra:
            for b in blocks:
                if b.get("type") != "cards":
                    continue
                for it in b.get("items") or []:
                    if not extra:
                        break
                    it["text"] = (str(it.get("text") or "").rstrip("。") + "。" + extra[0]).strip("。") + "。"
                    extra = extra[1:]
                break
        if extra:
            # The generated prefix would repeat the start of each sentence. Keep only the full sentence.
            items = [{"text": ln} for ln in extra]
            blocks.append({"type": "cards", "items": items})
            if below_floor({**sl, "blocks": blocks}, lang):
                blocks.append({"type": "text", "text": "。".join(extra) + "。"})
        sl["blocks"] = blocks
    return sl


def page_chars(s: dict) -> float:
    """Visible text and figures on a content page (CJK 1, Latin 0.5)."""
    skip = {"layout", "tab", "col", "col_weight", "style", "format", "icon", "chart", "diagram", "type",
            "tone", "good", "key", "align", "connect", "value_labels", "panel", "width", "cols", "weight"}

    def walk(o):
        if isinstance(o, dict):
            return sum(walk(v) for k, v in o.items() if k not in skip)
        if isinstance(o, list):
            return sum(walk(x) for x in o)
        if isinstance(o, str):
            return glyph_size(o)
        if isinstance(o, (int, float)) and not isinstance(o, bool):
            return glyph_size(str(o))
        return 0

    return walk({k: s[k] for k in ("title", "subtitle", "message", "source", "blocks", "items") if k in s})


def densify(sl: dict, p: dict, inv: dict, lang: str, w: dict) -> dict:
    """Fill empty chrome from this page's own head and first line. Do not restate leftover notes."""
    secs = {s["id"]: s for s in inv["secs"]}
    head = (secs.get(p["secs"][0]) or {}).get("head") or ""
    if (sl.get("title") or "") in ("Overview", "概述", w["metric"]):
        sl["title"] = head or sl.get("title") or w["metric"]
    lines = [inv["lines"][li] for li in p["lines"] if li in inv["lines"]]
    stub = ("The notes of this page.", "本页要点。")
    if not sl.get("message") or sl.get("message") in stub:
        sl["message"] = clip(lines[0], cap("message", lang, recipe=p.get("recipe")), keep_fig=True) if lines else sl.get("message")
        if not sl.get("message"):
            sl.pop("message", None)
    if not sl.get("subtitle") and head:
        sl["subtitle"] = clip(head, cap("subtitle", lang, recipe=p.get("recipe")))
    return sl


CUT_SKIP = {"layout", "tab", "col", "col_weight", "style", "format", "icon", "chart", "diagram", "type",
            "tone", "good", "key", "align", "connect", "value_labels", "panel", "width", "cols", "weight",
            "decimals", "highlight", "highlight_rows", "seed", "image"}


def prove_faults(sl: dict, text: str) -> list[str]:
    """Figures on the slide that do not stand in the notes. Paths match cut()."""
    figs = K.Figures(text)
    bad = []

    def walk(o, path: str):
        if isinstance(o, dict):
            if o.get("type") == "chart":
                vals = o.get("values")
                if isinstance(vals, list):
                    for i, v in enumerate(vals):
                        if isinstance(v, (int, float)) and not isinstance(v, bool) and not figs.ok(str(v)):
                            bad.append(f"{path}.values[{i}]: {v} is not in the data")
                for i, s in enumerate(o.get("series") or []):
                    if not isinstance(s, dict):
                        continue
                    for j, v in enumerate(s.get("values") or []):
                        if isinstance(v, (int, float)) and not isinstance(v, bool) and not figs.ok(str(v)):
                            bad.append(f"{path}.series[{i}].values[{j}]: {v} is not in the data")
            for k, v in o.items():
                if k in CUT_SKIP or (o.get("type") == "chart" and k in ("values", "series", "categories")):
                    continue
                walk(v, f"{path}.{k}" if path else k)
            return
        if isinstance(o, list):
            for i, x in enumerate(o):
                walk(x, f"{path}[{i}]")
            return
        if isinstance(o, (int, float)) and not isinstance(o, bool):
            if not figs.ok(str(o)):
                bad.append(f"{path}: {o} is not in the data")
            return
        if isinstance(o, str):
            for m in K.FIG.finditer(o):
                if not figs.ok(m[1], m[2] or ""):
                    bad.append(f"{path}: {m[0].strip()} is not in the data")

    walk(sl, "")
    return list(dict.fromkeys(bad))


def cut(slide: dict, faults: list[str]) -> list[str]:
    """Take out every box whose figure was not proved, so none is ever shown. A title is never cut.
    A chart with one wrong point goes whole."""
    gone = []
    for f in faults:
        path, _, why = f.partition(": ")
        if not why.endswith("is not in the data") or path in ("title", ""):
            continue
        steps = [int(x) if x.isdigit() else x for x in re.findall(r"[^.\[\]]+", path)]
        at = slide
        try:
            for k, x in enumerate(steps[:-1]):
                at = at[x]
                if isinstance(at, dict) and at.get("type") == "chart" and steps[k + 1] in ("values", "series"):
                    at["_cut"] = True
                    break
            else:
                if isinstance(at, dict) and at.get("type") in (None, "callout"):
                    at["_cut"] = True
                else:
                    at[steps[-1]] = None if isinstance(at, list) else ""
        except (KeyError, IndexError, TypeError):
            continue
        gone.append(f"taken out, not in the data: {path} {why.split(' ')[0]}")

    def tidy(o):
        if isinstance(o, list):
            return [y for y in (tidy(x) for x in o) if y not in (None, "", {}, [])]
        if isinstance(o, dict):
            if o.get("_cut"):
                return None
            o = {k: y for k, y in ((k, tidy(v)) for k, v in o.items()) if y not in (None, "")}
            t = o.get("type")
            if t in ("kpis", "cards", "bullets") and not o.get("items"):
                return None
            if t == "table" and not o.get("rows"):
                return None
            if t == "callout" and not o.get("text"):
                return None
            return o
        return o

    if gone:
        slide["blocks"] = tidy(slide.get("blocks") or [])
        for k in ("subtitle", "message"):
            if slide.get(k) == "":
                slide.pop(k)
    return gone


# ------------------------------------------------------------------ plan

PLAN = """You plan a dense management deck. Language: LANG.
You get the request and the notes split into sections (S1 ...), each with its measured figures (M) and ready-made charts and tables (E).
Write N content pages in story order. Group them into 3 to 5 chapters with short names (at most 6 Chinese characters or 2 English words).
- Every section S must be used by exactly one page, except the opening background. A rich section may be split over two pages when each gets its own lines and exhibits.
- "secs": the sections of the page. "lines": only when splitting a section, the L ids this page takes.
- "exhibits": 1 or 2 E ids for the page, the main one first. Prefer charts from the page's own sections. Each E is used once in the whole deck. Every table T must show on some page.
- "form": overview (summary of results), evidence (a chart or table read closely), trend, compare, process (steps or mechanisms), case, issues, plan, ask.
- "title": a full-sentence claim with one figure, at most 32 Chinese characters or 13 English words.
The last page is what is decided or done next; it becomes the closing page.
"meta": 2 or 3 cover cells (period, audience, scope) only from the notes.
JSON only: {"title": "", "subtitle": "", "kicker": "", "meta": [{"label": "", "value": ""}], "pages": [{"chapter": "", "title": "", "secs": ["S2"], "lines": [], "exhibits": ["E1"], "form": "evidence"}]}"""


def _weight(inv, s) -> int:
    return len(sec_text(inv, s)) + 80 * len(s["tables"])


def plan_fix(got: dict, inv: dict, ex: dict, n: int, lang: str) -> list[dict]:
    secs = {s["id"]: s for s in inv["secs"]}
    intro = [s["id"] for s in inv["secs"][:1] if not s["head"] and not s["tables"] and len(s["lines"]) <= 2 and len(inv["secs"]) > 2]
    body = [s["id"] for s in inv["secs"] if s["id"] not in intro]
    pages, used_s, used_l = [], set(), set()
    for p in got.get("pages") or []:
        if not isinstance(p, dict):
            continue
        ss = [s for s in p.get("secs") or [] if s in secs and s not in intro]
        ls = [li for li in p.get("lines") or [] if li in inv["lines"]]
        keep = []
        for s in ss:
            own = [li for li in ls if li in secs[s]["lines"] and li not in used_l]
            if s in used_s and not own:
                continue
            keep.append(s)
        if not keep:
            continue
        take = []
        for s in keep:
            own = [li for li in ls if li in secs[s]["lines"] and li not in used_l]
            take += own or [li for li in secs[s]["lines"] if li not in used_l]
            used_s.add(s)
        used_l.update(take)
        pages.append({"chapter": str(p.get("chapter") or "").strip(), "title": str(p.get("title") or ""), "secs": keep, "lines": take,
                      "exhibits": [e for e in p.get("exhibits") or [] if e in ex], "form": str(p.get("form") or "evidence")})
    # every section has a page, in source order
    for s in body:
        if s in used_s:
            left = [li for li in secs[s]["lines"] if li not in used_l]
            if left:
                next(p for p in reversed(pages) if s in p["secs"])["lines"] += left
            continue
        k = body.index(s)
        at = next((i for i, p in enumerate(pages) if min(body.index(x) for x in p["secs"]) > k), len(pages))
        near = pages[at - 1]["chapter"] if at else (pages[0]["chapter"] if pages else "")
        pages.insert(at, {"chapter": near, "title": secs[s]["head"], "secs": [s], "lines": list(secs[s]["lines"]), "exhibits": [], "form": "evidence"})
        used_s.add(s)
    # too many: merge the lightest neighbours
    def wt(p):
        return sum(len(inv["lines"][li]) for li in p["lines"]) + sum(len(inv["tables"][t]["text"]) for s in p["secs"] for t in secs[s]["tables"])
    while len(pages) > n and len(pages) > 1:
        i = min(range(len(pages) - 1), key=lambda i: wt(pages[i]) + wt(pages[i + 1]))
        a, b = pages[i], pages.pop(i + 1)
        a["secs"] = list(dict.fromkeys(a["secs"] + b["secs"])); a["lines"] += b["lines"]; a["exhibits"] += b["exhibits"]
    def owned(lines):
        return [li for li in lines if _own_date(inv["lines"].get(li, ""))[0]]
    # too few: split a rich page
    while len(pages) < n:
        cand = [p for p in pages if len(p["lines"]) >= 8 and not p.get("split") and sum(len(inv["lines"][li]) for li in p["lines"]) > 300 and len(owned(p["lines"])) < 3]
        if not cand:
            break
        p = max(cand, key=wt)
        if len(p["secs"]) > 1:
            s2 = p["secs"][-1]
            q = {**copy.deepcopy(p), "secs": [s2], "lines": [li for li in p["lines"] if li in secs[s2]["lines"]], "exhibits": [e for e in p["exhibits"] if ex[e]["sec"] == s2], "split": True, "title": secs[s2]["head"]}
            p["secs"] = p["secs"][:-1]; p["lines"] = [li for li in p["lines"] if li not in q["lines"]]; p["exhibits"] = [e for e in p["exhibits"] if e not in q["exhibits"]]; p["split"] = True
        else:
            h = (len(p["lines"]) + 1) // 2
            q = {**copy.deepcopy(p), "lines": p["lines"][h:], "exhibits": [], "split": True, "title": ""}
            p["lines"], p["split"] = p["lines"][:h], True
        pages.insert(pages.index(p) + 1, q)
    for s in body:
        acts = owned(secs[s]["lines"])
        if len(acts) < 3:
            continue
        dest = next((p for p in pages if any(li in p["lines"] for li in acts) or s in p["secs"]), None)
        if not dest:
            continue
        dest["secs"] = list(dict.fromkeys(dest["secs"] + [s]))
        dest["lines"] = list(dict.fromkeys([li for li in dest["lines"] if li not in acts] + acts))
        for p in pages:
            if p is not dest:
                p["lines"] = [li for li in p["lines"] if li not in acts]
    pages[:] = [p for p in pages if p["lines"] or p.get("exhibits")
                or (p["secs"] and not any(s in q["secs"] for q in pages if q is not p for s in p["secs"]))]
    # exhibits: unique, every table shown
    taken = set()
    for p in pages:
        mine = [e for e in p["exhibits"] if e not in taken and ex[e]["sec"] in p["secs"]][:2]
        big = [e for s in p["secs"] for e in secs[s]["exhibits"] if e not in taken and not ex[e].get("small")]
        if big:
            mine = [e for e in mine if not ex[e].get("small")] or big[:1]
        else:
            mine = mine[:1]
        p["exhibits"] = mine
        taken.update(mine)
    for t, tb in inv["tables"].items():
        if any(ex[e].get("table") == t for e in taken):
            continue
        p = next((p for p in pages if tb["sec"] in p["secs"]), None)
        e = next((e for e in secs[tb["sec"]]["exhibits"] if ex[e].get("table") == t), None)
        if p and e:
            p["exhibits"].insert(0, e); taken.add(e)
    for p in pages:
        for t in {ex[e].get("table") for e in p["exhibits"] if ex[e].get("table")}:
            tb = inv["tables"][t]
            temporal = sum(bool(TIME.search(r[0])) for r in tb["rows"]) >= max(2, len(tb["rows"]) - 1)
            ch = [e for e in secs[tb["sec"]]["exhibits"] if ex[e].get("table") == t and ex[e]["kind"] == "chart"]
            mine_t = [e for e in p["exhibits"] if ex[e].get("table") == t]
            if temporal and len(ch) >= 2:
                pick = [e for e in mine_t if e in ch] + [e for e in ch if e not in taken]
                pick = list(dict.fromkeys(pick))[:2]
            elif len(tb["cols"]) <= 3 and ch and not any(ex[e].get("small") for e in ch):
                pick = [next((e for e in mine_t if e in ch), ch[0])]
            else:
                continue
            taken.difference_update(mine_t)
            p["exhibits"] = [e for e in p["exhibits"] if e not in mine_t] + pick
            taken.update(pick)
    for p in pages:
        own = [e for s in p["secs"] for e in secs[s]["exhibits"] if e not in taken]
        want = 2
        for e in own:
            if len(p["exhibits"]) >= want:
                break
            if ex[e].get("small") and p["exhibits"]:
                continue
            if ex[e].get("table") and any(ex[x].get("table") == ex[e]["table"] for x in p["exhibits"]) and len(inv["tables"][ex[e]["table"]]["cols"]) <= 3 and not any(ex[x].get("small") or ex[x]["block"].get("series") for x in secs[ex[e]["sec"]]["exhibits"]):
                continue
            if ex[e]["kind"] == "table" and any(ex[x]["kind"] == "table" for x in p["exhibits"]):
                continue
            if ex[e].get("table") and any(ex[x].get("table") == ex[e]["table"] for x in p["exhibits"]) and ex[e]["kind"] == "chart" and len(p["exhibits"]) and ex[p["exhibits"][0]]["kind"] == "chart" and len(inv["tables"][ex[e]["table"]]["rows"]) < 6:
                continue
            p["exhibits"].append(e); taken.add(e)
        if not p["exhibits"] and own:
            p["exhibits"].append(own[0]); taken.add(own[0])
    # a page with no evidence of its own borrows an unused chart of the deck
    for p in pages:
        if not p["exhibits"] and p["form"] in ("plan", "overview"):
            txt = " ".join(inv["lines"][li] for li in p["lines"])
            spare = [e for e in ex if e not in taken and ex[e]["kind"] == "chart" and not ex[e].get("small")
                     and len(str(ex[e]["block"].get("title") or "")) >= 2 and str(ex[e]["block"]["title"]) in txt]
            if spare:
                p["exhibits"].append(spare[0]); taken.add(spare[0])
    # a page with almost nothing to show joins its neighbour
    def thin(p):
        chars = sum(len(inv["lines"].get(li, "")) for li in p["lines"])
        ntab = sum(len((secs.get(s) or {}).get("tables") or []) for s in p["secs"])
        return ntab == 0 and chars < 80
    i = 0
    while i < len(pages) and len(pages) > 2:
        p = pages[i]
        little = thin(p) or (not p["exhibits"] and wt(p) < 90 and len(p["lines"]) <= 2)
        if little:
            if i == len(pages) - 1:
                j = i - 1
            elif i == 0:
                j = 1
            else:
                j = i + 1 if wt(pages[i + 1]) < wt(pages[i - 1]) else i - 1
            q = pages[j]
            q["secs"] = list(dict.fromkeys((q["secs"] + p["secs"]) if j < i else (p["secs"] + q["secs"])))
            q["lines"] = (q["lines"] + p["lines"]) if j < i else (p["lines"] + q["lines"])
            q["exhibits"] = list(dict.fromkeys((q.get("exhibits") or []) + (p.get("exhibits") or []) if j < i else (p.get("exhibits") or []) + (q.get("exhibits") or [])))
            pages.pop(i)
            i = 0
            continue
        i += 1
    for p in pages:
        p["exhibits"] = p["exhibits"][:3]
        p["chapter"] = p["chapter"] or (re.split(r"[:：（(]", secs[p["secs"][0]]["head"])[0][:10] or "—")
    return pages


# ------------------------------------------------------------------ write

WRITE = """You write the words of one dense management slide. Language: LANG.
The engine has already built the charts and tables from the notes. You choose which measured figures (M) to show and write short, concrete text.
RULES
- Use only what the notes of this page say. Every number you write stands in the notes or in the computed figures listed. Do not calculate new numbers.
- Restate the notes; do not add advice, causes, plans, tools or praise the notes do not contain. Keep the year and subject the notes give.
- State a cause (because, as, after, 导致, 造成, 后) only when the notes state that cause.
- Do not rename a measure: copy the label the notes use for each figure.
- Every card and note carries at least one figure from the notes. Do not repeat a figure already used in the kpis. Do not repeat the same sentence on two cards.
- No filler words such as 显著提升, 助力, 行业领先, 全面, 赋能.
- Say a target is met or missed only as the computed figures say.
- Owner and date only when the notes name them.
- A content page holds 497 to 711 characters of visible text and figures (one Chinese character counts 1, a Latin letter or digit half).
- Fill every slot. Lengths in characters: title AIM_title, subtitle AIM_subtitle, message AIM_message, card title AIM_card_title, card label AIM_card_label, card text AIM_card_text, card point AIM_card_point, note AIM_note, takeaway AIM_callout, chart takeaway AIM_chart_takeaway.
- title: one claim with a figure; wrap the key figure in ==...==. subtitle: scope, period or basis. message: why it matters, one sentence.
- kpis: 4 or 5 M ids of this page, each with a foot (its basis, period or target; never the value again) and an icon. Do not type the kpi value; the engine fills it.
- cards: CARDS cards. Each card is about one line of the notes: give its "line" (L id). Each: title, "m" (an M id) or "value" (a figure from the notes with unit), label (what the value measures), text, 2-3 points, foot (owner, date or basis, may be empty), icon, tone ("" or warn or bad).
- notes: 3 reading notes for the exhibits, each a short title and a text that adds a fact the exhibit does not show.
- exhibits: for each E id, a takeaway that states what its numbers show. You may also set highlight (0-based positions) and notes [{"at","text"}]. Never type chart or table cells; the engine fills them.
- A status column may have tones {the word in the cell: "good"|"warn"|"bad"|"neutral"}.
- steps: STEPS
- rows: ROWS
- takeaway: one sentence with a figure that sums up this page.
- icons: pick a different fitting one for each item from: ICONS
The structure of finished dense pages, words removed, for the feel of the density:
SHOTS
JSON only: {"title": "", "subtitle": "", "message": "", "source": "", "kpis": [{"m": "M1", "label": "", "foot": "", "icon": ""}], "exhibits": [{"e": "E1", "title": "", "takeaway": "", "highlight": [], "notes": [{"at": 0, "text": ""}]}], "cards": [{"line": "L1", "title": "", "m": "", "value": "", "label": "", "text": "", "points": [""], "foot": "", "icon": "", "tone": ""}], "notes": [{"title": "", "text": "", "icon": ""}], "steps": [{"label": "", "items": [""], "icon": ""}], "rows": [{"item": "", "detail": "", "owner": "", "date": ""}], "takeaway": "", "lead": ""}"""


class Guard:
    def __init__(self, text: str, extra: list[str], ids=(), notes: str = ""):
        self.f = K.Figures(text)
        for x in extra:
            self.f.p.update(K.Figures._nums(x))
        self.dropped: list[str] = []
        self.ids, self.notes = ids, notes

    def ok(self, s) -> bool:
        return not K.untraced({"t": str(s)}, self.f)

    def __call__(self, s, limit: int, alt: str = "") -> str:
        s = re.sub(r"\s+", " ", str(s or "")).strip() if not isinstance(s, (dict, list)) else ""
        s = drop_ids(s, self.ids, self.notes).strip(" ·,;:")
        if not s:
            return alt
        if not self.ok(s):
            self.dropped.append(s)
            return alt
        if _len(s) > limit * 1.35:
            s = clip(s, limit, keep_fig=True)
        if s.count("==") % 2:
            s = s.replace("==", "")
        return s


def _clause(s: str) -> int:
    """Prefer 。 or ；. Never cut at 、, a thousands comma, or a Chinese comma that leaves the sentence unfinished."""
    cjk = bool(re.search(r"[\u4e00-\u9fff]", s))
    best = max((s.rfind(c) for c in "。；;"), default=-1)
    if best >= 0:
        return best
    if cjk:
        return max((s.rfind(c) for c in "!?？！"), default=-1)
    best = max((s.rfind(c) for c in "!?？！"), default=-1)
    for m in re.finditer(r",", s):
        i = m.start()
        if i and s[i - 1].isdigit() and re.match(r"\d{3}", s[i + 1:]):
            continue
        best = max(best, i)
    return best


def clip(s: str, n: int, keep_fig: bool = False) -> str:
    """Cut on a clause mark. Never tear a sentence, drop a figure, or leave a hanging English phrase.
    If it cannot fit cleanly, keep the original."""
    s = s.replace("==", "").replace("**", "")
    if len(s) <= n:
        return s
    cut = s[:n]
    k = _clause(cut)
    cjk = bool(re.search(r"[\u4e00-\u9fff]", s))
    if k > n * 0.4:
        out = cut[:k].rstrip("，,；;、 ")
    else:
        extra = None
        for m in re.finditer(r"[，,；;。、.!?？！]", s[n:]):
            i = n + m.start()
            if m[0] == "、" or (cjk and m[0] in ",，"):
                continue
            if m[0] == "," and i and s[i - 1].isdigit() and re.match(r"\d{3}", s[i + 1:]):
                continue
            extra = m
            break
        if extra and n + extra.start() <= int(n * 1.6):
            out = s[:n + extra.start()].rstrip("，,；;、 ")
        else:
            return s
    if HANG.search(out):
        return s
    if out and len(out) < len(s) and out[-1].isdigit() and s[len(out)].isdigit():
        return s
    if keep_fig:
        for f in re.findall(NUM, s):
            v = float(f.replace(",", "").lstrip("+-"))
            if 1900 <= abs(v) <= 2100:
                continue
            if not _on(v, out):
                return s
    return out


def icon_for(want, title, text, used: set) -> str:
    i = icons.resolve(str(want)) if want else None
    if not i or i in used:
        i = iconpick.pick(str(title), "", str(text), used)[0]
    if not i or i in used:
        i = next((x for x in NEUTRAL if x in icons.PATHS and x not in used), "target")
    used.add(i)
    return i


def kpi_item(m: dict, x: dict, g: Guard, lang: str, used: set, text: str = "") -> dict:
    w = T[lang]
    foot = g(x.get("foot"), cap("kpi_foot", lang))
    if foot and (_on(m["value"], foot) or m.get("at") or m.get("fixed")):
        foot = ""
    if m["target"] is not None:
        foot = f"{w['target']} {show(m, 'target')}" + ("" if m["met"] else f" · {w['missed']}")
    elif m["base"] is not None:
        foot = f"{m['base_label'] or w['base']} {show(m, 'base')}"
    elif foot and not re.search(r"\d", foot) and len(foot) > 0:
        foot = foot if any(foot[i:i + 2] in text for i in range(0, max(1, len(foot) - 1), 2)) and sum(foot[i:i + 2] in text for i in range(len(foot) - 1)) >= len(foot) / 2 else ""
    if not foot:
        foot = (f"{m['base_label'] or w['base']} {show(m, 'base')}" if m["base"] is not None else f"{w['target']} {show(m, 'target')}" if m["target"] is not None else m.get("at", ""))
    lab = clip_label(m["label"], cap("kpi_label", lang) + 4)
    it = {"icon": icon_for(x.get("icon"), m["label"], lab, used), "label": lab, "value": fmt(m["value"], m["d"]), "unit": m["unit"]}
    if m.get("delta"):
        it["delta"] = m["delta"]
        if m["better"] == "down":
            it["good"] = False
    if foot:
        foot = LINE_ID.sub("", str(foot)).strip()
        if foot:
            it["foot"] = foot
    return it


def _split_line(ln: str, lang: str) -> tuple[str, str]:
    m = re.match(r"^((?:Q[1-4]|H[12]|\d{1,2}\s*月)|.{1,24}?)\s*(?:(?<!\d)[:：]|[:：](?!\d))\s*(.+)$", ln, re.I)
    if m:
        return m[1].strip(), m[2].strip()
    parts = re.split(r"[，；;]|,(?!\d{3})", ln, maxsplit=1)
    head = parts[0].strip()
    n = 22 if lang == "zh" else 30
    if len(head) > n:
        sp = head.rfind(" ", 0, n)
        head = head[:sp] if sp >= 8 else (_cut_plain(head, n) if lang == "zh" else head)
    return head, ln


def grounded(s: str, text: str) -> bool:
    """Most of a short label's words stand in the notes. Latin uses words; CJK uses character bigrams."""
    if re.search(r"[A-Za-z]{3,}", s):
        words = [w.lower() for w in re.findall(r"[A-Za-z]{3,}", s)]
        if not words:
            return False
        blob = text.lower()
        return sum(w in blob for w in words) >= 0.6 * len(words)
    s = re.sub(r"[\s\W_]+", "", s)
    if len(s) < 2:
        return False
    flat = re.sub(r"[\s\W_]+", "", text)
    grams = [s[i:i + 2] for i in range(len(s) - 1)]
    return sum(q in flat for q in grams) >= 0.6 * len(grams)


def _no_meta(s: str) -> str:
    if not s:
        return s
    keep = [p for p in re.split(r"(?<=[。；;!?？！])|(?<=[^\d.]\.)(?=\s|$)", s) if p.strip() and not re.search(r"\bthe notes\b|these notes|本页要点|原文(显示|未|没有)", p, re.I)]
    return "".join(keep).strip()


def _plan_parts(ln: str, lang: str) -> tuple[str, str, str, str]:
    o, d = _own_date(ln)
    lead = re.match(r"^\s*(?:[-*•]\s*)?((?:Q[1-4]|H[12]|\d{1,2}\s*月))\s*[:：]\s*(.+)$", ln, re.I)
    rest = lead[2] if lead else ln
    rest = re.split(rf"[,，;；]?\s*(?:{_CUT_KW})", rest, maxsplit=1, flags=re.I)[0].strip(" ，,;；。")
    if lead:
        return rest, rest, o, d or lead[1].strip()
    h, body = _split_line(rest, lang)
    return h, body, o, d


def clauses_of(ln: str) -> list[str]:
    return [q.strip(" 。.") for q in re.split(r"[，；;。]|,(?!\d{3})", ln) if q.strip(" 。.")]


def assemble(p: dict, a: dict, inv: dict, ex: dict, M: dict, lang: str, tab: int) -> dict:
    w = T[lang]
    secs = {s["id"]: s for s in inv["secs"]}
    g: Guard = p["_g"]
    C = lambda k: cap(k, lang, recipe=p.get("recipe"))
    a = a if isinstance(a, dict) else {}
    L = lambda k: [x for x in (a.get(k) or []) if isinstance(x, dict)] if isinstance(a.get(k), list) else []
    mids = p["_mids"]
    src_lines = [inv["lines"][li] for li in p["lines"]]
    title = drop_ids(g(a.get("title"), C("title") + 80, g(p["title"], C("title") + 80, secs[p["secs"][0]]["head"] or w["metric"])), inv.get("lines") or {}, all_text(inv) if inv.get("lines") else "").strip()
    sub = g(a.get("subtitle"), C("subtitle"), secs[p["secs"][0]]["head"])
    msg = g(a.get("message"), C("message"))
    source = clip(f"{inv['title'] or w['source']} · {secs[p['secs'][0]]['head']}".strip(" ·"), 60 if lang == "zh" else 120)
    # kpis
    used, kpis, seen = set(), [], set()
    for x in L("kpis"):
        mid = x.get("m")
        if mid in M and mid not in seen and (mid in mids or p["form"] == "overview" and mid in p["_allow"]):
            seen.add(mid); kpis.append(kpi_item(M[mid], x, g, lang, used, p["_text"]))
    if len(kpis) < 4:
        for mid in mids:
            if len(kpis) >= 5:
                break
            if mid not in seen:
                seen.add(mid); kpis.append(kpi_item(M[mid], {}, g, lang, used, p["_text"]))
    kpis = kpis[:5]
    # exhibits
    said = {x.get("e"): x for x in L("exhibits")}
    exs = []
    for e in p["exhibits"]:
        b = copy.deepcopy(ex[e]["block"])
        x = said.get(e, {})
        b["title"] = clip(re.split(r"[:：]", str(b.get("title") or ""))[-1].strip() or str(b.get("title")), C("chart_title") + 8)
        if b["type"] == "chart":
            tk = g(x.get("takeaway"), C("chart_takeaway"))
            if tk:
                b["takeaway"] = tk
        bind_writer_fields(b, x)
        if b["type"] == "chart" and not (b.get("values") or b.get("series")):
            continue
        if b["type"] == "table" and not b.get("rows"):
            continue
        exs.append(b)
    # cards
    used, cards, usedm = set(), [], set()
    pool = set(mids) if p.get("form") != "overview" else (p["_allow"] | set(mids))
    ncard = 8 if (p.get("form") in ("plan", "ask") or p.get("recipe") == "plan") else 4
    def _chg(m, v):
        if m.get("diff") is not None and _on(abs(m["diff"]), v) and not _on(m["value"], v):
            return True
        return bool(m.get("delta") and any(_on(float(n.replace(",", "").lstrip("+-")), v) for n in re.findall(NUM, m["delta"])) and not _on(m["value"], v))
    for x in L("cards")[:ncard]:
        t = _no_meta(g(x.get("title"), C("card_title") + 3))
        if not t:
            continue
        c = {"title": t}
        m = M.get(x.get("m")) if x.get("m") in pool else None
        if m and m["id"] in usedm:
            m = None
        role = "now"
        if m:
            usedm.add(m["id"])
        else:
            v = g(x.get("value"), 12 if lang == "zh" else 16)
            if v and re.search(r"\d", v):
                m = next((M[k] for k in mids if k not in usedm and k in pool and _on(M[k]["value"], v)), None)
                if not m:
                    m = next((M[k] for k in mids if k not in usedm and k in pool and M[k].get("base") is not None and _on(M[k]["base"], v)), None)
                    role = "base" if m else role
                if not m:
                    m = next((M[k] for k in mids if k not in usedm and k in pool and _chg(M[k], v)), None)
                    role = "chg" if m else role
                if m:
                    usedm.add(m["id"])
                else:
                    c["value"] = v
                    lb = g(x.get("label"), C("card_label"))
                    if lb:
                        c["label"] = clip_label(lb, C("card_label") + 8)
        if m:
            c["value"], c["label"] = show(m), m["label"]
            if role in ("base", "chg") and m.get("delta"):
                c["foot"] = m["delta"]
            elif role == "base" and m.get("base") is not None:
                c["foot"] = f"{m['base_label'] or w['base']} {show(m, 'base')}"
        tx = _no_meta(g(x.get("text"), C("card_text")))
        if tx:
            c["text"] = tx
        pts = [_no_meta(q) for q in (g(q, C("card_point") + 4) for q in (x.get("points") or [])[:3] if isinstance(q, str)) if q]
        pts = [q for q in pts if q]
        if pts:
            c["points"] = pts
        elif m:
            own = [q for ln in src_lines for q in clauses_of(ln) if _on(m["value"], q) and len(q) <= C("card_point") + 10]
            if own:
                c["points"] = own[:3]
        ft = g(x.get("foot"), C("card_foot") + 4)
        if not c.get("foot") and ft and grounded(ft, p["_text"]):
            c["foot"] = ft
        if x.get("tone") in ("warn", "bad"):
            c["tone"] = x["tone"]
        if not (c.get("text") or c.get("points")):
            continue
        c["icon"] = icon_for(x.get("icon"), t, (tx or "") + " ".join(pts), used)
        key = (c.get("text") or "") + "|" + "|".join(c.get("points") or [])
        if key.strip("|") and any((q.get("text") or "") + "|" + "|".join(q.get("points") or []) == key for q in cards):
            continue
        cards.append(c)
    if len(cards) < 2:
        cards, used = [], set()
        usedm = set()
        pool = src_lines or [r for s in p["secs"] for t in secs[s]["tables"] for r in [" | ".join(r) for r in inv["tables"][t]["rows"]]]
        take = p["lines"] if p.get("form") in ("plan", "ask") else p["lines"][:3]
        for li in take or []:
            ln = inv["lines"][li]
            h, body = _split_line(ln, lang)
            m = next((M[k] for k in mids if M[k]["line"] == li and k not in usedm), None)
            own = [clip(q, C("card_point") + 8) for q in clauses_of(body) if not m or _on(m["value"], q)][:3]
            c = {"title": clip(m["label"] if m and body == ln else h, C("card_title") + 3), "points": own or [clip(body, C("card_point") + 8)]}
            if m:
                usedm.add(m["id"])
                c["value"], c["label"] = show(m), m["label"]
            c["icon"] = icon_for(None, c["title"], body, used)
            cards.append(c)
        if not cards:
            for ln in pool[:3]:
                h, body = _split_line(ln, lang)
                cards.append({"title": clip(h, C("card_title") + 3), "text": clip(body, C("card_text") + 10), "icon": icon_for(None, h, body, used)})
    if cards:
        cards[-1]["highlight"] = True
    # notes
    used, notes = set(), []
    for x in L("notes")[:3]:
        t, tx = g(x.get("title"), 8 if lang == "zh" else 18), g(x.get("text"), C("note"))
        if tx and (re.search(r"\d", tx) or not src_lines):
            notes.append({"icon": icon_for(x.get("icon"), t, tx, used), "title": t or clip(tx, 6), "text": tx})
    if len(notes) < 2:
        for k in mids:
            if len(notes) >= 3:
                break
            m = M[k]
            if k in seen or m.get("fixed") or m["line"] not in inv["lines"]:
                continue
            q = next((q for ln in src_lines for q in clauses_of(ln) if _on(m["value"], q)), "")
            if q and not any(n["text"] == q for n in notes):
                notes.append({"icon": icon_for(None, m["label"], q, used), "title": clip(m["label"], 8 if lang == "zh" else 18), "text": q})
    # steps
    used, steps = set(), []
    for x in L("steps")[:6]:
        lb = g(x.get("label"), 6 if lang == "zh" else 14)
        its = [q for q in (g(q, 12 if lang == "zh" else 26) for q in (x.get("items") or [])[:4] if isinstance(q, str)) if q]
        if lb and its:
            steps.append({"label": lb, "icon": icon_for(x.get("icon"), lb, " ".join(its), used), "items": its})
    labeled = [(li, *_split_line(inv["lines"][li], lang)) for li in p["lines"] if re.match(r"^.{2,24}?[:：]\s*.+$", inv["lines"][li])]
    if p["form"] == "process" and 3 <= len(labeled) <= 6:
        used = set()
        steps = [{"label": clip(h, 8 if lang == "zh" else 16), "icon": icon_for(next((s["icon"] for s in steps if s["label"] in h or h in s["label"]), None), h, b, used),
                  "items": [clip(q, 16 if lang == "zh" else 34) for q in clauses_of(b)[:4]]} for _, h, b in labeled]
    # rows: when three or more lines carry an owner, one code-built row per action line
    rows = []
    text_l = p["_text"].lower()
    owned = [li for li in p["lines"] if _own_date(inv["lines"][li])[0]]
    if len(owned) >= 3:
        for li in owned:
            ln = inv["lines"][li]
            item, detail, o, d = _plan_parts(ln, lang)
            wr = next((x for x in L("rows") if str(x.get("item") or "") and str(x.get("item")).lower() in ln.lower()), None)
            if wr:
                wi, wd = g(wr.get("item"), 14 if lang == "zh" else 28), g(wr.get("detail"), 26 if lang == "zh" else 56)
                if wi and wi.lower() in ln.lower():
                    item = wi
                if wd:
                    detail = wd
            rows.append({"i": clip(item, 22 if lang == "zh" else 28), "d": clip(detail, 26 if lang == "zh" else 56), "o": o, "t": d})
    else:
        for x in L("rows")[:8]:
            r = {"i": g(x.get("item"), 14 if lang == "zh" else 28), "d": g(x.get("detail"), 26 if lang == "zh" else 56),
                 "o": g(x.get("owner"), 10 if lang == "zh" else 20), "t": g(x.get("date"), 12 if lang == "zh" else 16)}
            if r["o"] and r["o"].lower() not in text_l:
                r["o"] = ""
            if r["t"] and r["t"].lower() not in text_l:
                r["t"] = ""
            src = next((inv["lines"][li] for li in p["lines"] if r["i"] and r["i"].lower() in inv["lines"][li].lower()), "")
            if src:
                o, d = _own_date(src)
                if not r["o"] and o:
                    r["o"] = o
                if not r["t"] and d:
                    r["t"] = d
            if r["i"] and r["d"]:
                rows.append(r)
    rtab = None
    if len(rows) >= 3:
        cols = [{"key": "i", "label": w["item"], "width": 1.2}, {"key": "d", "label": w["detail"], "width": 2.2}]
        if sum(bool(r["o"]) for r in rows) >= len(rows) - 1:
            cols.append({"key": "o", "label": w["owner"]})
        if sum(bool(r["t"]) for r in rows) >= len(rows) - 1:
            cols.append({"key": "t", "label": w["date"]})
        rtab = {"type": "table", "title": clip(secs[p["secs"][0]]["head"] or w["item"], C("chart_title") + 4), "style": "lines", "columns": cols,
                "rows": [{c["key"]: r[c["key"]] or "—" for c in cols} for r in rows]}
    tk = g(a.get("takeaway"), C("callout"))
    call = {"type": "callout", "label": w["conclusion"], "tone": "soft", "text": tk} if tk else None

    form = RECIPE_FORM.get(p.get("recipe") or "") or p["form"]
    strip = {"type": "kpis", "style": "card", "items": kpis} if len(kpis) >= 2 else None
    if strip and all(k in M and M[k].get("fixed") for k in seen):
        strip = None
    charts = [b for b in exs if b["type"] == "chart"]
    tabs = [b for b in exs if b["type"] == "table"]
    if not rtab and not tabs and not charts and len(src_lines) >= 3:
        rr, cols = [], [{"key": "i", "label": w["item"], "width": 1}, {"key": "d", "label": w["detail"], "width": 2.4}]
        od = [_own_date(ln) for ln in src_lines[:8]]
        for ln, (o, d) in zip(src_lines[:8], od):
            h, body = _split_line(ln, lang)
            row = {"i": clip(h, 22 if lang == "zh" else 28), "d": clip(body, 40 if lang == "zh" else 90)}
            if o:
                row["o"] = o
            if d:
                row["t"] = d
            rr.append(row)
        if sum("o" in r for r in rr) >= len(rr) - 1:
            cols.append({"key": "o", "label": w["owner"]})
        if sum("t" in r for r in rr) >= len(rr) - 1:
            cols.append({"key": "t", "label": w["date"]})
        rtab = {"type": "table", "title": clip(secs[p["secs"][0]]["head"] or w["item"], C("chart_title") + 4), "style": "lines",
                "columns": cols, "rows": rr}
    if not tabs and rtab and (form in ("plan", "ask", "issues") or not charts and form not in ("case", "overview", "process")):
        tabs = [rtab]

    def side(cs, n=3, alt=True):
        out = []
        for c in cs[:n]:
            c = copy.deepcopy(c)
            c.pop("highlight", None)
            out.append(c)
        return {"type": "cards", "style": "top", "cols": 1, "items": out}

    def row(cs, style="outline"):
        return {"type": "cards", "style": style, "items": copy.deepcopy(cs)}

    def nb(items):
        return {"type": "bullets", "items": copy.deepcopy(items)}

    def at(b, col, wt=None):
        b = copy.deepcopy(b); b["col"] = col
        if wt:
            b["col_weight"] = wt
        return b

    layout, bl = "panels", []
    if form in ("plan", "ask") and (tabs or len(cards) >= 2 or rows):
        layout = "auto"
        shown = cards if len(cards) >= len(rows or []) else []
        bl = ([strip] if strip else []) + ([tabs[0]] if tabs else [])
        if not tabs and shown:
            bl.append({**row(shown), "cols": 2 if len(shown) >= 4 else 1})
        elif not tabs and rows:
            bl.append(rtab)
    elif form == "process" and len(steps) >= 3 and len(src_lines) >= 3:
        steps = steps[:len(src_lines)]
        layout = "auto"
        bl = [{"type": "diagram", "diagram": "process", "all_accent": False, "active": len(steps) - 1, "title": clip(re.split(r"[:：]", secs[p["secs"][0]]["head"] or title)[-1].strip(), 16 if lang == "zh" else 34), "weight": 0.8, "steps": steps},
              row(cards[:4])]
    elif form == "overview" and strip:
        if len(cards) >= 3 and not any(ex[e].get("table") for e in p["exhibits"]):
            layout, bl = "auto", [strip, row(cards[:3])]
        elif tabs:
            bl = [strip, at(tabs[0], 0, 1.5), at(side(cards), 1)]
        elif charts:
            bl = [strip, at(charts[0], 0, 1.1)] + ([at(nb(notes), 0)] if notes else []) + [at(side(cards), 1)]
        else:
            layout, bl = "auto", [strip, row(cards[:3])]
    elif tabs and charts:
        bl = ([strip] if strip else []) + [at(tabs[0], 0, 1.5)]
        if len(tabs[0]["rows"]) <= 5 and not strip:
            bl.append(at(row(cards[:3], "soft"), 0))
        bl += [at(charts[0], 1)] + ([at(nb(notes[:3]), 1)] if notes else [])
    elif len(charts) >= 2:
        bl = ([strip] if strip else []) + [at(charts[0], 0)] + ([at(nb(notes[:2]), 0)] if notes else []) + [at(charts[1], 1)]
        if len(notes) > 2:
            bl.append(at(nb(notes[2:]), 1))
        if not notes:
            bl.append({**row(cards[:3]), "across": "bottom"})
    elif tabs:
        if strip:
            bl = [strip, at(tabs[0], 0, 1.6), at(side(cards, alt=False), 1)]
        else:
            layout, bl = "table", [tabs[0], side(cards, alt=False)]
    elif charts and all(ex[e].get("small") for e in p["exhibits"]) and len(src_lines) >= 3 and len(cards) >= 3:
        layout, bl = "auto", ([strip] if strip else []) + [row(cards[:3])]
    elif charts:
        if form in ("plan", "issues", "case") and len(cards) >= 4:
            bl = ([strip] if strip else []) + [at({**row(cards[:4]), "cols": 2}, 0, 1.7), at(charts[0], 1)]
        else:
            bl = ([strip] if strip else []) + [at(charts[0], 0, 1.15)] + ([at(nb(notes), 0)] if notes else []) + [at(side(cards), 1)]
    elif src_lines and len(cards) >= 2:
        layout, bl = "auto", ([strip] if strip else []) + [row(cards[:3])]
    else:
        layout = "auto"
        bl = ([strip] if strip else []) + [row(cards[:4])]
        if len(notes) >= 2:
            layout = "stack"
            bl.append(nb(notes))
    if call:
        bl.append(call)
    body = json.dumps(bl, ensure_ascii=False)
    if any(not _on(float(n.replace(",", "").lstrip("+-")), body) for n in re.findall(NUM, title) if not (1900 <= float(n.replace(",", "").lstrip("+-")) <= 2100)):
        alt = g(p["title"], C("title"))
        title = alt if alt and all(_on(float(n.replace(",", "").lstrip("+-")), body) or 1900 <= float(n.replace(",", "").lstrip("+-")) <= 2100 for n in re.findall(NUM, alt)) else re.sub(r"==", "", title)
    title, msg = _no_meta(title), _no_meta(msg or "")
    if call:
        call["text"] = _no_meta(call.get("text") or "")
        if not call["text"]:
            bl = [b for b in bl if b is not call]
            call = None
    s = {"layout": layout, "tab": tab, "title": title, "subtitle": sub, "message": msg, "source": source, "blocks": bl}
    s = {k: v for k, v in s.items() if v not in ("", None)}
    return densify(s, p, inv, lang, w)


def write_page(p: dict, inv: dict, ex: dict, M: dict, lang: str, ask, whole: str, tab: int) -> dict:
    # Pages are written side by side. Table tiles belong to this page, so they go on a copy.
    M = dict(M)
    secs = {s["id"]: s for s in inv["secs"]}
    tabs = [t for s in p["secs"] for t in secs[s]["tables"]]
    borrowed = [ex[e] for e in p["exhibits"] if ex[e]["sec"] not in p["secs"]]
    text = "\n".join([f"[{secs[s]['head']}]" for s in p["secs"]] + [inv["tables"][t]["text"] for t in tabs] + [f"{li} {inv['lines'][li]}" for li in p["lines"]])
    for e in borrowed:
        text += "\n[related] " + (inv["tables"][e["table"]]["text"] if e.get("table") else sec_text(inv, secs[e["sec"]]))
    mids = [m for m, v in M.items() if v["line"] in p["lines"]]
    # a page built on a table can show the table's own figures as tiles
    for t in tabs:
        tb = inv["tables"][t]
        for c in range(1, len(tb["cols"])):
            ci = _colinfo(tb, c)
            if not ci or len(mids) >= 8:
                continue
            temporal = sum(bool(TIME.search(r[0])) for r in tb["rows"]) >= len(tb["rows"]) - 1
            i = len(tb["rows"]) - 1 if temporal else max(range(len(tb["rows"])), key=lambda k: ci["vals"][k])
            mid = f"{t}.{c}"
            same_m = next((v for k, v in M.items() if k.startswith("M") and v["label"] == ci["name"]), None)
            M[mid] = {**metric(ci["name"], ci["vals"][i], ci["unit"], ci["vals"][0] if temporal and ci["vals"][0] != ci["vals"][i] else None,
                               tb["rows"][0][0] if temporal else "", None, same_m["better"] if same_m else "up", t, ci["d"]), "id": mid, "at": tb["rows"][i][0]}
            if not temporal:
                M[mid]["label"] = f"{tb['rows'][i][0]}{ci['name']}" if lang == "zh" else f"{tb['rows'][i][0]} {ci['name']}"
                M[mid]["at"] = ""
                M[mid]["fixed"] = True
            mids.append(mid)
    allow = set(mids)
    if p["form"] in ("overview", "ask", "plan", "issues", "case") or len(mids) < 3:
        allow |= {m for m in M if m.startswith("M")}
    p["_mids"], p["_allow"], p["_text"] = mids, allow, text
    extra = [told(M[m], lang) for m in allow] + [json.dumps(ex[e]["block"], ensure_ascii=False) for e in p["exhibits"]]
    p["_g"] = Guard(text + "\n" + "\n".join(inv["lines"][M[m]["line"]] for m in allow if M[m]["line"] in inv["lines"]), extra, ids=set(inv["lines"]), notes=all_text(inv))
    tongue = "Simplified Chinese" if lang == "zh" else "English"
    ncards = 4 if p["form"] in ("plan", "issues") else 3
    sysm = WRITE.replace("LANG", tongue).replace("CARDS", str(ncards)).replace("ICONS", ", ".join(ICON_MENU))
    sysm = sysm.replace("STEPS", "one step per listed item of the notes, in their order, each a short label and 2-4 short items taken from that line with its figures." if p["form"] == "process" else "leave empty.")
    has_tab = any(ex[e]["kind"] == "table" for e in p["exhibits"])
    sysm = sysm.replace("ROWS", "3 to 7 rows restating the listed items of these notes as a table (item, detail, owner, date); leave owner/date empty when not given." if not has_tab and len(p["lines"]) >= 3 else "leave empty.")
    for k in ("title", "subtitle", "message", "card_title", "card_label", "card_text", "card_point", "note", "callout", "chart_takeaway"):
        sysm = sysm.replace("AIM_" + k, aim(k, lang))
    kinds = {ex[e]["kind"] for e in p["exhibits"]} | {"kpis", "cards"}
    sysm = sysm.replace("SHOTS", fewshot(kinds))
    own = [told(M[m], lang) + (f" (at {M[m]['at']})" if M[m].get("at") else "") for m in mids]
    other = [told(M[m], lang) for m in sorted(allow - set(mids), key=lambda x: (x[0], int(re.search(r"\d+", x)[0]) if re.search(r"\d+", x) else 0))][:24]
    exh = "\n".join(f"{e}: {ex[e]['about']} :: {json.dumps({k: v for k, v in ex[e]['block'].items() if k in ('categories', 'values', 'series', 'unit', 'rows')}, ensure_ascii=False)[:700]}" for e in p["exhibits"]) or "none"
    recipe = p.get("recipe") or ""
    prompt = (f"Deck: {whole}\nThis page ({p['form']}, chapter {p['chapter']}): {p['title']}\n\nNotes of this page:\n{text}\n\n"
              f"Computed figures of this page:\n" + ("\n".join(own) or "none") + ("\n\nOther figures of the deck you may cite:\n" + "\n".join(other) if other else "") +
              f"\n\nExhibits on this page (engine-built; do not type their cells):\n{exh}")
    a = {}
    for k in range(2):
        try:
            a = ask(sysm, prompt, "title")
            break
        except Exception:
            time.sleep(3 * (k + 1))
    sl = assemble(p, a, inv, ex, M, lang, tab)
    bad = box_faults(sl, recipe, lang)
    if bad:
        retry = prompt + (f"\n\nYour page:\n{json.dumps(a, ensure_ascii=False)[:4000]}\n\nWrong, change only this:\n- " + "\n- ".join(bad[:12]))
        try:
            a2 = ask(sysm, retry, "title") or a
            sl2 = assemble(p, a2, inv, ex, M, lang, tab)
            if len(box_faults(sl2, recipe, lang)) <= len(bad):
                sl = sl2
        except Exception:
            pass
    cut(sl, prove_faults(sl, all_text(inv)))
    if below_floor(sl, lang):
        sl = lift_page(sl, text, lang)
    return sl


# ------------------------------------------------------------------ frame

CLOSE = """Write the closing page of a management deck. Language: LANG.
Use only the notes given. title: the decision or next step asked for, with one figure, at most 24 Chinese characters or 10 English words.
subtitle: one sentence of context. items: 3 to 5 actions, each title (at most 20 Chinese characters or 8 words), text (at most 28 Chinese characters or 12 words), owner and date only when the notes give them.
JSON only: {"kicker": "", "title": "", "subtitle": "", "items": [{"title": "", "text": "", "owner": "", "date": ""}]}"""


def closing(p: dict, inv: dict, lang: str, ask, whole: str) -> dict:
    secs = {s["id"]: s for s in inv["secs"]}
    text = "\n".join([secs[s]["head"] for s in p["secs"]] + [inv["tables"][t]["text"] for s in p["secs"] for t in secs[s]["tables"]] + [inv["lines"][li] for li in p["lines"]])
    g = Guard(text + "\n" + "\n".join(inv["lines"].values()), [], ids=set(inv["lines"]), notes=all_text(inv))
    p["_g"] = g
    try:
        a = ask(CLOSE.replace("LANG", "Simplified Chinese" if lang == "zh" else "English"), f"Deck: {whole}\nNotes:\n{text}", "items")
    except Exception:
        a = {}
    f = 1 if lang == "zh" else 2.2
    items = []
    for x in a.get("items") or []:
        if not isinstance(x, dict):
            continue
        it = {"title": g(x.get("title"), int(22 * f)), "text": g(x.get("text"), int(30 * f)), "owner": g(x.get("owner"), int(10 * f)), "date": g(x.get("date"), int(12 * f))}
        if it["owner"] and it["owner"] not in text:
            it["owner"] = ""
        if it["date"] and it["date"] not in text:
            it["date"] = ""
        if it["title"]:
            items.append({k: v for k, v in it.items() if v})
    if len(items) < 2:
        items = []
        for li in p["lines"][:5]:
            h, b = _split_line(inv["lines"][li], lang)
            items.append({"title": clip(h, int(20 * f)), "text": clip(b, int(30 * f))})
    return {"layout": "closing", "kicker": g(a.get("kicker"), int(6 * f), T[lang]["decide"]), "title": g(a.get("title"), int(26 * f), g(p["title"], int(26 * f)) or secs[p["secs"][0]]["head"] or T[lang]["decide"]),
            "subtitle": g(a.get("subtitle"), int(50 * f)), "items": items[:5]}


# ------------------------------------------------------------------ repair

HARD = ("overflow", "offslide", "min_font", "shrunk", "overlap", "text_overlap", "too_much", "squeezed_chart", "title")


def _issues(s: dict) -> list[dict]:
    return [x for x in s.get("issues") or [] if x.get("severity") == "fail" or x.get("rule") in HARD + ("coverage", "empty_area", "sparse", "thin")]


def _rank(s: dict) -> tuple:
    iss = _issues(s)
    return (sum(x.get("severity") == "fail" for x in iss), sum(x.get("rule") in HARD for x in iss), -float(s.get("score") or 0))


def trim(sl: dict, level: int) -> dict:
    sl = copy.deepcopy(sl)
    for b in sl.get("blocks") or []:
        t = b.get("type")
        if t == "cards":
            for c in b["items"]:
                if level == 1:
                    if c.get("points"):
                        c["points"] = c["points"][:2]
                    c.pop("tags", None)
                elif level == 2:
                    if c.get("text") and c.get("points"):
                        c.pop("text")
                    c.pop("foot", None)
                else:
                    c.pop("points", None) if c.get("text") else c.update(points=(c.get("points") or [])[:1])
                    if not c.get("points"):
                        c.pop("points", None)
            if level >= 3 and len(b["items"]) > 2 and b.get("cols") == 1:
                b["items"] = b["items"][:2]
        if t == "bullets":
            b["items"] = b["items"][:2 if level < 3 else 1]
        if t == "table" and level >= 3 and len(b["rows"]) > 8:
            b["rows"] = b["rows"][:8]
        if t == "diagram" and b.get("steps"):
            for st in b["steps"]:
                st["items"] = st["items"][:3 if level == 1 else 2]
        if t == "chart" and level >= 2:
            b.pop("takeaway", None)
    if level >= 2 and sl.get("message"):
        sl["message"] = clip(sl["message"], 40 if re.search(r"[\u4e00-\u9fff]", sl["message"]) else 90, keep_fig=True)
    if level >= 3:
        sl["blocks"] = [b for b in sl["blocks"] if b.get("type") != "bullets"] or sl["blocks"]
    return sl


def relayout(sl: dict) -> dict:
    sl = copy.deepcopy(sl)
    for b in sl.get("blocks") or []:
        for k in ("col", "col_weight", "across", "cols"):
            b.pop(k, None)
    sl["layout"] = "auto"
    return sl


def repair(spec: dict, log, rounds: int = 4) -> tuple[dict, dict]:
    rep = engine.preview(spec, shots=[])["report"]
    best = {s["i"]: (copy.deepcopy(spec["slides"][s["i"]]), _rank(s), s) for s in rep["slides"]}
    for r in range(rounds):
        todo = [i for i, (sl, rk, s) in best.items() if sl.get("blocks") and (rk[0] or rk[1])]
        if not todo:
            break
        cand = copy.deepcopy(spec)
        for i, (sl, _, _) in best.items():
            cand["slides"][i] = copy.deepcopy(sl)
        for i in todo:
            sl, _, s = best[i]
            if any(x.get("rule") == "title" for x in _issues(s)):
                cand["slides"][i]["title"] = clip(sl["title"], max(12, int(_len(sl["title"]) * 0.8)), keep_fig=True)
            cand["slides"][i] = relayout(cand["slides"][i]) if r == 3 else trim(cand["slides"][i], min(3, r + 1))
        try:
            got = engine.preview(cand, shots=[])["report"]
        except Exception as e:
            log(f"repair: {type(e).__name__}")
            break
        for s in got["slides"]:
            if s["i"] in todo and _rank(s) < best[s["i"]][1]:
                best[s["i"]] = (cand["slides"][s["i"]], _rank(s), s)
    out = copy.deepcopy(spec)
    out["slides"] = [best[i][0] for i in range(len(spec["slides"]))]
    return out, engine.preview(out, shots=[])["report"]


def valid(spec: dict, log) -> dict:
    """A slide the engine refuses loses the block it names, never the deck."""
    for _ in range(20):
        errs = schema.validate(spec)
        if not errs:
            return spec
        m = re.match(r"slides\[(\d+)\]\.blocks\[(\d+)\]", errs[0])
        if not m:
            raise engine.SpecError(errs)
        i, j = int(m[1]), int(m[2])
        log(f"dropped a block: {errs[0][:100]}")
        spec["slides"][i]["blocks"].pop(j)
    return spec


# ------------------------------------------------------------------ the deck


def write(files: list[tuple[str, str]], request: str, ask, lang: str = "zh", pages: int | None = None, seed: int = 0, log=lambda t: None, style: dict | None = None) -> dict:
    lang = "zh" if lang == "zh" else "en"
    w = T[lang]
    inv = read(files)
    if not inv["secs"]:
        raise deck_like.DeckLikeError("add your own papers first: reports, a spreadsheet, notes")
    log("读取原文与数据表" if lang == "zh" else "reading the notes and tables")
    numbered = "\n".join(f"{li} {t}" for li, t in inv["lines"].items())
    try:
        ms = metrics_from(ask(METRICS, numbered[:24000], "metrics").get("metrics"), inv)
    except Exception as e:
        log(f"metrics: {type(e).__name__}")
        ms = []
    if len(ms) < 3:
        ms = metrics_code(inv) or ms
    M = {m["id"]: m for m in ms}
    ex = exhibits(inv, ms, lang)
    total = pages or min(14, max(6, len(inv["secs"]) + 2))
    divider = total >= 10
    n = max(2, total - 1 - (1 if divider else 0))          # cover and divider; the last content page is the closing
    desc = []
    for s in inv["secs"]:
        desc.append(f"{s['id']} {s['head'] or '(opening)'}")
        desc += [f"  {t} table: " + inv["tables"][t]["text"].replace("\n", " / ")[:500] for t in s["tables"]]
        desc += [f"  {li} {inv['lines'][li]}" for li in s["lines"]]
        desc += [f"  {told(M[m], lang)}" for m in s["metrics"]]
        desc += [f"  {e} {ex[e]['kind']}: {ex[e]['about']}" for e in s["exhibits"]]
    tongue = "Simplified Chinese" if lang == "zh" else "English"
    log("规划每页内容" if lang == "zh" else "planning the pages")
    try:
        plan = ask(PLAN.replace("LANG", tongue).replace(" N ", f" {n} "), f"Request: {request}\nDocument: {inv['title']}\n\n" + "\n".join(desc)[:30000], "pages")
    except Exception as e:
        log(f"planning: {type(e).__name__}")
        plan = {}
    todo = assign_recipes(plan_fix(plan, inv, ex, n, lang), inv, ms, seed)
    chapters = list(dict.fromkeys(p["chapter"] for p in todo))
    if len(chapters) > 6:
        k = -(-len(todo) // 5)
        for i, p in enumerate(todo):
            p["chapter"] = todo[(i // k) * k]["chapter"]
        chapters = list(dict.fromkeys(p["chapter"] for p in todo))
    whole = f"{plan.get('title') or inv['title']} | " + " / ".join(f"{i}. {p['title']}" for i, p in enumerate(todo, 1))
    done = [0]

    def one(job):
        i, p = job
        if i == len(todo) - 1 and len(todo) > 2 and len(p["lines"]) >= 2 and not any(inv["secs"][int(s[1:]) - 1]["tables"] for s in p["secs"]):
            s = closing(p, inv, lang, ask, whole)
        else:
            s = write_page(p, inv, ex, M, lang, ask, whole, chapters.index(p["chapter"]))
        done[0] += 1
        log(f"写好 {done[0]} / {len(todo)} 页" if lang == "zh" else f"wrote {done[0]} of {len(todo)} pages")
        return s
    slides = deck_like.together(one, list(enumerate(todo)))
    alltext = "\n".join(t for _, t in files)
    g = Guard(alltext, [told(m, lang) for m in ms], ids=set(inv["lines"]), notes=all_text(inv))
    meta = [{"label": g(m.get("label"), 8 if lang == "zh" else 16), "value": g(m.get("value"), 14 if lang == "zh" else 28)} for m in plan.get("meta") or [] if isinstance(m, dict)]
    meta = [m for m in meta if m["label"] and m["value"]][:3]
    cover = {"layout": "cover", "kicker": g(plan.get("kicker"), 16 if lang == "zh" else 32), "title": g(plan.get("title"), 30 if lang == "zh" else 64, inv["title"] or slides[0]["title"]),
             "subtitle": g(plan.get("subtitle"), 44 if lang == "zh" else 96), "image": {"art": "skyline-line", "hero": True}, "meta": meta}
    out = [{k: v for k, v in cover.items() if v}]
    cut = None
    if divider and len(chapters) >= 2 and len(slides) >= 8:
        starts = [i for i in range(1, len(todo) - 1) if todo[i]["chapter"] != todo[i - 1]["chapter"]]
        if starts:
            cut = min(starts, key=lambda i: abs(i - len(todo) / 2))
    for i, s in enumerate(slides):
        if i == cut:
            ch = todo[i]["chapter"]
            k = chapters.index(ch) + 1
            inside = [x["title"].replace("==", "") for x, q in zip(slides, todo) if q["chapter"] == ch]
            out.append({"layout": "section", "number": f"{k:02d}", "kicker": f"SECTION {k:02d} · {ch}", "variant": {"section": "split"},
                        "image": {"art": "rays", "hero": True}, "title": ch, "subtitle": clip(inside[0], 40 if lang == "zh" else 90)})
        out.append(s)
    spec = {"kind": "deck", "meta": {"title": cover["title"].replace("==", ""), "lang": lang, "source": inv["title"] or w["source"], "cover_photo": False, "sections": chapters},
            "style": {**(style or style_for(seed, request)), "seed": seed}, "slides": out}
    def _strip_marks(o):
        if isinstance(o, dict):
            return {k: _strip_marks(v) for k, v in o.items()}
        if isinstance(o, list):
            return [_strip_marks(v) for v in o]
        if isinstance(o, str):
            if o.startswith("data:") or ";base64," in o[:48]:
                return o
            return o.replace("==", "").replace("**", "")
        return o

    spec = _strip_marks(spec)
    for s in spec.get("slides") or []:
        title = str(s.get("title") or "")
        s["title"] = re.sub(r"^(?:L|H|M|E|S)\d+", "", title).strip() or title
    notes = all_text(inv)
    spec = valid(spec, log)
    log("排版、检查" if lang == "zh" else "laying out and checking")
    spec, rep = repair(spec, log)
    before = copy.deepcopy(spec)
    lifted = False
    for s in spec["slides"]:
        if s.get("layout") not in NOT_CONTENT and below_floor(s, lang):
            filled = lift_page(s, notes, lang)
            if filled.get("blocks") != s.get("blocks"):
                s["blocks"] = filled.get("blocks") or s.get("blocks")
                lifted = True
    if lifted:
        spec = valid(spec, log)
        try:
            chk = engine.preview(spec, shots=[])["report"]
            if int(chk.get("fails") or 0) > int(rep.get("fails") or 0):
                for i, s in enumerate(spec["slides"]):
                    if s.get("layout") in NOT_CONTENT or not below_floor(before["slides"][i], lang):
                        continue
                    spec["slides"][i] = relayout(s)
                chk = engine.preview(spec, shots=[])["report"]
            if int(chk.get("fails") or 0) <= int(rep.get("fails") or 0):
                rep = chk
            else:
                # Keep as much of the lift as still fits and still meets the floor.
                trimmed = copy.deepcopy(spec)
                for i, s in enumerate(trimmed["slides"]):
                    if s.get("layout") in NOT_CONTENT or not below_floor(before["slides"][i], lang):
                        continue
                    blocks = [copy.deepcopy(b) for b in s.get("blocks") or []]
                    target = None
                    if blocks and blocks[-1].get("type") == "text":
                        target = blocks[-1]
                        field = "text"
                    elif blocks and blocks[-1].get("type") == "cards" and (blocks[-1].get("items") or []):
                        target = blocks[-1]["items"][-1]
                        field = "text"
                    if not target:
                        continue
                    bits = [x for x in str(target.get(field) or "").rstrip("。").split("。") if x]
                    while len(bits) > 1:
                        bits = bits[:-1]
                        target[field] = "。".join(bits) + "。"
                        s["blocks"] = blocks
                        trimmed["slides"][i] = s
                        if below_floor(s, lang):
                            break
                try:
                    chk2 = engine.preview(trimmed, shots=[])["report"]
                except Exception:
                    chk2 = {"fails": 10**6}
                held = [s for s in trimmed["slides"] if s.get("layout") not in NOT_CONTENT]
                if int(chk2.get("fails") or 0) <= int(rep.get("fails") or 0) and held and all(not below_floor(s, lang) for s in held):
                    spec, rep = trimmed, chk2
                else:
                    spec = before
        except Exception as e:
            log(f"lift: {type(e).__name__}")
            spec = before
    dropped = [{"where": f"page {i + 1}", "text": t, "why": "figure not in the notes"} for i, p in enumerate(todo) for t in p["_g"].dropped]
    pages_out, k = [], 0                                       # the pages as they were finally laid out, each with all of its own geometry: a later change starts from these
    for s in spec["slides"][1:]:
        words = {x: s.get(x, "") for x in ("title", "subtitle", "message")}
        ch = todo[k]["chapter"] if s.get("blocks") and k < len(todo) else ""
        k += bool(s.get("blocks"))
        pages_out.append({**words, "takeaway": "", "chapter": ch, "blocks": s.get("blocks") or [], "k": len(pages_out), "facts": [], "source": s.get("source", ""),
                          "own": {"kicker": "", **{x: v for x, v in s.items() if x not in ("title", "subtitle", "message", "blocks", "source")}}})
    fails = int(rep.get("fails") or 0)
    return {"spec": spec, "pages": pages_out, "plan": {"title": spec["meta"]["title"], "sections": chapters, "pages": [{k: v for k, v in p.items() if not k.startswith("_")} for p in todo]},
            "boxes": [{} for _ in pages_out], "first": 1,
            "report": {"ok": fails == 0, "pages": len(spec["slides"]), "score": rep.get("score"), "fails": fails, "open": [], "slides": rep.get("slides"),
                       "deck_issues": rep.get("deck_issues") or [], "forms": [[b.get("chart") or b.get("diagram") or b["type"] for b in s.get("blocks") or []] for s in spec["slides"]],
                       "dropped": dropped, "dense_mode": {"sections": len(inv["secs"]), "tables": len(inv["tables"]), "metrics": len(ms), "exhibits": len(ex),
                                                          "tables_shown": len({ex[e].get("table") for p in todo for e in p["exhibits"] if ex[e].get("table")}),
                                                          "recipes": [p.get("recipe") for p in todo]}}}
