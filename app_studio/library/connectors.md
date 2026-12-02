# Data connectors for App Studio

Notes for the studio's connectors. Written from a read of the dlt docs and config code (Apache-2.0)
and the Airbyte protocol, platform and source docs (Elastic License 2.0). Morphic and Perplexica
added two points on secrets and fetching. No code was copied. Commits and paths are in
`oss-research.json`.

Ground rules carried over from the deck engine: the studio holds every key and URL; a spec only
names a connection; a table the studio cannot read in full is refused, never loaded in part.

## 3. Which connectors, and the common shape

### Ranked by what business users ask for

| Rank | Connector | Why users need it | Auth kinds | Build cost |
|---|---|---|---|---|
| 1 | CSV / Excel upload | Every user has exports. No auth. | none | low |
| 2 | Google Sheets | The live "database" of small teams. | service account (Viewer), OAuth read-only scopes | medium |
| 3 | Postgres / MySQL / SQL Server | Where real operational data lives. | user + password, TLS; read-only user | medium |
| 4 | Salesforce / HubSpot | CRM apps want accounts, deals, contacts. | OAuth, private app token or service key | high |
| 5 | Web search | Research apps. | studio's search key | done by the build agent |
| 6 | REST JSON API | Long tail of SaaS tools. | api key (header or query), bearer, basic, OAuth client credentials | high per API |
| 7 | SQLite file | Rare for business users, trivial to build. | none | very low |

Notes behind the ranking:
- File source (Airbyte "File"): formats csv, json, jsonl, excel, parquet and more; required fields
  are a dataset name, a format, a URL and a storage provider; optional reader options. For us an
  upload replaces URL and provider.
- Google Sheets (dlt and Airbyte): one spreadsheet per connection; each sheet or named range is a
  table. dlt's header rules are worth copying as checks: the first row holds headers; headers are
  unique strings; a column without a header is dropped; a header with no data is dropped; empty
  rows are ignored; names are normalised to SQL-safe names, so tell the user the mapping.
- SQL databases (dlt `sql_database`, Airbyte Postgres): pick tables by name (reflecting only those
  is faster than reflecting all), pick columns per table, optional cursor column for incremental.
  Airbyte's setup starts with a dedicated read-only user granted SELECT on the chosen schema.
  Airbyte Cloud refuses unencrypted connections unless tunnelled.
- CRMs: Airbyte syncs HubSpot with OAuth or a private-app token, each stream needing a read scope;
  dlt syncs Salesforce incrementally and merges on `Id`. Both are big surfaces; start with three
  objects (accounts or companies, contacts, deals or opportunities).
- REST JSON: Airbyte retired its generic HTTP connector. Their reason: endless edge cases in shapes,
  auth and rate limits gave a poor experience. dlt instead offers a declarative config (client
  with base URL, auth and paginator; resources with path, params, data selector, primary key,
  incremental). Lesson: ship presets for named APIs, not a blank "any URL" form.
- Web search is not a sync. It belongs to the build agent and lands as `sources` rows (see
  `research.md`).
- The deck engine's DMS warehouse adapter is already a working connector of the SQL kind. Reuse its
  paging, row cap and partial-read refusal.

### The common config shape

Both tools converge on four operations (Airbyte names them; dlt does the same steps in code):

1. spec: the connector publishes a JSON Schema for its settings. Fields that are secret are marked
   (Airbyte: `airbyte_secret: true`). The studio renders the form from it.
2. check: try to connect with the settings and report ok, or a config error the user can fix.
3. discover: list streams (tables, sheets, objects) with columns, types, and any key or cursor the
   source already knows.
4. read: given the chosen streams and the saved state, emit rows and a new state.

A chosen stream (Airbyte's configured stream, dlt's resource hints) carries:
- `stream`: name from discover.
- `columns`: the selected columns. Airbyte: you cannot deselect the primary key or the cursor when
  the sync mode needs them; deselecting also protects PII.
- `sync_mode`: `full_refresh` or `incremental`.
- `cursor_field`: required for incremental unless the source defines one; a path into the record.
- `primary_key`: required when rows are merged or de-duplicated; may be compound.
- write mode: replace (overwrite), append, or merge on the key (Airbyte `append_dedup`, dlt `merge`).
- state: the last cursor value, owned by the connector and treated as a black box by everyone else.

