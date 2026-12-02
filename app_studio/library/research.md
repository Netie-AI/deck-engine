# Research apps with citations

Notes for the App Engine "research" kind. Written from a read of Perplexica (now named Vane, MIT),
Morphic (Apache-2.0) and STORM / Co-STORM (MIT). No code was copied. Commits and paths are in
`oss-research.json`.

## 1. How research apps structure an answer

### What the three tools do

Perplexica (Vane)
- Pipeline: classify the question, run a research loop and widgets in parallel, then write.
- The research loop is capped by mode: 2 iterations (speed), 6 (balanced), 25 (quality).
- A source is a chunk: `content` plus `metadata {title, url}`. No date, no quote span.
- Sources from all searches are merged by URL. A repeat URL appends its text to the first copy.
- The writer prompt numbers the sources and asks for `[n]` after every sentence.
- Widget output (weather, stock, calculator) is shown but is marked as not citable.
- The UI maps `[n]` to `sources[n-1]`. A number with no matching source is silently removed.
- Everything is stored in SQLite as message blocks: research sub-steps, a source block, a text block.

Morphic
- Each search or fetch result gets a stable label `S1, S2, ...`. Labels keep counting across the
  whole conversation, so a label never points at two different sources.
- The prompt says: cite the label exactly as given, never invent one. Citations go after the period.
- If two turns claim the same label, the label resolves to nothing. Their comment: a wrong source is
  worse than no source.
- A citation is rendered as the source's domain name, linked to the URL. An invalid URL is dropped.
- The search tool takes `include_domains` / `exclude_domains`, used only when the user asks
  ("official sources only", "not forums").
- Fetch caps page text at 50,000 characters and titles at 100.
- Fetch refuses private and loopback addresses, and checks again on every redirect.
- A to-do plan is used only for questions with several independent topics.
- A clarifying-question tool offers fixed options plus optional free text.
- Evals replay pinned search results and measure rates: `groundedRate` (a card URL must be a search
  result URL, verbatim), `duplicatedRate`, `wellFormedRate`. Thresholds live in a committed file,
  with a minimum sample size before a threshold is enforced.

STORM
- Two stages. Pre-writing: find perspectives (personas), simulate a writer asking an expert who
  searches, collect references, draft an outline. Writing: write each section from the snippets
  retrieved for that section, then polish.
- Each reference is an `Information` record: url, title, description, snippets (the text actually
  read), meta (the question and the query that found it).
- References are kept in `url_to_info`. One URL gets one global citation number for the whole
  article (`url_to_unified_index`). Snippets from repeat hits are merged and de-duplicated.
- Sources on a "generally unreliable / deprecated / blacklisted" domain list are dropped before use.
- Citation numbers larger than the number of results are removed. Trailing half-sentences are cut.
- Every stage writes an artefact a person can open: conversation log, raw search results, outline,
  url_to_info, article, polished article, run config.
- Co-STORM keeps a mind map. Each concept node holds a set of evidence numbers, so a topic in the
  tree points straight at its sources.

### What makes an answer checkable

1. The citation target is a stable id of a stored source row (Morphic labels, STORM unified index),
   not a position in a list that can shift.
2. The source row keeps the text that was read (STORM snippets), not only the URL. Then a checker
   can verify a claim offline, after the page has changed.
3. None of the three stores a verbatim quote per claim. That is the gap to close: if each finding
   carries a short quote, a studio can check that the quote is in the stored excerpt.
4. Dates are thin. Only some search APIs return a published date (Exa does). Most answers rely on
   "today's date" in the prompt. A finding needs its own `as_of` and the source its own dates.
5. None of them models confidence. A model's own "I am confident" is not evidence. Confidence
   should be a rule over the source rows (kind, independence, age), computed by the studio.
6. Perplexica and Morphic drop a bad citation silently. That hides the failure. Our governance must
   fail the spec instead, as the deck engine does with a leftover `{{...}}`.
7. Mark what may not be cited (Perplexica widgets). In our app: KPI numbers computed by queries are
   not sources; they cite the findings they count.

### Proposed tables in app.db

