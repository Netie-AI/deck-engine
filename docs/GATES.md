# Gates lane

Delivery review points on one process ontology: ATI, ATB, DTRB, DR1, DR2, maintenance handover
(MAINT) in sequence, and PMO and ISDP as periodic reviews. Many of them check the same materials
(BOQ, site survey, delivery plan, risks, SOW), so they share one artifact vocabulary
(docs/LANES.md) and one flow:

1. Collect materials: read the intake catalog (`STORE/intake/catalog.jsonl`, masked text in
   `STORE/intake/text/<id>.md`).
2. Rule pre-check: every check returns pass, fail or unknown, with citations (catalog id, file
   name, line) and the source of the rule. Unknown is never counted as pass.
3. Reviewer agent in SHADOW mode: its verdict is stored, never shown to authors, and compared with
   the human verdict later.
4. A human decides (`gates human`).
5. Comment phrases that recur 3 or more times become draft rule proposals.

A boss summary says where every project is stuck and what is missing, as WeLink Markdown, a deck
spec and a doc spec.

**Everything is a DRAFT.** The names, meaning, order and checks of these review points are not
confirmed for Jian Hong's organisation. Every gate and check in `gates/ontology.json` has
`confirmed: false`, and every output says so until he confirms them.

## Files

| Path | What |
|------|------|
| `gates/ontology.json` | gates (id, name_zh, stage, flow, required_artifacts, checks) and the artifact map (zh, template hint) |
| `gates/ontology.py` | loader and validator (lists every problem, refuses a broken file) |
| `gates/catalog.py` | reads the intake catalog (later line with the same id wins; text only inside `STORE/intake/text/`) |
| `gates/evaluate.py` | the six rule kinds, `evaluate(project, gate)`, results history, human confirmations |
| `gates/overlap.py` | glossary and artifact x gate reuse from a folder of checklists |
| `gates/synonyms.json` | seed synonym groups (generic vocabulary, all unconfirmed) |
| `gates/reviewer.md` | the shared reviewer prompt; `reviewer.prompt_pack(gate)` adds the gate's checks |
| `gates/reviewer.py` | shadow, human, agreement (kappa, per-check promotion), proposals |
| `gates/boss.py` | summary, Markdown, deck spec, doc spec, optional rewording with a number guard |
| `gates/cli.py` | `python -m gates ...` |

Store (`STORE = DECK_STUDIO_STORE or ~/.deck-studio`), all under `STORE/gates/`:
`results.jsonl` (every recorded evaluation), `shadow.jsonl`, `human.jsonl`, `confirm.jsonl`
(human_confirmed items), `proposals.json`.

## Rule kinds

| kind | params | pass | fail | unknown |
|------|--------|------|------|---------|
| artifact_present | artifact | a filed or confirmed record | no record | intake status is `ask` |
| artifact_fresh | artifact, days | received within `days` | older | no record, no date |
| field_present | artifact (one or a list), pattern, label | regex hits a line of the newest record's masked text | text read, no hit | no record, text unreadable |
| numbers_match | a and b {artifact, pattern with one capture group}, tolerance (relative) | within tolerance | outside | a side or its number not found |
| dates_ordered | steps [{artifact, label, pattern}] | dates in order | a step before the one ahead of it | a step or its date not found |
| human_confirmed | key | a person confirmed (`gates confirm`) | a person refused | nobody confirmed yet |

Dates read: `2027-01-20`, `2027/1/20`, the Chinese year-month-day form, and `20/01/2027`
(day first, the SG and MY habit). A rule that raises an error is unknown, never pass. A gate passes
only when every check passes; any fail makes it fail; otherwise it is unknown.

The missing list names each artifact not received, field not found, stale file or confirmation
still owed, with the template hint from the ontology's artifact map.

## Commands

```
.venv\Scripts\python.exe -m gates validate
.venv\Scripts\python.exe -m gates check --project KEY --gate DTRB [--json] [--today 2026-12-07] [--no-record]
.venv\Scripts\python.exe -m gates confirm --project KEY --key "customer agreed acceptance criteria" [--no] [--by NAME]
.venv\Scripts\python.exe -m gates overlap <folder> -o out\overlap
.venv\Scripts\python.exe -m gates shadow --project KEY --gate DTRB
.venv\Scripts\python.exe -m gates human --project KEY --gate DTRB --verdict pass|conditional|fail|needs_info --comment "..." [--checks dtrb.power,dtrb.spares]
.venv\Scripts\python.exe -m gates agreement [--json]
.venv\Scripts\python.exe -m gates proposals
.venv\Scripts\python.exe -m gates boss --deck out\boss.json --doc out\boss-doc.json [--md out\boss.md] [--lang zh|en] [--wording]
```

