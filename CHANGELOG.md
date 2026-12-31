# Changelog

## Unreleased

- Three boxes on the home page, free, default and max; one key is enough. The models are found, tried and given jobs while you watch, and under each
  box stands whether its key works. A key in the wrong box goes to the right one; a refused key is not saved and never replaces a working one; every trouble says what to do, in both
  languages. A model only the max key opens no longer becomes the writer, the fast or a stand-in model while a cheaper key has one that answers;
  keys in the env file that were never looked at are spent cheapest first; a key that was passed over is named in `fallback_from`.
  The start window says which model writes, or to paste the Ascend key on the page.
- North-star gaps: MCP can create a deck and add a page (`deck_create`, `deck_add_page`, harness `create` / `add_page`); N decks at once with same-style reseed (`studio/many.py`, `variants --mode reseed|styles`, studio setting Make N decks); add an external model by pasting base URL and key (`POST /api/providers/external`); Ascend is the default when no provider is named. Audit: `docs/NORTHSTAR_GAPS.md`.
- Deck Studio `/deck/` serves Inter from this machine, so window `load` does not wait on Google Fonts.
- Format preview pictures start after window `load`, so a cold preview render cannot hold `/deck/` open.
- Shared local memory (`deck_engine/memory/`): typed, versioned, scoped; every generator reads it; map at `/memory/`.
- Every result on the front page names the memories, papers and samples it used. Each can be opened or left out; leaving one out makes the file or the answer again without it.
- A design change the tools refuse is said, and the page stays. It is not rewritten as if the page had been asked to change.
- Project spaces: dump papers into a local project, keep an ontology with file, place and quote, ask with citations, `@project` from the front page, and a two-page action map plus a linked workbook. Upload indexes facts and finished-deck page structure. A later project can follow the previous deck. Memory goes through `deck_engine.memory.open(store)` only. Demo: `python -m deck_engine project demo -o out/project-demo`.
- One version: whole-deck designs, recipes, forms that grow with the data, tools for a model (`suite`, `recipe`, `fit`, `agent`), dense decks (密排),
  the learning kit, product catalogs, pitch templates, the DeepSeek harness plug-in (MCP) and seven more skills are together, in both languages.
- `packaging/release.py`: from the source to the kit in one command. `packaging/share.py`: every example and guide in one folder with a start page.
- Workbook examples close the SQLite file when they finish, so Windows can delete `data.db` and `release.py` can pack the kit.
- The editor page `/studio` has the one Netie look: green instead of red, Inter from this server, no capitals, and a dark version when the
  system is dark. The tile at its top left opens the other Netie apps when `DECK_SUITE_FILE` names their list. On a phone the tile stands
  first and stays while the tools slide past it.
