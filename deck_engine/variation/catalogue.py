"""16-layout catalogue: ids, visual weight, generic evidence needs, showcase plan.

Every layout is data-driven and domain-agnostic. Matching uses evidence *shape*
(kpis, timeseries, xy, table, ...) never warehouse or industry names.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Layout:
    id: str
    label: str
    summary: str
    visual: str  # chart | text | mixed
    needs: tuple[str, ...]


LAYOUTS: dict[str, Layout] = {
    "hero_thesis": Layout(
        "hero_thesis", "Hero thesis",
        "Opening executive thesis, one anchor KPI, provenance bar.",
        "text", ("thesis", "kpis")),
    "kpi_mosaic": Layout(
        "kpi_mosaic", "KPI mosaic",
        "Asymmetric 1+4 KPI bento grid with delta pills.",
        "mixed", ("kpis",)),
    "waterfall_bridge": Layout(
        "waterfall_bridge", "Waterfall bridge",
        "Native variance/driver bridge plus top-3 callout rail.",
        "chart", ("drivers",)),
    "forecast_fan": Layout(
        "forecast_fan", "Forecast fan",
        "Line with p10/p50/p90 band and an assumptions card.",
        "chart", ("bands",)),
    "split_chart_narrative": Layout(
        "split_chart_narrative", "Split chart / narrative",
        "60/40 chart left, annotated takeaways right.",
        "chart", ("series", "takeaways")),
    "split_narrative_chart": Layout(
        "split_narrative_chart", "Split narrative / chart",
        "40/60 visual rhythm flip: takeaways left, chart right.",
        "chart", ("series", "takeaways")),
    "matrix_2x2": Layout(
        "matrix_2x2", "2x2 matrix",
        "Strategic quadrant scatter / positioning grid.",
        "chart", ("xy",)),
    "scorecard_comparison": Layout(
        "scorecard_comparison", "Scorecard comparison",
        "Multi-entity ranked table with conditional status badges.",
        "mixed", ("table",)),
    "heatmap_cohort": Layout(
        "heatmap_cohort", "Heatmap cohort",
        "Colour-scaled cohort / segment performance matrix.",
        "chart", ("heatmap",)),
    "funnel_cascade": Layout(
        "funnel_cascade", "Funnel cascade",
        "Stage-by-stage native shape cascade.",
        "chart", ("stages",)),
    "timeline_chevrons": Layout(
        "timeline_chevrons", "Timeline chevrons",
        "Native chevron roadmap with milestones.",
        "mixed", ("milestones",)),
    "sparkline_multiples": Layout(
        "sparkline_multiples", "Sparkline multiples",
        "Small-multiples 2x3 or 3x2 trend grid.",
        "chart", ("multiples",)),
    "dumbbell_benchmark": Layout(
        "dumbbell_benchmark", "Dumbbell benchmark",
        "Actual vs target / prior vs current gap comparison.",
        "chart", ("pair",)),
    "risk_action_register": Layout(
        "risk_action_register", "Risk action register",
        "Impact x likelihood plus prioritized owner/action cards.",
        "mixed", ("risks",)),
    "decision_brief": Layout(
        "decision_brief", "Decision brief",
        "Three-option trade-off columns with a recommended highlight.",
        "text", ("options",)),
    "evidence_appendix": Layout(
        "evidence_appendix", "Evidence appendix",
        "SQL lineage, freshness, and verified source table ledger.",
        "text", ("lineage",)),
}

LAYOUT_IDS = tuple(LAYOUTS.keys())
TEXT_HEAVY = frozenset(lid for lid, L in LAYOUTS.items() if L.visual == "text")
VISUAL = frozenset(lid for lid, L in LAYOUTS.items() if L.visual in ("chart", "mixed"))

# Generic column-name hints. Temporal / percentile / id only -- no domain vocabulary.
TEMPORAL_HINTS = ("date", "time", "year", "month", "week", "period", "day", "qtr", "quarter", "ts")
PERCENTILE_MAP = {"p10": "p10", "p50": "p50", "p90": "p90", "p25": "p10", "p75": "p90"}


def get_layout(name: str) -> Layout:
    if name not in LAYOUTS:
        raise KeyError(f"unknown layout: {name}")
    return LAYOUTS[name]


def as_list() -> list[dict]:
    return [{"id": L.id, "label": L.label, "summary": L.summary,
             "visual": L.visual, "needs": list(L.needs)} for L in LAYOUTS.values()]


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def finite(v) -> bool:
    n = _num(v)
    if n is None:
        return False
    return n == n and n not in (float("inf"), float("-inf"))


# --------------------------------------------------------------------------- showcase (fictional)

# Every figure the showcase deck prints is in this pool. Tests prove provenance against it.
SHOW_POOL = (
    86.4, 4.2, 12.1, -0.8, 4.8, 0.6, 31.0, 2.4, 9.2, 1.1,
    100.0, -12.0, 8.0, -5.0, 3.0, 94.0,
    40.0, 42.0, 45.0, 47.0, 50.0, 52.0, 55.0, 58.0,
    48.0, 51.0, 54.0, 57.0, 60.0, 63.0, 66.0, 70.0,
    56.0, 59.0, 62.0, 65.0, 68.0, 72.0, 76.0, 80.0,
    18.0, 22.0, 27.0, 21.0, 16.0, 24.0,
    0.2, 0.8, 0.4, 0.6, 0.3, 0.7, 0.5, 0.9,
    72.0, 64.0, 58.0, 81.0, 69.0,
    8.0, 14.0, 11.0, 19.0, 7.0, 15.0, 10.0, 12.0, 9.0, 6.0, 13.0, 5.0,
    1200.0, 840.0, 504.0, 252.0, 126.0,
    70.0, 30.0, 85.0, 20.0, 55.0, 45.0, 90.0, 25.0, 60.0, 40.0, 75.0, 35.0,
    3.0, 4.0, 5.0, 2.0, 1.0,
    11.2, 10.1, 9.4, 8.8, 12.4, 11.0, 7.6, 6.9, 8.1, 7.2, 9.8, 8.6,
    4.0, 3.0, 2.0, 5.0, 1.0,
    2.0, 3.0, 4.0,
)


def _prov():
    return {"source": "sample.bundle (fictional)", "fresh_at": "2026-03-31", "result_id": "r_sample_01"}


def showcase_slides() -> list[dict]:
    """One slide per layout. Fictional numbers only; every figure is in SHOW_POOL."""
    p = _prov()
    cats = ["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"]
    p10 = [40, 42, 45, 47, 50, 52, 55, 58]
    p50 = [48, 51, 54, 57, 60, 63, 66, 70]
    p90 = [56, 59, 62, 65, 68, 72, 76, 80]
    series_a = [18, 22, 27, 21, 16, 24, 22, 27]
    return [
        {
            "layout": "hero_thesis",
            "title": "The result holds",
            "thesis": "The tracked measure sits at the bound anchor, with a verified lift over the prior window.",
            "kpis": [{"label": "Anchor", "value": 86.4, "delta": 4.2, "unit": "", "note": "vs prior"}],
            "provenance": p,
        },
        {
            "layout": "kpi_mosaic",
            "title": "Five bound measures",
            "kpis": [
                {"label": "Anchor", "value": 86.4, "delta": 4.2, "unit": ""},
                {"label": "Stream A", "value": 12.1, "delta": -0.8, "unit": ""},
                {"label": "Stream B", "value": 4.8, "delta": 0.6, "unit": ""},
                {"label": "Stream C", "value": 31.0, "delta": 2.4, "unit": ""},
                {"label": "Stream D", "value": 9.2, "delta": 1.1, "unit": ""},
            ],
            "provenance": p,
        },
        {
            "layout": "waterfall_bridge",
            "title": "Bridge from 100 to 94",
            "drivers": [
                {"label": "Start", "value": 100.0, "kind": "total"},
                {"label": "Drag A", "value": -12.0, "kind": "down"},
                {"label": "Lift B", "value": 8.0, "kind": "up"},
                {"label": "Drag C", "value": -5.0, "kind": "down"},
                {"label": "Lift D", "value": 3.0, "kind": "up"},
                {"label": "End", "value": 94.0, "kind": "total"},
            ],
            "callouts": ["Drag A is the largest step.", "Net of the four moves is -6.0.", "End lands at 94.0."],
            "provenance": p,
        },
        {
            "layout": "forecast_fan",
            "title": "Path with a bound fan",
            "categories": cats,
            "p10": p10, "p50": p50, "p90": p90,
            "assumptions": ["Bands are p10 / p50 / p90 of the supplied series.", "No figure is extrapolated past the last bound period."],
            "provenance": p,
        },
        {
            "layout": "split_chart_narrative",
            "title": "What the series shows",
            "categories": cats[:6],
            "series": [{"name": "Observed", "values": series_a[:6]}],
            "takeaways": ["Peak sits at 27.0 in P3 and P8.", "The low print is 16.0 in P5.", "Range across the window is 11.0."],
            "provenance": p,
        },
        {
            "layout": "split_narrative_chart",
            "title": "Read the series first",
            "categories": cats[:6],
            "series": [{"name": "Observed", "values": series_a[:6]}],
            "takeaways": ["The same series, flipped 40/60, keeps the claim on the left.", "P3 at 27.0 remains the high mark.", "P5 at 16.0 remains the trough."],
            "provenance": p,
        },
        {
            "layout": "matrix_2x2",
            "title": "Two-axis placement",
            "x_label": "Axis X", "y_label": "Axis Y",
            "points": [
                {"label": "A", "x": 0.2, "y": 0.8},
                {"label": "B", "x": 0.8, "y": 0.4},
                {"label": "C", "x": 0.6, "y": 0.7},
                {"label": "D", "x": 0.3, "y": 0.3},
                {"label": "E", "x": 0.5, "y": 0.9},
            ],
            "provenance": p,
        },
        {
            "layout": "scorecard_comparison",
            "title": "Ranked entities",
            "table": {
                "columns": ["Entity", "Score", "Delta", "Status"],
                "rows": [
                    ["Alpha", 81.0, 2.4, "up"],
                    ["Bravo", 72.0, 1.1, "up"],
                    ["Charlie", 69.0, -0.8, "watch"],
                    ["Delta", 64.0, 0.6, "up"],
                    ["Echo", 58.0, -5.0, "down"],
                ],
            },
            "provenance": p,
        },
        {
            "layout": "heatmap_cohort",
            "title": "Segment by window",
            "heatmap": {
                "row_labels": ["Seg 1", "Seg 2", "Seg 3"],
                "col_labels": ["W1", "W2", "W3", "W4"],
                "values": [
                    [8.0, 14.0, 11.0, 19.0],
                    [7.0, 15.0, 10.0, 12.0],
                    [9.0, 6.0, 13.0, 5.0],
                ],
            },
            "provenance": p,
        },
        {
            "layout": "funnel_cascade",
            "title": "Stage cascade",
            "funnel": [
                {"label": "Stage 1", "value": 1200.0},
                {"label": "Stage 2", "value": 840.0},
                {"label": "Stage 3", "value": 504.0},
                {"label": "Stage 4", "value": 252.0},
                {"label": "Stage 5", "value": 126.0},
            ],
            "provenance": p,
        },
        {
            "layout": "timeline_chevrons",
            "title": "Milestone chain",
            "milestones": [
                {"label": "Gate A", "when": "W1", "note": "70.0"},
                {"label": "Gate B", "when": "W2", "note": "85.0"},
                {"label": "Gate C", "when": "W3", "note": "55.0"},
                {"label": "Gate D", "when": "W4", "note": "90.0"},
                {"label": "Gate E", "when": "W5", "note": "60.0"},
            ],
            "provenance": p,
        },
        {
            "layout": "sparkline_multiples",
            "title": "Small multiples",
            "sparklines": [
                {"label": "S1", "values": [11.2, 10.1, 9.4, 8.8], "latest": 8.8},
                {"label": "S2", "values": [12.4, 11.0, 12.1, 12.4], "latest": 12.4},
                {"label": "S3", "values": [7.6, 6.9, 8.1, 7.2], "latest": 7.2},
                {"label": "S4", "values": [9.8, 8.6, 9.2, 9.4], "latest": 9.4},
                {"label": "S5", "values": [4.8, 4.2, 5.0, 4.8], "latest": 4.8},
                {"label": "S6", "values": [3.0, 2.4, 3.0, 2.0], "latest": 2.0},
            ],
            "provenance": p,
        },
        {
            "layout": "dumbbell_benchmark",
            "title": "Prior vs current",
            "left_name": "Prior", "right_name": "Current",
            "dumbbell": [
                {"label": "Item 1", "left": 11.2, "right": 12.4},
                {"label": "Item 2", "left": 10.1, "right": 9.4},
                {"label": "Item 3", "left": 8.8, "right": 11.0},
                {"label": "Item 4", "left": 7.6, "right": 8.1},
                {"label": "Item 5", "left": 6.9, "right": 7.2},
            ],
            "provenance": p,
        },
        {
            "layout": "risk_action_register",
            "title": "Impact by likelihood",
            "risks": [
                {"label": "R1", "impact": 5.0, "likelihood": 4.0, "owner": "A", "action": "Close the 5.0 x 4.0 cell."},
                {"label": "R2", "impact": 4.0, "likelihood": 3.0, "owner": "B", "action": "Watch the 4.0 x 3.0 cell."},
                {"label": "R3", "impact": 3.0, "likelihood": 2.0, "owner": "C", "action": "Hold the 3.0 x 2.0 cell."},
                {"label": "R4", "impact": 2.0, "likelihood": 5.0, "owner": "A", "action": "Triage the 2.0 x 5.0 cell."},
            ],
            "provenance": p,
        },
        {
            "layout": "decision_brief",
            "title": "Three options, one ask",
            "options": [
                {"name": "Option A", "score": 4.0, "points": ["Keeps 86.4", "Uses 4.2 lift"], "recommended": False},
                {"name": "Option B", "score": 5.0, "points": ["Targets 94.0 end", "Absorbs -12.0 drag"], "recommended": True},
                {"name": "Option C", "score": 3.0, "points": ["Holds 58.0", "Accepts -5.0"], "recommended": False},
            ],
            "recommended": "Option B",
            "provenance": p,
        },
        {
            "layout": "evidence_appendix",
            "title": "Source ledger",
            "lineage": [
                {"source": "sample.bundle (fictional)", "sql": "SELECT period, measure, value FROM facts",
                 "fresh_at": "2026-03-31", "rows": 48.0, "result_id": "r_sample_01"},
                {"source": "sample.bridge (fictional)", "sql": "SELECT step, delta FROM bridge",
                 "fresh_at": "2026-03-31", "rows": 6.0, "result_id": "r_sample_02"},
            ],
            "table": {
                "columns": ["result_id", "rows", "fresh_at"],
                "rows": [["r_sample_01", 48.0, "2026-03-31"], ["r_sample_02", 6.0, "2026-03-31"]],
            },
            "provenance": p,
        },
    ]


def evidence_pool_from_showcase() -> list[float]:
    return [float(x) for x in SHOW_POOL]


def _labels(o) -> list[str]:
    """The names the fictional sample gives its rows (Stage 1, Seg 2): text cells, kept apart from the prose."""
    if isinstance(o, dict):
        own = [str(o[k]) for k in ("label", "name", "when") if isinstance(o.get(k), str)]
        own += [str(x) for k in ("categories", "row_labels", "col_labels") for x in o.get(k) or []]
        own += [str(o[k]) for k in ("result_id",) if o.get(k)]
        return own + [x for v in o.values() for x in _labels(v)]
    return [x for v in o for x in _labels(v)] if isinstance(o, list) else []


def showcase_bundle() -> dict:
    slides = showcase_slides()
    return {
        "kind": "VerifiedInsightBundle",
        "meta": {
            "title": "Sample review (fictional)",
            "audience": "exec",
            "brief": "Cover every layout once. Invent nothing.",
            "as_of": "2026-03-31",
            "fictional": True,
        },
        "insights": slides,
        "evidence": {
            "values": evidence_pool_from_showcase(),
            "result_id": "r_sample_01",
            "fresh_at": "2026-03-31",
            "words": [w for s in slides for w in _labels(s)],
            "derived": [{"op": "sum", "of": [-12.0, 8.0, -5.0, 3.0]}, {"op": "delta", "of": [27.0, 16.0]}],
            "note": "Fictional sample. Every figure on the showcase deck is in values.",
        },
    }


def showcase_plan(theme: str | None = None) -> dict:
    """16 slides, 16 layouts, themes rotate so more than one theme is exercised."""
    from .themes import THEME_IDS, get_theme
    slides = showcase_slides()
    for i, s in enumerate(slides):
        s["theme"] = THEME_IDS[i % len(THEME_IDS)]
    deck_theme = theme or "editorial_light"
    get_theme(deck_theme)
    return {
        "kind": "variation_plan",
        "theme": deck_theme,
        "meta": showcase_bundle()["meta"],
        "slides": slides,
        "evidence": showcase_bundle()["evidence"],
        "provider": {"name": "offline", "fallback_from": [], "reason": "showcase"},
    }


def skill_pack() -> dict:
    from .themes import THEMES
    return {
        "name": "deck-variation-engine",
        "version": "nl111",
        "flag": "DECK_VARIATION_ENGINE",
        "contract": ["/variation/skill", "/variation/compose", "/variation/check", "/variation/render"],
        "laws": [
            "Numbers come from evidence rows or a declared transform of those rows. Invent nothing.",
            "Layouts are chosen from evidence shape, never from a domain or warehouse name.",
            "Charts, tables and shapes stay native python-pptx. Pictures are a last resort and listed.",
            "No consecutive identical layouts. Unique-layout ratio >= 0.70 when slides >= 5.",
            "A figure that is not a cell needs evidence.derived: [{op: sum|delta|ratio|share|pct_change|mean|max|min|range, of: [cells]}]. Labels and dates stand in the evidence word for word.",
            "A layout is used only with the evidence it draws; an unfit layout is refused.",
            "Non-finite values (NaN, Infinity) fail. Provider provenance is always returned.",
        ],
        "layouts": as_list(),
        "themes": [{"id": t.id, "label": t.label, "dark": t.dark, "notes": t.notes,
                    "series": list(t.series)} for t in THEMES.values()],
        "bundle": {
            "kind": "VerifiedInsightBundle",
            "accepts": [
                "VerifiedInsightBundle with insights[] and evidence.values",
                "arbitrary {rows, columns} / {datasets: {name: {rows}}}",
                "an outline of claims plus a numeric evidence pool",
            ],
            "insight_fields": [
                "claim/thesis", "kpis", "categories+series", "p10/p50/p90", "drivers",
                "points (x,y)", "table", "heatmap", "funnel", "milestones", "sparklines",
                "dumbbell", "risks", "options", "lineage", "takeaways", "assumptions",
                "provenance.result_id",
            ],
        },
        "director": {
            "engine": "offline planner only. The engine holds no keys and calls no LLM (law 3).",
            "caller": "GET /variation/skill is the prompt pack. Run the model in the caller, then POST the plan to /variation/check and /variation/render.",
            "offline": "POST /variation/compose is the no-model floor",
        },
    }