`check` exits 0 when the gate passes, 1 when it does not, 2 on bad input. Render the boss outputs
with the engine: `python -m deck_engine render out\boss.json -o out\boss` and the same for the doc.

## Shadow reviewer

- Company content goes only to an intranet model (LANES.md security line). `shadow` runs only when
  the configured provider is in `GATES_MODEL_PROVIDERS` (default `ascend`); otherwise it refuses
  and sends nothing. An overridden `DECK_STUDIO_LLM_BASE_URL` counts as `custom`, whatever key is set.
- The model gets the gate's prompt pack, the rule pre-check, and numbered excerpts of the masked
  files (up to 6,000 characters per artifact, 30,000 in all). It answers
  `{verdict: pass|fail|needs_info, findings: [{check, severity, evidence}]}`.
- The CLI prints only that a verdict was stored. The rule result is never changed by it.

## Agreement and promotion

- `agreement` pairs each human verdict with the shadow verdict for the same project and gate.
  `conditional` counts as pass. Below 30 paired cases it reports "not enough cases" and no rate
  or kappa.
- Per check: the model "flags" a check when it reports a high or medium finding for it. Precision
  is the share of flags the human agrees with: the human's own failing checks when given
  (`--checks`), otherwise a human verdict of fail or needs_info. Kappa is flag vs human fail over
  the gate's paired cases (shown from 30 cases).
- A model check moves from `shadow` to `advisory` only at >= 90% precision over >= 30 flags.
  Model checks never block (`can_block: false`); only rule checks decide a gate.

## Proposals

Human comments are split into phrases and normalized (width, case, spacing, punctuation; digits
become `#`). A phrase seen in 3 or more verdicts becomes a draft check (kind human_confirmed,
`confirmed: false`) in `STORE/gates/proposals.json`, with its count, gates and project count as
the source. Jian Hong turns it into a real rule in `ontology.json` or drops it.

## Boss summary

- Projects: every project key in the catalog or in human verdicts.
- Gate reached: after the furthest sequence gate with a human pass or conditional (basis
  "human"); with no human verdicts, the first sequence gate whose rule pre-check is not all pass
  (basis "rules", an estimate).
- Oldest blocker: the non-pass check at that gate that has been non-pass longest, aged from
  `results.jsonl` (a pass resets it). `boss` records its evaluations, so ages grow week by week;
  `--no-record` leaves the history alone.
- Every number in the Markdown and the specs is a count from the evaluation results or a day count
  from the results history. `--wording` lets a cleared model reword deck titles and subtitles; a
  line is kept as it was unless it has the same numbers in the same order, no number written as a word
  that the old line lacks, and still says DRAFT / unknown where the old line did.
- Deck spec: pack hw-report, cover, dashboard (KPIs, stacked chart, table), missing-items tables,
  closing ask. Doc spec: pack memo, weekly report. Both pass `deck_engine.schema.validate`.

## Overlap glossary

`gates overlap <folder> -o out` reads md, txt, docx, pptx, pdf and xlsx with the studio's readers,
extracts table cells and list items, CJK n-grams (2 to 6 characters, closed), latin words and word
pairs, and seed aliases found in the text. It clusters by the seed groups (exact, or a close
spelling) plus string similarity, drops values the privacy scan flags, and writes:

- `overlap.xlsx`: sheet `glossary` with columns canonical, aliases, source, status, artifact, count
  (the first four line up with a terms sheet such as a glossary and org-structure workbook: paste
  the rows under canonical term, aliases, source, status); sheet `reuse` (artifact x gate:
  R = required by the draft ontology, M<n> = mentioned in n checklists of that gate); sheet `terms`.
- `overlap.md`: the same for reading.

A checklist's gate comes from the gate id in its file name or first 2,000 characters.

## Tests

`tests/test_gates_fixture.py` (fictional catalog builder), `tests/test_gates.py` (ontology, rule
kinds, every gate passes, breaks and restores, CLI), `tests/test_gates_reviewer.py` (stubbed model),
`tests/test_gates_boss.py`, `tests/test_gates_overlap.py`.

```
DECK_STUDIO_ENV=off .venv/bin/python -m pytest -q -p no:warnings tests/test_gates*.py
```
