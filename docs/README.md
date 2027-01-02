# All documents in one place / 所有文档在这里

Start with the first table. The rest is for people who change the code.
先看第一张表，其他的是给改代码的人看的。

## For everybody / 给所有人

| What / 看什么 | Where / 在哪里 |
|---|---|
| Why this exists, the one goal, what waits / 为什么做、唯一的目标、什么先不做 | [WHY.md](WHY.md) |
| Guide, Chinese and English on every page / 教程，每页中英对照 | `deck_engine/studio/work/playbook/guide.pdf`; in the app: Examples and guide / 示例和教程 |
| Posters, pictures, video / 海报、图片、视频 | `media_engine/static/guide.pdf` |
| Every example with its papers and finished files / 全部例子、资料、成品 | `python packaging/share.py --zip`, then open `index.html` |
| First steps for a colleague / 同事上手 | [QUICKSTART-zh.md](QUICKSTART-zh.md), `packaging/kit/guide-zh.txt`, `packaging/kit/guide-en.txt` |
| A laptop with Ascend only / 只能连昇腾的电脑 | [OFFLINE-HANDOFF.md](OFFLINE-HANDOFF.md) |
| Teach it your team's deck / 教它做你们团队的胶片 | [PROJECT-DECKS.md](PROJECT-DECKS.md) |

## Release / 发布

`python packaging/release.py` on Windows: builds the exe, lets it test itself, makes every example and guide, packs `dist/DeckStudio-Kit.zip`.
With `--templates SEED` the kit holds company pages and is for colleagues only.

## The engines / 各个引擎 (each file is the contract of its part)

| Part | Page | Document | Code |
|---|---|---|---|
| Front page: one line in, any file out | `/` | [WORK.md](WORK.md) | `deck_engine/studio/work/` |
| Generation quality and variety scenarios | | [GENERATION-SCENARIOS.md](GENERATION-SCENARIOS.md) | `tests/scenarios_generation/` |
| Memory map: what every agent remembers | `/memory/` | [MEMORY.md](MEMORY.md) | `deck_engine/memory/` |
| Knowledge: processes, roles, papers, for every project | `/knowledge/` | [KNOWLEDGE.md](KNOWLEDGE.md) | `deck_engine/studio/know/` |
| Slides: whole-deck designs, recipes, forms that grow, tools for a model | `/` | [WORK.md](WORK.md), CLAUDE.md | `studio/suite.py`, `recipe.py`, `fit.py`, `agent.py`, `dense_mode.py` |
| Slide editor | `/deck/` | [STUDIO.md](STUDIO.md) | `deck_engine/studio/` |
| Same format as a sample | `/` | [SAME-FORMAT.md](SAME-FORMAT.md) | `studio/same.py` |
| Change a finished file by hand: workbooks, documents, slides, pictures | `/edit/` | [EDITORS.md](EDITORS.md) | `studio/edit/` |
| Project spaces: papers, ontology, cited answers | `/` | [PROJECT-SPACE.md](PROJECT-SPACE.md) | `deck_engine/project/` |
| Documents, product catalog | `/doc/` | [CATALOG.md](CATALOG.md) | `doc_studio/` |
| Workbooks and dashboards | `/doc/workbook/` | [WORKBOOK.md](WORKBOOK.md) | `doc_studio/workbook/` |
| Daily and weekly logs | command | [LOGBOOK.md](LOGBOOK.md) | `app_studio/logbook.py` |
| Apps | `/app/` | [READY-APPS.md](READY-APPS.md) | `app_studio/` |
| Posters, pictures, clips, film | `/media/`, `/video/` | [MEDIA-ENGINE.md](MEDIA-ENGINE.md), [VID-ENGINE.md](VID-ENGINE.md) | `media_engine/`, `vid_engine/` |
| Project reviews | `/cases/` | [PROJECT-DECKS.md](PROJECT-DECKS.md) | `studio/cases/` |
| Skills, connections, DeepSeek harness (MCP) | `/` | [SKILLS-CONNECTORS.md](SKILLS-CONNECTORS.md), [CLAW-FLOW.md](CLAW-FLOW.md) | `studio/skillbook.py`, `studio/dsh_plugin/` |
| Usage, quota units, comparing the keys | `/#/usage` | [SPEND.md](SPEND.md) | `studio/spend.py`, `studio/compare.py` |
| North star gaps | | [NORTHSTAR_GAPS.md](NORTHSTAR_GAPS.md) | MCP create/add-page, N decks, external model |
| The run harness | | [HARNESS.md](HARNESS.md) | `studio/harness.py` |

## Shared knowledge / 共用的知识

[KB-BUNDLE.md](KB-BUNDLE.md) (take a knowledge base apart), [KB-DISTRIBUTION.md](KB-DISTRIBUTION.md) (give it to everybody),
[KB-ORCHESTRATION.md](KB-ORCHESTRATION.md) (use it in decks), [KB-MSI-RUN.md](KB-MSI-RUN.md) (one run, step by step), [LANES.md](LANES.md),
[HUB.md](HUB.md), [INTAKE.md](INTAKE.md), [GATES.md](GATES.md), [LEARN.md](LEARN.md), [CONNECT-OUTSIDE.md](CONNECT-OUTSIDE.md).

## What was learned / 学到的

[LEARNING-LOG.md](LEARNING-LOG.md) (slides), [APP-LEARNING-LOG.md](APP-LEARNING-LOG.md), [VIDEO-LEARNING-LOG.md](VIDEO-LEARNING-LOG.md),
[DESIGN-CRAFT.md](DESIGN-CRAFT.md) with [its sources](DESIGN-CRAFT-SOURCES.md), [BATTLETEST.md](BATTLETEST.md), `../BUGS.md` (every fault with its cause and test).

## Old, kept for the reasons / 旧的，留着看原因

[ENGINE-PLAN.md](ENGINE-PLAN.md), [RESEARCH-STUDIO.md](RESEARCH-STUDIO.md), [RESEARCH-NEXT-LEVEL.md](RESEARCH-NEXT-LEVEL.md),
[VARIATION_ENGINE.md](VARIATION_ENGINE.md) (a bench, called by nothing), [history/](history/).
