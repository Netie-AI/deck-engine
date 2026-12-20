# Variation engine

Additive package `deck_engine/variation/`. Sixteen native slide compositions, eight
WCAG-AA themes, a layout director, a diversity critic, and a figure-to-source
guard. Default off.

## Flag

`DECK_VARIATION_ENGINE` (default unset / `0` / `false`).

When the flag is off, `/variation/*` returns `{"error": "disabled", "flag": "DECK_VARIATION_ENGINE"}`
and `python -m deck_engine.variation` exits 2. Existing `/render`, `/check`,
`/compose`, `/skills` are unchanged: this package does not edit `api.py`,
`engine.py`, `layouts.py`, `charts.py`, `pptx_out.py`, `schema.py`, or anything
under `studio/` / `app_studio/`.

Enable:

    DECK_VARIATION_ENGINE=1

## Mount

    from deck_engine.variation.router import router
    app.include_router(router)

Or run the package app:

    DECK_VARIATION_ENGINE=1 python -m uvicorn deck_engine.variation.router:create_app --factory --port 8791

## Four routes

| Route | Method | Result |
| --- | --- | --- |
| `/variation/skill` | GET | Catalogue, themes, director rules for a model |
| `/variation/compose` | POST | `{plan, provider, critic}` from a VerifiedInsightBundle or arbitrary rows |
| `/variation/check` | POST | Diversity critic + provenance receipt |
| `/variation/render` | POST | `pptx`, `html`, or `zip` |

`POST /variation/compose` body:

    {"bundle": {..}, "brief": "...", "audience": "...", "theme": "...", "seed": 0, "use_model": true}

`bundle` may be a `VerifiedInsightBundle`, `{rows: [...]}` / `{datasets: {name: {rows}}}`,
or an already-built plan with `slides`. Numbers must already be in the evidence;
the director copies them, it does not invent them.

## CLI

    DECK_VARIATION_ENGINE=1 python -m deck_engine.variation skill
    DECK_VARIATION_ENGINE=1 python -m deck_engine.variation compose bundle.json --no-model -o plan.json
    DECK_VARIATION_ENGINE=1 python -m deck_engine.variation check plan.json --repair
    DECK_VARIATION_ENGINE=1 python -m deck_engine.variation render plan.json -o out/x -f pptx
    DECK_VARIATION_ENGINE=1 python -m deck_engine.variation showcase -o out/showcase -f zip

## Layouts (16)

hero_thesis, kpi_mosaic, waterfall_bridge, forecast_fan, split_chart_narrative,
split_narrative_chart, matrix_2x2, scorecard_comparison, heatmap_cohort,
funnel_cascade, timeline_chevrons, sparkline_multiples, dumbbell_benchmark,
risk_action_register, decision_brief, evidence_appendix.

Each layout renders native editable python-pptx charts / tables / shapes and a
matching HTML preview. No layout is bound to a warehouse, industry, or dataset
name. Matching uses evidence *shape* (kpis, timeseries, percentile bands, xy,
table, heatmap, ordered stages, milestones, short multiples, paired series,
risks, options, lineage).

## Themes (8)

editorial_light, executive_slate, warm_consulting, boardroom_dark, emerald_fintech,
industrial_blueprint, nordic_minimal, financial_print.

Body text vs background and surface is WCAG AA (4.5:1). Accent fills carry an
`on_accent` ink that also clears 4.5:1.

## Director

The engine holds no keys and calls no LLM (law 3). `POST /variation/compose` is
the no-model floor: a deterministic diversity-aware planner.

A caller that wants a model turn reads `GET /variation/skill` and runs its own
harness: NAS Claude Code Sonnet shim primary (`DMS_LLM_DIRECT=1` /
`CLAUDE_SHIM_URL` / CLI), Anthropic API then Cursor shim as named fallbacks.
`OPENVAULT_URL` is never required in direct/shim mode. The resulting plan goes
to `/variation/check` then `/variation/render`. Render refuses untraced figures
and diversity fails (`422 {"error": "governance"}`).

## Critic and provenance

The critic fails consecutive identical layouts, unique-layout ratio below 0.70
on decks of 5+ slides, more than two text-heavy slides in a row, and any
NaN / Infinity. `repair=true` (and compose itself) auto-diversifies.

Provenance walks every number on the plan and requires it to be an evidence
value or a declared transform (delta, ratio, share, percentage change). The
receipt is machine-readable (`ok`, `figures[]`, `fails[]`).

## Law notes

- Numbers come from rows. Untraced figures fail.
- Charts stay native python-pptx (no chart pictures).
- Example / showcase data is fictional and labelled as such.
- Laptop-ASCII in this document: `-` `--` `>=` `<=` `->`.
