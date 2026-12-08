"""Overlap of review checklists and templates: which terms mean the same thing, and which artifact
is reused by which gate.

Reads a folder of checklists or templates (md, txt, docx, pptx, pdf, xlsx) with the studio's own
readers, extracts terms (table cells and list items, CJK n-grams, latin words and word pairs),
clusters synonyms (seed groups in gates/synonyms.json plus string similarity), and writes
  overlap.xlsx: sheet glossary (canonical, aliases, source, status, artifact, count), sheet reuse
               (artifact x gate), sheet terms (every kept term)
  overlap.md:  the same, for reading.
The glossary columns line up with a terms sheet (canonical term, aliases, source, status), so rows
can be pasted into an existing glossary workbook. Every row is unconfirmed until a person says so.
Personal identifiers found by the studio's privacy scan are dropped from the terms.
"""
from __future__ import annotations

import json
import re
import tempfile
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from . import HERE
from . import ontology as O

EXTS = (".md", ".markdown", ".txt", ".docx", ".pptx", ".pdf", ".xlsx", ".xlsm")
CJK = re.compile(r"[㐀-鿿]+")
LATIN = re.compile(r"[A-Za-z][A-Za-z0-9+&.-]*[A-Za-z0-9]|[A-Za-z]{2,}")
BULLET = re.compile(r"^\s*(?:[-*+#>]+|\d+[.)、]|[（(]\d+[)）]|[一二三四五六七八九十]+[、.])\s*")
STOP = set("""a an and are as at be by can do for from has have in is it its may must not of on or per should
that the this to was were what when which who will with within without each every all any yes no none other
page sheet item items note notes total see use used using via than then also only one two three""".split())
MAX_TERMS = 400
SIM = 0.82


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower().strip()
    return re.sub(r"[\s_\-/]+", " ", s).strip(" :：;；,，.。")


def _key(s: str) -> str:
    return re.sub(r"\s+", "", _norm(s))


# ------------------------------------------------------------------ reading

def read_file(p: Path) -> str:
    from deck_engine.studio import notes
    ext = p.suffix.lower()
    blob = p.read_bytes()
    if ext in (".md", ".markdown", ".txt"):
        return blob.decode("utf-8-sig", "replace")
    if ext == ".docx":
        return notes._docx(blob)
    if ext == ".pptx":
        return notes._pptx(blob)
    if ext == ".pdf":
        with tempfile.TemporaryDirectory() as d:
            return notes._pdf(blob, Path(d))[0]
    if ext in (".xlsx", ".xlsm"):
        import io
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets:
            out.append(f"# {ws.title}")
            for row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() for c in row if c not in (None, "")]
                if cells:
                    out.append(" | ".join(cells))
        return "\n".join(out)
    return ""


def read_folder(folder: Path) -> list[tuple[str, str]]:
    out = []
    for p in sorted(Path(folder).rglob("*")):
        if p.is_file() and p.suffix.lower() in EXTS and not p.name.startswith(("~$", ".")):
            try:
                out.append((p.relative_to(folder).as_posix(), read_file(p)))
            except Exception as e:   # one broken file never stops the run
                out.append((p.relative_to(folder).as_posix(), f"[could not read: {type(e).__name__}]"))
    return out


# ------------------------------------------------------------------ terms

def _units(text: str) -> list[str]:
    """Table cells and list items: the short phrases a checklist is made of."""
    out = []
    for ln in text.splitlines():
        for cell in re.split(r"\s*[|\t]\s*", ln):
            c = BULLET.sub("", cell).strip(" :：;；,，.。")
            n = _norm(c)
            if not n or re.fullmatch(r"[\d\s.,%:/-]+", n):
                continue
            words = n.split()
            if (CJK.search(n) and 2 <= len(_key(n)) <= 16 and len(words) <= 3) or (not CJK.search(n) and 1 <= len(words) <= 4
                                                                                  and 3 <= len(n) <= 40):
                if not (len(words) == 1 and n in STOP):
                    out.append(n)
    return out


