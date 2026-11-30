# Active work

## Now

Deck-engine v0.1 is built and verified locally. Next is wiring and widening, in this order:

1. DMS client: one HTTP call, `POST /render` with the spec, store the file, show the report
   (score, fails, fallbacks). DMS keeps the LLM step (brief to spec) behind OpenVault using
   `deck_engine/director.md`.
2. Native target lines in PPTX line charts (dashed series), so the PowerPoint render matches.
3. Native Word charts in DOCX (chart part + embedded workbook), replacing pictures.
4. A few CC0/Pexels photos in assets/ for photo-led covers and spotlight slides.

## Decisions taken

- Goldens are our own approved renders, not pixel copies of reference samples. Matching samples
  pixel for pixel would turn the engine back into a template filler; packs and seeds carry the
  look, governance carries the quality.
- Layout is computed in Python as absolute boxes on a 1920x1080 canvas; the browser only fits,
  measures and paints. That keeps PPTX rebuild exact.
- "Leaders like full pages" is handled by density (dense packs, grow pass, coverage target 50%),
  not by decoration. One claim per slide still holds.
