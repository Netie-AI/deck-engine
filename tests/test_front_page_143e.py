"""Front-page behaviour for the 267b4bd live retest (fictional Bluefin ferry notes)."""
from __future__ import annotations

import copy
import time
from pathlib import Path

import pytest

from deck_engine.studio import craft, deck_like, kb_fill as K, lessons, library, pagewise as P, photos, skillbook
from deck_engine.studio.work import desk, hand

FERRY = Path(__file__).parent / "fixtures" / "ferry-notes.md"
NOTES = FERRY.read_text(encoding="utf-8")


def test_pack_of_matches_whole_names_longest_first_and_spaces():
    assert P.pack_of("please use consulting-light") == "consulting-light"
    assert P.pack_of("Consulting Light preset") == "consulting-light"
    assert P.pack_of("consulting light") == "consulting-light"
    assert P.pack_of("swiss grid with photos of the ferries") == "swiss-grid"
    assert P.pack_of("please use consult") == "consult"
    assert P.pack_of("a ferry operations review") is None


def test_design_tries_bounds_placement_passes(monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_DESIGN_TRIES", raising=False)
    monkeypatch.setenv("DECK_STUDIO_DESIGNS", "3")
    assert P.n_designs() == 3 and P.design_tries() == 3
    monkeypatch.setenv("DECK_STUDIO_DESIGN_TRIES", "2")
    assert P.design_tries() == 2
    assert min(P.n_designs(), P.design_tries()) == 2


def _pg(boxes, title="A"):
    return {"title": title, "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]}],
            "own": {"layout": "canvas", "boxes": boxes}, "k": 1}


def test_pick_designs_drops_copies_and_worse_fails():
    left = [{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.5, "form": "table"}]
    right = [{"i": 0, "x": 0.55, "y": 0.3, "w": 0.4, "h": 0.5, "form": "cards"}]
    main = {"pages": [_pg(left), _pg(left, "B")], "report": {"fails": 2}}
    copy = {"pages": [_pg(left), _pg(left, "B")], "report": {"fails": 2}}
    worse = {"pages": [_pg(right), _pg(right, "B")], "report": {"fails": 9}}
    better = {"pages": [_pg(right), _pg(right, "B")], "report": {"fails": 1}}
    out, alts = P.pick_designs([copy, worse, better, main])
    assert out is better or out["report"]["fails"] == 1
    assert all((a.get("report") or {}).get("fails", 0) <= out["report"]["fails"] for a in alts)
    assert all(craft.distinct(a["pages"], out["pages"]) for a in alts)


def test_split_page_makes_alternatives_distinct():
    left = [{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.5, "form": "table"},
            {"role": "title", "x": 0.05, "y": 0.08, "w": 0.9, "h": 0.1, "size": 36}]
    pg = _pg(left)
    a = P.split_page(copy.deepcopy(pg), 1)
    b = P.split_page(copy.deepcopy(pg), 2)
    assert craft.distinct([a, a], [pg, pg])
    assert craft.distinct([a, a], [b, b])
    assert not craft.distinct([pg, pg], [copy.deepcopy(pg), copy.deepcopy(pg)])


def test_ensure_variety_keeps_model_layouts_and_splits_only_copies():
    left = [{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.5, "form": "table"}]
    right = [{"i": 0, "x": 0.55, "y": 0.3, "w": 0.4, "h": 0.5, "form": "cards"}]
    main = [_pg(left), _pg(left, "B")]
    other = [_pg(right), _pg(right, "B")]
    same = [_pg(left), _pg(left, "B")]
    kept = P.ensure_variety([main, other])
    assert kept[1] is other
    forced = P.ensure_variety([main, same])
    assert craft.distinct(forced[1], main)


def test_mend_unstacks_overlap_and_floors_chrome_size():
    boxes = [
        {"i": 0, "x": 0.05, "y": 0.30, "w": 0.90, "h": 0.20, "form": "kpis",
         "block": {"type": "kpis", "items": [{"label": "pax", "value": "184,000"}, {"label": "score", "value": "4.3/5"}]}},
        {"i": 1, "x": 0.10, "y": 0.32, "w": 0.80, "h": 0.18, "form": "cards",
         "block": {"type": "cards", "items": [{"title": "A", "text": "one"}]}},
        {"role": "title", "x": 0.05, "y": 0.08, "w": 0.9, "h": 0.1, "text": "Q3"},
    ]
    pg = {"blocks": [boxes[0]["block"], boxes[1]["block"]]}
    got = craft.mend(boxes, pg)
    title = next(b for b in got if b.get("role") == "title")
    assert float(title.get("size") or 0) >= 14
    body = [b for b in got if isinstance(b.get("i"), int)]
    assert not craft.overlap(body[0], body[1])


def test_bad_picks_up_craft_warns_so_repair_runs():
    report = {"slides": [{"i": 0, "issues": [
        {"rule": "min_font", "severity": "warn", "msg": "text at 10.64px"},
        {"rule": "text_overlap", "severity": "fail", "msg": "184,000 overlaps 4.3/5"},
        {"rule": "rhythm", "severity": "warn", "msg": "ignore"},
    ]}]}
    bad = P._bad(report)
    rules = {x["rule"] for x in bad[0]}
    assert "min_font" in rules and "text_overlap" in rules and "rhythm" not in rules
    assert P._open_line(0, bad[0], 1, 4, "en").startswith("page 2:")
    assert "text" in P._open_line(0, bad[0], 1, 4, "en")
    assert P._open_line(0, bad[0], 1, 4, "zh").startswith("第 ")


def test_proof_keeps_ferry_figures_and_dates():
    facts = [
        {"id": "H1", "type": "info", "text": "Passengers carried in Q3: 184,000, up from 160,000", "when": "", "src": ["L1"]},
        {"id": "H2", "type": "info", "text": "Ticket revenue in Q3: 2.76 million", "when": "", "src": ["L2"]},
        {"id": "H3", "type": "info", "text": "Option A: replace the gearboxes for 480,000", "when": "", "src": ["L3"]},
        {"id": "H4", "type": "info", "text": "Approve the gearbox replacement: board, by 21 October 2026", "when": "", "src": ["L4"]},
        {"id": "H5", "type": "info", "text": "Open a second ticket gate: by 15 November 2026", "when": "", "src": ["L5"]},
    ]
    lines = {f"L{i}": f["text"] for i, f in enumerate(facts, 1)}
    pr = deck_like.Proof(facts, lines, "en")
    assert pr.ok("480,000", ["H1"], "options")
    assert pr.ok("2.76", ["H1"], "revenue")
    assert pr.ok("2.76 million", ["H1"], "revenue")
    assert pr.ok("21 October 2026", ["H1"], "next")
    assert pr.ok("21 Oct 2026", ["H1"], "next")
    assert pr.ok("15 November 2026", ["H1"], "next")
    assert pr.ok("24,000", ["H1"], "delta")
    assert "480,000" in NOTES and "21 October 2026" in NOTES
    for invented in ("999,000", "77", "3.5 million", "1,234"):
        assert not pr.ok(invented, ["H1"], "fake"), invented
    assert not pr.ok("4 July 2026", ["H1"], "unknown date")
    assert not pr.ok("2,026", ["H1"], "comma year")
    assert pr.ok("Approve the gearbox replacement by 21 October 2026", ["H1"], "prose")
    assert pr.ok("21 October", ["H1"], "yearless")
    assert pr.ok("by 21 October", ["H1"], "yearless")
    assert not deck_like._date_keys("117.7 Oct 108.2 Nov")
    assert not pr.ok("12 October", ["H1"], "invented day")
    assert not pr.ok("01 November 2026", ["H1"], "invented date")
    assert pr.ok("Ticket revenue rose", ["H1"], "reword")
    assert pr.ok("Engine tuning cut fuel costs", ["H1"], "heading")
    assert pr.ok("positive ROI", ["H1"], "figure-free")
    assert pr.ok("Punctuality improved markedly.", ["H1"], "reword")
    assert pr.ok("乘客量显著增长", ["H1"], "zh heading")
    assert not pr.ok("0", ["H1"], "filler zero")
    pg = {"title": "Approve Option A for 480,000 by 21 October 2026",
          "blocks": [{"type": "cards", "src": ["H1"], "items": [
              {"title": "Cost", "text": "480,000"},
              {"title": "When", "text": "21 October 2026"},
              {"title": "Invented", "text": "999999"}]}]}
    P.prove(pg, pr, "page 1", True)
    blob = str(pg)
    assert "480,000" in blob and "21 October 2026" in blob
    assert "999999" not in blob
    titled = {"title": "Volume grew by 15%", "message": "Volume grew by 15%",
              "blocks": [{"type": "chart", "src": ["H1"], "chart": "column",
                          "categories": ["Q3", "Q4"], "values": [184000, 0]}]}
    P.prove(titled, pr, "page 2", True)
    assert "15%" not in (titled.get("title") or "")
    assert titled.get("title")
    assert "15%" not in (titled.get("message") or "")
    assert titled.get("blocks")
    kept = str(titled["blocks"])
    assert "184000" in kept or "184,000" in kept


def test_proof_on_ferry_notes_is_fast_and_strict():
    import time
    lines = {f"L{i}": ln for i, ln in enumerate(NOTES.splitlines(), 1) if ln.strip()}
    facts = [{"id": f"H{i}", "type": "info", "text": t, "when": "", "src": [k]}
             for i, (k, t) in enumerate(lines.items(), 1)]
    t0 = time.perf_counter()
    pr = deck_like.Proof(facts, lines, "en")
    for _ in range(80):
        assert pr.ok("480,000", ["H1"], "t")
        assert pr.ok("2.76", ["H1"], "t")
        assert pr.ok("2.76 million", ["H1"], "t")
        assert pr.ok("21 October 2026", ["H1"], "t")
        assert pr.ok("15 November 2026", ["H1"], "t")
        assert not pr.ok("999,000", ["H1"], "t")
        assert not pr.ok("77", ["H1"], "t")
        assert not pr.ok("3.5 million", ["H1"], "t")
        assert not pr.ok("1,234", ["H1"], "t")
    assert time.perf_counter() - t0 < 1.0


def test_lessons_record_from_a_front_page_report(tmp_path, monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_LESSONS", raising=False)
    empty = {"slides": None, "fails": 7, "open": ["page 2: text is too small"]}
    assert lessons.record("deck", list(empty.get("deck_issues") or []), store=tmp_path) == 0
    report = {"slides": [{"i": 1, "issues": [{"rule": "min_font", "severity": "fail", "msg": "text at 10.64px"}]}],
              "deck_issues": []}
    issues = list(report.get("deck_issues") or [])
    for s in report.get("slides") or []:
        issues.extend(s.get("issues") or [])
    assert lessons.record("deck", issues, store=tmp_path) == 1
    lessons.record("deck", issues, store=tmp_path)
    assert lessons.preamble("deck", store=tmp_path)


def test_photos_search_by_default_off_ascend_and_photo_words_opt_in(monkeypatch, tmp_path):
    from deck_engine.studio import provider
    monkeypatch.setattr(provider, "which", lambda: "gemini")
    monkeypatch.setattr(provider, "destination", lambda: "gemini")
    monkeypatch.delenv("DECK_STUDIO_PHOTOS", raising=False)
    assert photos.allowed() is True
    monkeypatch.setattr(provider, "which", lambda: "ascend")
    monkeypatch.setattr(provider, "destination", lambda: "ascend")
    assert photos.allowed() is False
    assert photos.allowed(True) is True
    assert desk.PHOTO_ASK.search("swiss-grid with photos of the ferries")
    seen = []

    def fake_search(q, n=8):
        seen.append(q)
        return [{"id": "o1", "title": "Ferry", "full": "https://upload.wikimedia.org/f.jpg",
                 "page": "https://commons.wikimedia.org/wiki/File:A_very_long_source_path_that_must_stay_in_the_credit",
                 "licence": "CC0", "credit": "Photo: Example, CC0", "provider": "Wikimedia Commons"}]

    monkeypatch.setattr(photos, "search", fake_search)
    monkeypatch.setattr(photos, "pick", lambda q, hits, ask=None: hits[0])
    monkeypatch.setattr(photos, "take", lambda c: (c["title"], b"x", f"{c['title']}; {c['credit']}; source {c['page']}"))
    d = tmp_path / "p"
    d.mkdir()
    proj = {"files": [], "pictures": [], "about": "ferry"}
    monkeypatch.setattr(photos, "allowed", lambda opt_in=False: True)
    got = desk._pictures(d, proj, "with photos of the ferries", ask=lambda *a, **k: {"i": 1})
    assert got and "commons.wikimedia.org/wiki/File:A_very_long_source_path_that_must_stay_in_the_credit" in got[0][2]
    assert seen


def test_photo_credit_keeps_the_full_source_url():
    choice = {"title": "Ferry", "full": "https://upload.wikimedia.org/f.jpg",
              "page": "https://commons.wikimedia.org/wiki/File:Passenger_ferry_crossing_a_harbour_at_dusk_in_autumn",
              "licence": "CC0", "credit": "Photo: Example, CC0"}
    about = f"{choice['title']}; {choice['credit']}; source {choice['page']}"
    got = P.tidy({"type": "image", "pic": "P1", "caption": "Ferry", "src": ["H1"]},
                 {"P1": {"uri": "data:image/jpeg;base64,xx", "about": about, "whole": False}})
    assert got and choice["page"] in got["credit"]
    assert not got["credit"].endswith("...")


def test_offered_designs_are_not_a_user_preference(tmp_path):
    library.add_change(tmp_path, "offered 3 designs pack swiss-grid", "deck", "swiss-grid")
    library.add_change(tmp_path, "kept this layout (design)", "deck", "swiss-grid")
    changes = tmp_path / "library" / "changes.jsonl"
    text = changes.read_text(encoding="utf-8") if changes.is_file() else ""
    assert "offered 3 designs" not in text
    assert "kept this layout" in text


def test_write_places_at_most_design_tries(monkeypatch, tmp_path):
    monkeypatch.setenv("DECK_STUDIO_DESIGNS", "3")
    monkeypatch.setenv("DECK_STUDIO_DESIGN_TRIES", "2")
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_PHOTOS", "0")
    placed = []
    facts = [
        {"id": "H1", "type": "info", "text": "Passengers carried in Q3: 184,000, up from 160,000", "when": "", "src": ["L1"]},
        {"id": "H2", "type": "info", "text": "Ticket revenue in Q3: 2.76 million", "when": "", "src": ["L1"]},
        {"id": "H3", "type": "info", "text": "Option A: replace the gearboxes for 480,000", "when": "", "src": ["L1"]},
        {"id": "H4", "type": "info", "text": "Approve the gearbox replacement: board, by 21 October 2026", "when": "", "src": ["L1"]},
    ]

    def ask(system, prompt, need):
        if need == "pages":
            return {"title": "Q3 Operations Review", "subtitle": "", "asks": [], "pages": [
                {"chapter": "", "title": "Strong passenger volume", "point": "184000", "facts": ["H1", "H2"], "shows": ["kpi"], "pics": []},
                {"chapter": "", "title": "Approve Option A for 480,000", "point": "480000", "facts": ["H3", "H4"], "shows": ["options"], "pics": []},
            ]}
        if need == "blocks":
            title = "Approve Option A for 480,000" if "Option" in prompt else "Strong passenger volume"
            items = [{"label": "Cost", "value": "480,000"}, {"label": "When", "value": "21 October 2026"}] if "Option" in prompt else [{"label": "Passengers", "value": "184,000"}, {"label": "Revenue", "value": "2.76"}]
            src = ["H3", "H4"] if "Option" in prompt else ["H1", "H2"]
            return {"title": title, "subtitle": "", "message": title, "takeaway": "Board to decide", "notes": "",
                    "blocks": [{"type": "kpis", "src": src, "items": items},
                               {"type": "cards", "src": src, "items": [{"title": "Next", "text": "21 October 2026"}]}]}
        if need == "concepts":
            return {"concepts": [{"name": "Rail", "idea": "left rail"}, {"name": "Strip", "idea": "kpi strip"}]}
        return {}

    def compose(pg, *a, **k):
        placed.append(k.get("variant", 0))
        pg = copy.deepcopy(pg)
        pg["own"] = {"layout": "canvas", "boxes": [
            {"role": "title", "x": 0.05, "y": 0.08, "w": 0.9, "h": 0.1, "size": 36, "text": pg.get("title")},
            *[{"i": i, "x": 0.05, "y": 0.3, "w": 0.9, "h": 0.4, "form": b.get("type")} for i, b in enumerate(pg.get("blocks") or [])],
        ]}
        return pg

    def finish(pages, *a, **k):
        fails = 0 if pages and (pages[0].get("own") or {}).get("boxes") else 9
        return {"spec": {"style": {"pack": "swiss-grid"}, "slides": [{"title": p.get("title")} for p in pages]},
                "pages": pages, "boxes": [], "first": 1,
                "report": {"ok": not fails, "pages": len(pages), "score": 80, "fails": fails, "open": [],
                           "slides": [{"i": 0, "issues": []}], "deck_issues": []}}

    monkeypatch.setattr(P, "compose", compose)
    monkeypatch.setattr(P, "finish", finish)
    out = P.write([("ferry-notes.md", NOTES)], [],
                  "Make a 4-page slide deck for the board on the Q3 operations review.",
                  ask, "en", facts, pages=2, style={"pack": "swiss-grid"}, seed=1, design=True)
    assert len(placed) == 2 * 2
    assert "480,000" in str(out.get("pages")) or "480,000" in str(out)
    alts = out.get("alts") or []
    assert all(int((a.get("report") or {}).get("fails") or 0) <= int((out.get("report") or {}).get("fails") or 0) for a in alts)
    if alts:
        assert all(craft.distinct(a["pages"], out["pages"]) for a in alts)


def test_write_uses_model_layouts_and_splits_only_as_last_resort(monkeypatch, tmp_path):
    monkeypatch.setenv("DECK_STUDIO_DESIGNS", "2")
    monkeypatch.setenv("DECK_STUDIO_DESIGN_TRIES", "2")
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_PHOTOS", "0")
    facts = [
        {"id": "H1", "type": "info", "text": "Passengers carried in Q3: 184,000, up from 160,000", "when": "", "src": ["L1"]},
        {"id": "H2", "type": "info", "text": "Ticket revenue in Q3: 2.76 million", "when": "", "src": ["L1"]},
    ]
    split_at = []
    real = P.split_page

    def ask(system, prompt, need):
        if need == "pages":
            return {"title": "Q3", "pages": [
                {"title": "Volume", "point": "184000", "facts": ["H1", "H2"], "shows": ["kpi"], "pics": []}]}
        if need == "blocks":
            return {"title": "Volume", "blocks": [
                {"type": "kpis", "src": ["H1"], "items": [{"label": "Pax", "value": "184,000"}]}]}
        if need == "concepts":
            return {"concepts": [{"name": "Rail", "idea": "left rail"}, {"name": "Band", "idea": "dark band"}]}
        return {}

    def finish(pages, *a, **k):
        return {"spec": {"style": {"pack": "swiss-grid"}, "slides": [{"title": p.get("title")} for p in pages]},
                "pages": pages, "boxes": [], "first": 1,
                "report": {"ok": True, "pages": len(pages), "score": 80, "fails": 0, "open": [],
                           "slides": [{"i": 0, "issues": []}], "deck_issues": []}}

    def compose_distinct(pg, *a, **k):
        v = k.get("variant", 0)
        pg = copy.deepcopy(pg)
        x = 0.05 if v == 0 else 0.55
        pg["own"] = {"layout": "canvas", "boxes": [
            {"role": "title", "x": x, "y": 0.08, "w": 0.4, "h": 0.1, "size": 36},
            {"i": 0, "x": x, "y": 0.3, "w": 0.4, "h": 0.5, "form": "kpis"}]}
        return pg

    monkeypatch.setattr(P, "split_page", lambda pg, v: split_at.append(v) or real(pg, v))
    monkeypatch.setattr(P, "compose", compose_distinct)
    monkeypatch.setattr(P, "finish", finish)
    P.write([("ferry-notes.md", NOTES)], [], "a Q3 review", ask, "en", facts, pages=1,
            style={"pack": "swiss-grid"}, seed=1, design=True)
    assert split_at == []


def test_english_skill_guide_has_no_leading_chinese(tmp_path):
    sk = skillbook.get(tmp_path, "weekly-report")
    import re
    g = skillbook.guide(sk, "en")
    assert g and ("Weekly" in g or "week" in g.lower())
    assert not re.search(r"^[\u4e00-\u9fff]", g)
    assert "汇报" not in g[:20]


def test_house_figures_accept_rescaled_table_cells():
    ok = K.Figures("North Pier 24,000 26,500 23,000\nOld Quay 17,000 19,500 18,500")
    assert ok.ok("17000")
    assert ok.ok("17.0")
    assert ok.ok("18.5")
    assert ok.ok("18500")


def test_dress_stops_early_when_no_house_design_fits(tmp_path, monkeypatch):
    pages = [{"title": f"p{i}", "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]}],
              "facts": []} for i in range(4)]
    n = [0]

    def onto(*a, **k):
        n[0] += 1
        return None

    tpl = {"ref": "h1", "moment": "kpi_dashboard", "polished": False, "native": {}, "bg": "", "item": ""}
    monkeypatch.setattr(hand, "designs", lambda store: [tpl])
    monkeypatch.setattr(hand, "_onto", onto)
    monkeypatch.setattr(K, "rank", lambda *a, **k: [tpl])
    done, kb, kept, refused = hand.dress(pages, [0, 1, 2, 3], 1, "t", "en", {}, {}, tmp_path, lambda *a: {}, None, lambda t: None)
    assert done == [] and n[0] <= 2
    assert len(kept) >= 2
    assert isinstance(refused, list)


def test_time_budget_default_is_bounded():
    assert 30 <= P.time_budget() <= 600


def test_finish_saves_when_preview_hits_the_budget(monkeypatch):
    pg = {"title": "Volume", "k": 1, "blocks": [{"type": "kpis", "items": [{"label": "Pax", "value": "184,000"}]}]}
    n = [0]

    def boom(spec, until=None):
        n[0] += 1
        raise TimeoutError("time budget")

    monkeypatch.setattr(P, "_preview", boom)
    out = P.finish([pg], {"title": "t"}, "en", {"pack": "swiss-grid"}, 1, "src",
                   lambda t: None, None, 2, False, 5, time.time() + 30)
    assert n[0] == 1
    assert out["spec"]["slides"] and out["pages"]
    assert out["report"].get("timed_out")
    assert out["report"]["ok"] is False
    assert (out["report"].get("fails") or 0) >= 1
    assert out["report"].get("score") is None


def test_any_canvas_keeps_a_mixed_design():
    left = [{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.5, "form": "table"}]
    right = [{"i": 0, "x": 0.55, "y": 0.3, "w": 0.4, "h": 0.5, "form": "cards"}]
    main = [_pg(left), _pg(left, "B")]
    mixed = [_pg(right), {"title": "B", "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]}], "k": 1}]
    assert P.any_canvas(mixed) and not P.canvas_alt(mixed)
    kept = P.ensure_variety([main, mixed])
    assert craft.distinct(kept[1], main)


def test_write_keeps_partial_canvas_alternatives(monkeypatch, tmp_path):
    monkeypatch.setenv("DECK_STUDIO_DESIGNS", "3")
    monkeypatch.setenv("DECK_STUDIO_DESIGN_TRIES", "3")
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_PHOTOS", "0")
    facts = [
        {"id": "H1", "type": "info", "text": "Passengers carried in Q3: 184,000, up from 160,000", "when": "", "src": ["L1"]},
        {"id": "H2", "type": "info", "text": "Ticket revenue in Q3: 2.76 million", "when": "", "src": ["L1"]},
    ]
    seen = []

    def ask(system, prompt, need):
        if need == "pages":
            return {"title": "Q3", "pages": [
                {"title": "Volume", "point": "184000", "facts": ["H1"], "shows": ["kpi"], "pics": []},
                {"title": "Revenue", "point": "2760000", "facts": ["H2"], "shows": ["kpi"], "pics": []}]}
        if need == "blocks":
            title = "Revenue" if "Revenue" in prompt else "Volume"
            val = "2.76 million" if title == "Revenue" else "184,000"
            src = ["H2"] if title == "Revenue" else ["H1"]
            return {"title": title, "blocks": [{"type": "kpis", "src": src, "items": [{"label": "n", "value": val}]}]}
        if need == "concepts":
            return {"concepts": [{"name": "Rail", "idea": "left rail"}, {"name": "Band", "idea": "dark band"},
                                 {"name": "Strip", "idea": "kpi strip"}]}
        return {}

    def compose(pg, *a, **k):
        v = k.get("variant", 0)
        pg = copy.deepcopy(pg)
        if v == 2 and "Revenue" in str(pg.get("title") or ""):
            return pg
        x = 0.05 + v * 0.22
        pg["own"] = {"layout": "canvas", "boxes": [
            {"role": "title", "x": x, "y": 0.08, "w": 0.4, "h": 0.1, "size": 36},
            {"i": 0, "x": x, "y": 0.3, "w": 0.4, "h": 0.5, "form": "kpis"}]}
        return pg

    def finish(pages, *a, **k):
        seen.append(pages)
        return {"spec": {"style": {"pack": "swiss-grid"}, "slides": [{"title": p.get("title")} for p in pages]},
                "pages": pages, "boxes": [], "first": 1,
                "report": {"ok": True, "pages": len(pages), "score": 80, "fails": 0, "open": [],
                           "slides": [{"i": 0, "issues": []}], "deck_issues": []}}

    monkeypatch.setattr(P, "compose", compose)
    monkeypatch.setattr(P, "finish", finish)
    out = P.write([("ferry-notes.md", NOTES)], [], "a Q3 review", ask, "en", facts, pages=2,
                  style={"pack": "swiss-grid"}, seed=1, design=True)
    assert len(seen) >= 2
    assert 1 + len(out.get("alts") or []) >= 2


def test_dress_stops_on_time_budget(tmp_path, monkeypatch):
    pages = [{"title": f"p{i}", "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]}],
              "facts": []} for i in range(3)]
    n = [0]
    tpl = {"ref": "h1", "moment": "kpi_dashboard", "polished": False, "native": {}, "bg": "", "item": ""}
    monkeypatch.setattr(hand, "designs", lambda store: [tpl])
    monkeypatch.setattr(hand, "_onto", lambda *a, **k: n.__setitem__(0, n[0] + 1) or None)
    monkeypatch.setattr(K, "rank", lambda *a, **k: [tpl])
    done, kb, kept, refused = hand.dress(pages, [0, 1, 2], 1, "t", "en", {}, {}, tmp_path, lambda *a: {}, None,
                                lambda t: None, until=time.time() - 1)
    assert n[0] == 0 and done == [] and len(kept) == 3
    assert refused == []


def test_house_reserve_leaves_time_inside_the_budget():
    assert 8 <= P.house_reserve(180) <= 90
    assert P.house_reserve(180) < 180
    assert P.house_reserve(30) < 30


def test_pick_designs_ranks_timed_out_last():
    left = [{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.5, "form": "table"}]
    right = [{"i": 0, "x": 0.55, "y": 0.3, "w": 0.4, "h": 0.5, "form": "cards"}]
    clean = {"pages": [_pg(left), _pg(left, "B")], "report": {"fails": 2, "ok": False}}
    timed = {"pages": [_pg(right), _pg(right, "B")],
             "report": {"fails": 0, "ok": True, "timed_out": True, "score": 0}}
    out, alts = P.pick_designs([timed, clean])
    assert out is clean
    assert timed not in alts


def test_provider_timeout_is_capped_by_the_deadline(monkeypatch):
    from deck_engine.studio import provider
    monkeypatch.setenv("DECK_STUDIO_PROVIDER_TIMEOUT", "900")
    was = provider.deadline
    try:
        provider.deadline = time.time() + 3
        assert provider.timeout() <= 3.05
        provider.deadline = time.time() + 400
        assert provider.timeout() <= 60.05
        provider.deadline = time.time() - 1
        n = provider.timeout()
        assert 0 < n <= min(provider.CALL_MIN, 60) + 0.05
    finally:
        provider.deadline = was


def test_kb_first_refuses_a_timed_out_house(tmp_path, monkeypatch):
    r = {"pages": [_pg([{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.5, "form": "kpis"}])],
         "plan": {"title": "t"}, "first": 1, "spec": {"style": {"pack": "swiss-grid"}},
         "report": {"fails": 1, "ok": False}}
    monkeypatch.setattr(hand, "kb_first", lambda s: True)
    monkeypatch.setattr(hand, "dress", lambda *a, **k: ([1], 1, [], []))
    monkeypatch.setattr(P, "finish", lambda *a, **k: {
        "pages": r["pages"], "report": {"timed_out": True, "fails": 4, "ok": False}})
    assert desk._kb_first(tmp_path, r, "en", {}, 1, "src", [], lambda t: None, None) is r


def test_chart_fills_from_cited_data_fact_and_keeps_good_values():
    facts = [{"id": "H1", "type": "data",
              "text": "Monthly loans：Central = 312000；Orchard = 287000；Harbour = 198000",
              "when": "", "src": ["L1"]}]
    pr = deck_like.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"title": "Loans by branch", "blocks": [
        {"type": "chart", "chart": "column", "src": ["H1"], "categories": ["Central", "Orchard", "Harbour"],
         "values": [0, 0, 999]}]}
    got = P.bind_page(got, {f["id"]: f for f in facts})
    P.prove(got, pr, "page 1", True)
    vals = got["blocks"][0].get("values") or []
    assert vals == [312000, 287000, 198000]


def test_ground_drops_unsupported_claims_and_keeps_headings():
    pages = [{"title": "Q3 Operations", "message": "The board approved a dividend increase",
              "takeaway": "Ticket revenue rose", "facts": ["H1"],
              "blocks": [{"type": "cards", "src": ["H1"],
                          "items": [{"title": "Fleet", "text": "Management will close the Old Quay route next spring."}]}]}]
    facts = [{"id": "H1", "type": "info", "text": "Ticket revenue in Q3: 2.76 million", "when": "", "src": ["L1"]}]
    P.ground(pages, facts, lambda s, p, n: {"bad": [0, 2]})
    assert pages[0]["title"] == "Q3 Operations"
    assert pages[0]["message"] == ""
    assert pages[0]["takeaway"] == "Ticket revenue rose"
    assert pages[0]["blocks"][0]["items"][0]["text"] == ""
    assert pages[0]["blocks"][0]["items"][0]["title"] == "Fleet"


def test_dress_records_why_a_candidate_was_refused(tmp_path, monkeypatch):
    pages = [{"title": "p0", "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]}], "facts": []}]
    tpl = {"ref": "h1", "moment": "kpi_dashboard", "polished": False, "native": {}, "bg": "", "item": ""}
    seen = []

    def onto(*a, **k):
        refused = k.get("refused") if k.get("refused") is not None else (a[12] if len(a) > 12 else None)
        if refused is not None:
            refused.append({"page": 1, "ref": "h1", "why": "craft overlap"})
            seen.append("refused")
        return None

    monkeypatch.setattr(hand, "designs", lambda store: [tpl])
    monkeypatch.setattr(hand, "_onto", onto)
    monkeypatch.setattr(K, "rank", lambda *a, **k: [tpl])
    done, kb, kept, refused = hand.dress(pages, [0], 1, "t", "en", {}, {}, tmp_path, lambda *a: {}, None, lambda t: None)
    assert done == [] and kept
    assert refused and "overlap" in refused[0]["why"]
    assert seen


def test_make_keeps_every_planned_page_after_slow_read_and_empty_blocks(tmp_path, monkeypatch):
    """desk._make: a slow read must not abort, and an empty page answer is filled from its facts."""
    from deck_engine.studio import same
    from deck_engine import engine

    monkeypatch.setenv("DECK_STUDIO_TIME", "30")
    monkeypatch.setenv("DECK_STUDIO_DESIGNS", "2")
    monkeypatch.setenv("DECK_STUDIO_DESIGN", "0")
    monkeypatch.setenv("DECK_STUDIO_KB_FIRST", "0")
    monkeypatch.setenv("DECK_STUDIO_JUDGE", "0")
    monkeypatch.setenv("DECK_STUDIO_PHOTOS", "0")
    monkeypatch.setenv("DECK_STUDIO_PARALLEL", "1")
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))

    clock = {"t": 1000.0}

    def now():
        return clock["t"]

    monkeypatch.setattr(desk.time, "time", now)
    monkeypatch.setattr("deck_engine.studio.provider.time.time", now)
    monkeypatch.setattr("deck_engine.studio.pagewise.time.time", now)

    facts = [
        {"id": "H1", "type": "info", "text": "Central loans 312000 this year versus 287000 last year", "when": "", "src": ["L1"]},
        {"id": "H2", "type": "info", "text": "Membership satisfaction 4.2 of 5", "when": "", "src": ["L1"]},
        {"id": "H3", "type": "data", "text": "Monthly loans：Central = 312000；Orchard = 287000", "when": "", "src": ["L1"]},
        {"id": "H4", "type": "info", "text": "Option A extend Saturday hours for 48000", "when": "", "src": ["L1"]},
        {"id": "H5", "type": "info", "text": "Next steps by 30 July 2026, 28 August 2026, 15 September 2026, 31 October 2026", "when": "", "src": ["L1"]},
    ]
    lines = {f"L{i}": f["text"] for i, f in enumerate(facts, 1)}

    def slow_facts(*a, **k):
        clock["t"] += 200
        return facts, lines

    monkeypatch.setattr(desk, "_facts", slow_facts)
    monkeypatch.setattr(desk, "ready", lambda: True)
    monkeypatch.setattr(same.ai, "ready", lambda: (True, "stub"))

    planned = [
        {"chapter": "", "title": "Summary of loans", "point": "up", "facts": ["H1", "H2"], "shows": ["kpi"], "pics": []},
        {"chapter": "", "title": "Branch performance", "point": "mix", "facts": ["H3"], "shows": ["trend"], "pics": []},
        {"chapter": "", "title": "Strategic options", "point": "choose", "facts": ["H4"], "shows": ["options"], "pics": []},
        {"chapter": "", "title": "Roadmap with next steps", "point": "dates", "facts": ["H5"], "shows": ["schedule"], "pics": []},
    ]

    def ask(system, prompt, max_tokens=8000, need=None):
        if need == "pages":
            return {"title": "Library Review", "subtitle": "", "asks": [], "pages": planned}
        if need == "blocks":
            if "Strategic options" in prompt or "Roadmap" in prompt or '"blocks": []' in prompt:
                return {"title": "", "blocks": []}
            if "Branch" in prompt:
                return {"title": "Branch performance", "message": "Two sites carry the loans",
                        "takeaway": "", "notes": "",
                        "blocks": [{"type": "chart", "chart": "column", "src": ["H3"],
                                    "categories": ["Central", "Orchard"], "values": []}]}
            return {"title": "Summary of loans", "message": "Central loans 312000",
                    "takeaway": "", "notes": "",
                    "blocks": [{"type": "kpis", "src": ["H1", "H2"],
                                "items": [{"label": "Central", "value": "312000"},
                                          {"label": "Last year", "value": "287000"}]},
                               {"type": "cards", "src": ["H1"],
                                "items": [{"title": "Central", "text": "312000 this year"},
                                          {"title": "Last year", "text": "287000 last year"}]}]}
        if need == "bad":
            return {"bad": []}
        return {}

    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", ask)

    def fake_preview(spec, shots=None, width=None):
        n = len(spec.get("slides") or [])
        return {"images": {i: b"\xff\xd8\xff\xd9" for i in range(n)},
                "report": {"ok": True, "pages": n, "score": 80, "fails": 0, "open": [],
                           "slides": [{"i": i, "issues": []} for i in range(n)], "deck_issues": []}}

    monkeypatch.setattr(engine, "preview", fake_preview)
    monkeypatch.setattr(engine, "render", lambda *a, **k: {"files": {"deck.pptx": b"PK\x03\x04"}})

    pid = same.new_project(tmp_path, "library", "")["id"]
    notes = tmp_path / "notes.md"
    notes.write_text("Central loans 312000 this year versus 287000 last year. "
                     "Membership satisfaction 4.2 of 5. Monthly loans Central 312000 Orchard 287000. "
                     "Option A extend Saturday hours for 48000. "
                     "Next steps by 30 July 2026, 28 August 2026, 15 September 2026, 31 October 2026.\n" * 2, "utf-8")
    same.add_file(tmp_path, pid, "notes.md", notes)
    b = {"make": "deck", "kind": "", "way": "new", "lang": "en", "request": "Make a board review of the library",
         "title": "Library Review", "pages": 4, "web": False, "said": "Make a board review of the library"}
    rid = desk._make(tmp_path, pid, b, "", lambda t: None, None)
    pages = desk._read(tmp_path / "same" / "projects" / pid / "runs" / rid / "pages.json")["pages"]
    assert len(pages) == 4
    assert all(p.get("blocks") for p in pages)
    titles = " ".join(p.get("title") or "" for p in pages)
    assert "Strategic" in titles or "48000" in str(pages) or "Option" in str(pages)
    assert "July" in str(pages) or "Roadmap" in titles or "October" in str(pages)


def test_photos_search_from_public_network():
    import socket
    try:
        ip = socket.getaddrinfo("commons.wikimedia.org", 443)[0][4][0]
    except OSError:
        pytest.skip("DNS offline")
    if str(ip).startswith("198.18."):
        pytest.skip("DNS sinkhole 198.18; live photo search was stub-tested")
    try:
        hits = photos.search("passenger ferry harbour", 3)
    except photos.PhotoError as e:
        pytest.skip(str(e)[:80])
    if not hits:
        pytest.skip("no openly licensed ferry photo from this network")
    assert hits[0]["full"].startswith("https://")
    assert hits[0].get("licence")
