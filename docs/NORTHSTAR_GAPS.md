# North star gaps

Audit of Deck Engine on `claude/one-version` against the north star. Status is
done, partial or missing. File evidence is from this tree. Out of scope on this
branch: project spaces (`cursor/project-space`), memory layer
(`cursor/memory-arch`), plan-to-deck plus xlsx pack (`cursor/plan-pack`).

North star: an AI agent living in PowerPoint, usable as a plugin or MCP for a
DeepSeek-style harness and as its own agent for docs, decks, apps and media;
Ascend the only default provider with no provider settings, plus
add-external-model by pasting API key and base URL with auto-fetched models;
DeepSeek-like UX; high quality in every scenario; formbank toward 1000+ fill-in
forms; N decks at once; MCP that can create a new deck and add pages; learning
from the user's local files; product polish.

## Scoreboard

| Item | Status | Evidence |
|---|---|---|
| Agent in PowerPoint (plugin) | missing | No Office add-in, no `Office.js` host. Closest: PPTX out (`deck_engine/pptx_out.py`) and the harness in `deck_engine/studio/agent.py`. |
| MCP for a DeepSeek-style harness | partial | DSH overlay and stdio server: `deck_engine/studio/dsh_plugin/` (`mcp.py`, `install.py`). DSH tools now include `deck_create`, `deck_add_page`, `deck_many`. Harness MCP: `python -m deck_engine.studio.agent mcp` with create, add_page and the page tools. Still a sidecar, not inside PowerPoint. |
| Own agent for docs, decks, apps, media | partial | Front page `/` (`docs/WORK.md`, `studio/work/`) makes decks, docs, workbooks, apps, posters, films. Editors: `/deck/`, `/doc/`, `/app/`, `/media/`. Not one agent living inside PowerPoint. |
| Ascend the only default, no provider settings | partial | Empty `which()` is Ascend (`provider.which`). Connect page (`work.js`) shows Ascend keys and no provider pills. Advanced Deck Studio settings still list the four providers. |
| Add external model: key + base URL, auto-fetch models | done | `POST /api/providers/external` (`connections.add_external`) fetches `GET {base}/models`, saves as custom, keeps Ascend active unless `use` is true. Connect page and Deck settings both have Add external model. |
| DeepSeek-like UX | partial | Front page is one line plus upload (`work.js`, `docs/WORK.md`). Same-mode exists (`studio/same.py`, `docs/SAME-FORMAT.md`). Plan card still has way/sample/looks choices. Settings still have provider toggles. |
| High quality in every scenario | partial | Governance (`critic.py`, `browser.py`), figure guard (`studio/trace.py`), harness take-back (`studio/agent.py`). Taste and dense checks exist. Not every lane is at the same bar. |
| Formbank toward 1000+ forms, original wording | partial | `studio/formbank.py`, `deck_engine/forms.json` holds 549 house forms. Learn/merge/count exist. Forms are masked (words become placeholders), so original wording is not kept on the travelling form. Count is under 1000. |
| N decks at once, different styles or seeds | done | Studio setting `many_n` / `many_mode` (`GET/PUT /api/settings`), `POST /api/decks/{id}/many`, Look panel "Make N decks". CLI `variants --mode styles`. MCP `deck_many`. Code: `studio/many.py`. |
| Same-style reseed varying details | done | Default mode `reseed`: pack stays, seed becomes `{seed}-r{i}`. Studio setting default is reseed. |
| MCP create a new deck and add pages | done | Harness: `create`, `add_page`; MCP can start with no run folder (`agent.blank`). DSH: `deck_create`, `deck_add_page`. Bad JSON falls back to compose. |
| Learning from the user's local files | partial | `studio/learnkit/`, `formbank learn`, `intake/`, `studio/learn.py`. Local PPTX/PDF can become forms or skills. Not yet the default path of every new deck. |
| Product polish | partial | One shell (`static/shell.js`), live progress (`static/live.js`), tray exe. Settings and provider UX still look like a lab. |
| Works with any model (schema, retry, fallback) | partial | `provider.py` fallback chain, `jsonfix.py`, `schema.validate`, compose floor. Small models still depend on repair rounds. Shim provider exists (`DIRECT["shim"]`). |
| Project spaces | out of scope | Other branch. Front page already has projects (`docs/WORK.md`); the north-star "people can add projects, local file" work is not this branch. |
| Memory architecture | out of scope | Other branch. Today: two shelves in `studio/work/memory.py`. |
| Plan to one-page PPTX and one-sheet Excel | out of scope | Other branch. |

## Built on this branch

1. MCP `create` / `add_page` on the harness server, and `deck_create` / `deck_add_page` / `deck_many` on the DSH server. A new deck can start with no run folder. Bad JSON is repaired or replaced by a compose floor.
2. N decks at once: `studio/many.py`, CLI `variants --mode reseed|styles`, MCP `deck_many`, studio setting `many_n` / `many_mode` and Look panel "Make N decks". Same-style reseed keeps the pack and varies the seed (and variety details).
3. Add external model: `POST /api/providers/external` takes base URL and key, fetches models, leaves Ascend as the active default unless `use` is true. Empty `which()` is Ascend. Connect page: Ascend keys first, then add external model.

## Still open after this branch

- PowerPoint plugin (Office add-in).
- Form bank to 1000+ and a path that keeps original wording on the person's own laptop copy.
- DeepSeek-like UX with no leftover toggles on the plan card.
- One agent that lives in PowerPoint, not only beside it.
- Project spaces, memory map, plan-to-deck+xlsx: other branches.
