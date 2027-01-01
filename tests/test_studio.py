"""Deck Studio: data parsing, the figure guard, binding, the repair loop (stand-in model) and the HTTP flow."""
import base64
import json
import time

import pytest

from deck_engine import sources
from deck_engine.studio import build, model, trace
from deck_engine.studio import data as D

CSV = (b"warehouse,capacity_kg,load_kg,load_pct,region\n"
       b"WH-E,90000,88000,97.8%,North\nWH-C,60000,58000,96.7%,North\nWH-A,100000,72000,72%,South\n"
       b"WH-B,80000,45000,56.3%,South\nWH-D,120000,31000,25.8%,East\n")


def wh():
    return D.parse("Warehouses Nov.csv", CSV, set())[0]


# ---------------------------------------------------------------- data

def test_csv_types_columns_and_keeps_units():
    ds = wh()
    assert ds["name"] == "warehouses_nov"
    types = {c["key"]: c["type"] for c in ds["columns"]}
    assert types == {"warehouse": "text", "capacity_kg": "number", "load_kg": "number", "load_pct": "number", "region": "text"}
    assert ds["units"] == {"load_pct": "%"}
    assert ds["rows"][0] == {"warehouse": "WH-E", "capacity_kg": 90000, "load_kg": 88000, "load_pct": 97.8, "region": "North"}


def test_paste_formats():
    taken = set()
    tsv = D.paste("sku\tqty\nSKU-1\t60\nSKU-2\t1,200\n", "", taken)[0]
    assert [r["qty"] for r in tsv["rows"]] == [60, 1200]
    md = D.paste("| a | b |\n|---|---|\n| x | RM (300) |\n| y | RM 1,200 |\n", "md", taken)[0]
    assert [r["b"] for r in md["rows"]] == [-300, 1200] and md["units"] == {"b": "RM"}  # (x) is negative
    js = D.paste('[{"k": "a", "v": "12.5%"}, {"k": "b", "v": "7%"}]', "j", taken)[0]
    assert [r["v"] for r in js["rows"]] == [12.5, 7] and js["units"] == {"v": "%"}
    ids = D.paste("code,n\n007,1\n012,2\n", "ids", taken)[0]
    assert [r["code"] for r in ids["rows"]] == ["007", "012"]  # leading zeros are identifiers
    assert len({tsv["name"], md["name"], js["name"], ids["name"]}) == 4


def test_excel_sheets_become_datasets():
    import io
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    for r in (["region", "sales"], ["North", 120.5], ["South", 80]):
        ws.append(r)
    ws2 = wb.create_sheet("Empty")
    ws2.append(["only a header"])
    b = io.BytesIO()
    wb.save(b)
    sets = D.parse("book.xlsx", b.getvalue(), set())
    assert len(sets) == 1 and sets[0]["name"] == "book_sales" and [r["sales"] for r in sets[0]["rows"]] == [120.5, 80]


def test_mixed_units_stay_text_and_limits():
    ds = D.paste("k,v\na,12%\nb,RM 3\n", "m", set())[0]
    assert next(c for c in ds["columns"] if c["key"] == "v")["type"] == "text"
    with pytest.raises(D.DataInputError):
        D.paste("only\n1\n2\n", "one", set())


def test_prompt_shows_profile_and_rows():
    text = D.for_prompt([wh()])
    assert "Dataset `warehouses_nov`" in text and "capacity_kg: number" in text and "WH-D,120000,31000,25.8,East" in text


# ---------------------------------------------------------------- figure guard

def test_guard_traces_cells_totals_and_ratios_and_flags_the_rest():
    sets = {"w": wh()["rows"]}
    spec = {"slides": [{"title": "WH-E at ==97.8%==; total load 294,000 kg is 65.3% of 450,000 kg capacity",
                        "message": "WH-D has 89,000 kg free, 3.8x less loaded than WH-E; North runs at 97.3%",
                        "blocks": [{"type": "callout", "text": "Move 12,345 kg to WH-D"}]}]}
    out = trace.check(spec, sets)
    assert [u["figure"] for u in out] == ["12,345"]
    assert out[0]["path"] == "blocks[0].text"


def test_guard_reads_chinese_and_skips_codes_dates_and_brief_numbers():
    sets = {"w": wh()["rows"]}
    spec = {"slides": [{"title": "WH-E负载率97.8%，RS622XKR与SKU-123于2026-11-30复核，Q3目标，第3步",
                        "message": "缺口为77,777公斤"}]}
    assert [u["figure"] for u in trace.check(spec, sets)] == ["77,777"]
    assert trace.check(spec, sets, brief="目标缺口77,777公斤") == []


