# deck-engine

Give it your files and say who it is for. It makes the slides, the document, the app, the poster or the short film,
and checks every one before you get it. It runs on your own computer.

| Class | You give | You get | Open |
|-------|----------|---------|------|
| **Deck** | tables, notes, papers, or one line of brief | PowerPoint with native text, charts and tables; PDF; PNG | `/` |
| **Doc** | notes, minutes, figures, or a finished Word file as the sample | Word with real styles; PDF | `/doc/` |
| **App** | your tables | a small web app with its own database, history and undo | `/app/` |
| **Media** | the words and the occasion | posters (PNG, JPG, PDF, PowerPoint), pictures, clips, voice | `/media/` |

What it will not do: make up a figure. Numbers come from your rows and are traced back to a cell. A page
that fails a check (text cut off, too small, too pale, a number with no source) is marked not shippable.
On a poster, a picture model draws the scene only; the words are set as real type and read back.

All documents, guides and examples in one list: [docs/README.md](docs/README.md) (中文和英文). Release for colleagues: `python packaging/release.py`.

## Install and run

Windows, Python 3.13 (python.org), and Chrome or Edge. The browser you already have is used.

```powershell
git clone https://github.com/Netie-AI/deck-engine.git
cd deck-engine
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python.exe -m deck_engine studio --open
```

The studio opens at `http://127.0.0.1:8795/`. Next time, double-click `studio.cmd`. It answers this computer only.

It works with no model: rules lay out your data. To let a model write the storyline, open the model button at
the bottom left and paste a key. Keys stay in `~/.deck-studio/.env` on your computer. Films get ffmpeg by themselves the first time; clips need ffmpeg
(`MEDIA_FFMPEG` or on PATH).

## What it looks like

Rendered by this repository from its own examples. All data is fictional and says so on the page.

| | |
|---|---|
| ![Margin bridge: waterfall with four labelled moves](assets/screenshots/decks/retail-board-02-margin-bridge.png) | ![Regional growth: heat table with trend lines and a bar ranking](assets/screenshots/decks/portfolio-matrix-04-region-heat.png) |
| `examples/retail-board.json`, slide 2 | `examples/portfolio-matrix.json`, slide 4 |
| ![Before and after: handling time per site as a dumbbell chart](assets/screenshots/decks/before-after-01-handling-time.png) | ![App Studio: a sales insights app built from the insights template](assets/screenshots/apps/insights-overview.png) |
| `examples/before-after.json`, slide 1 | App Studio, `--kind insights` |

How each picture was made: [assets/screenshots](assets/screenshots/README.md).

## Command line

```powershell
.venv\Scripts\python.exe -m deck_engine render examples\retail-board.json -o out\retail
.venv\Scripts\python.exe -m deck_engine check examples\portfolio-matrix.json
.venv\Scripts\python.exe -m deck_engine render examples\doc-memo.json -o out\memo
.venv\Scripts\python.exe -m app_studio build --kind insights -o out\app
.venv\Scripts\python.exe -m app_studio serve out\app --port 8800
.venv\Scripts\python.exe -m media_engine poster brief.txt
```

`render` writes the files, one PNG per slide, `contact.png` with all of them, and `report.json`:

```
ok=True score=100.0 fails=0 warns=0
```

`check` prints the titles alone, which should tell the story. `--preset` picks a look and `--story` the
narrative; `GET /catalog` lists them all. `python -m app_studio kinds` lists the six kinds of app.

## As a service

The engine under the studio takes a JSON spec over HTTP. It holds no keys and calls no model.

```powershell
.venv\Scripts\python.exe -m deck_engine serve --port 8790
```

In a second terminal, wrap a spec in a request body and ask for a PPTX:

```powershell
.venv\Scripts\python.exe -c "import json; json.dump({'spec': json.load(open('examples/before-after.json', encoding='utf-8')), 'format': 'pptx'}, open('out/body.json', 'w', encoding='utf-8'))"
curl.exe -s -o out\before-after.pptx -D - -X POST http://127.0.0.1:8790/render -H "Content-Type: application/json" --data-binary "@out\body.json"
```

```

The headers `x-deck-score`, `x-deck-fails` and `x-deck-warns` carry the result. With `"strict": true` a deck
that fails a check comes back as 422 and a report. Over HTTP one spec may hold 80 slides, 60 rows per deck
table and 400 points per chart series, and one render may take 300 seconds (`DECK_ENGINE_RENDER_TIMEOUT`).
The studio and the command line have none of the row, point and time limits. A spec that names its data is
bound only with `"bind_data": true`.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest tests/test_fast.py tests/test_studio_provider.py -q
.venv\Scripts\python.exe -m pytest tests -q
```

The first line takes seconds. The second is the whole suite; it renders in a real browser and takes many
minutes. The approved pictures in `tests/golden` were made on Windows, so `test_golden_slides` can fail on
Linux, where other fonts stand in.

## More

- [docs/STUDIO.md](docs/STUDIO.md): the studio, step by step. Chinese quick start: [docs/QUICKSTART-zh.md](docs/QUICKSTART-zh.md).
- Playbook: open "Examples and guide" in the studio, or [the guide as PDF](deck_engine/studio/work/playbook/guide.pdf): 27 examples with prompts, papers and finished files.
- [docs/READY-APPS.md](docs/READY-APPS.md): fourteen ready-made business apps (ERP, CRM, service desk, 3D data room and more).
- [docs/SAME-FORMAT.md](docs/SAME-FORMAT.md): a new file in the format of one you already have.
- [docs/MEDIA-ENGINE.md](docs/MEDIA-ENGINE.md): posters, pictures, clips and voice.
- [docs/VID-ENGINE.md](docs/VID-ENGINE.md): the Film part of the Media tab: own lines to storyboard, timeline and MP4.
- [CLAUDE.md](CLAUDE.md): the laws, the packs, every command and the HTTP API.
- [LICENCES.md](LICENCES.md): every picture and its licence. [CHANGELOG.md](CHANGELOG.md): what changed.
