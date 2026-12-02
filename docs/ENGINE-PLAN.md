# Engine plan

One process for the deck engine, the app engine and the doc engine. Netie code is the harness.
Models (Claude via OpenVault, or the Cursor API over HTTP) do generation. SQL does aggregation
in the database. The engine never sees raw warehouse rows.

## Process (all three engines)

1. **Plan.** The caller (DMS Create, Deck Studio, a model with the skill pack) names the ask, the
   audience, the pack, and the evidence ids. No slide is hard-coded.
2. **Find reference templates.** Style and structure come from the registry (`deck_engine/packs/*.json`
   for visual language; `deck_engine/studio/templates/` for department recipes). App and doc engines
   use the same pattern (`app_studio/`, `doc_studio/`). A new look is a JSON pack, not a new layout
   function.
3. **Generate with real assets.** The model writes a spec (or an app plan) from the skill pack plus
   a compact ontology/schema map and tagged result ids. Cover photos are CC0 or Pexels, listed in
   LICENCES.md. Charts and tables stay native.
4. **Verify.** Governance measures overflow, min font, contrast, placeholders, empty panels, and
   figure tracing. `fails > 0` is not shippable (`strict` refuses it).
5. **Repair.** Repair lines go back to the model once. If the model still fails, `/compose` lays
   the same evidence out with no model (copy numbers, invent nothing).

## Data contract

Never send raw tables to a model. The caller:

- maps the question onto ontology objects (tables and columns);
- runs SQL in the warehouse;
- tags each compact result with `result_id` (the governed query id);
- sends evidence rows (capped) plus the schema map, not the database.

The engine checks every figure on a data slide against those rows, and checks that every chart,
KPI strip and table still carries `result_id`. A miss is `untraced` or `ungrounded`.
`POST /check` (`critic.review`) emits `ungrounded` fails when `meta.require_result_id` is set
(compose sets that flag when any evidence section has `result_id`).

DMS Create (`CREATE-DECK-ENGINE-01`, dms#690) must tag each compact evidence section with
`result_id` before `POST /compose`. Until that follow-up, Create evidence has no ids, the flag
stays off, and `/check` will not fail ungrounded for those decks. Do not send raw warehouse rows.

DMS Create already does the OpenVault design turn. Deck Studio must move off the direct
Anthropic SDK onto the same HTTP path (OpenVault or Cursor API). That is a separate ticket.

## Quality bar

Output is close to the final product:

- **Numbers** come from live DMS retrieval, tagged with `result_id`.
- **Insights** become conversions and actions (closing slide is an ask with owner and date).
- **Apps** ship a built API with backend and database wired, verified end to end (`app_studio`).
- **Docs** use real Word styles and paged HTML (`doc_studio`).

Governance is measurement, not a second writer. Do not hand-code story rules that replace the
model.

## Deck styles (registry, not hard-coded slides)

| Pack | Role |
|------|------|
| `huawei-red` | Chinese corporate consulting: dense, chart-heavy, icon-rich, native charts. No wordmark. |
| `huawei-review` / `hw-report` | Review and defence density on the same red language. |
| `consult` | McKinsey-clean: white paper, navy series, one claim per slide. |
| `cinematic-blue` | Minimal tech: calm content pages, blue accent, serif display. |

Further packs (research, editorial, dark-ops, cn-dashboard) stay in the same folder. Adding a
style is copy-and-edit JSON.

## Tests

`tests/test_engine_plan.py` (CI, no browser): registry names, per-style compose+HTML, no
placeholder text, every data figure traces, every data block has `result_id`, and
`critic.review` fails `ungrounded` when a tagged spec drops one id.

PNG goldens with overflow measurement stay in `tests/test_render.py` (Chrome). Per-style PNG
goldens should be added there once a reviewer has looked at the slides.
