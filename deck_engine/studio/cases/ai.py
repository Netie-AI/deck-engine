"""What a model adds, and what it may never do. Rules read first; the model only looks for what they did not find and rewords old text.

- Company content goes to a model only when its provider is on the allow list (`intake.reach`: Ascend by default).
- A value counts only with a quote that stands in the paper word for word, and the value has to be in that quote.
- A reworded line may hold no figure, date or name that the facts and the old line do not have.
"""
from __future__ import annotations

import json
import re

from . import papers as P


def ready() -> tuple[bool, str]:
    from intake import reach
    try:
        return reach.check()
    except Exception as e:
        return False, type(e).__name__


def _ask(system: str, prompt: str, need: str) -> dict:
    from .. import kb_fill
    return kb_fill.ask(system, prompt, 8000, need)


FIND = """You read business papers of one project and find facts. For each fact give the value and a QUOTE copied word for word from one line of that paper that holds the value.
When no paper states a fact, leave it out: never guess, never work a value out. JSON only: {"facts": [{"id": "", "value": "", "paper": "", "quote": ""}]}"""


def find_facts(k: dict, papers: list[dict], missing: list[str], ask=_ask) -> dict[str, dict]:
    """{field id: finding} for fields the rules did not find, each proved by its quote."""
    fields = [f for f in k["fields"] if f["id"] in missing]
    if not fields or not papers:
        return {}
    texts, left = [], 60000
    for p in papers:
        t = "\n".join(" | ".join(c for c in r["cells"] if c) for r in p["rows"])[:min(left, 14000)]
        left -= len(t)
        texts.append(f"### {p['name']}\n{t}")
        if left <= 0:
            break
    want = "\n".join(f"- {f['id']}: {f['zh']} / {f.get('en') or f['zh']} ({f['type']}{', unit ' + f['unit'] if f.get('unit') else ''})" for f in fields)
    got = ask(FIND, f"Facts to find:\n{want}\n\nPapers:\n" + "\n\n".join(texts), "facts").get("facts") or []
    by, names = {f["id"]: f for f in fields}, {p["name"]: p for p in papers}
    out = {}
    for x in got:
        f, p = by.get(x.get("id")), names.get(x.get("paper"))
        q = P.norm(str(x.get("quote") or "").replace("|", " "))
        if not f or not p or len(q) < 3:
            continue
        row = next((r for r in p["rows"] if q in P.norm(" ".join(c for c in r["cells"] if c)) or q in P.norm("".join(r["cells"]))), None)
        v = P.typed(f["type"], str(x.get("value") or ""))
        if row is None or v is None:
            continue
        line = " ".join(row["cells"])
        held = {"date": lambda: any(P.date_of(m[0]) == v[0] for m in P.DATE.finditer(line)), "number": lambda: any(P.number_of(m[0]) == v[0] for m in re.finditer(P.NUM, line)),
                "money": lambda: any(abs(float(m["n"].replace(",", "")) * P.KM.get((m["k"] or "").lower(), 1) - v[0]["n"]) < 1 for m in P.MONEY.finditer(line))}.get(f["type"], lambda: P.norm(v[1])[:40] in P.norm(line))()
        if held:
            out[f["id"]] = {"value": v[0], "show": v[1], "paper": p["name"], "role": p["role"], "loc": row["loc"], "label": str(x["quote"])[:60], "how": "model"}
    return out


WORDS = """You update sentences of a business deck from an OLD project to a NEW one. You get facts of the new project and numbered old sentences.
Rewrite each so it is true for the new project, in the same language, tone and length (at most 10% longer). Keep the wording where it still holds.
Use only the facts given. When the facts do not say what a sentence needs, answer null for it. Never keep an old name, figure or date that the facts do not repeat.
JSON only: {"lines": {"1": "new sentence or null"}}"""


def figures(s: str) -> set[str]:
    return {m[0].replace(",", "").lstrip("0") for m in re.finditer(P.NUM, s)}


def reword(k: dict, s: dict, lines: list[dict], ask=_ask) -> list[str | None]:
    """New wording per line, or None where the person has to look."""
    if not lines:
        return []
    names = {f["id"]: f["zh"] for f in k["fields"]}
    facts = [f"{names.get(i, i)}: {g['show']}" for i, g in s["fields"].items()]
    for t in k["tables"]:
        rows = (s["tables"].get(t["id"]) or {}).get("rows") or []
        if rows:
            facts.append(f"{t['zh']}: " + "; ".join(" / ".join(str(v) for c, v in r.items() if v and not c.startswith("_")) for r in rows[:12]))
    for x in k["lists"]:
        it = (s["lists"].get(x["id"]) or {}).get("items") or []
        if it:
            facts.append(f"{x['zh']}: " + "; ".join(it))
    pool = figures(" ".join(facts))
    out: list[str | None] = [None] * len(lines)
    for a in range(0, len(lines), 25):
        part = lines[a:a + 25]
        got = ask(WORDS, "Facts:\n" + "\n".join(facts)[:16000] + "\n\nOld sentences (page, sentence):\n" + "\n".join(f"{i + 1}. [{x['page']}] {x['text']}" for i, x in enumerate(part)), "lines").get("lines") or {}
        for i, x in enumerate(part):
            t = got.get(str(i + 1))
            # small counts (1 to 10) are wording; anything bigger has to be a fact of this project
            if isinstance(t, str) and t.strip() and all(f in pool or len(f) < 2 or f == "10" for f in figures(t)):
                out[a + i] = t.strip()
    return out
