"""Dense mode: code-built exhibits, authored recipes, box retry, complete icons. Fictional notes only."""
from __future__ import annotations

import json
import re
from pathlib import Path

from deck_engine.studio import dense_mode as D
from deck_engine.studio import pagewise as P
from deck_engine.visuals import SHAPES

ROOT = Path(__file__).resolve().parents[1]
COLD = (ROOT / "tests" / "fixtures" / "fictional-coldchain.md").read_text("utf-8")
CLINIC = (ROOT / "tests" / "fixtures" / "fictional-clinic.md").read_text("utf-8")
EN = """# North Pier 2026 review (fictional example data, not real)

Calls 120, 2025 90, target 110.
Wait 8 minutes, 2025 14 minutes, target 9 minutes.
Score 4.6, 2025 4.1.

## Monthly calls
| Month | Calls | Wait |
|---|---|---|
| Jan | 18 | 12 |
| Feb | 19 | 11 |
| Mar | 21 | 9 |
| Apr | 20 | 8 |
| May | 22 | 7 |
| Jun | 20 | 6 |

## Two desks
| Desk | Calls | Score |
|---|---|---|
| East | 70 | 4.8 |
| West | 50 | 4.3 |

## Next
- Q3: hire 2 agents, owner: desk lead, due 2026-09-30.
- Q4: open a third window, owner: ops, due 2026-12-15.
"""


def _inv(text, name="n.md"):
    return D.read([(name, text)])


def _ms(inv):
    return D.metrics_code(inv)


def _ex(inv, ms, lang="zh"):
    return D.exhibits(inv, ms, lang)


def _quiet_preview(spec, shots=None):
    n = len(spec.get("slides") or [])
    return {"report": {"fails": 0, "warns": 0, "score": 99, "slides": [{"i": i, "score": 99, "issues": []} for i in range(n)]}}


def _stub(asked=None):
    asked = [] if asked is None else asked

    def ask(system, prompt, need=""):
        asked.append((need, system, prompt))
        if need == "metrics":
            return {"metrics": []}
        if need == "pages":
            return {}
        if need == "items":
            return {"title": prompt[:40], "items": []}
        lines = re.findall(r"(L\d+)\s+(.+)", prompt)
        mids = re.findall(r"\b(M\d+)\b", prompt)
        cards = []
        for lid, ln in lines[:4]:
            cards.append({"line": lid, "title": ln[:12], "text": ln, "points": [q for q in re.split(r"[，,；;。]", ln) if q.strip()][:3], "icon": "flag"})
        return {
            "title": (lines[0][1][:28] if lines else "Overview"),
            "subtitle": "2026",
            "message": (lines[0][1] if lines else "The notes of this page.")[:90],
            "kpis": [{"m": m, "foot": "base", "icon": "chart-bar"} for m in mids[:5]],
            "cards": cards,
            "notes": [{"title": "note", "text": ln, "icon": "info"} for _, ln in lines[:3]],
            "exhibits": [],
            "takeaway": (lines[-1][1] if lines else "")[:50],
            "steps": [],
            "rows": [],
        }

    return ask, asked


def _write(text, lang="zh", pages=12, asked=None, monkeypatch=None):
    ask, got = _stub(asked)
    if monkeypatch is not None:
        monkeypatch.setattr(D.engine, "preview", _quiet_preview)
    return D.write([( "notes.md", text)], "make a dense review", ask, lang, pages, seed=3, log=lambda t: None), got


# ------------------------------------------------------------------ exhibits


def test_table_cells_are_filled():
    inv = _inv(COLD)
    tabs = [e["block"] for e in _ex(inv, _ms(inv)).values() if e["kind"] == "table"]
    assert tabs
    for t in tabs:
        keys = [c["key"] for c in t["columns"]]
        assert keys and t["rows"]
        for r in t["rows"]:
            assert any(r.get(k) not in (None, "") for k in keys)


def test_every_chart_value_comes_from_an_exhibit(monkeypatch):
    r, _ = _write(COLD, monkeypatch=monkeypatch)
    inv = _inv(COLD)
    known = set()
    for e in _ex(inv, _ms(inv)).values():
        b = e["block"]
        if b.get("type") != "chart":
            continue
        if b.get("values"):
            known.add(tuple(b["values"]))
        for s in b.get("series") or []:
            known.add((s.get("name"), tuple(s.get("values") or [])))
    charts = [b for s in r["spec"]["slides"] for b in s.get("blocks") or [] if b.get("type") == "chart"]
    assert charts and known
    for b in charts:
        if b.get("values"):
            assert tuple(b["values"]) in known
        for s in b.get("series") or []:
            assert (s.get("name"), tuple(s.get("values") or [])) in known


def test_english_notes_fill_tables_too():
    inv = _inv(EN, "en.md")
    tabs = [e["block"] for e in _ex(inv, _ms(inv), "en").values() if e["kind"] == "table"]
    assert tabs and all(t["rows"] for t in tabs)


# ------------------------------------------------------------------ recipes


