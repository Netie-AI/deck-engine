# Generation scenarios / 生成场景

Lane: what a new deck looks like. Screens and editors are out of this note.

The suite lives in `tests/scenarios_generation/` and `tests/test_scenarios_generation.py`.
Papers are invented. The old quality score is not used as proof. Pages are judged from the spec
and, when Chrome is there, from rendered PNGs.

## CI (stand-in writer)

```
python -m pytest tests/test_scenarios_generation.py -q
```

The stand-in follows the prompt. It never invents a figure that is not in the notes.

## Founder's box (real model)

Set the studio provider and its key, then:

```
DECK_STUDIO_SCENARIOS=live DECK_STUDIO_PROVIDER=sonnet DECK_STUDIO_KEY=... \
  python -m pytest tests/test_scenarios_generation.py -q -s
```

Use the same env names the studio already reads (`DECK_STUDIO_PROVIDER` plus the key for that
provider: `OPENVAULT_KEY`, `ASCEND_API_KEY`, `DEEPSEEK_API_KEY`, `DASHSCOPE_API_KEY`, or
`DECK_STUDIO_LLM_BASE_URL` / `_MODEL` / `_KEY`). Restricted pictures still go only to Ascend.

Write renders under `out/scenarios_generation/` with `DECK_SCENARIO_OUT`.

## Cases

| Id | Request | Pass |
|---|---|---|
| G1 | Written work plan | At least 5 pages, mixed layouts, formbank/bloom/KB path, hw-report type 46/21 |
| G1 dense | Same plan, 密排 | At least one content page with 500+ Chinese chars |
| G2 | 密排 or 详细 in the request | Dense mode on, no leftover `==` or `**`, at least 4 content pages |
| G3 | Pitch that asks for pictures | Free image search runs, query matches the topic, a photo is placed |
| G4 | Papers with pictures | Each picture is understood, then placed or left out with a reason |
| G5 | 帮我做个汇报 | At most 3 questions, or defaults stated; a deck still comes out |
| G6 | Two users, same kind, different papers | Different seeds and layout sequences; taste stays in the local store |
| G7 | Poster or expressive deck | Poster stays a poster; expressive deck is not forced into hw-report |

A stored golden is never treated as a generated result.
