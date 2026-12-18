"""Page variety: the dealer picks a fitting, seeded mix of page archetypes; the rhythm rule warns on repeats."""
import json

from deck_engine.studio import pages, prompts

KINDS = ["trend", "process", "architecture", "before", "compare", "headline", "roadmap", "risk", "decision", "maturity", "scenario"]
TXT = {
    "trend": "Revenue growth by quarter", "process": "The approval workflow has four steps",
    "architecture": "Platform architecture in layers", "before": "Cycle time before and after the fix",
    "compare": "Options compared on cost and risk", "headline": "One number to remember",
    "roadmap": "Milestones and next phases", "risk": "Risks and mitigation", "decision": "Decision we ask for",
    "maturity": "Maturity stage of each team", "scenario": "Coverage across scenarios",
}


def plan(n=10, kinds=None, evidence=True):
    rows = [{"layout": "cover", "title": "Deck", "message": "", "evidence": ""}]
    for i in range(n - 2):
        k = (kinds or KINDS)[i % len(kinds or KINDS)]
        rows.append({"layout": "auto", "title": TXT[k], "message": "", "evidence": "t%d" % i if evidence else ""})
    rows.append({"layout": "closing", "title": "Next steps", "message": "", "evidence": ""})
    return {"title": "Deck", "slides": rows}


def seq(p):
    return [r["archetype"] for r in p]


def test_two_seeds_give_different_sequences():
    a, b = pages.deal(plan(), seed=1), pages.deal(plan(), seed=2)
    assert seq(a) != seq(b)
    assert seq(pages.deal(plan(), seed=1)) == seq(a)      # same seed, same deal


def test_each_archetype_fits_its_claim():
    for seed in range(8):
        for r in pages.deal(plan(), seed=seed):
            if r["slot"] != "content":
                continue
            assert pages.fits(r["archetype"], r["kinds"]), (seed, r)


def test_eight_plus_slides_have_five_distinct_page_shapes():
    for seed in range(20):
        for n in (8, 10, 14):
            for kinds in (None, ["trend"], ["process"], ["compare", "risk"]):
                for ev in (True, False):
                    d = pages.deal(plan(n, kinds, ev), seed=seed)
                    shapes = {r["shape"] for r in d if r["slot"] == "content"}
                    assert len(shapes) >= 5, (seed, n, kinds, ev, seq(d))


def test_no_two_content_slides_in_a_row_share_a_shape():
    for seed in range(20):
        d = [r for r in pages.deal(plan(12), seed=seed) if r["slot"] == "content"]
        assert all(a["shape"] != b["shape"] for a, b in zip(d, d[1:])), seed


def test_chrome_follows_the_archetype_and_bands_alternate():
    for seed in range(20):
        d = [r for r in pages.deal(plan(14), seed=seed) if r["slot"] == "content"]
        assert not any(a["band"] and b["band"] for a, b in zip(d, d[1:])), seed
        for r in d:
            if r["archetype"] in ("big_number", "statement", "architecture"):
                assert not r["band"] and not r["message"]


def test_key_message_bar_is_not_on_every_page():
    for seed in range(20):
        d = [r for r in pages.deal(plan(14), seed=seed) if r["slot"] == "content"]
        assert not any(a["message"] and b["message"] and c["message"] for a, b, c in zip(d, d[1:], d[2:])), seed
        assert not all(r["message"] for r in d), seed


def test_user_named_layouts_are_kept():
    p = plan()
    p["slides"][3]["layout"] = "table"
    p["slides"][4]["layout"] = "agenda"
    d = pages.deal(p, seed=3)
    assert d[3]["archetype"] is None and d[3]["layout"] == "table"
    assert d[4]["archetype"] is None and d[4]["layout"] == "agenda"


def test_cover_and_closing_are_dealt_and_differ_by_seed():
    covers = {pages.deal(plan(), seed=s)[0]["archetype"] for s in range(12)}
    closes = {pages.deal(plan(), seed=s)[-1]["archetype"] for s in range(12)}
    assert len(covers) >= 3 and len(closes) >= 4
    d = pages.deal(plan(), seed=3)
    assert d[0]["slot"] == "cover" and d[0]["layout"] == "cover" and d[0]["variant"]["cover"] in pages.COVERS
    assert d[-1]["slot"] == "closing" and d[-1]["archetype"] != "close_plain"