def test_a_recipe_is_offered_only_when_the_data_can_fill_it():
    inv = _inv(COLD)
    ms = _ms(inv)
    ranking = next(s for s in inv["secs"] if s["tables"] and not D.is_temporal(inv["tables"][s["tables"][0]]))
    p = {"secs": [ranking["id"]], "lines": list(ranking["lines"]), "form": "evidence", "title": ranking["head"]}
    got = D.held(inv, p, ms)
    assert D.fits("causes", got) and not D.fits("trend", got)
    assert D.pick_recipe(p, inv, ms, [], 1) != "trend"
    assert D.missing_needs("trend", got) == ["series2"]


def test_a_recipe_sets_the_form_assemble_lays_out():
    inv = _inv(COLD)
    ms = _ms(inv)
    ranking = next(s for s in inv["secs"] if s["tables"] and not D.is_temporal(inv["tables"][s["tables"][0]]))
    p = {"secs": [ranking["id"]], "lines": list(ranking["lines"]), "form": "evidence", "title": ranking["head"]}
    pages = D.assign_recipes([p], inv, ms, 1)
    name = pages[0].get("recipe")
    assert name in D.FORMS
    assert pages[0]["form"] == D.RECIPE_FORM[name]
    assert not hasattr(D, "learn") and not hasattr(D, "load_taste")


def test_every_section_and_table_gets_a_page(monkeypatch):
    r, _ = _write(COLD, pages=12, monkeypatch=monkeypatch)
    inv = _inv(COLD)
    used = {s for p in r["plan"]["pages"] for s in p["secs"]}
    intro = {s["id"] for s in inv["secs"][:1] if not s["head"] and not s["tables"] and len(s["lines"]) <= 2}
    assert {s["id"] for s in inv["secs"]} - intro <= used
    shown = r["report"]["dense_mode"]["tables_shown"]
    assert shown == len(inv["tables"])


def test_write_page_keeps_shared_metrics_unchanged():
    inv = _inv(COLD)
    ms = _ms(inv)
    ex = _ex(inv, ms)
    M = {m["id"]: m for m in ms}
    before = dict(M)
    ranking = next(s for s in inv["secs"] if s["tables"])
    p = {"chapter": "x", "title": ranking["head"], "secs": [ranking["id"]], "lines": list(ranking["lines"]),
         "exhibits": list(ranking["exhibits"][:1]), "form": "evidence", "recipe": "ranking"}
    ask, _ = _stub()
    D.write_page(p, inv, ex, M, "zh", ask, "deck", 0)
    assert M == before
    assert any(mid.startswith(ranking["tables"][0] + ".") for mid in p["_mids"])


# ------------------------------------------------------------------ writer contract / faults


def test_retry_sends_back_only_the_wrong_boxes(monkeypatch):
    asked = []
    inv = _inv(COLD)
    ms = _ms(inv)
    ex = _ex(inv, ms)
    M = {m["id"]: m for m in ms}
    s = inv["secs"][1]
    p = {"chapter": "x", "title": s["head"], "secs": [s["id"]], "lines": list(s["lines"]),
         "exhibits": s["exhibits"][:1], "form": "evidence", "recipe": "causes"}

    def ask(system, prompt, need=""):
        asked.append(prompt)
        if "Wrong, change only this" in prompt:
            return {"title": "到货晚点占==38%==", "subtitle": "投诉主因", "message": "晚点与温控合计占66%。",
                    "cards": [], "kpis": [], "notes": [], "exhibits": [], "takeaway": "晚点与温控合计占66%。"}
        return {"title": "长" * 80, "subtitle": "投诉主因", "message": "晚点与温控合计占66%。",
                "cards": [], "kpis": [], "notes": [], "exhibits": [], "takeaway": ""}

    monkeypatch.setattr(D.time, "sleep", lambda *a, **k: None)
    D.write_page(p, inv, ex, M, "zh", ask, "deck", 0)
    assert any("Wrong, change only this" in q for q in asked)
    assert any("room for" in q or "title:" in q for q in asked if "Wrong, change only this" in q)


def test_no_owner_or_date_column_unless_the_notes_have_them():
    inv = _inv(COLD)
    ms = _ms(inv)
    ex = _ex(inv, ms)
    M = {m["id"]: m for m in ms}
    s = next(x for x in inv["secs"] if "仍待解决" in (x["head"] or ""))
    p = {"chapter": "x", "title": s["head"], "secs": [s["id"]], "lines": list(s["lines"]),
         "exhibits": [], "form": "issues", "recipe": "problems", "_g": None}
    a = {"title": s["head"], "rows": [
        {"item": "空驶", "detail": "华北冬季返程空驶率19%", "owner": "Invented desk", "date": "1999-01-01"},
        {"item": "夜班", "detail": "冷库夜班人员缺口14%", "owner": "Nobody", "date": "1999-01-01"},
        {"item": "充电", "detail": "充电排队平均46分钟", "owner": "Nobody", "date": "1999-01-01"},
    ]}
    p["_mids"], p["_allow"], p["_text"] = [m["id"] for m in ms if m["line"] in s["lines"]], set(), D.sec_text(inv, s)
    p["_g"] = D.Guard(p["_text"], [])
    sl = D.assemble(p, a, inv, ex, M, "zh", 0)
    tabs = [b for b in sl.get("blocks") or [] if b.get("type") == "table"]
    for t in tabs:
        keys = {c["key"] for c in t["columns"]}
        assert "o" not in keys and "t" not in keys


