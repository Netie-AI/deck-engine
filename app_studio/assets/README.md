# app_studio/assets

`template/` is the app App Studio makes without a Cursor key, and the data contract every app follows:

- `index.html`: the page; `{{title}}` and `{{lang}}` are filled in by `app_studio/template.py`.
- `app.css`: light and dark (prefers-color-scheme), readable at 360px.
- `app.js`: shows whatever `data.js` holds (`window.APP_DATA`): overview figures and a bar chart
  computed from the rows, a searchable and sortable table (a tracker adds items, kept in this
  browser), searchable sections, flashcards. No network; localStorage only inside try/catch.

`data.js` is never in this folder: the studio writes it for each app from the user's files, with
personal identifiers removed.
