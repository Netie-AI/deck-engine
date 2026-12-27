"""Evidence -> spec, with no model. POST /compose.

A caller that has already governed its data (DMS: granted tables, audited SQL, every number traced
to a result row) sends that evidence here and gets a renderable spec back. Nothing is invented:
titles and sentences are the caller's, numbers are copied from the rows, and only the layout,
chart kind and order are chosen here. It is the floor a model-written spec must beat, and the
fallback when the model's spec fails the number guard or the checker.

Evidence:
    {"kind": "deck" | "doc", "title", "subtitle", "audience", "org", "date", "lang": "zh" | "en",
     "pack", "seed", "source",
     "sections": [{"id", "title", "body",
                   "charts": [{"label", "type", "x", "series": [col, ...], "rows": [{...}],
                               "highlight": [i], "takeaway"}],
                   "rows": [{...}],            # a result table
                   "kpis": [{"label", "value", "unit", "delta", "spark"}],   # optional KPI strip
                   "source"}],
     "asks": ["owner - action - date", ...],
     "labels": {"column_key": "display label"}}     # optional; keys are otherwise humanised

With no asks, a last section that is text only (no rows, no charts) is the ask: its sentences
become the closing slide's items instead of a slide of their own.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any

from . import charts as C
from . import iconpick
from . import pitch as PITCH
from . import story as STORY
from .util import places

CJK = re.compile(r"[㐀-鿿]")
TYPE_MAP = {"bar": "column", "column": "column", "hbar": "hbar", "line": "line", "area": "area", "pie": "donut",
            "donut": "donut", "stacked": "stacked", "waterfall": "waterfall", "combo": "combo"}
MAX_TABLE_ROWS = 12
MAX_COLUMN_CATS = 12
MAX_HBAR_CATS = 15
# A trailing unit word on a SQL column name (revenue_wan, growth_pct) becomes the label's unit.
UNITS = {"pct": "%", "percent": "%", "wan": "万", "yi": "亿", "usd": "USD", "rmb": "RMB", "cny": "CNY",
         "myr": "MYR", "eur": "EUR", "rm": "RM", "sgd": "SGD", "gbp": "GBP", "kg": "kg"}
WORDS = {
    "en": {"agenda": "Contents", "summary": "What the data says", "findings": "Key findings", "closing": "Decisions and next steps",
           "source": "Source", "top": "top {n} of {m} rows",
           "cut": "first rows; full result in the source"},
    "zh": {"agenda": "目录", "summary": "核心结论", "findings": "关键发现", "closing": "需要决策的事项与下一步",
           "source": "来源", "top": "前 {n} 行，共 {m} 行",
           "cut": "仅列前几行，完整结果见来源"},
}


def _lang(ev: dict) -> str:
    if ev.get("lang") in ("zh", "en"):
        return ev["lang"]
    text = " ".join(str(ev.get(k) or "") for k in ("title", "subtitle")) + " ".join(
        str(s.get("title") or "") for s in ev.get("sections") or [] if isinstance(s, dict))
    return "zh" if len(CJK.findall(text)) > len(text) * 0.15 else "en"


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    elif isinstance(v, str):
        try:
            f = float(v.strip().replace(",", ""))
        except ValueError:
            return None
    else:
        return None
    return f if math.isfinite(f) else None   # NaN is a missing cell; sources refuses an infinite one


def _decimals(values: list[float], cap: int = 2) -> int:
    """Places to show: a value's own digits, at most `cap`, but never so few that a non-zero value
    reads as 0 (0.004567 shows 0.0046, 1e-07 shows 0.0000001). A figure on a slide is a figure the
    rows say. Own digits come from 15 significant digits, so float noise (0.1 + 0.2) is not a digit
    and a value under 1e-6 is not cut to 0 the way a fixed 6-place format cuts it."""
    return max((places(v, cap) for v in values), default=0)


def gap(row: dict, x: str | None, col: str) -> str:
    """'North' has no cost."""
    return f"'{row.get(x, '')}' has no {col}"


def _columns(rows: list[dict]) -> tuple[list[str], list[str]]:
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    numeric = [k for k in keys if all(_num(r.get(k)) is not None for r in rows if r.get(k) not in (None, ""))
               and any(_num(r.get(k)) is not None for r in rows)]
    return keys, numeric


SENTENCE_END = re.compile(r"(?<=[。！？])|(?<=[.!?])(?=\s|$)")
# Asks are often one sentence of clauses: "do A；do B". A semicolon ends an ask, not a sentence.
CLAUSE_END = re.compile(r"(?<=[。！？；])|(?<=[.!?;])(?=\s|$)")
# Chinese column labels for a Chinese deck. Phrases first, then single words; a key with any
# unknown word keeps the English label rather than half a translation.
ZH_PHRASES = {"reorder_level": "补货线", "lead_time": "交期", "risk_score": "风险分", "unit_cost": "单价",
              "last_audit": "最近审计", "expiry_date": "有效期", "unit_price": "单价"}
ZH_WORDS = {"id": "编号", "name": "名称", "location": "地点", "warehouse": "仓库", "capacity": "容量",
            "current": "当前", "load": "负载", "quantity": "数量", "qty": "数量", "gap": "缺口", "status": "状态",
            "shipments": "发货批次", "shipment": "发货", "cost": "成本", "revenue": "收入", "sales": "销售额",
            "orders": "订单", "order": "订单", "profit": "利润", "margin": "毛利率", "growth": "增速", "share": "占比",
            "month": "月份", "year": "年份", "quarter": "季度", "date": "日期", "region": "区域", "channel": "渠道",
            "country": "国家", "city": "城市", "category": "类别", "product": "产品", "customer": "客户",
            "customers": "客户数", "supplier": "供应商", "sku": "SKU", "count": "数量", "total": "合计",
            "avg": "平均", "average": "平均", "amount": "金额", "price": "价格", "units": "件数", "value": "数值",
            "type": "类型", "score": "分", "rate": "率", "target": "目标", "actual": "实际", "plan": "计划",
            "budget": "预算", "inventory": "库存", "stock": "库存", "store": "门店", "segment": "细分",
            "txn": "交易", "audit": "审计", "level": "水平", "delay": "延误", "delayed": "延误", "days": "天数"}
ZH_UNITS = {"pct": "%", "percent": "%", "wan": "万", "yi": "亿", "kg": "公斤", "days": "天", "usd": "美元",
            "rmb": "元", "cny": "元", "myr": "林吉特", "eur": "欧元", "hours": "小时"}


def zh_label(key: str) -> str | None:
    """capacity_kg -> 容量（公斤）, lead_time_days -> 交期（天）. None when a word is unknown."""
    k = str(key).lower()
    if CJK.search(k) or not re.fullmatch(r"[a-z][a-z0-9_ ]*", k):
        return None
    parts = [p for p in re.split(r"[_ ]+", k) if p]
    unit = ZH_UNITS.get(parts[-1]) if len(parts) > 1 else None
    if unit:
        parts = parts[:-1]
    out, i = [], 0
    while i < len(parts):
        pair = "_".join(parts[i:i + 2])
        if i + 1 < len(parts) and pair in ZH_PHRASES:
            out.append(ZH_PHRASES[pair])
            i += 2
        elif parts[i] in ZH_WORDS:
            out.append(ZH_WORDS[parts[i]])
            i += 1
        else:
            return None
    text = "".join(out)
    return f"{text}（{unit}）" if unit else text


def _zh_labels(ev: dict, sections: list[dict]) -> dict:
    """Chinese labels for every row key the evidence uses, under the caller's own labels."""
    keys: list[str] = []
    for sec in sections:
        charts = [c.get("rows") or [] for c in sec.get("charts") or [] if isinstance(c, dict)]
        for rows in [sec.get("rows") or [], *charts]:
            for r in rows:
                if isinstance(r, dict):
                    keys.extend(k for k in r if k not in keys)
    auto = {k: v for k in keys if (v := zh_label(k))}
    given = ev.get("labels") if isinstance(ev.get("labels"), dict) else {}
    return {**auto, **given}