def test_cards_do_not_repeat_the_same_lines():
    inv = _inv(COLD)
    ms = _ms(inv)
    ex = _ex(inv, ms)
    M = {m["id"]: m for m in ms}
    s = inv["secs"][2]
    p = {"chapter": "x", "title": s["head"], "secs": [s["id"]], "lines": list(s["lines"]),
         "exhibits": [], "form": "process", "recipe": "flow"}
    same = "智能调度平台：2026年3月上线，覆盖92%的干线订单。"
    a = {"title": s["head"], "cards": [
        {"line": s["lines"][0], "title": "甲", "text": same, "points": ["覆盖92%"], "icon": "gear"},
        {"line": s["lines"][0], "title": "乙", "text": same, "points": ["覆盖92%"], "icon": "flag"},
        {"line": s["lines"][1] if len(s["lines"]) > 1 else s["lines"][0], "title": "丙", "text": "全程温控物联网", "points": ["12分钟"], "icon": "clock"},
    ]}
    p["_mids"], p["_allow"], p["_text"] = [], set(s["lines"]), D.sec_text(inv, s)
    p["_g"] = D.Guard(p["_text"] + " 92 12", ["92", "12"])
    sl = D.assemble(p, a, inv, ex, M, "zh", 0)
    cards = [b for b in sl.get("blocks") or [] if b.get("type") == "cards"]
    blobs = []
    for b in cards:
        for it in b.get("items") or []:
            blobs.append((it.get("text") or "") + "|" + "|".join(it.get("points") or []))
    assert len(blobs) == len(set(blobs)) or len(blobs) <= 1


def test_clip_does_not_tear_a_sentence():
    s = "车辆温控数据每2小时才回传一次"
    assert D.clip(s, 10) == s
    s2 = "调度靠人工电话，车辆温控数据每2小时才回传一次。"
    out = D.clip(s2, 10)
    assert out in ("调度靠人工电话", s2) or out.endswith(("。", "，"))
    assert not out.endswith("电")


def test_assemble_keeps_the_model_title():
    inv = _inv(EN, "en.md")
    ms = _ms(inv)
    ex = _ex(inv, ms, "en")
    M = {m["id"]: m for m in ms}
    s = inv["secs"][0]
    p = {"chapter": "x", "title": "ignore", "secs": [s["id"]], "lines": list(s["lines"]),
         "exhibits": [], "form": "evidence", "recipe": None}
    a = {"title": "Wait fell to 8 minutes, not a relabel"}
    p["_mids"], p["_allow"], p["_text"] = [], set(), D.sec_text(inv, s)
    p["_g"] = D.Guard(p["_text"] + " 8", ["8"])
    sl = D.assemble(p, a, inv, ex, M, "en", 0)
    assert sl["title"] == "Wait fell to 8 minutes, not a relabel"
    assert not hasattr(D, "keep_label")


def test_clip_keeps_a_figure_and_does_not_hang():
    s = "North island leads at 95.2% on time while East island trails at 88.1%"
    assert D.clip(s, 40, keep_fig=True) == s
    s2 = "Timed vehicle slots lifted vehicles booked online from 34% to 71%."
    out = D.clip(s2, 48, keep_fig=True)
    assert out == s2 or ("34" in out and "71" in out)
    assert not D.HANG.search(out)
    s3 = "The control room cut delays over 30 minutes from 22% to 9%."
    out3 = D.clip(s3, 52, keep_fig=True)
    assert out3 == s3 or not D.HANG.search(out3)
    assert "22" in out3 and "9" in out3
    s4 = "export climbed to 1,020 tonnes in August."
    assert "1,020" in D.clip(s4, 24, keep_fig=True)


def test_clip_label_cuts_at_a_word():
    assert D.clip_label("Operating cost per passenger", 24) == "Operating cost"
    assert D.clip_label("North vehicle utilisation", 22) == "North vehicle"
    assert D.clip_label("Overtime hours per worker", 20) == "Overtime hours"
    assert D.clip_label("Packed volume (next year)", 20) == "Packed volume"
    assert D.clip_label("before September", 12) == "before"


def test_series_from_uses_the_same_period_a_year_earlier():
    cats = ["2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3", "2026Q4"]
    assert D.series_from(cats) == 3
    b = D.chart_of("rev", cats, [2.5, 2.6, 2.8, 2.9, 3.0, 3.1, 3.2, 3.3], "亿元", 1, "line", "zh", delta=True)
    assert b["delta"] == {"from": 3, "to": 7}
    assert D.series_from(["Jan", "Feb", "Mar", "Apr"]) == 0


def test_thousands_commas_stay_one_figure():
    ms = _ms(_inv(COLD))
    assert any(m["label"] == "合同额" and m["value"] == 8600 for m in ms)


# ------------------------------------------------------------------ icons / pack / front page


