# Doc Studio style notes

What the Doc Engine copies from the reference documents: structure and styling only. Reference
files are not stored in this repository and are never quoted here, in code, in tests or in
examples. Every example in this folder uses fictional data and says so.

## Learning summary report (pack report-blue)

- A cover band: title, subtitle (the training and its period), organisation line, date.
- An overview first: what the training was, how long, how many modules, the overall result. When the
  files give counts, a KPI strip (modules, hours, assessments passed).
- One level-2 heading per topic learned. Under each: the point in plain words, then a callout box that
  explains it simply ("In plain words" / "通俗地说").
- Practice and use at work, then assessments as a table (assessment, form, result). A failed first
  attempt is owned in one honest line.
- Reflections in the writer's own words (two to four), then next steps as a three-column table
  (action, when, output).
- Chinese headings are numbered by the pack ("第一章", "一、"); never type numbers into headings.

## Weekly report (pack memo)

- One to two pages. This week first, each item with a status (done, in progress, blocked) and its
  evidence; a table when there are three or more items.
- Last week's plan checked item by item, then issues with the support asked for, a few lines of
  reflection, and next week's plan as a table (item, due, measure).

## Meeting minutes (pack memo)

- A two-column table of the details first: date and time, place, chair, attendees, recorder, topic.
- Discussion by topic, decisions as a numbered list of one sentence each, and actions as a table
  (action, owner, due). The owner and date are taken out of the action text so they are not printed twice.

## Probation self-review (pack memo)

- Summary first (the ask), then results with figures and the writer's own part, how the time was
  spent, what was learned and what changed because of it, gaps owned with the fix already started,
  and the plan for the next period as actions with a measure and a date.

## Type and page

- Chinese documents use the East Asian fonts the doc packs name: 微软雅黑 in memo, 微软雅黑 and 宋体 in
  report-blue, 仿宋_GB2312, 楷体_GB2312, 黑体 and 宋体 in gov-official (GB/T 9704-2012).
- A4 with page numbers in the footer. Headers come from the pack: memo prints "org | title" on a
  line, report-blue a band with the year, the title and the English title.
- Tables carry a caption ("表 1 ..." / "Table 1 ..."). Facts name their files in `meta.source`.

## Examples here

- `learning-zh.json`, `weekly-en.json`, `minutes-zh.json`, `probation-en.json`: one doc spec per format,
  fictional data, rendered as the format previews on the Doc tab's home page.
- `inputs/`: fictional notes to try the no-key path (`weekly-notes-en.md`, `minutes-notes-zh.txt`).
