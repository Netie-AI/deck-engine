# The run harness (deck_engine/studio/harness.py)

How a studio job is carried out, taken from how coding agents (Cursor, Claude Code) drive a model:
small steps, state on disk, checks after every step, repair until the check passes, the right model
for each job, and a last step that verifies the whole result.

| Need | How |
|---|---|
| Step by step | `Run.step(name, fn)`; each output saved to `<store>/runs/<run>/state.json` as it finishes |
| Resume after a stop | a run is keyed by its request; a `done` step is read back, a `below_target` or `failed` step runs again |
| API drops | transient errors (timeout, connection, 429, 5xx, reply not JSON) retried with backoff 1, 2, 4 s; others stop with the reason |
| Score until good | `check(output) -> (score, issues)`, `repair(output, issues)`; rounds until `target`, best kept; below target is marked, never shipped as passed |
| Persistent memory | first-answer fails go to `lessons.py` and lead the next prompt; `journal.jsonl` keeps every attempt, score and route |
| Route by job | routes `fast` (picks, slot filling), `strong` (second repair round), `vision`; env `DECK_STUDIO_ROUTE_FAST/_STRONG/_VISION`, Ascend defaults deepseek-v4.1-flash, qwen4-35b-a3b, qwen3.8-27b |
| Verify last | the last step re-reads the outputs (Excel recalculated against python's sums, files exist, governance scores) |

## Weak model rule

A weak model never decides structure. Rules decide it from the data (`app_studio/intent.py`,
`plan_app.py`, `kb_deck.write_rules`); the model only picks among listed options or rewrites words
into slots, and every pick or number is checked against what the rules listed or the rows hold. A bad
reply leaves the rules' answer in place, with a note.

## App Engine run (app_studio/pipeline.py)

`guess` (columns typed, plan, 2-4 questions from the data's own columns, confirm text) -> user answers
-> `plan` -> `dashboard` (rules-built app.json, governance 100 required) -> `excel` (SUMIFS formulas,
native charts, recalculated in LibreOffice and compared) or `fill_template` (the user's workbook) ->
`ppt` and `word` (same figures; `--kb` puts the PPT on KB templates) -> `verify`.

Measured on examples/inputs/hc-demo-zh with no model: dashboard 100, Excel totals 159.2 / 139.7 / 19.5
equal after recalculation, PPT and Word 0 fails, verdict ok, about 10 s.

## Shim and battle

`DECK_STUDIO_PROVIDER=shim` with DECK_STUDIO_SHIM_KEY (or ANTHROPIC_API_KEY) sends studio calls to Claude
through Anthropic's OpenAI-compatible endpoint; routes fast=claude-haiku-5-5, strong=claude-sonnet-5-6. It
stands in for the Ascend plaza in battle tests on fictional data only (company content stays on ascend).
`python -m app_studio.battle --data examples/inputs/hc-hard-zh -o out/battle` writes battle.json and battle.md:
first answer, final answer, rounds, seconds, tokens per case. Results: docs/APP-LEARNING-LOG.md.

Repair target: DECK_STUDIO_APP_TARGET (default 90): warnings are repaired too until the score reaches it.

## CLI shim (no API key)

`python -m deck_engine.studio.cli_shim --port 4310` answers `POST /v1/chat/completions` like the Ascend plaza,
by running `claude -p` with the owner's own Claude login (CLAUDE_CODE_OAUTH_TOKEN). Point the studio at it with
`DECK_STUDIO_PROVIDER=shim DECK_STUDIO_LLM_BASE_URL=http://127.0.0.1:4310/v1 DECK_STUDIO_SHIM_KEY=<SHIM_KEY>`.
Ids with haiku run Haiku, opus runs Opus, anything else Sonnet. WebSearch and WebFetch are allowed by default
(`--tools Read` turns web off), pictures in image_url parts are read through the CLI's Read tool. Binds
127.0.0.1, needs the bearer key when SHIM_KEY is set, logs only model, seconds and token counts. Fictional or
owner-approved content only.