def _ngrams(text: str) -> Counter:
    c = Counter()
    for run in CJK.findall(text):
        for k in range(2, 7):
            for i in range(len(run) - k + 1):
                c[run[i:i + k]] += 1
    return c


def _latin(text: str) -> Counter:
    c = Counter()
    for ln in text.splitlines():
        ws = [w.lower() for w in LATIN.findall(ln)]
        for i, w in enumerate(ws):
            if len(w) >= 3 and w not in STOP:
                c[w] += 1
                if i + 1 < len(ws) and ws[i + 1] not in STOP and len(ws[i + 1]) >= 3:
                    c[f"{w} {ws[i + 1]}"] += 1
    return c


def _private(texts: list[str]) -> set[str]:
    from deck_engine.studio import privacy
    out = set()
    for t in texts:
        for p in privacy.scan_text(t):
            if len(p.get("value") or "") >= 3:
                out.add(_norm(p["value"]))
    return out


def extract(docs: list[tuple[str, str]], seed: list[dict] | None = None) -> dict[str, dict]:
    """term -> {count, files}. Units (cells, items) and seed aliases found in the text always count;
    n-grams and words need to recur (count >= 2), and an n-gram inside a longer kept one with the
    same count is dropped (closed)."""
    terms: dict[str, dict] = {}

    def add(t: str, n: int, f: str):
        e = terms.setdefault(t, {"count": 0, "files": set()})
        e["count"] += n
        e["files"].add(f)

    gram_total, gram_files = Counter(), defaultdict(set)
    aliases = [_norm(a) for g in seed or [] for a in [g["canonical"]] + g.get("aliases", [])]
    for f, text in docs:
        for u in _units(text):
            add(u, 1, f)
        low = _norm(text)
        for a in aliases:
            if len(_key(a)) < 3:
                continue
            rx = re.escape(a) if CJK.search(a) else rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])"
            n = len(re.findall(rx, low))
            if n:
                add(a, n, f)
        for g, n in (_ngrams(text) + _latin(text)).items():
            gram_total[g] += n
            gram_files[g].add(f)
    kept = {g: n for g, n in gram_total.items() if n >= 2}
    cjk = [g for g in kept if CJK.fullmatch(g)]
    longer = defaultdict(list)
    for g in cjk:
        for k in range(2, len(g)):
            for i in range(len(g) - k + 1):
                longer[g[i:i + k]].append(g)
    for g, n in kept.items():
        if CJK.fullmatch(g) and any(kept[x] == n for x in longer.get(g, ())):
            continue
        if g not in terms:
            terms[g] = {"count": 0, "files": set()}
        terms[g]["count"] = max(terms[g]["count"], n)
        terms[g]["files"] |= gram_files[g]
    priv = _private([t for _, t in docs])
    for t in [t for t in terms if any(p in t for p in priv)]:
        del terms[t]
    return terms


# ------------------------------------------------------------------ clusters

def load_seed(path: Path | None = None) -> list[dict]:
    return json.loads(Path(path or HERE / "synonyms.json").read_text(encoding="utf-8"))["groups"]