def test_guard_rounding_follows_the_precision_shown():
    sets = {"s": [{"k": "a", "v": 1234567}, {"k": "b", "v": 12.43}]}
    ok = {"slides": [{"title": "1.2m, 1.23m, 12.4, 1,234,567"}]}
    bad = {"slides": [{"title": "1.3m and 12.5"}]}
    assert trace.check(ok, sets) == []
    assert [u["figure"] for u in trace.check(bad, sets)] == ["1.3m", "12.5"]


def test_guard_reads_a_unit_scale_from_the_column_name():
    """310 in burn_k_usd is 310k: the studio scale run shipped a pitch with 8 false fails on that (fictional data)."""
    sets = {"growth": [{"month": "2026-06", "mrr_k_usd": 182, "burn_k_usd": 310},
                       {"month": "2026-11", "mrr_k_usd": 309, "burn_k_usd": 276}]}
    ok = {"slides": [{"title": "Burn fell from 310k to 276k USD while MRR rose to 309,000 USD",
                      "notes": "Burn fell by 34 thousand a month."}]}
    assert trace.check(ok, sets) == []
    # a scale stated in the name never makes up a number: 311k is still untraced
    assert [u["figure"] for u in trace.check({"slides": [{"title": "Burn was 311k"}]}, sets)] == ["311k"]
    # Chinese unit words in the name: 骑行次数_万 holds ten-thousands
    zh = {"r": [{"月份": "2026-09", "骑行次数_万": 356}, {"月份": "2026-10", "骑行次数_万": 371}]}
    assert trace.check({"slides": [{"title": "十月骑行371万次，比九月多15万次"}]}, zh) == []
    # a plain column has no scale: 356k is not 356
    plain_sets = {"r": [{"m": "2026-09", "rides": 356}, {"m": "2026-10", "rides": 371}]}
    assert [u["figure"] for u in trace.check({"slides": [{"title": "Rides reached 371k"}]}, plain_sets)] == ["371k"]


def test_a_figure_from_a_scaled_column_needs_its_unit():
    """371 from 骑行次数_万 written bare reads as 371 rides (studio scale run, round 1; fictional data)."""
    zh = {"r": [{"月份": "2026-08", "骑行次数_万": 295, "故障车辆占比": 3.6, "车辆": 6000},
                {"月份": "2026-10", "骑行次数_万": 371, "故障车辆占比": 2.5, "车辆": 6000}]}
    bare = {"slides": [{"title": "十月骑行量回升到371，比八月多76",
                        "blocks": [{"type": "bullets", "items": [{"text": "八月降到295，十月增幅25.8%"}]},
                                   {"type": "chart", "chart": "column", "values": [295, 371]},
                                   {"type": "kpis", "items": [{"label": "十月骑行", "value": "371", "unit": "万次"}]}]}]}
    found = trace.units(bare, zh)
    assert [(u["path"], u["figure"], u["write"]) for u in found] == [
        ("title", "371", "371万"), ("title", "76", "76万"), ("blocks[0].items[0].text", "295", "295万"),
        ("blocks[1].values[0]", "295", "295万"), ("blocks[1].values[1]", "371", "371万")]
    # the guard passes all of them (they are in the data); only the unit is missing
    assert trace.check(bare, zh) == []
    # with the unit, a unit named in the sentence, a share, a figure another column gives, the brief's own number
    ok = {"slides": [{"title": "十月骑行371万次，比八月多76万次"}, {"title": "骑行量（万次）：十月371"},
                     {"title": "故障车辆占比从3.6降到2.5"}, {"title": "投放6000辆车"}, {"title": "八月是295"}]}
    assert trace.units(ok, zh, brief="八月是295") == []
    assert [u["figure"] for u in trace.units({"slides": [{"title": "八月是295"}]}, zh, brief="八月骑行295万次")] == ["295"]
    # English: burn_k_usd 310 written "310" in a sentence
    en = {"g": [{"month": "2026-06", "burn_k_usd": 310}, {"month": "2026-11", "burn_k_usd": 276}]}
    assert [u["write"] for u in trace.units({"slides": [{"message": "Burn fell from 310 to 276 a month"}]}, en)] == ["310k", "276k"]
    assert trace.units({"slides": [{"message": "Burn fell from 310k to 276k a month"}]}, en) == []
    # KPI and chart carry the unit in their own field: a proved 371 with unit 次 is still the wrong unit
    wrong = {"slides": [{"blocks": [
        {"type": "kpis", "items": [{"label": "十月骑行", "value": "371", "unit": "次"}]},
        {"type": "chart", "chart": "column", "values": [295, 371], "unit": "次"}]}]}
    got = {(u["path"], u["figure"], u["write"]) for u in trace.units(wrong, zh)}
    assert ("blocks[0].items[0].value", "371", "371万") in got
    assert ("blocks[1].values[1]", "371", "371万") in got
    right = {"slides": [{"blocks": [
        {"type": "kpis", "items": [{"label": "十月骑行", "value": "371", "unit": "万次"}]},
        {"type": "chart", "chart": "column", "values": [295, 371], "unit": "万次"}]}]}
    assert trace.units(right, zh) == []
    # a letter inside another word is not the scale: "week" and "ok" do not name burn_k
    trap = {"slides": [{"blocks": [
        {"type": "kpis", "items": [{"label": "Burn this week", "value": "310", "unit": "ok"}]},
        {"type": "chart", "chart": "column", "values": [310, 276], "unit": "k"}]}]}
    trapped = {(u["path"], u["figure"]) for u in trace.units(trap, en)}
    assert ("blocks[0].items[0].value", "310") in trapped
    assert ("blocks[1].values[0]", "310") not in trapped
    # a text block already flagged in prose is not reported twice
    twice = trace.units({"slides": [{"blocks": [{"type": "text", "text": "十月骑行371", "unit": "次"}]}]}, zh)
    assert [(u["path"], u["figure"]) for u in twice] == [("blocks[0].text", "371")]


