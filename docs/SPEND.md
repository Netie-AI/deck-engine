# What a piece of work uses, and which key is enough

Page `/#/usage` (menu "..." at the bottom left, or the small line under a finished result). Code: `deck_engine/studio/spend.py` (ledger, prices),
`compare.py` (the comparison), `usage_api.py` (`/api/usage/...`), `static/usage.js`. Tests: `tests/test_spend.py`.

## Not checked against the real plaza

All of this was built and tested on `tests/stand_in_plaza.py`. The shape of the price list (`{base without /v1}/api/pricing`: `data[].model_name`,
`quota_type`, `model_ratio`, `completion_ratio`, and `group_ratio`) is the one new-api gateways use; nobody has compared it with the list of the
Ascend plaza yet. The groups are taken to be called `free`, `default` and `max`, like the keys. If a part is missing or has another name, the page says
that the price is not known and still shows tokens and time. After the first real day compare one figure with the plaza's own usage page.

## The ledger

`STORE/usage/YYYY-MM.jsonl`, one line for every question to a chat model:
`at, job, kind, where, provider, key (free|default|max|key|none), model, in, out, cached, secs, ok, why, try (first|retry|key|model)`.

- No key, prompt, answer or file name. Titles are read from the chat when the page is opened. `where` is the id of the project and chat.
- Written in `provider._post`, where every question to a chat model leaves. Decks, documents, workbooks, apps with the studio model, same mode, picture
  reading, poster texts, film texts, intake and gates all pass there.
- A token count the server did not send is null and shown as not known, never 0. A failed question has no count; the plaza may bill it all the same.
- The job travels in a context variable set by `pace.heard`. A thread that asks a model comes from `spend.Pool` or `spend.carry`: a bare pool loses the
  job, the pin and the stop (a test looks for bare pools).
- Asking again because the answer was not usable JSON (`kb_fill.ask`, up to three times) is a new `first` line, not a `retry`.

## What one question may cost

At most 8 calls over all keys and models (`provider.MOST_CALLS`). Order: the first model with every key that lists it, the cheapest first (the first
one twice when the plaza stumbles), then the next models. A refused key, and one at its limit for two models, is left out. When all that was busy, it waits
4 seconds once and asks the first busy one again. Then it is `provider.NobodyAnswers`: every caller stops there (`again` is False, also through `model.ModelError`),
the chat says why in one sentence and offers "Try again" (`/messages/<id>/again`), which does the same step once more. An answer that came but is no use is another thing:
`kb_fill.ask` asks for it again, up to three times. A question the server refuses (400, 413, 422) is not repeated.

A paper goes out once in a question (tests/test_sent_once.py): the lines the project index copies out of papers are for the search, not for prompts
(`memory.retrieve(index=False)`), and an upload makes the index by rules, without a model. When an answer or the action map needs it, a model reads the papers
it has not read yet, in one question inside that job (`project_space.read_new`); what it found in the others is kept.

Not counted: the connection test and the model check of the Connect page (`connections.test`, `autoconnect`), apps written by Cursor's cloud agents
(`app_studio/cursor.py`), the web search of DeepSeek or Gemini (`look_up.backed_hits`), the `claude` command and a local picture model of the KB
tools (`kb_cards`, `kb_caption`), the slide reviewer with its own key (`deck_engine/review`), and the test provider `mock`.
Pictures, clips and voice lines (`media_engine/plaza.py`) are a line with `task: true`: they have a price for each piece in money, not in quota
units, so they are counted and never added to the units.

## Quota units and money

`(in + out x completion_ratio) x model_ratio x group_ratio`, with the price list that held on that day (`usage/prices.json`, fetched at most once in 20 hours
when the page is opened, or by the button). Cached tokens are priced in full, so the figure is an upper bound where the plaza gives a discount. A sum
has units only when every answer in it has a price. Money appears only after a person typed what so many units cost (`usage/unit.json`).

## Compare my keys

On the page, or:

```
python -m deck_engine.studio.compare --demo f-minutes --keys free,default,max -o out/compare
python -m deck_engine.studio.compare --demo f-minutes --keys free,default,max --times 3
python -m deck_engine.studio.compare --all --keys free
```

It says what it will probably use and asks once (`--yes` skips that). The estimate comes from earlier comparisons on this computer. Without `-o` the
result stands on the page too. `STORE/compare/<id>/` holds `compare.json`, `report.html`, and each run's pages, file and `record.md`.

- Every run starts from an empty store: the same papers, words, answers and seed (the seed of the design; the model itself still varies). So your own memory,
  templates and knowledge base are not in it.
- A run may use its own key only (`spend.work(pin=...)`): in this job, not in the environment, so other work goes on with the usual keys. A key that fails is
  shown as failed. Another model of the same key may step in, and the models are listed. A key that does not list the usual model starts with the next one it has.
- The line at the end names the cheapest key that came through every time with no more faults than the best, a score at most 3 lower and at most twice the time.
  Under three runs for each key it is worded as a hint. It says when all keys used the same model.
- Stop: no further question goes out; the answer on its way is waited for.
- The workbook, app and film examples also leave their project in their own studio.
