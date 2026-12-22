"""Web research and the deck battle, with a fake model (no network). All facts, pages and companies are fictional."""
import json

import pytest

from deck_engine.studio import battle_deck, build, dense, model, provider, web_research

FACTS = {"facts": [
    {"claim": "The fictional widget market reached 412 billion dollars in 2025.", "value": 412, "unit": "bn USD",
     "as_of": "2025", "source_title": "Example Widget Report", "source_url": "https://example.org/widgets-2025"},
    {"claim": "Widget sales grew 18.5 percent a year since 2021.", "value": "18.5", "unit": "%", "as_of": "2021-2025",
     "source_title": "Example Widget Report", "source_url": "https://example.org/widgets-2025"},
    {"claim": "A fact with no page.", "value": 99, "unit": "", "as_of": "2025", "source_title": "nowhere", "source_url": ""}],
    "tables": [{"name": "vendors", "columns": ["vendor", "share_pct"], "rows": [["Alpha", 41.0], ["Beta", 27.5], ["Gamma", 12.0]],
                "source_url": "https://example.net/vendor-shares"}]}

OUTLINE = {"title": "Widgets", "answer": "The market reached 412 bn.", "slides": [
    {"kicker": "", "layout": "cover", "title": "Widgets", "message": "", "evidence": ""},
    {"kicker": "01", "layout": "auto", "title": "The market reached 412 bn in 2025", "message": "", "evidence": "web_facts"},
    {"kicker": "", "layout": "closing", "title": "Fund the pilot", "message": "", "evidence": ""}]}


def spec_for(prompt: str) -> dict:
    """A deck that binds whatever dataset the prompt offers, like a model following the binding rules."""
    if "no tables uploaded" in prompt:      # no data: words only
        body = [{"type": "bullets", "items": ["Widgets matter to the fictional buyer", "A pilot comes first"]}]
        title, src = "Widgets are worth a pilot", ""
    elif "regions" in prompt:
        body = [{"type": "chart", "chart": "column", "data": "regions", "x": "region", "y": ["revenue_m"]},
                {"type": "table", "data": "regions", "columns": [{"key": "region", "label": "Region"},
                                                                 {"key": "margin_pct", "label": "Margin %"}]}]
        title, src = "East leads Q3 revenue at 15.1m", "Fictional example data, not real"
    elif "web_facts" in prompt:
        body = [{"type": "table", "data": "web_facts", "columns": [{"key": "claim", "label": "Fact"}, {"key": "value", "label": "Value"},
                                                                   {"key": "source", "label": "Source"}]},
                {"type": "chart", "chart": "column", "data": "vendors", "x": "vendor", "y": ["share_pct"], "unit": "%"}]
        title, src = "The fictional widget market reached 412 bn in 2025", "Source: Example Widget Report; example.net"
    else:                                    # no data: words only
        body = [{"type": "bullets", "items": ["Widgets matter to the fictional buyer", "A pilot comes first"]}]
        title, src = "Widgets are worth a pilot", ""
    return {"kind": "deck", "meta": {"title": "Battle", "lang": "en"}, "style": {"pack": "consult"},
            "slides": [{"layout": "cover", "title": "Battle (fictional)"},
                       {"layout": "auto", "title": title, "source": src, "blocks": body},
                       {"layout": "closing", "title": "Decision: fund the pilot"}]}


def fake_ask(calls):
    def ask(system, prompt, **kw):
        calls.append(prompt[:60])
        if system == web_research.SYSTEM:
            return json.dumps(FACTS), {"model": "fake", "input_tokens": 10, "output_tokens": 20, "web_searches": 2}
        if "Plan the storyline only" in prompt:
            return json.dumps(OUTLINE), {"model": "fake", "input_tokens": 5, "output_tokens": 5}
        return json.dumps(spec_for(prompt)), {"model": "fake", "input_tokens": 100, "output_tokens": 50}
    return ask


