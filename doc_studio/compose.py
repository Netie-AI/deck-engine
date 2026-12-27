"""The no-key path: a document laid out from the user's own files by rules.

Every file is read to lines (headings, bullets, table rows, "label: value" lines, paragraphs). A heading
that names a section of the format ("下周计划", "Action items") sends what follows it there; a topic
heading becomes a sub-heading of the section it sits in; lines in a file with no headings are sorted
one by one by keyword. Tables become document tables with a caption and the file as the source. The
section headings follow the language picked; the content stays in the words of the files (nothing is
translated, summarised or invented on this path). Personal identifiers are removed, not printed.
"""
from __future__ import annotations

import datetime as _dt
import re

from deck_engine.studio import privacy

from . import formats as F

CN_NUM = "一二三四五六七八九十"
MD_HEAD = re.compile(r"^(#{1,6})\s+(.+)$")
NUM_HEAD = re.compile(rf"^(?:第[{CN_NUM}]+[章节部分篇][、.．\s]*|[{CN_NUM}]+[、.．]\s*|[(（][{CN_NUM}]+[)）]\s*|附[:：、\s])")
NUM_LEAD = re.compile(rf"^(?:第[{CN_NUM}]+[章节部分篇]|[{CN_NUM}]+[、.．]|[(（][{CN_NUM}\d]+[)）]|\d{{1,2}}(?:\.\d{{1,2}})*[.、．]?(?=\s)|\d{{1,2}}[.、．])\s*")
BOLD_LINE = re.compile(r"^\*\*(.{2,60})\*\*[:：]?$")
BULLET = re.compile(r"^(?:[-*•·●▪◦]|\d{1,2}[.)、．]|[(（]\d{1,2}[)）]|[a-z][.)])\s*(?=\S)")
KV = re.compile(r"^([^\s:：|#*][^:：|]{0,15})[:：]\s*(\S.*)$")
DATE = re.compile(r"\d{4}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?|\d{1,2}月\d{1,2}日|\d{1,2}[-/]\d{1,2}(?:[-/]\d{2,4})?|"
                  r"\b(?:mon|tue|wed|thu|fri|sat|sun)\w*\b|\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*|"
                  r"(?:本|下|上)?周[一二三四五六日天]|第\s*\d+\s*周|\bweek\s*\d+\b|\bW\d{1,2}\b", re.I)
OWNER = re.compile(r"(?:负责人|责任人|负责|owner|by whom|跟进人)[:：\s]\s*([^,，;；()（）]{1,24})|@([\w一-鿿]{1,16})|"
                   r"[(（]([A-Za-z][\w .]{1,20}|[一-鿿]{2,4})[)）]\s*$", re.I)
CAP = {"weekly": 14, "minutes": 30, "learning": 40, "probation": 28, "report": 40}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _strip_num(text: str) -> str:
    return NUM_LEAD.sub("", text.strip(), count=1).strip() or text.strip()


