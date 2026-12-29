"""Brief + data -> outline -> spec -> bound, checked, repaired, rendered deck.

Two model calls make a deck: the outline (storyline the user can edit) and the spec. Every chart,
table and KPI should bind to a dataset, so its numbers are rows by construction; the figure guard
(trace.py) checks every number the model typed itself. Problems go back to the model in one repair
call (DECK_STUDIO_REPAIRS rounds, default 2). Without a model key the outline and the deck come from
compose.py: the data laid out with no model, nothing invented.
"""
from __future__ import annotations

import copy
import functools
import json
import os
import re
import time

from .. import compose, engine, schema, skills, sources
from . import data as D
from . import budget, content, pages, prompts, defence, dense, evidence, formats, gather, insight, jsonfix, lessons, model, needs, ontology, privacy, trace
from ..layouts import ARCHETYPES, CONTENT

REPAIRS = int(os.environ.get("DECK_STUDIO_REPAIRS", "2"))
MAX_REPAIRS = 4          # the most repair rounds any deck gets
STRONG_FROM = 3          # repair rounds from this one on go to the strong route


def repair_cap(opts: dict) -> int:
    """Repair rounds: DECK_STUDIO_REPAIRS, up to 4; a dense or packed deck gets at least 4 (it has fit and fill to close)."""
    n = REPAIRS if REPAIRS > 2 or opts.get("density") not in ("dense", "packed") else MAX_REPAIRS
    return max(0, min(MAX_REPAIRS, n))


def quality(res: dict) -> tuple:
    """Smaller is better: fails first, then the dense score (higher is better), then the score."""
    if res.get("stage") != "checked":
        return (10 ** 6, 0.0, 0.0)
    rep = res.get("report") or {}
    d = (rep.get("dense") or {}).get("score")
    return (rep.get("fails", 0), -(d if d is not None else 0.0), -float(rep.get("score") or 0))
CJK = re.compile(r"[㐀-鿿]")
STUDIO_KEYS = sources.KEYS | {"upload"}


class BuildError(Exception):
    """A deck could not be made. The message is safe to show."""


def lang_of(text: str) -> str:
    t = str(text or "")
    return "zh" if t and len(CJK.findall(t)) > len(t) * 0.15 else "en"


def system_prompt() -> str:
    return skills.prompt("deck")


BINDING = """## Binding to the data (do this: it keeps every number exact)
Every dataset above is available by its name. Bind blocks instead of typing numbers:
- chart: {"type": "chart", "chart": "column", "data": "<dataset>", "x": "<label column>", "y": ["<numeric column>", ...], "names": {"<column>": "<legend label>"}}
  scatter / bubble: {"type": "chart", "chart": "scatter", "data": "<dataset>", "label": "<column>", "x": "<column>", "y": "<column>", "size": "<column, bubble only>"}
  Keep chart options (title, unit, highlight, takeaway, labels, legend, decimals) on the block as usual.
- table: {"type": "table", "data": "<dataset>", "columns": [{"key": "<column>", "label": "...", "format": "num", "decimals": 0}], "total": {...}}
  All rows of the dataset are shown, so bind a table to a derived dataset with sort and top (at most 10 rows).
- kpis: {"type": "kpis", "data": "<dataset>", "row": 0, "items": [{"label": "...", "field": "<column>", "unit": "%", "format": ",.1f"}]}
- text anywhere (titles, messages, takeaways, bullets, callouts): "{{<dataset>.<column>}}" is row 0, "{{<dataset>[2].<column>}}" row 2,
  "{{<dataset>.#}}" the row count, "{{<dataset>.<column>:,.1f}}" with a Python format spec.
Derived datasets go in the spec's top-level "data" object, computed by the engine from the full rows:
  "data": {"<new name>": {"from": "upload", "upload": "<dataset>", "derive": {"<out>": "op:a:b"}, "filter": {"<column>": "value" | ["a", "b"] | {"gt": 0}},
           "group_by": "<column>" | ["<a>", "<b>"], "agg": {"<out>": "sum:<column>" | "avg:<column>" | "min:<column>" | "max:<column>" | "count"},
           "derive_after": {"<out>": "op:a:b"}, "select": ["..."], "sort": "-<column>", "top": 8}}
  op is add | sub | mul | div | pct (a / b * 100); a and b are columns or numbers. agg without group_by gives one total row.
  Steps run in that order. Names are letters, digits and _ (start with a letter).
Figures you type yourself (prefer {{...}} references) must be a cell, or a column total, mean, minimum or maximum,
a group total, a difference, ratio, percentage change or share of cells, written at the precision the data has
or plainly rounded (12.43 -> 12.4, 1,234,567 -> 1.23m). Never a number that is not in the data or the brief:
the studio checks every figure and returns the ones it cannot trace.
A column whose name states a scale (orders_k, revenue_m, 骑行次数_万) counts in that scale: write its figures with
the unit (812k orders, 371万次), also in a {{...}} reference ("{{monthly.骑行次数_万}}万次"), since 371 alone reads as 371."""

OUTLINE = """Plan the storyline only, not the slides' design. Reply with one JSON object and nothing else:
{"title": "<deck title: the answer in a few words>", "answer": "<the one-sentence answer to the brief, with its key figure>",
 "slides": [{"kicker": "<section label>", "layout": "<cover | dashboard | auto | statement | chart_drivers | table | panels | closing | ...>",
             "title": "<the claim this slide proves, with its figure>", "message": "<so-what in one sentence>",
             "evidence": "<what proves it: dataset, columns, chart or table kind, derived totals>"}]}
Rules: answer first (slide 2 is the summary), one claim per slide, every figure from the data, end on the decision or ask
(closing with owner and date per action when the brief allows). Titles alone must tell the story."""


def _opts_parts(o: dict, sets: list[dict], plan: dict | None = None, trim: bool = False, skip: tuple = ()) -> list[prompts.Part]:
    """What a call tells the model about the job, as sized parts (prompts.guard cuts the low priority ones when a call is
    over its target). `trim` is the writer's form: a long table goes in as its columns and a sample, the budgets only for
    the block kinds the storyline uses."""
    P = prompts.Part
    lang = o.get("lang") or lang_of(o.get("brief", ""))
    n = o.get("slides") or ""
    dense_deck = o.get("density") in ("dense", "packed")
    kinds = budget.kinds_for(plan) if (trim and plan) else None
    head = (f"## Brief\n{o.get('brief', '').strip() or '(no words: tell the story the data supports)'}\n\n"
            f"Audience: {o.get('audience') or 'management'}. Language: {'Chinese (zh)' if lang == 'zh' else 'English (en)'}. "
            f"Pack: {o.get('pack') or 'huawei-red'}. Density: {o.get('density') or 'dense'}. "
            + (f"Slides: about {n}, cover and closing included. " if n else "")
            + (f"Deck title suggested: \"{o['title']}\". " if o.get("title") else "")
            + (f"Source line for slides with numbers: \"{o['source']}\". " if o.get("source") else ""))
    parts = [P("brief", head, 1)]
    for name, text, prio in (("format guide", formats.guide_text(o.get("format"), bool(o.get("notes"))), 3),
                             ("answers", o.get("answers") or "", 2),
                             ("dense guide", dense.guide(o["density"]) if dense_deck else "", 5),
                             ("budgets", budget.guide(o, lang, kinds) if dense_deck else "", 4),
                             ("reference", _reference_text(o.get("reference")), 3),
                             ("learned", o.get("learned") or "", 6),
                             ("needs", needs.prompt_text(o.get("needs_result")), 3),
                             ("privacy", _privacy_text(sets, o.get("files_private")), 2)):
        if text and name not in skip:
            parts.append(P(name, text, prio))
    if sets:
        full = D.for_prompt(sets, full_rows=12) if trim else D.for_prompt(sets)
        short = D.for_prompt(sets, full_rows=0, sample=3) if trim else None
        parts.append(P("data", f"## Data\n{full}", 3, short=f"## Data\n{short}" if short else None))
    else:
        parts.append(P("data", "## Data\n(no tables uploaded: use only figures the brief and the files give)", 3))
    resources = gather.note(o.get("brief", ""))
    if resources:
        parts.append(P("resources", resources, 4))
    if o.get("files_text"):
        parts.append(P("files", f"{FILES_RULE}\n\n{o['files_text']}", 3))
    return parts


def _opts_text(o: dict, sets: list[dict]) -> str:
    return "\n\n".join(p.text for p in _opts_parts(o, sets) if p.text)


FILES_RULE = """## The user's files (documents, notes, pictures read by OCR)
Use them as evidence: facts, dates, results, lessons, quotes. They are cut into passages, each with an id in brackets
([E12 | file, page, section]). Every slide that uses a fact, date, quote or figure from a file lists those passage ids
in a slide-level "cite": ["E12", "E14"] and names the file in its `source` line (e.g. "Source: weekly report, week 3").
A figure written in a file may be repeated exactly as written. A quote in quotation marks must be the passage's own
words: the checker compares it character by character and fails one no file holds. Counts and rates you can bind from
a table must still be bound. Never invent a figure no table or file holds.
When the passages shown are not all of the files (a catalogue says so), fetch before you write: search_files with
several queries at once (one per claim you need to prove), then read_passages for the ones you will cite; a section in
the catalogue can be read by its ids. list_quotes gives every quotation in the files with its id. query_table gives
exact filters, groups and totals over every row of a dataset; bind what you show through the spec's data section."""