Useful details:
- dlt's incremental range is closed at the start by default, so rows at the boundary are read again
  and de-duplicated on the primary key. Nothing is lost when many rows share the last timestamp.
- dlt raises by default when a row lacks the cursor or the cursor is null. Keep that default.
- A cursor sync never sees deletes. Schedule a periodic full refresh, or show "deletes not tracked".
- Airbyte treats schema drift by kind: a new column or stream can be propagated or held for
  approval; a removed primary key or cursor is a breaking change and pauses the connection.
- dlt schema contracts give the same choice per table, column and type: evolve, freeze,
  discard_row, discard_value.

### Proposed minimal connector config

Two files with two owners.

A. Studio settings (`connections.json`, never in a spec, never shipped with an app):

```json
{
  "connections": [
    {"id": "sales_xlsx", "kind": "file", "path": "uploads/sales-2026.xlsx", "format": "excel"},
    {"id": "ops_pg", "kind": "postgres", "host": "db.internal.example", "port": 5432,
     "database": "ops", "user": "studio_reader", "password": {"secret": "env:STUDIO_OPS_PG_PASSWORD"},
     "tls": "require"},
    {"id": "team_sheet", "kind": "gsheets", "spreadsheet": "1AbC-example-id",
     "auth": {"kind": "service_account", "key": {"secret": "keyring:studio/gsheets-sa"}}},
    {"id": "crm_hubspot", "kind": "hubspot",
     "auth": {"kind": "bearer", "token": {"secret": "env:STUDIO_HUBSPOT_TOKEN"}}}
  ]
}
```

B. The app spec's data block (written by the model, checked by governance):

```json
{
  "data": {
    "deals": {
      "from": "connection",
      "connection": "ops_pg",
      "stream": "public.deals",
      "columns": ["id", "account_id", "stage", "amount", "currency", "close_date", "updated_at"],
      "primary_key": ["id"],
      "sync": {"mode": "incremental", "cursor": "updated_at", "write": "merge"},
      "max_rows": 10000
    },
    "targets": {
      "from": "connection",
      "connection": "team_sheet",
      "stream": "Targets 2026",
      "columns": ["region", "quarter", "target"],
      "primary_key": ["region", "quarter"],
      "sync": {"mode": "full_refresh", "write": "replace"}
    }
  }
}
```

Field rules:
- `kind`: file, sqlite, postgres, mysql, mssql, gsheets, hubspot, salesforce, rest (preset only).
- `connection`: must exist in studio settings. A spec never carries host, URL, user or secret.
- `stream` and `columns`: must exist in the last discover result for that connection.
- `primary_key` and `cursor`: must be in `columns`. Cursor needs a type that orders (date, time,
  integer).
- `sync.mode`: `full_refresh` (default) or `incremental`. `sync.write`: replace (default for
  full_refresh), append, merge (needs `primary_key`).
- `max_rows`: optional, may only lower the studio cap (10,000, as in the deck engine).

What the studio records per sync, in an app.db table `_loads` (dlt keeps `_dlt_loads` with a status
that is 0 only when the load completed; rows whose load id is not complete are ignored):
`load_id, dataset, connection, stream, mode, rows_read, rows_total, rows_written, cursor_from,
cursor_to, started_at, finished_at, status (ok, refused, failed), error`.

### Which three to build first

1. File: CSV and Excel upload, with SQLite file under the same kind. Covers most users on day one,
   needs no secrets, and exercises the whole path (discover columns, types, header checks, load,
   `_loads`).
2. SQL database: Postgres first, then MySQL and SQL Server behind the same config. It is the
   source of real operational data, and the deck engine's paged, capped, refuse-partial reader is
   already the pattern.
3. Google Sheets: read-only service account or OAuth with read-only scopes. It is where small teams
   keep live lists, it is tabular, and the dlt header rules give clear checks.

Later: HubSpot and Salesforce as presets on one REST engine; a generic REST form only for admins.

## 4. Secrets and safe syncs