def lines_of(name: str, text: str) -> list[dict]:
    """A file as typed lines: heading (with level), row (cells), bullet, kv (label, value), para."""
    out = []
    for raw in (text or "").splitlines():
        ln = raw.strip()
        if not ln or re.fullmatch(r"\|?\s*:?-{2,}.*", ln) or ln.startswith("[read from the pictures"):
            continue
        m = MD_HEAD.match(ln)
        if m:
            out.append({"kind": "heading", "level": min(len(m.group(1)), 3), "text": _clean(m.group(2).strip("# "))})
            continue
        if " | " in ln or (ln.startswith("|") and ln.endswith("|") and ln.count("|") >= 3):
            cells = [_clean(c) for c in ln.strip("|").split("|")]
            if sum(1 for c in cells if c) >= 2:
                out.append({"kind": "row", "cells": cells})
                continue
            ln = next((c for c in cells if c), ln)
        if NUM_HEAD.match(ln) and len(ln) <= 50 and not ln.endswith(("。", ".", "；", ";")):
            lvl = 2 if ln[0] in "(（" else 1
            out.append({"kind": "heading", "level": lvl, "text": _clean(ln)})
            continue
        b = BOLD_LINE.match(ln)
        if b:
            out.append({"kind": "heading", "level": 2, "text": _clean(b.group(1))})
            continue
        if ln.endswith((":", "：")) and len(ln) <= 30:
            out.append({"kind": "heading", "level": 3, "text": _clean(ln[:-1])})
            continue
        if BULLET.match(ln) and len(ln) > 3:
            out.append({"kind": "bullet", "text": _clean(BULLET.sub("", ln, count=1))})
            continue
        k = KV.match(ln)
        if k and not re.match(r"https?$", k.group(1), re.I):
            out.append({"kind": "kv", "label": _clean(k.group(1)), "text": _clean(k.group(2)), "line": _clean(ln)})
            continue
        out.append({"kind": "para", "text": _clean(ln)})
    return out


def title_line(lines: list[dict]) -> str | None:
    """The file's own title: a first level-1 heading, or a short first line with no full stop before
    the content starts (a heading, a "label: value" line, a list)."""
    if len(lines) < 2:
        return None
    a, b = lines[0], lines[1]
    if a["kind"] == "heading" and a["level"] == 1 and not any(x["kind"] == "heading" and x["level"] == 1 for x in lines[1:]):
        return a["text"]
    if a["kind"] == "para" and len(a["text"]) <= 40 and not a["text"].endswith(("。", ".", "；", ";", "！", "!")) \
            and b["kind"] in ("heading", "kv", "bullet", "row"):
        return a["text"]
    return None


def grid_text(ds: dict) -> str:
    """A form-like sheet as lines: a numbered band row is a heading, other rows are table rows or lines."""
    lines = []
    for r in ds.get("grid") or []:
        cells = [str(c).strip() for c in r if c not in (None, "")]
        if not cells:
            continue
        if re.match(r"^\d{1,2}[.、．]\s*\S", cells[0]) and len(cells) <= 3 and len(cells[0]) <= 60:
            lines.append("## " + cells[0].split(" | ")[0])
        elif len(cells) == 1:
            lines.append(cells[0])
        else:
            lines.append(" | ".join(c.replace("\n", " ") for c in cells))
    return "\n".join(lines)


def _rx(fmt: str) -> list[tuple[str, re.Pattern]]:
    f = F.FORMATS[fmt]
    pats = {k: re.compile(rx, re.I) for k, _en, _zh, rx, _need in f["sections"]}
    return [(k, pats[k]) for k in f["order"]]


def classify(fmt: str, text: str) -> str | None:
    for k, rx in _rx(fmt):
        if rx.search(text or ""):
            return k
    return None


def _is_section_title(fmt: str, text: str) -> str | None:
    """A heading that is a section title of the format (short, matches a section), not a topic."""
    t = _strip_num(text)
    if len(t) > 24:
        return None
    return classify(fmt, t)


def sort(fmt: str, files: list[tuple[str, str]]) -> dict[str, list[dict]]:
    """{section: [items]} where an item is a typed line plus the file it came from and its sub-heading."""
    out: dict[str, list[dict]] = {k: [] for k, *_ in F.FORMATS[fmt]["sections"]}
    default = F.FORMATS[fmt]["default"]
    for name, text in files:
        lines = lines_of(name, text)
        if title_line(lines):
            lines = lines[1:]
        for x in lines:   # a bare section word on its own line ("讨论", "Decisions") switches the section
            if x["kind"] == "para" and len(x["text"]) <= 12 and not re.search(r"[，。,.;；！!？?]", x["text"]) \
                    and _is_section_title(fmt, x["text"]):
                x.update(kind="heading", level=1)
        headed = any(x["kind"] == "heading" for x in lines)
        file_sec = classify(fmt, re.sub(r"[_\-.]+", " ", name))
        sec = None
        for x in lines:
            if x["kind"] == "heading":
                s = _is_section_title(fmt, x["text"])
                if s:
                    sec = s
                    continue
                if x["level"] <= 1 and not s:
                    sec = classify(fmt, x["text"]) or sec
                target = sec or file_sec or default
                out[target].append({**x, "level": 2, "text": _strip_num(x["text"]), "file": name})
                continue
            if headed:
                target = sec or file_sec or classify(fmt, x.get("label", "") + " " + x.get("text", "")) or default
            else:
                target = classify(fmt, x.get("label", "") + " " + x.get("text", "")) or file_sec or default
            out[target].append({**x, "file": name})
    return out


