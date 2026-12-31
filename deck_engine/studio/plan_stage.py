"""The same plan told by time: stages one, two, three, on one page more and in the workbook.

The model names the stages, their first and last day and what each thing does in each of them. Which step falls into which stage follows from its date."""
from __future__ import annotations

import json
import re

from . import ask_schema
from . import deck_like as DL
from .plan_pages import same
from .plan_sort import STATES, _around, _day, _obj, when

WANTS = re.compile(r"阶段\s*[一二三四1-4]|[分按]\s*(?:照)?\s*(?:阶段|时间)|时间线|\bby (?:stage|time|phase)s?\b|\btimeline\b|\bstages? (?:one|1)\b", re.I)
PAGE = re.compile(r"[多加再](?:做|来|开|加|出)?\s*一(?:页|面)|(?:三|3)\s*页|第\s*(?:三|3)\s*页|\b(?:three|3) (?:pages|slides)\b|\b(?:one|a) (?:page|slide) more\b|\bone more (?:page|slide)\b", re.I)

STAGE = """You tell a plan by time. Give it 2 to 4 stages, one after the other, without a gap and without an overlap, from its first to its last step (START to END). A stage ends where the work changes its kind: after a training, before a customer project, before the review.
Language: LANG.
- "stages": "name" (阶段一, 阶段二 ... or the names the request uses), "about": what this stage is for, at most 10 characters, "from" and "to" as YYYY-MM-DD.
- "along": what runs through all stages and has no end: its "name", what it is "about", and the names of the "things". A thing whose steps are all ongoing belongs here.
- "undated": the steps without a date that belong to a stage: the thing, the step word for word, the stage.
- "rows": one for each thing in each stage where it has a step, and one for each thing that runs along (stage: the name of "along"): "does": what is done in this stage, at most 16 characters; "done": what counts as done, one short line with its figure. Every figure stands in the steps.
Use the names exactly as given."""

TIME = """You write one page more for a finished deck: the same things, told by time. It is a table: a column for each stage, a row for each kind of work.
Language: LANG.
- "title": what the stages lead to, at most 24 characters.
- "rows": 4 to 7. "name": the kind of work, at most 6 characters. "cells": one text for each stage, in the order of the stages; what runs through all stages is one row with one single text. A cell has 1 to 5 lines, each "name：what is reached in this stage", at most 24 characters, with the names the deck uses. The last row says how each stage is measured.
- Every one of these names stands on the page: NAMES.
- Nothing but what the steps say. No cell stays empty: where a kind of work has nothing in a stage, join two kinds in one row and name both, or say what of it goes on in that stage. A cell never holds only things of another kind than its row says."""


def ask_for(request: str, pages: int | None = None) -> tuple[bool, bool]:
    """(told by stages?, a page more for it?)"""
    more = bool(PAGE.search(request)) or pages == 3
    return bool(WANTS.search(request)) or more, more


def stage_of(s: dict, name: str, got: dict) -> str:
    if name in got["along"]["things"] or s["status"] == "ongoing":
        return got["along"]["name"]
    if d := _day(s["date"]):
        return next((q["name"] for q in got["stages"] if q["from"] <= d <= q["to"]), "")
    return next((u["stage"] for u in got["undated"] if u["thing"] == name and same(u["what"]) == same(s["what"])), "")


def _clean(got: dict) -> dict:
    said = lambda v: re.sub(r"\s+", " ", str(v or "")).strip()      # noqa: E731
    rows = lambda v, *k: [{q: said(x.get(q)) for q in k} for x in v or [] if isinstance(x, dict)] if isinstance(v, list) else []      # noqa: E731
    along = got.get("along") if isinstance(got.get("along"), dict) else {}
    out = {"stages": rows(got.get("stages"), "name", "about", "from", "to"), "undated": rows(got.get("undated"), "thing", "what", "stage"), "rows": rows(got.get("rows"), "stage", "thing", "does", "done"),
           "along": {"name": said(along.get("name")), "about": said(along.get("about")), "things": [said(x) for x in along.get("things") or []]}}
    for q in out["stages"]:
        q["from"], q["to"] = _day(q["from"]), _day(q["to"])
    return out