def test_closing_fits_the_deck_kind():
    tr = plan()
    tr["title"] = "Training: parcel sorting course"
    qa = {pages.deal(tr, seed=s)[-1]["archetype"] for s in range(30)}
    assert "close_qa_contact" in qa
    assert "close_qa_contact" not in {pages.deal(plan(), seed=s)[-1]["archetype"] for s in range(30)}
    assert pages.deck_kind(tr) == "training" and pages.deck_kind(plan()) in ("decision", "review")


def test_full_bleed_closing_only_where_the_pack_allows_it():
    for seed in range(40):
        assert pages.deal(plan(), seed=seed, art="mountains", covers=["split", "band"])[-1]["archetype"] != "close_big_ask"
    assert any(pages.deal(plan(), seed=s, art="mountains", covers=["split", "full-bleed"], kind="decision")[-1]["archetype"] == "close_big_ask" for s in range(60))


def test_closing_never_repeats_the_page_before_it():
    for seed in range(40):
        d = pages.deal(plan(), seed=seed)
        assert d[-1]["shape"] != d[-2]["shape"], (seed, d[-2]["shape"], d[-1]["archetype"])


def test_sections_alternate_and_cover_variant_is_applied():
    p = plan(10)
    p["slides"][3]["layout"] = "section"
    p["slides"][6]["layout"] = "section"
    d = pages.deal(p, seed=2)
    assert d[3]["archetype"] != d[6]["archetype"] and d[3]["slot"] == "section"
    spec = {"slides": [{"layout": "cover", "title": "x"}, {"layout": "section", "title": "s"}]}
    out = pages.apply_chrome(spec, [d[0], d[3]])
    assert out["slides"][0]["variant"] == d[0]["variant"]
    kept = pages.apply_chrome({"slides": [{"layout": "cover", "title": "x", "variant": {"cover": "band"}}]}, [d[0]])
    assert kept["slides"][0]["variant"]["cover"] == "band"        # a look the user set wins


def test_every_archetype_maps_to_a_kb_template_archetype():
    kb = {"cover", "section", "agenda", "table", "chart", "cards", "text", "picture", "closing", "drawing"}
    for name, a in pages.ARCHETYPES.items():
        assert a["kb"] and set(a["kb"]) <= kb, name
    for r in pages.deal(plan(), seed=1):
        if r["archetype"]:
            assert r["kb"] == pages.ARCHETYPES[r["archetype"]]["kb"]


def test_examples_carry_no_company_brand():
    blob = json.dumps({n: pages.example(n, "mountains") for n in pages.ARCHETYPES}).lower()
    assert "netie" not in blob and "huawei" not in blob


def test_no_data_means_no_chart_archetypes():
    for seed in range(10):
        for r in pages.deal(plan(10, None, False), seed=seed):
            assert r["archetype"] not in pages.NEEDS_DATA


def test_art_archetype_only_with_art():
    for seed in range(10):
        assert "image_split" not in seq(pages.deal(plan(14), seed=seed, art=None))


def test_archetype_examples_read_back_as_their_shape():
    for name, a in pages.ARCHETYPES.items():
        if a["slot"] != "content":
            continue
        ex = pages.example(name, art="mountains")
        assert pages.shape_of(ex) == a["shape"], name


def test_apply_chrome_strips_bar_and_band():
    rows = [{"slot": "content", "archetype": "big_number", "message": False, "band": False}, {"slot": "content", "archetype": "x", "message": True, "band": True}]
    spec = {"slides": [
        {"layout": "stack", "title": "a", "message": "m", "blocks": [{"type": "cards", "items": [{"title": "x"}]}, {"type": "callout", "text": "c"}]},
        {"layout": "stack", "title": "b", "message": "m", "blocks": [{"type": "cards", "items": [{"title": "x"}]}, {"type": "callout", "text": "c"}]}]}
    out = pages.apply_chrome(spec, rows)
    assert "message" not in out["slides"][0] and [b["type"] for b in out["slides"][0]["blocks"]] == ["cards"]
    assert out["slides"][1]["message"] == "m" and len(out["slides"][1]["blocks"]) == 2
    assert spec["slides"][0]["message"] == "m"          # input untouched