def test_a_row_has_an_icon_on_every_item_or_on_none():
    """The house rule of pagewise: an icon that names the thing, on all of them, or numbers. No filler icon."""
    def row(*items):
        return P.slide({"title": "x", "k": 0, "blocks": [{"type": "cards", "items": [dict(x) for x in items]}]}, 0, "src")["blocks"][0]["items"]
    assert not any(x.get("icon") for x in row({"title": "Revenue grew", "text": "sales money profit"}, {"title": "qqqzzz", "text": "nnnmmm xyzzy"}))
    got = row({"title": "Revenue grew", "text": "money"}, {"title": "Delivery by truck", "text": "logistics"})
    assert all(x.get("icon") for x in got) and got[0]["icon"] != got[1]["icon"]


def test_shapes_offer_icon_on_tiles_cards_bullets_and_process():
    for f in ("tiles", "cards", "icons", "process"):
        assert '"icon"' in SHAPES[f]


def test_dense_uses_hw_report(monkeypatch):
    r, _ = _write(CLINIC, pages=10, monkeypatch=monkeypatch)
    packs = {d["pack"] for d in D.DENSE_DESIGNS}
    assert r["spec"]["style"]["pack"] in packs
    asked = D.write([("notes.md", CLINIC)], "按华为汇报做一份密排", _stub()[0], "zh", 10, seed=3, log=lambda t: None)
    assert asked["spec"]["style"]["pack"] == "hw-report"
    pack = json.loads((ROOT / "deck_engine" / "packs" / "hw-report.json").read_text("utf-8"))
    assert pack["type"]["title"] == 46 and pack["type"]["body"] == 21
    other = D.style_for(3, "make a dense review")
    assert other["pack"] == D.DENSE_DESIGNS[3]["pack"]
    assert other["variety"] is True


def test_front_page_has_a_dense_option():
    js = (ROOT / "deck_engine" / "studio" / "static" / "work.js").read_text("utf-8")
    assert "密排" in js and "b.dense" in js
    desk = (ROOT / "deck_engine" / "studio" / "work" / "desk.py").read_text("utf-8")
    assert '"dense"' in desk and "dense_mode.write" not in desk


def test_writer_is_told_the_dense_budget_and_writer_fields():
    assert "497 to 711" in D.WRITE
    for field in ("icon", "highlight", "notes", "tones"):
        assert field in D.WRITE
    example = D.WRITE.split("JSON only", 1)[-1]
    for field in ("delta", "target", "y_min", "y_max"):
        assert field not in example
    assert "only when the notes state that cause" in D.WRITE


# ------------------------------------------------------------------ cut unproved figures; no leftover-note padding


def test_an_unproved_figure_is_taken_out_and_a_wrong_chart_goes_whole():
    sl = {"title": "Revenue 12.8", "blocks": [
        {"type": "kpis", "items": [{"label": "made up", "value": "777.7", "unit": ""}]},
        {"type": "chart", "chart": "line", "categories": ["a", "b"], "values": [12.8, 888.8]},
        {"type": "chart", "chart": "line", "categories": ["a", "b"], "values": [12.8, 11.1]},
    ]}
    notes = "营业收入 12.8 亿元，2025 年 11.1 亿元"
    gone = D.cut(sl, D.prove_faults(sl, notes))
    text = json.dumps(sl, ensure_ascii=False)
    assert "777.7" not in text and "888.8" not in text
    assert sum(b.get("type") == "chart" for b in sl["blocks"]) == 1
    assert sl["title"] == "Revenue 12.8"
    assert any("taken out" in x for x in gone)


def test_a_zero_y_min_is_not_bound_on_a_chart():
    b = {"type": "chart", "categories": ["a", "b"], "values": [93.6, 90.3],
         "target": {"value": 25, "label": "目标 25分钟"}}
    D.bind_writer_fields(b, {"y_min": 0, "y_max": 100, "target": {"value": 0, "label": "Target 0分钟"}})
    assert "y_min" not in b and b["target"]["value"] == 25
    D.bind_writer_fields(b, {"y_min": 88})
    assert "y_min" not in b


def test_densify_does_not_restate_leftover_notes_as_bullets():
    sl = {"layout": "auto", "title": "Case", "message": "signed a contract", "blocks": [
        {"type": "cards", "items": [{"title": "A", "text": "line one of the notes"}]}
    ]}
    p = {"secs": ["S1"], "lines": ["L1", "L2"], "recipe": "case"}
    inv = {"secs": [{"id": "S1", "head": "Case", "lines": ["L1", "L2"], "tables": []}],
           "lines": {"L1": "line one of the notes", "L2": "leftover line never on the page"},
           "tables": {}}
    out = D.densify(sl, p, inv, "en", D.T["en"])
    assert "leftover line never on the page" not in json.dumps(out)