- A missing cell is never drawn as 0 in a chart: the place stays empty (browser, PowerPoint, Word) and the report names it (`data[].missing`).
  Waterfall, donut, 100% stack, pareto, payback, slope, waffle and radar need every value and are refused with a message (#50).
- A figure under 0.005 with no decimals named reads as itself, not as 0.00 (#13). Doc text fields are escaped for the place they land in, and
  `meta.lang` and `cover.image` are checked (#23). A picture given as a `data:` URI has to be a complete base64 PNG, JPEG, GIF, WebP, BMP or SVG.
- The time left of a job is not thrown off when the computer stands still or is slow for a moment.
- NetieDeck.exe has no window any more: an icon next to the clock (`packaging/tray.py`) shows how far the work is, says when it is ready, and
  asks before it quits in the middle of a job. The computer does not fall asleep while something is made. A newer exe takes over from an older
  one; starting with Windows can be ticked in its menu (off by default). A picture is shown while the file unpacks. What it prints is in
  `~/.deck-studio/netiedeck.log`. `packaging/try_exe.py` uses the built program on a real Windows in CI.
- One card for work in progress on every page (`static/live.js`, `studio/pace.py`): the step now, percent, time left, seconds of every step, and
  the question a model is answering. The time comes from this computer's own earlier runs of the same kind and model, or from the count in the
  message (3 of 8 pages, frame 120 of 480). With neither, it says that it does not know yet. The bar never goes back. The browser tab shows the percent.
- Films get ffmpeg by themselves (`media_engine/getff.py`): 31 MB from the publisher's package, five mirrors, pinned by sha256, in
  `~/.deck-studio/tools`. The first film waits for it instead of failing.
- The project review page (`/cases/`) is in English too (`static/cases-en.js`). Prompts for WeKnow and the deck itself stay Chinese.
- Guide pictures can be given room (`room=` in `docs/guide/annotate.py`): a label that would cover the page stops the run. The marking page is redrawn.
- Ready-made apps (`app_studio/ready/`, docs/READY-APPS.md): ERP, CRM, service desk, projects, HR, expenses, assets, inspections, data room in
  3D, 3D parts, design desk, bookings, goals, contracts; Chinese and English, with invented rows or empty, no model. From the App page, the chat
  ("an ERP for orders and stock") or `python -m app_studio ready erp`. The app runtime (1.1) gained hand-over buttons in one transaction with one
  undo, notes with @ links shown on both sides, one search over everything, A4 pages, calculated columns, a calendar and a 3D view with STL.
- "Today" in an app is the day of the computer, not of Greenwich: in Singapore the two differ until 8 in the morning.
- Marks on pictures (`deck_engine/marks.py`): a box, circle, arrow or bracket on an image block, each with its number and exact name, native in
  PowerPoint, drawn in documents. A mark without a name, or called "here" or "box 1", is refused. Drawings with placeholder names (`vague_label`)
  or branches without a condition (`unlabelled_arrow`) warn. A process, cycle or funnel without its list is refused (it drew one empty arrow).
  The page `/annotate/` does the same for a photo: picture, PowerPoint or Word.
- Examples and guide (`/#/play`, `studio/work/playbook/cases.json`): 27 cases with the words, papers and steps, "See it finished" without a
  model, a pack to download, and a guide of 60 pages with marked pictures. The guides share one annotator (`docs/guide/annotate.py`): it reads
  every name from the running page and stops on a mark that is not exact. tests/test_playbook.py looks up every control a case names.
- A long document in any look may ask for its contents page (`"toc": true`). The letters inside picture data are not read as placeholder text.
- NetieDeck.exe: apps can be made and opened in it. `app_studio/runtime/server.py` was missing from the build, so every app failed there. The
  self test of the built exe now opens an app and reads its rows, makes every finished case, and opens every example.
- Two more skills: design brief and review, 3D part brief.
- Films from the chat box: one line is one shot, captions and free music, no papers or model needed; "line 2 to ...", "vertical", "dark",
  "piano" change it (`studio/work/lanes.py`). A picture or a voice line opens its own page with the words filled in. The words of a poster
  or a film stand in a box on the card; an order without words ("make a poster") asks for them and is never printed. "A report on the
  video meeting system" is a report: a Chinese request names its product last. Titles are no longer cut inside a word.
- One line on every page says whether a model is connected (`static/shell.js`), one button makes a new one, one heading style. Posters show
  whole on their tiles. Skill cards and provider notes speak the language of the page. On a phone the film tabs are clear of the menu and
  the poster page starts with the words. The work document has an example, so its picture is no longer missing.
- One studio: every page has the same menu (`studio/static/shell.js`) and everything starts from the chat box. Posters come from it too: say
  what and where, one thing per line; no papers, key or model needed, and a change is one more line ("make it blue") (`studio/work/lanes.py`).
- An English front page answers in English: results, progress and errors go through `static/say.js`; tests/test_work_say.py fails when the
  server says something that has no line there. The figure at the foot of a step card keeps its descenders. The film button is not squeezed.
- Media: `Like this poster` copies size, layout and colours of a finished poster and none of its words or pictures (`media_engine/refer.py`;
  on 24 posters it had not seen: layout and size right 24 times, colour 23). A free rehearsal of a clip shows titles and captions at their
  real time and warns when they run too fast. A time range never breaks at its hyphen. The order itself ("make a poster") is not printed.
- Media guide, Chinese on top and English below, with marks on pictures of the real page: `docs/guide/media_shots.py` and `media_guide.py`,
  opened by "How to use" on the Media page.
- Documents in a sans style stay sans where Microsoft YaHei is not installed (they fell back to a serif face on Linux).

- Chinese for the Deck, Doc, App and workbook pages (`static/zh.js`, a table and patterns; `static/shell.js` holds one language rule for every page:
  the stored choice, else English in an English browser, else Chinese). The user's and the model's words are marked `data-raw` and stay. The change box
  under a talk is full width again. tests/test_studio_zh.py: a label with no Chinese fails.
- App tab without a key: a tracker or CRM is built on the table with a status, an owner and a due date (it took the longest table), with
  a board, owner and status filters, open, overdue and due next. Chinese headers now count when it decides what is a status or adds up.
  A task list with empty notes is read as a table, not as a form. Titles no longer read "file.sheet". tests/test_app_floor.py.
- Variation bench (`deck_engine/variation/`, docs/VARIATION_ENGINE.md), off unless DECK_VARIATION_ENGINE=1 and used by no page: 16 page
  shapes and 8 themes without a browser, with a fail-closed figure guard. Decks keep coming from packs, templates and `style.VARIETY`.
- Logbook (`python -m app_studio logbook`, docs/LOGBOOK.md): add records to the user's own workbook (daily log, weekly report tabs,
  trackers) in its own look and prove it with gates; notes to records with repair rounds or by rules. Same format makes a new
  workbook and drops the old content; logbook keeps the workbook and its rows.
- App tab: a checked tracker template, the probe corpus (`tests/probes/`, 18 planted errors and false alarms), rule `dayhours` (hours from
  date-only columns), leavers read as a flow, and a browser walk that waits for the records list before it reports a missing button.
- App templates that count back from today have their example dates moved to today when the CLI loads them, so they do not rot.

**Word and PDF documents hardened**

- Table shape is a schema error, not a crash (#52): string columns, list rows, a wrong total or a body that is not a list of blocks come
  back from `check` and `POST /check` as repair lines (422). Data binding refuses string columns the same way.
- A heading that types its own number where the pack numbers it too fails governance (`double_number`, #103), with a repair line; a
  figure at the start (3.5 million users) is not a number of the outline.
- Running header and memo kicker: an empty org, date or year takes its separator with it, in the PDF and in Word (#51).
- No empty pages (#79): a page break that can only make an empty page is dropped in the PDF and in Word (`page_break` warns); a page with
  nothing in its text area fails (`blank_page`).
- Nothing wider than the text block (#49): Chrome shrank every PDF page to fit a wide table. Long tokens (URLs, IDs) wrap in text and in
  table cells; a table that is still wider than the page fails (`overflow`), naming its block.
- Document tables break the same way in the PDF and in Word (#73). Changed output: a table over 12 rows now starts where it falls and
  flows with its header repeated (the PDF used to push it whole to the next page); a shorter one stays whole in Word too; no row splits.
- A figure taller than a page fits one page with its caption, at the same scale in the PDF and in Word (#91, `figure_height` warns).
- Charts in Word files are native charts with their workbook (`docx_charts.py`, #36): Edit Data works. Changed output: they were pictures.
  Scatter, bubble and charts with drawn notes stay pictures and the report says so.
- NaN in data is a missing cell and an infinite cell is a data error that names it (#123); a spec carrying either is a spec error (422),
  never a crash or a printed nan.
- Composed pages show a value below 0.000001 as itself, never as 0 (DE-JUDGE-2).
- Every report carries `page_text`: what each slide or page shows, read from the finished page, with the numbers the engine wrote itself
  (page numbers, ordinals, heading and caption numbers, axis ticks) kept apart, so a caller's number guard judges only real figures.
  `tests/test_compose_contract.py` holds every figure on a composed page to the evidence (DE-JUDGE-3 to 6).

- HTTP API, sizes (`schema.sizes`): 60 rows per deck table, 500 per doc table, 400 points per chart series, 200 items per list,
  20,000 characters per text; past them a 422 before Chrome starts (#86). The studio and the CLI are not capped.
- HTTP API, time: a render may hold its slot for DECK_ENGINE_RENDER_TIMEOUT seconds (default 300, 0 off), then a 503
  `{"error": "timeout"}` (#115). 80 dense slides in every format took 141 s on a busy two-core machine.
- `/preview` binds a spec's `data` only with `bind_data: true`, like the other routes (law 8, #120). The editor at `/studio` asks
  once per data section before it sends that.
- Long tables cost linear time in PPTX (#94) and Word (#105). `meta.lang` of a document is escaped in the HTML (#68).
- DMS reader: rows answered for another Space than the one asked for, or with no scope, are refused with a 502 (law 1); a table
  whose row count changes while it is paged, or does not match its rows, is refused with a 502 (law 8).
- Tests: `examples/dms-warehouse-ops.json` renders end to end against a fake DMS, every title figure recomputed from the rows.
  Goldens can be approved per platform (`tests/golden/linux/<deck>`, read first on Linux; three are approved), and
  DECK_ENGINE_GOLDEN_OUT keeps the renders for a person to look at.
- The last note under the removed marks folder is gone, and `.gitignore` no longer lets it back in. The history gate still
  exempts that one path, because main's history holds it.
- `DECK_STUDIO_PROVIDER=none` lays out with rules even when a key is there; `=mock` replays recorded answers for tests, says so on the
  model button and in the deck's notes, and is refused in the desktop exe. Neither is ever picked without that line. A whole studio
  session (read, write, repair, panel) runs on recorded answers in tests/test_studio_flow_mock.py.
- README: the four classes, install and run in five lines; its pictures are one size in `assets/screenshots/`.
- Film, a part of the Media tab (`vid_engine/`, docs/VID-ENGINE.md, page `/video/`): one line is one shot, then a storyboard, a timeline
  and an MP4 with captions, music and a plaza voice. Only the person's own words are used. Without ffmpeg it stops at the moving preview.
- Media tab at `/media/` (docs/MEDIA-ENGINE.md), package `media_engine/`: posters, pictures, clips and voice lines. A picture model
  draws the scene and never a word; type, QR code and logo are set by the browser and read back from the finished PNG. PNG, JPG,
  PDF and an editable PowerPoint file. Free routes first, a paid key only with the person's OK and limit, an uncertain order is
  never sent twice. The same jobs are tools for Claw (`/api/media/tools`, skill `media-studio`, plugin 0.3.0).
- One shell for every tab (`studio/static/shell.js`): navigation with Alt+1 to Alt+7, an activity panel for jobs on any tab, Chinese or
  English, theme switch on the pages that had none, and a tab bar in narrow windows, which had no navigation before. The Start
  button of the Deck composer no longer drops to a second line.
- Workbooks proved cell by cell with an offline dashboard at `/doc/workbook/` (docs/WORKBOOK.md): big tables are read into SQLite, what the
  files cannot tell is asked, every formula is compared with its SQL. Five reproducible examples; `python -m doc_studio.workbook demo --zip`
  makes the demo pack.
- One shell for every page (`studio/static/shell.js`): New chat, Projects, Results and templates, Skills with memory and connections, then
  the editors for slides, documents, workbooks, apps, posters and video. No numbers, no number keys. What runs shows on every page. A drawer in
  narrow windows. The editors speak Chinese too (`static/zh.js`).
- Posters and proven workbooks can be asked for on the front page (`studio/work/lanes.py`): the workbook lane's questions stand on the plan
  card, the dashboard is a link on the result, a poster is changed in words and can be made to move for free.
- A model that does not answer no longer loses the message: the plan card is read by rules and says so.
- Pictures of screens and drawings are shown whole (`fit: "whole"`), process arrows keep room for their words in a low band.
- One front page (docs/WORK.md): a line in your own words and any papers become a deck, a document, a workbook or a small app. Projects hold
  papers, chats, results and memory; memory has a shelf for the person and one per project; ten built-in skills and connectors
  (docs/SKILLS-CONNECTORS.md). Same and Claw are no tabs any more, the slide editor moved to `/deck/`.
- Slides are written page by page (`studio/pagewise.py`): a page with little to say shares one, a half empty page gets one more round,
  every figure is proved. Sums are named by the model and worked out by code. Small tables are asked with SQL too.
- Visuals in families (`visuals.py`): click a chart, table or diagram and take another form of the same content. New: swimlane, decision,
  org, fishbone, mindmap, venn, onion, versus, roadmap, lollipop, slope, bullet, waffle, sankey.
- Documents: format "report" for anything that is no weekly report, minutes, course or probation; diagrams in documents.
- Seven examples with invented papers on the front page; new guide and demo script in Chinese and English (`docs/guide/`).

- Media tab at `/media/` (docs/MEDIA-ENGINE.md), package `media_engine/`: posters, pictures, clips and voice lines. A picture model
  draws the scene and never a word; type, QR code and logo are set by the browser and read back from the finished PNG. PNG, JPG,
  PDF and an editable PowerPoint file. Free routes first, a paid key only with the person's OK and limit, an uncertain order is
  never sent twice. The same jobs are tools for Claw (`/api/media/tools`, skill `media-studio`, plugin 0.3.0).
- Same tab at `/same/` (docs/SAME-FORMAT.md): papers of any kind in, a new file in the format of any finished .pptx, .xlsx or .docx.
  Papers are read once into numbered facts and serve every file made from the project. Tables over 60 rows (up to 3 GB) go into
  a SQLite file on this computer and are asked with read-only SQL written by the model (`studio/crunch.py`). Slides keep their
  native charts, tables, photo places and drawings (`studio/deck_like.py`); workbooks keep forms, merges, colours and repeated
  blocks (`studio/sheet_like.py`). Figures without evidence are left out and listed. Each run keeps `record.md` with every
  prompt and answer. User guide in Chinese and English, made by the engine itself: `docs/guide/`.
- Connect box: address and up to three keys in; models are found, tested and given jobs, on every computer (`studio/autoconnect.py`).
  `qwen-aw-35b` is gone from the plaza and replaced by `qwen4-35b-a3b`. The shim uses Sonnet 5.6 and Opus 5.6.
- Doc tab, "Same format": one finished Word file teaches its format, a new record is written into it and proved line by line
  (`doc_studio/like.py`).
- Result cards in the Deck and Doc tabs were cut to 50 px by a ribbon style with the same name. Fixed.

- Use-case needs (`studio/needs.py`, `studio/usecases.json`): before a deck is written the studio works out what kind of document it is
  (DTRB, weekly or monthly report, probation or performance review, solution proposal, site survey, training summary, minutes,
  delivery acceptance), compares what the user gave with what that document needs, and asks one question per gap. A gap
  only the user can fill (site photos, a risk list with owners, a signed form) is never invented; "generate anyway" writes
  a marked placeholder ("待补充: ..." or "TBD: ...") that governance fails until a person fills it. `POST /api/needs`,
  `python -m deck_engine.studio.needs check`, and the battle records the questions per case. tests/test_needs.py.

- Claw tab at `/claw/`: skills, channels and memory from this computer, one ask, and Start only launches `gdeclaw.exe`. A local plugin can open the same studio inside the Claw window. Keys stay out of the page.
- Laptop sync from this HP company laptop: icon and photo tools for the studio, a Claw grader and installer, a model probe that never prints the key, shared slide skills that keep common font names only, and a font switch that re-renders the same slides. Feature tests for that work passed here (102). The full suite on this laptop: 848 passed, 12 failed. The same failures also happen on clean `origin/main` on this laptop (history-hook `sh`, hub pack hash, one golden slide, one preset overflow, and studio model stubs after earlier tests). Live probe: company square `vpn_or_dns` (VPN or DNS), public DeepSeek `no_key`.


### Deck engine branches merged (22 Dec 2026)

- Combo chart with stacked bars (#57): `"chart": "combo", "stacked": true` stacks the bar series under the line, totals on top, native in
  PowerPoint. The evidence rule counts stack totals as shown.
- A line or area chart target (#117) is a dashed series inside the native PowerPoint chart, so it moves when the data is edited there. Bar
  charts keep the line shape. The browser render is unchanged.
- Process chevrons (#112) are native PowerPoint chevron and pentagon shapes in place of one listed picture; same pixels in the browser.
- Process step cards (#95): a step may carry `figure` and `figure_label` ("5 days", "claim to payment"); in a tall panel each step is then a numbered
  card down to the panel bottom, not a thin row over an empty panel. Also on with `cards: true` on the diagram and in every deck
  the studio makes new (`variety: true`); a saved deck without these keeps its page. In a low panel the figure stays, as a line of text.
- Org or role tree (#109): `diagram: tree` with `root {label, sub, accent, children [...]}`, two levels under the root, at most 8 boxes a level, all
  native in PowerPoint. The staffing exemplar page uses it.
- Slide `links [{from, to}]` (#99): a round arrow between two neighbouring panels, a native oval in PowerPoint. Two blocks that are not neighbours
  get a `links` warning, not an arrow. Slides without `links` do not change.
- Centred slide titles (#42): `style.title_align: center`, or a pack default. Every pack still starts left. On a slide whose section tabs leave no
  room the title stays left.
- Table cells never cut their figure (#77, with the browser fit of DE-DM-1): before anything shrinks, a cut column gets the room it lacks from columns
  whose text leaves space; a cell still cut after fitting is an `overflow` fail that names the value. In new decks (`variety: true`) columns are
  also planned to hold their longest word or number, bars give way to their number, and the font steps down, never under 14px.
- Payback chart (#63): `payback` takes the net cash flow per period, draws the flows, the running total and the point where it first reaches zero,
  native in PowerPoint; a case that never pays back says so. Slide 3 of `examples/before-after.json` shows it.
- New charts and diagrams checked with hard content (tests/fixtures/chart-diagram-stress.json) and shown together in `examples/chart-diagram-tour.json`:
  a stacked combo keeps its line in a band above the stacks in every pack, payback numbers move off the lines, a tree with eight columns wraps
  and sizes its boxes to their text, step cards share one type scale. Stacked segment labels take a colour that reads on their fill, in the
  browser and in PowerPoint (there they were all white), and a segment too low for a label has none.

### Chart kinds and the hw-vivid pack (8 Dec 2026)

- New chart kinds: radar, gantt (milestones, today line), tornado, stacked100 and pareto (declared transforms of the given
  values), all rebuilt as native PowerPoint charts; treemap diagram (squarified). tests/test_charts_more.py.
- Pack hw-vivid: hw-report made fuller and more colourful for leaders who want a dense, colourful page. A pack field `look`
  lets one pack reuse another's CSS and chart polish. examples/hw-vivid-showcase.json: 32 pages, every chart kind and diagram,
  fictional data (renders 0 fails, score 97.8).
### Style presets (百花齐放), Set A/B archetypes, Lucide & auto-pick icons, private asset loader and visual QC

- First-class style presets (`deck_engine/presets.py`, `style.preset`, `--preset` on CLI, `preset` on
  `/render`, `/check` and `/preview`): 14 primary presets (`huawei-dense`, `pitch-light`,
  `consulting-light`, `dark-minimal-photo`, `mixed-slate`, `light-executive-insight`,
  `dark-tech-neon` reconciled with `netie-dark`, `consulting-red`, `minimal-light`,
  `editorial-data`, `bento-grid`, `zukai-diagram`, `launch-event`, and `swiss-grid`) plus variants
  (`huawei-dense-blue`, `pitch-cinematic-gold`, `pitch-nature`, `keynote-minimal`, `keynote-light`,
  `bento-dark`, `launch-orange`, `data-journalism`, `editorial-magazine`, `glassmorphism`,
  `zen-image`, and `takahashi` gated behind `live_talk: true`). Presets structurally adapt layouts,
  word density, icon banners and imagery rather than only swapping colours.
- Set A (`huawei-dense`) and Set B (`pitch-light`) archetypes (`deck_engine/archetypes.py`):
  `strategy-house`, `3d-podium-platform-stack`, `four-column-pillars`, `central-hub-radial`,
  `kpi-tile-band-rings`, `path-roadmap-numbered-stations`, `vs-comparison`, `twin-tower`,
  `sky-banner-cover`, `sky-banner-content-panel`, `full-bleed-photo-gold-numbers`,
  `photo-grid-numbered-tiles`, `circular-photo-crops`, `sliced-photo-strips` and `glass-card-agenda`.
- Optional private asset loader (`deck_engine/private_assets.py`): reads confined local assets and
  `refs/` from `DECK_ENGINE_PRIVATE_ASSETS/packs/<preset>/manifest.json` when set, marks the report
  `do_not_publish: true`, falls back cleanly to public CC0 procedural art (`sky-clouds`,
  `forest-canopy`, `horizon`, `stage-beam`, `topology`, `ui-dms`, `ui-agents`) when unset, and guards
  with `.gitignore` and `check_repo_clean()` so no `do_not_publish` asset can enter the repo.
- Story structures (`story.py`, orthogonal to visual preset): `pyramid` (`action-title`),
  `strategic-narrative` (Raskin's 5 steps) and `classic-pitch` (Sequoia / YC arc), supported in
  `story.check`, `/compose`, `/catalog` and `/skills`.
- Icon system (`deck_engine/icons.py`, `deck_engine/assets_icons/lucide/`): optional `icon_set`
  `"house"` (default, 115 own-drawn icons incl. `agent`, `database-search`, `map`, `video`) or
  `"lucide"` (174 vendored Lucide 0.460.0 SVGs under ISC, mapped across every house name and alias),
  plus `icon_style` `"soft"` | `"badge"` (filled accent circle) | `"bare"`.
- Deterministic icon auto-picker (`deck_engine/iconpick.py`): English and Chinese keyword matching
  from item titles, labels and text; deduplicates within a row, never overwrites author icons, falls
  back to numbered markers (`01`, `02`), and logs picks in `report.json` (`auto_icons`). Enabled by
  default on `/compose` output alongside automatic CC0 cover art.
- Image kinds, framing and contrast (`schema.py`, `blocks.py`, `art.py`): `kind` `photo` |
  `screenshot` (`licence: "own"`) | `art` (added CC0 `topology`, `ui-dms`, `ui-agents`) | `ai`
  (requires `licence: "ai"` and `generator`, recorded in `report.json`), product screenshot framing
  (`frame: "browser" | "rounded" | "border"` rebuilt as native shapes in PPTX), `photo_kpi_overlay`
  layout with translucent glass KPI cards, and automatic contrast scrims over bright images.
- Layout presets (`layouts.py`): `hero_image`, `icon_grid`, `kpi_icons`, `process_icons`,
  `chart_callout`, `photo_kpi_overlay` and `bento`, exposed in `/catalog`, `director.md` and `/skills`.
- Visual governance (`browser.py`, `critic.py`): `visual_min` counts DOM visuals per slide (warn by
  default, fail when `visual_qc` is `"strict"`, relaxed only when `live_talk: true` or `visual_exempt`
  carries a reason), `visual_target` enforces preset visual-element floors (`>= 12` on `huawei-dense`,
  `>= 6` on `pitch-light`), `flat_area` measures the rendered PNG empty/flat-cell ratio on a 640x360
  16px grid (`<= 0.25` target on `huawei-dense`, `<= 0.45` on `pitch-light`), and `visual_share` warns
  when too few slides carry an icon or image.
- Fixed Linux slide-6 overflow and shrink on `examples/hw-iron-triangle.json` when short icon bullet
  lists sit in compact panels; added icons to plain examples and added `examples/netie-pitch-visual.json`.

### Studio scale rounds 1 and 2 (claude/hw-dense-r3)

Twenty-seven studio runs on a laptop with fictional data: eleven briefs in round 1, sixteen in
round 2 (eleven decks, five documents), plus two sample apps. Every figure checked was right; the
fixes are layout, scoring and the Office readback. Results and open items: docs/LEARNING-LOG.md.

- Charts: line and scatter axes in a narrow band far above zero start near the band (`zero: true`
  keeps zero). Scatter labels avoid dots and each other. A chart's floor counts its axis titles and
  legend; `squeezed_chart` warns under 110px of plot and fails under 90px.
- PPTX: native line charts keep their end value and highlight values in every pack (they were
  written for hw-report only, so a consult or huawei-red line reached PowerPoint with no numbers).
- Chinese display headings (cover, section, agenda, statement, closing) break between words, never
  inside one: Intl.Segmenter marks the breaks, particles never start a line, a lone character that
  opens a clause stays with the next word, and the PPTX gets Chrome's lines as explicit breaks.
- Figure guard: a figure from a column counted in a scale (a `_k_usd` or ten-thousand column)
  written bare in prose is a `unit` fail sent back for repair. The scale is read from the column name.
- Content score: a pitch slide is full with one number and its facts, a minimal slide with two
  pieces of information, and `cards` count their figures, mini charts, bodies and points (a card
  page scored as empty before).
- Repair notes: a slide 40px or more over gets a plan that names the block to drop or move and the
  table to cut, so the model stops trimming words.
- Docs: when most chapters end on a page under half full, report-blue chapters follow on; the last
  chapter counts; `thin_page` warns. A Latin-first font stack with its East Asian face in use is not
  a font fallback. A memo with no org or date prints no lone dot.
- Studio: only a probation defence starts with the pack photo; other decks start with drawn art.
- App runtime: a horizontal bar below zero keeps its value clear of the category name.
- Plaza keys: `ASCEND_API_MAX`, `ASCEND_API_DEF` and `ASCEND_API_FREE` are read from `~/.deck-studio/.env`. With no `ASCEND_API_TIER`, MAX is used when it is set. `ASCEND_API_TIER=FREE` or `DEF` sends only that key. `examples/showcase-gallery-zh.json` is a dense fictional gallery of the chart types.

### Template hub, intake and gates lanes (docs/LANES.md)

- Template hub: `contribute` labels every slide on the laptop (studio/classify.py: archetype,
  quality, Huawei-like style, density) and exports a structure skill; `hub serve` stores only
  checked skills (tokens as sha256, fingerprint dedupe, owner-only withdraw, ed25519-signed
  manifest, UNSIGNED shown when cryptography is missing); `hub pull` verifies signature and sha256,
  re-checks and installs STORE/skills/hub-<id>/; the deck call ranks high-quality, matching-style
  patterns first. check_skill: key allow list, enum values only, SKILL.md must equal the one its
  JSON generates (closes a path where SKILL.md text could leave the laptop). docs/HUB.md.
- Intake (`intake/`): any file files itself: text with page markers, OCR tiers (native, RapidOCR,
  intranet vision model for weak pages only, OCR numbers flagged), masking (SG NRIC/FIN and phones,
  staff IDs, China ID, Indonesia NIK, emails on top of privacy.py), rules-first classification with
  the model on a closed list and one Chinese question when unsure, org/task matching from json or
  the work-replication kit's xlsx, confirmations learned, weekly boss lines, team digest, my data
  and forget. Mounted at /api/intake. docs/INTAKE.md.
- Gates (`gates/`): draft ontology of ATI, ATB, DTRB, DR1, DR2, PMO, ISDP, maintenance (50 checks,
  none confirmed); rule pre-check with citations; shadow reviewer, human verdicts, agreement with
  per-check promotion; recurring comments become draft checks; boss summary as WeLink text, deck
  spec and doc spec; overlap glossary and artifact x gate reuse matrix. docs/GATES.md.
- App Studio writes app.json with the studio model when there is no Cursor key (order: Cursor agent,
  studio model, rules floor; the UI names the writer). studio/jsonfix.py parses model JSON from
  fences, prose and think blocks at every studio call site; broken JSON still fails.
- requirements.txt: cryptography (manifest signing). RapidOCR stays optional (docs/INTAKE.md).
- docs/RESEARCH-NEXT-LEVEL.md: market and method research behind these choices.
- Adversarial review (a separate agent): fixed free text, IDs and pictures passing check_skill
  (keys checked by position, list caps, pack must be shipped, font names capped); company text and
  the Ascend key following a moved base URL (provider.destination() is checked, not the name); file
  names reaching the model unmasked; boss rewording that swapped numbers; no Host/Origin check on
  the studio (DNS rebinding, cross-site POST); forget leaving learned cues; refused keys walking the
  model chain. Then: masking normalizes NFKC and catches lower-case or spaced NRIC, +86 and 65-prefixed
  phones, W3 IDs; a model fallback shows on the deck stage line and in the build notes; tokens.json
  stays 0600 after a revoke; the engine no longer imports studio code (grounding.py, law 3).
  Open: font names can carry a project name (allow list?), intake routes trust the uploader field
  (local only until WeLink identity), small numeric side channels in skills.

### Studio: Huawei Ascend Model Plaza as the colleague provider

- `ASCEND_API_KEY` selects the intranet Ascend Model Plaza (`http://models.ascend.huawei.com/v1`,
  vLLM on Ascend): `deepseek-v4.1-flash`, then `qwen-aw-35b` on a retryable failure (timeout, 429,
  5xx, "no available channel"), first model retried once. A fallback is recorded in usage
  (`fallback_from`), never silent; a 401 does not walk the chain. The system proxy is skipped
  (the plaza is reached directly; `DECK_STUDIO_LLM_PROXY=1` turns it back on).
- `model.see()` sends pictures to the vision model (`qwen3.8-27b`) for OCR and screenshots; no vision
  model is a plain error.
- docs/LANES.md: the contract between the template, intake and gates lanes.

### Studio: bring your own key (DeepSeek, Qwen, any OpenAI-compatible endpoint)

- Colleagues without OpenVault can now run Deck and Doc Studio with their own key:
  `DEEPSEEK_API_KEY` (model `deepseek-flash`), `DASHSCOPE_API_KEY` (Qwen, `qwen3.5-35b-a3b`) or
  `DECK_STUDIO_LLM_BASE_URL` + `DECK_STUDIO_LLM_MODEL` for an internal gateway or a local vLLM.
  `DECK_STUDIO_PROVIDER` picks one when several are set; an unknown value fails loud.
- These send a model id (OpenVault and Cursor still never do). The schema rides in the system text
  with `json_object`, since DeepSeek has no `json_schema`; `max_tokens` is capped per provider;
  `<think>` blocks from local Qwen are dropped; DeepSeek's `reasoning_content` goes back within a
  tool turn; a 400 names the setting to change and never echoes the key.
- The UI says which provider and model write, and says "AI" where it said "Claude".
- tests/test_studio_provider.py: 7 new offline tests against a fake server, each shown to fail
  when its behaviour is removed.

### History gate: no branch may reach the removed private files

- On 2026-12-03 private working files, official templates and marks were cut out of this
  repository's history. A clone made before then still holds them, and the history freeze that
  blocked stale pushes is lifted. `tests/history_gate.py` fails when any commit reachable from a
  ref touches one of those paths; a new `history` workflow runs it with the full history on every
  branch and tag push and on pull requests. It names the folder, never the file.
- `tests/pre-push` is the same check as a local hook, self-contained so it also runs in an old
  clone, and stops the push before anything leaves the machine. Install it once per clone:
  `cp tests/pre-push "$(git rev-parse --git-common-dir)/hooks/pre-push"`.
- `tests/test_history_gate.py` proves both can fail: a private file added and later removed is
  still caught, every listed path is caught, a shallow clone fails loud, the allowed README passes.

### Before-after example: a true title and approved goldens

- Slide 2 said first-contact resolution "rose at five sites"; its own data has it rising at four of
  the five (Kuching went from 61% to 60%). The title now says "four of five". Governance checks
  title figures written as digits, not counts written as words, so it passed.
- The deck now has approved Windows goldens (tests/golden/before-after), so its golden test runs
  instead of skipping. CI leaves it out by name like the other consult-pack decks (fonts differ).
- The pre-push hook test found no `sh` on PATH under PowerShell and skipped. It now uses Git for
  Windows' own sh and fails, never skips, when there is none.

### Compose writes no figure the Create judge cannot trace (DE-JUDGE-1, #27)

- A table cut to 12 rows said "(top 12 of 40 rows)" in its title. DMS Create's number judge
  refused both figures, so the model's spec (which copies the baseline title) failed twice and the
  fallback shipped them anyway. The title now says "first rows; full result in the source" with no
  digits; the counts stay in the compose notes.
- KPI tiles copy the evidence figure at its own precision (0.004567 stayed 0.00 before).
- Chart and table display keeps two significant digits for values under 1, so nothing non-zero
  shows as 0.

### Dumbbell chart: before and after per item (#26)

`"chart": "dumbbell"` takes exactly two series (before, after) over the categories. Each item gets
a stem from the first value to the second, a grey dot for the first and a coloured dot for the
second, both values labelled on their outer side and the change beside the stem (a % unit changes
in pt). `highlight` keeps the named item strong and fades the rest; `target` and `notes` work as on
the other charts; `change: false` drops the change labels. The axis starts low enough that the
label under the lowest dot stays clear of the category names.
PowerPoint gets a native line chart: both series draw no line, only circle markers, and high-low
lines are the stems, on the SVG plot box and value range; the change labels are text over it. No
picture. The schema refuses one or three series. `/skills` and director.md list it; example
`examples/before-after.json` (fictional) renders with 0 fails in consult, hw-report and dark-ops.

### No AGPL dependency: PyMuPDF replaced by pypdfium2 (#17)

- `deck_engine/pdfread.py` is the one PDF reader (pypdfium2, Apache-2.0 / BSD-3): page text,
  page PNGs, fonts, text runs with size, font and colour, image and path counts.
- Callers moved over: doc engine (TOC page numbers, `pdf_fonts`, page count, page previews),
  `learn.py` (PDF renders and structure facts, renderer name `pdfium`), studio `refs.py`,
  `learn.py`, `notes.py`. requirements.txt: `pymupdf` out, `pypdfium2==5.15.2` in.
- Same output: the three doc examples give identical reports and HTML (TOC numbers included)
  before and after; page pictures differ by about 1/255 per channel (anti-aliasing), and PDFium
  draws the TOC dot leaders as dots.
- `learn` PDF facts: numbers are counted per text line of the page, drawings are PDF path objects
  (PyMuPDF grouped paths), images are image objects. Counts on other PDFs may move a little.
- `tests/test_pdfread.py` (no browser, in CI): text, runs, fonts, colours, renders, learn facts,
  and a guard that PyMuPDF does not come back. Test PDFs are built with PDFium (`conftest.make_pdf`).
- requirements.txt now lists numpy (BSD-3): `learn.py` imports it, and a clean install could not run
  `python -m deck_engine learn` (CI found it once the learn PDF test ran there).

## 0.10.0 (2026-12-03)

The open branches merged into main in one go (cherry-picked onto 0.9.0, conflicts resolved by hand).

### Studio generation over HTTP (cursor/studio-provider-http)

Studio generation no longer uses an SDK or a provider key named after that vendor.
Deck Studio calls OpenVault over HTTP with a role name (never a model name), or the
Cursor API over HTTP when `DECK_STUDIO_CURSOR` is exactly the digit `1`. Missing
provider is a plain message, not a stack trace. Offline tests hit a fake HTTP server. The evidence tools from 0.9.0
still work: the provider sends them as OpenAI-shaped functions and runs the same batched tool
rounds, with the budget note on the last round (`provider.complete`, tests in
`tests/test_studio_evidence.py`). The `anthropic` package is no longer a requirement.

### Rebuild a real deck and share it as a skill (cursor/studio-learn-rebase)

Deck Studio 0.7.0 rebased onto main after 0.8.1/0.8.2: learn from a real deck with no model, show
it next to its rebuild, share the structure as a skill. Original PR: #6 (left open). CLI command
is `rebuild` because `learn` already measures sample slides into `learned/` on main.

- `studio/learn.py` and `python -m deck_engine rebuild`: reads a PPTX (shapes with group transforms,
  words, sizes, colours, tables, charts, pictures, lines), classifies each slide, rebuilds it with
  the engine in the original's arrangement (stack, split, columns, panels; layers diagrams; native
  tables and charts; the person's own pictures; drawings as a picture of the original), splits a
  slide that does not fit, and scores each slide against the original (layout, structure, words,
  colour). One self-contained report puts original and rebuild side by side.
- Skills: the structure of a rebuilt deck (slide types, boxes, density, palette, fonts) saved,
  downloaded as a zip, and added from a colleague's zip; `check_skill` refuses any word, number or
  picture. Rebuilt references and skills feed the house style. Originals stay out of git (law 2:
  `refs/` is ignored).
- PPTX pictures through LibreOffice on any system when PowerPoint is not there (`refs.py`).
- Studio: "compare" on reference chips, a compare drawer (scores, pairs, notes, save as skill),
  Skills in Settings.
- Engine: an image block may set `fit: "contain"` (shown whole, not cropped); a data: picture in
  the PPTX report is labelled as a picture, not as generated artwork.

### Dense report frames, round 3 (claude/hw-dense-r3)

- `frames.py`: `delta` (before and after circles with a growth arrow and mini columns), `stairs`
  (maturity staircase), `hub` (scenarios round one subject).
- `style.transition` morph or fade: PowerPoint morph with a fade fallback; blocks that share a
  `morph` id pair up across slides.
- Human wording rules in the review: `ai_tell` (phrases that mark generated text), `question_head`
  (a heading written as a question), `repeat` (one figure in three or more blocks), and
  `empty_area` now names where the blank area is. A large frame (panel, card, band) counts as a
  container, not as content, so a blank panel reads as blank.
- Compose: findings with no figures become numbered rows on a closing-style page (only when no
  KPI strip was built from the sections).
- Live studio run fixes: a task register (all text, every column named and filled) stays a
  table; plan owners and dates; bare column labels. docs/LEARNING-LOG.md records the rounds.

### Huawei-red consulting recipes (cursor/huawei-style-templates)

Three fictional studio templates in the huawei-red pack (KPI strip, chart plus callout, action
table) and per-style tests that compose a fixed Chinese spec in huawei-red, consult and
cinematic-blue: titles fit in two lines, SQL result ids are stamped, the PPTX reopens.

### App Studio full-stack apps, harness rounds 1 and 2 (claude/app-engine)

- App Studio builds full-stack apps: the model writes app.json only; a fixed runtime (stdlib Python
  server, SQLite app.db, vanilla JS screens and SVG charts) is copied into every app. Kinds insights,
  crm, tracker, research, handbook and quiz, each with a checked template (moban) in
  `app_studio/kinds/`. Old projects open: dashboard is insights, knowledge is handbook.
- No key: `floor.py` builds a rules-made app from the user's tables (totals, month or period trend,
  breakdowns reconciled to the totals, a board for status columns, records screens).
- Governance from harness round 1 (docs/APP-LEARNING-LOG.md): typed figures must be data cells or
  the request's numbers; bridge ends tie to named KPI cells; rates are weighted, never summed or
  plain-averaged (unless declared `unweighted`); stocks are not added across periods; unknown spec
  fields warn; placeholders in every text field are checked. False alarms fixed: empty source
  columns warn, partitions only on additive columns.
- Runtime screens: month, date and week axes read Jan / 3 Jan / W01 with the year under them;
  labels wrap before they are cut; legends and headers use labels, never raw column names; a line
  axis fits the data (rates no longer flat on 0 to 100%); tick labels carry the digits their step
  needs; end values sit right of the line; KPI deltas in pp for rates, neutral when they round to
  zero, `target_label`; same decimals down a table column; total rows bold; a lone half-width
  widget fills its row; the name prompt shows only when the app uses `me`; the latest period's
  label is always drawn; months in text and tables read Oct 2026; IDs print without thousands
  separators; month columns get a month picker in forms.
- Prompt pack: round-1 rules (months as they are, week order, rate weighting, stocks, prior period
  with SUM, cost variance sign, snapshot tables, number filters for thresholds, labels, gaps) and
  per-column notes generated from the user's data.
- `python -m app_studio refs` finds the open-source references in the main checkout's refs/oss
  also when run from a worktree. `--data` folders skip JSON files that are not rows (a spec or
  config next to the data). A browser walk that times out on a busy machine retries once with
  three times the time, then reports a fail instead of crashing the build.
- Harness round 2 (six fictional datasets incl. IT tickets and a Chinese store report; 13 of 13 probes
  behave): columns classed once (rate, per-unit rate, stock, target, average, duration); a stock
  averaged across categories fails even when `unweighted`; AVG of an inline ratio fails; averages of
  averages warn; `unweighted` takes output names; number filters run at their default in checks;
  joins on several keys are not fan-outs; heatmap y2 must be a category; data values outside a
  column's options fail; a currency nothing names warns; columns and tables people fill in are info
  (no points). Server: `stamp` fills a done date when a status is reached and clears it on reopen,
  `after` orders two dates, text keys like IT-4129 number themselves, a busy port is refused on
  Windows and the next one used. Screens: tables wrap headers and long text, board lanes labelled
  with done lanes capped and overdue cards marked, 3 significant digits in compact labels, rate
  axes span 5 points, waterfall baselines, CJK label widths, Chinese months and words, grouped and
  sorted hbars, scatter x_format, KPI `delta: of` and `good: none`. Prompt pack: rows spread over
  the file, every value of short columns, and the round-2 rules (docs/APP-LEARNING-LOG.md).

### Specs fetch and bind their own data (claude/dms-data-binding, PR #2)

The binding code was on main without these notes, the stricter refusals (derive operands, empty
bound values, `total` from another dataset) and tests/test_sources.py; they come in now.
The engine fetches its own data. A spec names datasets; charts, tables, KPIs and text bind to them.

- `sources.py`: adapters `rows` (inline), `file` (CSV/JSON beside the spec, CLI only) and `dms`
  (Netie DMS warehouse tables under a Space, paged, read-only, no key). The DMS URL is the engine's
  setting (`DECK_ENGINE_DMS_URL`, `--dms`), never a spec field.
- Transform per dataset: derive (add, sub, mul, div, pct), filter (value, list, lt/lte/gt/gte/ne),
  group_by, agg (sum, avg, min, max, count, first, last), derive_after, select, sort, top.
- Binding: chart (`x`, `y`, `names`; scatter/bubble `label`, `x`, `y`, `size`), table (columns
  optional, `total: {data, label}`), kpis (`field` per item, `spark: {data, field}`), and
  `{{name.field}}`, `{{name[i].field}}`, `{{name.#}}`, `{{name.field:,.1f}}` in any string.
- Refusals instead of blanks: unknown dataset, column or row, an empty bound value, a derive operand
  that is not a column, a table over 10,000 rows, a partial read. A leftover `{{...}}` fails
  governance (placeholder rule).
- API: `bind_data` on /render, /check, /best-of, /compose (a data-bound spec without it is a 422);
  `GET /sources?space_id=`; `/catalog` lists the adapters; the report has `data` (origin, table,
  scope, rows read of total, rows bound, transform, fetched_at).
- CLI: `--dms URL` on render, check, variants and serve; `dms` lists tables and columns per Space.
- New example `dms-warehouse-ops` (dark-ops, EN): six slides bound live to the DMS demo warehouse
  (fictional data), 0 fails.

## 0.9.0 (2026-12-02)

Deck Studio 0.7.0. Every claim a deck takes from the uploaded files now points at the passage it
came from, and Claude fetches that evidence in batches instead of getting one truncated dump.

- Evidence ledger (`studio/evidence.py`): each uploaded file is cut into passages of about 700
  characters that never cross a page, slide or heading. A passage keeps its file, page and
  heading and gets an id (E1, E2, ...). Search is BM25 over English words and Chinese
  two-character pieces, with a bonus for the exact phrase; no model, no key, no network.
- Batch fetching: when the files fit (60,000 characters) Claude sees every passage with its id.
  When they do not, it sees a catalogue and four tools: `search_files` (several queries in one
  call), `read_passages` (several ids in one call), `list_quotes` and `query_table` (filter,
  derive, group_by, agg, sort, top over every row of a dataset, never a sample). Up to six tool
  rounds, with a budget note on the last one; the files block is cached.
  Files are now kept up to 2,000,000 characters each (about 1,000 pages) instead of being cut.
- Citations: a slide lists the passages it rests on in `cite`. The check after render fails a
  quote that is not in the files, the data or the brief (`misquote`), and warns when a quote, a
  figure only the files hold, or a sentence that matches a passage closely has no cite
  (`cite_missing`), or when a cite names no passage (`cite`). The first repair round sends these
  back to the model; what it still misses is linked by the checker itself when the passage is
  unambiguous, and kept only if no new fail appears.
- The deck shows it: the source line names the cited files, speaker notes carry the cited
  passages with file and page, and the report gets `evidence` (grounded share per slide and for
  the deck, the passages, and the research trace). The studio inspector shows the cited
  passages, a grounded badge, and "How Claude got this" (every search, read and query).
- When the files do not fit, the catalogue is a table of contents: each section with its page
  and passage ids (E48 to E54), so Claude can read a section by id instead of guessing search
  words. The prompt never passes its cap (it ran 15 percent over on a 270,000-character file).
  A heading path in a citation keeps its deepest part ("... / Kestrel - Aug").
- Repair rounds get what the earlier calls fetched (each table query's answer and the passages
  read), so Claude fetches only what is new. On the scale test the three calls had made 35 tool
  calls, most of them the same queries again.
- Thin pages go back to the model in any repair round, not only the first; the loop stops when
  a round makes the pages no better and keeps the best clean spec.
- Grounded share: a sentence whose figures all trace to the data, the brief or a cited passage
  counts as grounded (Chinese sentences scored low because two-character pieces that join words
  never appear in a source).
- `list_quotes`: every quotation in the files with its passage id, and the catalogue says how many
  there are. On the scale test a run without it searched "customer said" and similar, missed the
  one customer quote, and wrote that the review "holds no customer quote"; with it, it was the
  first call and the quote was on the slide word for word.
- The evidence panel and the speaker notes show the whole sentences of a long passage that the
  slide rests on (they showed its first lines, often routine notes). A long paragraph cut into
  passages keeps the space after each full stop (sentences were glued: "logged it.The team").
- A repair round reports on the check stage; the write stage no longer goes back to running.
- Usage counts tokens written to the prompt cache; the first call no longer shows 4 tokens in.
- Closing page: its figures never wrap, and three money figures ran into each other (RM 138,000,
  147,000 and 9,900 on a 12-slide proposal) with a layout score of 99.5. They now take one size
  that fits the longest in its column, and governance fails any text line wider than its own box.
- CLAUDE.md law 2 matches the stripped tree: no company wordmarks, logos or templates in the repo,
  with no exception for `assets/` any more.

## 0.8.2 (2026-12-02)

Engine plan and CI-wired style tests. The pack JSON folder is the style registry (already in
0.8.1). Compose stamps SQL `result_id` from evidence onto data slides. `POST /check` fails
`ungrounded` when `require_result_id` is set and a data block lost its id. `tests/test_engine_plan.py`
runs in CI: huawei-red, consult and cinematic-blue compose to HTML with no placeholders, every
figure traced, every data block tagged, and a stripped id is a fail. Plan: `docs/ENGINE-PLAN.md`.
DMS Create must tag evidence with `result_id` (dms#690 follow-up).

## 0.8.1 (2026-12-02)

Deck Studio 0.6.1.

Fixes from a side-by-side run against Gemini Notebook on three fictional sample sets
(`examples/inputs/`: an English business proposal, a Chinese probation defence, a Chinese
monthly operations review).

- Strip: official Huawei templates, logos, probation working files, bundled HTML loaders and the
  non-CC0 cover photo are out of the tree (law 2). `huawei-review` uses the CC0 parachute photo.
  Branch merged onto `main` (image CI from #7).

- Reader: a sheet or CSV with title lines above its table now finds the real header row (the
  first row of short text cells filling most of the width); the title becomes the table's
  caption. Total, subtotal and 合计 rows are dropped (the sum stays derivable from the rows). The
  proposal's benefits and cost sheets used to come out as a one-column table plus a junk
  `_fields` table.
- Chart labels: month categories draw short (Jun ... Nov; 26年11月 across years; 4 Jan / 1月4日);
  the data keeps its own names, so highlights and notes still match. A line chart thins its
  axis labels to what fits and always shows the last one. The native PPTX chart gets the same
  labels.
- Empty panels are measured: ink coverage counts a chart box, not the whole diagram panel, and
  a tall panel with text inside is a container, not ink. A timeline that fills under half its
  panel is a `sparse` warn.
- Layout: a process row, layers stack or timeline given far more height than it draws is sized
  to it with some air and centred in its slot. After the merge, a table or timeline keeps its
  rows when a page is squeezed; process diagrams no longer starve them.
- Studio: the first repair round also sends thin and half-empty pages back to the model (fails
  always went back; warns never did). If the fuller spec comes back worse, the clean one is kept.
- Chart floor: a chart's takeaway line counts on top of its plot, so a page that is squeezed no
  longer takes the takeaway out of the plot. A table next to it gives up to 15 percent of its
  height by shrinking its type.
- Funnel and pyramid: the shape takes the width its side notes leave (42 to 70 percent of the
  box) instead of a fixed share, so long notes do not wrap to four lines.
- Bullets: two to four short points in a wide box sit side by side (`.bl-row`) instead of a tall
  column with empty space to the right.
- Tables count as ink in the emptiness measure; a `.panel` is a container only when it is taller
  than 200px and holds text, a chart or an image.
- Chinese month labels: 2026年6月 and 2026年1月4日 shorten like 2026-06 does (6月, 1月4日; 25年12月
  across years). Table columns with no set width get at least the width of their longest short
  value, so a month or a number no longer wraps onto two lines.
- Reader: a column with no canonical name keeps its own header as its key (ASCII-safe) instead of
  `c4`.
- Example `hw-business-review.json`, slide 7: the funnel now has a stage conversion table beside
  it (the funnel alone left half the page empty). Goldens re-approved after looking at the
  slides: 07 changed on purpose; 04, 05, 06 and 09 moved by the layout fixes.

## 0.8.0 (2026-12-02)

Deck Studio 0.6.0: reads the files like a reviewer, and a deck with nothing in it can no longer score well.

- Content score (`studio/content.py`): a three-slide deck with no information scored 92.5 because
  governance only measured layout. Each slide's figures (KPI values, chart points, numeric cells)
  and facts (table rows, full points) are now counted. A content slide with none fails, a title
  that is a file name fails, a deck under 60 percent of its format's length fails, a deck with no
  figure although tables were uploaded fails, and a defence or proposal missing three of its
  sections fails. The score is 35 percent layout and 65 percent content; a content fail caps it at
  49. Untraced figures and printed identifiers now lower the score too (they only added fails).
- No-model reader (`studio/ontology.py`): finds the real header row inside report sheets, maps
  Chinese and English column names to canonical keys, drops total rows, and gives each table a
  role (work log, plan stats, training schedule, review comments, actions, findings, insights).
  It reads the person, team, mentors and period, classes each file (courseware is never mined for
  claims), and takes wins, gaps and plans from the person's own files. Its summary goes first in
  the model's prompt.
- Probation defence with no model (`studio/defence.py`): the CN-EN probation template filled from
  the files, 13 slides on the real test material (overview, work by stage, plan execution, a page
  per month, training, OJT, insights, recognition with award photos, strengths and weaknesses,
  open plans, three asks). Every figure is bound to rows; 0 untraced. With a key it is the
  model's reference draft.
- huawei-review pack: dark-red bold titles (#990000), Microsoft YaHei and Arial, the Huawei chart
  order (red, dark grey, light grey, dark red, amber), square cards, no tabs, and the owner's
  snow-mountain paraglider cover. Used by the Probation defence and Business proposal formats.
  Packs may now set `colors.title_ink`, `title_weight` and `type.cover`.
- Language choice on the start page: Auto, Chinese or English.
- Select-all uploads: a project holds 96 tables and 100 files (was 16 and 40); a spec still binds
  only the tables it uses.
- Fixes: 4402.75 was read as the date "year 4402, month 75" and turned a number column into text
  (merged month-column rule); brand logos were never found on Windows (zip paths built with
  backslashes); "example" in a file name classed it as an exam; the open-plans count and its table
  could take different rows. hw-business-review goldens re-approved after looking at slide 4 (row
  heights from the merged layout code).
- CLAUDE.md law 2 and LICENCES.md record the owner's decision: material they supplied under
  `assets/` is licensed for this app; tests and examples stay fictional.

## 0.7.0 (2026-12-01)

Doc Engine and App Engine: two more tabs in the studio, same flow as decks.

- Tabs: Deck | Doc | App at the top of the studio's side bar. `doc_studio/` and `app_studio/` are
  top-level packages, each with its own FastAPI router (mounted by `deck_engine/studio/app.py`),
  page, `assets/` and `examples/`. They reuse the studio's model calls, file reading, data
  parsing, privacy masking, figure guard, panel shape, store and job pool by import; the only
  change inside `deck_engine/studio/` is the tab bar and the two `include_router` lines.
- Doc Studio 0.1.0: one composer takes every file, Claude reads them once and asks a few
  questions, the document is written as a doc spec and rendered by the engine's document path to
  Word and PDF; changes in words; a review panel per format. Formats: learning summary report
  (学习总结报告), weekly report (周报), meeting minutes (会议纪要), probation self-review; Chinese or
  English. Every figure traces to a table or a file and no identifier is printed (repair rounds as
  for decks). Without a key the files are sorted into the format's sections by rules, in their own
  words (minutes get a details table and an actions table with owner and due date).
- App Studio 0.1.0: the same flow ending in a small static web app (dashboard, tracker, handbook,
  quiz), previewed live in a sandboxed frame and downloaded as a zip. The model is a Cursor cloud
  agent through the documented Cloud Agents API v1 (`CURSOR_API_KEY`; agents, runs, follow-ups,
  artifacts). The studio writes the app's data (data.js) from the files itself, with identifiers
  removed; every build is checked (no network, no external URL, no identifier, no typed figure,
  index.html loads data.js) and run in headless Chrome with the network blocked; fails go back to
  the agent. Without a key the template app shows the same data: figures and a chart, a
  searchable table with filters, sections, flashcards.
- New variables: APP_STUDIO_CURSOR_MODEL, APP_STUDIO_TIMEOUT, APP_STUDIO_POLL,
  APP_STUDIO_CURSOR_BASE.
- Tests: test_doc_studio and test_app_studio (fictional data, no network, no key; the Cursor API
  through a mocked transport). Goldens unchanged.

## 0.6.0 (2026-12-01)

Deck Studio 0.3.0: drop in every file you have, sit the panel before the real one.

- All files at once: the composer takes tables (CSV, TSV, Excel, JSON) and documents and pictures
  (Word, PDF, PowerPoint, HTML, text, Markdown, PNG, JPG, WEBP) in one pick (`studio/notes.py`).
  Text is read locally (Word headings and tables, PDF text, slide text and notes, web pages);
  pictures and PDF pages with no text layer are kept as images, and Claude reads them (OCR,
  whiteboards, screenshots, certificates) in the understand call, connecting the same project,
  person or week across files. A PPTX, PDF or picture can be content or a look to copy; one click
  swaps it. Figures written in a file may be quoted exactly and the slide names the file.
- Personal IDs in free text: labelled staff and employee numbers and 8-digit numbers with a
  leading zero are masked for the model and fail a slide that prints them.
- Cover photos: the huawei-red pack carries a CC0 cover photo (parachute in the sky) used when a
  deck sets `meta.cover_photo`; a light photo gets the new `wash` cover (white fade, dark type,
  accent bar, credit). The studio also finds free photos for the deck online (Wikimedia Commons
  CC0 or public domain; Pexels with PEXELS_API_KEY), shows them as a picker under the
  understanding, downloads the chosen one into the project and adds it at render time only.
  Goldens are unchanged: without the flag the pack draws its art as before.
- Review panel (`studio/panel.py`): a hard read of the finished deck as the audience would give it.
  The new Probation defence format is grilled by a line manager, a mentor and HR on results,
  effectiveness and time spent, evidence, growth, honesty, the plan and the story: a score out of
  100, a verdict, the questions they would ask with answers drawn from the user's files, and fixes
  that can be applied in one click. A third model role, review (default Opus 5.5, Deep). Without a
  key a rules review scores the same criteria; it never passes a defence that is shorter than the
  format or skips the gaps or the dated plan.
- House style that improves with use (`studio/library.py`): each reference reading and each change
  the user asks for is kept in the store; the next deck call gets the patterns that recur and the
  changes the user keeps asking for. It can be turned off and forgotten in the model panel. No
  model is trained; nothing leaves the laptop.
- Finding the key: when the environment lacks ANTHROPIC_API_KEY (or PEXELS_API_KEY), the studio
  reads `%USERPROFILE%\.deck-studio\.env` (or DECK_STUDIO_ENV), the checkout's gitignored `.env`,
  and on Windows the saved user and system environment variables, which an app started before
  they were saved does not see. The model panel says where the key came from, never its value.
  `DECK_STUDIO_ENV=off` turns the lookup off; the tests set it, so they never read a real key.
- No-key decks are fuller: a table keyed by a numbered period (week 1, 2, 3) is charted over time,
  related columns (plans_set and plans_done, hours_*) on one chart, with a headline and a sentence
  per chart from the first and last period (every figure a cell). A text file's heading line
  becomes its slide title. A `.txt` is read as a table only when its lines split into the same
  columns; prose with a stray comma is a document. Titles cut from the brief drop a bracket the
  cut left open.
- Engine: an exhibits page with only tables lays them out as exhibits (no division by zero).
  `/compose` makes the findings page only when there are two findings or a KPI headline (one
  finding on a page of its own was filler).

## 0.5.0 (2026-12-01)

Deck Studio 0.2.0: ask in words, answer a few questions, get the deck.

- One composer on the home page: the request in your own words, data files, reference slides,
  an optional format and look. Claude reads it all once (structured output) and comes back with
  a summary, the data it will use, data worth adding and two to five questions with options. The
  answers go back in one go and the deck is built. Changes are asked for in words afterwards.
  Brief, storyline and style pages are gone from the main flow.
- Formats (`studio/formats.py`): management review, pitch, business proposal, analytical report,
  minimal, progress review. Each has its own structure, density, length and guide for the model,
  and three example slides (fictional data) rendered as previews; any format works in any pack.
- Form-like sheets (payslips, invoices, report pages) are kept as cell grids and read into tidy
  tables by label, cell by cell, with every value's A1 address (`studio/extract.py`). With a model,
  Claude chooses the labels, never the values; without one, every labelled number is read and
  sheets that share their labels become one table, a row per sheet.
- Personal data (`studio/privacy.py`): identity, tax, EPF, SOCSO, employee and account numbers,
  phones, emails and names are found, masked for the model and the browser, and a slide that
  prints an identifier fails governance (rule `sensitive`).
- Reference slides (copy mode, `studio/refs.py`): PPTX structure and, on Windows, slide pictures
  through PowerPoint; PDF pages; images. Claude returns slide types, density and palette to mirror;
  logos and company names are never copied.
- Models per role, chosen in the app: understand (default Opus 5.5, Light) and write (default
  Sonnet 5.5, Deep), effort Light, Balanced, Deep or Max. Stored in the store's settings.json;
  the key still comes only from ANTHROPIC_API_KEY.
- New UI: Fraunces for reading text, Inter for controls, warm paper and one accent, light and dark,
  animated question cards, a sticky build bar, a model picker. Density `packed` is selectable.
- No-model path: month-named sheets chart over time in order, and the chart picks a column that
  changes.

## 0.5.1 (2026-12-01)

Merged from claude/dreamy-hamilton-u4vrf2 (built on the 0.4.0 studio UI; its backend is in, its UI
changes were made for the older flow and are not carried into the 0.3.0 composer UI).

Deck Studio: a correct, dense deck faster. Research and ranking in docs/RESEARCH-STUDIO.md.

- Department starter templates (`studio/templates/`): finance month-end close, sales pipeline
  review, weekly ops review, headcount and attrition, product roadmap review. Brief, answer,
  storyline, fictional CSVs and a recipe spec bound to the data; one click builds the deck with no
  model. Each renders with 0 fails and no untraced figure.
- No-model reading (`studio/insight.py`): chart from field roles (time order kept, rankings sorted,
  groups summed, rates averaged, actual against plan with the variance), a headline, a message and
  KPI tiles the figure guard traces. No-key decks no longer title slides with file names.
- Edit in place: a slide's words edited and saved as a new version with no model, through binding,
  the guard and governance. Issues in plain words with fix buttons; "Next problem"; Quick deck and
  Quick layout; progress bar with a time estimate and skeleton slides; template gallery with real
  renders; keyboard flow; accessible labels; phone layout.
- compose.py: sections take an optional KPI strip (`kpis`); charts take `highlight` and `takeaway`;
  the summary page shows each section's headline tile.
- Fixes: a number such as 1511.5 no longer reads as a date (yyyy.m) and turns its column into
  text; a bound total row in a `delta`, `bar` or `heat` table column no longer crashes the renderer.
- Example slides render pixel-identical before and after (25 slides compared on the Linux box).

## 0.4.0 (2026-11-30)

Deck Studio, a local app on the engine, and denser Huawei-style pages.

- Deck Studio (`deck_engine/studio/`, docs/STUDIO.md, `studio.cmd`): data (CSV, TSV, Excel,
  JSON, pasted cells) -> brief -> storyline Claude proposes and you edit -> style chosen from
  real renders of every pack -> deck with score, issues per slide, versions, PPTX, PDF, PNG.
  Shuffle and style switches re-render with no model call; "Change" and "Fix problems" send one
  instruction or the checker's findings to Claude. 127.0.0.1 only.
- Claude is called with the Anthropic SDK (claude-opus-5-5, effort high, streamed, cached system
  prompt, server-side fallback). The key comes from ANTHROPIC_API_KEY and is never stored, logged
  or returned. Law 3 names the studio as its one exception. Without a key the studio lays the data
  out through compose.py.
- Figure guard (`studio/trace.py`): every number on a slide must be a cell or a plain derivation
  of cells (totals, means, group totals, differences, ratios, shares, at the precision shown).
  An untraced figure is a fail (rule `untraced`) and goes back to the model.
- Uploaded tables bind by name; derived datasets use `{"from": "upload", "upload": name, ...}`
  with the sources.py transform. Typed rows, files, DMS and URLs in a model-written spec are
  refused.
- Packed pages: a key-message bar under the title (`message`, label "Key message" / Chinese
  label), a takeaway line under any chart, table, diagram or text block (`takeaway`), statement
  fact tiles (`facts`) in place of the image, closing action rows with owner and date, tables
  that size rows to the data, a chart-and-short-table pair stacked. New warn `sparse`: a table or
  text block filling under half of a tall card. compose.py puts the first sentence in the message
  bar and closing items are objects.
- New example `examples/dms-warehouse-dense.json` (fictional data): 8 dense Chinese pages, 0 fails.
- Requirements: anthropic 2.14.0, openpyxl 3.1.5.

## 0.4.1 (2026-12-01)

Merged from claude/deck-studio: an editor UI on the engine (`/studio` on the API server) and
company branding. No deck UI existed in any Netie
repo (checked: deck-engine PRs, DMS branches, Pointer `feat/slides-coworker` is an Electron
.pptx writer, not an editor).

- `/studio`: slide rail with check badges and drag reorder, live preview, per-slide checks and
  ghost deck, inspector (layout, title, kicker, subtitle, source, notes, blocks as JSON, other
  fields), add slide from the 5 packed patterns or basics, deck settings (pack, density, seed,
  language, footer label), undo and redo (typing in a field is one step), autosave in the browser,
  Generate from data (`/compose`) or from a model's spec, Best of 4, export PPTX, PDF, ZIP, strict.
- `POST /preview {spec, shots?, width?}`: governs the whole deck, shoots JPEG only for the slides
  asked for. Measured through HTTP on this box: edit loop 0.9 s (6 slides), 1.3 s (40), 1.8 s (80);
  an 80-slide deck shows its first slide in 3.4 s and all 80 in 11.9 s.
- Brand kit (`style.brand`: name, logo, logo_place, accent, accent2, font, font_ea), modelled on what
  Gamma, PowerPoint Designer/Copilot guidance and corporate templates agree on: a saved theme of
  ordered accents, system fonts and a corner logo, applied to every new deck. The brand recolours
  the pack wherever it used its own accent; chart fills keep the exact brand colours, and roles drawn
  as text are darkened to the nearest shade that passes 4.5:1 (a yellow brand colour stays readable).
  PPTX: the logo is a native picture (listed as `logo` in `pptx_fallbacks`), and the brand colours
  and fonts are written into the PowerPoint theme, so PowerPoint's colour picker offers them.
- `POST /brand/extract {pptx}`: reads a company .pptx/.potx back into a brand (theme accents, theme
  fonts, logo candidates from the slide master and layouts, corner pictures first). Size, part and
  zip limits; XML parsed with entities and network off.
- Studio: Brand panel (upload a logo, colours, fonts, import from a template, saved brands), form
  editors for charts (a data grid), KPIs, bullets, tables and callouts, click a block on the slide to
  edit it, Present (full screen, arrow keys), preview keys hashed so a 2 MB logo is not copied per slide.
- Packed pages now fit in 6 of 7 deck packs (was 1). Two root causes: table rows did not leave room
  for their 1 px borders, so a table 2 px too tall shrank to 76% and still failed; house-diagram rows
  split height by weight, not by their words. Editorial (88 px margins, airy by design) still fails
  one packed page and says so.
- PNG export: `compress_level=6` instead of `optimize=True`. Same pixels (17 example slides compared),
  4% larger files, 40-slide PNG render 29.8 s to 24.0 s.
- Fix (governance): a number glued to a Chinese character was invisible to the `evidence` rule
  (Python `\w` matches CJK), so `升至99%` passed with no 99 on the slide. Every Chinese deck had
  skipped that check. Numbers in block titles now count as shown on the slide (a diagram box that
  says 500亿元 proves a title that says 500亿元).

## 0.3.0 (2026-11-30)

Packed pages. Five private leadership-review pages were measured and distilled into exemplars the
model reads; the raw images stay out of the repo (`refs/` is git-ignored, law 2).

- `deck_engine/exemplars.json`: what was measured (bands, ink share, accent share, margins, title
  length), 8 principles and 5 working slide specs with fictional data, one per pattern. It is also
  a deck: `python -m deck_engine render deck_engine/exemplars.json -o out/exemplars`.
- `GET /skills?kind=deck` returns them under `exemplars` and inside `prompt`. The deck prompt grows
  from about 15 KB to 30 KB.
- Layout `panels`: 2 or 3 panels side by side, each an exhibit with its notes under it. Blocks
  carry `col`; `col_weight` sets a panel's width. Notes and tables take the height they need.
- Callout `"at": "top"` is a lead band under the title. The default stays the bottom takeaway.
- Rule `thin` (warn, dense decks only): a page with fewer than 3 zones or under 180 units
  (text characters + 8 per number). The report carries the count in `metrics.density`.
  hw-business-review now gets 3 `thin` warns (score 97.6); it is thinner than the reference pages.
- Density `packed`: same text size as dense, gaps 0.6x, coverage target 60%, `thin` floor 5 zones
  and 320 units. In `panels`, tables, process and layers diagrams take the height they need, a
  `kpis` block without `col` is a strip across the top, and panels pages are exempt from `rhythm`.
- The exemplar pages were rebuilt at `packed` after measuring the first version: 3 of 5 pages had
  13% to 14% ink against 19% to 28% on the reference pages. They now render at 18.5% to 22.2% ink
  with 6 to 9 zones each.
- Fix: `==highlight==` inside an accent or ink callout was accent on accent (invisible). It is now
  underlined in the callout's text colour.

## 0.2.1 (2026-11-30)

Found by reading a deck a model designed through the real DMS Create path (warehouse demo data).

- Heat columns: the largest value is the darkest cell, whatever `higher_is_better` says. A risk
  column marked lower-is-better used to paint the safest supplier darkest.
- Chinese line breaks: a number and its unit stay on one line (`190公斤` no longer splits as
  `190公` / `斤`).
- Donut: the legend sits next to the ring and the pair is centred, so a wide box no longer puts the
  shares a slide-width away from their names. The native PPTX donut has no "Share" title.
- Native PPTX charts write thousands separators (`89,000`, not `89000`).
- `/compose` on a Chinese deck labels columns in Chinese (`capacity_kg` -> `容量（公斤）`, unknown
  words keep the English label), joins sentences without a space, and no longer cuts a note at a
  semicolon (asks still split on it).

## 0.2.0 (2026-11-30)

DMS can drive the engine with a model through OpenVault (BYOK). The engine still holds no keys.

- `GET /skills?kind=deck|doc`: the skill pack a model reads (director guide, field reference,
  catalog, rules, output contract, a worked example) with a 12-hex version.
- `POST /compose {evidence}`: governed evidence (titles, sentences, result rows, asks) laid out
  with no model. Numbers are copied, never made. It is the floor a model spec must beat and the
  fallback when one fails. Column keys become labels (`revenue_wan` -> `Revenue (万)`, or the
  caller's `labels`); with no asks, a last text-only section becomes the closing items.
- `POST /check` adds `repair` (one fix line per failure) and `skill_version`.
- Charts: `scatter` and `bubble` (points with x, y, size; `quadrants` split at the mean or at
  given values, with names), native PowerPoint XY and bubble charts on the same plot box.
- Tables: `heat` column format; text picks ink or white and the tint moves until it reads 4.5:1.
- Fix: `/render` returned 500 for any Chinese title (the filename header was not latin-1); the
  header now has an ASCII `filename` and an RFC 6266 `filename*`.
- Fix: a footer source line says `资料来源：` on a Chinese deck, and no label is added when the
  line already starts with one.
- Fix: a table cell with an inline background no longer gets a shape drawn over it in the PPTX.
- New example `portfolio-matrix` (consult, EN): scatter with quadrants, bubble, heat table.

## 0.1.0 (2026-11-30)

First working engine.

- Decks: 12 content archetypes and 6 full-slide layouts, 14 block types, 8 chart kinds (column,
  stacked, hbar, line, area, combo, waterfall, donut), 7 diagrams (cycle, pyramid, funnel, process,
  matrix, house, layers), 10 procedural CC0 art kinds.
- 7 deck packs (huawei-red, consult, research, cn-dashboard, editorial, dark-ops, cinematic-blue)
  and 3 doc packs (gov-official, report-blue, memo).
- Art direction by seed; `best_of` picks the best composition per slide; `variants` CLI.
- Governance: browser-measured overflow, bounds, fonts, contrast (with data-bg for text on SVG
  shapes), title lines, coverage, empty areas; source, banned words, placeholders, rhythm.
- Storyline checks: title numbers must appear in slide data, answer first, signposts, no repeated
  claims, end on a decision; ghost deck in the report.
- Native PPTX: text boxes, charts (incl. waterfall and combo), tables, sparklines; pictures only
  for art and diagram geometry, each listed.
- Documents: paged HTML to PDF with real page numbers and TOC, DOCX with Word styles, odd/even page
  numbers, GB/T 9704 layout for official documents, readback check of the DOCX.
- HTTP API (render, check, best-of, catalog) with image and network lock-down; CLI.
- Director guide (`deck_engine/director.md`) for the LLM step that writes specs.
- Tests: fast, API, render, goldens.
