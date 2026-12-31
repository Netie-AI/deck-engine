# Project spaces

A project is one folder on this computer. Papers go in once. Later chats, questions and files use that folder.

CLI:

    python -m deck_engine project demo -o out/project-demo
    python -m deck_engine.project demo --no-render -o out/project-demo

The demo uses invented Harbour Devices papers in `examples/project-space/`.

## What is kept

Under the user data dir (`DECK_STUDIO_STORE` or `~/.deck-studio`):

- `projects/<id>/` for the CLI store: `project.json`, `files/`, `ontology.json`, `index.sqlite`
- Studio chats still live in `same/projects/<id>/`. The same ontology files are written there when papers are added or removed.

Each fact names the file, the page or paragraph, and a quote copied from that place. Links join facts that sit in different files and share a name, a figure or a date. A finished `.pptx` or `.docx` also keeps its page titles in `ontology.json` under `decks`.

The knowledge shelf (docs/KNOWLEDGE.md) is one more index of this kind in `knowledge/`, with sources, marks and a word search beside it.

## Memory

Project spaces call `deck_engine.memory.open(store)` only. They keep no memory store of their own. On upload, facts and the page structure of a finished deck go into the project index, and into project memory when that package is on the tree. An answer lists what it used: the paper lines, then the memory lines `retrieve` found. A claim that contradicts its source line is flagged.

## Front page

One input, no toggles. `@Project name` sends the line to that project. A dump with no request asks what the papers are for and which past deck or format to follow. A `.pptx` offers "make slides like this file" or "improve it". A request for a report like the previous one finds that earlier deck across projects and follows its structure. A request that names 胶片 stays a deck. Answers say "I used these N things" and name each paper line and memory line. A dump can become a two-page map (items to actions, then tracking) and a workbook whose Track sheet points at Plan.

The project's last look is reused unless the request names another style.

## Models

Any studio provider works: Ascend, an OpenAI-compatible URL, a free small model, the shim. JSON is checked. A bad answer is retried, then rules stand. Figures in an answer must appear in a cited fact.