def test_plan_text_names_every_slide_and_stays_small():
    d = pages.deal(plan(12), seed=5, art="mountains")
    t = pages.plan_text(d, plan(12))
    for i in range(1, 11):
        assert f"{i + 1}." in t
    assert prompts.est_tokens(t) < 9000


def _c(layout="stack", **kw):
    return {"layout": layout, "title": "t", "blocks": [{"type": "chart", "chart": "column"}, {"type": "cards", "items": [{"title": "x"}]}], **kw}


def _tl():
    return {"layout": "stack", "title": "t", "blocks": [{"type": "timeline", "items": [{"title": "a"}]}]}


def _tb():
    return {"layout": "table", "title": "t", "blocks": [{"type": "table", "columns": ["a"], "rows": [{"a": 1}]}]}


def _st():
    return {"layout": "statement", "title": "t"}


def test_rhythm_warns_on_two_in_a_row():
    rep = {"slides": [{"i": i, "issues": []} for i in range(4)], "deck_issues": []}
    spec = {"slides": [{"layout": "cover", "title": "c"}, _c(), _c(), _tl()]}
    pages.check(rep, spec)
    assert [x["rule"] for x in rep["slides"][2]["issues"]] == ["page_repeat"]
    msg = rep["slides"][2]["issues"][0]["msg"]
    assert "slide 3" in msg and "slide 2" in msg and ("timeline" in msg or "table" in msg)
    assert not rep["slides"][1]["issues"] and not rep["slides"][3]["issues"]


def test_rhythm_warns_when_a_long_deck_has_few_page_types():
    sl = [{"layout": "cover", "title": "c"}] + [_c(), _tl(), _c(), _tl(), _c(), _tl(), _c(), _tl()] + [{"layout": "closing", "title": "e"}]
    rep = {"slides": [{"i": i, "issues": []} for i in range(len(sl))], "deck_issues": []}
    pages.check(rep, {"slides": sl})
    assert [x["rule"] for x in rep["deck_issues"]] == ["page_variety"]
    assert "slide" in rep["deck_issues"][0]["msg"][:40]


def test_rhythm_quiet_on_a_varied_deck():
    sl = [{"layout": "cover", "title": "c"}, _c(), _tl(), _tb(), _st(), _c(), _tl(), _tb(), {"layout": "closing", "title": "e"}]
    sl[5] = {**_c(), "blocks": [{"type": "kpis", "items": []}, {"type": "cards", "items": []}]}
    rep = {"slides": [{"i": i, "issues": []} for i in range(len(sl))], "deck_issues": []}
    pages.check(rep, {"slides": sl})
    assert not rep["deck_issues"] and not any(s["issues"] for s in rep["slides"])


def test_writer_prompt_carries_the_page_plan_inside_the_guard():
    p = plan(12)
    opts = {"pack": "hw-report", "seed": 4, "density": "standard"}
    opts["_pages"] = pages.deal(p, seed=4, art="mountains")
    opts["_art"] = "mountains"
    parts = prompts.writer_system(opts, p)
    kept, cuts = prompts.guard(parts, prompts.WRITER_TOKENS)
    text = "\n".join(x.text for x in kept)
    assert "Page plan" in text and opts["_pages"][2]["archetype"] in text


def test_layouts_the_outline_model_picked_are_dealt_too():
    """Real runs (18 Dec): the outline model names a layout for every slide (dashboard, chart_drivers), the dealer kept
    them all, and the page plan had 1 or 2 shapes. Only a pinned layout or a fixed slot (agenda, quote) is kept."""
    lays = ["cover", "dashboard", "dashboard", "chart_drivers", "dashboard", "table", "dashboard", "chart_drivers",
            "dashboard", "agenda", "closing"]
    plan = {"title": "t", "slides": [{"layout": l, "model_layout": l, "title": f"Volume rose {k}% in Q{k}", "evidence": "table"}
                                     for k, l in enumerate(lays)]}
    plan["slides"][5]["pinned"] = True
    rows = pages.deal(plan, 3)
    assert pages.distinct(rows) >= 5
    assert rows[5]["layout"] == "table" and rows[5]["archetype"] is None       # pinned by the user
    assert rows[9]["layout"] == "agenda" and rows[9]["archetype"] is None      # a fixed slot