def test_a_slide_far_over_gets_a_plan_not_only_word_trims():
    """The scale run's stacked page (chart, table, steps, callout) stayed 116px over after two rounds of trims."""
    from deck_engine import skills
    spec = {"slides": [{"blocks": [
        {"type": "chart", "chart": "hbar", "categories": ["A", "B", "C", "D"], "values": [5.2, 4.6, 2.9, 2.1]},
        {"type": "table", "columns": [{"key": k} for k in "abcdef"], "rows": [{"a": 1}] * 4},
        {"type": "bullets", "style": "steps", "items": ["one", "two", "three"]},
        {"type": "callout", "text": "So what (example)"}]}]}
    rep = {"slides": [{"i": 0, "issues": [
        {"rule": "overflow", "severity": "fail", "msg": "blocks[1] table panel body overflows by 88px"},
        {"rule": "overflow", "severity": "fail", "msg": "blocks[2] bullets list overflows by 28px"}]}]}
    plan = skills.overflow_plan(rep, spec)
    assert len(plan) == 1 and "116px" in plan[0]
    assert "drop blocks[2] (bullets x3)" in plan[0] and "table in blocks[1] to 4 columns" in plan[0]
    assert skills.repair_notes(rep, spec=spec)[0] == plan[0]          # the plan leads the repair lines
    # a few pixels over is a word trim, and without the spec there is no plan
    small = {"slides": [{"i": 0, "issues": [{"rule": "overflow", "severity": "fail", "msg": "blocks[2] bullets list overflows by 12px"}]}]}
    assert skills.overflow_plan(small, spec) == [] and skills.repair_notes(rep)[0].startswith("fail slide 1 (overflow)")


def test_unit_findings_fail_the_build_and_go_back_for_repair():
    rep = {"slides": [{"i": 0, "issues": []}], "fails": 0, "ok": True}
    u = {"slide": 0, "path": "title", "figure": "371", "column": "骑行次数_万", "scale": "万", "write": "371万", "rule": "unit"}
    build.add_untraced(rep, [u])
    assert rep["fails"] == 1 and not rep["ok"]
    assert rep["slides"][0]["issues"][0]["rule"] == "unit" and "write 371万" in rep["slides"][0]["issues"][0]["msg"]
    lines = build.repair_lines({"stage": "checked", "report": rep, "untraced": [u], "leaks": []})
    assert any(x.startswith("fail slide 1 (unit)") and "write 371万" in x for x in lines), lines


# ---------------------------------------------------------------- binding