def test_a_page_with_little_data_is_merged_not_padded(monkeypatch):
    text = """# North Pier 2026 review (fictional example data, not real)

## Results
- Revenue 12.8, 2025 11.1, target 12.5.
- Margin 21.4, 2025 19.6, target 21.0.
- On time 94.2, 2025 89.5, target 95.0.

## Tiny
- Ok.

## Next
- Q3: hire 2 agents, owner: desk lead, due 2026-09-30.
- Q4: open a third window, owner: ops, due 2026-12-15.
- Q1: train staff, owner: hr, due 2026-10-01.
"""
    r, _ = _write(text, lang="en", pages=6, monkeypatch=monkeypatch)
    inv = _inv(text)
    tiny = next(s for s in inv["secs"] if s["head"] == "Tiny")
    own = [p for p in r["plan"]["pages"] if p["secs"] == [tiny["id"]]]
    assert not own
    assert any(tiny["id"] in p["secs"] for p in r["plan"]["pages"])


def test_comma_and_tab_tables_are_read_not_as_bullets():
    csv = """# North Lights Pier 2026 (fictional example data, not real)

Month,Passengers,On-time %,Wait
Jan,148,91.0,22
Feb,151,91.6,21
Mar,160,92.1,20
Dec,175,95.3,12

Route,Sailings,On-time %,Wait
North island,3,200,95.2,14
East island,2,800,88.1,19
South island,2,500,91.6,16
"""
    inv = _inv(csv)
    assert len(inv["tables"]) >= 2
    months = next(t for t in inv["tables"].values() if any(r[0] == "Dec" for r in t["rows"]))
    assert {r[0] for r in months["rows"]} >= {"Jan", "Feb", "Dec"}
    routes = next(t for t in inv["tables"].values() if any("South" in r[0] for r in t["rows"]))
    south = next(r for r in routes["rows"] if "South" in r[0])
    assert any("2,500" in c or "2500" in c.replace(",", "") for c in south)
    blob = "\n".join(inv["lines"].values())
    assert "Dec,175" not in blob and "Feb,151" not in blob
    assert not any((s.get("head") or "").startswith(("Dec", "Feb", "South", "Jan,")) for s in inv["secs"])
    tsv = "# Tsv pier (fictional example data, not real)\n\nMonth\tPassengers\tOn-time %\tWait\nJan\t148\t91.0\t22\nFeb\t151\t91.6\t21\nMar\t160\t92.1\t20\n"
    inv2 = _inv(tsv)
    assert inv2["tables"]
    assert any(r[0] == "Mar" for t in inv2["tables"].values() for r in t["rows"])
    charts = [e["block"] for e in _ex(inv, _ms(inv), "en").values() if e["kind"] == "chart"]
    assert charts


def test_write_runs_repair_and_schema_validate(monkeypatch):
    previews = []

    def preview(spec, shots=None):
        previews.append(spec)
        return _quiet_preview(spec, shots)

    real_validate = D.schema.validate
    seen = []

    def wrapped(spec):
        errs = real_validate(spec)
        seen.append(list(errs))
        return errs

    monkeypatch.setattr(D.engine, "preview", preview)
    monkeypatch.setattr(D.schema, "validate", wrapped)
    r = D.write([("notes.md", EN)], "make a dense review", _stub()[0], "en", 8, seed=3, log=lambda t: None)
    assert previews, "repair must call engine.preview"
    assert seen, "valid must call schema.validate"
    assert seen[-1] == []
    assert real_validate(r["spec"]) == []


def test_a_card_shows_the_current_value_not_the_baseline():
    inv = _inv(EN, "en.md")
    ms = _ms(inv)
    ex = _ex(inv, ms, "en")
    M = {m["id"]: m for m in ms}
    s = inv["secs"][0]
    m = next((x for x in ms if x.get("base") is not None and x["value"] != x["base"]), None)
    if m is None:
        m = D.metric("Delays over 30 minutes", 9, "%", base=22, base_label="before", better="down",
                     line=s["lines"][0], d=0)
        m["id"] = "M99"
        M[m["id"]] = m
    p = {"chapter": "x", "title": s["head"] or "Results", "secs": [s["id"]], "lines": list(s["lines"]),
         "exhibits": [], "form": "evidence", "recipe": "summary"}
    a = {"title": s["head"] or "Results", "cards": [
        {"title": "Control room delays", "value": f"{m['base']}%", "label": "before", "text": "cut delays", "points": ["cut delays"], "icon": "clock"}
    ]}
    p["_mids"], p["_allow"], p["_text"] = [m["id"]], set(), D.sec_text(inv, s)
    p["_g"] = D.Guard(p["_text"] + f" {m['value']} {m['base']}", [str(m["value"]), str(m["base"])])
    sl = D.assemble(p, a, inv, ex, M, "en", 0)
    cards = [it for b in sl.get("blocks") or [] if b.get("type") == "cards" for it in b.get("items") or []]
    blob = json.dumps(cards, ensure_ascii=False)
    assert str(int(m["value"])) in blob or D.fmt(m["value"], m["d"]) in blob


