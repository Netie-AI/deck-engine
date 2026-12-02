"""The data an app reads, and the template app that shows it with no model.

The studio, never the model, writes data.js: window.APP_DATA = {title, kind, lang, summary, id, sources,
tables, docs, qa}. Tables come from the tidy uploaded tables, docs from the uploaded files as sections,
qa from question and answer lines. Personal identifiers (ID, staff and account numbers, emails, phones) are
removed before anything is written, so an app built from data.js cannot show them.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from deck_engine.studio import privacy

from doc_studio.compose import grid_text, lines_of, title_line

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "assets" / "template"
MAX_ROWS = 2000        # rows per table written into data.js
MAX_TABLES = 8
MAX_SECTIONS = 120     # per file
MAX_QA = 300
CLEAR = privacy.IDS | {"email", "phone"}
Q_RX = re.compile(r"^\s*(?:Q\s*\d*\s*[:.：)]|Question\s*\d*\s*[:：]|问\s*\d*\s*[:：]|问题\s*\d*\s*[:：])\s*(.+)$", re.I)
A_RX = re.compile(r"^\s*(?:A\s*\d*\s*[:.：)]|Answer\s*[:：]|答\s*[:：]|答案\s*[:：])\s*(.+)$", re.I)


def clean(text: str, private: list[dict]) -> str:
    """The text with personal identifiers removed (the known ones, and any email or phone in it)."""
    found = list(private or []) + privacy.scan_text(text or "")
    for p in sorted(found, key=lambda p: len(p["value"]), reverse=True):
        if p.get("kind") in CLEAR and len(p["value"]) >= 4:
            text = text.replace(p["value"], "")
    return text


def _label(key: str) -> str:
    s = str(key).replace("_", " ").strip()
    return s[:1].upper() + s[1:] if s else str(key)


def tables(sets: list[dict], private: list[dict]) -> list[dict]:
    """Tidy tables for the app: typed columns, rows with every personal value blanked. A column that only
    holds personal values (an ID or email column) is left out."""
    out = []
    for ds in sets:
        if ds.get("grid") or ds.get("role") == "raw" or not ds.get("rows"):
            continue
        vals = {p["value"] for p in (ds.get("private") or []) + (private or []) if p.get("kind") in CLEAR and len(p["value"]) >= 4}
        rows = []
        for r in ds["rows"][:MAX_ROWS]:
            row = {}
            for k, v in r.items():
                if isinstance(v, str):
                    v = clean(v, ds.get("private") or []) if vals or "@" in v else v
                    v = "" if v.strip() in vals else v
                row[k] = v
            rows.append(row)
        cols = []
        for c in ds["columns"]:
            orig = [r.get(c["key"]) for r in ds["rows"][:MAX_ROWS] if r.get(c["key"]) not in (None, "")]
            now = [r.get(c["key"]) for r in rows if r.get(c["key"]) not in (None, "")]
            if orig and not now:
                continue                                  # the column only held personal values
            cols.append({"key": c["key"], "label": _label(c["key"]), "type": c.get("type", "text"),
                         "unit": (ds.get("units") or {}).get(c["key"], c.get("unit", ""))})
        keep = {c["key"] for c in cols}
        out.append({"name": ds["name"], "label": ds.get("label") or ds["name"], "columns": cols,
                    "rows": [{k: v for k, v in r.items() if k in keep} for r in rows],
                    "truncated": len(ds["rows"]) > MAX_ROWS})
        if len(out) >= MAX_TABLES:
            break
    return out


def sections(name: str, text: str) -> list[dict]:
    """A file as sections: each heading opens one; paragraphs go to its text, list lines to its items."""
    lines = lines_of(name, text)
    own = title_line(lines)
    secs: list[dict] = []
    cur = None
    for i, ln in enumerate(lines):
        if i == 0 and own and ln.get("text") == own:
            continue
        if ln["kind"] == "heading":
            cur = {"title": ln["text"][:120], "level": ln.get("level", 1), "text": "", "items": []}
            secs.append(cur)
            continue
        if cur is None:
            cur = {"title": Path(name).stem[:120] if not own else own[:120], "level": 1, "text": "", "items": []}
            secs.append(cur)
        if ln["kind"] == "bullet":
            cur["items"].append(ln["text"][:600])
        elif ln["kind"] == "row":
            cur["items"].append(" | ".join(c for c in ln["cells"] if c)[:600])
        else:
            t = ln.get("line") or ln.get("text") or ""
            cur["text"] = (cur["text"] + "\n" + t).strip()[:6000]
    return [s for s in secs if s["text"] or s["items"]][:MAX_SECTIONS]


def docs(files: list[tuple[str, str]], sets: list[dict], private: list[dict]) -> list[dict]:
    out = []
    for name, text in files:
        secs = sections(name, clean(text, private))
        if secs:
            out.append({"name": name, "sections": secs})
    for ds in sets:
        if ds.get("grid"):
            g = privacy.masked_grid(ds["grid"], (ds.get("private") or []) + (private or []))
            secs = sections(ds.get("label") or ds["name"], clean(grid_text({"grid": g}), private))
            if secs:
                out.append({"name": ds.get("label") or ds["name"], "sections": secs})
    return out


def qa(files: list[tuple[str, str]], doc_list: list[dict], kind: str) -> list[dict]:
    """Question and answer pairs: Q:/A: (问：/答：) lines in the files; for a quiz with none, one card per
    section (its heading on the front, its text on the back)."""
    out = []
    for _name, text in files:
        q = None
        for raw in (text or "").splitlines():
            mq, ma = Q_RX.match(raw), A_RX.match(raw)
            if mq:
                q = mq.group(1).strip()
            elif ma and q:
                out.append({"q": q[:400], "a": ma.group(1).strip()[:1200]})
                q = None
    if not out and kind == "quiz":
        for d in doc_list:
            for s in d["sections"]:
                back = (s["text"] + ("\n" if s["text"] and s["items"] else "") + "\n".join(f"- {i}" for i in s["items"][:8])).strip()
                if s["title"] and back:
                    out.append({"q": s["title"], "a": back[:1200]})
    return out[:MAX_QA]


def app_data(*, title: str, kind: str, lang: str, summary: str, pid: str, files: list[tuple[str, str]],
             sets: list[dict], private: list[dict]) -> dict:
    files = [(n, clean(t, private)) for n, t in files]
    ds_docs = docs(files, sets, private)
    names = [n for n, _ in files] + [ds.get("file") or ds.get("label") or ds["name"] for ds in sets]
    return {"title": clean(title, private)[:120], "kind": kind, "lang": lang, "summary": clean(summary, private)[:600],
            "id": pid, "sources": list(dict.fromkeys(n for n in names if n))[:20],
            "tables": tables(sets, private), "docs": ds_docs, "qa": qa(files, ds_docs, kind)}


def data_js(data: dict) -> bytes:
    """data.js: one assignment. '</' is escaped so no value can close a script tag."""
    body = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return f"/* Written by App Studio from your files. Do not edit: the studio rewrites it on every build. */\nwindow.APP_DATA = {body};\n".encode("utf-8")


def site(data: dict) -> dict[str, bytes]:
    """The template app: index.html (title and language filled in), app.css, app.js and data.js."""
    page = (TEMPLATE / "index.html").read_text(encoding="utf-8")
    page = page.replace("{{lang}}", "zh-CN" if data.get("lang") == "zh" else "en").replace("{{title}}", html.escape(data.get("title") or "App"))
    return {"index.html": page.encode("utf-8"), "app.css": (TEMPLATE / "app.css").read_bytes(),
            "app.js": (TEMPLATE / "app.js").read_bytes(), "data.js": data_js(data)}
