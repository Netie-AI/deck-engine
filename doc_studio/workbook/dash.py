"""The same spec as one HTML file: every page of the workbook, sortable and searchable, charts as SVG with hover.
Works offline, loads nothing, stores nothing."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .book import SERIES, WORD, shown
from .resolve import Book

PAGE = Path(__file__).resolve().parent / "static" / "dash.html"


def data(k: Book) -> dict:
    """Everything the page shows, already formatted by the same rule as the workbook."""
    def table(t, b):
        cols = [{"k": c["key"], "t": shown(c["title"], c.get("title_fmt")), "f": c["fmt"], "b": c.get("band") or "", "g": c.get("flags") or [], "bar": bool(c.get("bar")), "in": bool(c.get("input")), "s": bool(c.get("strong")), "w": c.get("width")} for c in t.cols]
        for c in cols:
            c["g"] = [{**g, "v": k.params.get(g["v"][2:])} if isinstance(g.get("v"), str) and g["v"].startswith("p:") else g for g in c["g"]]
        rows = [[t.value(i, key) for key in t.order] for i in range(len(t.rows))]
        blank = [i for i, r in enumerate(rows) if not any(v not in (None, "", 0) for v in r)]
        rows = [r for i, r in enumerate(rows) if i not in set(blank)]
        return {"type": "table", "id": t.id, "title": b.get("title") or "", "note": b.get("note") or "", "cols": cols, "rows": rows,
                "total": [t.value("T", key) if t.by_key[key].get("total") else None for key in t.order] if t.has_total else None,
                "soft": [f"{i}:{t.order.index(c)}" for (i, c), v in t.kinds.items() if v in ("forecast", "预测", "计划")] if not blank else [],
                "scale": [t.order.index(h) for h in getattr(t, "heads", [])] if b.get("scale") else []}
    out = []
    for s in k.sheets:
        if s.get("state") == "hidden":
            continue
        blocks = []
        for b in s["blocks"]:
            if b.get("table") is not None:
                blocks.append(table(b["table"], b))
            elif b["type"] == "chart":
                blocks.append({x: b.get(x) for x in ("type", "of", "kind", "x", "y", "title")})
            elif b["type"] == "kpis":
                blocks.append({"type": "kpis", "title": b.get("title") or "", "items": [{"l": i.get("label"), "v": shown(i.get("value"), i.get("fmt") or "num1"), "s": i.get("sub") or "", "c": i.get("state") or ""} for i in b["items"]]})
            elif b["type"] == "findings":
                blocks.append({"type": "findings", "items": b["items"]})
            else:
                blocks.append({"type": "text", "text": b["text"]})
        out.append({"name": s["name"], "group": s.get("group") or "", "ask": s.get("ask") or "", "blocks": blocks})
    sp = k.spec
    return {"title": sp["title"], "subtitle": sp.get("subtitle") or "", "note": sp.get("note") or "", "lang": k.lang, "accent": sp.get("accent") or "#B3261E", "series": SERIES,
            "words": {**WORD.get(k.lang, WORD["en"]), "total": k.words["total"], "find": "搜这页" if k.lang == "zh" else "Search this page", "more": "再显示" if k.lang == "zh" else "Show", "left": "行" if k.lang == "zh" else "more rows"},
            "checks": [{x: c.get(x) for x in ("name", "a", "b", "ok", "note")} for c in k.checks], "sheets": out}


def write(k: Book, path) -> str:
    d = json.dumps(data(k), ensure_ascii=False, separators=(",", ":"), default=str).replace("</", "<\\/")
    page = PAGE.read_text("utf-8").replace("__TITLE__", html.escape(k.spec["title"])).replace("__LANG__", "zh-CN" if k.lang == "zh" else "en").replace("/*__DATA__*/null", d)
    Path(path).write_text(page, "utf-8")
    return str(path)
