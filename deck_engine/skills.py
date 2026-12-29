"""Skill pack for the model that writes specs.

A caller (DMS) fetches it with GET /skills?kind=deck|doc and puts it in the prompt, so the model
always works from the engine's current rules, catalog and field names. The engine stays keyless:
it serves text, it never calls a model. `version` is a content hash, so the caller can record
which skill version produced a deck.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import art, blocks, charts, diagrams, icons, layouts, pitch, presets, schema, story
from .style import list_packs

DIRECTOR = Path(__file__).with_name("director.md")
EXEMPLARS = Path(__file__).with_name("exemplars.json")
HOUSE = Path(__file__).with_name("house.json")


def exemplars() -> dict:
    """Packed-page exemplars for the model: what was measured on the private reference pages, the
    principles, and one working slide spec per pattern (fictional data). The file is also a deck:
    `python -m deck_engine render deck_engine/exemplars.json` shows every pattern."""
    d = json.loads(EXEMPLARS.read_text(encoding="utf-8"))
    pages = [{**s["exemplar"], "slide": {k: v for k, v in s.items() if k != "exemplar"}}
             for s in d["slides"] if s.get("exemplar")]
    return {"about": d["about"], "measured": d["measured"], "principles": d["principles"], "pages": pages}


def house() -> dict | None:
    """The house library: page patterns learned from the reference decks (work-report look: white pages,
    red mono kicker, claim title, hairline cards packed with icon, figure, body and sub-points).
    Same shape as exemplars(), plus composition rules a page must pass. Fictional data throughout;
    `python -m deck_engine render deck_engine/house.json` shows every pattern."""
    if not HOUSE.exists():
        return None
    d = json.loads(HOUSE.read_text(encoding="utf-8"))
    pages = [{**s["exemplar"], "slide": {k: v for k, v in s.items() if k != "exemplar"}}
             for s in d["slides"] if s.get("exemplar")]
    return {"about": d["about"], "style": d.get("style", {}), "measured": d["measured"],
            "principles": d["principles"], "rules": d.get("rules", []), "pages": pages}

# Field reference. Only fields the renderer reads. Kept short: it goes into every prompt.
DECK_FIELDS = {
    "spec": 'kind "deck"; story "pyramid"|"strategic-narrative"|"classic-pitch"|"pitch-yc-ten"|"pitch-traction-first"|"pitch-problem-circle"|"pitch-demo-day"; pitch (optional template id when story is already classic-pitch); auto_icons (bool); live_talk (bool, only for live-talk decks without visuals); meta {title, org, date, lang "zh"|"en", source}; style {preset, pack, seed, density "airy"|"standard"|"dense"|"packed", icon_set "house"|"lucide", icon_style "soft"|"badge"|"bare", visual_qc "warn"|"strict"|"off", transition "morph"|"fade"|"push"|"wipe", title_align "left"|"center" (centred titles; the pack default when absent)}; slides [...]. style.brand (logo, colours, fonts) belongs to the user: keep it when you edit a spec, never invent one',
    "presets": "style.preset picks the full visual family (consulting-light, dark-minimal-photo, mixed-slate, light-executive-insight, dark-tech-neon, consulting-red, minimal-light, editorial-data, bento-grid, zukai-diagram, launch-event, swiss-grid; plus variants keynote-minimal, keynote-light, bento-dark, launch-orange, data-journalism, editorial-magazine, glassmorphism, zen-image, takahashi)",
    "layout_presets": "hero_image (cover/section hero with image/art + 2-4 icon facts), icon_grid (3-6 large-icon cards), kpi_icons (icon KPI strip or 2x2/2x3 grid + quote/exhibit), process_icons (3-6 connected icon steps), chart_callout (highlighted message bar chart + 2-3 icon insight cards), photo_kpi_overlay (full-bleed image + auto contrast scrim + translucent glass KPI cards), bento (asymmetric Bento tile grid)",
    "panels": "layout 'panels': each block takes col 0|1|2 (its panel); col_weight on a panel's first block sets the panel width; "
              "in a panel, notes, tables, process and layers diagrams take the height they need and charts share the rest; "
              "a kpis block without col is a strip across the top; a callout is the takeaway band at the bottom",
    "slide": "layout; kicker (section label, e.g. '02 Growth'); title (the claim); subtitle (what the exhibit measures, unit); "
             "source (required when the slide has numbers); message (key-message bar under the title: the so-what in one sentence, "
             "figures from this slide only); blocks [...] for content layouts; any chart, table, diagram or text block takes "
             "takeaway (one line under it: what to see in it)",
    "cover": "kicker, title, subtitle, meta [{value, label}] (2-4 cells along the bottom: presenter, department, date), image {art, hero: true}",
    "section": "number ('02'), title, subtitle, kicker, image {art}",
    "agenda": "title, items [title | {title, text}], current (index of the active item)",
    "statement": "kicker, big {value, unit, label}, title (the sentence), text (one line of context), "
                 "facts [{value, unit, label, text}] (2 to 4 tiles that back the sentence; replaces the image), source, image {art}",
    "closing": "kicker, title (the decision or ask), subtitle, items [{title (the action), text (why or how much), owner, date}], "
               "kpis [{value, unit, label}] (up to 4 figures under the ask on the left: the total, the payoff), "
               "points [short lines] (up to 5, under the ask on the left)",
    "quote": "title (the quote), by",
    "kpis": "items [{label, value (string as shown), unit, delta ('+12.4%' or number), good (false when up is bad), foot, spark [numbers], icon}], style card|rule|stack|ring (ring: each figure in a circle, label and note beside it)",
    "cards": "the work-report card row: items [{icon, num ('01'), title, tag (pill beside the title), value (figure as shown), unit, "
             "label (what the figure is), chart (a mini chart spec: chart, categories, values, highlight; the tile pattern), "
             "text (2-3 sentences), points [sub-points], tags [short labels], foot (owner, date, source), tone accent|accent2|good|bad|warn|neutral, "
             "highlight (bool, the one emphasised peer), dashed (bool, optional or new item), tint lavender|cream|blue|pink|green|peach|grey}]; "
             "cols (default: up to 4 across, then rows); style outline|soft|band|top|float (white cards on a soft floor shadow); numbered (bool); connect arrow|chevron (process chain: "
             "arrows between cards in a row); rows [{label, sub, icon, tone accent|ink|accent2|soft, items [cards]}] instead of items for a "
             "row-band framework (filled label column at the left, the row's cards to its right); title. "
             "A card is never a title alone: give every card a marker (icon or num), a figure or a body, and 2-4 points (40-80 Chinese characters per card; the low end when 4 or more cards share a row or a card sits in a side column)",
    "icon": "a line icon by name (catalog.icons) on cards, kpis, bullets and events items; pick the icon that names the item's subject, never decoration",
    "chart": "chart (kind); categories [..]; values [..] for one series OR series [{name, values, type 'line' (combo only), color}]; "
             "unit; decimals; highlight (category index or name, or a list: those bars or points in the accent, the rest grey); "
             "labels (bool); legend (bool); axis (bool); y_max; value_labels all|last|highlight|false; "
             "annotations that carry the claim: cagr {from, to, label?} (growth arrow with a pill; the rate is computed when no label), "
             "notes [{at (category or index), text, series?}] (a short note with a leader line on the outlier), "
             "target {value, label} (dashed reference line), delta {from, to} (a bracket with the gap, +x (+y%)); "
             "waterfall: totals [indexes of total bars], y_min (number or 'auto': start the axis above zero so small steps "
             "on large totals show; a cut mark is drawn); line: target {value, label} (the number + target_label form also works), zero true|false (unset, a line in a narrow band far above zero, 93 to 96, starts just under the band so the change shows; true keeps zero); title; note; "
             "scatter | bubble: points [{label, x, y, size (bubble only)}] instead of categories/values, x_label, y_label, "
             "x_decimals, y_decimals, highlight [point index], zero true|false (unset, an axis whose values sit in a narrow band far above zero starts near the band), quadrants true (split at the mean) or {x, y, names [top-left, "
             "top-right, bottom-left, bottom-right]}; "
             "combo: stacked true stacks the bar series (segments with a total on top) under the line series on its own axis; "
             "payback: values [net cash flow per period, investment negative], categories [period 0 first, e.g. Y0..Y5], period ('years'); "
             "draws the flows as columns, the running total as a line and marks where it first reaches zero (Payback 2.4 years, "
             "or No payback in 5 years: never claim a payback the rows do not reach); "
             "dumbbell: exactly 2 series [before, after] over the categories (a stem per item from the first value to the second, "
             "both values labelled, the change beside the stem; % units change in pt); highlight (the item in the accent, the rest faded); "
             "change false (no change labels); target {value, label}; "
             "radar: 3 to 10 categories (the axes), 1 to 3 series (now, target, peer), max (the outer ring); "
             "gantt: categories (tasks, top to bottom), start [n], end [n] (same scale, e.g. weeks; end == start is a milestone diamond), "
             "ticks [{at, label}], min, max, today (dashed line), highlight [task index]; "
             "tornado: exactly 2 series [left, right] over the categories (a butterfly: left bars grow left, labels in the middle); "
             "stacked100: 2+ series; each category becomes shares of its total (%, the engine derives them); "
             "pareto: 1 series; the engine sorts largest first and adds a cumulative-% line on the right axis; highlight_top n; "
             "lollipop: 1 series, 2 to 20 categories: a ranking with little ink; highlight; horizontal true|false (unset, the box decides); "
             "slope: the items as categories (up to 16) with exactly 2 series [before, after]; highlight (unset, the largest change); "
             "bullet: categories, values, targets [n] (actual against plan, the gap beside it; rows that miss turn to the accent); lower_is_better true; max; "
             "waffle: 1 to 3 categories with shares of 100 as 100 squares; notes [one line each]; shares that add up past 100 get a grid each; "
             "sankey: flows [{from, to, value}] instead of categories, 2 or 3 columns, one way; highlight [node name or flow index]",
    "table": "columns [{key, label, format text|num|pct|delta|bar|spark|status|heat|mark, decimals, unit, width, align, higher_is_better}]; "
             "format pct takes the percent itself (36 shows 36.0%, not 0.36); format delta adds a sign and, unless unit is set, a % (a change in counts or money needs unit '' or its unit: net closed 3 shows +3, not +3%; percentage points take unit 'pt'); status columns colour pills by word (ok, on track, watch, "
             "risk, off track) or by tones {word: good|bad|warn|neutral} (in pack hw-report good is red and bad is slate: Chinese "
             "reports read red as the strong colour); format mark draws a cell that holds R, A, C, I, \u25cf, \u25d0, \u25cb, \u2713 or \u2717 as a chip "
             "(\"R/C\" is two): a RACI or a check matrix; "
             "rows [{key: value}]; total {key: value}; highlight_rows [index]; style lines|zebra|glass (translucent blue header, tinted key column, white gaps: the fact-table look); title",
    "bullets": "items [string | {title, text, value, num, icon}]; style dot|numbered|check; cards (bool); title",
    "text": "lead; text (string or list of paragraphs); title",
    "callout": "label ('So what'); text; tone accent|soft|ink|lift (grey box on a drop shadow, bold text: the takeaway box); at 'top' for a lead band under the title (default: takeaway band at the bottom)",
    "big_number": "value, unit, label, text",
    "events": "items [{title, text, value, tone good|bad|accent|warn|neutral, icon}]; title",
    "timeline": "items [{when, title, text, current}]",
    "diagram": "diagram cycle|pyramid|funnel|process|matrix|house|layers|arch|delta|stairs|hub|treemap|swimlane|decision|org|fishbone|mindmap|venn|onion|versus|roadmap|tree. Words without numbers have a drawing of their own: who does which step swimlane, what if decision, why fishbone, who reports to whom org, topics mindmap, what is shared venn, inside what onion, two options versus, phases with dates roadmap; process is for one plain chain only. Each kind has its own list: "
               "cycle nodes [{label, sub, text}] + center (text in the middle); pyramid and funnel levels [{label, title, text}]; "
               "process steps [{label, icon, items | text, figure, figure_label}] (figure: the measure of that step, e.g. 5 days, shown at the foot of its card: steps with a figure, or cards true, become cards down to the panel bottom) + active (index of the step in the accent, default the last) or all_accent true; "
               "matrix items [{title, text}] + x_label, y_label; house rows [{label, sub, weight, items [{title, text, icon, items}]}]; "
               "layers layers [{label, items [...], icon}]; treemap items [{label, value, note}] + unit, highlight (index of the accent cell, default 0; up to 12 cells, area = share); "
               "arch (layered solution architecture, the densest page in real solution decks): bands [{label, style dashed|tint|plain, "
               "tone blue|green|teal|purple|orange|accent, groups [{title, chips [string | {text, n (numbered red marker), tone, soft}], "
               "tone, chip_tone, n, w (relative width), note}]}] top to bottom (channels, apps, platform, data, infrastructure), "
               "side {title, items, tone} (a rail on the right: storage, security, operations), legend [{n | tone, dash, text}]; "
               "4-6 bands, 2-4 groups per band, 3-8 chips per group; mark what is new or in scope with n and explain each n in the legend "
               "(numbered chips turn solid red and the rest go light, so red itself means new); side items may be {text, note} and line up "
               "with the bands when there is one item per band; "
               "delta (evidence grid of before/after pairs: the growth page): items [{title, unit, from {label, value}, to {label, value}, "
               "rate (CAGR 30% | -62%), note (one fact under the pair, 6-16 characters), series [values between the two points], "
               "series_labels}] + cols; 4-9 items, each a different metric; the numbers live in the circles, not in sentences; "
               "stairs (maturity staircase: where we are and what the next step needs): stages [{label (2-6 characters), text (what is "
               "true at this stage, with a number or a date)}] 3-5 rising, x {label, marks [{char, label}]} (point, line, plane, body), "
               "y {label, levels [{icon, label}]}; "
               "hub (coverage round one subject): center {label, icon}, ring [2-6 short words on the inner ring], sectors [{label, icon}] "
               "6-10, items [{title (same as a sector label, so it sits beside that sector), text (one line with a number)}]; "
               "swimlane lanes [2-6 roles], steps 3-12 in order [{label, text, lane (index or name), check true (a decision), to [step index, or {step, label}] "
               "(unset, the next step)}], phases [{label, span (number of steps)}]; "
               "decision nodes 4-12 [{id, label, text, kind start|step|check|end}], edges [{from, to, label (yes, no)}]; "
               "org root {label, sub, items, children [the same, 3 levels, 18 boxes in all]}; "
               "fishbone head (the problem), bones 3-8 [{label, items}]; mindmap center, branches 3-8 [{label, items}]; "
               "venn sets 2-3 [{label, items}], overlap {label, items}; onion rings 3-5 [{label, text}] from the outside in; "
               "versus left {title, sub}, right {title, sub}, rows 3-8 [{label (the aspect), left, right, better left|right}]; "
               "roadmap phases 3-6 [{when, label, items, current true}]; "

               "tree (org or role chart): root {label, sub (name or one line), accent, children [{label, sub, accent, children "
               "[{label, sub, accent}]}]}: two levels under the root, at most 8 boxes per level; accent true marks the node the "
               "slide is about (a new role, the unit in question)",
    "transition": "deck style.transition morph|fade (or per slide transition): PowerPoint morph with a fade fallback. Give a block "
                  "morph \"id\" on two slides in a row and PowerPoint moves, resizes or retypes it between them (zoom into a detail, "
                  "move the highlight, count a number up); slide titles morph by themselves. push|wipe take {kind, dir left|right|up|down, ms}. "
                  "slide animations [{target title|blocks[n]|boxes[n], type entrance|emphasis|exit, effect appear|fade|fly|wipe|zoom "
                  "(emphasis pulse|grow|spin), trigger click|with|after, delay ms, duration ms, dir left|right|top|bottom}] play in order; "
                  "native PowerPoint animations",
    "flow": "bullets flow true|false: a numbered list of 2-6 items in a wide, low box runs across as a timeline (number on a rail, "
            "label, one line) automatically; flow false keeps it a column",
    "panel": "any panelled block (chart, table, text, bullets, diagram, events, timeline) takes panel filled|outline|glass|strip|none, or the layered looks measured on real decks: fade (thin frame, heading on a grey strip fading to clear behind a red bar: the section heading of dense text pages), halo (white on a soft all-round shadow, no border), lift (white on a drop shadow down-right). Use one panel look per slide, fade for text-heavy pages, halo or lift to separate panels without lines",
    "tint": "any panelled block takes tint lavender|cream|blue|pink|green|peach|grey: a pastel zone that groups its content (one hue per group)",
    "image": "src (asset file or data: URI) + licence ('CC0'|'Pexels'|'own'|'ai'|'client'), kind 'photo'|'screenshot'|'art'|'ai' (when kind or licence is 'ai', generator is required and prompt_note optional), frame 'browser'|'rounded'|'border' (for finished product screenshots), or art (procedural); caption. marks [{shape box|circle|arrow|bracket, at [x, y, width, height] as shares of the picture 0 to 1 (an arrow only [x, y]), label = the exact name of the thing, text = what to see or do there}], 9 at most: numbered, named, native in PowerPoint; a mark without an exact name ('here', 'box 1') is refused. Use it for site photos, screenshots and drawings, and only where you know the place in the picture",
    "image_cards": "frame 'browser'|'rounded'|'border', items [{image {art | src+licence}, icon, kicker, title, text, badge}]",
    "quote_block": "text, by",
    "slide": "every slide also takes: kicker (chapter name, '1.2 · section'), subtitle (scope, unit, date), message (the one-line key point "
             "under the title), source (a source line; every slide with figures needs one), notes (speaker notes, not shown), tab (index of "
             "the section tab to light in packs with section tabs). Slides are counted from 1 including cover and section slides. links [{from, to}] (block indexes): a round arrow between two neighbouring panels, side by side or one above the other, for cause and effect or before and after",
    "weight": "any block takes weight (relative share of its stack or row, default 1); use it only to fix a squeezed block",
    "zones": "a zone is one block, one card of a cards block, one row of a house or layers diagram, or the message bar. Dense pages "
             "want 3+ zones, packed pages 5+. To add a zone add a card or a callout; never a second table or chart into a full column",
    "capacity": "what fits on a packed 1920x1080 content slide with title, message and a takeaway callout: one chart + one table side "
                "by side; or a table of up to 8 rows + a side column of 2 KPI tiles or 3 bullets (one of the two, not both); or 4 cards of 40-60 characters + "
                "a chart; or an arch of 4 bands x 3 groups x 3-4 chips + a 4-item side column. Layout table puts the first block "
                "(the table) on the left 72% and stacks every other block in the right column",
    "inline": "**bold**, ==accent highlight== (once per title), \\n line break",
}

DOC_FIELDS = {
    "spec": 'kind "doc"; meta {title, subtitle, org, date, lang, source, short_title (running header), issuer, doc_no, to, signer, sign_date}; '
            'style {pack gov-official|report-blue|memo, chapter_break true|false (unset: report-blue starts each chapter on a new page unless most chapters are short, then they follow on)}; body [...]',
    "heading": "level 1-4, text (numbering is automatic: do not type 1. or 一、)",
    "paragraph": "text (supports **bold** and ==highlight==)",
    "bullets": "items [string]",
    "kpis": "items [{label, value, unit, delta}]",
    "chart": "same fields as the deck chart, plus caption, source, ratio (height / width, default 0.5)",
    "table": "columns [{key, label, format, width}], rows, total, caption, source",
    "callout": "label, text",
    "quote": "text, by",
    "image": "src + licence or art; caption; marks as on a slide (box, circle, arrow, bracket, each with its exact name)",
    "pagebreak": "{}",
    "toc": "{} (report-blue adds one automatically)",
}

# What /check fails or warns on, and the fix a writer should make. Mirrors critic.py and story.py.
RULES = [
    {"rule": "overflow", "severity": "fail", "fix": "Text does not fit its box. Cut words, split the slide, or use fewer blocks. In a document: the table is wider than the page, so drop columns or split it into two tables."},
    {"rule": "offslide", "severity": "fail", "fix": "Something sits outside the 1920x1080 slide. Use fewer items or a roomier layout."},
    {"rule": "min_font", "severity": "fail", "fix": "Text fell below 14px. Shorten labels and cut items so nothing has to shrink."},
    {"rule": "contrast", "severity": "fail", "fix": "Text colour is too close to its background. Drop custom colours; let the pack colour it."},
    {"rule": "title", "severity": "fail", "fix": "Every content slide needs a title: aim for one line of 25-32 Chinese characters (about 14 English words); never more than 2 lines or 34 characters."},
    {"rule": "placeholder", "severity": "fail", "fix": "Remove TODO, TBD, XXX, lorem ipsum, ??? or 待补."},
    {"rule": "ungrounded", "severity": "fail", "fix": "Keep the SQL result_id the evidence carried on every chart, KPI strip and table. Copy it; do not drop it."},
    {"rule": "shrunk", "severity": "fail when still overflowing, else warn", "fix": "The text had to shrink. Cut it by a third."},
    {"rule": "evidence", "severity": "warn", "fix": "A number in the title is not in the slide's data. Use a number that the chart, KPIs or table show."},
    {"rule": "action_title", "severity": "warn", "fix": "The title is a topic label. State the finding with a number or a verb."},
    {"rule": "source", "severity": "warn", "fix": "Slides with charts, KPIs or tables need a source line."},
    {"rule": "coverage", "severity": "warn", "fix": "The page looks empty. Add the supporting evidence or choose a denser layout."},
    {"rule": "thin", "severity": "warn (dense and packed decks)", "fix": "The page says too little for its density. Add a KPI strip, a second exhibit, a table, reading notes under each exhibit and a takeaway; see the exemplars."},
    {"rule": "sparse", "severity": "warn", "fix": "A card is mostly empty. For a table: add the rest of the rows the evidence has, a total row or a takeaway, or put the table under the chart (layout auto). For cards: give each card a figure with its caption, 2-4 points, tags or a mini chart; or use fewer cards (cols) and add a second zone (a chart, a table or a takeaway callout) under them. For a timeline: give each phase its deliverables, owner or cost, or put a table or KPI strip with it."},
    {"rule": "rhythm", "severity": "warn", "fix": "Third slide of the same family in a row. Change one to a statement, framework or table."},
    {"rule": "page_repeat", "severity": "warn (studio decks)", "fix": "A slide has the same page shape as the one before it. Change this one to the page type the line names (a timeline, a comparison table, a before/after page, a statement), keeping its claim and figures."},
    {"rule": "page_variety", "severity": "deck warn (studio decks, 8+ slides)", "fix": "Fewer than 5 page types in the deck. Turn the slides the line names into other page types that fit their claims."},
    {"rule": "banned_word", "severity": "warn", "fix": "Marketing word. Say what was done and what changed."},
    {"rule": "ai_tell", "severity": "warn", "fix": "A phrase that marks generated text. Rewrite as the fact: what moved, from what to what, who did it, by when."},
    {"rule": "question_head", "severity": "warn", "fix": "A heading written as a question. Write the answer as the heading (a noun phrase or a claim)."},
    {"rule": "repeat", "severity": "warn", "fix": "The same figure in three or more blocks. Keep it in the graphic that proves it and in the title at most; use the space for another fact."},
    {"rule": "empty_area", "severity": "warn (fail on craft/preset ceiling)", "fix": "Slide has too many ink-free cells or a large empty rectangle. Add structured rows, viz bands, charts, rings, or full-bleed imagery into the open space."},
    {"rule": "visual_min", "severity": "warn (fail when visual_qc is strict)", "fix": "Every slide needs at least 1 visual. Add an icon to each card or item (or set auto_icons: true), or add an image, chart, diagram or KPI tile."},
    {"rule": "visual_target", "severity": "warn (fail below preset floor)", "fix": "Slide has fewer visual elements than the preset expects (16+ for huawei-dense, 6+ for pitch-light). Use a Set A/B archetype or add numbered badges, chips, icons and charts."},
    {"rule": "visual_share", "severity": "deck warn", "fix": "Too few slides carry an icon or image. Add icons to cards, KPIs and steps (or set auto_icons: true) or add a hero/spotlight image."},
    {"rule": "word_density", "severity": "warn", "fix": "Too many words for the chosen style preset. Cut prose and move detail into structured KPIs, cards or tables."},
    {"rule": "narrative_opening", "severity": "warn", "fix": "In strategic-narrative, open with the shift in the buyer's world before naming product features."},
    {"rule": "narrative_evidence", "severity": "deck warn", "fix": "In strategic-narrative, include an evidence slide with real figures or a labelled product demo."},
    {"rule": "pitch_traction", "severity": "deck warn", "fix": "In classic-pitch, include a results or traction slide with concrete figures."},
    {"rule": "pitch_length", "severity": "deck warn", "fix": "Keep the main pitch near 10 slides (15 at most). Move detail to an appendix after the ask."},
    {"rule": "pitch_ask_last", "severity": "deck warn", "fix": "Put the ask on the last slide before any appendix."},
    {"rule": "pitch_appendix", "severity": "warn", "fix": "Appendix slides go after the ask, never before it."},
    {"rule": "pitch_beats", "severity": "deck warn", "fix": "Cover every beat the named pitch template requires (see catalog.pitch_templates)."},
    {"rule": "pitch_open", "severity": "deck warn", "fix": "A traction-first pitch puts a concrete figure on the cover or the next slide."},
    {"rule": "pitch_circle", "severity": "deck warn", "fix": "A problem-circle pitch brings a word from the problem title back onto the ask."},
    {"rule": "pitch_one_idea", "severity": "warn", "fix": "One idea per slide: cut the title to 14 English words or 34 Chinese characters."},
    {"rule": "pitch_plain", "severity": "warn", "fix": "Every content slide needs a visual: icon, chart, diagram, image or KPI tile."},
    {"rule": "pitch_words", "severity": "warn", "fix": "Cut body text. A live pitch slide should stay near 40 words; this template warns above its cap."},
    {"rule": "pitch_repeat", "severity": "warn", "fix": "Two neighbouring slides use the same page shape. Give this beat a different layout (statement, process, versus, chart, person rows, ask)."},
    {"rule": "pitch_empty", "severity": "warn", "fix": "A card is mostly empty: add a figure, 2-4 points or tags, or size the card to its content so it is not stretched over a blank column."},
    {"rule": "answer_first", "severity": "warn", "fix": "The first content slide states the answer (the main finding with its number), then the support follows."},
    {"rule": "signpost", "severity": "deck warn", "fix": "Decks over 6 slides need signposts: an agenda slide or section slides between chapters (an answer-first summary does not count)."},
    {"rule": "repeat_claim", "severity": "deck warn", "fix": "Two titles make the same claim. Merge them or sharpen one."},
    {"rule": "ending", "severity": "deck warn", "fix": "End on a decision, an ask or next steps with owners and dates."},
    {"rule": "misquote", "severity": "fail (studio)", "fix": "Words in quotation marks must be a passage's own words. Copy them from the passage, or drop the quotation marks and say it in your own words only if a passage supports it."},
    {"rule": "cite_missing", "severity": "warn (studio)", "fix": "The slide uses a passage of the user's files it does not cite. Add the passage id named in the line to the slide's \"cite\" list and the file to its source line."},
    {"rule": "cite", "severity": "warn (studio)", "fix": "A cite must be a passage id from the files (E1, E2, ...). Remove ids that are not passages."},
    {"rule": "caption", "severity": "warn (docs)", "fix": "Every chart, table and image in a document needs a caption."},
    {"rule": "double_number", "severity": "fail (docs)", "fix": "Delete the number typed at the start of the heading text (一、, （一）, 第一章, 1., 2.1); the pack numbers headings itself. To keep a typed number, set \"number\": false on that heading."},
    {"rule": "blank_page", "severity": "fail (docs)", "fix": "A page of the document has nothing on it: remove the pagebreak block before it, or give the page its text."},
    {"rule": "page_break", "severity": "warn (docs)", "fix": "Remove the pagebreak block named in the line: the page starts there anyway."},
    {"rule": "figure_height", "severity": "warn (docs)", "fix": "The figure is taller than a page with its caption, so it is drawn smaller: lower its \"ratio\"."},
    {"rule": "heading_skip", "severity": "warn (docs)", "fix": "Headings go one level at a time (1 then 2), never 1 then 3."},
    {"rule": "dense_fill", "severity": "fail (studio, dense and packed decks)", "fix": "Fill the body to the footer: add evidence blocks (KPI cards, a table, takeaway cards, a callout band) where the page stands empty."},
    {"rule": "dense_empty_quarter", "severity": "fail (studio, dense and packed decks)", "fix": "A quarter of the body is blank (the line says where): put a block there or widen a neighbour."},
    {"rule": "dense_blocks", "severity": "fail (studio, dense and packed decks)", "fix": "Carry 6+ distinct blocks on a dense or packed page: KPI rail, exhibits with notes, reading cards or a table, a callout band."},
    {"rule": "dense_overlap", "severity": "fail (studio, dense and packed decks)", "fix": "Give every block its own cell of the grid."},
    {"rule": "dense_aligned", "severity": "fail (studio, dense and packed decks)", "fix": "Line block edges up on one grid (shared left and right edges)."},
    {"rule": "dense_min_font", "severity": "fail (studio, dense and packed decks)", "fix": "Nothing under 14px: shorten words or drop items."},
    {"rule": "dense_source", "severity": "fail (studio, dense and packed decks)", "fix": "A slide with figures names its source."},
    {"rule": "dense_chart_height", "severity": "fail (studio, dense and packed decks)", "fix": "A chart under 35% of the content height needs a table or reading cards beside it, or more height."},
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
         "message": "Online sales rose from 2.0m in 2024 to 4.1m in 2026; delivery and checkout drove it.",
         "blocks": [{"type": "chart", "chart": "column", "categories": ["2024", "2025", "2026"],
                     "values": [2.0, 3.0, 4.1], "highlight": [2], "decimals": 1,
                     "takeaway": "2026 added 1.1m, more than 2025 did"},
                    {"type": "bullets", "style": "numbered", "title": "Drivers",
                     "items": [{"title": "Mobile checkout", "text": "Conversion up after the redesign"},
                               {"title": "Same-day delivery", "text": "Three cities live"}]}]},
        {"layout": "closing", "title": "Decision: fund same-day delivery in two more cities",
         "items": [{"title": "City plan for two more cities", "owner": "Ops lead", "date": "15 Dec"},
                   {"title": "Budget memo", "owner": "Finance", "date": "20 Dec"}]},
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
    return {"packs": list_packs(), "presets": presets.list_presets(),
            "layouts": {"content": list(layouts.CONTENT), "full": list(layouts.FULL), "presets": list(layouts.LAYOUT_PRESETS)},
            "story_structures": story.list_stories(), "pitch_templates": pitch.list_templates(),
            "icon_sets": list(icons.ICON_SETS),
            "blocks": list(blocks.TYPES), "doc_blocks": list(schema.DOC_BLOCKS), "charts": list(charts.KINDS),
            "diagrams": list(diagrams.KINDS), "art": list(art.KINDS), "icons": list(icons.NAMES)}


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
    if kind == "deck":
        body["exemplars"] = exemplars()
        h = house()
        if h:
            body["house"] = h
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    body["version"] = digest[:12]
    return body


FIX = {r["rule"]: r["fix"] for r in RULES}


OVER = re.compile(r"blocks\[(\d+)\][^\n]*?overflows by (\d+)px")
# which block goes first when a slide holds more than fits: prose before evidence, a second exhibit before the first
DROP_ORDER = ("bullets", "text", "events", "timeline", "callout", "image_cards", "diagram", "chart", "table", "kpis")


def _block_desc(b: dict) -> str:
    t = b.get("type", "?")
    if t == "chart":
        n = len(b.get("categories") or b.get("points") or (b.get("series") or [{}])[0].get("values") or [])
        return f"{b.get('chart', 'chart')} chart" + (f", {n} points" if n else "")
    if t == "table":
        return f"table, {len(b.get('rows') or [])} rows x {len(b.get('columns') or [])} columns"
    n = len(b.get("items") or b.get("steps") or [])
    return t + (f" x{n}" if n else "")


def overflow_plan(report: dict, spec: dict | None) -> list[str]:
    """A slide that overflows by more than words can close: what it holds, how far over, what to drop or move.
    The studio's model trimmed words for two rounds on a stack of chart, table, steps and callout 116px over."""
    out = []
    slides = (spec or {}).get("slides") or []
    for s in report.get("slides") or []:
        over: dict[int, int] = {}
        for x in s.get("issues") or []:
            m = OVER.search(x.get("msg", "")) if x.get("rule") == "overflow" and x.get("severity") == "fail" else None
            if m:
                over[int(m.group(1))] = max(over.get(int(m.group(1)), 0), int(m.group(2)))
        total = sum(over.values())
        i = s.get("i", 0)
        if total < 40 or i >= len(slides):
            continue
        blocks = [b for b in slides[i].get("blocks") or [] if isinstance(b, dict)]
        held = "; ".join(f"blocks[{k}] {_block_desc(b)}" for k, b in enumerate(blocks))
        if len(blocks) < 2:
            fix = "split it over two slides, or cut its rows or items by a third"
        else:
            rank = {t: n for n, t in enumerate(DROP_ORDER)}
            data = [k for k, b in enumerate(blocks) if b.get("type") in ("chart", "table", "kpis")]
            cands = [k for k in range(len(blocks)) if not (len(data) == 1 and k == data[0])]
            k = min(cands, key=lambda k: (rank.get(blocks[k].get("type"), len(rank)), -k))
            fix = f"drop blocks[{k}] ({_block_desc(blocks[k])}) or move it to a slide of its own"
            tables = [(j, b) for j, b in enumerate(blocks) if b.get("type") == "table" and j != k]
            for j, b in tables[:1]:
                cols, rows = len(b.get("columns") or []), len(b.get("rows") or [])
                if cols > 4:
                    fix += f"; or cut the table in blocks[{j}] to 4 columns"
                elif rows > 5:
                    fix += f"; or cut the table in blocks[{j}] to 5 rows"
        out.append(f"fail slide {i + 1} (too_much): the blocks need about {total}px more than the slide has; trimming "
                   f"words will not close that. It holds: {held}. Fix: {fix}.")
    return out


