"""The no-model reader (ontology.py), the probation-defence writer (defence.py) and the content check
(content.py). Fictional data only: an invented trainee at an invented company."""
import io

import openpyxl

from deck_engine.studio import build, content, defence
from deck_engine.studio import data as D
from deck_engine.studio import ontology as O

STAGES = ["Learning", "Learning", "Applying", "Sharing"]


def weekly_book() -> bytes:
    """A weekly work log, plan stats with a total row, and a training schedule with a total row.
    The log and the schedule start with a title row, as real report sheets do."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cover"
    for r in (["Name", "Alex Example"], ["Team", "Example Delivery Team"], ["Mentor", "Sam Sample"],
              ["Report period", "2026-01-05 to 2026-01-30"]):
        ws.append(r)
    log = wb.create_sheet("Log")
    log.append(["Weekly work log (fictional example, not real)"])
    log.append([])
    log.append(["Week", "Date", "Type", "Item", "Measure", "Result", "Stage", "Status"])
    for w in range(1, 5):
        d = f"2026-01-{5 + 7 * (w - 1):02d}"
        log.append([w, d, "Plan", f"Finish product module {w} and its quiz", "Quiz passed", f"Quiz {w} passed at 85%",
                    STAGES[w - 1], "Done" if w < 4 else "In progress"])
        log.append([w, d, "Summary", f"Wrote the module {w} notes for the team wiki", "One page", "Page shared with 6 readers",
                    STAGES[w - 1], "Done"])
        log.append([w, d, "Reflection", f"Week {w}: ask the mentor earlier when a lab blocks", "Asked within a day",
                    "Applied" if w % 2 else "Not yet", STAGES[w - 1], "Done" if w % 2 else "Open"])
    st = wb.create_sheet("Stats")
    st.append(["Week", "Plans", "Plans done", "Summaries", "Reflections", "Reflections applied"])
    for w, (p, d) in enumerate([(4, 3), (5, 4), (4, 4), (5, 2)], start=1):
        st.append([w, p, d, 2, 1, w % 2])
    st.append(["Total", 18, 13, 8, 4, 2])
    tr = wb.create_sheet("Training")
    tr.append(["Training camp schedule (fictional)"])
    tr.append(["Date", "Course", "Type", "Hours", "Key points"])
    for d, c, t, h in (("2026-01-12", "Product basics", "Lecture", 4), ("2026-01-12", "Lab: first install", "Lab", 4),
                       ("2026-01-13", "Network planning", "Lecture", 3), ("2026-01-14", "Lab: cluster bring-up", "Lab", 6),
                       ("2026-01-15", "Site safety", "Briefing", 3)):
        tr.append([d, c, t, h, f"{c}: steps written into my runbook"])
    tr.append(["Total hours", None, None, 20, None])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


NOTES = [{"name": "Learning summary - example.docx", "kind": "document", "images": [],
          "text": "Learning summary (fictional)\nCompleted the four product modules and passed every quiz.\n"
                  "Gap: network design by hand is still slow; fix: three layouts reviewed by the mentor.\n"
                  "Next step: join a live project in week 6 and run the first team session."}]


def read():
    taken: set[str] = set()
    sets = D.parse("Weekly report - example.xlsx", weekly_book(), taken)
    taken |= {ds["name"] for ds in sets}
    tidy = O.tidy_all(sets, taken)
    return sets, tidy


def test_header_rows_inside_the_sheet_and_total_rows():
    sets, tidy = read()
    by = {t["kind"]: t for t in tidy}
    assert {"ledger", "stats", "schedule"} <= set(by)
    log = by["ledger"]
    assert {"week", "date", "type", "item", "measure", "result", "stage", "status"} <= {c["key"] for c in log["columns"]}
    assert len(log["rows"]) == 12 and log["extracted"]["from"] and log["heads"]["item"] == "Item"
    # a total row would count everything twice
    assert [r["week"] for r in by["stats"]["rows"]] == [1, 2, 3, 4]
    assert sum(r["hours"] for r in by["schedule"]["rows"]) == 20
    # the sheets the tidy tables replace are kept, as raw
    srcs = {n for t in tidy for n in t["extracted"]["from"]}
    assert all(ds["role"] == "raw" for ds in sets if ds["name"] in srcs)


def test_dossier_finds_the_person_and_the_lines():
    sets, tidy = read()
    dz = O.dossier(sets + tidy, NOTES)
    assert dz["person"]["name"] == "Alex Example" and dz["lang"] == "en"
    assert {"ledger", "stats", "schedule"} <= set(dz["tables"])
    assert dz["lines"]["gaps"] and dz["lines"]["plans"]
    assert O.summary(dz).startswith("## What the files hold")


def test_defence_from_the_files_is_full_bound_and_traced():
    sets, tidy = read()
    every = sets + tidy
    dz = O.dossier(every, NOTES)
    assert defence.fits(dz)
    opts = {"format": "defense", "lang": "en", "notes_read": NOTES, "files_raw": NOTES[0]["text"]}
    spec, notes = build.defence_draft(opts, every)
    assert 10 <= len(spec["slides"]) <= 16 and spec["style"]["pack"] == "huawei-review"
    res = build.problems(spec, opts, every)
    assert res["stage"] == "checked", res.get("errors")
    rep = res["report"]
    assert res["untraced"] == [] and rep["fails"] == 0, [(s["i"], s["issues"]) for s in rep["slides"] if s["issues"]]
    assert rep["score_content"] >= 60 and rep["score"] >= 70
    text = str(res["bound"])
    assert "13" in text and "18" in text   # plans done of plans, from the stats rows, not typed in


def test_an_empty_deck_cannot_score_well():
    thin = {"kind": "deck", "slides": [
        {"layout": "cover", "title": "Quarterly review"},
        {"layout": "auto", "title": "Key findings", "blocks": [{"type": "text", "text": "Things went well."}]},
        {"layout": "closing", "title": "Thank you"}]}
    found = content.check(thin, {"format": "defense"}, [{"name": "t", "label": "t.csv", "rows": [{"a": 1}], "role": "data"}])
    rules = {x["rule"] for x in found["deck"]}
    assert {"coverage", "information"} <= rules and found["score"] < 20
    assert any(x["rule"] == "content_title" for x in found["slides"][1])
    rep = {"score": 92.5, "fails": 0, "warns": 0, "deck_issues": [],
           "slides": [{"i": i, "score": 100, "issues": []} for i in range(3)]}
    content.apply(rep, found)
    assert rep["score"] < 50 and rep["fails"] > 0 and rep["ok"] is False and rep["score_layout"] == 100


def test_file_name_titles_fail_and_month_columns_stay_dates():
    found = content.check({"slides": [{"layout": "auto", "title": "sales_2026.xlsx",
                                       "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "12"}] * 4}]}]}, {}, [])
    assert any(x["rule"] == "content_title" and x["severity"] == "fail" for x in found["slides"][0])
    assert D._datey("2026.01") and D._datey("2026-11-20") and not D._datey(4402.75) and not D._datey("4402.75")


def test_title_lines_above_a_plain_table_and_its_total_row():
    """Any table, not only the report columns the reader has names for: a title line and a blank
    line above the header, a total row at the end (fictional figures)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Costs"
    ws.append(["Cost plan (fictional example, not real)"])
    ws.append([])
    ws.append(["Item", "One-off", "Monthly"])
    for r in (["Licence", 400, 30], ["Set-up", 250, 0], ["Hosting", 0, 20]):
        ws.append(r)
    ws.append(["Total", 650, 50])
    buf = io.BytesIO()
    wb.save(buf)
    (ds,) = D.parse("costs.xlsx", buf.getvalue(), set())
    assert [c["key"] for c in ds["columns"]] == ["Item", "One-off", "Monthly"]
    assert [c["type"] for c in ds["columns"]] == ["text", "number", "number"]
    assert [r["Item"] for r in ds["rows"]] == ["Licence", "Set-up", "Hosting"]   # the total row is not a row
    assert ds["caption"].startswith("Cost plan") and not ds.get("grid")
    (csv_ds,) = D.parse("benefits.csv", b"Benefits (fictional),,\n,,\nMeasure,Today,Target\nWait days,2.5,1\n", set())
    assert [c["key"] for c in csv_ds["columns"]] == ["Measure", "Today", "Target"] and csv_ds["rows"][0]["Today"] == 2.5
    (plain,) = D.parse("plain.csv", b"Month,Orders\n2026-01,10\n2026-02,12\n", set())
    assert [c["key"] for c in plain["columns"]] == ["Month", "Orders"] and len(plain["rows"]) == 2
