"""Deterministic icon auto-picker from English and Chinese slide text.

No LLM call and no network (law 3). Matches an item's title, label and body text against
`icons.PATHS`, `icons.ALIASES` and a curated bilingual keyword table, avoids repeating an icon
within the same block when a second match exists, never overwrites an author-supplied icon, and
falls back to numbered markers ("01", "02") on card/list items rather than guessing at random.
Every auto-picked icon is recorded for `report.json` under `auto_icons`.
"""
from __future__ import annotations

import copy
import re
from typing import Any

from . import icons
from .util import plain

# Ambiguous short aliases in icons.ALIASES that should only match when they are the primary label/title word,
# never incidentally inside a longer English sentence.
_WEAK_EN = {
    "up", "down", "new", "add", "more", "go", "no", "yes", "ok", "fit", "view", "watch", "note",
    "about", "ask", "pass", "next", "work", "piece", "point", "line", "set", "run", "open",
}

# Domain English keywords supplementing icons.PATHS and icons.ALIASES (word-stem friendly).
EN_KEYWORDS: dict[str, str] = {
    # AI, agents, software, data
    "agent": "agent", "agents": "agent", "agentic": "agent", "autonomous": "agent",
    "assistant": "robot", "assistants": "robot", "automate": "robot", "automated": "robot",
    "automating": "robot", "bot": "robot", "bots": "robot",
    "llm": "brain", "model": "brain", "models": "brain", "neural": "brain", "inference": "brain",
    "cortex": "network", "ontology": "network", "graph": "network", "connected": "network",
    "sql": "database-search", "query": "database-search", "queries": "database-search",
    "warehouse": "warehouse", "warehouses": "warehouse", "lakehouse": "database",
    "spreadsheet": "document", "spreadsheets": "document", "excel": "document", "csv": "document",
    "files": "document", "documents": "document", "minutes": "document", "reports": "document",
    "slides": "presentation", "deck": "presentation", "decks": "presentation", "pptx": "presentation",
    "demo": "video", "demos": "video", "film": "video", "films": "video", "reel": "video",
    "video": "video", "videos": "video", "screen": "laptop", "studio": "laptop",
    "cloud": "cloud", "servers": "server", "on-prem": "server", "private-ai": "server",
    # People, roles, FDE, sales
    "role": "users", "roles": "users", "workforce": "users", "headcount": "users",
    "team": "team", "teams": "team", "department": "org", "departments": "org",
    "engineer": "user-check", "engineers": "user-check", "forward-deployed": "user-check",
    "founder": "user-check", "leader": "user-check", "owner": "user-check", "owners": "user-check",
    "approval": "user-check", "approve": "check-circle", "approves": "user-check",
    "buyer": "handshake", "buyers": "handshake", "partner": "handshake", "partners": "handshake",
    "client": "handshake", "clients": "handshake", "procurement": "cart",
    # Operations, repeat work, speed, governance
    "repeat": "cycle", "repeated": "cycle", "recurring": "cycle", "routine": "cycle",
    "manual": "clock", "hours": "clock", "late": "clock", "faster": "bolt", "speed": "bolt",
    "handling": "clock", "delay": "hourglass", "delayed": "hourglass", "bottleneck": "hourglass",
    "tasks": "checklist", "checklist": "checklist", "triage": "sliders", "workflow": "process",
    "workflows": "process", "pipeline": "process", "steps": "process", "step": "process",
    "phase": "milestone", "phases": "milestone", "roadmap": "route", "milestone": "milestone",
    "milestones": "milestone",
    "trust": "shield-check", "trusted": "shield-check", "governed": "shield-check",
    "governance": "shield-check", "verified": "shield-check", "audit": "shield-check",
    "audible": "shield-check", "trace": "search", "traced": "search", "source": "search",
    "risk": "alert", "risks": "alert", "gap": "alert", "gaps": "alert", "shortage": "alert",
    "problem": "alert", "pain": "alert", "error": "x-circle", "errors": "x-circle",
    # Finance, metrics, growth, outcomes
    "saving": "coin", "savings": "coin", "lower-cost": "coin", "costs": "coin", "cut": "trend-down",
    "fee": "wallet", "funding": "wallet", "capital": "wallet", "invest": "wallet", "raise": "wallet",
    "budget": "wallet", "price": "money", "pricing": "money", "sales": "chart-bar",
    "revenue": "money", "profit": "trend-up", "margin": "percent", "roi": "trend-up",
    "share": "chart-pie", "fastest": "trend-up", "rose": "trend-up", "lifted": "trend-up",
    "lift": "trend-up", "doubled": "trend-up", "fell": "trend-down", "shrinking": "trend-down",
    "slowed": "trend-down", "target": "target", "result": "trophy", "results": "trophy",
    "traction": "trophy", "validation": "medal", "fortune": "building", "enterprise": "building",
    # Places, logistics, launch
    "malaysia": "map", "malaysian": "map", "singapore": "map-pin", "indonesia": "map",
    "asean": "globe", "asia": "globe", "region": "map", "regions": "map", "regional": "map",
    "sites": "map-pin", "stores": "cart", "outlets": "building", "plant": "factory", "plants": "factory",
    "stock": "box", "sku": "box", "skus": "box", "reorder": "box", "shipments": "truck",
    "pilot": "rocket", "pilots": "rocket", "deploy": "rocket", "deployed": "rocket", "scale": "layers",
}