def repair_notes(report: dict, warns: bool = True, spec: dict | None = None) -> list[str]:
    """One line per problem, worded for the model that must fix the spec. Fails first. With the spec, a slide
    that overflows by more than words can fix also gets a plan (overflow_plan)."""
    out: list[str] = overflow_plan(report, spec) if spec else []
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


HOUSE_FULL = {"tldr-banner-kpis-pillars", "icon-stats-plus-annotated-chart", "process-chain-plus-side-rail",
              "iron-triangle-role-cards", "register-table-status-pills", "decision-ask-register"}


def _sketch(slide: dict) -> str:
    """One line per house slide: its layout and blocks with the options that shape them."""
    parts = []
    for b in slide.get("blocks", []):
        t = b.get("type", "?")
        opt = [b[k] for k in ("chart", "diagram", "style") if isinstance(b.get(k), str)]
        n = len(b.get("items") or b.get("rows") or b.get("steps") or b.get("bands") or b.get("layers") or [])
        extra = [k for k in ("connect", "highlight", "cagr", "notes", "target", "delta", "tint", "takeaway") if b.get(k)]
        icons = any(isinstance(i, dict) and i.get("icon") for i in (b.get("items") or []))
        parts.append(t + (f":{'/'.join(opt)}" if opt else "") + (f" x{n}" if n else "")
                     + (" +icons" if icons else "") + (f" ({', '.join(extra)})" if extra else ""))
    return f"[{slide.get('layout', 'auto')}] " + "; ".join(parts)