def test_a_figure_in_the_notes_is_not_cut_when_the_page_is_split():
    sl = {"title": "Wait 27", "blocks": [
        {"type": "kpis", "items": [{"label": "wait", "value": "27", "unit": "min"},
                                   {"label": "fake", "value": "777.7", "unit": ""}]},
    ]}
    page = "visits 1,200 and satisfaction 91"
    notes = D.all_text({"title": "Clinic", "lines": {"L1": page, "L8": "wait 27 minutes, same-day 88.5"}, "tables": {}})
    D.cut(sl, D.prove_faults(sl, page))
    assert "27" not in json.dumps(sl.get("blocks"))
    sl2 = {"title": "Wait 27", "blocks": [
        {"type": "kpis", "items": [{"label": "wait", "value": "27", "unit": "min"},
                                   {"label": "fake", "value": "777.7", "unit": ""}]},
    ]}
    D.cut(sl2, D.prove_faults(sl2, notes))
    blob = json.dumps(sl2, ensure_ascii=False)
    assert "27" in blob and "777.7" not in blob
    kpis = next(b for b in sl2["blocks"] if b["type"] == "kpis")
    assert all(str(it.get("value") or "").strip() for it in kpis["items"])


def test_cut_drops_the_whole_kpi_card_row_or_callout():
    sl = {"title": "A 12", "blocks": [
        {"type": "kpis", "items": [
            {"label": "ok", "value": "12", "unit": "%"},
            {"label": "gone", "value": "99", "unit": "%"},
        ]},
        {"type": "cards", "items": [{"title": "H", "value": "99", "text": "nope 99", "icon": "flag"}]},
        {"type": "table", "columns": [{"key": "k", "label": "k"}, {"key": "a", "label": "a"}],
         "rows": [{"k": "keep", "a": "12"}, {"k": "drop", "a": "99"}]},
        {"type": "callout", "label": "Takeaway", "text": "99 is made up"},
        {"type": "bullets", "items": [{"title": "投诉变化", "text": ""}]},
    ]}
    D.cut(sl, D.prove_faults(sl, "A is 12 percent"))
    blob = json.dumps(sl, ensure_ascii=False)
    assert "99" not in blob
    kpis = next(b for b in sl["blocks"] if b["type"] == "kpis")
    assert [it["value"] for it in kpis["items"]] == ["12"]
    assert not any(b.get("type") == "callout" for b in sl["blocks"])
    tabs = [b for b in sl["blocks"] if b.get("type") == "table"]
    assert tabs and all(r.get("a") not in ("", None) for r in tabs[0]["rows"])
    assert not any(b.get("type") == "cards" for b in sl["blocks"])


def test_internal_line_ids_are_not_printed():
    notes = "wait 8 minutes, 2025 14, L1 cache"
    g = D.Guard(notes, ["8", "14"], ids={"L1", "L16", "L17"}, notes=notes)
    assert "L16" not in g("see L16", 40)
    assert "L17" not in g("依据L17", 40)
    assert "L1" in D.drop_ids("L1 cache", {"L1", "L16"}, notes)
    assert "L3" in D.drop_ids("moved from L3 cache", {"L3"}, "the L3 cache is fast")
    assert "from L3" in D.drop_ids("moved from L3 cache", {"L3"}, "the L3 cache is fast")
    assert "L1" in D.LINE_ID.sub("", "L1 cache")
    assert "依据L17" not in D.LINE_ID.sub("", "招聘周期 依据L17")


def test_csv_keeps_thousands_and_needs_a_header():
    csv = """# Harbour lights (fictional example data, not real)

Route,Sailings,Passengers,On-time %,Wait
North island,3,1,020,95.2,14
East island,2,840,93.0,70
South island,2,500,91.6,61

## Next
Q3: hire 2 agents, owner: desk lead, due 2026-09-30.
Q4: open a third window, owner: ops, due 2026-12-15.
Q1: train staff, owner: hr, due 2026-10-01.
"""
    inv = _inv(csv)
    routes = next(t for t in inv["tables"].values() if any("North" in r[0] for r in t["rows"]))
    north = next(r for r in routes["rows"] if "North" in r[0])
    east = next(r for r in routes["rows"] if "East" in r[0])
    south = next(r for r in routes["rows"] if "South" in r[0])
    assert any(c.replace(",", "") == "1020" for c in north)
    assert east[1] == "2" and east[2] == "840"
    assert south[1] == "2" and south[2] == "500"
    blob = "\n".join(inv["lines"].values())
    assert "hire 2 agents" in blob
    assert not any("desk lead" in " ".join(r) for t in inv["tables"].values() for r in t["rows"])