def test_bind_uploads_by_name_and_derived_sets():
    ds = wh()
    spec = {"kind": "deck", "meta": {"title": "t"},
            "data": {"by_region": {"from": "upload", "upload": ds["name"], "group_by": "region",
                                   "agg": {"load_kg": "sum:load_kg", "capacity_kg": "sum:capacity_kg"},
                                   "derive_after": {"util": "pct:load_kg:capacity_kg"}, "sort": "-util"}},
            "slides": [{"layout": "auto", "title": "{{by_region.region}} runs at {{by_region.util:.1f}}%",
                        "blocks": [{"type": "chart", "chart": "column", "data": ds["name"], "x": "warehouse", "y": ["load_pct"]}]}]}
    bound, sets, prov = build.bind(spec, [ds])
    assert bound["slides"][0]["title"] == "North runs at 97.3%"
    assert bound["slides"][0]["blocks"][0]["values"] == [97.8, 96.7, 72, 56.3, 25.8]
    assert "data" not in bound and set(sets) == {"by_region", ds["name"]}
    assert {p["name"]: p["origin"] for p in prov} == {"by_region": f"derived from {ds['name']}", ds["name"]: "upload:Warehouses Nov.csv"}
    assert trace.check(bound, sets) == []


def test_bind_refuses_typed_rows_and_other_sources():
    ds = wh()
    for bad in ({"from": "rows", "rows": [{"a": 1}]}, {"from": "dms", "table": "x"}, {"from": "upload", "upload": "nope"},
                {"from": "upload", "upload": ds["name"], "url": "http://x"}):
        with pytest.raises(sources.DataError):
            build.bind({"kind": "deck", "data": {"x": bad}, "slides": []}, [ds])


# ---------------------------------------------------------------- the loop, with a stand-in model

def _deck(title, extra_text):
    return {"kind": "deck", "meta": {"title": "Warehouses (example data)", "lang": "en", "source": "Example data, not real"},
            "style": {"pack": "consult"},
            "data": {"top": {"from": "upload", "upload": "warehouses_nov", "sort": "-load_pct", "top": 5}},
            "slides": [
                {"layout": "cover", "title": "Two warehouses are nearly full", "subtitle": "Example data"},
                {"layout": "auto", "kicker": "01 Load", "title": title, "source": "Example data, not real",
                 "message": extra_text,
                 "blocks": [{"type": "chart", "chart": "hbar", "data": "top", "x": "warehouse", "y": ["load_pct"], "unit": "%",
                             "title": "Load, %", "highlight": [0, 1]},
                            {"type": "table", "data": "top", "columns": [{"key": "warehouse", "label": "Warehouse"},
                                                                         {"key": "load_kg", "label": "Load (kg)", "format": "num", "decimals": 0}]}]},
                {"layout": "closing", "title": "Approve moving stock from WH-E and WH-C to WH-D",
                 "items": [{"title": "Move stock to WH-D", "text": "WH-D has 89,000 kg free", "owner": "Operations", "date": "This month"}]}]}


def test_design_sends_untraced_figures_back_and_takes_the_fix(monkeypatch):
    calls = []
    replies = [json.dumps(_deck("WH-E runs at {{top.load_pct}}%, WH-D at 25.8%", "Freeing 88.8% of WH-E needs a move")),
               json.dumps(_deck("WH-E runs at {{top.load_pct}}%, WH-D at 25.8%", "WH-D has 89,000 kg free"))]

    def ask(system, user, **kw):
        calls.append(user)
        return replies[len(calls) - 1], {"model": "stand-in", "input_tokens": 1, "output_tokens": 1}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    res = build.design({"brief": "Which warehouses are full? (example data)", "pack": "consult"}, [wh()], None)
    assert len(calls) == 2 and res["rounds"] == 1
    assert "88.8" in calls[1] and "untraced" in calls[1]
    assert res["untraced"] == [] and res["report"]["fails"] == 0
    assert res["bound"]["slides"][1]["title"] == "WH-E runs at 97.8%, WH-D at 25.8%"


def test_no_key_lays_out_the_data(monkeypatch):
    monkeypatch.setattr(model, "available", lambda: False)
    res = build.design({"brief": "Warehouse load (example data)", "source": "Example data, not real"}, [wh()], None)
    kinds = [b["type"] for s in res["bound"]["slides"] for b in s.get("blocks") or []]
    assert "chart" in kinds and "table" in kinds and res["report"]["fails"] == 0 and res["untraced"] == []