@pytest.fixture
def fake(monkeypatch):
    calls = []
    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", fake_ask(calls))
    monkeypatch.setattr(provider, "destination", lambda: "custom")
    monkeypatch.setenv("DECK_STUDIO_WEB", "1")
    return calls


def test_web_research_keeps_only_cited_facts_as_rows_and_passages(fake):
    opts, sets = {"brief": "The fictional widget market", "lang": "en", "web": True}, []
    found = web_research.apply(opts, sets)
    assert found["used"] and found["facts"] == 2 and found["tables"] == 1 and found["rejected"] == 1
    names = [ds["name"] for ds in sets]
    assert names == ["web_facts", "vendors"]
    facts = sets[0]["rows"]
    assert all(r["url"].startswith("https://") for r in facts) and {r["value"] for r in facts} == {412, 18.5}
    assert "source: https://example.net/vendor-shares" in sets[1]["label"]
    assert any("example.org/widgets-2025" in n["name"] for n in opts["notes_read"])          # cited pages are passages
    assert "[E" in opts["files_text"] and opts["source"].startswith("Sources: example.org")


def test_researched_figures_trace_and_typed_ones_do_not(fake):
    opts, sets = {"brief": "The fictional widget market", "lang": "en", "web": True}, []
    web_research.apply(opts, sets)
    spec = spec_for("web_facts")
    res = build.problems(spec, opts, sets)
    assert res["stage"] == "checked" and res["untraced"] == []                             # 412 is a researched cell
    spec["slides"][1]["title"] = "The fictional widget market reached 977 bn in 2025"
    res = build.problems(spec, opts, sets)
    assert [u["figure"] for u in res["untraced"]] == ["977bn"]                              # a figure no page gave


def test_ascend_says_web_research_is_unavailable_and_builds_anyway(fake, monkeypatch):
    monkeypatch.setattr(provider, "destination", lambda: "ascend")
    opts, sets = {"brief": "The fictional widget market", "lang": "en", "web": True, "pack": "consult"}, []
    res = build.design(opts, sets, OUTLINE)
    assert not res["web"]["used"] and "unavailable with the ascend provider" in res["web"]["note"]
    assert any("web research is unavailable with the ascend provider" in n for n in res["notes"])   # never silent
    assert sets == []


def test_a_model_that_did_not_search_is_not_trusted(fake, monkeypatch):
    monkeypatch.setattr(model, "ask", lambda *a, **k: (json.dumps(FACTS), {"web_searches": 0}))
    opts = {"brief": "The fictional widget market", "web": True}
    found = web_research.apply(opts, [])
    assert not found["used"] and "without searching" in found["note"]


def test_battle_runs_the_studio_and_reports_every_case(fake, tmp_path):
    res = battle_deck.run(2, 7, tmp_path, packs=["consult"], density="dense", web=True,
                          only=["q3-review", "ai-infra-market"], log=lambda *a: None)
    assert [r["id"] for r in res] == ["ai-infra-market", "q3-review"]
    for r in res:
        assert "error" not in r, r.get("error")
        assert r["final"]["score"] is not None and r["first"]["stage"] == "checked" and r["untraced"] == 0
        assert (tmp_path / r["id"] / "deck.pptx").is_file() and (tmp_path / r["id"] / "contact.png").is_file()
        bound = json.loads((tmp_path / r["id"] / "bound.json").read_text("utf-8"))   # kb_deck rebuilds from this
        assert bound["slides"] and "data" not in bound
        assert r["dense"] and all(set(dense.CHECKS) <= set(s) for s in r["dense"])
        assert r["tokens_in"] > 0 and "fake" in r["models"]
    web = next(r for r in res if r["id"] == "ai-infra-market")
    assert web["data"] == "web" and web["web"]["facts"] == 2 and web["web"]["rejected"] == 1
    assert next(r for r in res if r["id"] == "q3-review")["data"] == "fictional table"
    saved = json.loads((tmp_path / "battle.json").read_text())
    assert len(saved) == 2
    md = (tmp_path / "battle.md").read_text()
    assert "Dense pass" in md and "Dense-page checklist" in md