def test_writer_metric_is_kept_and_not_reused():
    inv = _inv(EN, "en.md")
    ms = _ms(inv)
    ex = _ex(inv, ms, "en")
    M = {m["id"]: m for m in ms}
    s = inv["secs"][0]
    a, b = (ms + [None, None])[:2]
    if a is None:
        a = D.metric("Calls", 120, "", line=s["lines"][0], d=0); a["id"] = "M1"
        M[a["id"]] = a
    if b is None or b["id"] == a["id"]:
        b = D.metric("Wait", 8, "minutes", line=s["lines"][0], d=0); b["id"] = "M2"
        M[b["id"]] = b
    p = {"chapter": "x", "title": s["head"] or "R", "secs": [s["id"]], "lines": list(s["lines"]),
         "exhibits": [], "form": "evidence", "recipe": None}
    p["_mids"], p["_allow"], p["_text"] = [a["id"], b["id"]], {a["id"], b["id"]}, D.sec_text(inv, s)
    p["_g"] = D.Guard(p["_text"] + f" {a['value']} {b['value']}", [str(a["value"]), str(b["value"])])
    wr = {"title": "Results", "cards": [
        {"title": "Wait card", "m": b["id"], "text": f"wait {b['value']}", "points": [f"now {b['value']}"], "icon": "clock"},
        {"title": "Calls card", "m": a["id"], "text": f"calls {a['value']}", "points": [f"now {a['value']}"], "icon": "flag"},
        {"title": "Repeat wait", "m": b["id"], "text": "again", "points": ["again"], "icon": "star"},
    ]}
    sl = D.assemble(p, wr, inv, ex, M, "en", 0)
    cards = [it for blk in sl.get("blocks") or [] if blk.get("type") == "cards" for it in blk.get("items") or []]
    labs = [c.get("label") for c in cards if c.get("label")]
    assert labs.count(b["label"]) <= 1
    wait = next(c for c in cards if "Wait" in (c.get("title") or ""))
    assert str(int(b["value"])) in (wait.get("value") or "") or D.fmt(b["value"], b["d"]) in (wait.get("value") or "")
    assert "now" in " ".join(wait.get("points") or [])


def test_grounded_latin_uses_words_not_bigrams():
    assert not D.grounded("cause of the long wait", "the packed volume rose this year")
    assert D.grounded("wait time fell", "the wait time fell in June")
    assert D.grounded("候诊时长", "北城候诊时长偏高")


def test_writer_delta_only_on_a_time_series():
    timed = {"type": "chart", "categories": ["2025Q1", "2025Q2", "2026Q1", "2026Q2"], "values": [10, 12, 11, 14]}
    D.bind_writer_fields(timed, {"delta": {"from": 0, "to": 3}})
    assert timed["delta"] == {"from": 0, "to": 3}
    mixed = {"type": "chart", "categories": ["on time", "empty run"], "values": [95.6, 10.0]}
    D.bind_writer_fields(mixed, {"delta": {"from": 0, "to": 1}})
    assert "delta" not in mixed


def test_a_once_only_target_equal_to_the_value_is_dropped():
    inv = {"lines": {"L1": "2027 goal: packed volume 19,500 tonnes"}}
    got = D.metrics_from([{"line": "L1", "label": "packed volume", "value": "19500", "unit": "tonnes", "target": "19500"}], inv)
    assert got and got[0]["target"] is None
    inv2 = {"lines": {"L1": "packed volume 18400 tonnes, target 19500"}}
    got2 = D.metrics_from([{"line": "L1", "label": "packed volume", "value": "18400", "unit": "tonnes", "target": "19500"}], inv2)
    assert got2 and got2[0]["target"] == 19500


def test_plan_rows_take_owner_from_the_line_and_keep_every_item():
    text = """# Mill 2026 (fictional example data, not real)

## Next
- Controllers on kiln 2, owner: engineering lead, due 30 April 2027.
- Night hiring, owner: people desk, due 2027-01-15.
- Carton guards, owner: packing lead, due 2027-02-01.
- Clay stock, owner: supply, due 2026-12-20.
"""
    inv = _inv(text)
    s = next(x for x in inv["secs"] if x["head"] == "Next")
    p = {"chapter": "x", "title": "Four actions", "secs": [s["id"]], "lines": list(s["lines"]),
         "exhibits": [], "form": "plan", "recipe": "plan"}
    p["_mids"], p["_allow"], p["_text"] = [], set(), D.sec_text(inv, s)
    p["_g"] = D.Guard(p["_text"], [])
    a = {"title": "Four actions", "rows": [
        {"item": "Controllers on kiln 2", "detail": "fit new controllers", "owner": "Engineering Lead", "date": ""},
        {"item": "Night hiring", "detail": "hire for nights"},
        {"item": "Tickets sold 66,000", "detail": "not an action"},
    ]}
    sl = D.assemble(p, a, inv, {}, {}, "en", 0)
    tabs = [b for b in sl.get("blocks") or [] if b.get("type") == "table"]
    assert tabs and len(tabs[0]["rows"]) == 4
    blob = json.dumps(sl, ensure_ascii=False).lower()
    assert "engineering lead" in blob
    assert "66,000" not in blob and "66000" not in blob.replace(",", "")
    assert any(c.get("key") == "t" for c in tabs[0]["columns"])
    assert sl["title"] == "Four actions"
    assert "april" in blob


def test_clip_prefers_a_chinese_full_stop():
    s = "区域经营例会把决议闭环率由63%推至86%，空驶率同步下降。"
    out = D.clip(s, 18)
    assert "、" not in out[-1:]
    assert out == s or out.endswith("。") or out.endswith("；")
    assert "the notes" not in D._no_meta("the notes give no other cause for its gains.")
    assert "8.5" in D._no_meta("Wait fell to 8.5 minutes after the change.")


