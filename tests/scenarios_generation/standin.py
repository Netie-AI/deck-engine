"""Stand-in writer for CI. Follows the prompt it is given; never invents a figure that is not in the notes.

Live runs skip this and call the real model (DECK_STUDIO_SCENARIOS=live).
"""
from __future__ import annotations

import json
import re

P_FALLBACK = "按资料推进"
H_LINE = re.compile(r"^(H\d+)\s+(?:\[[^\]]+\]\s+)?(?:\d{4}-\d{2}-\d{2}\s+)?(.+)$", re.M)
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
    lines = [re.sub(r"^(?:[-*#]+\s*|\d+[.)]\s+)", "", ln).strip() for ln in body.splitlines()]
    skip = re.compile(r'^(JSON|Rules|Language|Must show|Facts found|Not known|The finished|keep the|if a block|icons:)|"pair_names"|"points"|"drivers"|"ask"|at most \d', re.I)
    lines = [ln for ln in lines if len(ln) >= 8 and not ln.startswith("{") and '"blocks"' not in ln and not skip.search(ln)]
    return [(f"F{i}", ln) for i, ln in enumerate(lines[:40], 1)]


def _chars_target(system: str) -> tuple[int, int]:
    m = BUDGET.search(system or "") or DENSE_BUDGET.search(system or "")
    if m:
        return int(m.group(1)), int(m.group(2))
    return 250, 450


def _pad(text: str, n: int, extra: str = "") -> str:
    """Fill a box from the paper's own words. Never invent a figure that is not already there."""
    t = re.sub(r"\s+", "", text or "")
    bits = [t] if t else []
    for bit in re.split(r"[。；;\n]", extra or ""):
        bit = re.sub(r"\s+", "", bit)
        if bit and bit not in bits and bit not in t:
            bits.append(bit)
    if not bits:
        bits = ["按资料推进"]
    i = 0
    while len(t) < n and i < 24:
        nxt = bits[i % len(bits)]
        if nxt and nxt not in t:
            t += nxt
        elif i >= len(bits):
            break
        i += 1
    return _clip_zh(t, n) if len(t) > n else (t or "按资料推进")


def _metric_figs(blob: str) -> list[str]:
    """Figures from the paper. A year, a month or a day is not a metric."""
    t = re.sub(r"(\d)\s+(年|月|日|名|人|件|天|起|小时|台次|万元|次|%)", r"\1\2", (blob or "").replace(",", ""))
    years = set(re.findall(r"((?:19|20)\d{2})年", t))
    dates = set(re.findall(r"(\d{1,2})月", t)) | set(re.findall(r"(\d{1,2})日", t))
    figs = []
    for f in FIG.findall(t):
        raw = f.rstrip("%")
        if raw in years:
            continue
        if raw in dates and not re.search(rf"{re.escape(raw)}(?:%|小时|起|人|件|天|台次|万元|名)", t):
            continue
        if re.search(rf"(?:每月|每周|每天)\s*{re.escape(raw)}\s*次", t) and not f.endswith("%"):
            continue
        figs.append(f)
    if figs:
        return figs
    return [] if re.search(r"\d", t) else ["1"]


def _dest_fig(text: str) -> str:
    """The destination of a from-to figure, else the first real metric on the line."""
    figs = _metric_figs(text)
    m = re.search(r"(?:提到|降到|到|to)\s*(\d+(?:\.\d+)?%?)", re.sub(r"(\d)\s+(年|月|日|名|人|件|天|起|小时|台次|万元|次|%)", r"\1\2", (text or "").replace(",", "")), re.I)
    if m and m.group(1).rstrip("%") in {f.rstrip("%") for f in figs}:
        return m.group(1)
    return figs[0] if figs else ""


def _fig_near(text: str, label: str = "") -> str:
    """The figure that belongs to this label, else the destination or the first metric."""
    t = re.sub(r"(\d)\s+(年|月|日|名|人|件|天|起|小时|台次|万元|次|%)", r"\1\2", (text or "").replace(",", ""))
    lab = re.sub(r"\s+", "", label or "")
    if lab:
        i = t.find(lab[:4] if len(lab) >= 4 else lab)
        if i >= 0:
            window = t[i:i + 36]
            if re.search(r"(?:提到|降到|到)\s*\d", window):
                return _dest_fig(window) or (_metric_figs(window) or [""])[0]
            near = _metric_figs(t[i:i + 24])
            if near:
                return near[0]
    return _dest_fig(text)


