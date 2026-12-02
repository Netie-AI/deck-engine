# App Studio style notes

What every app App Studio ships must do, whether Cursor wrote it or the template did. The studio
checks each point after every build (`app_studio/check.py`) and sends failures back to the agent.

## The data contract

- The studio writes `data.js` from the user's files after the app is written:
  `window.APP_DATA = {title, kind, lang, summary, id, sources, tables, docs, qa}`.
- `index.html` loads `data.js` before its own scripts. The app computes every count, total and
  average from `APP_DATA`; a figure typed into a page must trace to a table or a file, or it fails.
- Personal identifiers (ID, staff and account numbers, emails, phones) are removed before `data.js`
  is written; one found in any app file is a fail.

## Safe to open anywhere

- No external URL of any kind: no CDN, web font, API, fetch, XMLHttpRequest, WebSocket, EventSource,
  sendBeacon or import(). The preview runs in a sandboxed frame with `connect-src 'none'`.
- localStorage only inside try/catch: the preview frame has no storage.
- The app is opened in headless Chrome with the network blocked and every tab clicked; a script
  error, a blocked request or an empty first screen is a fail.

## Kinds

- Dashboard: a few figures computed from the rows, a chart, then the tables (search, sort, filter).
- Tracker: the items first, a status filter, add an item (kept in this browser), export CSV.
- Handbook: contents and search over the sections of the user's documents.
- Quiz: flashcards from `Q:` / `A:` (问： / 答：) lines, with a score and shuffle. With no such lines,
  one card per section (its heading on the front, its text on the back).

## Look

- `<html lang>`, a `<title>`, the viewport meta. Readable at 360px wide, light and dark.
- Plain labels in the user's language; the footer names the source files.

## Examples here

`inputs/` holds fictional files to try each kind with no key: `site-visits.csv` (a tracker or a
dashboard), `handbook-notes-en.md` (a handbook, with two Q/A pairs), `quiz-notes-zh.txt` (a quiz).
All example data, not real.