# Ordered longest/most-specific first so compound Chinese terms win over single characters.
ZH_KEYWORDS: list[tuple[str, str]] = [
    ("智能体", "agent"), ("人工智能", "brain"), ("大模型", "brain"), ("机器人", "robot"), ("自动化", "robot"),
    ("数据库", "database"), ("数据底座", "database"), ("主数据", "database"), ("数据洞察", "database-search"),
    ("口径", "database-search"), ("算力", "chip"), ("芯片", "chip"), ("服务器", "server"), ("云服务", "cloud"),
    ("云化", "cloud"), ("架构", "layers"), ("系统", "layers"), ("平台", "layers"), ("接口", "api"),
    ("代码", "code"), ("研发", "code"), ("算法", "brain"),
    ("中标率", "trophy"), ("中标", "trophy"), ("超额", "trophy"), ("第一", "medal"), ("标杆", "medal"),
    ("回款周期", "clock"), ("回款", "money"), ("现金流", "money"), ("销售收入", "chart-bar"),
    ("销售额", "chart-bar"), ("新签合同", "contract"), ("合同额", "contract"), ("新签", "contract"),
    ("签约", "contract"), ("合同", "contract"), ("毛利率", "percent"), ("利润率", "percent"),
    ("净利润", "coin"), ("利润", "coin"), ("毛利", "coin"), ("客单价", "wallet"), ("投入产出", "scale"),
    ("成本偏差", "sliders"), ("成本", "coin"), ("费用", "receipt"), ("开票", "receipt"), ("报价", "receipt"),
    ("预算", "wallet"), ("投入", "wallet"), ("奖金", "coin"), ("激励", "trophy"), ("融资", "wallet"),
    ("资金", "bank"), ("采购", "cart"), ("订单", "cart"), ("退货", "cycle"),
    ("铁三角", "team"), ("客户经理", "handshake"), ("方案经理", "lightbulb"), ("交付经理", "truck"),
    ("客户关系", "handshake"), ("满意度", "heart"), ("客户", "handshake"), ("伙伴", "handshake"),
    ("合作", "handshake"), ("供应商", "truck"), ("人力资源", "users"), ("团队", "users"), ("人员", "users"),
    ("人力", "users"), ("编制", "users"), ("员工", "user"), ("角色", "users"), ("责任人", "user-check"),
    ("到岗", "user-check"), ("培训", "graduation"), ("带教", "graduation"), ("学习", "graduation"),
    ("仓库", "warehouse"), ("调仓", "warehouse"), ("库存", "box"), ("补货", "box"), ("物料", "box"),
    ("货量", "box"), ("发货", "truck"), ("在途", "route"), ("物流", "truck"), ("供应链", "truck"),
    ("交付", "truck"), ("工厂", "factory"), ("制造", "factory"), ("生产", "factory"), ("产线", "factory"),
    ("运营商", "antenna"), ("核心网", "network"), ("传输网", "network"), ("网络", "network"), ("5g", "signal"),
    ("政企", "building"), ("门店", "building"), ("公司", "building"), ("集团", "building"),
    ("东南亚", "globe"), ("海外", "globe"), ("全球", "globe"), ("国家", "globe"), ("区域", "map"),
    ("华南", "map-pin"), ("华东", "map-pin"), ("华北", "map-pin"), ("西南", "map-pin"), ("站点", "map-pin"),
    ("安全", "shield"), ("合规", "shield-check"), ("审计", "shield-check"), ("评审", "clipboard"),
    ("准入", "shield-check"), ("隐私", "lock"), ("权限", "key"), ("风控", "shield"),
    ("导出", "download"), ("崩溃", "alert"), ("未解决告警", "bell"), ("告警", "bell"), ("预警", "bell"), ("升级", "bell"),
    ("风险", "alert"), ("缺口", "alert"), ("丢标", "alert"), ("瓶颈", "alert"), ("落后", "alert"),
    ("未达", "alert"), ("问题", "alert"), ("投诉", "alert"), ("争议", "alert"),
    ("延误", "hourglass"), ("延期", "hourglass"), ("滞后", "hourglass"), ("等待", "hourglass"),
    ("时长", "clock"), ("工期", "clock"), ("周期", "clock"), ("时限", "clock"), ("准时", "clock"),
    ("日历", "calendar"), ("季度", "calendar"), ("月度", "calendar"), ("年度", "calendar"), ("里程碑", "milestone"),
    ("例会", "presentation"), ("周会", "chat"), ("站会", "chat"), ("会议", "presentation"), ("复盘", "presentation"),
    ("汇报", "presentation"), ("沟通", "chat"), ("回访", "phone"),
    ("流程", "process"), ("环节", "process"), ("机制", "gear"), ("运营", "gear"), ("改造", "wrench"),
    ("闭环", "sync"), ("顺延", "sync"), ("协同", "link"), ("联合", "link"),
    ("商机", "funnel"), ("漏斗", "funnel"), ("转化", "funnel"), ("线索", "search"), ("洞察", "search"),
    ("澄清", "search"), ("盘点", "clipboard"), ("台账", "clipboard"), ("清单", "checklist"), ("行动", "checklist"),
    ("任务", "checklist"), ("事项", "checklist"), ("文档", "document"), ("报告", "document"), ("报表", "document"),
    ("方案", "lightbulb"), ("创新", "lightbulb"), ("策略", "compass"), ("战略", "compass"), ("规划", "compass"),
    ("路线", "route"), ("前移", "route"), ("试点", "rocket"), ("上线", "rocket"), ("推行", "rocket"),
    ("发布", "megaphone"), ("增长", "trend-up"), ("提升", "trend-up"), ("上升", "trend-up"),
    ("下降", "trend-down"), ("缩短", "bolt"), ("快", "bolt"), ("效率", "gauge"), ("负载", "gauge"),
    ("容量", "battery"), ("份额", "chart-pie"), ("占比", "chart-pie"), ("分布", "chart-pie"),
    ("趋势", "chart-line"), ("对比", "chart-bar"), ("指标", "chart-bar"),
    ("达标", "check-circle"), ("达成", "check-circle"), ("完成", "check-circle"), ("批准", "check-circle"),
    ("决策", "flag"), ("目标", "target"), ("重点", "target"), ("质量", "star"),
]