def test_model_call_against_a_local_stub(monkeypatch):
    """HTTP call to a stub on 127.0.0.1: OpenVault path, role name, no model field."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    seen = []

    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append({"path": self.path, "body": body, "auth": self.headers.get("Authorization") or ""})
            data = json.dumps({
                "choices": [{"message": {"role": "assistant", "content": '{"title": "ok"}'}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 7,
                          "prompt_tokens_details": {"cached_tokens": 9}},
            }).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.delenv("DECK_STUDIO_CURSOR", raising=False)
        monkeypatch.setenv("OPENVAULT_KEY", "test-key-for-local-stub")
        monkeypatch.setenv("OPENVAULT_URL", f"http://127.0.0.1:{srv.server_port}")
        chars = []
        text, usage = model.ask("SYSTEM", "USER", max_tokens=1000, progress=chars.append)
        schema = {"type": "object", "additionalProperties": False, "required": ["title"],
                  "properties": {"title": {"type": "string"}}}
        model.ask("SYSTEM", [{"type": "text", "text": "USER"}], model="ontology", effort="low", schema=schema)
    finally:
        srv.shutdown()
    assert model.json_from(text) == {"title": "ok"} and chars and usage["output_tokens"] == 7
    assert usage["cache_read_tokens"] == 9 and usage["role"] == model.MODEL
    assert len(seen) == 2
    first, second = seen
    for s in (first, second):
        b = s["body"]
        assert s["path"] == "/v1/chat/completions"
        assert "model" not in b
        assert b["role"] in model.provider.OV_ROLES
        assert b["messages"][0] == {"role": "system", "content": "SYSTEM"}
        assert s["auth"].startswith("Bearer ") and "test-key-for-local-stub" in s["auth"]
    assert first["body"]["role"] == model.MODEL
    assert second["body"]["role"] == "ontology"
    assert second["body"]["response_format"]["type"] == "json_schema"


def test_model_reply_json_extraction():
    assert model.json_from('```json\n{"a": 1}\n```') == {"a": 1}
    assert model.json_from('Here it is: {"a": {"b": 2}} done') == {"a": {"b": 2}}
    with pytest.raises(model.ModelError):
        model.json_from("no json here")


# ---------------------------------------------------------------- HTTP

def test_http_flow(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    saved = dict(sources.POLICY)
    try:
        c = TestClient(studio.create_app())
        assert c.get("/").status_code == 200
        info = c.get("/api/info").json()
        assert info["model"]["available"] is False and "huawei-red" in {p["name"] for p in info["packs"]}
        whole = json.dumps(info).lower()
        assert "api_key" not in whole and "sk-ant" not in whole and "secret" not in whole
        assert "key" not in json.dumps({k: v for k, v in info.items() if k != "formats"}).lower().replace("model", "")
        pid = c.post("/api/projects").json()["id"]
        r = c.post(f"/api/projects/{pid}/data", json={"filename": "w.csv", "b64": base64.b64encode(CSV).decode()})
        assert r.status_code == 200 and r.json()["added"][0]["rows"] == 5
        assert c.post(f"/api/projects/{pid}/data", json={"filename": "x.csv", "b64": base64.b64encode(b"one\n1\n").decode()}).status_code == 422
        c.put(f"/api/projects/{pid}/brief", json={"brief": "Warehouse load (example data)", "source": "Example data, not real"})
        job = c.post(f"/api/projects/{pid}/design", json={"best_of": 0}).json()["job"]
        for _ in range(240):
            j = c.get(f"/api/jobs/{job}").json()
            if j["status"] != "running":
                break
            time.sleep(0.5)
        assert j["status"] == "done", j
        did = j["result"]["deck"]
        d = c.get(f"/api/decks/{did}").json()
        assert d["fails"] == 0 and len(d["slides"]) >= 3 and "deck.pptx" in d["files"]
        assert c.get(f"/api/decks/{did}/slide/1.png").headers["content-type"] == "image/png"
        pptx = c.get(f"/api/decks/{did}/file/deck.pptx")
        assert pptx.status_code == 200 and pptx.content[:2] == b"PK"
        assert c.get(f"/api/decks/{did}/file/..%2Fmeta.json").status_code == 404
        assert c.get("/api/projects/../etc").status_code == 404
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)


# ---------------------------------------------------------------- no-model reading (insight.py)

def test_dot_decimals_are_numbers_and_dot_months_are_dates():
    ds = D.paste("k,v,m\na,832.5,2026.01\nb,1511.5,2026.02\n", "x", set())[0]
    assert {c["key"]: c["type"] for c in ds["columns"]} == {"k": "text", "v": "number", "m": "date"}
    assert [r["v"] for r in ds["rows"]] == [832.5, 1511.5]


def test_reading_keeps_time_in_order_and_headlines_trace():
    from deck_engine.studio import insight
    ds = D.paste("month,revenue,cost\n2026-03,128,85\n2026-01,120,80\n2026-02,135,82\n2026-04,150,90\n", "m", set())[0]
    r = insight.read(ds)
    assert r["kind"] == "time" and [x["month"] for x in r["chart"]["rows"]] == ["2026-01", "2026-02", "2026-03", "2026-04"]
    assert r["title"] == "Revenue rose 25.0% from 2026-01 to 2026-04"
    spec = {"slides": [{"title": r["title"], "message": r["message"], "blocks": [{"type": "kpis", "items": r["kpis"]}]}]}
    assert trace.check(spec, {"m": ds["rows"]}) == []


def test_reading_ranks_groups_and_compares_plan():
    from deck_engine.studio import insight
    rank = insight.read(wh())
    assert rank["kind"] == "rank" and rank["chart"]["rows"][0]["warehouse"] == "WH-E" and rank["chart"]["series"] == ["load_kg"]
    assert rank["title"].startswith("WH-E leads load with 88,000 kg, 29.9% of the total")
    grp = D.paste("region,sales\nNorth,10\nNorth,30\nSouth,15\nEast,5\n", "g", set())[0]
    g = insight.read(grp)
    assert g["kind"] == "group" and g["title"].startswith("North accounts for 66.7% of sales")
    orders = D.paste("order_id,region,amount\n" + "".join(f"O-{i},{'North' if i % 3 else 'South'},{i}\n" for i in range(40)), "o", set())[0]
    assert insight.read(orders)["kind"] == "group"          # 40 order IDs are summed by region, not ranked one by one
    plan = D.paste("line,budget,actual\nProduct,3200,3050\nServices,1000,1065\nOther,500,480\n", "p", set())[0]
    p = insight.read(plan)
    assert p["kind"] == "pair" and p["title"].startswith("Actual came in 2.2% below budget: 4,595 against 4,700")
    for res, ds in ((rank, wh()), (g, grp), (p, plan)):
        spec = {"slides": [{"title": res["title"], "message": res["message"], "blocks": [{"type": "kpis", "items": res["kpis"]},
                                                                                         {"type": "table", "rows": res["rows"]}]}]}
        assert trace.check(spec, {"x": ds["rows"]}) == [], res["title"]


def test_rates_are_never_summed():
    from deck_engine.studio import insight
    ds = D.paste("site,otif_pct\nA,95.6\nB,94.9\nC,83.2\n", "s", set())[0]
    r = insight.read(ds)
    assert r["kind"] == "rank" and "total" not in r["title"] and all("Total" not in k["label"] for k in r["kpis"])


def test_no_key_deck_has_claims_not_file_names(monkeypatch):
    monkeypatch.setattr(model, "available", lambda: False)
    months = D.paste("month,revenue\n2026-01,120\n2026-02,135\n2026-03,128\n", "monthly.csv", {"warehouses_nov"})[0]
    plan = build.outline({"brief": "Load and revenue (example data)"}, [wh(), months])[0]
    titles = [s["title"] for s in plan["slides"]]
    assert "WH-E leads load with 88,000 kg, 29.9% of the total" in titles and not any(t.endswith(".csv") for t in titles)
    res = build.design({"brief": "Load and revenue (example data)", "source": "Example data, not real"}, [wh(), months], plan)
    assert res["report"]["fails"] == 0 and res["untraced"] == []
    kinds = {b["type"] for s in res["bound"]["slides"] for b in s.get("blocks") or []}
    assert {"kpis", "chart", "table"} <= kinds


# ---------------------------------------------------------------- templates

def test_template_catalog_is_fictional_and_complete():
    from deck_engine.studio import templates
    cat = templates.catalog()
    assert {t["dept"] for t in cat} == {"Finance", "Sales", "Operations", "HR", "Product"}
    for t in cat:
        assert t["slides"] >= 6 and t["datasets"] and all("fictional" in d.lower() for d in t["datasets"])
        tpl = templates._load(t["id"])
        assert "not real" in tpl["source"].lower() and "fictional" in tpl["brief"].lower()


@pytest.mark.parametrize("tid", ["finance-month-end", "sales-pipeline", "ops-weekly", "hr-attrition", "product-roadmap"])
def test_each_template_builds_a_governed_deck_with_no_model(tid, monkeypatch):
    from deck_engine.studio import templates
    monkeypatch.setattr(model, "available", lambda: False)
    t = templates.instantiate(tid)
    res = build.design({**t["brief"], **t["style"]}, t["datasets"], t["outline"], recipe=t["recipe"])
    assert res["untraced"] == [], res["untraced"]
    assert res["report"]["fails"] == 0, [(s["i"] + 1, x["msg"]) for s in res["report"]["slides"] for x in s["issues"] if x["severity"] == "fail"]
    assert res["notes"] == [] and len(res["bound"]["slides"]) == len(t["recipe"]["spec"]["slides"])
    assert all(r.get("ref") is not None for r in t["outline"]["slides"]) and "{{" not in json.dumps(t["outline"])


def test_template_follows_the_storyline_and_guards_edits(monkeypatch):
    from deck_engine.studio import templates
    monkeypatch.setattr(model, "available", lambda: False)
    t = templates.instantiate("ops-weekly")
    ol = t["outline"]
    ol["slides"] = [ol["slides"][0], ol["slides"][3], ol["slides"][1]]          # reorder and cut
    ol["slides"][1] = {**ol["slides"][1], "title": "Site C runs at 83.2% OTIF"}  # a rewrite that traces
    ol["slides"].append({"title": "What we will not do", "layout": "auto", "message": "", "evidence": ""})
    spec, notes = build.recipe_spec(t["recipe"], ol, {**t["brief"], **t["style"]}, t["datasets"])
    assert [s["layout"] for s in spec["slides"]] == ["cover", "auto", "dashboard", "section"]
    assert spec["slides"][1]["title"] == "Site C runs at 83.2% OTIF" and "{{" in spec["slides"][2]["title"]
    assert notes and "section page" in notes[0]
    ol["slides"][1]["title"] = "Site C runs at 83.47% OTIF"                       # a figure the data does not have
    res = build.design({**t["brief"], **t["style"]}, t["datasets"], ol, recipe=t["recipe"])
    assert [u["figure"] for u in res["untraced"]] == ["83.47"] and res["report"]["fails"] >= 1


def test_edit_in_place_paths_and_guard():
    from deck_engine.studio import templates
    t = templates.instantiate("finance-month-end")
    spec = t["recipe"]["spec"]
    bound = templates.resolve(spec, t["datasets"])
    fields = build.text_fields(spec["slides"][1], bound["slides"][1])
    paths = {f["path"]: f for f in fields}
    assert {"title", "message", "blocks[3].text", "blocks[0].items[0].label"} <= set(paths)
    assert paths["title"]["value"].startswith("EBITDA beat budget by ==20==") and paths["blocks[3].text"]["where"] == "Block 4 (callout)"
    new, changed = build.edit_slide(spec, bound, 1, [{"path": "blocks[3].text", "value": "Hold the run rate."},
                                                      {"path": "title", "value": paths["title"]["value"]}])
    assert changed == ["blocks[3].text"] and "{{" in new["slides"][1]["title"]   # untouched text keeps its references
    with pytest.raises(build.BuildError):
        build.edit_slide(spec, bound, 1, [{"path": "blocks[1].data", "value": "x"}])
    with pytest.raises(build.BuildError):
        build.edit_slide(spec, bound, 9, [{"path": "title", "value": "x"}])


def test_http_template_quick_deck_and_edit(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: True)          # a key is set ...
    monkeypatch.setattr(model, "ask", lambda *a, **k: pytest.fail("layout mode and templates must not call the model"))
    saved = dict(sources.POLICY)

    def wait(c, job):
        for _ in range(240):
            j = c.get(f"/api/jobs/{job}").json()
            if j["status"] != "running":
                return j
            time.sleep(0.5)
        raise AssertionError("job did not finish")
    try:
        c = TestClient(studio.create_app())
        assert [t["id"] for t in c.get("/api/templates").json()][0] == "finance-month-end"
        assert c.post("/api/templates/nope", json={}).status_code == 404
        r = c.post("/api/templates/hr-attrition", json={"generate": True}).json()
        j = wait(c, r["job"])
        assert j["status"] == "done", j
        did = j["result"]["deck"]
        d = c.get(f"/api/decks/{did}").json()
        assert d["fails"] == 0 and d["label"] == "From the template" and len(d["slides"]) == 7
        p = c.get(f"/api/projects/{r['id']}").json()
        assert p["template"] == "hr-attrition" and p["datasets"][0]["headline"] and p["outline"]["slides"][1]["ref"] == 1
        # the storyline keeps its template ties through a save
        c.put(f"/api/projects/{r['id']}/outline", json=p["outline"])
        assert c.get(f"/api/projects/{r['id']}").json()["outline"]["slides"][1]["ref"] == 1
        # quick layout of a project with a key: no model call
        pid = c.post("/api/projects").json()["id"]
        c.post(f"/api/projects/{pid}/data", json={"filename": "w.csv", "b64": base64.b64encode(CSV).decode()})
        q = wait(c, c.post(f"/api/projects/{pid}/design", json={"best_of": 0, "mode": "layout"}).json()["job"])
        assert q["status"] == "done" and c.get(f"/api/decks/{q['result']['deck']}").json()["fails"] == 0
        assert c.post(f"/api/projects/{pid}/design", json={"mode": "other"}).status_code == 422
        # edit in place: a traced figure ships, an untraced one fails the guard
        fields = c.get(f"/api/decks/{did}/text/1").json()["fields"]
        assert any(f["path"] == "title" for f in fields)
        ok = wait(c, c.post(f"/api/decks/{did}/edit", json={"slide": 1, "edits": [{"path": "message", "value": "Headcount grew by 48 to 1,212."}]}).json()["job"])
        assert ok["status"] == "done"
        e1 = c.get(f"/api/decks/{ok['result']['deck']}").json()
        assert e1["fails"] == 0 and e1["label"] == "Edited slide 2" and e1["parent"] == did
        bad = wait(c, c.post(f"/api/decks/{did}/edit", json={"slide": 1, "edits": [{"path": "message", "value": "Headcount grew by 9,431 to 1,212."}]}).json()["job"])
        e2 = c.get(f"/api/decks/{bad['result']['deck']}").json()
        assert e2["fails"] == 1 and [u["figure"] for u in e2["untraced"]] == ["9,431"]
        nope = wait(c, c.post(f"/api/decks/{did}/edit", json={"slide": 1, "edits": [{"path": "blocks[1].data", "value": "x"}]}).json()["job"])
        assert nope["status"] == "error" and "not an editable" in nope["error"]
        assert c.post(f"/api/decks/{did}/edit", json={"slide": 40, "edits": [{"path": "title", "value": "x"}]}).status_code == 404
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)


def test_engine_reads_a_bound_total_row_in_numeric_columns():
    from deck_engine import engine
    spec = {"kind": "deck", "meta": {"lang": "en"}, "style": {"pack": "consult"}, "slides": [{"layout": "table", "title": "Opex came in 75 under budget",
            "source": "Example data", "blocks": [{"type": "table", "columns": [{"key": "l", "label": "Line"}, {"key": "v", "label": "Var", "format": "delta", "unit": ""},
                                                                           {"key": "b", "label": "Bar", "format": "bar"}],
                                                 "rows": [{"l": "a", "v": -58, "b": 3}, {"l": "b", "v": 21, "b": 5}],
                                                 "total": {"l": "Total", "v": "-37", "b": "8", "x": "n/a"}}]}]}
    rep = engine.render(spec, formats=("html",))["report"]
    assert rep["fails"] == 0


def test_a_text_register_stays_a_table_and_a_form_does_not():
    """A task register is all text (owners, dates, "41 cases", "0%") but every column is named and
    every cell filled: it stays a table the model can bind. A form with blank headers is a grid."""
    reg = ("priority,task,now,target,owner,due,status\n"
           "P0,Roaming fix,41 cases,10 cases,Team C,2027-06-30,open\n"
           "P1,Baseline check,60%,100%,Team A,2027-04-30,open\n"
           "P2,Spares board,none,live,Team B,2027-06-30,not started\n")      # example data, not real
    ds = D.paste(reg, "tasks", set())[0]
    assert not ds.get("grid") and [c["key"] for c in ds["columns"]][4:6] == ["owner", "due"]
    form = ",,,,,,\nName:,A. Example,,,,,\n,,,Date:,2026-12-01,,\nItem,,,,,,Note\n"
    assert D.paste(form, "form", set())[0].get("grid")


def test_design_deals_a_page_plan_into_the_writer_prompt_and_applies_its_chrome(monkeypatch):
    from deck_engine.studio import pages
    seen = []

    def ask(system, user, **kw):
        seen.append(system)
        return json.dumps(_deck("WH-E runs at {{top.load_pct}}%", "WH-D has 89,000 kg free")), {"model": "stand-in", "input_tokens": 1, "output_tokens": 1}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    plan = {"title": "Warehouses", "slides": [
        {"layout": "cover", "title": "Two warehouses are nearly full", "message": "", "evidence": ""},
        {"layout": "auto", "kicker": "01", "title": "WH-E runs at {{top.load_pct}}%", "message": "", "evidence": "warehouses_nov"},
        {"layout": "closing", "title": "Approve moving stock", "message": "", "evidence": ""}]}
    opts = {"brief": "Which warehouses are full? (example data)", "pack": "consult", "seed": 3}
    res = build.design(opts, [wh()], plan)
    assert "## Page plan" in seen[0] and opts["_pages"][1]["archetype"] in seen[0]
    row = opts["_pages"][1]
    slide = res["spec"]["slides"][1]
    assert row["message"] or "message" not in slide
    assert row["band"] or not any(b["type"] == "callout" for b in slide["blocks"])