def label(key: str, labels: dict | None = None) -> str:
    """Display label for a column key: the caller's label, else revenue_wan -> Revenue (万)."""
    if labels and key in labels and str(labels[key]).strip():
        return str(labels[key])
    k = str(key)
    if CJK.search(k) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_ ]*", k):
        return k
    parts = [p for p in re.split(r"[_ ]+", k) if p]
    unit = UNITS.get(parts[-1].lower()) if len(parts) > 1 else None
    base = " ".join(parts[:-1] if unit else parts)
    text = base[:1].upper() + base[1:]
    return f"{text} ({unit})" if unit else text


def _sentences(text: str, cap: int = 4, ends: re.Pattern = SENTENCE_END) -> list[str]:
    """Split on sentence ends. A decimal point (4.8%) is not one; a semicolon only with CLAUSE_END."""
    parts = ends.split(str(text or "").strip())
    return [p.strip() for p in parts if p and p.strip()][:cap]


def chart_block(ch: dict, notes: list[str], labels: dict | None = None) -> dict | None:
    rows = [r for r in ch.get("rows") or [] if isinstance(r, dict)]
    if len(rows) < 1:
        return None
    keys, numeric = _columns(rows)
    x = ch.get("x") if ch.get("x") in keys else next((k for k in keys if k not in numeric), None)
    if x is None and keys:
        x = keys[0]
    series = [s for s in (ch.get("series") or []) if s in numeric and s != x] or [k for k in numeric if k != x][:3]
    if not series:
        return None
    given_rows, rows = rows, [r for r in rows if all(_num(r.get(s)) is not None for s in series)]
    notes += [f"chart '{ch.get('label', '')}': {gap(r, x, s)}, left out" for r in given_rows for s in series if _num(r.get(s)) is None][:12]
    if not rows:
        return None
    kind = TYPE_MAP.get(str(ch.get("type") or "").lower(), "column")
    if len(rows) < len(given_rows) and kind in C.WHOLE_KINDS:       # shares or a running total without one part would be figures the rows do not say
        kind = "hbar" if kind == "donut" else "column"
    if kind == "donut" and (len(series) > 1 or len(rows) > 5 or any((_num(r[series[0]]) or 0) < 0 for r in rows)):
        kind = "hbar"
    if kind in ("column", "stacked") and len(rows) > MAX_COLUMN_CATS:
        kind = "hbar" if len(rows) <= MAX_HBAR_CATS and len(series) == 1 else "line"
    if kind == "hbar" and len(rows) > MAX_HBAR_CATS:
        notes.append(f"chart '{ch.get('label', '')}': {len(rows)} categories drawn as a line")
        kind = "line"
    if kind == "combo" and len(series) < 2:
        kind = "column"
    cats = [str(r.get(x, "")) for r in rows]
    vals = [[_num(r[s]) for r in rows] for s in series]
    flat = [v for vs in vals for v in vs if v is not None]
    block: dict[str, Any] = {"type": "chart", "chart": kind, "categories": cats, "decimals": _decimals(flat),
                             "title": str(ch.get("label") or "")}
    if len(series) == 1:
        block["values"] = vals[0]
        if kind in ("column", "hbar") and len(rows) > 1:
            block["highlight"] = [max(range(len(vals[0])), key=lambda i: vals[0][i] or 0)]
            given = ch.get("highlight")
            if isinstance(given, list) and given and all(isinstance(i, int) and 0 <= i < len(rows) for i in given):
                block["highlight"] = given
    else:
        block["series"] = [{"name": label(s, labels), "values": v} for s, v in zip(series, vals)]
        if kind == "combo":
            block["series"][-1]["type"] = "line"
    if kind == "waterfall":
        block["totals"] = [0, len(cats) - 1]
    if ch.get("unit"):
        block["unit"] = str(ch["unit"])
    if ch.get("takeaway"):
        block["takeaway"] = str(ch["takeaway"])
    return block