def _subject(text: str, n: int) -> str:
    """A short whole phrase: the words before the first figure, else the first clause."""
    t = re.sub(r"^(?:19|20)\d{2}年", "", str(text or "").strip())
    head = re.split(r"\d", t, 1)[0].strip(" ，,。；;：:从")
    if len(re.sub(r"\s+", "", head)) >= 2 and head not in ("提到", "降到", "到", "从"):
        return _clip_zh(head, n)
    span = re.search(r"\d+(?:\.\d+)?%?[\u3400-\u9fff]{0,2}(?:提到|降到|到)\d+(?:\.\d+)?%?", t.replace(",", ""))
    if span:
        said = re.sub(r"\d+(?:\.\d+)?%?", "", t.split("。")[0])
        said = re.sub(r"\s+", "", said).strip(" ，,。；;：:从")
        if len(said) >= 2:
            return _clip_zh(said, n)
        return _clip_zh(span.group(0), n)
    said = re.sub(r"\d+(?:\.\d+)?%?", "", t.split("。")[0].split("，")[0])
    return _clip_zh(said or t.split("。")[0], n)


def _deck_title(prompt: str, facts: list[tuple[str, str]]) -> str:
    """The cover title comes from the request or the paper heading, not a fixed 工作汇报."""
    req = ""
    hit = re.search(r"Request:\s*(.+)", prompt or "")
    if hit:
        req = hit.group(1).split("\n", 1)[0].strip()
    heading = ""
    for _, text in facts:
        line = re.sub(r"^#+\s*", "", text).strip()
        if re.search(r"建议书|提案|计划|方案|pitch|proposal|plan", line, re.I):
            heading = line.split("（")[0].split("(")[0].strip()
            break
    if not heading:
        head = re.search(r"^#\s+(.+)$", prompt or "", re.M)
        if head:
            heading = head.group(1).split("（")[0].split("(")[0].strip()
    if heading and not re.fullmatch(r"工作汇报|汇报", heading):
        return _clip_zh(heading, 30 if re.search(r"[\u3400-\u9fff]", heading) else 72)
    if req and not re.search(r"工作汇报|工作计划", req):
        return _clip_zh(req, 30 if re.search(r"[\u3400-\u9fff]", req) else 72)
    return _clip_zh(heading or req or "工作汇报", 30)


