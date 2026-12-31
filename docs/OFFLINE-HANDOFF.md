# Offline handoff (VPN laptop, Ascend only)

Take a built DeckStudio.exe and its kit onto a company laptop that can reach only the Huawei Ascend
Model Plaza. No internet, no Gemini, no Cursor, no Tailscale, no bridge to the public net.

## What you copy

From the machine that built the kit (USB, NAS share on the intranet, or a folder already on the laptop):

1. `DeckStudio.exe`
2. `DeckStudio-Kit.zip` from `python packaging/make_kit.py --exe DeckStudio.exe [--templates SEED] -o DeckStudio-Kit.zip`

KB-derived templates (`--templates`, from `kb_polish export` or `kb_structure`) stay colleague-only.
They are not in git. A kit without `--templates` still runs; it uses the built-in looks.

Unpack the kit next to the exe, or leave `cases-pack*.zip` and `kb-pack-*.zip` next to the exe or in
Downloads. The exe imports them on start. No URL is required.

## Keys on the laptop

In `%USERPROFILE%\.deck-studio\.env` (or the folder the tray uses):

```
DECK_STUDIO_PROVIDER=ascend
ASCEND_API_KEY=...
```

MAX / DEF / FREE keys work the same (`ASCEND_API_MAX`, `ASCEND_API_DEF`, `ASCEND_API_FREE`). Do not
set `DECK_STUDIO_LLM_BASE_URL` to a public host. Do not set `GEMINI_API_KEY`, `DEEPSEEK_API_KEY`,
`DASHSCOPE_API_KEY`, `CURSOR_API_KEY` or `DECK_STUDIO_KB_PACK_URL`. The plaza models used:

- chat fast: deepseek-v4.1-flash
- chat strong / repair: qwen4-35b-a3b
- vision: qwen3.8-27b

## Selftest

In the folder that holds the exe:

```
DeckStudio.exe --selftest
```

It writes `selftest.txt` there. Exit 0 means the exe, the front page, skills, playbook and a 2-slide
PPTX are intact. It does not call the plaza.

## Smoke run (Ascend)

1. Start `DeckStudio.exe`. The tray opens `http://127.0.0.1:8795/` (or the next free port in 8795-8814).
2. Connections: Ascend is active. A failed plaza ping is a plaza or VPN problem, not a missing internet path.
3. New chat. Drop the invented papers from the kit (or any mix of Word, PDF, pictures, Excel). Do not pick a mode.
4. Type one line (for example a weekly report or a DTRb). Accept the card.
5. The run should finish with pages on screen and a PowerPoint in the result. A new deck tries a few
   distinct layouts (`DECK_STUDIO_DESIGNS`, default 3); pick one from 成果. A picture without the
   vision model still sits as a picture; with the plaza vision key it is read into facts.

If the plaza is unreachable, the card still stands from rules; the file is not made until a model answers.

## Structure-only templates (optional, on a machine that already has the KB)

kb_polish already drew quality >= 4 (leave those). This route is for the rest: quality 3 / 2 / 1,
editable canvas pages, and a retry of kb_polish `weak` rows. Two steps, no bridge:

(a) On the NAS / owner machine (no model, no pictures leave):

```
python -m deck_engine.studio.kb_structure export --kb <kb> --out structure.json --min-quality 1 --retry-weak <polish-state>
```

Copy only `structure.json` (de-identified, leak-gated). (b) On a connected machine with Gemini:

```
DECK_STUDIO_PROVIDER=gemini
GEMINI_API_KEY=...
python -m deck_engine.studio.kb_structure redraw --in structure.json --out <state> --via gemini
```

`redraw` refuses a file that was not written by `export` (kind, gated flag, sha256, a second leak
pass). Gemini talks to `https://generativelanguage.googleapis.com/v1beta/openai` with
`Authorization: Bearer`. Default chat id `gemini-flash-latest` (fallback `gemini-3.8-flash`,
`gemini-pro-latest`); set `DECK_STUDIO_LLM_MODEL` to pick another. Vision default `gemini-3.8-flash`.

On the VPN laptop, skip Gemini: `run --via auto` uses ascend, or text-only layouts with `--via off`.

Then pack:

```
python -m deck_engine.studio.kb_pack build --kb <kb> --out <releases> --templates <state>/templates.sqlite
```

Copy the `kb-pack-*-full.zip` next to the exe on the laptop. No server.

## What this does not do

- It does not fetch models, fonts, or templates from the internet.
- It does not add a path between the VPN and the public net.
- Gemini stays unused unless someone on a connected machine sets the shim extra.
