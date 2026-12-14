"""App Studio: the App Engine tab of the local studio. Files and words in, a small static web app out.

Same flow as Deck Studio (deck_engine/studio/): one composer takes every file, the model reads them once and
asks a few questions, the app is built, changes are asked for in words, and a review panel scores it. The
model here is a Cursor cloud agent (cursor.py, the documented Cloud Agents API v1, key CURSOR_API_KEY), or
without that key the studio model (any key; colleagues use ASCEND_API_KEY; fullstack.writer() says which); the
studio writes the app's data (data.js) from the files itself and checks every build (check.py): no network,
no personal identifiers, no typed figures, no script errors. Without a key the template app shows the same
data. Kinds: dashboard, tracker, handbook, quiz.

Only the studio apps (deck_engine/studio/, doc_studio/, app_studio/) call a model; nothing in the engine
imports this package.
"""
VERSION = "0.1.0"