def test_battle_records_a_failure_instead_of_stopping(fake, monkeypatch, tmp_path):
    def boom(*a, **k):
        raise model.ModelError("the provider timed out")
    monkeypatch.setattr(build, "outline", boom)
    res = battle_deck.run(1, 3, tmp_path, only=["q3-review"], log=lambda *a: None)
    assert res[0]["error"].startswith("ModelError: the provider timed out")
    assert "error" in (tmp_path / "battle.md").read_text()


def test_cases_are_seeded_and_balanced():
    a, b = battle_deck.cases(24, 11), battle_deck.cases(24, 11)
    assert a == b and len(a) == 24
    assert sum(1 for c in a if c["lang"] == "zh") == 12
    assert len(battle_deck.TOPICS) >= 24 and all("huawei" not in json.dumps(t, ensure_ascii=False).lower() for t in battle_deck.TOPICS)


def test_dense_checklist_flags_a_thin_page():
    from deck_engine import engine
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "consult", "density": "dense"},
            "slides": [{"layout": "auto", "title": "Revenue rose 12% (fictional)",
                        "blocks": [{"type": "chart", "chart": "column", "categories": ["a", "b"], "values": [1, 2]}]}]}
    rep = engine.render(spec, formats=("html",))["report"]
    row, = dense.check(spec, rep, "dense")
    assert row["content"] and not row["pass"]
    assert "blocks" in row["failed"] and "source" in row["failed"]


def test_provider_passes_the_shims_search_count_on():
    total = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}
    provider._add_usage(total, {"usage": {"prompt_tokens": 3, "completion_tokens": 4, "web_searches": 2}})
    assert total["web_searches"] == 2
    plain = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}
    provider._add_usage(plain, {"usage": {"prompt_tokens": 3}})
    assert "web_searches" not in plain                    # other providers say nothing about searching


# ------------------------------------------------------------------ dense decks: repairs, guide, n/a, CJK sans
THIN_SPEC = {"kind": "deck", "meta": {"title": "Thin", "lang": "en"}, "style": {"pack": "consult"},
             "slides": [{"layout": "cover", "title": "Thin deck (fictional)"},
                        {"layout": "auto", "title": "East leads Q3 revenue at 15.1m",
                         "blocks": [{"type": "chart", "chart": "column", "data": "regions", "x": "region", "y": ["revenue_m"]}]},
                        {"layout": "closing", "title": "Decision: fund the pilot"}]}


def regions():
    from deck_engine.studio import data as D
    t = next(t for t in battle_deck.TOPICS if t["id"] == "q3-review")["data"]
    return D.finish(t["name"], json.loads(json.dumps(t["rows"])), set(), label=t["label"])


def test_packed_checklist_fails_become_concrete_repair_lines_and_cut_the_score(fake):
    loose = build.problems(THIN_SPEC, {"brief": "Q3 (fictional)"}, [regions()])
    packed = build.problems(THIN_SPEC, {"brief": "Q3 (fictional)", "density": "packed", "_writer": "model"}, [regions()])
    rules = build.problems(THIN_SPEC, {"brief": "Q3 (fictional)", "density": "packed", "_writer": "rules"}, [regions()])
    assert rules["report"]["fails"] == 0 and rules["report"]["warns"] > loose["report"]["warns"]   # no model: reported, not failed
    assert loose["report"]["fails"] == 0 and packed["report"]["fails"] > 0
    assert packed["report"]["score"] < loose["report"]["score"]                 # failing pages cannot finish as good
    assert packed["report"]["dense"]["score"] == 0.0 and build.needs_repair(packed)
    lines = build.repair_lines(packed)
    blocks = next(x for x in lines if "(dense_blocks)" in x)
    assert "slide 2" in blocks and "packed page carries 6+: add" in blocks
    assert any("(dense_source)" in x for x in lines)
    st = packed["report"]["dense"]["slides"]
    assert [s["status"] for s in st] == ["n/a", "fail", "n/a"]                  # cover and closing are not checked