def faults(got: dict, things: list[dict], lines: dict) -> list[str]:
    q, out = got["stages"], []
    if not 2 <= len(q) <= 4 or not all(x["name"] and x["from"] and x["to"] and x["from"] <= x["to"] for x in q):
        return ["2 to 4 stages, each with a name, from and to as YYYY-MM-DD"]
    if any(a["to"] >= b["from"] for a, b in zip(q, q[1:], strict=False)):
        out.append("the stages overlap or are not in the order of time")
    know, told, need = {t["name"]: t for t in things}, {(r["stage"], r["thing"]) for r in got["rows"]}, []
    names = {x["name"] for x in q} | {got["along"]["name"]}
    for t in things:
        for s in t["steps"]:
            at = stage_of(s, t["name"], got)
            if not at or at not in names:
                out.append(f"{t['name']}, \"{s['what'][:40]}\" ({when(s) or 'no date'}): in no stage" + (" (its day lies in none)" if s["date"] else ", name its stage in undated"))
            else:
                need.append((at, t["name"]))
    if lost := [k for k in dict.fromkeys(need) if k not in told]:
        out.append("rows: nothing said for " + "; ".join(f"{b} in {a}" for a, b in lost))
    if odd := [k for k in dict.fromkeys(told) if k not in need and all(names)]:
        out.append("rows: no step for " + "; ".join(f"{b} in {a}" for a, b in odd))
    for r in got["rows"]:
        if r["thing"] in know:
            held = DL._figs(" ".join(_around(lines[i]) for s in know[r["thing"]]["steps"] for i in s["src"] if i in lines) + " " + " ".join(s["what"] + s["due"] for s in know[r["thing"]]["steps"]))
            count = {str(k) for k in range(1, len(know[r["thing"]]["steps"]) + 1)}
            if bad := {f for f in DL._figs(r["does"] + " " + r["done"]) if f not in held | count and not DL._yearish(f)}:
                out.append(f"{r['thing']} in {r['stage']}: {', '.join(sorted(bad))} does not stand in its steps")
    return out


def sort_stages(sorted_: dict, lines: dict, request: str, ask, lang: str = "zh", log=lambda t: None) -> tuple[dict | None, list[str]]:
    """(the stages, what is still wrong with them)"""
    days = [s["date"] for t in sorted_["things"] for s in t["steps"] if s["date"]]
    if len(set(days)) < 2:
        return None, ["the plan has too few dates for stages" if lang != "zh" else "计划里的日期太少，分不出阶段"]
    system = STAGE.replace("LANG", "Simplified Chinese" if lang == "zh" else "English").replace("START", min(days)).replace("END", max(days))
    base = f"Request of the person:\n{request}\n\nThings and their steps:\n" + "\n".join(
        f"{t['name']}\n" + "\n".join(f"  - {s['what']} | {s['date'] or s['due'] or 'no date'} | {STATES.get(s['status'], '')}" for s in t["steps"]) for t in sorted_["things"])
    best, bad, more = None, [], ""
    for _ in range(4):
        got = _clean(_obj(ask(system, base + more + "\n\n" + ask_schema.prompt_of("stages"), "stages")))
        new = faults(got, sorted_["things"], lines)
        if best is None or len(new) < len(bad):
            best, bad = got, new
        elif new:
            break                                           # no better than before
        if not bad:
            break
        plain = {**best, "stages": [{**q, "from": str(q["from"] or ""), "to": str(q["to"] or "")} for q in best["stages"]]}
        more = f"\n\nYour last answer:\n{json.dumps(plain, ensure_ascii=False)}\n\nReturn it again, complete, with this put right:\n" + "\n".join(f"- {f}" for f in bad[:20])
        log(f"asking again for the stages: {len(bad)} points")
    if not best["stages"] or bad and bad[0].startswith("2 to 4"):
        return None, bad
    log("stages: " + " / ".join(q["name"] for q in best["stages"]))
    return best, [f for f in bad if not f.startswith("rows: no step")]      # words for a row that is not there stand nowhere


