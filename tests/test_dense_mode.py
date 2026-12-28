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
        monkeypatch.setattr(D, "repair", lambda spec, log, rounds=4: (spec, _quiet_preview(spec)["report"]))
        monkeypatch.setattr(D.schema, "validate", lambda spec: [])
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


def test_taste_tilts_the_draw_and_never_lets_in_a_hole():
    inv = _inv(COLD)
    ms = _ms(inv)
    p = next({"secs": [s["id"]], "lines": list(s["lines"]), "form": "evidence", "title": s["head"]}
             for s in inv["secs"] if s["tables"] and D.is_temporal(inv["tables"][s["tables"][0]]))
    taste = {}
    for _ in range(12):
        D.learn(taste, "trend", 0.0)
        D.learn(taste, "summary", 1.0)
    runs = [D.pick_recipe(p, inv, ms, [], s, taste) for s in range(40)]
    plain = [D.pick_recipe(p, inv, ms, [], s) for s in range(40)]
    assert runs.count("trend") >= plain.count("trend")
    got = D.held(inv, p, ms)
    for name, n in zip(runs, [D.held(inv, p, ms)] * len(runs)):
        if name:
            assert D.fits(name, got)


def test_every_section_and_table_gets_a_page(monkeypatch):
    r, _ = _write(COLD, pages=12, monkeypatch=monkeypatch)
    inv = _inv(COLD)
    used = {s for p in r["plan"]["pages"] for s in p["secs"]}
    intro = {s["id"] for s in inv["secs"][:1] if not s["head"] and not s["tables"] and len(s["lines"]) <= 2}
    assert {s["id"] for s in inv["secs"]} - intro <= used
    shown = r["report"]["dense_mode"]["tables_shown"]
    assert shown == len(inv["tables"])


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


def test_title_keeps_the_metric_label():
    ms = [{"label": "合同额", "value": 8600, "unit": "万元", "d": 0}]
    got = D.keep_label("该客户带来收入==8,600==万元", ms)
    assert "合同额" in got


def test_thousands_commas_stay_one_figure():
    ms = _ms(_inv(COLD))
    assert any(m["label"] == "合同额" and m["value"] == 8600 for m in ms)


# ------------------------------------------------------------------ icons / pack / front page


def test_icons_stay_complete_on_normal_and_canvas_pages():
    items = [{"title": "Revenue grew", "text": "sales money profit"},
             {"title": "qqqzzz", "text": "nnnmmm xyzzy"}]
    pg = {"title": "x", "k": 0, "blocks": [{"type": "cards", "items": [dict(x) for x in items]}]}
    sl = P.slide(pg, 0, "src")
    got = sl["blocks"][0]["items"]
    assert all(x.get("icon") for x in got) and len({x["icon"] for x in got}) == 2
    pg2 = {
        "title": "Cost fell 12 percent", "subtitle": "H1", "message": "Cut travel", "chapter": "R",
        "blocks": [{"type": "cards", "items": [dict(x) for x in items]}],
        "own": {"layout": "canvas", "boxes": [
            {"role": "title", "x": 0.05, "y": 0.08, "w": 0.9, "h": 0.1, "size": 36},
            {"i": 0, "x": 0.05, "y": 0.3, "w": 0.9, "h": 0.5},
        ]},
    }
    sl2 = P.own_slide(pg2, "src")
    block = next(b["block"] for b in sl2["boxes"] if b.get("block"))
    assert all(x.get("icon") for x in block["items"])


def test_shapes_offer_icon_on_tiles_cards_bullets_and_process():
    for f in ("tiles", "cards", "icons", "process"):
        assert '"icon"' in SHAPES[f]


def test_dense_uses_hw_report(monkeypatch):
    r, _ = _write(CLINIC, pages=10, monkeypatch=monkeypatch)
    assert r["spec"]["style"]["pack"] == "hw-report"
    pack = json.loads((ROOT / "deck_engine" / "packs" / "hw-report.json").read_text("utf-8"))
    assert pack["type"]["title"] == 46 and pack["type"]["body"] == 21


def test_front_page_has_a_dense_option():
    js = (ROOT / "deck_engine" / "studio" / "static" / "work.js").read_text("utf-8")
    assert "密排" in js and "b.dense" in js
    desk = (ROOT / "deck_engine" / "studio" / "work" / "desk.py").read_text("utf-8")
    assert '"dense"' in desk and "dense_mode" in desk


def test_writer_is_told_the_dense_budget_and_writer_fields():
    assert "497 to 711" in D.WRITE
    for field in ("icon", "delta", "highlight", "target", "notes", "tones"):
        assert field in D.WRITE


# ------------------------------------------------------------------ character range on the two fictional inputs


def test_content_pages_reach_the_character_range_on_both_inputs(monkeypatch):
    for text, n in ((COLD, 12), (CLINIC, 10)):
        r, _ = _write(text, pages=n, monkeypatch=monkeypatch)
        chars = [D.page_chars(s) for s in r["spec"]["slides"] if s.get("layout") not in D.NOT_CONTENT]
        assert chars, text[:40]
        mid = sorted(chars)[len(chars) // 2]
        assert mid >= D.PAGE_CHARS[0], (text[:30], chars, mid)
        assert sum(c >= D.PAGE_CHARS[0] for c in chars) >= max(1, len(chars) // 2)
