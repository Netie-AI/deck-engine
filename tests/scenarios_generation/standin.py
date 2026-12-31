"""Stand-in writer for CI. Follows the prompt it is given; never invents a figure that is not in the notes.

Live runs skip this and call the real model (DECK_STUDIO_SCENARIOS=live).
"""
from __future__ import annotations

import json
import re

P_FALLBACK = "按资料推进"
H_LINE = re.compile(r"^(H\d+)\s+(?:\[[^\]]+\]\s+)?(?:\S+\s+)?(.+)$", re.M)
L_LINE = re.compile(r"^(L\d+)\s+(.+)$", re.M)
FIG = re.compile(r"\d+(?:\.\d+)?%?")
BUDGET = re.compile(r"Together\s+(\d+)\s+to\s+(\d+)\s+Chinese characters")
DENSE_BUDGET = re.compile(r"(\d+)\s+to\s+(\d+)\s+characters of visible text")


def live() -> bool:
    import os
    return os.environ.get("DECK_STUDIO_SCENARIOS", "").strip().lower() == "live"


def _facts(prompt: str) -> list[tuple[str, str]]:
    got = [(m.group(1), m.group(2).strip()) for m in H_LINE.finditer(prompt or "")]
    if got:
        return got
    got = [(m.group(1), m.group(2).strip()) for m in L_LINE.finditer(prompt or "")]
    if got:
        return got
    body = (prompt or "").split("Facts:", 1)[-1] if "Facts:" in (prompt or "") else (prompt or "")
    lines = [re.sub(r"^[-*#\d.\s]+", "", ln).strip() for ln in body.splitlines()]
    lines = [ln for ln in lines if len(ln) >= 8 and not ln.startswith("{")]
    return [(f"F{i}", ln) for i, ln in enumerate(lines[:40], 1)]


def _chars_target(system: str) -> tuple[int, int]:
    m = BUDGET.search(system or "") or DENSE_BUDGET.search(system or "")
    if m:
        return int(m.group(1)), int(m.group(2))
    return 250, 450


def _pad(text: str, n: int, extra: str = "") -> str:
    """Fill a box from the paper's own words. Never invent a figure that is not already there."""
    t = re.sub(r"\s+", "", text or "")
    pool = t + re.sub(r"\s+", "", extra or "")
    if not pool:
        pool = "按资料推进"
    while len(t) < n:
        t += pool
    return _clip_zh(t, n)


def _metric_figs(blob: str) -> list[str]:
    """Figures from the paper. A year written as 2027年 is not a metric."""
    years = set(re.findall(r"((?:19|20)\d{2})年", blob or ""))
    figs = [f for f in FIG.findall(blob or "") if f.rstrip("%") not in years]
    return figs or ["1"]


