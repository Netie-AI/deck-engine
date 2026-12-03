# App Studio probe corpus

Planted errors that governance must catch, and right specs it must leave quiet. Each harness round adds its probes
to `probes.json`; `tests/test_app_probes.py` runs every one in CI (no browser, no model).

- `data/<set>/`: fictional CSVs (no real company, customer or person) and `spec.json`, a small app on that data that
  scores 100 with 0 warnings. The test checks that first, so a probe's hit is the probe's and not the base's.
- `probes.json`: a list of `{id, round, about, set, query?, set_fields?, brief?, expect}`.
  - `query`: `{sql, ...extras}` added as query `probe` with a KPI on its column `v` (extras such as `unweighted`).
  - `add_widget`: `{query: {name, sql, grain}, widget}` adds a query and a widget that reads it.
  - `set_fields`: `{"dotted.path": value}` written into the base spec (list indexes are numbers).
  - `expect`: `{"rule": r, "severity": "fail"|"warn"}` must appear; `{"quiet": [rules]}` none of those at fail or warn.