_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")


def _stem(w: str) -> list[str]:
    out = [w]
    if len(w) > 4 and w.endswith("ies"):
        out.append(w[:-3] + "y")
    if len(w) > 4 and w.endswith("es"):
        out.append(w[:-2])
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        out.append(w[:-1])
    if len(w) > 5 and w.endswith("ing"):
        out.extend([w[:-3], w[:-3] + "e"])
    if len(w) > 4 and w.endswith("ed"):
        out.extend([w[:-2], w[:-1]])
    return out


def _lookup_en(tok: str, strong: bool) -> str | None:
    for cand in _stem(tok):
        if cand in EN_KEYWORDS:
            return EN_KEYWORDS[cand]
        if cand in icons.PATHS:
            if not strong and cand in _WEAK_EN:
                continue
            return cand
        if cand in icons.ALIASES:
            if not strong and cand in _WEAK_EN:
                continue
            return icons.ALIASES[cand]
    return None


def candidates(title: str = "", label: str = "", text: str = "") -> list[tuple[str, str, int]]:
    """Return ranked [(icon_name, matched_keyword, score)] for an item's fields."""
    scores: dict[str, tuple[int, int, str]] = {}  # icon -> (score, -first_order, matched_word)
    order = 0

    def record(ico: str, word: str, pts: int) -> None:
        nonlocal order
        resolved = icons.resolve(ico)
        if not resolved:
            return
        prev = scores.get(resolved)
        if prev is None:
            scores[resolved] = (pts, -order, word)
            order += 1
        else:
            scores[resolved] = (prev[0] + pts, prev[1], prev[2])

    fields = [(plain(title), 4, True), (plain(label), 3, True), (plain(text), 1, False)]
    for raw, weight, strong in fields:
        if not raw:
            continue
        low = raw.lower()
        for tok in _WORD_RE.findall(low):
            ico = _lookup_en(tok, strong=strong)
            if ico:
                bonus = 1 if "-" in tok or len(tok) >= 6 else 0
                record(ico, tok, weight * 2 + bonus)
            elif "-" in tok:
                for sub in tok.split("-"):
                    s_ico = _lookup_en(sub, strong=strong)
                    if s_ico:
                        record(s_ico, sub, weight)
        for zh_kw, ico in ZH_KEYWORDS:
            if zh_kw in raw:
                record(ico, zh_kw, weight * 2 + (2 if len(zh_kw) >= 3 else 0))

    ranked = sorted(scores.items(), key=lambda kv: (kv[1][0], kv[1][1]), reverse=True)
    return [(ico, meta[2], meta[0]) for ico, meta in ranked]