def _clip_zh(text: str, n: int) -> str:
    t = re.sub(r"\s+", "", text or "")
    if not t:
        return "按资料推进"
    if n >= len(t):
        return t
    cut = t[:n]
    for mark in "。；;，,":
        i = cut.rfind(mark)
        if i >= max(4, n // 3):
            return cut[:i]
    if t[n - 1].isdigit() and n < len(t) and (t[n].isdigit() or t[n] in ".%"):
        i = n
        while i > 0 and (t[i - 1].isdigit() or t[i - 1] in ".%"):
            i -= 1
        return t[:i] if i >= 2 else t[:n]
    return cut


class Writer:
    """Answers every need the front-page makers use."""

    def __init__(self):
        self.asked: list[tuple[str, str]] = []

    def __call__(self, system, prompt, n=8000, need=None, images=None, **_k):
        if need is None and isinstance(n, str):
            need, n = n, 8000
        need = need or ""
        self.asked.append((need, (prompt or "")[:200]))
        # Form fills are tagged need=layout by front._need. Dispatch on the prompt first,
        # or the dummy _layout page is returned and every form stays empty.
        if "Form:" in (prompt or ""):
            return self._fill_form(system or "", prompt or "")
        if "Boxes:" in (prompt or "") or ('"text"' in (system or "") and '"tables"' in (system or "")):
            return self._text(system or "", prompt or "", images)
        fn = getattr(self, f"_{need}", None)
        if fn:
            return fn(system or "", prompt or "", images)
        if need:
            return {need: [] if need.endswith("s") else ""}
        return {}

    def _fill_form(self, system, prompt):
        m = re.search(r"Form:\n(\{.*\})\n\nFacts:", prompt or "", re.S)
        facts = _facts(prompt)
        texts = [t for _, t in facts] or [P_FALLBACK]
        blob = " ".join(texts)
        figs = _metric_figs(blob)
        if not m:
            start = (prompt or "").find("Form:\n")
            raw = (prompt or "")[start + 6:] if start >= 0 else ""
            raw = raw.split("\n\nFacts:", 1)[0]
            try:
                form = json.loads(raw)
            except ValueError:
                return {"title": _clip_zh(texts[0], 24), "blocks": []}
        else:
            try:
                form = json.loads(m.group(1))
            except ValueError:
                return {"title": _clip_zh(texts[0], 24), "blocks": []}
        n = [0]
        keep = {
            "layout", "type", "chart", "diagram", "style", "format", "col", "col_weight", "cols",
            "weight", "card", "tone", "good", "value_labels", "all_accent", "connect", "at", "ring",
            "align", "better", "widths", "width", "rank", "variant", "numbered", "legend", "labels",
            "stacked", "dashed", "panel", "tint", "across", "span", "height", "down_color", "up_color",
            "total_color", "links", "key",
        }
        years = set(re.findall(r"((?:19|20)\d{2})年", blob))
        rows = []
        for t in texts:
            found = [f for f in FIG.findall(t) if f.rstrip("%") not in years]
            if found:
                rows.append((t, found[0]))
        if not rows:
            metric = next((f for f in figs if f.rstrip("%") not in years), figs[0])
            rows = [(texts[0], metric)]

        def num(fig: str):
            fig = str(fig).rstrip("%")
            try:
                return int(fig) if "." not in fig else float(fig)
            except ValueError:
                return 1

        def take():
            row = rows[n[0] % len(rows)]
            n[0] += 1
            return row

        def room_of(s, default=14):
            hit = re.match(r"<=(\d+)", str(s or ""))
            return max(4, int(hit.group(1))) if hit else default

        def fill_item(item):
            if not isinstance(item, dict):
                return item
            text, fig = take()
            out = {}
            for k, v in item.items():
                if k in keep and not isinstance(v, (dict, list)):
                    out[k] = v
                elif k == "icon" or v == "icon name":
                    out[k] = "target"
                elif k in ("value",) or (isinstance(v, (int, float)) and not isinstance(v, bool)):
                    out[k] = num(fig) if not isinstance(v, str) else str(num(fig))
                elif k in ("unit", "delta", "foot"):
                    out[k] = "" if k != "foot" else _clip_zh(text, 16)
                elif isinstance(v, str):
                    out[k] = str(num(fig)) if k == "value" else _clip_zh(text, room_of(v, 18))
                elif isinstance(v, list) and k == "points":
                    out[k] = [_clip_zh(text, room_of(x, 16)) for x in v]
                else:
                    out[k] = walk(v, k)
            if "label" in item and "value" in item:
                label = re.sub(r"\d+(?:\.\d+)?%?", "", text)
                out["label"] = _clip_zh(label or text, room_of(item.get("label"), 8))
                out["value"] = str(num(fig)) if isinstance(item.get("value"), str) else num(fig)
            if "title" in item:
                out["title"] = _clip_zh(text, room_of(item.get("title"), 12))
            if "text" in item:
                out["text"] = _clip_zh(text, room_of(item.get("text"), 36))
            return out

        def fill_chart(block):
            out = {k: v for k, v in block.items() if k in keep and not isinstance(v, (dict, list))}
            cats_n = max(2, len(block.get("categories") or []) or 4)
            picked = [take() for _ in range(cats_n)]
            out["categories"] = [_clip_zh(t, 8) for t, _ in picked]
            vals = [num(f) for _, f in picked]
            if block.get("series"):
                out["series"] = []
                for s in block["series"]:
                    one = {k: v for k, v in s.items() if k in keep and not isinstance(v, (dict, list))}
                    one["name"] = _clip_zh(picked[0][0], 8)
                    one["values"] = vals
                    out["series"].append(one)
            else:
                out["values"] = vals
            if block.get("title"):
                out["title"] = _clip_zh(picked[0][0], room_of(block.get("title"), 16))
            return out

        def fill_table(block):
            cols = block.get("columns") or []
            out = {k: v for k, v in block.items() if k in keep and not isinstance(v, (dict, list))}
            out["columns"] = []
            for c in cols:
                if isinstance(c, dict):
                    text, _ = take()
                    out["columns"].append({**{k: v for k, v in c.items() if k in keep}, "label": _clip_zh(text, room_of(c.get("label"), 8))})
            out["rows"] = []
            num_fmt = {"num", "pct", "delta", "bar", "heat", "spark", "sparkline"}
            for _r in block.get("rows") or []:
                text, fig = take()
                cells = []
                figs_here = [f for f in _metric_figs(text) if f != "1" or "1" in text] or [fig]
                for i, c in enumerate(cols):
                    fmt = (c.get("format") if isinstance(c, dict) else "") or ""
                    one = figs_here[i % len(figs_here)] if i else fig
                    if i == 0 and fmt not in num_fmt:
                        cells.append(_clip_zh(text, 18))
                    elif fmt in ("spark", "sparkline"):
                        seq = [num(x) for x in (figs_here + figs)[:4]]
                        cells.append(seq if len(seq) >= 2 else [num(fig), num(fig)])
                    elif fmt in num_fmt or i > 0:
                        cells.append(num(one) if fmt in num_fmt or fmt == "" else _clip_zh(text, 18))
                    else:
                        cells.append(_clip_zh(text, 18))
                out["rows"].append(cells)
            if block.get("title"):
                out["title"] = _clip_zh(texts[0], 16)
            return out

        def walk(o, key=""):
            if isinstance(o, dict):
                if o.get("type") == "kpis" or o.get("type") == "cards" or o.get("type") == "bullets":
                    out = {k: (v if k in keep and not isinstance(v, (dict, list)) else walk(v, k)) for k, v in o.items() if k != "items"}
                    out["items"] = [fill_item(x) if isinstance(x, dict) else _clip_zh(take()[0], 24) for x in (o.get("items") or [])]
                    return out
                if o.get("type") == "chart":
                    return fill_chart(o)
                if o.get("type") == "table":
                    return fill_table(o)
                return {k: (v if k in keep and not isinstance(v, (dict, list)) else walk(v, k)) for k, v in o.items()}
            if isinstance(o, list):
                return [walk(x, key) for x in o]
            if isinstance(o, bool) or o is None:
                return o
            if isinstance(o, (int, float)):
                return num(take()[1])
            if isinstance(o, str):
                if key in keep:
                    return o
                if key == "icon" or o == "icon name":
                    return "target"
                text, fig = take()
                if key == "title":
                    claim = next((t for t, _ in rows if 8 <= len(re.sub(r"\s+", "", t)) <= room_of(o, 30)), text)
                    return _clip_zh(claim, room_of(o, 30))
                if key in ("value", "values"):
                    return str(num(fig))
                return _clip_zh(text, room_of(o, 18))
            return o

        filled = walk(form)
        if isinstance(filled, dict) and not filled.get("title"):
            filled["title"] = _clip_zh(rows[0][0], 24)
        return filled

    def _make(self, system, prompt, images):
        msg = prompt.split("Message:\n", 1)[-1].split("\n\nFiles:", 1)[0]
        make = "poster" if re.search(r"海报|poster", msg) else "deck"
        qs = []
        if re.search(r"帮我做个汇报", msg) and "Files:\nnone" in prompt.replace(" ", ""):
            qs = [{"q": "这份汇报给谁看？", "options": ["主管", "客户", "同事"]}]
        return {"make": make, "title": _clip_zh(msg, 16) or "汇报", "about": msg[:80],
                "request": msg[:200], "kind": "", "way": "new", "sample": "", "project": "",
                "why": "", "lang": "zh", "questions": qs}

    def _items(self, system, prompt, images):
        if "facts a presentation" in (system or "") or L_LINE.search(prompt or ""):
            items = []
            for m in L_LINE.finditer(prompt or ""):
                text = m.group(2).strip()
                if len(text) < 4:
                    continue
                kind = "plan" if re.search(r"目标|下一步|负责", text) else "result" if FIG.search(text) else "info"
                items.append({"type": kind, "text": text[:240], "when": "", "src": [m.group(1)]})
            return {"items": items[:40]}
        return {"items": []}

    def _pages(self, system, prompt, images):
        secs = re.findall(r"^(S\d+)\s+", prompt or "", re.M)
        if secs and "dense management deck" in (system or ""):
            pages = []
            for i, s in enumerate(secs):
                pages.append({"chapter": ["结论", "目标", "做法", "风险", "下一步"][i % 5],
                              "title": f"{s}按资料推进", "secs": [s], "lines": [], "exhibits": [], "form": "evidence"})
            return {"title": "工作汇报", "subtitle": "虚构示例", "kicker": "汇报",
                    "meta": [{"label": "单位", "value": "示例"}], "pages": pages}
        facts = _facts(prompt)
        ids = [h for h, _ in facts] or ["H1"]
        shows_cycle = ["figures", "process", "target", "cause", "roles", "schedule", "points", "compare"]
        pages = []
        chunks = [ids[i:i + 2] or ids[:1] for i in range(0, min(len(ids), 16), 2)]
        while len(chunks) < 6:
            chunks.append(ids[len(chunks) % len(ids):][:2] or ids[:1])
        pics = re.findall(r"\bP\d+\b", prompt or "")
        for i, chunk in enumerate(chunks[:8]):
            title_src = next((t for h, t in facts if h == chunk[0]), "按计划推进")
            pages.append({
                "chapter": ["结论", "目标", "做法", "风险", "下一步"][i % 5],
                "title": _clip_zh(title_src, 28) or f"第{i + 1}页按资料推进",
                "point": _clip_zh(title_src, 40),
                "facts": chunk,
                "shows": [shows_cycle[i % len(shows_cycle)]],
                "pics": [pics[i]] if i < len(pics) else [],
            })
        return {"title": "工作汇报", "subtitle": "虚构示例", "meta": [{"label": "单位", "value": "示例"}],
                "pages": pages, "asks": []}

    def _blocks(self, system, prompt, images):
        facts = _facts(prompt)
        src = [h for h, _ in facts][:6] or ["H1"]
        texts = [t for _, t in facts] or ["按资料推进"]
        lo, hi = _chars_target(system)
        want = (lo + hi) // 2
        shows = ""
        m = re.search(r"Shows:\s*(\S+)", prompt or "")
        if m:
            shows = m.group(1).strip(",")
        title = _clip_zh(texts[0], 28)
        figs = _metric_figs(" ".join(texts))[:4]
        kpis = {"type": "kpis", "src": src, "items": [
            {"label": _clip_zh(texts[i % len(texts)], 8), "value": figs[i % len(figs)], "unit": ""}
            for i in range(min(3, max(2, len(figs))))
        ]}
        body_n = max(40, want // 3)
        if shows in ("process", "schedule"):
            main = {"type": "diagram", "diagram": "process", "title": "步骤", "src": src, "steps": [
                {"label": _clip_zh(texts[i % len(texts)], 8), "items": [_pad(texts[i % len(texts)], 18)]}
                for i in range(3)
            ]}
        elif shows in ("cause",):
            main = {"type": "cards", "title": "原因", "src": src, "items": [
                {"title": _clip_zh(texts[i % len(texts)], 8), "text": _pad(texts[i % len(texts)], body_n // 3, "".join(texts)),
                 "points": [_pad(texts[i % len(texts)], 16, "".join(texts))]}
                for i in range(3)
            ]}
        elif shows in ("compare", "target"):
            main = {"type": "table", "title": "对照", "src": src,
                    "columns": [{"key": "a", "label": "事项"}, {"key": "b", "label": "数字"}],
                    "rows": [{"a": _clip_zh(texts[i % len(texts)], 18), "b": figs[i % len(figs)]} for i in range(min(4, len(texts)))]}
        else:
            main = {"type": "cards", "title": "要点", "src": src, "items": [
                {"title": _clip_zh(texts[i % len(texts)], 8), "text": _pad(texts[i % len(texts)], body_n // 3, "".join(texts))}
                for i in range(3)
            ]}
        joined = "".join(texts)
        notes = {"type": "bullets", "title": "说明", "src": src,
                 "items": [_pad(t, max(20, (want - 80) // max(3, len(texts[:3]))), joined) for t in texts[:3]]}
        pics = re.findall(r"\bP\d+\b", prompt or "")
        blocks = [kpis, main, notes]
        if pics and "none" not in (prompt.split("Pictures:")[-1][:20] if "Pictures:" in prompt else "none"):
            blocks.append({"type": "image", "pic": pics[0], "caption": "资料图片", "src": src[:1]})
        # Follow the prompt's own mark instruction when it asks for ==figure==.
        if "==" in (system or "") and figs:
            title = f"{title[:20]}=={figs[0]}=="
        return {"title": title, "subtitle": "虚构示例", "message": _pad(texts[0], 24, "".join(texts)),
                "takeaway": _pad(texts[-1], 24, "".join(texts)), "notes": "", "blocks": blocks}

    def _metrics(self, system, prompt, images):
        facts = _facts(prompt)
        out = []
        for i, (lid, text) in enumerate(facts[:8], 1):
            figs = _metric_figs(text)
            if figs == ["1"] and "1" not in text:
                continue
            out.append({"id": f"M{i}", "name": _clip_zh(text, 8), "value": figs[0], "unit": "",
                        "baseline": figs[1] if len(figs) > 1 else "", "target": figs[-1], "at": lid, "better": "up"})
        return {"metrics": out}

    def _title(self, system, prompt, images):
        facts = _facts(prompt)
        texts = [t for _, t in facts] or ["按资料推进"]
        figs = _metric_figs(" ".join(texts))
        lines = re.findall(r"\bL\d+\b", prompt or "") or ["L1"]
        head = _clip_zh(texts[0], 28)
        in_head = FIG.findall(head)
        mark = ""
        if "==" in (system or "") and in_head:
            head = head.replace(in_head[0], f"=={in_head[0]}==", 1)
        cards = []
        for i, t in enumerate(texts[:4]):
            cards.append({"line": lines[i % len(lines)], "title": _clip_zh(t, 16), "m": "",
                          "value": (_metric_figs(t) if _metric_figs(t) != ["1"] or "1" in t else figs)[0], "label": "指标",
                          "text": _pad(t, 72, "".join(texts)), "points": [_pad(t, 28, "".join(texts)), _pad(t, 28, "".join(texts)), _pad(t, 28, "".join(texts))],
                          "foot": "", "icon": "target", "tone": ""})
        return {"title": head, "subtitle": "虚构示例",
                "message": _clip_zh(texts[0], 36), "source": "虚构示例",
                "kpis": [{"m": f"M{i}", "label": _clip_zh(texts[i % len(texts)], 8), "foot": "本期", "icon": "gauge"}
                         for i in range(1, 5)],
                "exhibits": [], "cards": cards,
                "notes": [{"title": "说明", "text": _pad(texts[0], 48, "".join(texts)), "icon": "info"}] * 3,
                "steps": [], "rows": [], "takeaway": _pad(texts[-1], 48, "".join(texts)), "lead": ""}

    def _claim(self, system, prompt, images):
        facts = _facts(prompt)
        text = facts[0][1] if facts else (prompt or "汇报")[:40]
        return {"claim": _clip_zh(text, 24), "human": _clip_zh(text, 16), "verse": "按资料推进",
                "kicker": "汇报", "name": "示例", "who": "示例团队",
                "drivers": [{"title": "目标", "text": "按计划推进"}, {"title": "做法", "text": "按节点完成"},
                            {"title": "下一步", "text": "请确认安排"}]}

    def _layout(self, system, prompt, images):
        return {"layout": "split", "title": "试验页", "blocks": [{"type": "text", "text": "ok"}],
                "text": {"t0": "试验页"}, "tables": {}, "charts": {}, "pics": {}}

    def _text(self, system, prompt, images):
        ids = re.findall(r"^(t\d+)\b", prompt or "", re.M)
        facts = _facts(prompt)
        word = _clip_zh(facts[0][1] if facts else "按资料推进", 12)
        return {"text": {i: word for i in ids} or {"t0": word}, "tables": {}, "charts": {}, "pics": {}}

    def _slide(self, system, prompt, images):
        facts = _facts(prompt)
        texts = [t for _, t in facts] or ["按资料推进"]
        figs = _metric_figs(" ".join(texts))
        return {"slide": {"layout": "auto", "title": _clip_zh(texts[0], 24),
                          "blocks": [{"type": "kpis", "items": [{"label": "指标", "value": figs[0]}]},
                                     {"type": "cards", "items": [{"title": "要点", "text": _pad(texts[0], 40)}]}]}}

    def _picks(self, system, prompt, images):
        ids = re.findall(r"\b[\w./-]+/\d+\b", prompt or "")[:3]
        return {"picks": {"1": ids or ["engine/house/01"]}}

    def _answer(self, system, prompt, images):
        return {"answer": "按资料说明。", "src": ["H1"]}

    def _do(self, system, prompt, images):
        return {"do": "pages", "pages": [2], "say": "改第 2 页"}

    def _questions(self, system, prompt, images):
        return {"questions": [{"q": "给谁看？", "options": ["主管", "客户"]}]}


def see_picture(prompt: str, images: list, **_k) -> tuple[str, dict]:
    """Stand-in vision: name the picture from its pixels, never from a real file."""
    about = "一张资料图片"
    raw = b""
    for item in images or []:
        if isinstance(item, (bytes, bytearray)):
            raw = bytes(item)
            break
        if isinstance(item, str) and "base64," in item:
            import base64
            raw = base64.b64decode(item.split("base64,", 1)[1])
            break
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        try:
            from io import BytesIO
            from PIL import Image
            im = Image.open(BytesIO(raw)).convert("RGB")
            px = list(im.resize((32, 18)).getdata())
            r = sum(p[0] for p in px) / len(px)
            g = sum(p[1] for p in px) / len(px)
            b = sum(p[2] for p in px) / len(px)
            if b > r + 20 and b > g:
                about = "码头岸桥起重机停在水面旁"
            elif r > 200 and g > 190 and b > 170:
                about = "停机小时按原因分布的柱状图"
            elif r > 180 and g > 160 and b < 180:
                about = "社区图书馆的书架和阅读桌"
            else:
                about = "资料中的图片"
        except Exception:
            about = "资料中的图片"
    low = (prompt or "").lower()
    if about == "一张资料图片":
        if "crane" in low or "岸桥" in (prompt or "") or "港机" in (prompt or ""):
            about = "码头岸桥起重机停在水面旁"
        elif "library" in low or "图书" in (prompt or "") or "书架" in (prompt or ""):
            about = "社区图书馆的书架和阅读桌"
        elif "chart" in low or "图表" in (prompt or "") or "停机" in (prompt or ""):
            about = "停机小时按原因分布的柱状图"
    return json.dumps({"about": about}, ensure_ascii=False), {"model": "stand-in"}
