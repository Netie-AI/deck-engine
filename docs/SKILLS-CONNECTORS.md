# Skills and connectors (backend)

Code: `deck_engine/studio/skillbook.py`, `deck_engine/studio/connectors.py`, `deck_engine/studio/skills_builtin/`.
Tests: `tests/test_skillbook.py`, `tests/test_connectors.py` (no internet).

## Wiring (in app.py, after the same-format router)

    from . import connectors, skillbook
    from .cases import ai
    def skill_ask(system, prompt, need):
        ok, why = ai.ready()
        if not ok:
            raise ValueError(why)
        from . import kb_fill
        return kb_fill.ask(system, prompt, 8000, need)
    app.include_router(skillbook.build(lambda: STORE, skill_ask))
    app.include_router(connectors.build(lambda: STORE))

Errors are HTTP 422 `{"detail": {"error": "..."}}` with Chinese text.

## Skills

A skill is `<slug>/SKILL.md`: frontmatter `name`, `description`, `triggers` (comma list), `output`
(deck|doc|sheet|app|any), optional `pack` and `density` (they shape the look), then a plain body.
Body sections read by code: pages (`story()`), questions (`questions()`), 步骤/steps (`steps()`:
design = canvas place, judge = vision score; default both), 样子/look (`look()`). Headings may be
Chinese or English. Text only, nothing is executed. Built-ins are read-only; saving under the same
slug makes the person's copy, which wins; deleting the copy brings the built-in back. Own skills
live in `STORE/skillbook/`. Delivery extras (LANES.md artifact keys not already covered): acceptance,
boq, delivery-plan, po-pack, risk-register, sow, work-log.

| Call | Body | Returns |
|---|---|---|
| GET /api/skillbook | | {skills: [row]} |
| POST /api/skillbook | {text} | skill |
| GET /api/skillbook/{slug} | | skill |
| PUT /api/skillbook/{slug} | {text} | skill |
| DELETE /api/skillbook/{slug} | | {ok, reset} |
| POST /api/skillbook/{slug}/on | {on} | {ok, on} |
| POST /api/skillbook/import?filename= | raw .md or .zip | {installed: [{slug, name, warnings, on, files}], dropped} |
| POST /api/skillbook/import-url | {url, confirm, sha256?} | preview {preview, url, sha256, skills, dropped} or installed |
| GET /api/skillbook/{slug}.zip | | zip |
| POST /api/skillbook/draft | {say} | {text, warnings} (not saved) |

row = {slug, name, description, triggers, output, mine, builtin, on, body_chars}.
skill = row plus {text, body, warnings, questions: [{q, options}], story: [line], files}.

Python also has `match(store, text, output=None)` -> [{slug, name, output, score, hits}] (skills that
are on, best first, at most 5).

Limits and safety: 40 000 characters; a key or password in the text refuses the save; risky wording
(ignore rules, send data, addresses) warns, and an imported skill with a warning starts switched off.
Imports never overwrite (a taken slug gets -2). Zip: 5 MB, 10 MB unpacked, any path that climbs out
refuses the whole file, links and non-text files are dropped and listed. Links: https only, private
addresses refused on every redirect. A github.com folder or repository link reads its SKILL.md only;
for extra files give a zip link.

## Connectors

| kind | holds | take(what, args) |
|---|---|---|
| folder | path | what = path inside the folder |
| web | url (https, public) | what = empty, or another address on the same host; pages become Markdown |
| http | url, header, secret | args = extra query values; JSON or CSV |
| mcp | url, header, secret | what = tool name, args = tool arguments |

| Call | Body | Returns |
|---|---|---|
| GET /api/connectors | | {connectors: [c]} |
| POST /api/connectors | {kind, name, url?, path?, header?, secret?} | c |
| PATCH /api/connectors/{id} | any of name, url, path, header, secret ("" removes) | c |
| DELETE /api/connectors/{id} | | {ok} |
| POST /api/connectors/{id}/test | | {ok, say, tools: [{name, description, args, reads}]} |
| GET /api/connectors/{id}/search?q= | | {results: [{what, name, about, size?, args?}]} |
| POST /api/connectors/{id}/take | {what, args} | {token, filename, size, head} |

c = {id, kind, name, path or url, header?, has_secret}. `connectors.taken(store, token)` gives
(filename, bytes) for one hour.

Safety:
- The secret goes to `~/.deck-studio/.env` as `DECK_STUDIO_CONNECTOR_<ID>_SECRET`. It is never
  returned. It is dropped when the address moves to another server. A header value without a space
  under `Authorization` is sent as `Bearer <value>`.
- mcp and http may use this computer and the intranet (the person typed the address); link-local is
  refused; a key over plain http to a public address is refused; redirects stay on the same server.
- web refuses private addresses on every hop.
- MCP: only reading tools are called. readOnlyHint true, or a name starting get, list, search, read,
  find or query. A tool that says readOnlyHint false or destructiveHint true never counts as reading.
  A read-only hint is the server's own word, so connect only servers you trust.
- Folder: nothing outside it, no hidden files, no links that leave it, not a whole disk.

## Not done

- MCP over stdio and MCP sign-in (OAuth).
- Behind a system proxy, web addresses are checked with local DNS and then fetched by the proxy, which
  resolves again. A name the computer cannot resolve itself is refused.