def table_block(rows: list[dict], title: str, words: dict, notes: list[str], labels: dict | None = None) -> dict | None:
    rows = [r for r in rows if isinstance(r, dict)]
    if not rows:
        return None
    keys, numeric = _columns(rows)
    keys = keys[:6]
    cols = []
    barred = False
    for k in keys:
        if k in numeric:
            vals = [_num(r.get(k)) for r in rows if _num(r.get(k)) is not None]
            # The first measure gets an in-cell bar from zero, so the table reads as a ranking at a glance.
            fmt = "bar" if not barred and len(rows) >= 3 and all(v >= 0 for v in vals) else "num"
            barred = barred or fmt == "bar"
            cols.append({"key": k, "label": label(k, labels), "format": fmt, "decimals": _decimals(vals),
                         "width": 1.6 if fmt == "bar" else 1})
        else:
            cols.append({"key": k, "label": label(k, labels)})
    shown = rows[:MAX_TABLE_ROWS]
    if len(rows) > MAX_TABLE_ROWS:
        notes.append(f"table '{title}': {words['top'].format(n=MAX_TABLE_ROWS, m=len(rows))}")
        # The counts go to the notes, not the page: a row count is not a figure of the rows, and the
        # caller's number guard (DMS Create judge) refuses a figure it cannot trace.
        title = f"{title} ({words['cut']})".strip()
    out_rows = [{k: (_num(r.get(k)) if k in numeric else r.get(k)) for k in keys} for r in shown]
    return {"type": "table", "columns": cols, "rows": out_rows, "title": title}


