"""doc_studio.workbook: files into SQLite, the measured ontology, the questions, the rules' layout against figures added up
here by hand, a scripted model with repair rounds, a rerun on new files, and the HTTP flow. Fictional data, no network, no key."""
import collections
import csv
import datetime as dt
import json
import time
from pathlib import Path

import openpyxl
import pytest

from doc_studio.workbook import calc, dash, onto, plan, resolve, store, verify

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "app_studio" / "kinds" / "insights" / "data"
ORDERS, TARGETS = DATA / "orders.csv", DATA / "targets.csv"
ASK = "Quarterly revenue by region and product, what is growing"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp("wb")
    seen = plan.look([ORDERS, TARGETS], ASK, ask=None, root=d, log=lambda t: None)
    return seen, plan.build(seen, d / "out", {}, ask=None, log=lambda t: None), d


def _hours(path: Path, rows: list, head=("staff_no", "employee name", "team", "work_date", "hours")):
    with path.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([head, *rows])
    return path


HOURS = [(f"00{i % 7 + 10}", f"Person Example{i % 7}", ["Alder", "Birch", "Cedar"][i % 3], f"2026-{i % 4 + 3:02d}-{i % 27 + 1:02d}", 8) for i in range(120)] + [("0010", "Person Example0", "Alder", "2026-07-03", 8)]


# ------------------------------------------------------------------ files

