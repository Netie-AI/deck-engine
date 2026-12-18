# KB orchestration: the deck engine uses Huawei-KB as its toolbox

Status: draft, 14 Dec 2026. Step 1 is live on the NAS (DropConvert PR #24), step 2 has a client
(`deck_engine/studio/kb.py`) with offline tests; steps 3 to 6 are plans.

## Why

Generated decks looked empty and plain next to the reference slides because the engine drew every
page from scratch. The KB already holds the answer: real slides people made, now cut into empty
templates (art kept, words lifted off, every slot labelled). The engine should pick, reuse and fill
those first, and only draw from scratch when nothing fits.

## The rule: reuse > adapt > generate

| Need | 1. Reuse | 2. Adapt | 3. Generate |
|---|---|---|---|
| Page layout | KB template whose slots fit the content (fit score >= 0.8) | Nearest template, slots moved, dropped or merged (fit 0.5-0.8) | Pack + house.json composition (fit < 0.5) |
| Picture | Picture extracted from a KB file that matches (`find_assets`) | Same picture cropped or masked (circle, wave, strips) | `photos.py` CC0 / Pexels search, licence kept |
| Icon | `icons.py` own line icons | Recoloured to the pack | New own-drawn icon (never copied) |
| Chart | Native chart in the template's chart slot | Same chart type, new rows | Chart from `charts.py` |
| Words | Never reused. Written from the user's data in the template's tone and char budget | | |

Numbers always come from bound cells (law 8). A kpi slot with no cell is dropped, not filled.

## Pipeline per upload (NAS, always learning)

```
upload (any colleague) -> 脱敏 -> Markdown + figures -> profile (cover, tone, fonts, palette)
  -> rank + work type -> page pictures -> templates per page (blank, slots, guide, spec)
  -> extracted pictures labelled (what, colours, size) -> ontology index
```

Every new upload makes the library bigger and the ranking sharper. Nothing is trained; the index and
the scores are rebuilt from files.

## Ontology (what the agent can ask for)

| Node | Key fields | From |
|---|---|---|
| Item (a file) | id, collection, work type, score, staff (masked), day | hub job |
| Page | item, n, kind (cover, agenda, content, divider, ending), density | page picture + profile.slides |
| Template | page, archetype, style (dense / light), counts per role, slots[] | dc_template spec |
| Slot | role, box, char budget, size pt, colour, instruction | spec |
| Asset | item, file, kind (photo, icon, 3D device, chart, logo), palette, size | `<stem>.assets/` + vision label |
| Style | palette, fonts, title treatment | profile.format |
| Tone | register, sentence length, bullet ratio, sample phrasing | profile.tone |

Edges: Item has Page has Template has Slot; Page uses Asset; Item has Style and Tone.

## Tools (what the model calls)

| Tool | Status | Where |
|---|---|---|
| `kb.find_templates(intent, content, style)` | built, offline tests | studio/kb.py |
| `kb.template(id, n)` blank art + slot spec | built | studio/kb.py |
| `kb.find_assets(query)` reuse pictures | built (title match); vision labels next | studio/kb.py |
| `kb.fill(background, spec, texts)` editable PPTX | built, tested | studio/kb.py |
| `kb.budget_report(spec, texts)` repair lines | built, tested | studio/kb.py |
| `photos.search(query)` web pictures, CC0 / Pexels | exists | studio/photos.py |
| `refs` understand reference slides as pictures | exists | studio/refs.py |
| `image.understand(picture)` caption, subjects, safe text area | next | studio/understand.py extension |
| `layout.adapt(spec, content)` move, drop, merge slots | next | new |
| `critic.review` + vision score per slide | exists (rules); vision next | critic.py |

## Design team (multi-agent, user in the loop)

1. **Strategist**: reads data and brief, writes the storyline (one claim per slide).
2. **Art director**: per slide, asks `find_templates`, shows the user the top 3 (blank previews).
3. **Writer**: fills slots in the template's tone and budget; repairs from `budget_report`.
4. **Image editor**: `find_assets` first, `photos.search` second; records licence.
5. **Critic**: governance + vision score; sends repairs back once.

The user sees each step in Deck Studio and can step in at three checkpoints: storyline, template
picks, first render. The discussion log stays with the project so the next deck learns from it
(`library.py`).

## Editable output

`kb.fill` gives a real slide: the art is one picture, every slot a native text box (named
`S3 header` etc.), charts native, instructions in the notes. Proven on all 49 reference slides:
rebuilt PPTX renders like the source, every word editable. In the studio editor the user types,
drags and resizes slots, adds pictures and changes chart values (see the template library page).

## Assembling a deck from the KB (kb_deck) and what keeps it clean

`python -m deck_engine.studio.kb_deck spec.json --store ~/.deck-studio -o out/x` rebuilds a bound deck on KB
pages. Each slide takes the best page that survives these rules; a slide no page can hold keeps the engine's own
layout (reuse > adapt > generate).

| Rule | Where | What it does | Tune |
|------|-------|--------------|------|
| residue | `kb_deck.usable` | refuses a page with more leftover picture than `RESIDUE_MAX` (0.25, the line kb_pack already uses) | `--residue X` or `DECK_STUDIO_KB_RESIDUE`; `kb stats --dir X` lists how many pages each value drops |
| quality, picture page, engine page | `kb_deck.usable` | as before | `MIN_QUALITY` |
| no room for the block | `kb_deck.room_for` | a slide with a chart or table needs a chart or table slot or a free area of 22% x 20% | |
| slot on art | `kb_deck.plan_slots` | a text slot over a non-flat part of the blank is dropped (`textgate.flatness`) | `STD_MAX`, `EDGE_MAX` in textgate.py |
| slots overlap | `kb_deck.plan_slots` | one of two overlapping slots is dropped (title, kpi, header, body, label order); two small slots of one role merge | `textgate.OVERLAP_SHARE` |
| page cannot hold the slide | `kb_deck.holds` | the title slot lost, or more than `LOST_MAX` (35%) of the text slots lost: next page, then the engine's layout | |

Every run prints how many pages each rule dropped and writes it to `picks.json` (`filter`), with the pages tried
and refused per slide (`rejected`) and why the used page was picked (`why`).

Governance gates (critic.py, both fail, `textgate.py`): `text_overlap` (two text elements whose rendered lines
intersect by more than 2% of the smaller line box; lines are shaved 20% top and bottom because a line box is taller
than its glyphs) and `text_on_art` (a canvas text box whose patch of the background picture has a luminance spread
over 30 or more than 6% hard edges; a box with its own fill or `backing` is its own ground). The picker and the gate
use the same flatness function.

Archetype labels: `python -m deck_engine.studio.kb label --dir <kb>` writes `pNNN.label.json` beside each page
(never into the page JSON, never overwriting a hand label); the catalog also reads geometry on load when no sidecar
exists. `kb_label.NAMES` is the vocabulary.

## Boundaries

- Purchased and colleague templates stay on the NAS and in the user's store, never in this repo.
- Everything served is masked; templates are cut from masked page pictures.
- Watermarks and template-shop marks are removed and never refilled.
- Pictures keep a licence line; KB pictures are internal use only.
- Numbers from rows only; an untraced figure fails governance.

## Next steps

1. Vision labels for extracted pictures (kind, subject, palette) so `find_assets` matches by meaning.
2. `layout.adapt`: move or drop slots when content is short; split a page when it is long.
3. Studio panel: template picker (top 3 per slide) and the design-team log.
4. Feedback loop: the template a user keeps and the edits they make raise or lower its score.