def kpi_block(rows: list[dict], labels: dict | None = None) -> dict | None:
    """A one-row aggregate with 2 to 5 numeric columns reads best as KPI tiles."""
    if len(rows) != 1 or not isinstance(rows[0], dict):
        return None
    keys, numeric = _columns(rows)
    if not 2 <= len(numeric) <= 5:
        return None
    r = rows[0]
    items = []
    for k in numeric:
        v = _num(r[k])
        d = _decimals([v], cap=6) if v is not None else 0   # the evidence figure at its own precision
        items.append({"label": label(k, labels), "value": f"{v:,.{d}f}" if v is not None else str(r[k])})
    return {"type": "kpis", "items": items}


def _cell_str(v: Any) -> str:
    n = _num(v)
    if n is None:
        return "" if v in (None, "") else str(v)
    d = _decimals([n], cap=6)
    if d == 0 and n == int(n):
        return f"{int(n):,}"
    return f"{n:,.{d}f}"


def _carries_rows(new, rows: list[dict]) -> bool:
    blob = json.dumps(new, ensure_ascii=False)
    for r in rows:
        for v in r.values():
            if v in (None, ""):
                continue
            s = _cell_str(v) if _num(v) is not None else str(v)
            if s and s not in blob:
                return False
    return True


_STEP_NAME = {"step", "stage", "label", "name", "title", "phase"}
_STEP_TEXT = {"text", "detail", "body", "desc", "description", "about", "what"}
_NAME_KEYS = {"name", "who", "person", "founder", "member", "people"}
_ROLE_KEYS = {"role", "title", "job", "seat"}


def _rows_as_process(rows: list[dict], labels: dict | None) -> dict | None:
    """2-6 named steps with every cell kept as label, text, figure or item."""
    if not 2 <= len(rows) <= 6:
        return None
    keys, numeric = _columns(rows)
    str_keys = [k for k in keys if k not in numeric]
    if not str_keys:
        return None
    name_k = next((k for k in str_keys if k.lower() in _STEP_NAME), str_keys[0])
    text_k = next((k for k in str_keys if k != name_k and k.lower() in _STEP_TEXT), None)
    extra = [k for k in str_keys if k not in (name_k, text_k)]
    steps = []
    for r in rows:
        title = str(r.get(name_k) or "").strip()
        if not title:
            return None
        step: dict[str, Any] = {"label": title}
        if text_k and r.get(text_k) not in (None, ""):
            step["text"] = str(r[text_k])
        items = [str(r[k]) for k in extra if r.get(k) not in (None, "")]
        nums = [(k, r[k]) for k in numeric if r.get(k) not in (None, "")]
        if len(nums) == 1:
            k, v = nums[0]
            step["figure"] = _cell_str(v)
            step["figure_label"] = label(k, labels)
        else:
            for k, v in nums:
                items.append(f"{label(k, labels)} {_cell_str(v)}")
        if items:
            step["items"] = items
        steps.append(step)
    out = {"type": "diagram", "diagram": "process", "steps": steps}
    return out if _carries_rows(out, rows) else None


def _rows_as_people(rows: list[dict], labels: dict | None) -> dict | None:
    """2-8 person rows: name, role, other strings as points, figures as value+label. No invented tags."""
    if not 2 <= len(rows) <= 8:
        return None
    keys, numeric = _columns(rows)
    str_keys = [k for k in keys if k not in numeric]
    if not str_keys:
        return None
    name_k = next((k for k in str_keys if k.lower() in _NAME_KEYS), str_keys[0])
    role_k = next((k for k in str_keys if k != name_k and k.lower() in _ROLE_KEYS), None)
    extra = [k for k in str_keys if k not in (name_k, role_k)]
    items = []
    for r in rows:
        title = str(r.get(name_k) or "").strip()
        if not title:
            return None
        it: dict[str, Any] = {"title": title, "icon": "user-check"}
        if role_k and r.get(role_k) not in (None, ""):
            it["text"] = str(r[role_k])
        pts = [str(r[k]) for k in extra if r.get(k) not in (None, "")]
        nums = [(k, r[k]) for k in numeric if r.get(k) not in (None, "")]
        if len(nums) == 1:
            k, v = nums[0]
            it["value"] = _cell_str(v)
            it["label"] = label(k, labels)
        else:
            for k, v in nums:
                pts.append(f"{label(k, labels)} {_cell_str(v)}")
        if pts:
            it["points"] = pts
        items.append(it)
    out = {"type": "cards", "cols": 1, "items": items}
    return out if _carries_rows(out, rows) else None