`sources` (one row per canonical URL)

| column | type | rule |
|---|---|---|
| id | text pk | `S1`, `S2`, ... never reused |
| url | text | http or https, as fetched |
| canonical_url | text unique | lower-case host, no fragment, no `utm_*` or other tracking params |
| domain | text | registrable domain, for independence checks |
| title | text | max 200 chars |
| publisher | text | organisation behind the page |
| kind | text | primary, vendor, regulator, registry, news, analyst, review, forum, other |
| published | text null | ISO date: `YYYY`, `YYYY-MM` or `YYYY-MM-DD` |
| published_basis | text | page, meta, url, none |
| accessed_at | text | ISO date-time of the fetch |
| excerpt | text | the text read, capped (4,000 chars); used for the quote check |
| content_hash | text | hash of the excerpt, for duplicate detection |
| fetched_by | text | agent or studio |

`findings` (one row per claim per source; two sources agreeing are two rows)

| column | type | rule |
|---|---|---|
| id | text pk | `F1`, `F2`, ... |
| question_id | text fk | the sub-question it answers |
| entity_id | text fk null | the company, vendor or regulation it is about |
| attribute | text | a criterion id, for example `price_business` |
| claim | text | one sentence in our own words |
| value | text | the value as shown, for example `$12 per user per month` |
| value_num | real null | the number, when there is one |
| unit | text null | `USD/user/month`, `%`, `count` |
| as_of | text | ISO date the fact holds on |
| source_id | text fk not null | a row in `sources` |
| quote | text not null | verbatim from the excerpt, 8 to 60 words |
| quote_where | text null | heading or section on the page |
| confidence | text | high, medium, low (recomputed by the studio) |
| confidence_why | text | the rule that set it |
| status | text | draft, checked, disputed, stale, superseded |
| supersedes | text null | id of the finding this one replaces |
| note | text null | user note |
| found_by | text | agent or user |
| found_at | text | ISO date-time |

Supporting tables: `brief` (one row: question, decision, scope, as_of, max_source_age_days),
`sub_questions` (id, text, ord, status open / answered / no_evidence, note), `entities`
(id, name, kind, website), `criteria` (id, label, weight, must_have, unit). Corroboration is a
query: count distinct `domain` per (entity, attribute, value).

### Checks the studio can run

Fail (the app does not ship):
- A finding with no `source_id`, or a `source_id` that is not in `sources`.
- A finding with an empty quote, or a quote over 60 words or 400 characters.
- A quote that is not in its source's excerpt, after normalising whitespace, case and quote marks.
- A source URL that is not http/https, carries `user:pass@`, or names a private or loopback host.
- Two sources with the same `canonical_url` (merge them).
- `published`, `as_of` or `accessed_at` that do not parse, or a `published` date after `accessed_at`.
- A citation ref in any text widget (`[F12]`, `[S3]`) that does not resolve. Never drop it silently.
- A text widget sentence with a number that is neither a `{{query.col}}` binding nor followed by a
  finding ref.

