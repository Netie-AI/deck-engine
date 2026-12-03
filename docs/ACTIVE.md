# Active work

## Now

Deck, app and doc engines follow `docs/ENGINE-PLAN.md`: plan, find a pack/template, generate,
verify, repair. Style is the pack JSON registry. Deck Studio calls OpenVault or the Cursor API
over HTTP (0.10.0), tool rounds included; not yet run against a live OpenVault. Per-style PNG
goldens still need Chrome and a look at the slides (`tests/test_render.py`).

Data (0.3.0): specs can name datasets and the engine reads them from DMS over HTTP
(`sources.py`). Next: a governed DMS query route so aggregation and audit stay in DMS. A table cell that cuts
its text is a governance fail (DE-DM-1).

## Decisions taken

- The engine reads DMS's existing read-only warehouse routes; no DMS change was needed. The DMS URL
  is the engine's setting, never a spec field (no SSRF through a spec). Over HTTP, binding is opt-in
  per request (`bind_data`), so a model-written spec cannot smuggle numbers past DMS's guard.

- Goldens are our own approved renders, not pixel copies of reference samples. Matching samples
  pixel for pixel would turn the engine back into a template filler; packs and seeds carry the
  look, governance carries the quality.
- Layout is computed in Python as absolute boxes on a 1920x1080 canvas; the browser only fits,
  measures and paints. That keeps PPTX rebuild exact.
- "Leaders like full pages" is handled by density (dense packs, grow pass, coverage target 50%),
  not by decoration. One claim per slide still holds.
