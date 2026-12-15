"""Web research for a topic with no data: cited facts and tables become datasets and evidence passages.

    from deck_engine.studio import web_research
    found = web_research.apply(opts, sets, stage)        # opts["web"] = True and a topic; sets gains the tables

One model call (model.ask) asks the model to search the web and reply with JSON:

    {"facts":  [{"claim", "value", "unit", "as_of", "source_title", "source_url"}],
     "tables": [{"name", "columns": [...], "rows": [[...]], "source_url"}]}

Facts become the dataset `web_facts` (one row per fact, its source title and URL in the row) and each table its own
dataset whose label names the page it came from; every fact and table is also an evidence passage ("web: <title>")
the deck cites, so a slide's source line names the page. trace.py then traces every number on a slide to a
researched cell: law 8 holds, numbers come from rows and the rows came from cited pages.

A fact or table without an http(s) source URL is dropped (and counted). Web research needs a provider that can
search: the cli shim (its WebSearch tool; usage reports web_searches) or a provider declared with DECK_STUDIO_WEB=1.
On ascend (the intranet, no web) or any other provider the step says web research is unavailable and the deck is
built without it, never silently. Studio family (law 3): the only model call is model.ask.
"""
from __future__ import annotations

import json
import os
import re
import time

from . import data as D
from . import jsonfix, model, provider

URL = re.compile(r"^https?://[^\s/$.?#][^\s]*$", re.I)
MAX_FACTS, MAX_TABLES, MAX_ROWS = 40, 6, 60

SYSTEM = ("You are a careful research assistant. You search the web, read the pages you cite, and report only what "
          "those pages say. You never invent a figure, a date or a URL.")

PROMPT = """Research this topic on the web for a slide deck. Use your web search tool now; open the pages you cite.

Topic: {topic}
Language of the deck: {lang}

Reply with one JSON object and nothing else:
{{"facts": [{{"claim": "<one sentence, the fact>", "value": <the number as written, or null>, "unit": "<unit or %>",
             "as_of": "<date or period the figure is for>", "source_title": "<page title>", "source_url": "<https://...>"}}],
  "tables": [{{"name": "<short table name>", "columns": ["<column>", ...], "rows": [[<cell>, ...], ...],
              "source_url": "<https://... where the table is>"}}]}}

Rules:
- {n_facts} to 20 facts, the most decision-relevant ones: sizes, growth, shares, prices, dates, rankings.
- Every fact and table names the exact page it came from (source_url). No URL, no fact.
- Numbers as the page writes them, with their unit and period. Prefer recent figures; say the year in as_of.
- Tables only when a page shows a real table or series (2 to 30 rows); cells copied, not computed.
- Public information only."""


class WebUnavailable(Exception):
    """Web research cannot run with this provider. The message is safe to show."""


def can_search() -> tuple[bool, str]:
    """(available, why not). Ascend has no web; the cli shim and providers declared with DECK_STUDIO_WEB=1 search."""
    if not model.available():
        return False, "web research needs a model provider; none is set"
    dest = provider.destination()
    if dest == "ascend":
        return False, "web research is unavailable with the ascend provider (intranet, no web): the deck is built without it"
    if os.environ.get("DECK_STUDIO_WEB") == "1" or "4310" in (os.environ.get("DECK_STUDIO_LLM_BASE_URL") or ""):
        return True, ""
    return False, (f"web research is unavailable with the {dest} provider (it cannot search the web; set DECK_STUDIO_WEB=1 "
                   "only for one that can, such as the cli shim): the deck is built without it")


def research(topic: str, lang: str = "en", n_facts: int = 10, ask=None) -> dict:
    """{facts, tables, rejected, usage, seconds}. Raises WebUnavailable when the provider cannot search, and
    model.ModelError when the call fails."""
    if ask is None:
        ok, why = can_search()
        if not ok:
            raise WebUnavailable(why)
        ask = model.ask
    t0 = time.time()
    text, usage = ask(SYSTEM, PROMPT.format(topic=topic.strip()[:600], lang="Chinese" if lang == "zh" else "English",
                                            n_facts=n_facts), max_tokens=12000)
    usage = usage if isinstance(usage, dict) else {}
    if usage.get("web_searches") == 0:      # the shim counts searches: none means nothing was looked up
        raise WebUnavailable("the model answered without searching the web; no researched facts are used")
    obj = jsonfix.json_from(text)
    facts, tables, rejected = clean(obj)
    return {"topic": topic, "facts": facts, "tables": tables, "rejected": rejected, "usage": usage,
            "seconds": round(time.time() - t0, 1)}


def clean(obj: dict) -> tuple[list[dict], list[dict], int]:
    """Keep facts and tables with an http(s) source URL; cap their number and size."""
    facts, tables, rejected = [], [], 0
    for f in (obj.get("facts") or [])[:MAX_FACTS * 2] if isinstance(obj, dict) else []:
        if not isinstance(f, dict) or not URL.match(str(f.get("source_url") or "").strip()) or not str(f.get("claim") or "").strip():
            rejected += 1
            continue
        facts.append({"claim": str(f["claim"]).strip()[:300], "value": _value(f.get("value")), "unit": str(f.get("unit") or "")[:20],
                      "as_of": str(f.get("as_of") or "")[:40], "source_title": str(f.get("source_title") or "").strip()[:160],
                      "source_url": str(f["source_url"]).strip()[:500]})
    for t in (obj.get("tables") or [])[:MAX_TABLES * 2] if isinstance(obj, dict) else []:
        cols = [str(c).strip()[:60] for c in (t.get("columns") or [])] if isinstance(t, dict) else []
        rows = [r for r in (t.get("rows") or []) if isinstance(r, list) and len(r) == len(cols)] if cols else []
        if not cols or not rows or not URL.match(str(t.get("source_url") or "").strip()):
            rejected += 1
            continue
        tables.append({"name": str(t.get("name") or "table")[:60], "columns": cols, "rows": rows[:MAX_ROWS],
                       "source_url": str(t["source_url"]).strip()[:500]})
    return facts[:MAX_FACTS], tables[:MAX_TABLES], rejected