def test_split_line_keeps_thousands_and_leading_dates():
    h, body = D._split_line("Tickets sold 66,000 this season", "en")
    assert "66,000" in h or "66,000" in body
    assert h != "Tickets sold 66"
    qh, qb = D._split_line("Q1: train staff, owner: hr", "en")
    assert qh.lower() == "q1"
    mh, mb = D._split_line("7 月：补充库存周转，负责人：药库", "zh")
    assert "7" in mh and "月" in mh
    assert "补充" in mb
    o, d = D._own_date("7 月：补充库存周转，负责人：药库")
    assert "药库" in o and "7" in d
    assert D._split_line("Meet at 10:30 to review", "en")[0] != "Meet at 10"
    assert "10:30" in D._split_line("Meet at 10:30 to review", "en")[0]
    o2, d2 = D._own_date("7 月：北城补充 5 名全科医生，责任人：人力资源部。")
    assert o2 == "人力资源部"
    assert "。" not in o2
    o3, d3 = D._own_date("Q1：华北返程拼货平台上线，责任人：华北区域总经理，2027 年 3 月 31 日。")
    assert "总经理" in o3 and "。" not in o3
    assert "2027" in d3 and "31" in d3
    assert d3.strip(" 。") != "Q1"
    item, detail, _, _ = D._plan_parts("7 月：北城补充 5 名全科医生，责任人：人力资源部。", "zh")
    assert "责任人" not in item and "责任人" not in detail
    assert "人力资源部" not in item
    item2, detail2, _, dt = D._plan_parts("Q1：华北返程拼货平台上线，责任人：华北区域总经理，2027 年 3 月 31 日。", "zh")
    assert "责任人" not in item2 and "2027" not in item2
    assert "2027" in dt


def test_a_card_shows_current_when_the_writer_gives_the_change():
    inv = _inv(EN, "en.md")
    s = inv["secs"][0]
    m = D.metric("on time", 94.2, "%", base=89.5, base_label="2025", line=s["lines"][0], d=1)
    m["id"] = "M1"
    other = D.metric("later section", 3.2, "%", line="L99", d=1)
    other["id"] = "M9"
    M = {"M1": m, "M9": other}
    p = {"chapter": "x", "title": s["head"] or "R", "secs": [s["id"]], "lines": list(s["lines"]),
         "exhibits": [], "form": "evidence", "recipe": None}
    p["_mids"], p["_allow"], p["_text"] = ["M1"], {"M1", "M9"}, D.sec_text(inv, s)
    p["_g"] = D.Guard(p["_text"] + " 94.2 4.7 3.2 19", ["94.2", "4.7", "3.2", "89.5", "19"])
    wr = {"title": "Wait fell to 8 minutes, not a relabel", "cards": [
        {"title": "On time", "value": "4.7", "text": "on time rose 4.7pt", "points": ["now 94.2"],
         "foot": "the 2025 baseline was 89.5", "icon": "clock"},
        {"title": "Off page", "m": "M9", "text": "later 3.2", "points": ["3.2"], "icon": "flag"},
    ]}
    sl = D.assemble(p, wr, inv, {}, M, "en", 0)
    cards = [it for b in sl.get("blocks") or [] if b.get("type") == "cards" for it in b.get("items") or []]
    on = next(c for c in cards if "On time" in (c.get("title") or ""))
    assert "94.2" in str(on.get("value"))
    assert on.get("foot") and "4.7" in str(on.get("foot"))
    assert sl["title"] == "Wait fell to 8 minutes, not a relabel"
    assert not hasattr(D, "_fit_count")
    assert not any(c.get("label") == other["label"] for c in cards)


def test_plan_fix_keeps_a_section_of_actions_on_one_page():
    text = """# Hall 2026 (fictional example data, not real)

Calls 120.

## Next
- Booking site, owner: box office, due 30 April 2027.
- Second bar, owner: cafe lead, due 30 September 2027.
- Step-free ramp, owner: buildings trustee, due 31 July 2027.
- Heating, owner: facilities lead, due 31 October 2027.

## Other
More notes about seats 81 percent and ushers 12.
More notes about the cafe 4.1 and the members 27.
More notes about occupancy 88 and the gap of 4.
More notes about complaints 19 and heat 31.
More notes about access 7 and the website 2.
More notes about ushers 9 and the second till 6.
"""
    inv = _inv(text)
    ms = _ms(inv)
    ex = _ex(inv, ms, "en")
    nxt = next(s for s in inv["secs"] if s["head"] == "Next")
    got = {"pages": [
        {"chapter": "a", "title": "Two", "secs": [nxt["id"]], "lines": nxt["lines"][:2], "exhibits": [], "form": "plan"},
        {"chapter": "a", "title": "Two more", "secs": [nxt["id"]], "lines": nxt["lines"][2:], "exhibits": [], "form": "plan"},
    ]}
    pages = D.plan_fix(got, inv, ex, 12, "en")
    hosts = [p for p in pages if any(l in p["lines"] for l in nxt["lines"])]
    assert any(set(nxt["lines"]) <= set(p["lines"]) for p in hosts)
    assert not any(not p["lines"] and not p.get("exhibits") for p in pages)