def _reference_text(ref: dict | None) -> str:
    if not ref:
        return ""
    out = ["## Reference slides to mirror (structure and density, never logos or company names)"]
    if ref.get("summary"):
        out.append(ref["summary"])
    if ref.get("slide_types"):
        out.append("Slide types in order: " + ", ".join(ref["slide_types"]) + ". Follow this order where the story allows.")
    out += [f"- {p}" for p in ref.get("patterns") or []]
    return "\n".join(out)


def _privacy_text(sets: list[dict], extra: list[dict] | None = None) -> str:
    kinds = sorted({p["kind"] for ds in sets for p in ds.get("private") or []} | {p["kind"] for p in extra or []})
    if not kinds:
        return ""
    return (f"## Personal data\nThe uploads hold {', '.join(kinds)}. Never print identifiers (shown masked in the data) on a slide; "
            "the checker fails any slide that does. Refer to people by role unless the brief names them.")


def role(o: dict, name: str = "write") -> dict:
    r = (o.get("roles") or {}).get(name) or {}
    return {"model": r.get("model"), "effort": r.get("effort")}


def _outline_text(outline: dict | None) -> str:
    if not outline or not outline.get("slides"):
        return ""
    rows = [f"{i + 1}. [{s.get('layout', 'auto')}] {s.get('kicker', '')} | {s.get('title', '')}"
            + (f" | message: {s['message']}" if s.get("message") else "")
            + (f" | evidence: {s['evidence']}" if s.get("evidence") else "")
            for i, s in enumerate(outline["slides"])]
    return ("## Storyline (approved by the user: keep these claims and this order; improve wording only where a figure is wrong)\n"
            f"Deck title: {outline.get('title', '')}\nAnswer: {outline.get('answer', '')}\n" + "\n".join(rows))


# ---------------------------------------------------------------- needs

def needs_gate(opts: dict, sets: list[dict], use_model: bool = True) -> dict | None:
    """Understand the use case before generating (needs.py). None when the brief is a plain deck (no use case is sure),
    else what the document needs, what the user gave and what is missing; also stored in opts["needs_result"] for the
    prompt. opts["usecase"] forces a use case, opts["needs"] == "off" skips the check, opts["needs_answers"] holds the
    user's replies per section (they count as given, and as figures the user typed)."""
    if opts.get("needs") == "off":
        return None
    files = [{"name": m.get("name", ""), "text": m.get("text", ""), "kind": m.get("kind")} for m in opts.get("notes_read") or []]
    answers = {k: v for k, v in (opts.get("needs_answers") or {}).items() if str(v).strip()}
    uid = opts.get("usecase")
    if not uid:
        cl = needs.classify(opts.get("brief", ""), files, use_model=use_model and model.available())
        if not cl["sure"]:
            return None
        uid = cl["id"]
    res = needs.check(uid, opts.get("brief", ""), files, sets, kb_matches=opts.get("kb_matches"), answers=answers,
                      lang=opts.get("lang") or None, writer=use_model and model.available())
    if not res.get("usecase"):
        return None
    if answers and not opts.get("_needs_answers_added"):
        opts["answers"] = ((opts.get("answers") or "") + "\n" + "\n".join(str(v) for v in answers.values())).strip()
        opts["_needs_answers_added"] = True
    opts["needs_result"] = res
    return res


def with_placeholders(spec: dict, res: dict | None, opts: dict, sets: list[dict], notes: list[str]) -> tuple[dict, dict | None]:
    """The gaps only the user can fill become ONE checklist slide, never made-up content and never a page per gap. The
    report says the deck is incomplete (needs_missing, one warn). Returns (spec, a fresh check when the slide was added)."""
    if not res:
        return spec, None
    spec, added = needs.ensure_checklist(spec, res)
    if not added:
        return spec, None
    notes.append(f"checklist slide added for: {', '.join(added)}; the deck is incomplete until they are supplied")
    again = problems(spec, opts, sets)
    if again["stage"] == "checked":
        mark_needs_missing(again["report"], needs.needs_missing(res))
    return spec, again


def mark_needs_missing(rep: dict, items: list[dict]) -> None:
    """The report keeps the list and carries one warn, so an incomplete deck is never shipped silently."""
    rep["needs_missing"] = items
    rep.setdefault("deck_issues", []).append({"rule": "needs_missing", "severity": "warn",
                                              "msg": f"{len(items)} item(s) still needed from the user; see the checklist slide"})
    rep["warns"] = rep.get("warns", 0) + 1
    if rep.get("score") is not None:
        rep["score"] = round(max(0, rep["score"] - 3), 1)   # the critic's price of a deck warn


# ---------------------------------------------------------------- outline

def web(opts: dict, sets: list[dict], stage=None) -> dict | None:
    """opts["web"] and a topic without data: research the web first (web_research.py). `sets` gains the researched
    tables in place and the cited pages join the files; a provider that cannot search says so in the notes.
    Public supporting facts (web_facts) join as dataset web_facts when the lane allows web."""
    found = None
    if opts.get("web"):
        from . import web_research
        found = web_research.apply(opts, sets, stage)
    from . import web_facts
    topic = str(opts.get("web_topic") or (opts.get("topic") if opts.get("web") else "") or "").strip()
    ok, _why = web_facts.allow_web()
    if ok and topic:
        try:
            got = web_facts.lookup([topic], http_get=opts.get("_http_get"))
        except web_facts.QueryRefused:
            got = None
        if got and got.get("facts"):
            bag = web_facts.Session(http_get=opts.get("_http_get"))
            bag.facts = list(got["facts"])
            bag.absorb(sets)
            note = f"{len(got['facts'])} cited web fact(s)"
            extra = {"note": ((found or {}).get("note") + "; " if found and found.get("note") else "") + note,
                     "web_facts": len(got["facts"])}
            found = {**(found or {}), **extra}
    return found


def outline(opts: dict, sets: list[dict], progress=None) -> tuple[dict, dict]:
    """(outline, usage). Without a model key the outline is one slide per dataset."""
    web(opts, sets)
    needs_gate(opts, sets, use_model=model.available())
    if not model.available():
        return _compose_outline(opts, sets), {"model": None}
    parts = [prompts.Part(x.name, x.text, x.prio, x.group, x.short) for x in prompts.outline_system(opts)] + \
        [prompts.Part("outline task", OUTLINE, 1)] + _opts_parts(opts, sets, trim=True, skip=("dense guide", "budgets", "learned"))
    parts, cuts = prompts.guard(parts, prompts.WRITER_TOKENS)
    system, user = prompts.assemble(parts)
    prompts.expect("outline", parts, cuts)
    text, usage = model.ask(system, user, max_tokens=16000,
                            model=role(opts)["model"], effort=os.environ.get("DECK_STUDIO_OUTLINE_EFFORT", "medium"),
                            progress=progress)
    prompts.flush_pending()
    out = jsonfix.json_from(text)
    slides = [s for s in out.get("slides") or [] if isinstance(s, dict) and s.get("title")]
    if not slides:
        raise model.ModelError("the model returned an outline with no slides")
    keep = ("kicker", "layout", "title", "message", "evidence")
    return {"title": str(out.get("title") or ""), "answer": str(out.get("answer") or ""),
            "slides": [dict({k: str(s.get(k) or "") for k in keep}, model_layout=str(s.get("layout") or ""))   # pages.deal re-deals these
                       for s in slides[:40]]}, usage


def _compose_outline(opts: dict, sets: list[dict]) -> dict:
    """No model: one claim per table, read off the data (insight.py), so the storyline is findings, not file names."""
    lang = opts.get("lang") or lang_of(opts.get("brief", ""))
    title = brief_title(opts.get("brief")) or ("数据汇报" if lang == "zh" else "What the data says")
    slides = [{"kicker": "", "layout": "cover", "title": title, "message": "", "evidence": ""}]
    for ds in sets:
        ins = insight.read(ds, lang)
        slides.append({"kicker": "", "layout": "auto", "title": ins["title"] or _label(ds), "message": ins["message"],
                       "evidence": ds["name"]})
    slides.append({"kicker": "", "layout": "closing", "title": "需要决策的事项与下一步" if lang == "zh" else "Decisions and next steps",
                   "message": "", "evidence": ""})
    return {"title": title, "answer": "", "slides": slides}


def _label(ds: dict) -> str:
    return re.sub(r"\.(csv|tsv|txt|json|xlsx|xlsm)$", "", ds["label"], flags=re.I)


def _first_line(s) -> str:
    return next((ln.strip() for ln in str(s or "").splitlines() if ln.strip()), "")[:120]