def test_packed_decks_get_the_dense_patterns_and_later_repairs_go_strong(fake, monkeypatch):
    prompts, routes = [], []

    def ask(system, prompt, **kw):
        import os
        prompts.append(prompt)
        routes.append(os.environ.get("DECK_STUDIO_LLM_MODEL"))
        return json.dumps(THIN_SPEC), {"model": "fake"}
    monkeypatch.setattr(model, "ask", ask)
    monkeypatch.setenv("DECK_STUDIO_ROUTE_STRONG", "strong-fake")
    monkeypatch.delenv("DECK_STUDIO_LLM_MODEL", raising=False)
    monkeypatch.setattr(build, "REPAIRS", 2)
    res = build.design({"brief": "Q3 (fictional)", "density": "packed", "pack": "consult"}, [regions()], OUTLINE)
    assert "## Dense pages (packed)" in prompts[0] and "kpi" in prompts[0].lower() and "tldr-banner-kpis-pillars" in prompts[0]
    assert res["rounds"] == 4 and "(dense_blocks)" in prompts[1]               # a dense deck gets 4 repair rounds
    assert "## Text budgets" in prompts[0] and "## Capacity per slide" in prompts[0]
    assert routes == [None, None, None, "strong-fake", "strong-fake"]          # rounds 3 and 4 escalate, as the App lane does
    assert res["report"]["fails"] > 0 and res["first"]["fails"] > 0


def test_chinese_decks_set_chinese_in_a_sans_face():
    from deck_engine import html
    zh = {"kind": "deck", "meta": {"title": "t", "lang": "zh"}, "style": {"pack": "research"},
          "slides": [{"layout": "auto", "title": "收入增长", "blocks": [{"type": "text", "text": "正文"}]}]}
    doc, info = html.build(zh)
    disp = doc.split("--f-display:")[1].split(";")[0]
    assert "Noto Sans SC" in disp and "Georgia" not in disp and "SimSun" not in disp and disp.endswith("sans-serif")
    assert info["_style"].office_font("display")[1] == "Microsoft YaHei"
    en, _ = html.build({**zh, "meta": {"title": "t", "lang": "en"}})
    assert "Georgia" in en.split("--f-display:")[1].split(";")[0]               # English research keeps its serif titles
    ed, _ = html.build({**zh, "style": {"pack": "editorial"}})
    assert "Georgia" in ed.split("--f-body:")[1].split(";")[0]                  # a serif look on purpose stays serif


def test_battle_md_has_a_dense_score(fake, tmp_path):
    res = battle_deck.run(1, 7, tmp_path, packs=["consult"], density="dense", only=["q3-review"], log=lambda *a: None)
    assert res[0]["dense_score"] is not None
    md = (tmp_path / "battle.md").read_text()
    assert "Dense score (share of content slides passing the checklist): mean" in md and "| n/a |" in md


def test_a_full_page_is_not_asked_for_more_blocks(monkeypatch):
    """Round 4: pages 95% covered with 4 blocks failed `blocks`, the repair added blocks, the page overflowed."""
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "consult", "density": "dense"},
            "slides": [{"layout": "auto", "title": "x", "source": "s", "blocks": []}]}

    def report(cover, empty, zones):
        return {"slides": [{"i": 0, "layout": "chart_drivers", "issues": [],
                            "metrics": {"coverage": cover, "min_font": 16, "density": {"zones": zones},
                                        "empty_rect": {"share": empty, "x": 100, "y": 900, "w": 300, "h": 60}}}]}
    full, = dense.check(spec, report(0.95, 0.03, 4), "dense")
    thin, = dense.check(spec, report(0.60, 0.03, 4), "dense")
    few, = dense.check(spec, report(0.95, 0.03, 3), "dense")
    assert full["blocks"] and not thin["blocks"] and not few["blocks"]
