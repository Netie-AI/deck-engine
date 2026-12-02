# Deck Studio research: how the best tools and teams make decks (2026-12-01)

Goal: a user of Deck Studio gets a correct, dense, good-looking deck faster. This note holds what
we found on real product pages and department guides, a ranked list of improvements, and what this
change adopted. Pages were read on 2026-12-01. [F] means the page was fetched and read; [S] means
only a search-result snippet was seen (the page refused automated fetches). Nothing here is
copied from a vendor template: we took workflow ideas, not looks.

## 1. AI deck tools

Gamma
- Three ways in: Generate from a topic, Paste text (`---` splits slides, with "Preserve this exact
  text"), Import a PPTX, document or URL. Generate has Plan (review the outline first), Express
  (skip the review) and Research modes. [F]
  https://help.gamma.app/en/articles/7838093-how-to-create-a-new-presentation-document-or-webpage-with-gamma-ai
- The API exposes the same knobs: text mode generate, condense or preserve; a card count (default
  10); text amount brief to extensive; export to PDF, PPTX or PNG. [F]
  https://developers.gamma.app/docs/generate-api-parameters-explained
- "Detailed" text aims at about 100 words a slide on a fixed 16:9 grid. [F]
  https://help.gamma.app/en/articles/11016396-what-are-cards-in-gamma-and-how-do-they-work
- One slide at a time: switch its layout from a Layouts toolbar, or "Edit with Agent" ("turn this
  into a timeline"); content is kept and the previous version can be restored. [F]
  https://help.gamma.app/en/articles/11029130-what-s-the-fastest-way-to-transform-content-and-layouts
- Version history on every plan; restoring replaces the deck, and the theme restores separately. [F]
  https://help.gamma.app/en/articles/11048579-can-i-undo-a-change-or-restore-a-previous-version-in-gamma

Beautiful.ai
- Chart data: Edit Chart, Import Data, then paste, upload or pull from Sheets; a spreadsheet
  preview, a range, "use first row as categories", transpose, then Replace data or Create series. [F]
  https://support.beautiful.ai/hc/en-us/articles/360029683592-How-can-I-import-my-Data
- "Smart Slides": 300+ layouts that align and resize as content changes. [F]
  https://www.beautiful.ai/smart-slides

Pitch
- Charts from CSV or Google Sheets: drag-select, first column as categories, pick a type; non-numeric
  characters are stripped; Sheets import capped at 5 MB. [F]
  https://help.pitch.com/en/articles/4294932-how-to-import-a-spreadsheet
- Version history per slide; an old version comes back as a new slide under the current one. [F]
  https://help.pitch.com/en/articles/4919360-how-to-use-version-history

Canva ([S], help pages refused fetches)
- A whole presentation from a CSV or Canva Sheets, "from summary to key points".
  https://www.canva.com/help/generate-presentations-from-data/
- Magic Charts: select data in Sheets, Canva suggests a chart. https://www.canva.com/help/magic-charts/

Plus AI
- In Slides or PowerPoint: insert one slide of a chosen type, Remix a slide (layout variants to
  compare), Rewrite, Translate; teams import their own templates. [F]
  https://plusai.com/features/edit-with-ai

Microsoft PowerPoint (Copilot, Designer)
- Copilot: pick a brand kit, write a prompt, answer clarifying questions (audience, length, design),
  then it builds on the template. [F]
  https://support.microsoft.com/en-us/office/create-a-new-presentation-with-copilot-in-powerpoint-3222ee03-f5a4-4d27-8642-9c387ab4854d
- Designer reads the pictures, charts and tables on a slide and offers several layouts in a side
  pane. [F] https://support.microsoft.com/en-au/powerpoint/create-professional-slide-layouts-with-designer

Google Slides (Gemini)
- Prompt plus Drive sources, clarifying questions, then a plan with one step per slide; edit, add or
  delete steps, Update plan, Approve. "May take a few minutes". Then refine one slide at a time. [F]
  https://support.google.com/docs/answer/17111393?hl=en

What they share: a plan the user approves before slides are drawn (Gamma Plan, Gemini), a way to
skip it (Gamma Express), per-slide change without touching the rest (Gamma, Plus AI, Designer),
template galleries as the fastest start, and versions.

## 2. Reporting and BI tools

- Power Query types columns from the first 200 rows and shows a type icon on each header; dates
  follow the file's locale. [F] https://learn.microsoft.com/en-us/power-query/data-types
- Power BI picks a default visual from the field type (number: column chart; category: table). [F]
  https://learn.microsoft.com/en-us/power-bi/visuals/power-bi-report-add-visualizations
- Power BI Copilot "Suggest content for this report" proposes whole pages from the data. [F]
  https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-create-reports
- Power BI card: a callout value, reference labels for comparisons, a trend chart, display units
  on Auto (11,732 shows as 12K). [F] https://learn.microsoft.com/en-us/power-bi/visuals/power-bi-visualization-card
- Tableau's data source page previews 1,000 rows with rename and alias. [F]
  https://help.tableau.com/current/pro/desktop/en-us/environment_datasource_page.htm
- Tableau Show Me: date plus measure gives a line; "Choose for me" builds a view. [F]
  https://help.tableau.com/current/pro/desktop/en-us/buildauto_showme.htm
- The Show Me paper (Mackinlay, Hanrahan, Stolte, 2007): measure by category is a bar, measure by
  date a line, measure by measure a scatter, category by category a text table; users overrode the
  automatic choice 6.8% of the time. [F] https://tableau.com/sites/default/files/2023-01/200711-infovis-showme.pdf
- Looker Studio scorecard: a primary value with compact numbers, a comparison period as percent or
  absolute change in good and bad colours, an optional sparkline or progress to target. [F]
  https://docs.cloud.google.com/data-studio/scorecard-reference
- Looker Studio CSV upload: a header row, UTF-8, the same column count on every row. [F]
  https://docs.cloud.google.com/looker/docs/studio/upload-csv-files
- Notion charts: bar, horizontal bar, line, donut, number; views chosen by job (table for large
  sets, board for status, timeline for dates). [F] https://www.notion.com/help/charts and
  https://www.notion.com/help/guides/when-to-use-each-type-of-database-view

What they share: type the columns on upload and show it; choose the chart from field roles; a KPI
tile is value + comparison + trend, never a bare number.

## 3. What each department's deck holds

Finance: month-end pack, budget vs actual, board pack
- Pack order: summary, P&L, balance sheet, cash, KPIs, variances, outlook, segments, actions;
  common mistakes: commentary that restates the number, metrics that change every month. [F]
  https://www.accountsiq.com/blog/management-reporting-packs-explained-what-cfos-should-include-every-month
- Variance = actual - budget; describe each variance by its effect on profit (favourable: revenue
  above or cost below budget); offsetting variances hide problems. [F]
  https://www.wallstreetprep.com/knowledge/budget-actual-variance-analysis-fpa/
- Explain a line when the variance is 10% or more and at least $5,000 (University of Washington
  rule) [F] https://finance.uw.edu/maa/node/228 ; Ramp uses $25k and 10% [F]
  https://ramp.com/answers/flux-variance-analysis/flux-explanation-threshold
- Board papers: 3 to 5 pages each, packs average "nearly 300 pages", data without insight is the
  costliest mistake [F] https://www.boardintelligence.com/blog/5-costly-board-pack-mistakes-solutions ;
  one A4 page a subject with the decision at the top [F]
  https://www.icaew.com/technical/charity-community/resources/volunteering-and-governance/charity-board-papers-nine-tips-and-one-rule

Sales: pipeline review and QBR
- Coverage = pipeline / quota still to close; "3x works only when your win rate is exactly 33%";
  size coverage per team. [F] https://www.salesforce.com/blog/pipeline-coverage/
- Win rate = won / (won + lost), with one rule for "no decision". [F] https://blog.hubspot.com/sales/win-rate
- Slippage against a start-of-period snapshot, not the live pipeline. [F]
  https://www.metabase.com/metrics/deal-slippage-rate
- QBR: 10 to 15 slides, mostly forward-looking, "confirm what you already know" [F]
  https://www.fullcast.ai/content/qbr-template/ ; customer QBR structure [F]
  https://www.gong.io/blog/quarterly-business-review-examples

Operations: weekly review, SLA, warehouse
- OTIF = orders on time and in full / all orders (count orders that pass both, do not multiply
  rates). [F] https://www.shopify.com/blog/otif-shipping
- Warehouse KPIs (pick rate in lines an hour, accuracy, dock to stock) and the "too many KPIs"
  mistake [F] https://www.mhi.org/blog/126151/warehouse-kpi-examples-what-kpis-really-matter ;
  best-in-class values from WERC [F] https://s3.amazonaws.com/scg-lm/pdfs/yale_wp_Top_12_distribution_center_metrics_021021.pdf
- Amazon's weekly business review: the same layout every week, exceptions first, inputs a team
  controls. [F] https://commoncog.com/the-amazon-weekly-business-review/
- SLA reports: separate ops and executive views; blended averages hide a failing tier. [F]
  https://virima.com/blog/sla-monitoring-and-reporting-guide

HR: headcount and attrition
- Attrition = leavers / average headcount x 100; company rates hide hotspots and early-tenure exits.
  [F] https://www.aihr.com/blog/attrition-rate/ ; time to fill vs time to hire [F]
  https://aihr.com/blog/what-is-time-to-fill
- Headcount report: 12-month trend, by department, an as-of date on every figure, one population
  rule. [F] https://www.workday.com/en-au/topics/hr/headcount-report.html

Product: roadmap review
- OKRs graded 0.0 to 1.0, 0.6 to 0.7 is the sweet spot. [F] https://rework.withgoogle.com/en/guides/set-goals-with-okrs
- Roadmap mistakes: too much detail, firm dates, silence on what was cut; say how certain each item
  is. [F] https://www.productplan.com/learn/product-roadmap-sharing-mistakes and
  https://www.productplan.com/presenting-executive-roadmaps/
- Adoption = feature users / active users; state the denominator. [F]
  https://www.appcues.com/blog/product-adoption-metrics

Management consulting: the craft every template uses
- Action titles: one sentence, the "so what", under 15 words, two lines at most; write titles first
  and read them alone. [F] https://slideworks.io/resources/how-to-write-action-titles-like-mckinsey
- Pyramid principle and SCQA: answer first, then the support. [F] https://thinkinsights.net/strategy/pyramid-principle
- One insight per slide, a source note on every slide, ghost deck first. [F] https://strategyu.co/consulting-presentations/
- The Big Idea in one sentence; storyboard before slides. [F]
  https://www.storytellingwithdata.com/blog/2014/02/whats-big-idea and
  https://www.storytellingwithdata.com/blog/2015/8/24/how-i-storyboard

## 4. UI craft

- Response limits: 0.1 s feels instant, 1 s keeps flow, 10 s is the end of attention; longer work
  needs percent-done. [F] https://www.nngroup.com/articles/response-times-3-important-limits/
- Progress: a spinner for 2 to 10 s, percent-done beyond; an animated bar makes people wait about
  3x longer; do not race ahead and stall. [F] https://www.nngroup.com/articles/progress-indicators/
- Skeleton screens for full-page loads; not for conversions (use a progress bar there). [F]
  https://www.nngroup.com/articles/skeleton-screens/
- Empty states: say what the state is, teach in context, give a direct path such as "load demo
  data". [F] https://www.nngroup.com/articles/empty-state-interface-design/
- Stripe: loading, then error, then empty, then content; the title says what is missing and the
  button answers it, under 14 words. [F] https://docs.stripe.com/stripe-apps/patterns/empty-state.md
- Carbon: skeletons only for containers and data, a few seconds at most [F]
  https://carbondesignsystem.com/patterns/loading-pattern/ ; spacing 2, 4, 8, 12, 16, 24, 32, 40,
  48 [F] https://carbondesignsystem.com/elements/spacing/overview/ ; table rows 24 to 64 px [F]
  https://carbondesignsystem.com/components/data-table/style/
- Atlassian: 8 px base, 12 to 24 px container padding. [F] https://atlassian.design/foundations/spacing
- Primer: controls 24, 28, 32 (default), 40, 48 px. [F] https://primer.style/product/primitives/size/
- Material 3: a 14 px body base; CJK needs about 7% more line height. [F]
  https://m3.material.io/styles/typography/type-scale-tokens
- Linear: every action reachable from the keyboard. [F] https://linear.app/changelog/2019-12-18-new-command-menu

## 5. Ranked improvements (impact vs effort)

Impact: how much faster a user gets a correct, dense deck. Effort: S under a day, M a few days, L more.

| # | Improvement | From | Impact | Effort | Status |
|---|-------------|------|--------|--------|--------|
| 1 | Department starter templates: brief, storyline, fictional data, one click to a full deck with no key | Gamma and Canva galleries, NN/g "load demo data" | High | M | Adopted |
| 2 | Read every table with no model: chart from field roles, a headline and KPI tiles that trace | Show Me, Power BI card, Looker scorecard | High | M | Adopted |
| 3 | Edit a slide's words in place, checked by the same figure guard | Gamma, Plus AI, Pitch | High | M | Adopted |
| 4 | Issues in plain words with one-click fixes (edit, shuffle, ask Claude) and "next problem" | Stripe states, Linear | High | S | Adopted |
| 5 | Express path: Quick deck from the data page, Quick layout next to Generate | Gamma Express, Gemini approve | High | S | Adopted |
| 6 | Honest progress: percent-done bar, time estimate, a skeleton of the deck | NN/g, Carbon | Medium | S | Adopted |
| 7 | Data preview says how the studio reads each table (trend, ranking, plan) and its headline | Power Query, Tableau | Medium | S | Adopted |
| 8 | Keyboard flow: Ctrl+Enter primary action, E edit, N next problem, arrows | Linear | Medium | S | Adopted |
| 9 | Per-slide remix: 3 or 4 compositions side by side, pick one | Gamma layouts, Plus AI Remix, Designer | High | M | Later |
| 10 | Bring your own data into a template (map columns to the template's) | Beautiful.ai import, Pitch | High | M | Later |
| 11 | Per-slide history and restore one slide | Pitch | Medium | M | Later |
| 12 | Override the chart kind per exhibit in the UI | Tableau alternatives | Medium | M | Later |
| 13 | Text amount control (brief, standard, detailed) | Gamma | Low | S | Later |

## 6. What this change adopted

- Templates (`deck_engine/studio/templates/<id>/`): finance month-end close (budget vs actual),
  sales pipeline review (QBR), weekly ops review (SLA and warehouse), headcount and attrition,
  product roadmap review. Each holds a brief, an answer, fictional CSVs labelled fictional, and a
  recipe spec bound to the data with `{{references}}` and derived datasets. Every template follows
  the department guides above (variance by line with commentary, coverage against quota left,
  OTIF against the SLA, attrition = leavers / average headcount, say/do) and the consulting craft
  (action titles, answer first, a source on every slide, ending on owners and dates). Each renders
  with 0 governance fails and no untraced figure, with no model.
- No-model reading (`studio/insight.py`): Show Me roles pick the chart (time order kept; a ranking
  sorted; repeated labels summed by group, rates averaged, never summed; actual next to budget,
  plan or target compared with the variance). It writes a headline, a message and 2 to 4 KPI tiles
  whose figures are cells, totals, means, shares or changes the guard traces. Before, a no-key
  deck titled slides with file names, sorted months by value and left the findings page empty.
- Edit in place: `GET /api/decks/{id}/text/{n}` lists a slide's words; `POST /api/decks/{id}/edit`
  saves them as a new version with no model, through binding, the figure guard and governance.
  Text left as it was keeps its references.
- Inspector: a ship banner, issues in plain words with fix buttons, "Next problem", a list of
  untraced figures with an Edit button that opens the field.
- Quick deck and Quick layout (`mode: "layout"`), a progress bar with a time estimate, skeleton
  slides while a deck builds, a gallery of templates with real renders on the home page, an empty
  data state that points to the templates, keyboard flow, accessible labels, phone layout fixes.
- Two bugs found while building the templates, fixed at the root: a number such as 1511.5 read as
  a date (yyyy.m) and turned its whole column into text; a bound total row in a `delta` or `bar`
  table column crashed the renderer.

## 7. Known limits

- The figure guard can trace a short figure by coincidence: its pool holds every pairwise
  difference and ratio, so a two-digit number often matches something. A wrong "77" can pass where
  "9,431" or "83.47" is caught. Tightening this (for example tracing a figure to the columns its
  sentence names) is a separate change.
- Templates bind to their own sample data. Swapping in your own data with other column names
  falls back to the no-model reading and says so in the deck notes.
