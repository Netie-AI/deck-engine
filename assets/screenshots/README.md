# Screenshots

The pictures the top-level README shows. Every one is rendered by this repo's own code from its
fictional examples ("Example data, not real"); none holds a company mark, logo or template.

One size for all: 1280x720 (16:9), RGB PNG, scaled once with Lanczos from the capture.

## Groups

`decks/` holds slides the engine rendered. `apps/` holds screens of apps App Studio built.

| File | Shows | Source | Pack or kind | Slide or screen |
|------|-------|--------|--------------|-----------------|
| `decks/retail-board-02-margin-bridge.png` | waterfall with four numbered cards | `examples/retail-board.json` | pack `consult` | slide 2 |
| `decks/portfolio-matrix-04-region-heat.png` | heat table with trend lines over ranked bars | `examples/portfolio-matrix.json` | pack `consult` | slide 4 |
| `decks/before-after-01-handling-time.png` | dumbbell chart, before and after per site | `examples/before-after.json` | pack `consult` | slide 1 |
| `apps/insights-overview.png` | filters, four KPI cards, two charts | the `insights` template and its sample data | kind `insights` | Overview |

## Names

- Decks: `<example>-<slide number>-<subject>.png`, the slide number in two digits.
- Apps: `<kind>-<screen>.png`.

## How they were made

Decks: the engine writes one 1920x1080 PNG per slide; the picture is that file scaled by 2/3.

```powershell
.venv\Scripts\python.exe -m deck_engine render examples\retail-board.json -o out\retail
.venv\Scripts\python.exe -m deck_engine render examples\portfolio-matrix.json -o out\portfolio
.venv\Scripts\python.exe -m deck_engine render examples\before-after.json -o out\before-after
```

Each printed `ok=True score=100.0 fails=0 warns=0`. The sources are `out\retail\slides\02.png`,
`out\portfolio\slides\04.png` and `out\before-after\slides\01.png`.

App: build the template, run it, and capture the page in a 1512x850 browser window at 2x. That
window is 16:9 and ends in the gap after the first row of charts (the row ends at 843 px, the
next starts at 857 px), so no card is cut. The capture is then scaled to 1280x720.

```powershell
.venv\Scripts\python.exe -m app_studio build --kind insights -o out\app
.venv\Scripts\python.exe -m app_studio serve out\app --port 8800 --no-open
```

```text
app folder: out\app
score 100 (100 - 20 per fail - 4 per warning), 0 fail(s), 0 warning(s); data: orders 525/525, targets 48/48
```

## Adding a picture

Same size, same naming, a row in the table above, fictional data only. A picture of a new kind
gets its own folder next to `decks/` and `apps/`.
