"""Prompt sizes: sized parts, matching, the guard, patches. All text and data fictional."""
import json

import pytest

from deck_engine.studio import build, model, prompts, provider
from deck_engine.studio import data as D
from tests.test_battle_deck import OUTLINE  # noqa: F401

PLAN = {"title": "Northwind", "answer": "East leads", "slides": [
    {"kicker": "", "layout": "cover", "title": "Northwind Q3 (fictional)", "message": "", "evidence": ""},
    {"kicker": "01", "layout": "auto", "title": "Revenue grew in the East and fell in the West", "message": "KPI and chart", "evidence": "regions"},
    {"kicker": "02", "layout": "auto", "title": "Margin risk sits in three regions", "message": "risk register mitigation", "evidence": "regions"},
    {"kicker": "03", "layout": "auto", "title": "Options compared for Q4 spend", "message": "compare options", "evidence": ""},
    {"kicker": "04", "layout": "auto", "title": "Roadmap and milestones for the next phase", "message": "milestone plan next steps", "evidence": ""},
    {"kicker": "05", "layout": "auto", "title": "Decision: approve the pilot", "message": "ask approve decision", "evidence": ""},
    {"kicker": "06", "layout": "auto", "title": "Owners and status tracker", "message": "status register owner", "evidence": "regions"},
    {"kicker": "", "layout": "closing", "title": "Fund the pilot", "message": "", "evidence": ""}]}
OPTS = {"brief": "Q3 business review of Northwind Cycles (fictional): revenue by region, margin and the ask for Q4.",
        "lang": "en", "pack": "hw-report", "density": "dense"}


def table_of(n):
    rows = [{"region": f"R{i}", "revenue_m": 10 + i, "growth_pct": i % 9, "margin_pct": 20 + i % 7} for i in range(n)]
    return D.finish("regions", rows, set(), label="Fictional regions (fictional)")


def writer_parts(sets, plan=PLAN, opts=OPTS):
    U = prompts.Part
    return (prompts.writer_system(opts, plan) + [U("lessons", build.lessons.preamble("deck"), 6)]
            + build._opts_parts(opts, sets, plan, trim=True)
            + [U("storyline", build._outline_text(plan), 1), U("binding", build.BINDING, 3), U("ask", "Write the deck spec now.", 1)])


def test_the_writer_prompt_for_an_8_slide_dense_brief_stays_under_the_target_with_its_patterns_and_budgets():
    parts, cuts = prompts.guard(writer_parts([table_of(600)]), prompts.WRITER_TOKENS)       # 600 rows: still a sample
    system, user = prompts.assemble(parts)
    tokens = prompts.est_tokens(system) + prompts.est_tokens(user)
    assert tokens < prompts.WRITER_TOKENS and cuts == []                                    # under the target without cutting anything
    assert tokens < 0.6 * prompts.est_tokens(__import__("deck_engine.skills", fromlist=["x"]).prompt("deck"))      # well under the old system pack alone
    for pid in ("risk-register-cards", "register-table-status-pills", "three-horizon-next-steps"):
        assert f"### {pid}" in system                                                          # the patterns that match the storyline
    assert "### decision-ask-register" not in system and "## House library" in system
    assert system.count("### ") <= 6                                                           # 3 house + 1 exemplar, not 24 + 5
    assert "## Text budgets (characters" in user and "cards, 4 in" in user
    assert "first 6 of 600 rows shown" in user                                                 # columns and a sample, the binder fills numbers
    cat = system.split("## Catalog\n")[1].split("\n\n## ")[0]
    assert len(cat) < 4500 and '"icons"' not in cat                                              # no preset or icon catalog


def test_a_short_table_still_goes_in_whole():
    _s, user = prompts.assemble(writer_parts([table_of(10)]))
    assert "rows shown" not in user and "R9" in user


def test_matching_picks_what_the_storyline_names_and_falls_back_to_defaults():
    from deck_engine import skills
    pages = skills.house()["pages"]
    risk = prompts.match({"slides": [{"layout": "auto", "title": "Risks and mitigation", "message": "risk register"}]}, pages, 1)
    road = prompts.match({"slides": [{"layout": "auto", "title": "Roadmap with milestones", "message": "next phase plan"}]}, pages, 1)
    zh = prompts.match({"slides": [{"layout": "auto", "title": "三个方案的对比", "message": "方案 对比"}]}, pages, 1)
    assert risk[0]["id"] != road[0]["id"] and "risk" in risk[0]["id"] and "horizon" in road[0]["id"] or "milestone" in road[0]["id"]
    assert zh and prompts.match({"slides": [{"layout": "auto", "title": "zzz qqq"}]}, pages, 3)       # defaults, never empty
    assert all((p["slide"].get("layout") not in prompts.PLAIN_LAYOUTS) for p in risk + road)