### How the tools keep secrets out of config

Airbyte
- A spec marks secret fields. A secret field is never returned by the API, never logged, and is
  masked in stored JSON and in the UI.
- Stored config replaces the value with a reference object (a `_secret` coordinate); the real value
  sits in a secret store and is filled in only when a connector runs.
- Enterprise users can point a field at an external manager with a `secret_coordinate::` prefix.
- Coordinates are versioned on each update; old ones are deleted. Secrets created for a one-off
  check or discover expire after two hours.

dlt
- Two files: `config.toml` for plain settings (safe to commit) and `secrets.toml` for secrets
  (git-ignored by default). Vaults and environment variables are further providers.
- A function argument marked as a secret is only taken from a provider that supports secrets. A
  secret found in a plain-config provider raises an error instead of being used.
- Environment names follow the config path: `SOURCES__NOTION__API_KEY`, with section fallback.
  Docker and Kubernetes secret files are read the same way.
- A connection string prints with the password hidden.
- The REST source masks sensitive query parameters (api_key, token, secret, password, client_id and
  similar) as `***` in logs and errors.

Perplexica and Morphic
- Both read provider keys from environment variables. Perplexica declares each setting with an env
  name and a `password` type for masking, but then saves the values into its config file in plain
  text. Avoid that step.

Proposed for the studio:
- A secret is written as a reference: `{"secret": "env:NAME"}` or `{"secret": "keyring:NAME"}`
  (Windows Credential Manager through the OS keyring). Settings files hold references only.
- The studio resolves references at run time and never writes the value back to any file, log,
  report, app.db or app bundle.
- The UI shows a secret as "set" or "missing", never the value, and a new value replaces the old.
- Governance on every spec: fail on any key named like a secret (password, token, api_key, secret,
  private_key), any URL with `user:pass@`, any connection string, any value matching common key
  shapes (long base64 or hex, `sk-`, `pat-`, `AKIA`), and any `connection` id not in settings.
- Error text from drivers is passed through the same masking before it reaches the user or a model.

### How the tools make a sync safe

Read-only
- Database: a dedicated user with SELECT only (Airbyte's first setup step). On top, the studio opens
  a read-only transaction or session (proposal: Postgres `SET TRANSACTION READ ONLY`, MySQL
  `START TRANSACTION READ ONLY`, SQL Server application intent read-only) and only issues SELECT.
- SQLite: open the file read-only (URI mode `ro`), never the user's original in write mode.
- Sheets and CRMs: read-only scopes only (Airbyte asks for spreadsheets and drive read-only; HubSpot
  read scopes per stream).
- Network: Airbyte lists allowed hosts per connector (for example `api.hubapi.com`,
  `*.googleapis.com`). Morphic's fetch refuses private addresses and re-checks each redirect. For a
  REST preset: allowed hosts fixed in the preset, no redirects to other hosts.

Row limits and partial reads
- Count before reading where the source can (SELECT COUNT, API totals). Over the cap: refuse with
  the count, do not truncate. dlt's `add_limit` truncates silently and is meant for samples only.
- Paged APIs: stop on a reported total or a has-more flag. If paging ended because a maximum page
  or offset was reached while more data exists, refuse the dataset.
- Compare rows read with the reported total; on a mismatch, refuse (the deck engine already does
  this for DMS, with a 502). Airbyte uses a per-state record count the same way before committing.
- Load into a staging table and swap it in one transaction, so app.db never holds half a sync.
  Record the attempt in `_loads` either way.
- Every app view of a table can say "as of" the last ok load, and the refresh screen shows
  rows read of total for each dataset.

Schema drift
- On each refresh, re-run discover and compare with the saved columns.
- A new source column: ignore until the user approves (it is not in `columns`).
- A removed selected column, primary key or cursor: refuse the sync and mark the dataset broken
  (Airbyte pauses the connection for the same cases).
- A changed type that no longer casts: refuse, do not coerce into a side column.

Errors
- Airbyte separates config errors (the user can fix: wrong password, missing scope) from system and
  transient errors (retry later). Show the first kind as a plain fix-it line, retry the third kind
  a few times with a timeout, and report the second as a studio fault.