def pick(title: str = "", label: str = "", text: str = "", used: set[str] | None = None) -> tuple[str | None, str | None]:
    """Pick the best (icon_name, matched_keyword), avoiding `used` when another match exists."""
    cands = candidates(title=title, label=label, text=text)
    if not cands:
        return None, None
    if used:
        for ico, matched, _ in cands:
            if ico not in used:
                return ico, matched
    return cands[0][0], cands[0][1]


def _item_text(it: dict) -> str:
    parts = [str(it.get("text") or "")]
    for p in it.get("points") or []:
        if isinstance(p, str):
            parts.append(p)
    for p in it.get("items") or []:
        if isinstance(p, str):
            parts.append(p)
    if it.get("foot"):
        parts.append(str(it["foot"]))
    return " ".join(x for x in parts if x)


def _fill_list(items: list, slide_no: int, used: set[str], log: list[dict],
               *, number_fallback: bool = False, title_key: str = "title", label_key: str = "label") -> list:
    out = []
    # Pre-seed `used` with author-chosen icons in this row so auto-picks do not collide with them.
    for it in items:
        if isinstance(it, dict) and it.get("icon"):
            res = icons.resolve(str(it["icon"]))
            if res:
                used.add(res)
    for idx, raw in enumerate(items):
        it = {"title": raw} if isinstance(raw, str) and title_key == "title" else ({"text": raw} if isinstance(raw, str) else dict(raw))
        if "icon" in it and (it["icon"] or it["icon"] is False or it["icon"] == ""):
            out.append(it)
            continue
        title = str(it.get(title_key) or "")
        label = str(it.get(label_key) or "")
        body = _item_text(it)
        ico, matched = pick(title=title, label=label, text=body, used=used)
        if ico:
            it["icon"] = ico
            used.add(ico)
            name = plain(title or label or body).strip()[:48]
            log.append({"slide": slide_no, "item": name, "icon": ico, "matched": matched})
        elif number_fallback and not it.get("num"):
            it["num"] = f"{idx + 1:02d}"
        out.append(it)
    return out


def apply(spec: dict) -> tuple[dict, list[dict]]:
    """Return a copy of `spec` with missing icons filled deterministically, plus the pick log."""
    out = copy.deepcopy(spec)
    log: list[dict] = []
    for si, slide in enumerate(out.get("slides") or []):
        if not isinstance(slide, dict):
            continue
        s_no = si + 1
        lay = slide.get("layout", "auto")
        if lay == "closing" and isinstance(slide.get("items"), list) and slide["items"]:
            slide["items"] = _fill_list(slide["items"], s_no, set(), log, number_fallback=False, title_key="title")
        if isinstance(slide.get("facts"), list) and slide["facts"]:
            slide["facts"] = _fill_list(slide["facts"], s_no, set(), log, number_fallback=False, title_key="label", label_key="value")
        for b in slide.get("blocks") or []:
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "cards":
                if isinstance(b.get("rows"), list):
                    for r in b["rows"]:
                        if isinstance(r, dict):
                            if "icon" not in r and r.get("label"):
                                ico, matched = pick(title=str(r.get("label") or ""), label=str(r.get("sub") or ""))
                                if ico:
                                    r["icon"] = ico
                                    log.append({"slide": s_no, "item": plain(r["label"])[:48], "icon": ico, "matched": matched})
                            if isinstance(r.get("items"), list):
                                r["items"] = _fill_list(r["items"], s_no, set(), log, number_fallback=True)
                elif isinstance(b.get("items"), list):
                    b["items"] = _fill_list(b["items"], s_no, set(), log, number_fallback=True)
            elif t == "kpis" and isinstance(b.get("items"), list):
                b["items"] = _fill_list(b["items"], s_no, set(), log, number_fallback=False, title_key="label", label_key="foot")
            elif t == "bullets" and isinstance(b.get("items"), list):
                if b.get("style") in ("numbered", "check") and not b.get("cards"):
                    continue
                b["items"] = _fill_list(b["items"], s_no, set(), log, number_fallback=bool(b.get("cards")))
            elif t == "events" and isinstance(b.get("items"), list):
                b["items"] = _fill_list(b["items"], s_no, set(), log, number_fallback=False)
            elif t == "diagram":
                dk = b.get("diagram")
                if dk == "process" and isinstance(b.get("steps"), list):
                    b["steps"] = _fill_list(b["steps"], s_no, set(), log, number_fallback=False, title_key="label")
                elif dk == "layers" and isinstance(b.get("layers"), list):
                    b["layers"] = _fill_list(b["layers"], s_no, set(), log, number_fallback=False, title_key="label")
                elif dk == "house" and isinstance(b.get("rows"), list):
                    for r in b["rows"]:
                        if isinstance(r, dict) and isinstance(r.get("items"), list):
                            r["items"] = _fill_list(r["items"], s_no, set(), log, number_fallback=False)
    return out, log