def _clip_zh(text: str, n: int) -> str:
    """Shorten at a phrase or word boundary. Never cut mid-phrase."""
    raw = re.sub(r"^(?:[-*]\s+|\d+[.)、]\s*)", "", str(text or "").strip()).strip()
    if not raw:
        return "按资料推进"
    zh = bool(re.search(r"[\u3400-\u9fff]", raw))
    t = re.sub(r"\s+", "", raw) if zh else re.sub(r"\s+", " ", raw)
    n = max(1, int(n or 1))
    if n >= len(t):
        return t
    if not zh:
        words = t.split()
        if len(words) <= 14:
            return t
        kept = []
        for w in words:
            trial = (" ".join(kept + [w])).strip()
            if len(trial) > n and kept:
                break
            kept.append(w)
        return " ".join(kept) or words[0]
    cut = t[:n]
    for mark in "。；;，,、":
        i = cut.rfind(mark)
        if i >= max(4, n // 3):
            return cut[:i]
    # A from-to span that still fits in n stays whole. Otherwise keep the subject before the first figure.
    span = re.search(r"(?:从)?\d+(?:\.\d+)?%?[\u3400-\u9fff]{0,2}(?:提到|降到|到)\d+(?:\.\d+)?%?", t)
    if span and len(span.group(0)) <= n:
        return span.group(0)
    head = re.split(r"\d", t, 1)[0].strip(" ，,。；;：:从")
    if 2 <= len(head) <= n and head not in ("提到", "降到", "到", "从"):
        return head
    clause = t.split("。")[0].split("，")[0]
    if clause:
        return clause
    return t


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
        if "Read the notes and fill in this JSON" in (prompt or "") or (prompt or "").lstrip().startswith("Read the notes"):
            return self._claim(system or "", prompt or "", images)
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
        title_want = ""
        hit = re.search(r"Page title:\s*(.+)", prompt or "")
        if hit:
            title_want = hit.group(1).split("\n", 1)[0].strip()
        # Keep paper order. Ranking every slot onto the page title made one fact fill the whole page.
        metric = [t for t in texts if _dest_fig(t)]
        if metric:
            texts = metric
            blob = " ".join(texts)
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
            found = _metric_figs(t)
            dest = _dest_fig(t)
            if dest:
                rows.append((t, dest))
        if not rows:
            metric = next((f for f in figs if f and f.rstrip("%") not in years), "1")
            rows = [(texts[0], metric)]

        def num(fig: str):
            fig = str(fig).rstrip("%")
            try:
                return int(fig) if "." not in fig else float(fig)
            except ValueError:
                return 1

        used_rows: set[int] = set()
        used_subj: set[str] = set()

        def take():
            if len(used_rows) >= len(rows):
                used_rows.clear()
            for j in range(len(rows)):
                k = (n[0] + j) % len(rows)
                if k in used_rows:
                    continue
                sub = _subject(rows[k][0], 16)
                if sub in used_subj and len(used_subj) < len({_subject(t, 16) for t, _ in rows}):
                    continue
                used_rows.add(k)
                used_subj.add(sub)
                n[0] = k + 1
                return rows[k]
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
                    out[k] = "" if k != "foot" else _clip_zh(text, max(16, room_of(item.get("foot"), 28)))
                elif isinstance(v, str):
                    out[k] = str(num(fig)) if k == "value" else _clip_zh(text, room_of(v, 18))
                elif isinstance(v, list) and k == "points":
                    clauses = [c for c in re.split(r"[。；;]", text) if c.strip()] or [text]
                    out[k] = [_clip_zh(clauses[i % len(clauses)], room_of(x, 16)) for i, x in enumerate(v)]
                else:
                    out[k] = walk(v, k)
            if "label" in item and "value" in item:
                out["label"] = _subject(text, max(12, room_of(item.get("label"), 16)))
                fig = _fig_near(text, out["label"]) or fig
                out["value"] = str(num(fig)) if isinstance(item.get("value"), str) else num(fig)
            if "title" in item:
                out["title"] = _subject(text, max(16, room_of(item.get("title"), 20)))
            if "value" in item and "label" not in item:
                fig = _fig_near(text, str(out.get("title") or "")) or fig
                out["value"] = str(num(fig)) if isinstance(item.get("value"), str) else num(fig)
            if "text" in item:
                out["text"] = _clip_zh(text, room_of(item.get("text"), 36))
            if "foot" in item:
                span = re.search(r"从\d+(?:\.\d+)?%?(?:提到|降到|到)\d+(?:\.\d+)?%?", text.replace(",", ""))
                out["foot"] = _clip_zh(span.group(0) if span else text, max(16, room_of(item.get("foot"), 28)))
            return out

        def fill_chart(block):
            out = {k: v for k, v in block.items() if k in keep and not isinstance(v, (dict, list))}
            cats_n = max(2, len(block.get("categories") or []) or 4)
            picked = [take() for _ in range(cats_n)]
            out["categories"] = [_subject(t, 10) for t, _ in picked]
            vals = [num(f) for _, f in picked]
            if block.get("series"):
                out["series"] = []
                for s in block["series"]:
                    one = {k: v for k, v in s.items() if k in keep and not isinstance(v, (dict, list))}
                    one["name"] = _subject(picked[0][0], 10)
                    one["values"] = vals
                    out["series"].append(one)
            else:
                out["values"] = vals
            if block.get("title"):
                out["title"] = _clip_zh(title_want or picked[0][0], room_of(block.get("title"), 24))
            return out

        def fill_table(block):
            cols = block.get("columns") or []
            out = {k: v for k, v in block.items() if k in keep and not isinstance(v, (dict, list))}
            out["columns"] = []
            labels = ["事项", "数字", "目标", "说明"]
            for i, c in enumerate(cols):
                if isinstance(c, dict):
                    out["columns"].append({**{k: v for k, v in c.items() if k in keep},
                                           "label": labels[i] if i < len(labels) else f"列{i + 1}"})
            out["rows"] = []
            num_fmt = {"num", "pct", "delta", "bar", "heat", "spark", "sparkline"}
            for _r in block.get("rows") or []:
                text, fig = take()
                cells = []
                figs_here = [f for f in _metric_figs(text) if f != "1" or "1" in text] or [fig]
                dest = _dest_fig(text) or fig
                subj = _subject(text, 16)
                if not subj or subj[0] in "%，,。;；":
                    subj = _clip_zh(text.split("。")[0], 16)
                unused = [f for f in figs_here if f.rstrip("%") != str(dest).rstrip("%")] or list(figs_here)
                for i, c in enumerate(cols):
                    fmt = (c.get("format") if isinstance(c, dict) else "") or ""
                    if i == 0 and fmt not in num_fmt:
                        cells.append(_clip_zh(text.split("。")[0], 16) if text else subj)
                    elif fmt in ("spark", "sparkline"):
                        seq = [num(x) for x in (figs_here + figs)[:4]]
                        cells.append(seq if len(seq) >= 2 else [num(fig), num(dest)])
                    elif i == 1 or fmt in num_fmt:
                        pick = dest if i <= 1 else (unused.pop(0) if unused else dest)
                        cells.append(num(pick))
                    elif i == 2:
                        pick = unused.pop(0) if unused else (figs_here[0] if figs_here else dest)
                        cells.append(num(pick) if re.fullmatch(r"\d+(?:\.\d+)?%?", str(pick)) else pick)
                    elif i == 3:
                        span = re.search(r"从\d+(?:\.\d+)?%?(?:提到|降到|到)\d+(?:\.\d+)?%?", text.replace(",", ""))
                        cells.append(_clip_zh(span.group(0) if span else _subject(text, 12), 12))
                    else:
                        cells.append("")
                out["rows"].append(cells)
            if block.get("title"):
                out["title"] = _clip_zh(title_want or texts[0], 24)
            return out

        def walk(o, key=""):
            if isinstance(o, dict):
                if o.get("type") == "kpis" or o.get("type") == "cards" or o.get("type") == "bullets":
                    skip = {"items", "rows"}
                    out = {k: (v if k in keep and not isinstance(v, (dict, list)) else walk(v, k)) for k, v in o.items() if k not in skip}
                    if o.get("items"):
                        out["items"] = [fill_item(x) if isinstance(x, dict) else _clip_zh(take()[0], 24) for x in (o.get("items") or [])]
                    if o.get("rows"):
                        rows_out = []
                        for row in o.get("rows") or []:
                            if isinstance(row, dict):
                                text, _fig = take()
                                one = {k: v for k, v in row.items() if k in keep and not isinstance(v, (dict, list))}
                                if "label" in row:
                                    one["label"] = _subject(text, 16)
                                if "sub" in row:
                                    one["sub"] = _clip_zh(text.split("。")[0], 12)
                                one["items"] = [fill_item(x) if isinstance(x, dict) else x for x in (row.get("items") or [])]
                                rows_out.append(one)
                            elif isinstance(row, list):
                                rows_out.append([fill_item(x) if isinstance(x, dict) else x for x in row])
                            else:
                                rows_out.append(row)
                        out["rows"] = rows_out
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
                    claim = title_want or next((t for t, _ in rows if 8 <= len(re.sub(r"\s+", "", t)) <= room_of(o, 30)), text)
                    return _clip_zh(claim.split("。")[0], room_of(o, 30))
                if key in ("value", "values"):
                    return str(num(fig))
                return _clip_zh(text, room_of(o, 18))
            return o

        filled = walk(form)
        if isinstance(filled, dict):
            claim = title_want or rows[0][0]
            filled["title"] = _clip_zh(claim.split("。")[0], 30 if re.search(r"[\u3400-\u9fff]", claim) else 72)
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
            return {"title": _deck_title(prompt, []), "subtitle": "虚构示例", "kicker": "汇报",
                    "meta": [{"label": "单位", "value": "示例"}], "pages": pages}
        facts = _facts(prompt)
        ids = [h for h, _ in facts] or ["H1"]
        if "Sample pages:" in (prompt or ""):
            sample = []
            try:
                raw = (prompt or "").split("Sample pages:\n", 1)[1].split("\n\n", 1)[0]
                sample = json.loads(raw)
            except (ValueError, IndexError):
                sample = []
            pages = []
            for i, sp in enumerate(sample or [{"page": 1}]):
                title_src = next((t for h, t in facts if h == ids[i % len(ids)]), "按计划推进")
                pages.append({"like": int(sp.get("page") or i + 1), "new": False,
                              "title": _clip_zh(title_src.split("。")[0], 30),
                              "point": _clip_zh(title_src.split("。")[0], 40),
                              "facts": [ids[i % len(ids)]], "pics": []})
            return {"story": _deck_title(prompt, facts), "pages": pages, "asks": []}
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
                "title": _clip_zh(title_src.split("。")[0], 30) or f"第{i + 1}页按资料推进",
                "point": _clip_zh(title_src.split("。")[0], 40),
                "facts": chunk,
                "shows": [shows_cycle[i % len(shows_cycle)]],
                "pics": [pics[i]] if i < len(pics) else [],
            })
        return {"title": _deck_title(prompt, facts), "subtitle": "虚构示例", "meta": [{"label": "单位", "value": "示例"}],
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
        n_kpi = min(3, max(2, len(figs) or 2))
        kpis = {"type": "kpis", "src": src, "items": [
            {"label": _subject(texts[i % len(texts)], 12),
             "value": _dest_fig(texts[i % len(texts)]) or (figs[i % len(figs)] if figs else ""),
             "unit": ""}
            for i in range(n_kpi)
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
                    "rows": [{"a": _clip_zh(texts[i % len(texts)], 18),
                              "b": (figs[i % len(figs)] if figs else _dest_fig(texts[i % len(texts)]) or "")}
                             for i in range(min(4, len(texts)))]}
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
            title = f"{_clip_zh(title, 20)}=={figs[0]}=="
        return {"title": title, "subtitle": "虚构示例", "message": _pad(texts[0], 24, "".join(texts)),
                "takeaway": _pad(texts[-1], 24, "".join(texts)), "notes": "", "blocks": blocks}

    def _slots(self, system, prompt, images):
        facts = _facts(prompt)
        texts = [t for _, t in facts] or ["按资料推进"]
        ids = [h for h, _ in facts] or ["H1"]
        slots = {}
        block = (prompt or "").split("Slots:\n", 1)[-1].split("\n\nFacts:", 1)[0]
        n = [0]

        used_slots: set[int] = set()

        def take():
            if len(used_slots) >= len(texts):
                used_slots.clear()
            for j in range(len(texts)):
                k = (n[0] + j) % len(texts)
                if k not in used_slots:
                    used_slots.add(k)
                    n[0] = k + 1
                    return ids[k % len(ids)], texts[k]
            i = n[0] % len(texts)
            n[0] += 1
            return ids[i % len(ids)], texts[i]

        for line in block.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                slot = json.loads(line)
            except ValueError:
                continue
            sid, kind = slot.get("id"), slot.get("kind")
            if not sid:
                continue
            hid, text = take()
            cap = int(slot.get("max_chars") or 36)
            if kind == "text":
                said = _clip_zh(text.split("。")[0], max(8, min(cap, 36)))
                slots[sid] = [{"text": said, "src": [hid]}]
            elif kind == "table":
                rows = []
                for j in range(3):
                    h2, t2 = take()
                    fig = _dest_fig(t2) or (_metric_figs(t2) or [""])[0]
                    rows.append({"c": [_subject(t2, 10), str(fig)], "src": [h2], "like": 1})
                slots[sid] = rows
            elif kind in ("chart", "photo", "wall", "diagram"):
                slots[sid] = {"draw": {"type": "cards", "items": [
                    {"title": _subject(text, 10), "text": _clip_zh(text.split("。")[0], 24)}
                ]}, "src": [hid]}
            else:
                slots[sid] = [{"text": _clip_zh(text, 24), "src": [hid]}]
        return {"slots": slots, "add": [], "notes": ""}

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
        body = (prompt or "").split("\nNOTES\n", 1)[-1] if "\nNOTES\n" in (prompt or "") else (prompt or "")
        facts = _facts(body)
        text = facts[0][1] if facts else _clip_zh(prompt or "汇报", 40)
        figs = _metric_figs(" ".join(t for _, t in facts) or text)
        points, pairs, drivers = [], [], []
        for i, (_h, line) in enumerate(facts[:8]):
            found = _metric_figs(line)
            if not found or (found == ["1"] and "1" not in line.replace(",", "")):
                continue
            points.append({"title": _subject(line, 10),
                           "value": _dest_fig(line), "text": _clip_zh(line, 28)})
            span = re.search(r"(\d+(?:\.\d+)?%?)\s*[\u3400-\u9fff]{0,2}(?:提到|降到|到|to)\s*(\d+(?:\.\d+)?%?)", line.replace(",", ""), re.I)
            if span:
                try:
                    pairs.append({"name": _subject(line, 10), "a": float(span.group(1).rstrip("%")), "b": float(span.group(2).rstrip("%")), "unit": ""})
                except ValueError:
                    pass
            drivers.append({"title": _subject(line, 10), "value": _dest_fig(line)[:5], "text": _clip_zh(line, 28)})
        return {"claim": _clip_zh(text.split("。")[0], 26), "human": _clip_zh(text.split("。")[0], 18), "verse": _clip_zh(text.split("。")[0], 12),
                "kicker": "汇报", "name": "示例", "who": "示例团队",
                "points": points[:4], "pairs": pairs[:4], "drivers": drivers[:3] or [
                    {"title": "目标", "text": "按计划推进"}, {"title": "做法", "text": "按节点完成"},
                    {"title": "下一步", "text": "请确认安排"}],
                "ask": "请确认安排", "source": "虚构示例"}

    def _layout(self, system, prompt, images):
        return {"layout": "split", "title": "试验页", "blocks": [{"type": "text", "text": "ok"}],
                "text": {"t0": "试验页"}, "tables": {}, "charts": {}, "pics": {}}

    def _text(self, system, prompt, images):
        facts = _facts(prompt)
        texts = [t for _, t in facts] or [P_FALLBACK]
        n = [0]

        used_text: set[int] = set()

        def take():
            if len(used_text) >= len(texts):
                used_text.clear()
            for j in range(len(texts)):
                k = (n[0] + j) % len(texts)
                if k not in used_text:
                    used_text.add(k)
                    n[0] = k + 1
                    return texts[k]
            t = texts[n[0] % len(texts)]
            n[0] += 1
            return t

        text = {}
        current = ""
        for m in re.finditer(r"^(t\d+)\s+(TITLE|text)\b.*?max\s+(\d+)", prompt or "", re.M):
            room = max(4, int(m.group(3)))
            role = m.group(2)
            if role == "TITLE" or room <= 10 or not current:
                current = take()
            line = current
            dest = _dest_fig(line)
            if role != "TITLE" and room <= 6 and dest:
                text[m.group(1)] = str(dest).rstrip("%")
            elif role != "TITLE" and room <= 12:
                text[m.group(1)] = _subject(line, room)
            else:
                text[m.group(1)] = _clip_zh(line.split("。")[0], room)
        if not text:
            ids = re.findall(r"^(t\d+)\b", prompt or "", re.M)
            text = {i: _clip_zh(take(), 12) for i in ids} or {"t0": _clip_zh(texts[0], 12)}
        tables = {}
        for m in re.finditer(r"^(t\d+)\s+TABLE\b.*?(\d+)\s+rows", prompt or "", re.M):
            rows_n = max(1, int(m.group(2)))
            was = re.search(rf"{m.group(1)} TABLE.*?was (\[[\s\S]*?\])", prompt or "")
            cols = 2
            if was:
                try:
                    sample = json.loads(was.group(1).replace("'", '"'))
                    if sample and isinstance(sample[0], list):
                        cols = max(1, len(sample[0]))
                except ValueError:
                    pass
            rows = []
            for _ in range(rows_n):
                line = take()
                row = [_subject(line, 12)]
                figs = _metric_figs(line)
                while len(row) < cols:
                    idx = len(row) - 1
                    row.append(str(figs[idx]).rstrip("%") if idx < len(figs) else (str(figs[-1]).rstrip("%") if figs else _clip_zh(line, 8)))
                rows.append(row[:cols])
            tables[m.group(1)] = rows
        charts = {}
        for m in re.finditer(r"^(t\d+)\s+CHART\b.*?(\d+)\s+categories", prompt or "", re.M):
            cats_n = max(2, int(m.group(2)))
            picked = [take() for _ in range(cats_n)]
            charts[m.group(1)] = {"categories": [_subject(t, 8) for t in picked],
                                  "series": [{"name": _subject(picked[0], 8),
                                              "values": [float(_dest_fig(t).rstrip("%")) for t in picked]}]}
        return {"text": text, "tables": tables, "charts": charts, "pics": {}}

    def _slide(self, system, prompt, images):
        facts = _facts(prompt)
        texts = [t for _, t in facts] or ["按资料推进"]
        native = None
        mark = "examples only):"
        mats = []
        if "Materials" in (prompt or ""):
            block = (prompt or "").split("Materials", 1)[1]
            block = block.split("The finished slide", 1)[0]
            lines = block.splitlines()
            if lines and ("must come from" in lines[0] or lines[0].strip().endswith(":")):
                lines = lines[1:]
            mats = [re.sub(r"^[-*;:\s]+", "", ln).strip() for ln in lines]
            mats = [ln for ln in mats if len(ln) >= 6 and "must come from" not in ln and not ln.lower().startswith("not known")
                    and not ln.startswith("{") and '"blocks"' not in ln and '"type"' not in ln]
            # Drop padded page-body scraps when the same fact is already a full paper line.
            kept = []
            compact = [re.sub(r"\s+", "", ln) for ln in mats]
            for ln, c in zip(mats, compact):
                if len(c) < 12:
                    continue
                if any(c != other and c in other for other in compact):
                    continue
                if c in {re.sub(r"\s+", "", x) for x in kept}:
                    continue
                kept.append(ln)
            mats = kept or mats
        if mats:
            texts = mats
        if mark in (prompt or ""):
            raw = (prompt or "").split(mark, 1)[1].strip()
            raw = raw.split("\n\nRules", 1)[0].strip()
            try:
                native = json.loads(raw)
            except ValueError:
                native = None
        title_line = ""
        hit = re.search(r"This slide \([^)]*\):\s*(.+)", prompt or "")
        if hit:
            title_line = hit.group(1).split("\n", 1)[0].strip()
        if isinstance(native, dict) and (native.get("blocks") or native.get("boxes") or native.get("title")):
            filled = self._fill_form(system, f"Page title: {title_line or texts[0]}\n\nForm:\n{json.dumps(native, ensure_ascii=False)}\n\nFacts:\n" + "\n".join(texts))
            if isinstance(filled, dict):
                filled["layout"] = native.get("layout") or filled.get("layout") or "auto"
                blob = json.dumps(filled, ensure_ascii=False)
                if len(re.findall(r"[\u3400-\u9fff]", blob)) < 180:
                    extra = [t for t in texts if t and t not in blob][:3]
                    if extra:
                        filled.setdefault("blocks", []).append({
                            "type": "cards",
                            "items": [{"title": _subject(t, 12), "text": _clip_zh(t.split("。")[0], 36)} for t in extra],
                        })
                return {"slide": filled}
        figs = _metric_figs(" ".join(texts))
        return {"slide": {"layout": "auto", "title": _clip_zh(texts[0].split("。")[0], 24),
                          "blocks": [{"type": "kpis", "items": [{"label": _subject(texts[0], 8), "value": figs[0]}]},
                                     {"type": "cards", "items": [{"title": _subject(texts[0], 10), "text": _pad(texts[0], 40)}]}]}}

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