def test_the_guard_cuts_lowest_priority_first_shortens_before_dropping_and_never_cuts_the_keepers():
    P = prompts.Part
    parts = [P("brief", "b" * 4000, 1), P("rules", "r" * 12000, 4, "system"), P("house", "h" * 30000, 7, "system", short="h" * 3000),
             P("exemplars", "e" * 20000, 8, "system"), P("lessons", "l" * 2000, 6)]
    kept, cuts = prompts.guard(parts, 7000)
    names = [c["part"] for c in cuts]
    assert names[0] == "exemplars" and cuts[0]["action"] == "dropped"                            # the biggest priority number goes first
    house = next(c for c in cuts if c["part"] == "house")
    assert house["action"] == "shortened" and house["to"] < house["from"]
    assert "brief" in [p.name for p in kept] and prompts.total(kept) <= 7000
    kept, cuts = prompts.guard([P("brief", "b" * 100000, 1)], 1000)
    assert kept and cuts[-1]["part"] == "(nothing left to cut)"                                  # a keeper is never cut; it says so


def test_a_patch_replaces_a_slide_or_splits_it_and_merges_new_data():
    spec = {"slides": [{"title": "one"}, {"title": "two"}, {"title": "three"}], "data": {"a": {"x": 1}}}
    out = prompts.merge_patch(spec, {"patch": {"2": [{"title": "two a"}, {"title": "two b"}], "3": {"title": "three fixed"}}, "data": {"b": {"y": 2}}})
    assert [s["title"] for s in out["slides"]] == ["one", "two a", "two b", "three fixed"]
    assert out["data"] == {"a": {"x": 1}, "b": {"y": 2}} and [s["title"] for s in spec["slides"]] == ["one", "two", "three"]
    assert prompts.merge_patch(spec, {"slides": []}) is None                                    # a whole spec is not a patch


def eight_slide_spec():
    items = lambda n: [{"title": f"Region {i} holds steady", "text": "Revenue per rider rose while cost held, so the margin widened " * 6,
                        "points": ["a point about the region", "another point about cost"]} for i in range(n)]
    slides = [{"layout": "cover", "title": "Northwind (fictional)"}]
    for k in range(6):
        slides.append({"layout": "auto", "title": f"Finding {k + 1}: the region mix shifts", "source": "Fictional example data, not real",
                       "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}, {"label": "b", "value": "2"}]},
                                  {"type": "cards", "items": items(4 if k == 2 else 3)}]})
    slides.append({"layout": "closing", "title": "Decision: fund the pilot"})
    return {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "hw-report", "density": "dense"}, "slides": slides}


def test_a_repair_sends_only_the_failing_slides_and_stays_under_its_target():
    spec = eight_slide_spec()
    opts = {**OPTS, "_writer": "model"}
    res = build.problems(spec, opts, [])
    lines = build.repair_lines(res, opts)
    idx, lines = prompts.patchable(res, spec, lines)
    assert idx and 0 not in idx                                                                 # the cover passes: not sent
    parts = build.repair_parts(opts, [], None, spec, res, lines, idx, "", "\n\nReturn the whole corrected spec as one JSON object. Fix it.", [])
    system, user = prompts.assemble(prompts.guard(parts, prompts.REPAIR_TOKENS)[0])
    tokens = prompts.est_tokens(system) + prompts.est_tokens(user)
    assert tokens < prompts.REPAIR_TOKENS
    whole = prompts.est_tokens(json.dumps(spec)) + prompts.est_tokens(__import__("deck_engine.skills", fromlist=["x"]).prompt("deck"))
    assert tokens < 0.35 * whole                                                                # old: whole deck plus the whole skills pack
    shown = json.loads(user.split("## The failing slides as written (slide number: spec)\n")[1].split("\n\n")[0])
    assert set(shown) == {str(i + 1) for i in idx}                                               # only the failing slides' specs
    assert "(dense_blocks)" in user and "\"patch\"" in system and "## House library" not in system


def test_a_whole_deck_failure_falls_back_to_a_full_repair():
    spec = eight_slide_spec()
    res = {"stage": "spec", "errors": ["slides: x"]}
    assert prompts.patchable(res, spec, ["spec error: x"])[0] is None


def test_a_fake_run_logs_every_call_and_prints_the_table(monkeypatch):
    prompts.LOG.clear()
    answers = []

    def ask(system, prompt, **kw):
        answers.append(1)
        return json.dumps(eight_slide_spec()), {"model": "fake"}
    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    monkeypatch.setattr(provider, "destination", lambda: "custom")
    monkeypatch.setattr(build, "REPAIRS", 1)
    build.design({**OPTS, "density": "packed"}, [table_of(30)], PLAN)
    kinds = [r["kind"] for r in prompts.LOG]
    assert kinds[0] == "write" and "repair" in kinds
    w = prompts.LOG[0]
    assert w["tokens"] < prompts.WRITER_TOKENS and w["parts"]["house"] > 0 and w["parts"]["budgets"] > 0 and w["parts"]["data"] > 0
    md = prompts.table()
    assert "| 1 | write |" in md and "Tokens by part:" in md and "skills:director" in md


def test_when_every_slide_fails_the_worst_go_first_and_their_lines_go_with_them(monkeypatch):
    spec = eight_slide_spec()
    opts = {**OPTS, "_writer": "model"}
    res = build.problems(spec, opts, [])
    lines = build.repair_lines(res, opts)
    every, _ = prompts.patchable(res, spec, lines, limit=10 ** 6)
    some, kept = prompts.patchable(res, spec, lines, limit=1500)                                 # a small call: fewer slides
    assert len(every) > len(some) >= 1
    assert all(int(l.split()[2]) - 1 in some for l in kept if l.startswith(("fail slide", "warn slide")))
