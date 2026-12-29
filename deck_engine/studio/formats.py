"""Deck formats: what the deck is for. A format sets structure, length, density and words per slide;
a pack (the look) sets colours and type. The same story told as a pitch and as a management review
has different slides, not just different colours.

Each format carries a guide for the model, a default pack and density, and three preview slides
(fictional data, labelled) that show its structure. The studio renders previews per pack on demand.
"""
from __future__ import annotations

import copy

SRC = "Example data, not real."

FORMATS: dict[str, dict] = {
    "review": {
        "label": "Management review", "pack": "huawei-red", "density": "dense", "slides": "10 to 14",
        "about": "Dense, answer first. KPIs, charts and tables on every page, an action title with its figure, a source line.",
        "guide": (
            "A management or business review for leaders who read every page. Answer first: slide 2 states the answer with "
            "its key figures. Content slides are dense (3 to 6 zones): a claim title with its number, a message bar, 2 to 3 "
            "exhibits (KPIs, chart, table with totals), numbered findings with values, a callout with the action. Use dashboard, "
            "chart_drivers, exhibits, table and framework layouts; a section slide before each part in decks over 10 slides. "
            "End on the decisions with owner and date."),
        "preview": [
            {"layout": "cover", "kicker": "Operations review · Q3", "title": "Two sites near capacity;\n==three moves free 18%==",
             "subtitle": "What changed this quarter and the three decisions we need", "image": {"art": "skyline", "hero": True},
             "meta": [{"value": "Nov 2026", "label": "Date"}, {"value": "Ops committee", "label": "For"}]},
            {"layout": "dashboard", "kicker": "01 Overview", "title": "Throughput up ==12.4%==, cost per order down 6%",
             "message": "Volume grew faster than cost: automation at two sites carried the gain.", "source": SRC,
             "blocks": [
                 {"type": "kpis", "items": [{"label": "Orders", "value": "1.28", "unit": "m", "delta": "+12.4%"},
                                            {"label": "Cost per order", "value": "4.62", "unit": "RM", "delta": "-6.0%"},
                                            {"label": "On time", "value": "96.1", "unit": "%", "delta": "+1.8pt"},
                                            {"label": "Utilisation", "value": "88", "unit": "%", "delta": "+4pt"}]},
                 {"type": "chart", "chart": "column", "title": "Orders by month", "note": "thousand",
                  "categories": ["Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], "values": [182, 196, 204, 221, 233, 246],
                  "highlight": [5]},
                 {"type": "table", "title": "By site", "columns": [{"key": "s", "label": "Site"}, {"key": "u", "label": "Load", "format": "num"},
                                                                   {"key": "d", "label": "Change", "format": "delta"}],
                  "rows": [{"s": "North", "u": 97, "d": 6.2}, {"s": "Central", "u": 93, "d": 4.1}, {"s": "South", "u": 71, "d": -2.3}]}]},
            {"layout": "chart_drivers", "kicker": "02 Capacity", "title": "North and Central are ==97% and 93%== full",
             "source": SRC,
             "blocks": [
                 {"type": "chart", "chart": "hbar", "categories": ["North", "Central", "East", "West", "South"],
                  "values": [97, 93, 86, 78, 71], "unit": "%", "highlight": [0, 1]},
                 {"type": "bullets", "style": "numbered", "items": [
                     {"title": "Move overflow south", "text": "South has 29% free; two trucks a day cover it.", "value": "29%"},
                     {"title": "Re-slot slow movers", "text": "Frees racking at North within four weeks.", "value": "-6pt"},
                     {"title": "Defer Q1 intake", "text": "Shift 8% of inbound to January.", "value": "-8%"}]},
                 {"type": "callout", "label": "So what", "text": "Approve the South transfer this week."}]},
        ],
    },
    "pitch": {
        "label": "Pitch", "pack": "cinematic-blue", "density": "airy", "slides": "8 to 12",
        # one idea per slide: a big number with its side facts, or one chart, fills a slide (scale round 2 scored a
        # clean pitch 75 on content against the 8-a-slide target of a review)
        "info": 4, "content_layouts": ["statement"],
        "about": "Few words, one big idea per slide. Big numbers, strong images, ends on the ask.",
        "guide": (
            "A pitch to win support (investors, a client, a sponsor). One idea per slide, titles of 8 words or fewer, at most "
            "25 words of body per slide, no dense tables, no text-only content slide. "
            "Default story is classic-pitch. Prefer a named template in `story` (or `pitch`): "
            "`pitch-yc-ten` (ten slides: intro, problem, solution, market, model, traction, competition, team, financials, ask), "
            "`pitch-traction-first` (open with the strongest figure), `pitch-problem-circle` (name the pain, bring it back on the ask), "
            "`pitch-demo-day` (7 to 8 slides for a live room). "
            "Layouts per beat: cover or hero_image with a one-line pitch and 2 or 3 icon facts; problem as spotlight "
            "(one visual plus stacked cards); solution as a versus diagram; "
            "product as a process diagram with a framed product visual; market as statement with TAM/SAM/SOM; "
            "model as a process flow; traction as a growth chart plus KPIs; "
            "competition as a comparison table; team as stacked person rows (role tag, one credential); "
            "financials as a plan chart; ask as closing with amount, use of funds and the next milestone. "
            "Two neighbours never share the same page shape. "
            "Appendix only after the ask. An emailed read-ahead may use more facts on each slide; a live deck stays visual. "
            "End on the ask with the amount or decision."),
        "preview": [
            {"layout": "cover", "kicker": "Proposal · 2027", "title": "Warehouses that\n==plan themselves==",
             "subtitle": "Fictional company, example deck", "image": {"art": "rays", "hero": True}},
            {"layout": "statement", "kicker": "The problem", "big": {"value": "31", "unit": "%", "label": "of rack space sits idle"},
             "title": "Planners still balance sites ==by hand==", "text": "Every week, in spreadsheets, after the problem.",
             "source": SRC, "image": {"art": "aisles"}},
            {"layout": "closing", "title": "We ask for a 12-week pilot", "subtitle": "Two sites, one dashboard, a go or no-go in March",
             "items": ["Week 1: data access and baseline", "Week 6: first automatic transfer plan", "Week 12: results and decision"]},
        ],
    },
    "proposal": {
        "label": "Business proposal", "pack": "huawei-review", "density": "standard", "slides": "10 to 14",
        "about": "Problem, options, scope, plan, price, next steps. Clear and persuasive.",
        "guide": (
            "A business proposal that asks the reader to approve or buy. Story: the situation and need, objectives, the "
            "options considered and the recommended one, scope and deliverables (columns of 3), approach and timeline "
            "(process diagram or timeline), team and governance, commercials (a table with totals), risks and how they are "
            "handled, why us, next steps with dates. Standard density: one exhibit and its notes per slide."),
        "preview": [
            {"layout": "cover", "kicker": "Proposal", "title": "Automating the North site:\n==scope, plan and price==",
             "subtitle": "For the operations committee. Fictional example.",
             "meta": [{"value": "Dec 2026", "label": "Date"}, {"value": "Ops committee", "label": "For"}]},
            {"layout": "columns", "kicker": "Scope", "title": "Three workstreams, ==one owner each==", "blocks": [
                {"type": "bullets", "num": "01", "title": "Slotting", "style": "dot", "items": [
                    {"title": "Deliver", "text": "Re-slot 4,000 SKUs by velocity"}, {"title": "Done when", "text": "Pick path down 20%"},
                    {"title": "Owner", "text": "Site lead"}]},
                {"type": "bullets", "num": "02", "title": "Automation", "style": "dot", "items": [
                    {"title": "Deliver", "text": "Goods-to-person for fast movers"}, {"title": "Done when", "text": "300 lines an hour"},
                    {"title": "Owner", "text": "Engineering"}]},
                {"type": "bullets", "num": "03", "title": "Planning", "style": "dot", "items": [
                    {"title": "Deliver", "text": "Weekly transfer plan across sites"}, {"title": "Done when", "text": "No site over 92%"},
                    {"title": "Owner", "text": "Planning"}]}]},
            {"layout": "split", "kicker": "Plan and price", "title": "Live in ==16 weeks== for RM 1.9m", "source": SRC, "blocks": [
                {"type": "diagram", "diagram": "process", "steps": [
                    {"title": "Design", "text": "Weeks 1-4", "items": ["6 workshops with planners", "Target process signed off", "Data sources mapped"]},
                    {"title": "Build", "text": "Weeks 5-11", "items": ["Slotting rules and screens", "Links to the order system", "Test plan of 120 cases"]},
                    {"title": "Pilot", "text": "Weeks 12-14", "items": ["One warehouse, two shifts", "Pick rate checked daily", "Fixes before roll-out"]},
                    {"title": "Go live", "text": "Weeks 15-16", "items": ["All four warehouses", "Hypercare for 2 weeks", "Hand-over to support"]}]},
                {"type": "table", "columns": [{"key": "i", "label": "Item"}, {"key": "c", "label": "RM k", "format": "num"}],
                 "rows": [{"i": "Software", "c": 620}, {"i": "Equipment", "c": 980}, {"i": "Services", "c": 300}],
                 "total": {"i": "Total", "c": 1900}}]},
        ],
    },
    "report": {
        "label": "Analytical report", "pack": "research", "density": "packed", "slides": "12 to 20",
        "about": "Exhibit pack: two exhibits a page, a takeaway on each, appendix tables. For readers who study it.",
        "guide": (
            "An analytical report read on paper or screen, not presented. Packed density: each page carries a claim title, "
            "two exhibits (charts or tables) each with its takeaway, and a callout with the conclusion. Use exhibits, panels, "
            "table and chart_drivers layouts. Put methodology and full tables in an appendix section. Every page has a source."),
        "preview": [
            {"layout": "cover", "kicker": "Research note", "title": "Where the capacity went:\n==a site-by-site look==",
             "subtitle": "Fictional data for illustration", "image": {"art": "mesh", "hero": True}},
            {"layout": "exhibits", "kicker": "Exhibit 3-4", "title": "Load rose at every site; North leads at ==97%==", "source": SRC, "blocks": [
                {"type": "chart", "chart": "line", "title": "Load by month, %", "categories": ["Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
                 "series": [{"name": "North", "values": [84, 87, 90, 92, 95, 97]}, {"name": "South", "values": [70, 71, 69, 72, 70, 71]}],
                 "takeaway": "North gained 13 points in six months."},
                {"type": "chart", "chart": "hbar", "title": "Free space, thousand pallets", "categories": ["South", "West", "East", "Central", "North"],
                 "values": [5.8, 4.4, 2.8, 1.4, 0.6], "takeaway": "South holds most of the slack."}]},
            {"layout": "exhibits", "kicker": "Appendix A", "title": "Site detail: North and Central above ==90%==", "source": SRC, "blocks": [
                {"type": "table", "columns": [{"key": "s", "label": "Site"}, {"key": "c", "label": "Capacity", "format": "num"},
                                              {"key": "l", "label": "Load", "format": "num"}, {"key": "u", "label": "Load %", "format": "num", "decimals": 0}],
                 "rows": [{"s": "North", "c": 20, "l": 19.4, "u": 97}, {"s": "Central", "c": 20, "l": 18.6, "u": 93},
                          {"s": "East", "c": 20, "l": 17.2, "u": 86}, {"s": "West", "c": 20, "l": 15.6, "u": 78},
                          {"s": "South", "c": 20, "l": 14.2, "u": 71}],
                 "total": {"s": "Total", "c": 100, "l": 85, "u": 85}},
                {"type": "chart", "chart": "hbar", "title": "Load by site, % of capacity", "categories": ["North", "Central", "East", "West", "South"],
                 "values": [97, 93, 86, 78, 71], "highlight": [0, 1], "takeaway": "North and Central run above 90%."}]},
        ],
    },
    "minimal": {
        "label": "Minimal", "pack": "editorial", "density": "airy", "slides": "6 to 10",
        # one number or one sentence per slide: a big-number statement is a content slide, and two pieces
        # of information (the number and the sentence that says what it means) fill one
        "info": 2, "content_layouts": ["statement"],
        "about": "One sentence or one number per slide. Lots of space. For talks and keynotes.",
        "guide": (
            "A minimal keynote: one sentence or one number per slide, nothing else on it. Titles are full sentences of 12 "
            "words or fewer. Use statement (big number), quote, section and closing layouts; at most two content slides, "
            "each with a single chart and no table. Put what you would say in the speaker notes, not on the slide."),
        "preview": [
            {"layout": "cover", "kicker": "Talk", "title": "Space is our ==cheapest== capacity"},
            {"layout": "statement", "big": {"value": "31", "unit": "%", "label": "of racks idle on an average day"},
             "title": "We are not full. We are ==unbalanced==.", "source": SRC},
            {"layout": "quote", "title": "We moved stock, not walls, and gained ==a site's worth== of room.", "by": "Site lead, North (fictional)"},
        ],
    },
    "defense": {
        "label": "Probation defence", "pack": "huawei-review", "density": "dense", "slides": "10 to 14",
        "about": "Probation or performance review before a panel: results with numbers, where the time went, gaps and the plan.",
        "guide": (
            "A probation defence or performance review in front of a panel (line manager, mentor, HR). The panel asks one "
            "thing: was this hire worth it, and will they be effective from here. Answer first: slide 2 is a verdict dashboard "
            "with 3 to 4 results as numbers (plans finished, exams or certifications passed, things delivered, people helped) "
            "and the one-line conclusion. Then: what I was asked to do (goals, with how each was measured); results by goal, "
            "plan against done, with the completion rate; where the time went (split by type of work, from the weekly "
            "reports), and whether that split was right; one case in depth (situation, what I did, result, what it saved); "
            "what I learned, each lesson with the change it caused (before and after); gaps I own, each with its cause and "
            "the fix already started; the next 90 days as SMART actions (what, measure, date); the support I ask for. Every "
            "claim needs a figure or a dated fact from the files; name the file in the source line. Dense, claim titles, "
            "first person, no self-praise adjectives (excellent, outstanding, hardworking): let the numbers say it. Speaker "
            "notes on every slide: what to say in 60 to 100 words, and the likely panel question with a short answer."),
        "preview": [
            {"layout": "dashboard", "kicker": "Verdict", "title": "Six weeks: ==82% of plans done==, ready for site work",
             "message": "Foundations done and tested; the gap is hands-on network design, fixed by the 90-day plan.",
             "source": SRC, "blocks": [
                 {"type": "kpis", "items": [{"label": "Plans finished", "value": "82", "unit": "%", "delta": "+32pt"},
                                            {"label": "Exams passed first time", "value": "7/8"},
                                            {"label": "Team sessions run", "value": "3"},
                                            {"label": "Tools built", "value": "2"}]},
                 {"type": "chart", "chart": "column", "title": "Plans finished by week", "unit": "%",
                  "categories": ["Wk 1", "Wk 2", "Wk 3", "Wk 4", "Wk 5", "Wk 6"], "values": [60, 50, 67, 100, 80, 82],
                  "highlight": [3]},
                 {"type": "table", "title": "Goals", "columns": [{"key": "g", "label": "Goal"}, {"key": "s", "label": "Status"}],
                  "rows": [{"g": "Delivery certifications", "s": "Done"}, {"g": "Product training and exams", "s": "Done"},
                           {"g": "Weekly report every Friday", "s": "Done, 6 of 6"},
                           {"g": "Join a live project", "s": "Agreed, starts Wk 9"},
                           {"g": "First team session", "s": "Late, set for Wk 8"}]}]},
            {"layout": "chart_drivers", "kicker": "Where the time went", "title": "==58% learning==, 12% sharing: shift to applying",
             "source": SRC, "blocks": [
                 {"type": "chart", "chart": "donut", "title": "Items by type of work", "categories": ["Learning", "Applying", "Sharing", "Review", "Admin"],
                  "values": [21, 6, 4, 4, 1]},
                 {"type": "bullets", "style": "numbered", "items": [
                     {"title": "Learning: right for weeks 1 to 4", "text": "21 of 36 items; certifications gate all site work.", "value": "58%"},
                     {"title": "Applying: too little", "text": "6 items; two plans slipped behind training.", "value": "17%"},
                     {"title": "Sharing: 4 items", "text": "Next 90 days: half of all items on a live project.", "value": "12%"}]},
                 {"type": "callout", "label": "Ask", "text": "A seat on the next site survey."}]},
            {"layout": "exhibits", "kicker": "Gaps and the next 90 days", "title": "Three gaps I own, ==four actions== with a date",
             "source": SRC, "blocks": [
                 {"type": "bullets", "style": "numbered", "title": "Gaps I own", "items": [
                     {"title": "Network design by hand", "text": "Understood in class, cannot yet draw it alone. Fix: three layouts reviewed.", "value": "Wk 8"},
                     {"title": "A promised session slipped", "text": "Training week took the slot. Fix: new date set, outline done.", "value": "Wk 8"},
                     {"title": "First practical exam failed", "text": "Careless with parameters. Fix: a written runbook, passed on retake.", "value": "Done"}]},
                 {"type": "table", "title": "Next 90 days", "columns": [{"key": "a", "label": "Action"}, {"key": "m", "label": "Measure"}, {"key": "d", "label": "Due"}],
                  "rows": [{"a": "Draw the 32, 64 and 96 card network layouts", "m": "Reviewed by mentor", "d": "Wk 8"},
                           {"a": "Run the first team session", "m": "3 feedback notes", "d": "Wk 8"},
                           {"a": "Site survey checklist for air-cooled racks", "m": "1 page, used on site", "d": "Wk 10"},
                           {"a": "Add sources to the two unsourced figures", "m": "Every figure sourced", "d": "Wk 9"},
                           {"a": "Pass the base compute certification", "m": "First attempt", "d": "Wk 11"},
                           {"a": "Pair with R&D on a live project", "m": "Role and dates agreed", "d": "Wk 12"}]},
                 {"type": "callout", "label": "Support I ask for", "text": "A seat on the next site survey and a monthly design review with my mentor."}]},
        ],
    },
    "progress": {
        "label": "Progress review", "pack": "consult", "density": "standard", "slides": "8 to 12",
        "about": "Internship, project or training review: what was done, what was learned, what is next. With a script.",
        "guide": (
            "A progress review (internship, project, training or probation) presented to supervisors. Story: introduction and "
            "role, objectives, what was done by period (timeline or events), one worked example in detail (problem, approach, "
            "result, impact), skills and learnings, plan for the rest of the period, conclusion. Standard density, plain and "
            "professional, short bullets with bold lead-ins. Add speaker notes on every slide: what to say, 60 to 120 words, "
            "first person."),
        "preview": [
            {"layout": "agenda", "title": "Contents", "items": [
                {"title": "Role and objectives", "text": "Where I sit and what I set out to do"},
                {"title": "Weeks 1 to 6", "text": "What I did and delivered"},
                {"title": "A worked example", "text": "Drawing check that prevented rework"},
                {"title": "Next steps", "text": "Plan for the remaining weeks"}]},
            {"layout": "split", "kicker": "Weeks 1 to 6", "title": "From product basics to ==a real deliverable==", "blocks": [
                {"type": "timeline", "items": [
                    {"when": "Wk 1-2", "title": "Foundations", "text": "Products, standards, drawings"},
                    {"when": "Wk 3-4", "title": "Project exposure", "text": "Client meeting, formal training"},
                    {"when": "Wk 5-6", "title": "Delivery", "text": "Verified a cable list end to end", "current": True}]},
                {"type": "bullets", "style": "dot", "items": [
                    {"title": "Outcome", "text": "Understands scope and documents of a project"},
                    {"title": "Next", "text": "Witness a factory acceptance test"}]}]},
            {"layout": "chart_drivers", "kicker": "Worked example", "title": "One check found ==14 mismatches== before assembly",
             "source": SRC, "blocks": [
                 {"type": "chart", "chart": "column", "title": "Mismatches found by section", "categories": ["Incoming", "Bus PT", "Outgoing"],
                  "values": [3, 4, 7]},
                 {"type": "bullets", "style": "numbered", "items": [
                     {"title": "Prepare", "text": "Read the schematics and the standard first"},
                     {"title": "Compare", "text": "Line by line, section by section"},
                     {"title": "Fix and record", "text": "Corrected list plus a change log"}]}]},
        ],
    },
}

ORDER = ["review", "pitch", "proposal", "report", "minimal", "progress", "defense"]
DENSITIES = ("airy", "standard", "dense", "packed")


def public() -> list[dict]:
    return [{"key": k, **{f: FORMATS[k][f] for f in ("label", "about", "pack", "density", "slides")}} for k in ORDER]


def get(key: str | None) -> dict | None:
    return FORMATS.get(key or "")


def preview_spec(key: str, pack: str | None = None) -> dict:
    f = FORMATS[key]
    return {"kind": "deck", "meta": {"title": f["label"], "label": "Example data, not real", "lang": "en"},
            "style": {"pack": pack or f["pack"], "density": f["density"], "seed": 5},
            "slides": copy.deepcopy(f["preview"])}


def guide_text(key: str | None, notes: bool = False) -> str:
    f = get(key)
    if not f:
        return ""
    out = f"## Format: {f['label']}\n{f['guide']}\nLength: {f['slides']} slides unless the user says otherwise."
    if notes and "speaker notes" not in f["guide"]:
        out += "\nAdd speaker notes on every slide in a `notes` field: what to say, 60 to 120 words."
    return out
