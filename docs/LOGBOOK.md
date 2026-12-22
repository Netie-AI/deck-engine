# Logbook: record workbooks in the user's own look

Which one: rows go INTO your own workbook and everything in it stays: logbook. A NEW workbook in the format of somebody's finished one: tab Same (docs/SAME-FORMAT.md).

`app_studio/logbook.py`. For workbooks people keep by hand and fill every day or week: a daily log (one row per
piece of work), a weekly report tab (week blocks under a coloured section row), any tracker with a header row.
The user's file is the template. Nothing about its look is typed in code: it is learned from the file.

## What it learns (`learn`, `describe`)

- The header row (bold cells on a fill), the columns, the date column.
- Allowed values per column from data validation lists (状态: 已完成/进行中/未开始).
- Value colours from the cells themselves and from conditional formats (`$E3="已完成"` green).
- Band colours by row parity, the styles of the template's own rows, the shortest row height.
- Section rows (one merged row across the table) and their colours, in the order they appear.
- Month tabs: `11月日报` is family 日报, month 11. The month label cell (`2026年11月`).
- The table of contents tab (目录, TOC, Index, Contents) and which rows link which tab.

## What fill does

1. Each record goes to the tab its date belongs to (or `_month` + `_family`, or `_sheet`). The family is
   guessed when only one family has every column the record uses.
2. A missing month tab is copied from the fullest sibling: styles, widths, frozen panes, conditional formats,
   data validation, tab colour. Its old rows are cleared and its month label set. It sits beside the other
   month tabs, and month tabs are put in order of year and month (January 2027 after December 2026).
3. A tab with a trailing space in its name is renamed; a month label that names another month is corrected.
4. Rows are written in the template's look: row style by parity, value colours, band colours, a height that
   fits the wrapped text. `_section` writes a section row first (merged, colours cycling like the template's).
5. `_link {col, family, date, text}` puts a link to the first row of that day in the right month tab.
6. The table of contents gets a row per new month tab, copied from the closest row of the same family: link,
   description month, and formulas rewritten for the new tab and row. What sat below moves down.
7. A record already in the tab (same first three columns) is not written again, so a rerun adds nothing.
8. Rows that are not records (a scribbled `16/12 ...`, a 1900 date, another month's rows) are reported. With
   `tidy` they move to a `待整理` tab with where they came from. Nothing is deleted.

## The gates (`check`); fails > 0 is not shippable

| Rule | Level | What |
|------|-------|------|
| record | fail | every record asked for is in its tab |
| allowed | fail | a value outside the column's list |
| wrong-month | fail | a date in another month's tab |
| wrong-year | fail | records of another year than the tab they would go to (they are not written) |
| lost | fail | a chart, picture, shape, macro or slicer of the original is missing in the copy |
| month-label | fail | the label names another month or year |
| tab-name | fail | a tab name with spaces around it |
| glyph | fail | em dash or curly quotes |
| banned | fail | a word the caller bans (`--ban`, for example a private project name) |
| link | fail | a link to a missing tab or an empty row |
| formula | fail | an Excel error after a LibreOffice recalculation |
| formulas | warn | LibreOffice not found, so formulas were not recalculated (said, never silent) |
| stray | warn | a row that is not a record |
| clipped | warn | the row is much shorter than its wrapped text needs |
| cf-range | warn | colour rules stop before the last row |
| toc | warn | a month tab with no row in the table of contents |
| unverified | listed | every 待确认 / 待补 / 未核实 cell, for the human to check before sending |

After a fill, layout findings on rows the fill did not write are listed as `pre_existing` and do not count.

## Notes to records (`notes_to_records`)

Messy notes ("15/12 created 工勘表; 3d model for 工勘; consult sales about 950") become records for one tab.
With a model (the caller's `ask`; the CLI asks `intake.reach.check()` first, so notes go only to a provider on the
intranet list, and says so when it splits by rules instead), the prompt carries the tab's columns, allowed values and up to
three of the template's own rows as the style to copy. Each answer is validated (columns, allowed values,
dates in the tab's month, glyphs) and the problems go back, up to `rounds` times. Without a model the floor
splits dated lines (`16/12`, `2026-12-16`, `12月16日`) on `;`, `；` and new lines, guesses the stage from
keywords only when the word is in the allowed list, sets 进行中, and marks every record 待确认.

## Commands

```
python -m app_studio logbook learn book.xlsx
python -m app_studio logbook notes book.xlsx notes.txt --sheet 12月日报 -o records.json [--no-model]
python -m app_studio logbook fill book.xlsx records.json -o out.xlsx [--family 日报] [--tidy] [--ban word,word]
python -m app_studio logbook check out.xlsx [--records records.json] [--ban word,word]
```

`fill` never writes over the workbook it read. It runs `check` on what it wrote and exits 1 when the result is not shippable.

## Verified

- tests/test_logbook.py (15, fictional workbook built in the test): learning, a new month tab in the template's
  look, the table of contents row and formulas, idempotent rerun, stray rows and tidy, trailing-space tab and
  wrong label, every fail rule, section rows and day links, a link to a missing day, the floor, a model answer
  repaired in one round, the CLI.
- A private run on a real 日报周报 workbook (laptop only, not in the repo): 54 daily records over two months
  and 58 weekly-report rows in 5 week blocks. Both fills shippable, score 100, 0 fails, 0 warns. It found and
  fixed the four defects that had been fixed by hand the same day: the December tab named with a trailing
  space, its label still saying November, November's rows copied into the December tab (32 rows moved to
  待整理 with 4 scribbled notes), and no table of contents rows for the December tabs.

## Not done

- The email-table weekly report (the 4-column W5 layout, one tab per week) is a different shape: a document,
  not a log. It stays with the huawei-email-table skill and doc_studio for now.
- Pictures in a report row (site plans, 3D views) are not placed yet.
- `clipped` estimates wrapped lines from column widths; it is a warning, not a measurement.