def _value(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    if v is None:
        return None
    s = str(v).strip()
    n, _ = D._number(s)
    return n if n is not None else s[:40] or None


def _host(url: str) -> str:
    m = re.match(r"https?://([^/]+)", url or "")
    return m.group(1) if m else url


def to_sets(found: dict, taken: set[str]) -> list[dict]:
    """Datasets: web_facts (claim, value, unit, as_of, source, url) and one per table, labelled with its page."""
    out = []
    if found["facts"]:
        rows = [{"claim": f["claim"], "value": f["value"], "unit": f["unit"], "as_of": f["as_of"],
                 "source": f["source_title"] or _host(f["source_url"]), "url": f["source_url"]} for f in found["facts"]]
        out.append(D.finish("web_facts", rows, taken, label="Web facts (each row names its page)"))
        taken.add(out[-1]["name"])
    for t in found["tables"]:
        rows = [{c: v for c, v in zip(t["columns"], r)} for r in t["rows"]]
        try:
            ds = D.finish(t["name"], rows, taken, label=f"{t['name']} (source: {t['source_url']})")
        except D.DataInputError:
            continue
        ds["source_url"] = t["source_url"]
        out.append(ds)
        taken.add(ds["name"])
    return out


def to_notes(found: dict) -> list[dict]:
    """Evidence passages: one note per source page, its facts as lines, so slides cite them and name the page."""
    by: dict[str, list[str]] = {}
    titles: dict[str, str] = {}
    for f in found["facts"]:
        val = "" if f["value"] is None else f" ({f['value']}{(' ' + f['unit']) if f['unit'] else ''}{', ' + f['as_of'] if f['as_of'] else ''})"
        by.setdefault(f["source_url"], []).append(f"{f['claim']}{val}")
        titles[f["source_url"]] = f["source_title"] or _host(f["source_url"])
    for t in found["tables"]:
        lines = [" | ".join(t["columns"])] + [" | ".join(str(c) for c in r) for r in t["rows"]]
        by.setdefault(t["source_url"], []).append(f"Table {t['name']}:\n" + "\n".join(lines))
        titles.setdefault(t["source_url"], _host(t["source_url"]))
    return [{"name": f"web: {titles[u]} ({u})", "kind": "web", "text": "\n".join(lines), "images": []} for u, lines in by.items()]


def apply(opts: dict, sets: list[dict], stage=None, ask=None) -> dict:
    """With opts["web"] and no data: research the topic, add the datasets to `sets` (in place) and the passages to
    the files the deck cites. Returns a report entry {used, facts, tables, rejected, sources, note}; a provider
    that cannot search gives used False and a note the studio shows (never silent)."""
    stage = stage or (lambda *a, **k: None)
    if opts.get("web_result") is not None:
        return opts["web_result"]
    topic = (opts.get("brief") or opts.get("title") or "").strip()
    out = {"used": False, "facts": 0, "tables": 0, "rejected": 0, "sources": [], "note": ""}
    if not topic:
        out["note"] = "web research needs a topic"
    elif sets:
        out["note"] = "the deck has data; web research is for a topic without data"
    else:
        stage("research", "running", "searching the web for the topic")
        try:
            found = research(topic, opts.get("lang") or "en", ask=ask)
        except (WebUnavailable, model.ModelError) as e:
            out["note"] = str(e)
            stage("research", "done", out["note"])
            opts["web_result"] = out
            return out
        new = to_sets(found, {ds["name"] for ds in sets})
        sets.extend(new)
        notes_ = to_notes(found)
        _add_files(opts, notes_)
        urls = list(dict.fromkeys([f["source_url"] for f in found["facts"]] + [t["source_url"] for t in found["tables"]]))
        out.update(used=bool(new), facts=len(found["facts"]), tables=len(found["tables"]), rejected=found["rejected"],
                   sources=urls[:20], usage=found["usage"], seconds=found["seconds"],
                   note=(f"{len(found['facts'])} researched fact(s) and {len(found['tables'])} table(s) from {len(urls)} page(s)"
                         + (f"; {found['rejected']} without a source URL dropped" if found["rejected"] else "")))
        if not opts.get("source") and urls:
            opts["source"] = "Sources: " + "; ".join(_host(u) for u in urls[:3]) + (" and others" if len(urls) > 3 else "")
        stage("research", "done", out["note"])
    opts["web_result"] = out
    return out


def _add_files(opts: dict, notes_: list[dict]) -> None:
    """The passages join the project's files: the prompt shows them with ids, the checker traces quotes and cites."""
    from . import evidence
    read = list(opts.get("notes_read") or []) + notes_
    opts["notes_read"] = read
    led = evidence.Ledger.from_texts([(n["name"], "", n["text"]) for n in read])
    opts["files_text"], opts["files_complete"] = led.for_prompt(evidence.PROMPT_CHARS)
    opts["files_raw"] = ((opts.get("files_raw") or "") + "\n" + "\n".join(n["text"] for n in notes_)).strip()


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="web_research")
    ap.add_argument("topic")
    ap.add_argument("--lang", default="en")
    a = ap.parse_args(argv)
    try:
        print(json.dumps(research(a.topic, a.lang), ensure_ascii=False, indent=1))
    except WebUnavailable as e:
        print(json.dumps({"error": str(e)}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