# ---------------------------------------------------------------- blocks

def _table_from_rows(rows: list[list[str]], caption: str, source: str) -> dict:
    width = min(6, max(len(r) for r in rows))
    rows = [(r + [""] * width)[:width] for r in rows]
    head = rows[0]
    looks_head = all(c and len(c) <= 24 and not re.fullmatch(r"[\d.,%\s]+", c) for c in head) and len(rows) > 1
    cols = [{"key": f"c{i}", "label": head[i] if looks_head else ""} for i in range(width)]
    body = rows[1:] if looks_head else rows
    return {"type": "table", "caption": caption, "source": source,
            "columns": cols, "rows": [{f"c{i}": r[i] for i in range(width)} for r in body[:25]]}


def _blocks(items: list[dict], fmt: str, sec: str, lang: str, cap: int) -> list[dict]:
    zh = lang == "zh"
    out: list[dict] = []
    kv: list[dict] = []
    bullets: list[str] = []
    rows: list[list[str]] = []
    rows_file = ""

    def flush():
        nonlocal bullets, rows, rows_file
        if bullets:
            out.append({"type": "bullets", "items": bullets[:14]})
            bullets = []
        if rows:
            cap_txt = (f"来自 {rows_file}" if zh else f"From {rows_file}")
            out.append(_table_from_rows(rows, cap_txt, rows_file))
            rows, rows_file = [], ""

    n = 0
    for x in items:
        if n >= cap:
            break
        k = x["kind"]
        if k != "bullet" and bullets:
            flush()
        if k != "row" and rows:
            flush()
        if k == "heading":
            if out and out[-1]["type"] == "heading":
                out.pop()   # a heading with nothing under it
            out.append({"type": "heading", "level": 2, "text": x["text"][:80]})
            continue
        n += 1
        if k == "bullet":
            bullets.append(x["text"][:400])
        elif k == "row":
            rows.append(x["cells"])
            rows_file = rows_file or x.get("file", "")
        elif k == "kv":
            if fmt == "minutes" and sec == "info":
                kv.append(x)
            else:
                out.append({"type": "paragraph", "text": x.get("line", x["text"])[:700]})
        else:
            out.append({"type": "paragraph", "text": x["text"][:700]})
    flush()
    if out and out[-1]["type"] == "heading":
        out.pop()
    if kv:
        head = [{"key": "k", "label": "项目" if zh else "Item", "width": 0.6}, {"key": "v", "label": "内容" if zh else "Details", "width": 2.4}]
        out.insert(0, {"type": "table", "caption": "会议基本信息" if zh else "Meeting details", "source": kv[0].get("file", ""),
                       "columns": head, "rows": [{"k": x["label"], "v": x["text"][:300]} for x in kv[:12]]})
    if fmt == "minutes" and sec == "actions":
        out = _actions_table(out, zh) or out
    return out