Warn (ships, shown on the report):
- A quote under 8 words (too thin to check).
- `value_num` set but its digits are not in the quote.
- `as_of` older than `max_source_age_days` (status should become `stale`).
- Two sources with the same `content_hash` under different URLs (mirror or syndication).
- One domain supplies more than half the findings.
- A source no finding cites. A sub-question with no findings and no `no_evidence` note.
- Same entity and attribute, different values, both `checked`, and no `disputed` status or note.
- `confidence = high` that the rule does not support (see below).
- A source on a blocked-domain list kept in studio settings (STORM's idea, our own list).

Confidence rule (computed, not self-reported):
- high: a primary, regulator or registry source within the age limit, or two or more independent
  domains agree on the value.
- medium: one secondary source (news, analyst, review) within the age limit.
- low: older than the limit, forum only, or contradicted by another checked finding.
- A vendor's page about itself counts as primary for its own price and features, but a security
  certification also needs the certifier's registry or a dated report to reach high.

## 2. The research workflow for a business user

### Steps

1. Brief. The user states the question and the decision it feeds. The studio asks two or three
   fixed-option questions when scope is unclear (Morphic's clarifying tool): which entities,
   which region, what time window, what must be compared.
2. Plan. Break the question into 3 to 8 sub-questions. STORM's trick helps: list the people who
   care (buyer, security officer, finance) and draw sub-questions from each view.
3. Gather. At build time the agent searches and fetches, saves each page as a `sources` row with
   its excerpt, and writes `findings` with quotes. Cap the loop (Perplexica caps 2 / 6 / 25).
4. Check. Governance runs the checks above. Failures go back to the agent as repair lines.
5. Review. In the app the user marks findings checked or disputed, adds notes, and can add a source
   by hand (`found_by = user`). These are the editable columns.
6. Compare. An entity by attribute matrix built by a query over findings. Empty cells are gaps.
7. Answer. A short answer-first summary. Every sentence ends with finding refs, every number is a
   binding. Open questions are listed, not hidden.
8. Export. Findings and sources as CSV; the summary and matrix handed to Deck Engine or the doc
   engine as a spec with `data` rows.
9. Refresh. The studio re-runs the gather step. New values supersede old rows (`supersedes`), and
   the app shows what changed since the last run.

### Screens a research app needs

| Screen | Widgets |
|---|---|
| Brief | text (question, decision, scope), kpi (sources, findings, checked, coverage %), table of sub-questions with status |
| Answer | text with bindings and `[F#]` refs, list of open questions, sources widget for the cited rows |
| Compare | table as a matrix (entity by criterion), cell shows value and confidence; detail on click |
| Findings | table with filters (sub-question, entity, confidence, status); detail shows claim, quote, source link, dates; form edits status and note |
| Sources | sources widget: title, domain, kind, published, accessed, findings count, warnings |
| Timeline | timeline of dated findings (launches, rulings, price changes) |
| Search | search over source excerpts and findings |

### Typical business briefs and the tables each produces

Competitor scan
- `entities` (competitors), `findings` on: positioning, target segment, pricing model, recent
  launches, funding, headcount band, named customers, `events` (date, entity, type, finding_id).
- Screens: compare matrix, timeline of events, answer.

Market sizing
- `estimates` (source_id, metric TAM / SAM / SOM, geography, year, value_num, currency, method
  top-down or bottom-up, cagr), `assumptions` (name, value_num, unit, source_id).
- Screens: chart of estimates by source (a range, not one number), assumptions table, answer that
  states the spread and why sources differ.

Vendor comparison
- `entities` (vendors), `criteria` (weight, must_have), `findings` (vendor by criterion),
  `scores` (vendor, criterion, score 1 to 5, editable by the user).
- Screens: matrix, weighted score chart from the user's scores, gaps list, answer.

Regulation watch
- `regulations` (id, jurisdiction, title, regulator, status, effective_date), `events` (date, type:
  proposed, adopted, effective, guidance, enforcement), `obligations` (regulation_id, obligation,
  applies_to, deadline, finding_id).
- Screens: timeline, obligations board by deadline, sources limited to regulator and official
  gazette domains (`include_domains`).

Account research before a sales call
- `account` (one row: company facts with finding refs), `signals` (date, type: hiring, funding,
  leadership change, initiative, finding_id), `people` (public business role only: name, title,
  source_id), `talking_points` (text, finding refs), `open_questions`.
- Personal data rule: only public business roles, no personal contact details, flagged by the
  existing privacy check.

## 3. Exemplar outline: research app spec

Fictional brief: compare four project-management SaaS vendors on price, features and security
certifications. All vendor names, prices, URLs and quotes below are invented for illustration. The
`.example` hosts are reserved and do not resolve. The real agent fills `sources` and `findings` at
build time; the two sample rows only show the shape. The spec names no keys or connections.

```json
{
  "kind": "research",
  "title": "PM SaaS vendor comparison",
  "fictional": "Vendors, prices, sources and quotes are invented for this example.",
  "brief": {
    "question": "Which project-management SaaS fits a 60-person team best on price, features and security?",
    "decision": "Shortlist two vendors for a 30-day trial.",
    "as_of": "2026-12-01",
    "max_source_age_days": 365,
    "entities": ["ardentask", "brambleboard", "cindertrack", "driftplan"],
    "sub_questions": [
      {"id": "Q1", "text": "What does each vendor charge per user per month on its business tier, billed yearly?"},
      {"id": "Q2", "text": "Which of the must-have features does each vendor offer on that tier?"},
      {"id": "Q3", "text": "Which security certifications does each vendor hold, and how recent is the evidence?"},
      {"id": "Q4", "text": "What limits or add-on costs change the real price for 60 users?"}
    ],
    "source_rules": {
      "prefer_kinds": ["vendor", "registry", "primary"],
      "blocked_domains_setting": "studio",
      "require_primary_for": ["cert_soc2_type2", "cert_iso27001"]
    }
  },
  "tables": {
    "entities": {"key": "id", "columns": {"id": "text", "name": "text", "kind": "text", "website": "text"}},
    "criteria": {"key": "id", "editable": ["weight", "must_have"],
      "columns": {"id": "text", "label": "text", "group": "text", "unit": "text", "weight": "real", "must_have": "int", "ord": "int"}},
    "sub_questions": {"key": "id", "editable": ["status", "note"],
      "columns": {"id": "text", "text": "text", "ord": "int", "status": "text", "note": "text"}},
    "sources": {"key": "id",
      "columns": {"id": "text", "url": "text", "canonical_url": "text", "domain": "text", "title": "text",
        "publisher": "text", "kind": "text", "published": "text", "published_basis": "text",
        "accessed_at": "text", "excerpt": "text", "content_hash": "text", "fetched_by": "text"}},
    "findings": {"key": "id", "editable": ["status", "note"],
      "columns": {"id": "text", "question_id": "text", "entity_id": "text", "attribute": "text",
        "claim": "text", "value": "text", "value_num": "real", "unit": "text", "as_of": "text",
        "source_id": "text", "quote": "text", "quote_where": "text", "confidence": "text",
        "confidence_why": "text", "status": "text", "supersedes": "text", "note": "text",
        "found_by": "text", "found_at": "text"}},
    "scores": {"key": ["entity_id", "criterion_id"], "editable": ["score", "note"],
      "columns": {"entity_id": "text", "criterion_id": "text", "score": "int", "note": "text"}}
  },
  "data": {
    "entities": {"from": "rows", "rows": [
      {"id": "ardentask", "name": "Ardentask", "kind": "vendor", "website": "https://ardentask.example"},
      {"id": "brambleboard", "name": "Brambleboard", "kind": "vendor", "website": "https://brambleboard.example"},
      {"id": "cindertrack", "name": "Cindertrack", "kind": "vendor", "website": "https://cindertrack.example"},
      {"id": "driftplan", "name": "Driftplan", "kind": "vendor", "website": "https://driftplan.example"}
    ]},
    "criteria": {"from": "rows", "rows": [
      {"id": "price_business", "label": "Business tier price", "group": "price", "unit": "USD/user/month", "weight": 3, "must_have": 1, "ord": 1},
      {"id": "min_seats", "label": "Minimum seats", "group": "price", "unit": "count", "weight": 1, "must_have": 0, "ord": 2},
      {"id": "gantt", "label": "Gantt / timeline view", "group": "features", "unit": "yes/no", "weight": 2, "must_have": 1, "ord": 3},
      {"id": "sso_saml", "label": "SAML SSO on business tier", "group": "features", "unit": "yes/no", "weight": 2, "must_have": 1, "ord": 4},
      {"id": "guest_access", "label": "Guest access", "group": "features", "unit": "yes/no", "weight": 1, "must_have": 0, "ord": 5},
      {"id": "api_rate_limit", "label": "API rate limit", "group": "features", "unit": "requests/min", "weight": 1, "must_have": 0, "ord": 6},
      {"id": "cert_soc2_type2", "label": "SOC 2 Type II", "group": "security", "unit": "report date", "weight": 3, "must_have": 1, "ord": 7},
      {"id": "cert_iso27001", "label": "ISO/IEC 27001", "group": "security", "unit": "certificate date", "weight": 2, "must_have": 0, "ord": 8},
      {"id": "data_residency", "label": "EU data residency", "group": "security", "unit": "yes/no", "weight": 1, "must_have": 0, "ord": 9}
    ]},
    "sources": {"from": "agent", "example_rows": [
      {"id": "S1", "url": "https://ardentask.example/pricing", "canonical_url": "https://ardentask.example/pricing",
       "domain": "ardentask.example", "title": "Ardentask pricing", "publisher": "Ardentask", "kind": "vendor",
       "published": null, "published_basis": "none", "accessed_at": "2026-12-01T09:14:00Z",
       "excerpt": "Business. $11 per user per month, billed annually. Includes timeline view, SAML single sign-on and unlimited guests.",
       "content_hash": "sha256:...", "fetched_by": "agent"}
    ]},
    "findings": {"from": "agent", "example_rows": [
      {"id": "F1", "question_id": "Q1", "entity_id": "ardentask", "attribute": "price_business",
       "claim": "Ardentask's business tier costs 11 US dollars per user per month on a yearly plan.",
       "value": "$11 per user per month", "value_num": 11, "unit": "USD/user/month", "as_of": "2026-12-01",
       "source_id": "S1", "quote": "Business. $11 per user per month, billed annually.", "quote_where": "Pricing table",
       "confidence": "high", "confidence_why": "vendor page, own price, within age limit",
       "status": "draft", "supersedes": null, "note": null, "found_by": "agent", "found_at": "2026-12-01T09:15:00Z"}
    ]},
    "sub_questions": {"from": "brief"},
    "scores": {"from": "rows", "rows": []}
  },
  "queries": {
    "counts": "SELECT (SELECT COUNT(*) FROM sources) AS sources, (SELECT COUNT(*) FROM findings) AS findings, (SELECT COUNT(*) FROM findings WHERE status = 'checked') AS checked, (SELECT ROUND(100.0 * COUNT(DISTINCT entity_id || '/' || attribute) / ((SELECT COUNT(*) FROM entities) * (SELECT COUNT(*) FROM criteria)), 0) FROM findings WHERE status != 'disputed') AS coverage_pct",
    "matrix": "SELECT c.ord, c.label AS criterion, e.name AS vendor, f.value, f.confidence, f.id AS finding_id FROM criteria c CROSS JOIN entities e LEFT JOIN findings f ON f.entity_id = e.id AND f.attribute = c.id AND f.status NOT IN ('disputed', 'superseded') ORDER BY c.ord, e.name",
    "price": "SELECT e.name AS vendor, f.value_num AS usd_per_user_month, f.id AS finding_id FROM findings f JOIN entities e ON e.id = f.entity_id WHERE f.attribute = 'price_business' AND f.status NOT IN ('disputed', 'superseded') ORDER BY f.value_num",
    "cheapest": "SELECT e.name AS vendor, f.value_num AS price, f.id AS finding_id FROM findings f JOIN entities e ON e.id = f.entity_id WHERE f.attribute = 'price_business' AND f.status NOT IN ('disputed', 'superseded') ORDER BY f.value_num LIMIT 1",
    "certs": "SELECT e.name AS vendor, c.label AS certification, f.value, f.as_of, s.kind AS source_kind, s.domain, f.confidence, f.id AS finding_id FROM findings f JOIN entities e ON e.id = f.entity_id JOIN criteria c ON c.id = f.attribute JOIN sources s ON s.id = f.source_id WHERE c.\"group\" = 'security' ORDER BY e.name, c.ord",
    "gaps": "SELECT e.name AS vendor, c.label AS criterion, c.must_have FROM criteria c CROSS JOIN entities e WHERE NOT EXISTS (SELECT 1 FROM findings f WHERE f.entity_id = e.id AND f.attribute = c.id AND f.status NOT IN ('disputed', 'superseded')) ORDER BY c.must_have DESC, c.ord",
    "weighted": "SELECT e.name AS vendor, ROUND(SUM(s.score * c.weight) / SUM(c.weight), 2) AS weighted_score FROM scores s JOIN criteria c ON c.id = s.criterion_id JOIN entities e ON e.id = s.entity_id GROUP BY e.name ORDER BY weighted_score DESC",
    "findings_list": "SELECT f.id, q.text AS sub_question, e.name AS vendor, f.attribute, f.claim, f.value, f.as_of, f.confidence, f.status, f.source_id FROM findings f LEFT JOIN entities e ON e.id = f.entity_id LEFT JOIN sub_questions q ON q.id = f.question_id ORDER BY f.id",
    "sources_list": "SELECT s.id, s.title, s.domain, s.kind, s.published, s.accessed_at, COUNT(f.id) AS findings FROM sources s LEFT JOIN findings f ON f.source_id = s.id GROUP BY s.id ORDER BY findings DESC"
  },
  "screens": [
    {"id": "brief", "title": "Brief", "widgets": [
      {"type": "text", "text": "Question: which PM SaaS fits a 60-person team on price, features and security. Decision: shortlist two for a trial."},
      {"type": "kpi", "query": "counts", "items": [
        {"label": "Sources", "col": "sources"}, {"label": "Findings", "col": "findings"},
        {"label": "Checked", "col": "checked"}, {"label": "Coverage", "col": "coverage_pct", "unit": "%"}]},
      {"type": "table", "table": "sub_questions", "columns": ["id", "text", "status", "note"]}
    ]},
    {"id": "answer", "title": "Answer", "widgets": [
      {"type": "text", "text": "{{cheapest.vendor}} is the cheapest business tier at {{cheapest.price}} US dollars per user per month [{{cheapest.finding_id}}]. {{counts.coverage_pct}}% of vendor and criterion cells have evidence."},
      {"type": "table", "query": "gaps", "title": "Open questions"},
      {"type": "sources", "cited_by": "answer"}
    ]},
    {"id": "compare", "title": "Compare", "widgets": [
      {"type": "table", "query": "matrix", "pivot": {"rows": "criterion", "cols": "vendor", "value": "value", "badge": "confidence", "link": "finding_id"}},
      {"type": "chart", "chart": "bar", "query": "price", "x": "vendor", "y": "usd_per_user_month", "title": "Business tier, USD per user per month"},
      {"type": "table", "query": "certs", "title": "Security certifications"}
    ]},
    {"id": "score", "title": "Score", "widgets": [
      {"type": "form", "table": "scores", "fields": ["entity_id", "criterion_id", "score", "note"]},
      {"type": "chart", "chart": "bar", "query": "weighted", "x": "vendor", "y": "weighted_score", "title": "Weighted score from your ratings"}
    ]},
    {"id": "findings", "title": "Findings", "widgets": [
      {"type": "table", "query": "findings_list", "filters": ["sub_question", "vendor", "confidence", "status"], "detail": "finding"},
      {"type": "detail", "id": "finding", "table": "findings", "show": ["claim", "value", "quote", "quote_where", "as_of", "source_id", "confidence", "confidence_why"], "edit": ["status", "note"]}
    ]},
    {"id": "sources", "title": "Sources", "widgets": [
      {"type": "sources", "query": "sources_list"},
      {"type": "search", "over": ["sources.excerpt", "findings.claim", "findings.quote"]}
    ]}
  ],
  "checks": {
    "research": {
      "quote_words": [8, 60],
      "quote_max_chars": 400,
      "quote_in_excerpt": "fail",
      "max_source_age_days": 365,
      "high_needs": "primary source or 2 independent domains",
      "single_domain_share_max": 0.5,
      "unresolved_ref": "fail",
      "unbound_number_in_text": "fail"
    }
  }
}
```

Notes on the outline:
- `editable` lists only review columns. The agent's evidence columns (quote, source_id, value) are
  not editable in the app, so a user cannot quietly change what a source said. A correction is a
  new finding that `supersedes` the old one.
- The answer text uses bindings for every number and a finding ref after each claim, so the same
  check that guards deck numbers (Law 8) guards research numbers.
- `sources` and `findings` say `"from": "agent"`: the build agent fills them, the studio checks them,
  then they are loaded into app.db. A refresh repeats the same path.