def _rows_as_versus(rows: list[dict], labels: dict | None) -> dict | None:
    """3-8 aspect rows and exactly two side columns. Never invents a winner or row labels."""
    if not 3 <= len(rows) <= 8:
        return None
    keys, _numeric = _columns(rows)
    if len(keys) != 3:
        return None
    lab, left_k, right_k = keys
    vs_rows = []
    for r in rows:
        name = str(r.get(lab) or "").strip()
        if not name:
            return None
        vs_rows.append({
            "label": name,
            "left": _cell_str(r[left_k]) if r.get(left_k) not in (None, "") else "",
            "right": _cell_str(r[right_k]) if r.get(right_k) not in (None, "") else "",
        })
    out = {"type": "diagram", "diagram": "versus",
           "left": {"title": label(left_k, labels)},
           "right": {"title": label(right_k, labels)},
           "rows": vs_rows}
    return out if _carries_rows(out, rows) else None


def _pitch_exhibit(beat: str, rows: list[dict], labels: dict | None) -> dict | None:
    """Per-beat exhibit from evidence rows, only when every cell survives."""
    if beat in ("product", "model"):
        return _rows_as_process(rows, labels)
    if beat == "team":
        return _rows_as_people(rows, labels)
    if beat in ("competition", "solution"):
        return _rows_as_versus(rows, labels)
    return None


def _section_slide(sec: dict, ev: dict, words: dict, notes: list[str], n: int,
                   beat: str | None = None, pitch: bool = False) -> dict:
    title = str(sec.get("title") or "")
    body = str(sec.get("body") or "")
    labels = ev.get("labels") if isinstance(ev.get("labels"), dict) else None
    blocks: list[dict] = []
    for ch in (sec.get("charts") or [])[:3]:
        b = chart_block(ch, notes, labels) if isinstance(ch, dict) else None
        if b:
            blocks.append(b)
    rows = [r for r in sec.get("rows") or [] if isinstance(r, dict)]
    exhibit = _pitch_exhibit(beat, rows, labels) if pitch and beat else None
    kpis = None if exhibit else kpi_block(rows, labels)
    if exhibit:
        blocks.insert(0, exhibit)
    elif kpis:
        blocks.insert(0, kpis)
    elif rows and len(blocks) < 2:
        t = table_block(rows, "", words, notes, labels)
        if t:
            blocks.append(t)
    tiles = [k for k in sec.get("kpis") or [] if isinstance(k, dict) and k.get("label") and k.get("value") not in (None, "")]
    if tiles and not kpis and not exhibit:   # the caller's KPI strip: figures it computed from the same rows
        blocks.insert(0, {"type": "kpis", "items": tiles[:5]})
    said = _sentences(body)
    charts_n = sum(1 for b in blocks if b["type"] == "chart")
    message = ""
    if said and blocks:
        # the first sentence is the key message under the title; the rest support the exhibit
        message, said = said[0], said[1:]
    if said:
        if charts_n == 1 and len(blocks) == 1 and len(said) >= 2:
            blocks.append({"type": "bullets", "style": "numbered", "items": [{"text": s} for s in said]})
        elif blocks:
            blocks.append({"type": "callout", "label": "So what" if words is WORDS["en"] else "解读", "text": ("" if words is WORDS["zh"] else " ").join(said[:2])})
        elif len(said) <= 5:
            # a few short lines and no exhibit: numbered rows, not four lines lost in a page-size panel
            early = {"layout": "closing", "auto_kicker": True, "title": title, "items": [{"title": x} for x in said]}
            if beat:
                early["beat"] = beat
            return early
        else:
            blocks.append({"type": "text", "text": said})
    if not blocks:
        blocks.append({"type": "text", "text": [title]})
    # the engine numbers the section ("01"), so the number is never a figure a guard has to trace
    slide: dict[str, Any] = {"layout": "auto", "auto_kicker": True, "title": title, "blocks": blocks}
    if message:
        slide["message"] = message
    rid = str(sec.get("result_id") or sec.get("id") or "").strip()
    if rid:
        slide["result_id"] = rid
        for b in blocks:
            if b.get("type") in ("chart", "kpis", "table"):
                b["result_id"] = rid
    if exhibit or any(b["type"] in ("chart", "kpis", "table") for b in blocks):
        slide["source"] = str(sec.get("source") or ev.get("source") or "")
    if beat:
        slide["beat"] = beat
    if pitch and beat and exhibit:
        tid = PITCH.resolve(ev.get("pitch") or ev.get("story"))
        want = PITCH.layout_of(beat, tid)
        if PITCH.compatible(slide, want):
            slide["layout"] = want
        elif exhibit.get("diagram") == "process":
            slide["layout"] = "process_icons"
        elif exhibit.get("type") == "cards":
            slide["layout"] = "stack"
        elif exhibit.get("diagram") == "versus":
            slide["layout"] = "framework"
    return slide