def _actions_table(blocks: list[dict], zh: bool) -> list[dict] | None:
    """Bulleted actions with owners or dates become a table: action, owner, due."""
    items = [i for b in blocks if b["type"] == "bullets" for i in b["items"]]
    items += [b["text"] for b in blocks if b["type"] == "paragraph"]
    if not items:
        return None
    rows, hits = [], 0
    for t in items[:20]:
        o = OWNER.search(t)
        d = DATE.search(t)
        owner = next((g for g in (o.groups() if o else ()) if g), "")
        hits += bool(owner or d)
        a = t
        for m in (o, d):
            if m:
                a = a.replace(m.group(0), " ")
        a = re.sub(r"[，,;；、\s]+$", "", re.sub(r"\s*[，,;；]\s*[，,;；]\s*", "，" if re.search(r"[一-鿿]", t) else ", ", a)).strip()
        rows.append({"a": a if len(a) >= 2 else t, "o": owner.strip(), "d": d.group(0) if d else ""})
    if hits < max(1, len(items) // 2):
        return None
    cols = [{"key": "a", "label": "行动" if zh else "Action", "width": 2.4}, {"key": "o", "label": "负责人" if zh else "Owner", "width": 0.8},
            {"key": "d", "label": "截止" if zh else "Due", "width": 0.7}]
    return [{"type": "table", "caption": "后续行动" if zh else "Action items", "columns": cols, "rows": rows}]


def _dataset_table(ds: dict, zh: bool) -> dict:
    cols = [c for c in ds["columns"] if c["key"] != "sheet"][:6]
    out_cols = []
    for c in cols:
        col = {"key": c["key"], "label": (c.get("label") or c["key"])[:24]}
        if c.get("type") == "number":
            col["format"] = "num"
            if c.get("unit"):
                col["unit"] = c["unit"] if c["unit"] != "%" else ""
                if c["unit"] == "%":
                    col["format"] = "pct"
        out_cols.append(col)
    rows = [{c["key"]: r.get(c["key"]) for c in cols} for r in ds["rows"][:20]]
    more = len(ds["rows"]) - len(rows)
    cap = ds.get("label") or ds["name"]
    if more > 0:
        cap += f"（前 20 行，共 {len(ds['rows'])} 行）" if zh else f" (first 20 of {len(ds['rows'])} rows)"
    return {"type": "table", "caption": cap, "source": ds.get("file") or ds.get("label") or "", "columns": out_cols, "rows": rows}


# ---------------------------------------------------------------- the document

def today(lang: str) -> str:
    d = _dt.date.today()
    return f"{d.year}年{d.month}月{d.day}日" if lang == "zh" else f"{d.day} {d.strftime('%B')} {d.year}"


TITLE_RX = re.compile(r"《([^》]{2,40})》|(?:title|标题|题目)\s*[:：]\s*(.{2,60})", re.I)


def title_of(fmt: str, lang: str, prompt: str, files: list[tuple[str, str]]) -> str:
    m = TITLE_RX.search(prompt or "")
    if m:
        return _clean(m.group(1) or m.group(2))
    base = F.label(fmt, lang)
    period = None
    for t in [prompt] + [x[1][:3000] for x in files]:
        p = re.search(r"第\s*\d+\s*周|\bweek\s*\d+\b|\d{4}年\d{1,2}月\d{1,2}日|\d{4}-\d{2}-\d{2}", t or "", re.I)
        if p:
            period = p.group(0)
            break
    return f"{base}（{period}）" if period and lang == "zh" else f"{base}: {period}" if period else base


def compose(fmt: str, lang: str, prompt: str, files: list[tuple[str, str]], sets: list[dict],
            private: list[dict], pack: str | None = None, answers: str = "") -> dict:
    """The document spec from rules. `files` are (name, text); identifiers in `private` are removed."""
    fmt = fmt if fmt in F.FORMATS else "learning"
    if fmt == "catalog":
        from doc_studio.catalog.source import example_from, from_sources
        return from_sources(prompt or "", files or [], sets or [], lang=lang, answers=answers or "",
                            example=example_from(prompt or "", files or [], answers or ""))
    zh = lang == "zh"
    clean = [(n, _unmask(t, private)) for n, t in files]
    for ds in sets:
        if ds.get("grid"):
            clean.append((ds.get("label") or ds["name"], _unmask(grid_text(ds), private)))
    sorted_ = sort(fmt, clean)
    tidy = [ds for ds in sets if not ds.get("grid") and ds.get("role") != "raw" and ds.get("rows")]
    for ds in tidy:
        sec = classify(fmt, f"{ds.get('label', '')} {ds.get('file', '')}") or F.FORMATS[fmt]["default"]
        sorted_[sec].append({"kind": "dataset", "ds": ds})
    body: list[dict] = []
    cap = CAP.get(fmt, 30)
    for k, *_ in F.FORMATS[fmt]["sections"]:
        items = sorted_.get(k) or []
        blocks = _blocks([x for x in items if x["kind"] != "dataset"], fmt, k, lang, cap)
        blocks += [_dataset_table(_drop_private(x["ds"], private), zh) for x in items if x["kind"] == "dataset"]
        if blocks:
            body.append({"type": "heading", "level": 1, "text": F.heading(fmt, k, lang)})
            body += blocks
    if not body:
        words = _unmask(prompt or "", private).strip()
        body = [{"type": "heading", "level": 1, "text": F.heading(fmt, F.FORMATS[fmt]["default"], lang)}]
        body += [{"type": "paragraph", "text": p.strip()[:700]} for p in re.split(r"\n\s*\n|\n", words) if p.strip()][:20] or \
                [{"type": "paragraph", "text": "（没有可用的内容）" if zh else "(no content in the request or files)"}]
    names = [n for n, _ in files] + [ds.get("file") or ds.get("label") for ds in sets]
    names = list(dict.fromkeys(n for n in names if n))
    own = [t for t in (title_line(lines_of(n, t)) for n, t in clean) if t]
    sub = own[0] if len(own) == 1 else (f"根据 {len(names)} 份资料整理" if zh else f"Compiled from {len(names)} file(s)") if names else ""
    meta = {"title": title_of(fmt, lang, prompt, files), "lang": lang, "date": today(lang), "subtitle": sub,
            "source": (("资料来源：" if zh else "Sources: ") + ("、" if zh else ", ").join(names[:8])) if names else "",
            "org": "", "year": str(_dt.date.today().year), "en_title": F.label(fmt, "en") if zh else ""}
    spec = {"kind": "doc", "meta": meta, "style": {"pack": pack or F.FORMATS[fmt]["pack"]}, "body": body[:560]}
    return fit_pack(spec)


def fit_pack(spec: dict) -> dict:
    """A pack whose heading numbers are Chinese (第一章, 一、) does not number an English document."""
    from deck_engine.style import load_pack
    pack = load_pack((spec.get("style") or {}).get("pack") or "memo")
    cjk = any(re.search(r"[一-鿿]", f or "") for f in pack.get("numbering") or [])
    if (spec.get("meta") or {}).get("lang") == "en" and cjk:
        for b in spec.get("body") or []:
            if b.get("type") == "heading":
                b["number"] = False
    return spec


def _unmask(text: str, private: list[dict]) -> str:
    """Personal identifiers out of the text (removed, not masked: a document should not print '[email]')."""
    for p in sorted(private or [], key=lambda p: len(p["value"]), reverse=True):
        if p.get("kind") in privacy.IDS or p.get("kind") in ("email", "phone"):
            text = text.replace(p["value"], "")
    return text


def _drop_private(ds: dict, private: list[dict]) -> dict:
    vals = {p["value"] for p in (ds.get("private") or []) + (private or []) if p.get("kind") in privacy.IDS | {"email", "phone"}}
    if not vals:
        return ds
    rows = [{k: ("" if isinstance(v, str) and v in vals else v) for k, v in r.items()} for r in ds["rows"]]
    return {**ds, "rows": rows}