def brief_title(s) -> str:
    """A deck title from the brief with no model: the part before a colon or the first sentence,
    cut at a word (or, in Chinese, at a clause), never mid-word."""
    t = _first_line(s)
    head = re.split(r"[:：]", t, maxsplit=1)[0].strip()
    if 8 <= len(head) < len(t):
        t = head
    else:
        t = re.split(r"(?<=[.?!。？！])\s*", t, maxsplit=1)[0].strip()
    limit = 40 if CJK.search(t) else 80
    if len(t) > limit:
        cut = max(t.rfind(ch, 0, limit) for ch in (" ", "，", "、", ","))
        t = t[:cut if cut > limit // 3 else limit].rstrip(" ,，、")
    # a bracket the cut left open goes, with what is inside it
    for o, c in (("(", ")"), ("（", "）")):
        if t.count(o) > t.count(c) and t.rfind(o) > len(t) // 3:
            t = t[:t.rfind(o)].rstrip(" ,，、")
    return t


# ---------------------------------------------------------------- binding and checks

def prepare(spec: dict, opts: dict, sets: list[dict]) -> dict:
    """Studio options win over the model's style; every uploaded dataset is bindable by name."""
    spec = copy.deepcopy(spec)
    spec["kind"] = "deck"
    st = spec.setdefault("style", {})
    st.setdefault("variety", True)      # a deck made now: the seed picks from every page shape of its pack (style.resolve)
    for k in ("pack", "density", "seed", "accent"):
        if opts.get(k) not in (None, ""):
            st[k] = opts[k]
    look = opts.get("look") if isinstance(opts.get("look"), dict) else {}
    for k in ("title_style", "card", "margin", "palette", "icon_style", "msg_style", "callout_style", "bg_tone", "chart_style", "interlude", "title_align"):      # an art direction (the battle's variety)
        if look.get(k) not in (None, ""):
            st[k] = look[k]
    if look.get("cover"):
        for sl in spec.get("slides") or []:
            if isinstance(sl, dict) and sl.get("layout") == "cover":
                v = sl["variant"] if isinstance(sl.get("variant"), dict) else {}
                sl["variant"] = {**v, "cover": look["cover"]}
    meta = spec.setdefault("meta", {})
    meta.setdefault("lang", opts.get("lang") or lang_of(opts.get("brief", "")))
    if opts.get("source"):
        meta.setdefault("source", opts["source"])
    return pages.apply_chrome(spec, opts.get("_pages"))     # the dealt page plan decides which page keeps its bar and band


def data_defs(spec: dict, sets: list[dict]) -> dict:
    """The spec's data section with uploads put in place: {"from": "upload", "upload": name} -> inline rows."""
    by = {ds["name"]: ds for ds in sets}
    defs, errs = {}, []
    for name, d in (spec.get("data") or {}).items():
        if not isinstance(d, dict):
            errs.append(f"data.{name}: an object with from: upload")
            continue
        extra = sorted(set(d) - STUDIO_KEYS)
        if extra:
            errs.append(f"data.{name}: unknown field(s) {extra}")
            continue
        if d.get("from") == "upload" or (d.get("from") in (None, "rows") and d.get("upload")):
            src = d.get("upload")
            if src not in by:
                errs.append(f"data.{name}.upload: no dataset '{src}' (have {sorted(by)})")
                continue
            defs[name] = {**{k: v for k, v in d.items() if k not in ("from", "upload")}, "from": "rows",
                          "rows": copy.deepcopy(by[src]["rows"])}
        elif d.get("from") == "rows" and isinstance(d.get("rows"), list):
            errs.append(f"data.{name}: typed rows are not allowed in the studio; derive from an uploaded dataset")
        else:
            errs.append(f"data.{name}.from: the studio binds uploaded datasets only (from: upload)")
    if errs:
        raise sources.DataError(errs)
    used = _used_names(spec)
    for ds in sets:   # uploads bound by name; only those the spec uses (the engine takes 20 datasets at most)
        if ds["name"] in used:
            defs.setdefault(ds["name"], {"from": "rows", "rows": copy.deepcopy(ds["rows"])})
    return defs


def _used_names(spec: dict) -> set[str]:
    """Dataset names a spec refers to: a block's data, a {{name...}} in text, a spark's data."""
    text = json.dumps(spec.get("slides") or spec.get("body") or [], ensure_ascii=False)
    names = {m.group(1) for m in sources.REF.finditer(text)}
    names |= set(re.findall(r'"data":\s*"([A-Za-z_][A-Za-z0-9_-]*)"', text))
    return names


def bind(spec: dict, sets: list[dict]) -> tuple[dict, dict, list]:
    """(bound spec, all datasets incl. derived, provenance). Raises sources.DataError."""
    if not sets and not spec.get("data"):
        s = copy.deepcopy(spec)
        s.pop("data", None)
        return s, {}, []
    defs = data_defs(spec, sets)
    s = copy.deepcopy(spec)
    s["data"] = defs
    all_sets, _ = sources.load(defs)
    bound, prov = sources.resolve(s)
    for p in prov:
        up = next((ds for ds in sets if ds["name"] == p["name"]), None)
        p["origin"] = f"upload:{up['label']}" if up else "derived"
        if not up:
            src = (spec.get("data") or {}).get(p["name"], {}).get("upload")
            if src:
                p["origin"] = f"derived from {src}"
    return bound, all_sets, prov


def ledger_of(opts: dict) -> evidence.Ledger | None:
    """The passages of the project's files (the same ids the prompt showed), or None with no files."""
    read = opts.get("notes_read") or []
    if not read:
        return None
    return _ledger(tuple((n.get("name", ""), n.get("text", "")) for n in read))


@functools.lru_cache(maxsize=8)
def _ledger(files: tuple) -> evidence.Ledger:
    return evidence.Ledger.from_texts([(name, "", text) for name, text in files])


def problems(spec: dict, opts: dict, sets: list[dict]) -> dict:
    """Bind and check without rendering images. {stage, errors|report, bound, untraced, prov}."""
    # schema runs on the spec as the renderer will see it, so binding comes first
    try:
        bound, all_sets, prov = bind(spec, sets)
    except sources.DataError as e:
        return {"stage": "data", "errors": e.errors}
    errs = schema.validate(bound)
    if errs:
        return {"stage": "spec", "errors": errs}
    left = sorted({m.group(0) for m in re.finditer(r"\{\{[^{}]*\}\}", json.dumps(bound, ensure_ascii=False))})
    if left:
        return {"stage": "data", "errors": [f"unresolved reference {x}" for x in left[:20]]}
    led = ledger_of(opts)
    evidence.name_sources(bound, led)
    pool = {**{ds["name"]: ds["rows"] for ds in sets}, **all_sets}   # every upload counts, bound or not
    given = opts.get("brief", "") + "\n" + opts.get("audience", "") + "\n" + (opts.get("answers") or "")
    untraced = trace.check(bound, pool, given + "\n" + (opts.get("files_raw") or "") + "\n" + _cells_text(sets))
    # a figure from a column counted in 万 or k, written bare (the cells are not free here: they are the point)
    untraced += [dict(u, rule="unit") for u in trace.units(bound, pool, given)]
    leaks = privacy.leaks(bound, [p for ds in sets for p in ds.get("private") or []] + list(opts.get("files_private") or []))
    try:
        rep = engine.render(bound, formats=("html",))["report"]
    except engine.SpecError as e:
        return {"stage": "spec", "errors": e.errors}
    add_untraced(rep, untraced)
    add_leaks(rep, leaks)
    found = content.check(bound, opts, sets)
    content.apply(rep, found)
    pages.check(rep, bound)
    ev = evidence_of(bound, led, pool, given + "\n" + _cells_text(sets), opts.get("research"))
    add_evidence(rep, ev)
    if opts.get("density") in ("dense", "packed"):
        # dense checklist: with a model writing, fails with fixes for the repair loop and the score scaled by the pages
        # passing; laid out with no model (templates, compose) nobody can repair, so they are warns
        dense.apply(rep, bound, opts["density"], "fail" if opts.get("_writer") == "model" else "warn")
    evidence.speaker_notes(bound, led)
    return {"stage": "checked", "report": rep, "bound": bound, "untraced": untraced, "prov": prov, "leaks": leaks,
            "content": found, "evidence": ev}


def evidence_of(bound: dict, led, pool: dict, given: str, research: list | None) -> dict | None:
    """The citation check and what the evidence panel shows: cited passages, each slide's cites, issues and
    grounding, and the research trace (what the model searched, read and queried)."""
    if not led and not research:
        return None
    ev = evidence.check(bound, led, pool, given) if led else {"slides": [], "grounded": None, "cited": []}
    return {"grounded": ev["grounded"], "passages_total": len(led) if led else 0,
            "slides": [{"i": e["i"], "cites": e["cites"], "grounded": e["grounded"], "issues": e["issues"],
                        "suggest": e.get("suggest") or [], "focus": e.get("focus") or {}} for e in ev["slides"]],
            "passages": evidence.passages_json(led, ev["cited"]), "research": list(research or [])}


def linked(spec: dict, res: dict, opts: dict, sets: list[dict]) -> tuple[dict, dict]:
    """The passages a slide rests on but does not cite (found by the check) are added to its cites, and the
    spec is checked again; kept only when that adds no fail."""
    if res.get("stage") != "checked" or not res.get("evidence"):
        return spec, res
    s2 = copy.deepcopy(spec)
    if not evidence.autocite(s2, res["evidence"]):
        return spec, res
    r2 = problems(s2, opts, sets)
    if r2["stage"] == "checked" and r2["report"].get("fails", 0) <= res["report"].get("fails", 0):
        return s2, r2
    return spec, res


def add_evidence(rep: dict, ev: dict | None) -> None:
    """Citation problems join each slide's issues and count in the report; the report carries the evidence."""
    if not ev:
        return
    by_slide = {s["i"]: s for s in rep.get("slides") or []}
    for e in ev["slides"]:
        s = by_slide.get(e["i"])
        if s is None:
            continue
        for x in e["issues"]:
            s.setdefault("issues", []).append(x)
            key = "fails" if x["severity"] == "fail" else "warns"
            rep[key] = rep.get(key, 0) + 1
            if x["severity"] == "fail":
                rep["ok"] = False
    rep["evidence"] = ev


def add_leaks(rep: dict, leaks: list[dict]) -> None:
    """Personal values on slides: identifiers fail, names warn."""
    by_slide = {s["i"]: s for s in rep.get("slides") or []}
    for x in leaks:
        s = by_slide.get(x["slide"])
        if s is None:
            continue
        s.setdefault("issues", []).append({"rule": "sensitive", "severity": x["severity"],
                                           "msg": f"prints a {x['kind']} from the uploads ({x['masked']})"})
        key = "fails" if x["severity"] == "fail" else "warns"
        rep[key] = rep.get(key, 0) + 1
        if x["severity"] == "fail":
            rep["ok"] = False
    rep["leaks"] = leaks


def add_untraced(rep: dict, untraced: list[dict]) -> None:
    by_slide = {s["i"]: s for s in rep.get("slides") or []}
    for u in untraced:
        s = by_slide.get(u["slide"])
        if s is None:
            continue
        rule = u.get("rule") or "untraced"
        if rule == "ungrounded":
            msg = u.get("text")
        elif rule == "unit":
            msg = (f"{u['figure']} comes from {u['column']}, counted in {u['scale']}, but shows no unit "
                   f"(at {u['path']}); write {u['write']}")
        else:
            msg = f"{u['figure']} is not in the data (at {u['path']})"
        s.setdefault("issues", []).append({"rule": rule, "severity": "fail", "msg": msg})
        rep["fails"] = rep.get("fails", 0) + 1
    if untraced:
        rep["ok"] = False
    rep["untraced"] = untraced


def repair_lines(res: dict, opts: dict | None = None) -> list[str]:
    if res["stage"] in ("data", "spec"):
        return [f"{res['stage']} error: {e}" for e in res["errors"]]
    lines = []
    for u in res.get("untraced") or []:
        if u.get("rule") == "unit":
            lines.append(f"fail slide {u['slide'] + 1} (unit): {u['figure']} in {u['path']} comes from the column "
                         f"{u['column']}, which counts in {u['scale']}; written bare it reads as a different number. "
                         f"Fix: write {u['write']}, or name the unit in the same sentence.")
            continue
        lines.append(f"fail slide {u['slide'] + 1} (untraced): the figure {u['figure']} in {u['path']} is not in the data. "
                     "Fix: bind the block or use a {{dataset.column}} reference, or use a figure the data shows.")
    for x in res.get("leaks") or []:
        lines.append(f"{x['severity']} slide {x['slide'] + 1} (sensitive): it prints a {x['kind']} from the uploads. "
                     "Fix: remove it; refer to the person or account by role.")
    lines += [x for x in skills.repair_notes(res["report"], warns=True, spec=res.get("bound")) if "(untraced)" not in x and "(sensitive)" not in x and "(unit)" not in x]
    if opts and opts.get("density") in ("dense", "packed"):
        lines = budget.prioritise(lines, res, opts)       # fit before fill, with the exact budget of each box
    return lines


def first_fails(res: dict) -> list[dict]:
    """The fail rules of one check result, flattened for lessons.record."""
    if res.get("stage") in ("data", "spec"):
        return [{"rule": res["stage"], "severity": "fail", "msg": e} for e in res.get("errors") or []]
    out = [{"rule": "untraced", "severity": "fail", "msg": f"figure {u.get('figure')} not in the data"} for u in res.get("untraced") or []]
    for s in (res.get("report") or {}).get("slides") or []:
        out += [x for x in s.get("issues") or [] if x.get("severity") == "fail"]
    return out


THIN = ("page_repeat", "coverage", "thin", "empty_area", "sparse", "information")   # a page that says too little or stands half empty
CITES = ("cite_missing", "cite")   # file evidence used but not cited: sent back in the first round with the thin pages


def thin_pages(res: dict) -> int:
    rep = res.get("report") or {}
    return sum(1 for s in rep.get("slides") or [] for x in s.get("issues") or [] if x.get("rule") in THIN + CITES)


def research_for(opts: dict, sets: list[dict]) -> evidence.Research:
    """The tools one deck call may use: passage search when the prompt could not hold every passage,
    exact table queries whenever there are tables, plus web_facts and workspace tools (agent_kit.Kit)."""
    led = ledger_of(opts)
    research = evidence.Research(led if led and not opts.get("files_complete", True) else None, sets)
    from .agent_kit import Kit
    opts["_kit"] = Kit(research, workspace=opts.get("workspace"), http_get=opts.get("_http_get"))
    opts["_sets"] = sets
    return research


def _ask(opts: dict, prompt: str, research: evidence.Research | None, stage, progress, repair: int = 0, system: str | None = None,
         parts: list | None = None, cuts: list | None = None):
    """One model call. A repair round reports on the check stage, so the write stage stays done."""
    key = "check" if repair else "write"
    if repair and progress:
        last = [0.0]

        def progress(chars):
            if time.time() - last[0] > 0.4:
                last[0] = time.time()
                stage("check", "running", f"repair {repair}: writing {chars:,} characters")
    kit = opts.get("_kit")
    tools = kit.tools() if kit is not None else (research.tools() if research else [])
    if repair >= STRONG_FROM:   # the fast model's own repairs did not do it: later rounds on the strong route (as the App lane)
        from . import harness
        with harness.route("strong"):
            return _ask_on(opts, prompt, research, stage, progress, repair, key, tools, system, parts, cuts)
    return _ask_on(opts, prompt, research, stage, progress, repair, key, tools, system, parts, cuts)


def _ask_on(opts, prompt, research, stage, progress, repair, key, tools, system=None, parts=None, cuts=None):
    system = system if system is not None else system_prompt()
    if parts is not None:
        prompts.expect("repair" if repair else "write", parts, cuts or [])
    try:
        return _ask_call(opts, prompt, research, stage, progress, repair, key, tools, system)
    finally:
        prompts.flush_pending()


def _ask_call(opts, prompt, research, stage, progress, repair, key, tools, system):
    if not tools:
        return _said_fallback(model.ask(system, prompt, progress=progress, **role(opts)), stage, key)

    def on_tool(name, inp):
        stage(key, "running", (f"repair {repair}: " if repair else "") + _tool_line(name, inp))

    kit = opts.get("_kit")
    runner = kit.run if kit is not None else research.run

    def run_tool(name, inp):
        text, err = runner(name, inp)
        if kit is not None and opts.get("_sets") is not None:
            kit.absorb_sets(opts["_sets"])
        return text, err

    text, u = model.ask(system, prompt, progress=progress, tools=tools, run_tool=run_tool, on_tool=on_tool,
                        max_turns=evidence.MAX_TURNS, **role(opts))
    trace = list(research.trace if research is not None else [])
    if kit is not None:
        trace.extend(kit.web.trace)
    opts["research"] = trace
    return _said_fallback((text, u), stage, key)


def _said_fallback(answer, stage, key):
    """A model that fell back to the next one in the chain says so on the stage line (never silent)."""
    fell = (answer[1] or {}).get("fallback_from") if isinstance(answer[1], dict) else None
    if fell:
        stage(key, "running", f"{answer[1].get('model')} answered after: " + "; ".join(fell)[:300])
    return answer


def fallback_notes(usage: list[dict]) -> list[str]:
    return [f"written by {u.get('model')} after: " + "; ".join(u["fallback_from"])[:300]
            for u in usage if isinstance(u, dict) and u.get("fallback_from")]


def _tool_line(name: str, inp) -> str:
    inp = inp if isinstance(inp, dict) else {}
    if name == "search_files":
        qs = [q for q in inp.get("queries") or [] if isinstance(q, str)]
        return "searching your files: " + "; ".join(f"'{q[:40]}'" for q in qs[:3]) + (f" and {len(qs) - 3} more" if len(qs) > 3 else "")
    if name == "read_passages":
        return "reading passages " + ", ".join(str(x) for x in (inp.get("ids") or [])[:6])
    if name == "query_table":
        return f"querying {inp.get('dataset', '?')} over all its rows"
    if name == "list_quotes":
        return "listing the quotations in your files"
    if name == "web_search":
        return "searching the public web: " + str(inp.get("query") or "")[:60]
    if name == "web_fetch":
        return "reading a public page"
    if name == "cite_web_fact":
        return "citing a web fact for the deck"
    if name == "read_file":
        return "reading " + str(inp.get("path") or "")[:60]
    if name == "view_image":
        return "viewing image " + str(inp.get("path") or "")[:60]
    return name


def _score(res: dict) -> float:
    return float((res.get("report") or {}).get("score") or 0)


def needs_repair(res: dict, thin: bool = False) -> bool:
    """Fails always go back to the model. With `thin`, so do half-empty or thin pages: a clean report on
    a deck of empty panels is not the deck the user asked for."""
    if res["stage"] != "checked":
        return True
    return res["report"].get("fails", 0) > 0 or (thin and thin_pages(res) > 0)


# ---------------------------------------------------------------- the spec

PATCH_REPAIRS = os.environ.get("DECK_STUDIO_PATCH_REPAIRS", "1") != "0"


def repair_parts(opts, sets, plan, spec, res, lines, idx, fetched, tail, base_parts, ref="") -> list:
    """What a repair call sends. When the failing slides are known (idx): the output rule and the fields of their blocks, the
    rules that fired, the deck as one line per slide, the failing slides as written, the repair lines with their budgets;
    the model answers with patches for those slides. Otherwise (data or spec errors, most of the deck failing) the whole deck."""
    U = prompts.Part
    lang = opts.get("lang") or lang_of(opts.get("brief", ""))
    if idx is None:
        parts = [x for x in base_parts if x.group == "system" or x.name in ("brief", "storyline", "binding", "data", "files", "privacy", "needs")]
        parts += [U("previous spec", f"## Your previous spec\n{json.dumps(spec, ensure_ascii=False)}", 2),
                  U("repair lines", "## Problems the checker found\n" + "\n".join(f"- {x}" for x in lines[:60]), 1)]
        if fetched:
            parts.append(U("fetched passages", fetched, 3))
        parts.append(U("repair task", tail.strip(), 1))
        return parts
    hit = set(re.findall(r"\((\w+)\)", " ".join(lines)))
    parts = prompts.repair_system(opts, spec, idx, hit)
    head = _opts_parts(opts, sets, None, trim=True, skip=("dense guide", "budgets", "learned", "format guide", "reference", "answers"))
    brief = next(x for x in head if x.name == "brief")
    parts.append(U("brief", brief.text[:900], 1))
    if sets:
        cols = D.for_prompt(sets, full_rows=0, sample=0)
        parts.append(U("data", f"## Data (columns only; the engine binds the numbers)\n{cols}", 4))
    if spec.get("data"):
        parts.append(U("derived data", "## Derived datasets already in the spec\n" + json.dumps(spec["data"], ensure_ascii=False), 3))
    deck = "\n".join(f"{i + 1}. [{sl.get('layout', 'auto')}] {sl.get('title', '')}" + (" <- failing" if i in idx else "")
                     for i, sl in enumerate(spec.get("slides") or []))
    parts.append(U("deck outline", f"## The deck, one line per slide\n{deck}", 3))
    parts.append(U("previous spec", "## The failing slides as written (slide number: spec)\n"
                   + json.dumps({str(i + 1): spec["slides"][i] for i in idx}, ensure_ascii=False), 2))
    kinds = {b.get("type") for i in idx for b in (spec["slides"][i].get("blocks") or []) if isinstance(b, dict)}
    if opts.get("density") in ("dense", "packed"):
        parts.append(U("budgets", budget.guide(opts, lang, {k for k in kinds if k in ("cards", "bullets", "table", "kpis")} | {"text"}), 4))
    parts.append(U("binding", BINDING, 4, short=BINDING[:1800]))
    parts.append(U("repair lines", "## Problems the checker found\n" + "\n".join(f"- {x}" for x in lines[:60]), 1))
    if fetched:
        parts.append(U("fetched passages", fetched, 3))
    parts.append(U("repair task", tail.replace("Return the whole corrected spec as one JSON object. ", "").strip() + "\n\n" + prompts.PATCH_RULE, 1))
    return parts


def design(opts: dict, sets: list[dict], plan: dict | None, stage=None, progress=None, recipe: dict | None = None,
           use_model: bool = True) -> dict:
    """Write, bind, check and repair. Returns {spec, bound, report, prov, untraced, usage, rounds, notes}.
    With no key, or use_model False, the deck is laid out with no model: the template recipe when the project
    has one, else each table read by insight.py and laid out by compose.py."""
    stage = stage or (lambda *a, **k: None)
    usage: list[dict] = []
    gate = needs_gate(opts, sets, use_model=use_model and model.available())
    if gate and not gate["ready"] and not opts.get("generate_anyway"):
        # the studio knows what this kind of document needs and the user has not given it: ask, do not write a thin deck
        stage("data", "done", f"{gate['label']}: {gate['blocking']} thing(s) still needed")
        return {"blocked": True, "needs": gate, "spec": None, "bound": None, "usage": [], "rounds": 0,
                "notes": [f"needs input: {gate['blocking']} gap(s) only the user can fill; answer the questions or generate anyway"],
                "first": None, "web": None}
    found = web(opts, sets, stage)
    web_notes = [f"web research: {found['note']}"] if found and found.get("note") else []
    opts["_writer"] = "model" if model.available() and use_model else "rules"
    if not model.available() or not use_model:
        why = "no model key" if not model.available() else "quick layout"
        res, spec, notes = None, None, []
        draft = defence_draft(opts, sets)
        if draft:
            stage("write", "running", f"{why}: writing the defence from what your files hold")
            spec, notes = draft
            res = problems(spec, opts, sets)
            if res["stage"] != "checked":
                notes.append("the defence draft did not bind (" + "; ".join(res["errors"][:2]) + "); laid out from the tables instead")
                res, spec = None, None
        if res is None and recipe and has_refs(plan):
            stage("write", "running", f"{why}: building the template's slides with your storyline")
            spec, notes = recipe_spec(recipe, plan, opts, sets)
            res = problems(spec, opts, sets)
            if res["stage"] != "checked":   # say so: never a silent fallback
                notes.append("the template's slides did not bind to this data (" + "; ".join(res["errors"][:2])
                             + "); laid out from the tables instead")
                res = None
        if res is None:
            stage("write", "running", f"{why}: laying out the data with no model")
            spec, more = _compose_spec(opts, sets, plan)
            notes += more
        stage("write", "done", "laid out with no model")
        stage("check", "running")
        if res is None:
            res = problems(spec, opts, sets)
        if res["stage"] != "checked":
            raise BuildError("; ".join(res["errors"][:5]))
        spec, res = linked(spec, res, opts, sets)
        spec, again = with_placeholders(spec, gate, opts, sets, notes)
        if again:
            if again["stage"] != "checked":
                raise BuildError("; ".join(again["errors"][:5]))
            res = again
        stage("check", "done", _summ(res))
        return {"spec": spec, **_pick(res), "usage": usage, "rounds": 0, "notes": web_notes + notes, "first": _first(res),
                "web": found, "needs": gate}
    ref = ""
    draft = defence_draft(opts, sets)
    if draft:
        ref = ("\n\n## Reference spec (a draft written with no model from the uploads; every figure in it is bound. "
               "Keep its bindings and its order, improve its words, add what the files show that it misses)\n"
               + json.dumps(draft[0], ensure_ascii=False))
    elif recipe:
        ref = ("\n\n## Reference spec (the starter template the user began from; reuse its bindings and derived datasets "
               "where they fit the storyline above)\n" + json.dumps(recipe["spec"], ensure_ascii=False))
    per_slide = budget.slide_context(plan, opts) if opts.get("density") in ("dense", "packed") else ""
    if plan and plan.get("slides"):      # a page type per slide, seeded, before the writer starts
        look = pages.look_of(opts.get("pack"))
        opts["_art"] = look["art"]
        opts["_pages"] = pages.deal(plan, opts.get("seed"), look["art"], look["covers"], pages.deck_kind(plan, opts.get("brief", "")))
        stage("write", "running", f"page plan: {pages.distinct(opts['_pages'])} page shapes dealt")
    U = prompts.Part
    from deck_engine.memory import prompt_for
    from deck_engine.studio.work.memory import papers_ok
    remembered = prompt_for(str(opts.get("brief") or ""), agent="deck", budget=600,
                            root=opts.get("store") or None, project=str(opts.get("project") or opts.get("pid") or ""),
                            papers_ok=papers_ok())
    parts = (prompts.writer_system(opts, plan)
             + [U("lessons", lessons.preamble("deck"), 6), U("memory", remembered, 6)] + _opts_parts(opts, sets, plan, trim=True)
             + [U("storyline", _outline_text(plan), 1), U("budgets per slide", per_slide, 5), U("binding", BINDING, 3),
                U("reference spec", ref.strip(), 3), U("ask", "Write the deck spec now.", 1)])
    parts, cuts = prompts.guard(parts, prompts.WRITER_TOKENS)
    system, base = prompts.assemble(parts)
    if cuts:
        stage("write", "running", "prompt over the target, cut: " + "; ".join(f"{c['part']} {c.get('action', '')}" for c in cuts)[:200])
    stage("write", "running", "the model is writing the slides")
    research = research_for(opts, sets)
    text, u = _ask(opts, base, research, stage, progress, system=system, parts=parts, cuts=cuts)
    usage.append(u)
    spec = prepare(jsonfix.json_from(text), opts, sets)
    stage("write", "done", f"{len(spec.get('slides') or [])} slides written")
    stage("check", "running", "binding data, checking figures and layout")
    res = problems(spec, opts, sets)
    first = _first(res)
    lessons.record("deck", first_fails(res))   # what the first answer got wrong, for the next run's prompt
    rounds, clean = 0, None
    dense_deck = opts.get("density") in ("dense", "packed")
    cap = repair_cap(opts)
    best = (spec, res)                    # dense decks keep the best round: fails first, then dense score, then score
    while needs_repair(res, thin=True) and rounds < cap:
        if not needs_repair(res):   # only thin or uncited pages: keep the best clean spec in case a fuller one is worse
            if clean and _score(res) <= _score(clean[1]):
                break               # the last round made the pages no better: stop spending calls
            clean = (spec, res)
        rounds += 1
        lines = repair_lines(res, opts)
        stage("check", "running", f"repair {rounds}: {len(lines)} problem(s) sent back")
        fetched = research.memory() if research else ""
        tail = ("\n\nReturn the whole corrected spec as one JSON object. Fix every fail; fix warns where you can without new problems."
                + " A half-empty or thin page gets more evidence from the data (a KPI strip, a table, reading notes, a takeaway),"
                  " never filler. A cite_missing line names the passage: add its id to that slide's \"cite\"; a misquote"
                  " is fixed with the passage's own words or by dropping the quotation marks and the claim.")
        if dense_deck:
            tail = ("\n\nOrder of work: (1) a slide that overflows, shrinks or sets "
                    "text under 14px is fixed first, by cutting words to the stated budgets or moving a block to a new slide after it "
                    "(same kicker, its own claim as the title); never by shrinking type, never by adding blocks to it. (2) Only a slide "
                    "that fits may get another block, and only into the blank area named for it, inside that area's budget. "
                    "(3) Then the other fails and warns. Keep every figure bound to the data; never pad with filler.")
        idx, lines = prompts.patchable(res, spec, lines) if PATCH_REPAIRS else (None, lines)
        rparts = repair_parts(opts, sets, plan, spec, res, lines, idx, fetched, tail, base_parts=parts, ref=ref)
        rparts, rcuts = prompts.guard(rparts, prompts.REPAIR_TOKENS)
        if rcuts:
            stage("check", "running", "prompt over the target, cut: " + "; ".join(f"{c['part']} {c.get('action', '')}" for c in rcuts)[:200])
        rsystem, prompt = prompts.assemble(rparts)
        text, u = _ask(opts, prompt, research, stage, progress, repair=rounds, system=rsystem, parts=rparts, cuts=rcuts)
        usage.append(u)
        reply = jsonfix.json_from(text)
        merged = prompts.merge_patch(spec, reply) if idx is not None else None
        spec = prepare(merged if merged is not None else reply, opts, sets)
        res = problems(spec, opts, sets)
        if quality(res) < quality(best[1]):
            best = (spec, res)
    if dense_deck:
        spec, res = best
    elif clean and (needs_repair(res) or _score(clean[1]) > _score(res)):
        spec, res = clean
    if res["stage"] != "checked":
        raise BuildError(f"after {rounds} repair round(s) the spec still has {res['stage']} errors: " + "; ".join(res["errors"][:5]))
    spec, res = linked(spec, res, opts, sets)
    held: list[str] = []   # placeholders go in after the repair rounds: a repair must never fill a gap with invention
    spec, again = with_placeholders(spec, gate, opts, sets, held)
    if again:
        if again["stage"] != "checked":
            raise BuildError("; ".join(again["errors"][:5]))
        res = again
    stage("check", "done", _summ(res) + (f" after {rounds} repair round(s)" if rounds else ""))
    return {"spec": spec, **_pick(res), "usage": usage, "rounds": rounds, "notes": web_notes + fallback_notes(usage) + held,
            "first": first, "web": found, "needs": gate}


def _first(res: dict) -> dict:
    """The first answer as the checker saw it (score, fails, warns, untraced, thin pages), for battle records."""
    if res.get("stage") != "checked":
        return {"stage": res.get("stage"), "score": 0, "fails": len(res.get("errors") or []), "warns": 0,
                "errors": (res.get("errors") or [])[:5]}
    rep = res.get("report") or {}
    return {"stage": "checked", "score": rep.get("score"), "fails": rep.get("fails", 0), "warns": rep.get("warns", 0),
            "untraced": len(res.get("untraced") or []), "thin": thin_pages(res)}


def revise(opts: dict, sets: list[dict], spec: dict, instruction: str, slide: int | None, stage=None, progress=None) -> dict:
    """One change the user asked for, then the same checks and repairs."""
    stage = stage or (lambda *a, **k: None)
    if not model.available():
        raise BuildError("revising needs a provider (OPENVAULT_KEY, or DECK_STUDIO_CURSOR=1 with CURSOR_API_KEY)")
    opts["_writer"] = "model"
    base = f"{_opts_text(opts, sets)}\n\n{BINDING}"
    extra = gather.note(instruction)
    if extra:
        base += "\n\n" + extra
    where = f" on slide {slide + 1}" if slide is not None else ""
    stage("write", "running", "the model is making the change")
    prompt = (f"{base}\n\n## Current spec\n{json.dumps(spec, ensure_ascii=False)}\n\n## Change requested{where}\n{instruction.strip()}\n\n"
              "Return the whole spec with the change made, as one JSON object. Change nothing else.")
    research = research_for(opts, sets)
    text, u = _ask(opts, prompt, research, stage, progress)
    new = prepare(jsonfix.json_from(text), opts, sets)
    stage("write", "done")
    stage("check", "running")
    res = problems(new, opts, sets)
    usage, rounds = [u], 0
    while needs_repair(res) and rounds < REPAIRS:
        rounds += 1
        lines = repair_lines(res)
        stage("check", "running", f"repair {rounds}: {len(lines)} problem(s) sent back")
        fetched = research.memory()
        p = (f"{base}\n\n## Your previous spec\n{json.dumps(new, ensure_ascii=False)}\n\n## Problems the checker found\n"
             + "\n".join(f"- {x}" for x in lines[:60]) + (f"\n\n{fetched}" if fetched else "")
             + "\n\nReturn the whole corrected spec as one JSON object.")
        text, u = _ask(opts, p, research, stage, progress, repair=rounds)
        usage.append(u)
        new = prepare(jsonfix.json_from(text), opts, sets)
        res = problems(new, opts, sets)
    if res["stage"] != "checked":
        raise BuildError("the revised spec has errors: " + "; ".join(res["errors"][:5]))
    new, res = linked(new, res, opts, sets)
    stage("check", "done", _summ(res))
    return {"spec": new, **_pick(res), "usage": usage, "rounds": rounds, "notes": fallback_notes(usage)}


def defence_draft(opts: dict, sets: list[dict]) -> tuple[dict, list[str]] | None:
    """The probation-defence deck read from the uploads with no model, when the format is a defence and the files
    hold enough (a work ledger, plan stats, a schedule, review comments or insights). None otherwise."""
    if opts.get("format") != "defense":
        return None
    try:
        dz = ontology.dossier(sets, opts.get("notes_read") or [])
        if not defence.fits(dz):
            return None
        spec, notes = defence.build(dz, opts)
    except Exception:   # a draft is a head start; the other writers still run
        import traceback
        traceback.print_exc()
        return None
    return prepare(spec, opts, sets), notes


def _cells_text(sets: list[dict]) -> str:
    """Text cells of the uploads: words the user's own files hold, quoted on slides as they are."""
    return "\n".join(str(v) for ds in sets for r in ds.get("rows") or [] for v in r.values() if isinstance(v, str))


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def has_refs(plan: dict | None) -> bool:
    """A storyline still tied to its template (re-planning from scratch drops the ties)."""
    return not plan or any(_int(r.get("ref")) is not None for r in plan.get("slides") or [])


def recipe_spec(recipe: dict, plan: dict | None, opts: dict, sets: list[dict] | None = None) -> tuple[dict, list[str]]:
    """A template's recipe in the order and words of the storyline. A row that still reads as the template wrote it
    keeps the recipe's {{references}} (so its figures follow the data); a row the user rewrote takes their words,
    and the figure guard checks them like any other. A row the user added gets a section page."""
    base = recipe["spec"]
    spec = copy.deepcopy(base)
    src = base.get("slides") or []
    titles, messages = recipe.get("titles") or [], recipe.get("messages") or []
    rows = (plan or {}).get("slides") or [{"ref": i} for i in range(len(src))]
    slides, notes = [], []
    for row in rows:
        i = _int(row.get("ref"))
        if i is not None and 0 <= i < len(src):
            s = copy.deepcopy(src[i])
            for key, said in (("title", titles), ("message", messages)):
                if key not in row:
                    continue
                new = str(row.get(key) or "").strip()
                if new != (said[i] if i < len(said) else "").strip():
                    if new:
                        s[key] = new
                    else:
                        s.pop(key, None)
            if row.get("kicker") is not None and "kicker" in row:
                s["kicker"] = str(row["kicker"])
            lay, was = row.get("layout"), s.get("layout", "auto")
            if lay and lay != was and (lay in CONTENT) == (was in CONTENT) and lay in ARCHETYPES:
                s["layout"] = lay
            slides.append(s)
        elif row.get("evidence") in {ds["name"] for ds in sets or []}:   # a table the user added to the storyline
            one, _ = _compose_spec(opts, [ds for ds in sets if ds["name"] == row["evidence"]], {"slides": [row]})
            slides += [sl for sl in one["slides"] if sl.get("blocks") and sl.get("kicker") != compose.WORDS["en"]["summary"]][:1]
        elif str(row.get("title") or "").strip():
            slides.append({"layout": "section", "kicker": str(row.get("kicker") or ""), "title": str(row["title"]).strip(),
                           "subtitle": str(row.get("message") or "").strip()})
            notes.append(f"'{str(row['title']).strip()[:60]}' has no template slide behind it: laid out as a section page")
    if not slides:
        raise BuildError("the storyline is empty: add a slide or plan it again")
    src_line = str(opts.get("source") or (spec.get("meta") or {}).get("source") or "")
    for s in slides:   # every slide with figures carries the source line
        if src_line and not s.get("source") and (s.get("blocks") or s.get("big") or s.get("facts")):
            s["source"] = src_line
    spec["slides"] = slides
    t = str((plan or {}).get("title") or "").strip()
    if t and t != str(recipe.get("title") or "").strip():
        spec.setdefault("meta", {})["title"] = t
    return prepare(spec, opts, []), notes


TEXT_KEYS = {"title", "subtitle", "kicker", "message", "source", "text", "takeaway", "note", "caption", "owner", "date", "label"}
NOT_TEXT = {"data", "columns", "rows", "series", "categories", "values", "points", "names", "image", "spark", "total", "style",
            "highlight", "highlight_rows", "quadrants", "x", "y", "size", "layout", "type", "chart", "diagram"}
PATH = re.compile(r"([A-Za-z_]+)|\[(\d+)\]")


def text_fields(raw: dict, bound: dict | None = None) -> list[dict]:
    """The words on one slide a person can edit in place: [{path, where, key, value}]. value is the text as the slide
    shows it (references filled); the path is the same one the figure guard reports."""
    out: list[dict] = []

    def walk(r, b, path):
        if isinstance(r, dict):
            for k, v in r.items():
                if k in NOT_TEXT:
                    continue
                q = f"{path}.{k}" if path else k
                bv = b.get(k) if isinstance(b, dict) else None
                if k in TEXT_KEYS and isinstance(v, str):
                    out.append({"path": q, "key": k, "value": bv if isinstance(bv, str) else v})
                elif k in TEXT_KEYS and isinstance(v, list) and all(isinstance(x, str) for x in v):
                    for n, x in enumerate(v):
                        bx = bv[n] if isinstance(bv, list) and n < len(bv) and isinstance(bv[n], str) else x
                        out.append({"path": f"{q}[{n}]", "key": k, "value": bx})
                elif isinstance(v, (dict, list)):
                    walk(v, bv, q)
        elif isinstance(r, list):
            for n, v in enumerate(r):
                walk(v, b[n] if isinstance(b, list) and n < len(b) else None, f"{path}[{n}]")

    walk(raw, bound, "")
    for f in out:
        f["where"] = _where(raw, f["path"])
    return out


def _where(slide: dict, path: str) -> str:
    """blocks[2].items[0].text -> 'Block 3 (bullets), item 1'."""
    toks = [m.group(1) if m.group(1) is not None else int(m.group(2)) for m in PATH.finditer(path)]
    parts, cur = [], slide
    for a, b in zip(toks, toks[1:] + [None]):
        if isinstance(a, int):
            continue
        nxt = cur.get(a) if isinstance(cur, dict) else None
        if a == "blocks" and isinstance(b, int) and isinstance(nxt, list) and b < len(nxt):
            parts.append(f"Block {b + 1} ({nxt[b].get('type', '')})")
        elif a in ("items", "facts") and isinstance(b, int):
            parts.append(f"{a[:-1]} {b + 1}")
        elif a == "big":
            parts.append("big number")
        cur = nxt[b] if isinstance(b, int) and isinstance(nxt, list) and b < len(nxt) else nxt
    return ", ".join(parts) or "Slide"


def set_path(obj, path: str, value: str) -> None:
    keys = [m.group(1) if m.group(1) is not None else int(m.group(2)) for m in PATH.finditer(path)]
    cur = obj
    for k in keys[:-1]:
        cur = cur[k]
    cur[keys[-1]] = value


def edit_slide(spec: dict, bound: dict | None, slide: int, edits: list[dict]) -> tuple[dict, list[str]]:
    """Apply in-place text edits to one slide of the spec. Only paths text_fields offers are accepted; a value equal to
    what the slide shows is left alone, so its {{references}} keep following the data."""
    slides = spec.get("slides") or []
    if not 0 <= slide < len(slides):
        raise BuildError(f"no slide {slide + 1}")
    bslide = ((bound or {}).get("slides") or [None] * len(slides))[slide] if bound else None
    fields = {f["path"]: f for f in text_fields(slides[slide], bslide)}
    out = copy.deepcopy(spec)
    changed = []
    for e in edits:
        path, value = str(e.get("path") or ""), e.get("value")
        if path not in fields:
            raise BuildError(f"slide {slide + 1}: '{path}' is not an editable text field")
        if not isinstance(value, str) or len(value) > 2000:
            raise BuildError(f"slide {slide + 1}: '{path}' takes text up to 2,000 characters")
        if value.strip() == str(fields[path]["value"]).strip():
            continue
        set_path(out["slides"][slide], path, value.strip())
        changed.append(path)
    return out, changed


def _pick(res: dict) -> dict:
    return {"bound": res["bound"], "report": res["report"], "prov": res["prov"], "untraced": res["untraced"],
            "leaks": res.get("leaks") or [], "content": res.get("content"), "evidence": res.get("evidence")}


def _summ(res: dict) -> str:
    r = res["report"]
    return f"score {r.get('score')}, {r.get('fails', 0)} fail(s), {r.get('warns', 0)} warn(s)"


def _compose_spec(opts: dict, sets: list[dict], plan: dict | None) -> tuple[dict, list[str]]:
    """No model: each table becomes a slide with the chart its field roles call for, its rows, a KPI strip and a
    headline read off the data. The storyline decides which tables, in which order, under which titles."""
    lang = opts.get("lang") or lang_of(opts.get("brief", ""))
    by = {ds["name"]: ds for ds in sets if ds.get("role") != "raw"}
    rows_ = [s for s in (plan or {}).get("slides") or [] if s.get("evidence") in by]
    order = [(by[s["evidence"]], s) for s in rows_] or [(ds, {}) for ds in by.values()]
    sections, labels, notes = [], {}, []
    for ds, row in order:
        kept = _drop_private(ds["rows"], ds.get("private") or [])
        if not kept or not kept[0]:
            continue
        ds = {**ds, "rows": kept, "columns": [c for c in ds["columns"] if c["key"] in kept[0]]}
        ins = insight.read(ds, lang)
        label = _label(ds)
        rows = ins["rows"] or ds["rows"]
        sec = {"title": (row.get("title") or "").strip() or ins["title"] or label,
               "body": (row.get("message") or "").strip() if row else ins["message"],
               "rows": rows, "source": opts.get("source") or ds["label"]}
        if row and not sec["body"] and (row.get("title") or "").strip() == ins["title"]:
            sec["body"] = ins["message"]
        timed = _time_charts(ds) if lang != "zh" else []
        if timed and (not ins["chart"] or len(timed) > 1):   # numbered periods with related columns: one chart per group
            head, body = _time_story(ds, timed)
            sec["charts"] = timed
            if not (row.get("title") or "").strip():
                sec["title"] = head or sec["title"]
            sec["body"] = sec["body"] or body
        elif ins["chart"]:
            sec["charts"] = [ins["chart"]]
        if ins["kpis"]:
            sec["kpis"] = ins["kpis"]
        labels.update(ins.get("labels") or {})
        if len(rows) > compose.MAX_TABLE_ROWS and ins["kind"] in (None, "time", "pair"):
            notes.append(f"{label}: the table shows the first {compose.MAX_TABLE_ROWS} of {len(rows)} rows; the chart and figures use all of them")
        sections.append(sec)
    for f in opts.get("files_brief") or []:   # documents with no model: one text slide each, their opening lines
        sections.append({"title": f["title"], "body": f["body"], "source": f["title"]})
    if not sections:
        raise BuildError("no data and no provider: upload a table, or set OPENVAULT_KEY to write from the brief")
    ev = {"kind": "deck", "title": (plan or {}).get("title") or brief_title(opts.get("brief")), "lang": lang,
          "pack": opts.get("pack") or None, "seed": opts.get("seed"), "source": opts.get("source") or "",
          "audience": opts.get("audience") or "", "sections": sections, "labels": labels}
    # Named pitch templates travel on opts["story"] or opts["pitch"] (pitch-yc-ten, ...).
    # format "pitch" is the Studio format, not a template; the no-model UI does not send one
    # (index.html is held by another PR), so this path stays pyramid unless the caller sets story/pitch.
    story = opts.get("story") or opts.get("pitch")
    if story:
        ev["story"] = story
    if opts.get("pitch"):
        ev["pitch"] = opts["pitch"]
    spec, more = compose.compose(ev)
    notes += [n for n in more if not n.startswith("table '")]
    spec = prepare(spec, opts, [])
    for sl in spec["slides"]:   # the summary page states how many findings follow, not a topic label
        if sl.get("kicker") == compose.WORDS[lang]["summary"] and sl.get("title") == compose.WORDS[lang]["findings"]:
            n = len(sections)
            sl["title"] = f"数据显示的{n}个发现" if lang == "zh" else f"{n} findings from the data, one per slide"
    if plan:   # a layout the user picked in the storyline wins over the composer's
        picked = {(s.get("title") or "").strip(): s.get("layout") for s in rows_}
        for sl in spec["slides"]:
            lay = picked.get(str(sl.get("title") or "").strip())
            if lay and lay != "auto" and lay in CONTENT and sl.get("blocks"):
                sl["layout"] = lay
    return spec, notes


def _drop_private(rows: list[dict], private: list[dict]) -> list[dict]:
    """The rows without any column that holds a personal value (no model: nothing decides otherwise)."""
    vals = [p["value"] for p in private if len(p["value"]) >= 4]
    if not vals:
        return rows
    bad = {k for r in rows for k, v in r.items() if isinstance(v, str) and any(x in v for x in vals)}
    return [{k: v for k, v in r.items() if k not in bad} for r in rows]


TIME = re.compile(r"month|date|period|quarter|week|year|day|月|日期|季度|年份", re.I)
RATE = re.compile(r"pct|percent|rate|ratio|share|margin|avg|mean|score|率|占比", re.I)
MONTHS = re.compile(r"(?<![a-z])(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|oct(ober)?"
                    r"|nov(ember)?|dec(ember)?)(?![a-z])|\d{1,2}\s*月|(?<![a-z])q[1-4](?![a-z0-9])", re.I)


def _num_time(ds: dict) -> str | None:
    """A numbered period column (week 1, 2, 3...): named like time, whole numbers, one per row."""
    rows = ds["rows"]
    for c in ds["columns"]:
        k = c["key"]
        vals = [r.get(k) for r in rows]
        if c["type"] == "number" and TIME.search(k) and len(set(vals)) == len(vals) \
                and all(isinstance(v, (int, float)) and float(v).is_integer() for v in vals):
            return k
    return None


def _time_charts(ds: dict) -> list[dict]:
    """A table keyed by a numbered period: its columns over time, related columns (plans_set and
    plans_done, hours_*) on one chart, at most two charts."""
    t = _num_time(ds)
    rows = ds["rows"]
    if not t or not (2 <= len(rows) <= 24):
        return []
    nums = [c["key"] for c in ds["columns"] if c["type"] == "number" and c["key"] != t
            and len({r.get(c["key"]) for r in rows if r.get(c["key"]) is not None}) > 1]
    groups: dict[str, list[str]] = {}
    for k in nums:
        groups.setdefault(re.split(r"[_\s-]", k, maxsplit=1)[0].lower(), []).append(k)
    name = compose.label(t)
    rows = sorted(rows, key=lambda r: r[t])
    out = []
    for g, keys in list(groups.items())[:2]:
        keys = keys[:4]
        if any(r.get(k) is None for r in rows for k in keys):
            continue
        out.append({"label": compose.label(g) if len(keys) > 1 else compose.label(keys[0]),
                    "type": "line" if len(rows) > 4 and len(keys) <= 2 else "bar", "x": t, "series": keys,
                    "rows": [{t: f"{name} {int(r[t])}", **{k: r[k] for k in keys}} for r in rows]})
    return out


def _n(v) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def _time_story(ds: dict, charts: list[dict]) -> tuple[str, str]:
    """A headline and a sentence per chart from the first and last period: every figure is a cell."""
    t = _num_time(ds)
    rows = sorted(ds["rows"], key=lambda r: r[t])
    a, b = rows[0], rows[-1]
    name = compose.label(t)
    said = []
    for ch in charts:
        k = max(ch["series"], key=lambda s: abs(b[s] - a[s]) / max(abs(a[s]), 1))
        verb = "rose" if b[k] > a[k] else "fell" if b[k] < a[k] else "held"
        said.append((k, verb, f"{compose.label(k)} {verb} from {_n(a[k])} in {name.lower()} {_n(a[t])} to {_n(b[k])} "
                              f"in {name.lower()} {_n(b[t])}."))
    if not said:
        return "", ""
    k, verb, _ = said[0]
    head = f"{compose.label(k)} {verb} from {_n(a[k])} to {_n(b[k])}" if verb != "held" else f"{compose.label(k)} held at {_n(a[k])}"
    return head, " ".join(s for _, _, s in said)


def _auto_chart(ds: dict, label: str) -> dict | None:
    """No-model chart from one table. Unique labels: a bar of the first number, largest first.
    A time column and a category with up to 6 values: one series per category over time.
    Repeated labels: the total of the first additive column per label (never a sum of rates)."""
    cols, rows = ds["columns"], ds["rows"]
    nums = [c["key"] for c in cols if c["type"] == "number"]
    texts = [c for c in cols if c["type"] != "number" and c.get("distinct", 0) > 1]
    if not nums or not texts or len(rows) < 2:
        return None
    units = ds.get("units") or {}
    additive = [k for k in nums if units.get(k) != "%" and not RATE.search(k)]
    time = next((c["key"] for c in texts if c["type"] == "date" or TIME.search(c["key"])
                 or all(MONTHS.search(str(r.get(c["key"]) or "")) for r in rows)), None)
    cat = next((c["key"] for c in texts if c["key"] != time and c["distinct"] <= 6), None)
    # a column that changes says more than one that is the same on every row
    pool = additive or nums
    val = next((k for k in pool if len({r.get(k) for r in rows if r.get(k) is not None}) > 1), pool[0])
    if time and cat:
        grid = {(str(r.get(time)), str(r.get(cat))): r.get(val) for r in rows}
        times = sorted({t for t, _ in grid})
        cats = list(dict.fromkeys(str(r.get(cat)) for r in rows))
        if len(grid) == len(rows) and 2 <= len(times) <= 24 and all(grid.get((t, c)) is not None for t in times for c in cats):
            pivot = [{time: t, **{c: grid[(t, c)] for c in cats}} for t in times]
            return {"label": compose.label(val), "type": "line" if len(times) > 4 else "bar", "x": time, "series": cats, "rows": pivot}
    text = cat or next((c["key"] for c in texts if c["key"] != time), texts[0]["key"])
    rows = [r for r in rows if r.get(val) is not None]
    if time and not cat and text == time and len({str(r.get(time)) for r in rows}) == len(rows) and 2 <= len(rows) <= 24:
        return {"label": compose.label(val), "type": "line" if len(rows) > 4 else "bar", "x": time, "series": [val],
                "rows": [{time: r[time], val: r[val]} for r in rows]}
    if len({str(r.get(text)) for r in rows}) == len(rows):
        rows = sorted(rows, key=lambda r: -float(r[val]))[:compose.MAX_HBAR_CATS]
        return {"label": compose.label(val), "type": "hbar" if len(rows) > 6 else "bar", "x": text, "series": [val],
                "rows": [{text: r[text], val: r[val]} for r in rows]}
    if val not in additive:
        return None
    sums: dict[str, float] = {}
    for r in rows:
        sums[str(r.get(text))] = sums.get(str(r.get(text)), 0) + r[val]
    top = sorted(sums.items(), key=lambda kv: -kv[1])[:compose.MAX_HBAR_CATS]
    return {"label": compose.label(val), "type": "hbar" if len(top) > 6 else "bar", "x": text, "series": [val],
            "rows": [{text: k, val: round(v, 6)} for k, v in top]}