def cluster(terms: dict[str, dict], seed: list[dict]) -> list[dict]:
    """Union of seed groups (exact match of a seed alias) and string-similar terms."""
    top = sorted(terms, key=lambda t: (-len(terms[t]["files"]), -terms[t]["count"], t))[:MAX_TERMS]
    parent = {t: t for t in top}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    seed_of: dict[str, int] = {}
    alias_key: dict[str, int] = {}
    for i, g in enumerate(seed):
        for a in [g["canonical"]] + g.get("aliases", []):
            alias_key[_key(a)] = i
    for t in top:
        i = alias_key.get(_key(t))
        if i is None:     # close to a seed alias (a typo or a suffix), long enough to trust
            for a, j in alias_key.items():
                if len(a) >= 4 and len(_key(t)) >= 4 and SequenceMatcher(None, a, _key(t)).ratio() >= 0.88:
                    i = j
                    break
        if i is not None:
            seed_of[t] = i
    by_seed = defaultdict(list)
    for t, i in seed_of.items():
        by_seed[i].append(t)
    for ts in by_seed.values():
        for t in ts[1:]:
            union(ts[0], t)
    free = [t for t in top if t not in seed_of and len(_key(t)) >= 3]
    for x in range(len(free)):
        a = _key(free[x])
        for y in range(x + 1, len(free)):
            b = _key(free[y])
            if bool(CJK.search(a)) != bool(CJK.search(b)) or abs(len(a) - len(b)) > max(2, len(a) // 3):
                continue
            if SequenceMatcher(None, a, b).ratio() >= SIM:
                union(free[x], free[y])
    groups = defaultdict(list)
    for t in top:
        groups[find(t)].append(t)
    out = []
    for members in groups.values():
        si = next((seed_of[m] for m in members if m in seed_of), None)
        files = sorted(set().union(*(terms[m]["files"] for m in members)))
        count = sum(terms[m]["count"] for m in members)
        if si is not None:
            g = seed[si]
            canon = g["canonical"]
            aliases = sorted({m for m in members if _key(m) != _key(canon)})
            row = {"canonical": canon, "aliases": aliases, "source": files, "status": g.get("status", "unconfirmed"),
                   "artifact": g.get("artifact"), "count": count, "seed": True}
        else:
            if len(members) == 1 and len(files) < 2:
                continue      # a lone term in one file is noise, not glossary
            members.sort(key=lambda m: (-terms[m]["count"], len(m), m))
            row = {"canonical": members[0], "aliases": members[1:], "source": files, "status": "unconfirmed",
                   "artifact": None, "count": count, "seed": False}
        out.append(row)
    out.sort(key=lambda r: (not r["seed"], -len(r["source"]), -r["count"], r["canonical"]))
    return out


# ------------------------------------------------------------------ reuse matrix

def gates_of(name: str, text: str, gate_ids: list[str]) -> list[str]:
    hay = name + "\n" + text[:2000]
    return [g for g in gate_ids if re.search(rf"(?<![A-Za-z]){re.escape(g)}(?![A-Za-z])", hay, re.I)]


def reuse(docs: list[tuple[str, str]], seed: list[dict], onto: dict) -> dict:
    """artifact x gate: R = the ontology requires it, M<n> = n checklists of that gate mention it."""
    gate_ids = [g["id"] for g in onto["gates"]]
    mention = defaultdict(Counter)        # artifact -> gate -> files
    file_rows = []
    for name, text in docs:
        k = _key(text)
        gs = gates_of(name, text, gate_ids) or ["(no gate)"]
        arts = []
        for g in seed:
            if g.get("artifact") and any(len(_key(a)) >= 2 and _key(a) in k for a in [g["canonical"]] + g.get("aliases", [])):
                arts.append(g["artifact"])
        for a in arts:
            for gg in gs:
                mention[a][gg] += 1
        file_rows.append({"file": name, "gates": gs, "artifacts": sorted(set(arts))})
    cols = gate_ids + (["(no gate)"] if any("(no gate)" in r["gates"] for r in file_rows) else [])
    rows = []
    for a in O.ARTIFACTS:
        if a == "other":
            continue
        cells = {}
        for g in cols:
            req = any(x["id"] == g and a in x["required_artifacts"] for x in onto["gates"])
            m = mention[a][g]
            cells[g] = ("R" if req else "") + (f"M{m}" if m else "")
        need = sum(1 for x in onto["gates"] if a in x["required_artifacts"])
        rows.append({"artifact": a, "zh": onto["artifacts"][a]["zh"], "cells": cells, "gates_needing": need,
                     "files_mentioning": sum(1 for r in file_rows if a in r["artifacts"])})
    rows.sort(key=lambda r: (-r["gates_needing"], -r["files_mentioning"], r["artifact"]))
    return {"columns": cols, "rows": rows, "files": file_rows}


# ------------------------------------------------------------------ output

GLOSSARY_COLS = ("canonical", "aliases", "source", "status", "artifact", "count")


def run(folder: Path, out: Path, *, onto: dict | None = None, seed_path: Path | None = None) -> dict:
    onto = onto or O.load()
    docs = read_folder(Path(folder))
    seed = load_seed(seed_path)
    terms = extract(docs, seed)
    gloss = cluster(terms, seed)
    matrix = reuse(docs, seed, onto)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    xlsx, md = out / "overlap.xlsx", out / "overlap.md"
    _xlsx(xlsx, gloss, matrix, terms)
    md.write_text(_md(gloss, matrix, docs), encoding="utf-8")
    return {"files": len(docs), "terms": len(terms), "glossary": gloss, "reuse": matrix, "xlsx": str(xlsx), "md": str(md)}


def _xlsx(path: Path, gloss: list[dict], matrix: dict, terms: dict) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    wb = Workbook()
    ws = wb.active
    ws.title = "glossary"
    ws.append(list(GLOSSARY_COLS))
    for r in gloss:
        ws.append([r["canonical"], "; ".join(r["aliases"]), "; ".join(r["source"]), r["status"], r["artifact"] or "", r["count"]])
    for col, w in zip("ABCDEF", (22, 48, 40, 12, 16, 8)):
        ws.column_dimensions[col].width = w
    ws2 = wb.create_sheet("reuse")
    ws2.append(["artifact", "zh"] + matrix["columns"] + ["gates_needing", "files_mentioning"])
    for r in matrix["rows"]:
        ws2.append([r["artifact"], r["zh"]] + [r["cells"][c] for c in matrix["columns"]] + [r["gates_needing"], r["files_mentioning"]])
    ws2.append([])
    ws2.append(["R = the draft ontology requires it at that gate; M<n> = n checklists of that gate mention it. Draft, unconfirmed."])
    ws3 = wb.create_sheet("terms")
    ws3.append(["term", "count", "files"])
    for t in sorted(terms, key=lambda t: (-len(terms[t]["files"]), -terms[t]["count"], t)):
        ws3.append([t, terms[t]["count"], "; ".join(sorted(terms[t]["files"]))])
    for s in (ws, ws2, ws3):
        for c in s[1]:
            c.font = Font(bold=True)
        for row in s.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(path)


def _md(gloss: list[dict], matrix: dict, docs: list) -> str:
    out = ["# Checklist overlap (draft, unconfirmed)", "",
           f"{len(docs)} files read. Every glossary row is unconfirmed until a person confirms it.", "",
           "## Glossary", "", "| canonical | aliases | source | status | artifact |", "|---|---|---|---|---|"]
    for r in gloss:
        out.append(f"| {r['canonical']} | {'; '.join(r['aliases'])} | {'; '.join(r['source'])} | {r['status']} | {r['artifact'] or ''} |")
    cols = matrix["columns"]
    out += ["", "## Artifact x gate reuse", "", "R = required by the draft ontology, M<n> = mentioned in n checklists of that gate.", "",
            "| artifact | " + " | ".join(cols) + " | gates needing |", "|---|" + "---|" * (len(cols) + 1)]
    for r in matrix["rows"]:
        out.append(f"| {r['artifact']} ({r['zh']}) | " + " | ".join(r["cells"][c] or "." for c in cols) + f" | {r['gates_needing']} |")
    out += ["", "## Files", ""]
    for f in matrix["files"]:
        out.append(f"- {f['file']}: gates {', '.join(f['gates'])}; artifacts {', '.join(f['artifacts']) or 'none found'}")
    return "\n".join(out) + "\n"