def prompt(kind: str = "deck") -> str:
    """The pack as one system-prompt string (for callers that do not want to assemble it)."""
    p = pack(kind)
    fields = "\n".join(f"- {k}: {v}" for k, v in p["fields"].items())
    rules = "\n".join(f"- {r['rule']} ({r['severity']}): {r['fix']}" for r in p["rules"])
    packs = "\n".join(f"- {x['name']}: {x['label']}" for x in p["catalog"]["packs"])
    ex = ""
    if p.get("exemplars"):
        e = p["exemplars"]
        pages = "\n".join(f"### {x['id']}\n{x['pattern']}\nUse when: {x['use_when']}\nMoves: {' '.join(x['moves'])}\n"
                          f"{json.dumps(x['slide'], ensure_ascii=False)}" for x in e["pages"])
        ex = (f"## Packed-page exemplars (density \"packed\")\n{e['about']}\n\nMeasured on the reference pages:\n"
              + "\n".join(f"- {k}: {v}" for k, v in e["measured"].items()) + "\n\nPrinciples:\n"
              + "\n".join(f"- {x}" for x in e["principles"]) + f"\n\n{pages}\n\n")
    if p.get("house"):
        h = p["house"]
        # Every pattern with its block sketch; the full spec only for a few that teach the most
        # (the prompt stays small: the whole library is in the /skills JSON under "house").
        pages = "\n".join(f"### {x['id']}\n{x['pattern']}\nUse when: {x['use_when']}\nMoves: {' '.join(x['moves'])}\n"
                          f"Blocks: {_sketch(x['slide'])}"
                          + (f"\n{json.dumps(x['slide'], ensure_ascii=False)}" if x["id"] in HOUSE_FULL else "")
                          for x in h["pages"])
        ex += (f"## House library (pack {h['style'].get('pack', 'hw-report')}): patterns learned from the reference decks\n"
               f"{h['about']}\n\nMeasured on the reference pages:\n"
               + "\n".join(f"- {k}: {v}" for k, v in h["measured"].items()) + "\n\nPrinciples:\n"
               + "\n".join(f"- {x}" for x in h["principles"])
               + ("\n\nEvery page passes:\n" + "\n".join(f"- {x}" for x in h["rules"]) if h["rules"] else "")
               + f"\n\n{pages}\n\n")
    return (f"{p['director']}\n\n## Field reference\n{fields}\n\n## Packs\n{packs}\n\n"
            f"## Catalog\n{json.dumps({k: v for k, v in p['catalog'].items() if k != 'packs'}, ensure_ascii=False)}\n\n"
            f"## What the checker refuses, and the fix\n{rules}\n\n{ex}## Example\n"
            f"{json.dumps(p['example'], ensure_ascii=False)}\n\n## Output\n{p['output']}\n")