def _cover_art(ev: dict, sections: list[dict]) -> str:
    txt = (" ".join(str(ev.get(k) or "") for k in ("title", "subtitle", "org", "audience"))
           + " " + " ".join(str(s.get("title") or "") for s in sections)).lower()
    if any(w in txt for w in ("warehouse", "sku", "inventory", "shipment", "freight", "仓库", "库存", "补货", "发货", "物流")):
        return "containers"
    if any(w in txt for w in ("agent", "ai", "model", "cortex", "dms", "sql", "data", "智能", "数据", "系统", "算力")):
        return "topology"
    if any(w in txt for w in ("network", "cloud", "server", "ops", "网络", "运维")):
        return "mesh"
    return "skyline"


def _add_matched_icons(slides: list[dict]) -> None:
    """Attach deterministic keyword-matched icons onto composed items without introducing digits."""
    spec_tmp = {"slides": slides}
    enriched, _ = iconpick.apply(spec_tmp)
    for orig_s, new_s in zip(slides, enriched["slides"]):
        if isinstance(new_s.get("items"), list) and isinstance(orig_s.get("items"), list):
            for o_it, n_it in zip(orig_s["items"], new_s["items"]):
                if isinstance(o_it, dict) and isinstance(n_it, dict) and n_it.get("icon") and not any(ch.isdigit() for ch in n_it["icon"]):
                    o_it["icon"] = n_it["icon"]
        for o_b, n_b in zip(orig_s.get("blocks") or [], new_s.get("blocks") or []):
            if not (isinstance(o_b, dict) and isinstance(n_b, dict)):
                continue
            if o_b.get("type") in ("kpis", "bullets", "cards", "events") and isinstance(o_b.get("items"), list):
                used: set[str] = set()
                for o_it in o_b["items"]:
                    if isinstance(o_it, dict) and not o_it.get("icon"):
                        ico, _ = iconpick.pick(
                            title=str(o_it.get("title") or o_it.get("label") or ""),
                            label=str(o_it.get("foot") or ""),
                            text=str(o_it.get("text") or ""),
                            used=used,
                        )
                        if ico and not any(ch.isdigit() for ch in ico):
                            o_it["icon"] = ico
                            used.add(ico)


def _item_title(it) -> str:
    if isinstance(it, dict):
        return str(it.get("title") or it.get("text") or "").strip()
    return str(it).strip()


# Closing draws at most 6 action rows (layouts._closing_actions).
_CLOSING_ITEMS = 6
_TRAIL_PUNCT = " \t.;:;。；！？!?，,"


def _item_key(it) -> str:
    """Dedupe key: case-fold and drop trailing punctuation."""
    return _item_title(it).strip().lower().rstrip(_TRAIL_PUNCT)


def _merge_trailing_closings(slides: list[dict]) -> None:
    """A text-only last section becomes a closing; asks add another. Keep one, lose no text.

    Merge only when the combined items fit the closing cap; otherwise leave the two slides.
    """
    while (len(slides) >= 2
           and slides[-2].get("layout") == "closing"
           and slides[-1].get("layout") == "closing"):
        a, b = slides[-2], slides[-1]
        items: list = []
        seen: set[str] = set()

        def add(it) -> None:
            row = it if isinstance(it, dict) else {"title": str(it)}
            key = _item_key(row) or json.dumps(row, ensure_ascii=False, sort_keys=True)
            if key in seen:
                return
            seen.add(key)
            items.append(row)

        at = str(a.get("title") or "").strip()
        bt = str(b.get("title") or "").strip()
        for it in a.get("items") or []:
            add(it)
        extra_bits = " ".join(str(a.get(k) or "") for k in ("subtitle", "message", "text")).strip()
        if at and _item_key(at) != _item_key(bt) and _item_key(at) not in seen:
            row: dict[str, Any] = {"title": at}
            if extra_bits:
                row["text"] = extra_bits
            add(row)
        elif extra_bits and _item_key(extra_bits) not in seen:
            add({"title": extra_bits})
        for it in b.get("items") or []:
            add(it)
        if len(items) > _CLOSING_ITEMS:
            return
        merged = dict(b)
        merged["items"] = items
        merged["beat"] = "ask"
        for k in ("subtitle", "kpis", "points", "text", "message"):
            if a.get(k) and not b.get(k):
                merged[k] = a[k]
        slides[-2:] = [merged]


