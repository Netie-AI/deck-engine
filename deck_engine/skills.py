"""Skill pack for the model that writes specs.

A caller (DMS) fetches it with GET /skills?kind=deck|doc and puts it in the prompt, so the model
always works from the engine's current rules, catalog and field names. The engine stays keyless:
it serves text, it never calls a model. `version` is a content hash, so the caller can record
which skill version produced a deck.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import art, blocks, charts, diagrams, layouts, schema
from .style import list_packs

DIRECTOR = Path(__file__).with_name("director.md")

# Field reference. Only fields the renderer reads. Kept short: it goes into every prompt.
DECK_FIELDS = {
    "spec": 'kind "deck"; meta {title, org, date, lang "zh"|"en", source}; style {pack, seed, density "airy"|"standard"|"dense"}; slides [...]',
    "slide": "layout; kicker (section label, e.g. '02 Growth'); title (the claim); subtitle (what the exhibit measures, unit); "
             "source (required when the slide has numbers); blocks [...] for content layouts",
    "cover": "kicker, title, subtitle, meta {org, date}, image {art, hero: true}",
    "section": "number ('02'), title, subtitle, kicker, image {art}",
    "agenda": "title, items [title | {title, text}], current (index of the active item)",
    "statement": "kicker, big {value, unit, label}, title (the sentence), text (one line of context), image {art}",
    "closing": "title (the decision or ask), subtitle, items ['owner - action - date', ...]",
    "quote": "title (the quote), by",
    "kpis": "items [{label, value (string as shown), unit, delta ('+12.4%' or number), good (false when up is bad), foot, spark [numbers]}], style card|rule|stack",
    "chart": "chart (kind); categories [..]; values [..] for one series OR series [{name, values, type 'line' (combo only), color}]; "
             "unit; decimals; highlight [category index]; labels (bool); legend (bool); axis (bool); y_max; "
             "waterfall: totals [indexes of total bars]; line: target (number), target_label; title; note; "
             "scatter | bubble: points [{label, x, y, size (bubble only)}] instead of categories/values, x_label, y_label, "
             "x_decimals, y_decimals, highlight [point index], quadrants true (split at the mean) or {x, y, names [top-left, "
             "top-right, bottom-left, bottom-right]}",
    "table": "columns [{key, label, format text|num|pct|delta|bar|spark|status|heat, decimals, unit, width, align, higher_is_better}]; "
             "rows [{key: value}]; total {key: value}; highlight_rows [index]; style lines|zebra; title",
    "bullets": "items [string | {title, text, value, num}]; style dot|numbered|check; cards (bool); title",
    "text": "lead; text (string or list of paragraphs); title",
    "callout": "label ('So what'); text; tone accent|soft|ink",
    "big_number": "value, unit, label, text",
    "events": "items [{title, text, value, tone good|bad|accent}]; title",
    "timeline": "items [{when, title, text, current}]",
    "diagram": "diagram cycle|pyramid|funnel|process|matrix|house|layers; items [{title, text}] or rows [{label, items [...]}] (house, layers)",
    "image": "src (asset file or data: URI) + licence, or art (procedural); caption",
    "image_cards": "items [{image {art}, kicker, title, text, badge}]",
    "quote_block": "text, by",
    "inline": "**bold**, ==accent highlight== (once per title), \\n line break",
}

DOC_FIELDS = {
    "spec": 'kind "doc"; meta {title, subtitle, org, date, lang, source, short_title (running header), issuer, doc_no, to, signer, sign_date}; '
            'style {pack gov-official|report-blue|memo}; body [...]',
    "heading": "level 1-4, text (numbering is automatic: do not type 1. or 一、)",
    "paragraph": "text (supports **bold** and ==highlight==)",
    "bullets": "items [string]",
    "kpis": "items [{label, value, unit, delta}]",
    "chart": "same fields as the deck chart, plus caption, source, ratio (height / width, default 0.5)",
    "table": "columns [{key, label, format, width}], rows, total, caption, source",
    "callout": "label, text",
    "quote": "text, by",
    "image": "src + licence or art; caption",
    "pagebreak": "{}",
    "toc": "{} (report-blue adds one automatically)",
}

# What /check fails or warns on, and the fix a writer should make. Mirrors critic.py and story.py.
RULES = [
    {"rule": "overflow", "severity": "fail", "fix": "Text does not fit its box. Cut words, split the slide, or use fewer blocks."},
    {"rule": "offslide", "severity": "fail", "fix": "Something sits outside the 1920x1080 slide. Use fewer items or a roomier layout."},
    {"rule": "min_font", "severity": "fail", "fix": "Text fell below 14px. Shorten labels and cut items so nothing has to shrink."},
    {"rule": "contrast", "severity": "fail", "fix": "Text colour is too close to its background. Drop custom colours; let the pack colour it."},
    {"rule": "title", "severity": "fail", "fix": "Every content slide needs a title of at most 2 lines (about 14 English words or 30 Chinese characters)."},
    {"rule": "placeholder", "severity": "fail", "fix": "Remove TODO, TBD, XXX, lorem ipsum, ??? or 待补."},
    {"rule": "shrunk", "severity": "fail when still overflowing, else warn", "fix": "The text had to shrink. Cut it by a third."},
    {"rule": "evidence", "severity": "warn", "fix": "A number in the title is not in the slide's data. Use a number that the chart, KPIs or table show."},
    {"rule": "action_title", "severity": "warn", "fix": "The title is a topic label. State the finding with a number or a verb."},
    {"rule": "source", "severity": "warn", "fix": "Slides with charts, KPIs or tables need a source line."},
    {"rule": "coverage", "severity": "warn", "fix": "The page looks empty. Add the supporting evidence or choose a denser layout."},
    {"rule": "empty_area", "severity": "warn", "fix": "A large empty square. Add a callout or a KPI, or pick a layout with fewer areas."},
    {"rule": "rhythm", "severity": "warn", "fix": "Third slide of the same family in a row. Change one to a statement, framework or table."},
    {"rule": "banned_word", "severity": "warn", "fix": "Marketing word. Say what was done and what changed."},
    {"rule": "answer_first", "severity": "warn", "fix": "The first content slide states the answer (the main finding with its number), then the support follows."},
    {"rule": "signpost", "severity": "deck warn", "fix": "Decks over 6 slides open with an agenda or an answer-first summary."},
    {"rule": "repeat_claim", "severity": "deck warn", "fix": "Two titles make the same claim. Merge them or sharpen one."},
    {"rule": "ending", "severity": "deck warn", "fix": "End on a decision, an ask or next steps with owners and dates."},
    {"rule": "caption", "severity": "warn (docs)", "fix": "Every chart, table and image in a document needs a caption."},
    {"rule": "heading_skip", "severity": "warn (docs)", "fix": "Headings go one level at a time (1 then 2), never 1 then 3."},
    {"rule": "docx_style", "severity": "fail (docs)", "fix": "Word style readback failed. Nothing to change in the spec; report it."},
    {"rule": "font_fallback", "severity": "warn (docs)", "fix": "The pack font is not installed on the render host. Nothing to change in the spec."},
]

OUTPUT = ("Reply with one JSON object and nothing else: the spec. No code fence, no comments, no trailing text. "
          "Use only the layouts, blocks, chart kinds, diagrams and packs listed in the catalog. "
          "Every number you write must come from the evidence you were given; do not compute new figures "
          "unless the evidence shows both inputs, and never round a figure differently from the evidence.")

EXAMPLE_DECK = {
    "kind": "deck",
    "meta": {"title": "Q3 sales readout", "org": "Example Co", "date": "2026-11", "lang": "en",
             "source": "Example data, not real"},
    "style": {"pack": "consult", "seed": 3, "density": "standard"},
    "slides": [
        {"layout": "cover", "kicker": "Q3 review", "title": "Online now carries ==41%== of sales",
         "subtitle": "What moved and what we ask for", "image": {"art": "mountains", "hero": True}},
        {"layout": "auto", "kicker": "01 Growth", "title": "Online sales doubled in two years to ==4.1m==",
         "subtitle": "Online sales, m", "source": "Example data, not real",
         "blocks": [{"type": "chart", "chart": "column", "categories": ["2024", "2025", "2026"],
                     "values": [2.0, 3.0, 4.1], "highlight": [2], "decimals": 1},
                    {"type": "bullets", "style": "numbered", "title": "Drivers",
                     "items": [{"title": "Mobile checkout", "text": "Conversion up after the redesign"},
                               {"title": "Same-day delivery", "text": "Three cities live"}]}]},
        {"layout": "closing", "title": "Decision: fund same-day delivery in two more cities",
         "items": ["Ops lead - city plan - 15 Dec", "Finance - budget memo - 20 Dec"]},
    ],
}

EXAMPLE_DOC = {
    "kind": "doc",
    "meta": {"title": "Q3 sales memo", "org": "Example Co", "date": "2026-11-30", "lang": "en",
             "source": "Example data, not real"},
    "style": {"pack": "memo"},
    "body": [
        {"type": "heading", "level": 1, "text": "The answer"},
        {"type": "paragraph", "text": "Online sales reached ==4.1m==, double 2024. Fund same-day delivery in two more cities."},
        {"type": "kpis", "items": [{"label": "Online sales", "value": "4.1", "unit": "m", "delta": "+37%"}]},
        {"type": "chart", "chart": "column", "caption": "Online sales, m", "categories": ["2024", "2025", "2026"],
         "values": [2.0, 3.0, 4.1], "decimals": 1},
    ],
}


def catalog() -> dict:
    return {"packs": list_packs(), "layouts": {"content": list(layouts.CONTENT), "full": list(layouts.FULL)},
            "blocks": list(blocks.TYPES), "doc_blocks": list(schema.DOC_BLOCKS), "charts": list(charts.KINDS),
            "diagrams": list(diagrams.KINDS), "art": list(art.KINDS)}


def pack(kind: str = "deck") -> dict:
    if kind not in ("deck", "doc"):
        raise ValueError(f"kind '{kind}' must be 'deck' or 'doc'")
    cat = catalog()
    cat["packs"] = [p for p in cat["packs"] if p["kind"] in (kind, "both")]
    body = {
        "name": "deck-engine-director",
        "kind": kind,
        "director": DIRECTOR.read_text(encoding="utf-8"),
        "fields": DECK_FIELDS if kind == "deck" else DOC_FIELDS,
        "catalog": cat,
        "rules": RULES,
        "output": OUTPUT,
        "example": EXAMPLE_DECK if kind == "deck" else EXAMPLE_DOC,
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    body["version"] = digest[:12]
    return body


FIX = {r["rule"]: r["fix"] for r in RULES}


def repair_notes(report: dict, warns: bool = True) -> list[str]:
    """One line per problem, worded for the model that must fix the spec. Fails first."""
    out: list[str] = []
    for want in ("fail", "warn") if warns else ("fail",):
        for s in report.get("slides") or []:
            for x in s.get("issues") or []:
                if x.get("severity") != want:
                    continue
                rule = x.get("rule", "")
                out.append(f"{want} slide {s.get('i', 0) + 1} ({rule}): {x.get('msg', '')}. Fix: {FIX.get(rule, 'see rules')}")
        for x in report.get("issues") or []:  # documents
            if x.get("severity") == want:
                rule = x.get("rule", "")
                out.append(f"{want} ({rule}): {x.get('msg', '')}. Fix: {FIX.get(rule, 'see rules')}")
    if warns:
        for x in report.get("deck_issues") or []:
            rule = x.get("rule", "")
            out.append(f"warn deck ({rule}): {x.get('msg', '')}. Fix: {FIX.get(rule, 'see rules')}")
    return out


def prompt(kind: str = "deck") -> str:
    """The pack as one system-prompt string (for callers that do not want to assemble it)."""
    p = pack(kind)
    fields = "\n".join(f"- {k}: {v}" for k, v in p["fields"].items())
    rules = "\n".join(f"- {r['rule']} ({r['severity']}): {r['fix']}" for r in p["rules"])
    packs = "\n".join(f"- {x['name']}: {x['label']}" for x in p["catalog"]["packs"])
    return (f"{p['director']}\n\n## Field reference\n{fields}\n\n## Packs\n{packs}\n\n"
            f"## Catalog\n{json.dumps({k: v for k, v in p['catalog'].items() if k != 'packs'}, ensure_ascii=False)}\n\n"
            f"## What the checker refuses, and the fix\n{rules}\n\n## Example\n"
            f"{json.dumps(p['example'], ensure_ascii=False)}\n\n## Output\n{p['output']}\n")