def test_messy_sheets_are_read_the_way_a_person_reads_them(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Need 2026"
    ws.append(["Example resource list, not real"])
    ws.append(["Who", None, "Where", None, "Months", None, None, None, "So far"])
    ws.append(["Staff No", "Name", "Team", "Name", "202601 (days)", "202602 (days)", "202603 (days)", "202604 (days)", "Used"])
    ws.append(["00123", "Ann Example", "Alder", "Site A", 1, 2, None, 4, 7])
    ws.append(["00124", "Bob Example", "Birch", "Site B", 5, None, 6, 7, 18])
    ws.append(["Total", None, None, None, 6, 2, 6, 11, 25])
    wb.save(tmp_path / "n.xlsx")
    got = store.load([tmp_path / "n.xlsx"], tmp_path / "d.db")
    assert [t["rows"] for t in got] == [2, 6] and "1 total rows left out" in got[0]["note"]
    assert got[0]["cols"][:4] == ["Staff No", "Who Name", "Team", "Where Name"]        # a repeated name takes its group
    con = resolve.connect(tmp_path / "d.db")
    assert con.execute('SELECT "Staff No" FROM n').fetchall() == [("00123",), ("00124",)]
    assert con.execute("SELECT SUM(days) FROM n_long WHERE month = '2026-01'").fetchone() == (6,)
    assert con.execute("SELECT SUM(days) FROM n_long").fetchone() == (25,)
    assert "Used" not in got[1]["cols"] and "Used" in got[1]["note"]        # 7 on three month rows would add up to 21


def test_months_that_are_not_over_are_a_plan_not_a_fact(tmp_path):
    import datetime as dt
    y = dt.date.today().year
    head = ["team", *[f"{y + k}-{m:02d}" for k in (-1, 0, 1) for m in range(1, 13)]]
    (tmp_path / "need.csv").write_text("\n".join(",".join(map(str, r)) for r in (head, ["Alder", *[1] * 36], ["Birch", *[2] * 36])), "utf-8")
    seen = plan.look([tmp_path / "need.csv"], "days by team", ask=None, root=tmp_path, log=lambda t: None)
    q = next(x for x in seen["questions"] if x["id"] == "running")
    assert f"{y + 1}-12 is not over yet" in q["ask"]
    r = plan.build(seen, tmp_path / "o", {}, ask=None, check=False, log=lambda t: None)
    past = 12 + dt.date.today().month - 1
    con = resolve.connect(seen["db"], json.loads(Path(r["spec"]).read_text("utf-8"))["views"])
    assert con.execute("SELECT SUM(v), MAX(mon) < substr(today(), 1, 7) FROM base").fetchone() == (3 * past, 1)
    assert r["checks"][-1]["ok"] and r["checks"][-1]["b"] == 108


def test_a_file_without_a_table_is_refused_by_name(tmp_path):
    (tmp_path / "x.csv").write_text("1\n2\n", "utf-8")
    with pytest.raises(store.StoreError, match="x.csv"):
        store.load([tmp_path / "x.csv"], tmp_path / "d.db")


# ------------------------------------------------------------------ ontology

def test_roles_links_and_what_a_model_may_see(tmp_path):
    t = store.load([_hours(tmp_path / "h.csv", HOURS), ORDERS, TARGETS], tmp_path / "d.db")
    con = resolve.connect(tmp_path / "d.db")
    o = onto.draft(con, t)
    role = {(x["name"], c["name"]): c["role"] for x in o["tables"] for c in x["cols"]}
    assert role["h", "employee name"] == "person" and role["h", "staff_no"] == "code" and role["h", "work_date"] == "time" and role["h", "hours"] == "measure"
    assert role["orders", "order_id"] == "key" and role["orders", "region"] == "dimension"
    link = next(k for k in o["links"] if k["from"] == ["orders", "region"])
    assert link["found"] == link["rows"] and not link["one"]
    text = onto.text(o)
    assert "Alder" in text and "Example0" not in text and "0010" not in text and "NOT unique" in text


def test_an_edited_ontology_is_measured_again(tmp_path):
    con_t = store.load([ORDERS], tmp_path / "d.db")
    con = resolve.connect(tmp_path / "d.db")
    o = onto.draft(con, con_t)
    assert onto.check(con, o) == []
    next(c for c in o["tables"][0]["cols"] if c["name"] == "region")["role"] = "key"
    assert "values repeat" in onto.check(con, o)[0]


# ------------------------------------------------------------------ formulas and SQL

@pytest.mark.parametrize("sql", ["DELETE FROM t", "SELECT 1; DROP TABLE t", "ATTACH 'x' AS y", "WITH a AS (SELECT 1) DELETE FROM t", "PRAGMA writable_schema = 1"])
def test_only_one_select_runs(tmp_path, sql):
    store.load([ORDERS], tmp_path / "d.db")
    con = resolve.connect(tmp_path / "d.db")
    with pytest.raises(resolve.BookError):
        resolve.query(con, sql)
    with pytest.raises(resolve.BookError):
        resolve.connect(tmp_path / "d.db", [{"name": "v", "sql": sql}])


@pytest.mark.parametrize("f", ['=INDIRECT("A1")', "=__import__('os')", "={a}.real", "=[1]"])
def test_a_formula_outside_the_list_is_refused(f):
    with pytest.raises(calc.CalcError):
        calc.evaluate(f, lambda *a: 1)


def test_a_huge_power_does_not_hang():
    with pytest.raises(calc.XlError):
        calc.evaluate("=9^9^9", lambda *a: 1)


def test_a_formula_that_is_not_its_sql_stops_the_book(tmp_path):
    store.load([ORDERS], tmp_path / "d.db")
    page = lambda f: {"title": "x", "sheets": [{"name": "p", "blocks": [{"type": "table", "id": "t", "sql": "SELECT region, SUM(revenue) AS r, SUM(cost) AS c, SUM(revenue) - SUM(cost) AS m FROM orders GROUP BY 1", "cols": [{"key": "region"}, {"key": "r"}, {"key": "c"}, {"key": "m", "f": f}]}]}]}
    good = resolve.Book(page("={r}-{c}"), tmp_path / "d.db")
    try:
        assert good.proved == 4
    finally:
        good.close()
    bad = resolve.Book(page("={r}+{c}"), tmp_path / "d.db")
    try:
        assert bad.differ == 4 and "the SQL gives" in bad.errors[0]
    finally:
        bad.close()


# ------------------------------------------------------------------ the rules' layout

def test_the_figures_are_the_ones_added_up_by_hand(made):
    _seen, r, _d = made
    q3, q2, plan_ = collections.Counter(), collections.Counter(), collections.Counter()
    for x in csv.DictReader(ORDERS.open(encoding="utf-8")):
        m = x["order_date"][5:7]
        q3[x["region"]] += float(x["revenue"]) * ("07" <= m <= "09")
        q2[x["region"]] += float(x["revenue"]) * ("04" <= m <= "06")
    for x in csv.DictReader(TARGETS.open(encoding="utf-8")):
        plan_[x["region"]] += float(x["target"]) * ("07" <= x["month"][5:7] <= "09")
    ws = openpyxl.load_workbook(r["xlsx"], data_only=True)["By region"]
    rows = {row[0]: row for row in ws.iter_rows(values_only=True) if row[0] in q3}
    head = next(row for row in ws.iter_rows(values_only=True) if row[0] == "region")
    assert head[1] == "2026 Q3" and head[3] == "2026 Q2"                    # Q4 has no December yet, so it is not compared
    for k, row in rows.items():
        assert row[1] == pytest.approx(q3[k]) and row[3] == pytest.approx(q2[k]) and row[6] == plan_[k]
        assert row[7] == pytest.approx(q3[k] / plan_[k])


def test_every_check_holds_and_the_formulas_are_live(made):
    _seen, r, _d = made
    assert r["ok"] and all(c["ok"] for c in r["checks"]) and r["proved"] > 40
    live = openpyxl.load_workbook(r["xlsx"])["By region"]
    assert sum(isinstance(c.value, str) and c.value.startswith("=") for row in live.iter_rows() for c in row) > 15
    v = r["recalc"]
    assert (v["recalculated"] and v["same"] == v["formulas"]) if verify.office() else "LibreOffice is not" in v["why"]


def test_more_of_it_decides_what_turns_red(made, tmp_path):
    seen, r, _d = made
    page = json.loads(Path(r["spec"]).read_text("utf-8"))
    flags = lambda s: next(c for c in s["sheets"][1]["blocks"][0]["cols"] if c["key"] == "grow")["flags"]
    assert flags(page)[0] == {"op": "<", "v": "p:low", "style": "bad"}
    less = plan.build(seen, tmp_path / "o", {"better": "Less is better"}, ask=None, check=False, log=lambda t: None)
    assert flags(json.loads(Path(less["spec"]).read_text("utf-8")))[0] == {"op": ">", "v": "p:red", "style": "bad"}
    none = plan.build(seen, tmp_path / "p", {"better": "Neither, just show it"}, ask=None, check=False, log=lambda t: None)
    assert flags(json.loads(Path(none["spec"]).read_text("utf-8"))) == []


def test_the_running_month_is_asked_about_and_accounted_for(tmp_path):
    f = _hours(tmp_path / "h.csv", HOURS)
    seen = plan.look([f], "hours by team", ask=None, root=tmp_path, log=lambda t: None)
    q = {x["id"]: x for x in seen["questions"]}
    assert "2026-07 only runs to 2026-07-03" in q["running"]["ask"] and "quota" in q["plan"]["ask"]
    out = plan.build(seen, tmp_path / "a", {}, ask=None, check=False, log=lambda t: None)
    c = out["checks"][-1]
    assert c["ok"] and c["b"] == 121 * 8 and "2026-07 is not finished" in json.loads(Path(out["spec"]).read_text("utf-8"))["note"]
    con = plan.build(seen, tmp_path / "b", {"running": "Count it"}, ask=None, check=False, log=lambda t: None)
    assert "The pages add up to the file" in [c["name"] for c in con["checks"]]


def test_names_of_people_stay_out_of_the_splits(tmp_path):
    seen = plan.look([_hours(tmp_path / "h.csv", HOURS)], "hours per employee name", ask=None, root=tmp_path, log=lambda t: None)
    assert seen["understanding"]["all_dims"] == ["team"]


def test_rerun_on_new_files(made, tmp_path):
    _seen, r, _d = made
    spec = json.loads(Path(r["spec"]).read_text("utf-8"))
    more = tmp_path / "orders.csv"
    more.write_text(ORDERS.read_text("utf-8").rstrip("\n") + "\n99999,2026-12-31,North,Gateway,Online,1,1000,1\n", "utf-8")
    new = plan.rerun(spec, [more, TARGETS], tmp_path / "o", check=False)
    p = openpyxl.load_workbook(new["xlsx"], data_only=True)["Parameters"]
    assert "2026 Q4" in [c.value for row in p.iter_rows() for c in row]               # December is in, so Q4 is complete
    with pytest.raises(resolve.BookError, match="does not fit"):
        plan.rerun(spec, [_hours(tmp_path / "h.csv", HOURS)], tmp_path / "x", check=False)


def test_the_dashboard_loads_nothing_and_cannot_be_broken_out_of(tmp_path):
    _hours(tmp_path / "h.csv", [(1, "a", "</script><img src=x onerror=alert(1)>", "2026-01-02", 3), (2, "b", "Birch", "2026-02-02", 3)])
    store.load([tmp_path / "h.csv"], tmp_path / "d.db")
    k = resolve.Book({"title": "<b>x</b>", "lang": "en", "sheets": [{"name": "p", "blocks": [{"type": "table", "id": "t", "sql": "SELECT team, hours FROM h"}]}]}, tmp_path / "d.db")
    try:
        dash.write(k, tmp_path / "x.html")
    finally:
        k.close()
    page = (tmp_path / "x.html").read_text("utf-8")
    assert page.count("</script>") == 1 and "<title>&lt;b&gt;" in page and "src=\"http" not in page and "fetch(" not in page


# ------------------------------------------------------------------ the model's part, scripted

def _model(calls):
    """Answers the way a hasty model does: a broken outline, a typed figure, a page that never holds."""
    page_ok = {"blocks": [{"type": "table", "id": "margin", "title": "Margin by product", "sql": "SELECT product, SUM(revenue) AS r, SUM(cost) AS c, 1 - SUM(cost) * 1.0 / SUM(revenue) AS m FROM orders GROUP BY 1 ORDER BY m", "total": True,
                           "cols": [{"key": "product", "title": "Product"}, {"key": "r", "title": "Revenue", "total": "sum"}, {"key": "c", "title": "Cost", "total": "sum"}, {"key": "m", "title": "Margin", "fmt": "pct", "f": "=1-{c}/{r}", "total": "=1-{c}/{r}", "flags": [{"op": "<", "v": "p:floor", "style": "bad"}]}]}],
               "checks": [{"name": "Products add up", "a": "SELECT SUM(r) FROM (SELECT SUM(revenue) AS r FROM orders GROUP BY product)", "b": "SELECT SUM(revenue) FROM orders"}]}

    def ask(prompt, system=""):
        calls.append(prompt)
        again = "WHAT IS WRONG" in prompt
        if "Then at most 3 more questions" in prompt:
            return json.dumps({"goal": "Find products that earn too little", "readers": "Sales lead", "decisions": ["Raise a price"], "measure": "revenue", "dims": ["product"], "questions": [{"id": "floor", "ask": "Below which margin is a product a problem?", "why": "It marks the rows.", "options": ["20%", "30%"], "default": "30%"}]})
        if "Write the outline" in prompt:
            base = json.loads(prompt.split("WHAT EXISTS ALREADY (it runs)\n")[1].split("\n")[0])
            views = base["views"] + ([] if again else [{"name": "bad", "about": "", "sql": "SELECT nothing FROM nowhere"}])
            return "Here it is:\n```json\n" + json.dumps({"title": "Margin review", "views": views, "params": base["params"] + [{"id": "floor", "label": "Margin floor", "value": .3, "fmt": "pct"}, {"id": "guess", "label": "Made up", "value": 77}], "pages": [{"name": "Margin", "ask": "Which product earns too little"}, {"name": "Broken", "ask": "never holds"}]}) + "\n```"
        if '"name": "Broken"' in prompt.split("Write this one page:")[1]:
            return json.dumps({"blocks": [{"type": "table", "id": "b", "sql": "SELECT no_such FROM orders"}]})
        return json.dumps(page_ok if again else {"blocks": [{"type": "text", "text": "Margin fell by 4711 last year"}]})
    return ask


def test_a_model_is_asked_again_with_the_errors_and_what_never_holds_is_named(tmp_path):
    calls = []
    ask = _model(calls)
    seen = plan.look([ORDERS, TARGETS], ASK, ask=ask, root=tmp_path, log=lambda t: None)
    assert seen["model"] and seen["questions"][-1]["id"] == "floor"
    r = plan.build(seen, tmp_path / "o", {}, ask=ask, log=lambda t: None)
    assert r["by"] == "model" and r["ok"] and r["sheets"] == ["Margin", "Data health", "Definitions"]
    assert len(r["left_out"]) == 1 and r["left_out"][0].startswith("Broken:") and "no_such" in r["left_out"][0]
    assert any("view bad" in c for c in calls) and any("4711 is typed into the words" in c for c in calls)
    spec = json.loads(Path(r["spec"]).read_text("utf-8"))
    note = {p["id"]: p.get("note") or "" for p in spec["params"]}
    assert note["guess"].startswith("Assumed") and not note["floor"].startswith("Assumed")       # 30% was the answer, 77 was nobody's
    assert "The pages add up to the file" in [c["name"] for c in r["checks"]]


def test_a_model_that_never_holds_gives_the_rules_book_and_says_so(tmp_path):
    ask = lambda p, s="": json.dumps({"pages": "no"})
    seen = plan.look([ORDERS], ASK, ask=ask, root=tmp_path, log=lambda t: None)
    r = plan.build(seen, tmp_path / "o", {}, ask=ask, check=False, log=lambda t: None)
    assert r["by"] == "rules" and "outline did not run" in r["left_out"][0] and r["sheets"][0] == "Overview"


# ------------------------------------------------------------------ over HTTP

def test_the_page_from_upload_to_download(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(plan, "_asker", lambda ask: (None, "no model is set up"))
    c = TestClient(studio.create_app() if hasattr(studio, "create_app") else studio.app, base_url="http://127.0.0.1")
    assert "Workbook" in c.get("/doc/workbook/").text and "/doc/workbook/" in c.get("/static/shell.js").text
    pid = c.post("/api/workbook/projects").json()["id"]
    at = f"/api/workbook/projects/{pid}"
    assert c.post(f"{at}/look", json={"prompt": "x"}).status_code == 422
    assert c.post(f"{at}/files", params={"filename": "../x.exe"}, content=b"x").status_code == 422
    for f in (ORDERS, TARGETS):
        assert c.post(f"{at}/files", params={"filename": f.name}, content=f.read_bytes()).status_code == 200

    def wait(r):
        assert r.status_code == 200, r.text
        for _ in range(600):
            j = c.get(f"/api/jobs/{r.json()['job']}").json()
            if j["status"] != "running":
                assert j["status"] == "done", j["error"]
                return j
            time.sleep(.1)
        raise AssertionError("the job did not end")
    wait(c.post(f"{at}/look", json={"prompt": ASK}))
    seen = c.get(at).json()["seen"]
    assert {q["id"] for q in seen["questions"]} >= {"measure", "better", "red"} and "ontology" not in seen
    j = wait(c.post(f"{at}/build", json={"answers": {"red": "10%", "unknown": "x"}}))
    assert j["result"]["ok"] and str(tmp_path) not in json.dumps(j)
    assert c.get(at).json()["answers"] == {"red": "10%"}
    x = c.get(f"{at}/out/xlsx?download=1")
    assert x.content[:2] == b"PK" and "attachment" in x.headers["content-disposition"]
    h = c.get(f"{at}/out/html")
    assert h.headers["content-security-policy"].startswith("sandbox allow-scripts") and "allow-same-origin" not in h.headers["content-security-policy"]
    assert c.get(f"{at}/out/report").status_code == 404 and c.get("/api/workbook/projects/..%2f..").status_code == 404
    wait(c.post(f"{at}/rerun"))
    ex = c.get("/api/workbook/examples").json()
    assert len(ex) >= 5 and c.post("/api/workbook/examples/none").status_code == 404
    got = c.post("/api/workbook/examples/manpower-rolling").json()
    p = f"/api/workbook/projects/{got['id']}"
    assert got["ready"] and len(c.get(p).json()["files"]) == 7
    assert wait(c.post(f"{p}/rerun"))["result"]["ok"]
    assert c.delete(at).json() == {"ok": True} and c.get(at).status_code == 404


# ------------------------------------------------------------------ the examples

def test_every_example_gives_the_figures_it_gave_before(tmp_path):
    from doc_studio.workbook import demo
    done = demo.build(tmp_path, check=False)
    assert len(done) == len(demo.catalog()["examples"]) >= 5
    assert {k: r["moved"] for k, r in done.items() if r["moved"]} == {} and all(r["ok"] for r in done.values())
    again = demo.one(demo.example("manpower-rolling"), tmp_path / "again", check=False)
    for kind in ("xlsx", "html"):               # the same bytes, on any day
        assert Path(again[kind]).read_bytes() == Path(done["manpower-rolling"][kind]).read_bytes()
    pack = demo.pack(done, tmp_path / "pack.zip")
    import zipfile
    names = zipfile.ZipFile(pack).namelist()
    assert sum(n.endswith(".xlsx") and "/成品/" in n for n in names) == len(done) and "演示包/先看我.txt" in names
    assert not any((tmp_path / k / "data.db").exists() for k in done)


def test_an_example_is_the_same_next_year(tmp_path, monkeypatch):
    """The day comes with an example. The SQL of the layout asked the clock of the computer, so on 1 January one tile went on to December."""
    from types import SimpleNamespace
    from doc_studio.workbook import demo
    monkeypatch.setattr(resolve, "dt", SimpleNamespace(date=SimpleNamespace(today=lambda: dt.date(2027, 1, 1))))
    assert demo.one(demo.example("need-ask"), tmp_path / "x", check=False)["moved"] == []


def test_what_was_planted_in_the_example_files_is_found(tmp_path):
    """data.truth() works the figures out without the engine; the finished workbook must show each of them."""
    from doc_studio.workbook import demo
    from doc_studio.workbook.examples import data
    t = data.truth()
    r = demo.one(demo.example("manpower-review"), tmp_path / "m", check=False)
    wb = openpyxl.load_workbook(r["xlsx"], data_only=True)
    rows = lambda s: [[c for c in x if c is not None] for x in wb[s].iter_rows(values_only=True)]
    cells = lambda s: [c for x in rows(s) for c in x]
    assert r["figures"]["tiles"]["总览 / 今年已用（人月）"] == pytest.approx(t["used"], abs=.01)
    assert r["figures"]["tiles"]["总览 / 没有需求单的人月"] == pytest.approx(t["absent_pm"], abs=.01)
    assert r["figures"]["tiles"]["总览 / 同比"] == pytest.approx(t["used"] / t["last_year"] - 1, abs=.001)
    assert r["figures"]["tiles"]["总览 / 报告月实际 / 计划"] == pytest.approx(t["november"] / t["planned"], abs=.001)
    assert {n for n in cells("没有需求单") if str(n).startswith("外协")} == set(t["absent"])
    match = rows("工时对需求表")
    assert sorted(x[0] for x in match if len(x) == 7 and str(x[0]).startswith("支援")) == t["double_names"]
    assert [t["wrong_id"][k] for k in ("name", "sheet", "real")] in match
    health = rows("工时体检")
    assert sorted([x[0], x[2]] for x in health if len(x) == 6 and str(x[0]).startswith("支援")) == t["over"]
    assert set(t["self"]) <= {x[0] for x in health if len(x) == 3} and any(x[0] == t["waiting"] and x[2] == "2026-09" for x in health if len(x) == 4)


def test_a_moved_figure_is_named_and_nothing_is_packed(tmp_path, monkeypatch):
    from doc_studio.workbook import demo
    was = json.loads(demo.EXPECTED.read_text("utf-8"))
    was["sales-quarter"]["tiles"]["Overview / Growth"] = .5
    (tmp_path / "e.json").write_text(json.dumps(was), "utf-8")
    monkeypatch.setattr(demo, "EXPECTED", tmp_path / "e.json")
    done = demo.build(tmp_path / "o", ["sales-quarter"], check=False)
    assert done["sales-quarter"]["moved"] == ["tiles > Overview / Growth: was 0.5, is 0.0134"]
    with pytest.raises(resolve.BookError, match="nothing is packed"):
        demo.pack(done, tmp_path / "p.zip")


def test_copied_rows_are_asked_about(tmp_path):
    f = _hours(tmp_path / "h.csv", [*HOURS[:120], *HOURS[:3]])
    seen = plan.look([f], "hours by team", ask=None, root=tmp_path, log=lambda t: None)
    assert "3 rows are exact copies" in next(q["ask"] for q in seen["questions"] if q["id"] == "double")
    for say, total in (({}, 123 * 8), ({"double": "Count them once"}, 120 * 8)):
        r = plan.build(seen, tmp_path / str(total), say, ask=None, check=False, log=lambda t: None)
        spec = json.loads(Path(r["spec"]).read_text("utf-8"))
        assert resolve.connect(seen["db"], spec["views"]).execute("SELECT SUM(v) FROM base").fetchone()[0] == total
        assert r["checks"][-1]["ok"] and r["checks"][-1]["b"] == 123 * 8


def test_a_chart_before_its_table_goes_below_instead_of_stopping_the_book(tmp_path):
    store.load([ORDERS], tmp_path / "d.db")
    spec = {"title": "x", "sheets": [{"name": "p", "blocks": [{"type": "chart", "of": "t", "kind": "bar", "x": "region", "y": [{"key": "r"}], "at": "side"}, {"type": "table", "id": "t", "sql": "SELECT region, SUM(revenue) AS r FROM orders GROUP BY 1"}]}]}
    assert plan.finish(spec, tmp_path / "d.db", tmp_path / "o", check=False)["charts"] == 1


def test_the_front_page_leads_here_and_back():
    static = ROOT / "deck_engine" / "studio" / "static"
    assert '"/doc/workbook/"' in (static / "shell.js").read_text("utf-8")
    page = (ROOT / "doc_studio" / "workbook" / "static" / "studio.html").read_text("utf-8")      # the way back is the shared navigation
    assert '<nav class="engines"></nav>' in page and "/static/shell.js" in page and '"chat", "/"' in (static / "shell.js").read_text("utf-8")


def test_a_half_is_shown_the_way_excel_shows_it_whatever_the_last_bit_is():
    """210.5 percent was 210% on one computer and 211% on another: the sums of two SQLite versions differ in the last bit."""
    from doc_studio.workbook.book import shown
    for v in (2.105, 2.1049999999999995, 2.1050000000000004):
        assert shown(v, "pct") == "211%"
    assert [shown(2.5, "int"), shown(-2.5, "dint"), shown(1234.5, "int"), shown(0.25, "num1"), shown(1.005, "num")] == ["3", "-3", "1,235", "0.3", "1.01"]
    assert [shown(-0.001, "pct"), shown(0.2, "dint"), shown(-0.2, "int"), shown(0.031, "dpct"), shown(0.0, "pct1")] == ["0%", "0", "0", "+3%", "0.0%"]