def compose(ev: dict) -> tuple[dict, list[str]]:
    """Return (spec, notes). Notes say what was cut or changed, so the caller can show it."""
    if not isinstance(ev, dict):
        raise ValueError("evidence must be a JSON object")
    kind = ev.get("kind", "deck")
    if kind not in ("deck", "doc"):
        raise ValueError(f"kind '{kind}' must be 'deck' or 'doc'")
    lang = _lang(ev)
    words = WORDS[lang]
    notes: list[str] = []
    sections = [s for s in ev.get("sections") or [] if isinstance(s, dict)]
    if not sections:
        raise ValueError("sections: need at least one section")
    if lang == "zh":
        ev = {**ev, "labels": _zh_labels(ev, sections)}
    meta = {"title": str(ev.get("title") or sections[0].get("title") or ""), "org": str(ev.get("org") or ""),
            "date": str(ev.get("date") or ""), "lang": lang, "source": str(ev.get("source") or "")}
    if any(str(s.get("result_id") or "").strip() for s in sections):
        meta["require_result_id"] = True
    if kind == "doc":
        return _doc(ev, sections, meta, words, notes), notes
    story_mode = STORY.resolve_story(ev.get("story")) if ev.get("story") else "pyramid"
    pitch_tpl = PITCH.resolve(ev.get("pitch") or ev.get("story"))
    tpl = PITCH.get(pitch_tpl) or {}
    if story_mode == "classic-pitch" and not ev.get("pack"):
        pack = tpl.get("pack") or "cinematic-blue"
        density = tpl.get("density") or "airy"
    else:
        pack = ev.get("pack") or ("huawei-red" if lang == "zh" else "consult")
        density = "dense" if pack == "huawei-red" else "standard"
    style: dict[str, Any] = {"pack": pack, "density": density}
    if ev.get("preset"):
        style["preset"] = str(ev["preset"])
    if ev.get("seed") is not None:
        style["seed"] = ev["seed"]
    cover: dict[str, Any] = {"layout": "cover", "kicker": meta["org"] or str(ev.get("audience") or ""),
                             "title": meta["title"], "subtitle": str(ev.get("subtitle") or ""),
                             "image": {"art": _cover_art(ev, sections), "hero": True}}
    if story_mode == "classic-pitch":
        cover["beat"] = "purpose"
    slides: list[dict] = [cover]
    # Answer first in pyramid mode; in strategic-narrative or classic-pitch, keep narrative change/problem before proof.
    head = None
    if story_mode == "pyramid":
        head = next((s for s in sections if kpi_block([r for r in s.get("rows") or [] if isinstance(r, dict)])
                     and not s.get("charts")), None)
    rest = [s for s in sections if s is not head]
    labels = ev.get("labels") if isinstance(ev.get("labels"), dict) else None
    asks = [str(a) for a in ev.get("asks") or [] if str(a).strip()]
    tail = rest[-1] if len(rest) >= 2 else None
    if not asks and tail is not None and not tail.get("rows") and not tail.get("charts"):
        asks = [s.rstrip("；;。.，, ") for s in _sentences(str(tail.get("body") or ""), 5, CLAUSE_END)]
        asks = [a for a in asks if a]
        if asks:
            rest = rest[:-1]
            notes.append(f"section '{tail.get('title', '')}' is text only: used as the closing items")
    if story_mode == "pyramid" and (head is not None or len(rest) >= 2):      # one finding on a page of its own is filler
        found = [{"title": str(s.get("title") or ""), "text": (_sentences(str(s.get("body") or ""), 1) or [""])[0]}
                 for s in rest[:4]]
        blocks: list[dict] = []
        if head is not None:
            blocks.append(kpi_block([r for r in head["rows"] if isinstance(r, dict)], labels) or {})
            said = _sentences(str(head.get("body") or ""), 2)
            if said:
                blocks.append({"type": "callout", "label": "So what" if lang == "en" else "解读", "text": ("" if lang == "zh" else " ").join(said)})
        if found:
            blocks.insert(1 if head is not None else 0,
                          {"type": "bullets", "style": "numbered", "title": words["findings"], "items": found})
        tiles = [s["kpis"][0] for s in rest[:4] if isinstance(s.get("kpis"), list) and s["kpis"] and isinstance(s["kpis"][0], dict)]
        if head is None and len(tiles) >= 2:   # the headline figure of each section, as one strip
            blocks.insert(0, {"type": "kpis", "items": tiles})
        summary: dict[str, Any] = {"layout": "auto", "kicker": words["summary"],
                                   "title": str(head.get("title") or "") if head is not None else words["findings"],
                                   "blocks": blocks}
        if head is None and not any(b.get("type") == "kpis" for b in blocks):
            # findings with no figures to show: numbered rows, the closing page's look
            summary = {"layout": "closing", "kicker": words["summary"], "title": words["findings"], "items": found}
        if head is not None or any(b.get("type") == "kpis" for b in blocks):
            summary["source"] = str((head or {}).get("source") or ev.get("source") or "")
        hid = str((head or {}).get("result_id") or (head or {}).get("id") or "").strip()
        if hid:
            summary["result_id"] = hid
            for b in blocks:
                if b.get("type") in ("chart", "kpis", "table"):
                    b["result_id"] = hid
        slides.append(summary)
    if len(rest) >= 5 and story_mode != "classic-pitch":
        slides.append({"layout": "agenda", "title": words["agenda"],
                       "items": [str(s.get("title") or "") for s in rest[:8]]})
    total_guess = 2 + len(rest)
    for n, sec in enumerate(rest, 1):
        beat = STORY._infer_beat({"title": str(sec.get("title") or ""), "layout": "auto"},
                                 n, total_guess, "classic-pitch") if story_mode == "classic-pitch" else None
        slides.append(_section_slide(sec, ev, words, notes, n, beat=beat, pitch=bool(pitch_tpl)))
    closing: dict[str, Any] = {"layout": "closing", "title": words["closing"], "subtitle": str(ev.get("audience") or ""),
                               "items": [{"title": a} for a in asks[:5]]}
    if story_mode == "classic-pitch":
        closing["beat"] = "ask"
    slides.append(closing)
    if story_mode == "classic-pitch":
        _merge_trailing_closings(slides)
        total = len(slides)
        for i, s in enumerate(slides):
            if not s.get("beat"):
                s["beat"] = STORY._infer_beat(s, i, total, "classic-pitch")
        PITCH.apply_story(slides, pitch_tpl)
        notes.append("classic-pitch: layouts follow the pitch template beats; no agenda page")
    _add_matched_icons(slides)
    out_spec: dict[str, Any] = {"kind": "deck", "auto_icons": True, "meta": meta, "style": style, "slides": slides}
    if ev.get("story"):
        out_spec["story"] = str(ev["story"]).strip()
    if pitch_tpl:
        out_spec["pitch"] = pitch_tpl
    return out_spec, notes


