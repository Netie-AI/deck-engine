# Memory: one local store for every agent

Page `/memory/`. Code `deck_engine/memory/`. Contract for project spaces: call the port, do not open the SQLite file.

Every generation (decks, docs, sheets, apps, media, chat) reads and writes the same store on this computer.
No external service. Lexical BM25 is the baseline; hashed vectors are optional (`DECK_MEMORY_VECTORS=0` turns them off).
A model is never required. When a model is used, the reply is schema-checked, retried once, and rules run if JSON is bad.

## Port

```
from deck_engine.memory import open as open_memory

m = open_memory(store)                 # DECK_STUDIO_STORE or ~/.deck-studio
m.write(text, typ="preference", scope="user")
m.retrieve("pump review", scopes=[("user", ""), ("project", pid)], budget=800)
m.prompt("pump review", project=pid, agent="deck")
m.extract(said, ask=None, project=pid) # ask optional
m.accept(agent="deck", project=pid, edited=True, note="title shortened")
m.edit(id, text)
m.forget(id)
m.fold()                               # index formbank, taste, lessons, same-mode, media
m.consolidate()
m.map_markdown()
```

`prompt_for(...)` is the one-liner generators use. Pass `root` (the studio store) and `project`. Failures are raised, not swallowed. Paper-learned lines stay out unless `papers_ok` is true (Ascend / intranet).

## What is kept

| Field | Meaning |
|---|---|
| type | preference, style, correction, fact, person, word, open, form, lesson, pick, edit, delete, session |
| scope | user (every project), project, session |
| subject | key so a newer line of the same type versions the old one |
| valid_from / valid_until | the window the fact is true |
| version / supersedes | history of the same subject |
| provenance | by, where, source, agent |
| folded | pointer at formbank, taste, lessons, same-mode or media; the payload stays in that store |

SQLite and a JSON snapshot live under `<store>/memory/`. Git does not hold them.

Old two-shelf JSON (`work/memory.json`, `<project>/memory.json`) is migrated once. The front-page shelf (`studio/work/memory.py`) is a compatibility layer over this store.

## Extract, retrieve, consolidate

1. Extract candidate lines (model or rules).
2. Add, update (version), or delete.
3. Retrieve by relevance + recency + importance inside a token budget. User scope is always included; project and session only when named.
4. Consolidate: merge near-duplicates, expire session lines older than 14 days, write `MAP.md`.
5. Write-back after the person accepts, edits or deletes output. An edit stores what changed on the map; edit notes stay out of the next prompt. A note that only says a page was edited by hand is not kept.
6. `forget` deletes the line, its versions, the WAL, the JSON snapshot and `MAP.md`.
7. A correction keeps before, after, and one plain rule. Default is only this time: stored, not applied to the next file. The person is asked "only this time, or always?". Always, or the same correction twice, is applied in later generations. An edit note of similar words does not replace that correction.

Secrets (keys, passwords, ID numbers) are refused. Lines learned from company papers go to a model only on Ascend.

## Demo

```
python -m deck_engine.memory demo --store /tmp/deck-memory
python -m deck_engine memory map --store /tmp/deck-memory
```

Invented names only in tests (`tests/test_memory.py`).