def stray(rows: list[dict], things: list[dict]) -> str:
    """A cell that holds only things of another kind than the other cells of its row. The last row says how things are measured and may name any."""
    kind = {same(t["name"]): t["group"] for t in things}
    for r in rows[:-1]:
        held = [{g for n, g in kind.items() if n in same(c)} for c in r["cells"]]
        every = [g for q in held for g in sorted(q)]
        if not every or not all(held):
            continue
        main = max(dict.fromkeys(every), key=lambda g: (every.count(g), len(set(g) & set(r["name"]))))
        for c, mine in zip(r["cells"], held, strict=True):
            if main not in mine and every.count(main) > 1:
                return f"row {r['name']}: \"{c[:40]}\" is {', '.join(sorted(mine))}, the other cells of the row hold {main}. Say there what of {main} goes on in that stage, and move this to its own kind"
    return ""


def add_page(blob: bytes, got: dict, sorted_: dict, names: list[str], known: str, request: str, ask, lang: str = "zh", log=lambda t: None) -> tuple[bytes, str]:
    """(the deck with the page by time after its last page, "" or why there is none)"""
    from . import same_hand as H
    said, span = [], lambda q: f"{q['from'].isoformat()} {'至' if lang == 'zh' else 'to'} {q['to'].isoformat()[5:]}"      # noqa: E731
    for q in [*got["stages"], got["along"]]:
        rows = [r for r in got["rows"] if r["stage"] == q["name"]]
        said.append(f"{q['name']} {q['about']}" + (f" ({span(q)})" if q.get("from") else " (runs through all stages)") + "\n" + "\n".join(f"  - {r['thing']}：{r['does']}；{r['done']}" for r in rows))
    system = TIME.replace("LANG", "Simplified Chinese" if lang == "zh" else "English").replace("NAMES", "、".join(names))
    d = H.Hand(blob, lang, known + "\n" + "\n".join(said), request)
    base, more, why, held = f"Request of the person:\n{request}\n\nThe stages:\n" + "\n".join(said) + f"\n\nThe deck so far:\n{H.view(d)}", "", "", None
    cols = [{"name": f"{q['name']}：{q['about']}" if q["about"] else q["name"], "when": span(q)} for q in got["stages"]]
    last = len(d.s.pages)
    for _ in range(4):
        try:
            page = _obj(ask(system, base + more + "\n\n" + ask_schema.prompt_of("timepage"), "timepage"))
        except (RuntimeError, ValueError):
            if held is None:
                raise
            break
        rows = [{"name": str(r.get("name") or ""), "cells": [str(c) for c in r["cells"]]} for r in page.get("rows") or [] if isinstance(r, dict) and isinstance(r.get("cells"), list)]
        try:
            whole = same(json.dumps(rows, ensure_ascii=False))
            if lost := [n for n in names if same(n) not in whole]:
                raise H.HandError(f"not on the page: {', '.join(lost)}")
            if hole := [r["name"] for r in rows if any(not c.strip() for c in r["cells"])]:
                raise H.HandError(f"an empty cell in the row {', '.join(hole)}: join it with another kind of work")
            if held is None and (odd := stray(rows, sorted_["things"])):      # asked once: a page that says it otherwise is still a page
                held = {"title": str(page.get("title") or sorted_["title"]), "rows": rows}
                raise H.HandError(odd)
            H.call(d, "page", {"page": last, "do": "add", "title": str(page.get("title") or sorted_["title"]), "columns": cols, "rows": rows})
            log("one page more, by time")
            return d.blob, ""
        except H.HandError as e:
            if str(e) == why:
                break
            why = str(e)
            more = f"\n\nYour last answer:\n{json.dumps({'title': page.get('title'), 'rows': rows}, ensure_ascii=False)}\n\nReturn it again, complete, with this put right:\n- {why}"
    if held:                                                # the page that had one stray cell is better than none
        try:
            H.call(d, "page", {"page": last, "do": "add", "columns": cols, **held})
            return d.blob, ""
        except H.HandError:
            pass
    return blob, why