def _doc(ev: dict, sections: list[dict], meta: dict, words: dict, notes: list[str]) -> dict:
    meta = dict(meta, subtitle=str(ev.get("subtitle") or ""))
    lang = meta["lang"]
    pack = ev.get("pack") or ("report-blue" if lang == "zh" else "memo")
    if pack == "report-blue":
        meta["short_title"] = meta["title"]
        meta["year"] = str(ev.get("date") or "")[:4]
    labels = ev.get("labels") if isinstance(ev.get("labels"), dict) else None
    body: list[dict] = []
    from .docs import typed_number
    for sec in sections:
        head = str(sec.get("title") or "")
        typed = typed_number(head)      # the pack numbers the section; a number the caller typed would print twice
        if typed:
            head = head.replace(typed, "", 1).strip() or head
        body.append({"type": "heading", "level": 1, "text": head})
        if sec.get("body"):
            body.append({"type": "paragraph", "text": str(sec["body"])})
        rows = [r for r in sec.get("rows") or [] if isinstance(r, dict)]
        k = kpi_block(rows, labels)
        if k:
            body.append(k)
        for ch in (sec.get("charts") or [])[:3]:
            b = chart_block(ch, notes, labels) if isinstance(ch, dict) else None
            if b:
                b["caption"] = b.pop("title", "") or str(sec.get("title") or "")
                b["source"] = str(sec.get("source") or ev.get("source") or "")
                body.append(b)
        if rows and not k:
            t = table_block(rows, str(sec.get("title") or ""), words, notes, labels)
            if t:
                t["caption"] = t.pop("title", "")
                t["source"] = str(sec.get("source") or ev.get("source") or "")
                body.append(t)
    asks = [str(a) for a in ev.get("asks") or [] if str(a).strip()]
    if asks:
        body.append({"type": "heading", "level": 1, "text": words["closing"]})
        body.append({"type": "bullets", "items": asks[:8]})
    return {"kind": "doc", "meta": meta, "style": {"pack": pack}, "body": body}


assert set(TYPE_MAP.values()) <= set(C.KINDS)
