"""Templates must reach the final pages: real fills, overflow, variety, local KB install.

Invented fixtures only. No company pack is committed.
"""
from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

from deck_engine.studio.learnkit import pack
from deck_engine.studio.work import brief as B
from deck_engine.studio.work import desk
from deck_engine.studio.work import front
from tests.scenarios_generation import papers as P
from tests.scenarios_generation.harness import content_slides, make_deck, new_store, patch_model, slide_text


def _families(spec: dict) -> list[str]:
    out = []
    for s in content_slides(spec):
        kinds = tuple(sorted({b.get("type") or "" for b in s.get("blocks") or []}))
        out.append(f"{s.get('layout') or 'auto'}|{kinds}")
    return out


def _overflow_fails(spec: dict) -> list[str]:
    from deck_engine import engine
    rep = engine.preview(spec, shots=[])["report"]
    return [x.get("msg") or x.get("rule") for s in rep.get("slides") or [] for x in s.get("issues") or []
            if x.get("severity") == "fail" and x.get("rule") in ("overflow", "off_slide", "out_of_bounds", "min_font", "overlap")]


def test_kept_and_deleted_forms_tilt_the_local_taste(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    from deck_engine.studio.learnkit import feedback
    feedback.record(tmp_path, "form-kept", "keep")
    feedback.record(tmp_path, "form-kept", "keep")
    feedback.record(tmp_path, "form-gone", "replace")
    taste = front._form_taste()
    assert taste["form-kept"][0] > taste["form-kept"][1]
    assert taste["form-gone"][1] > taste["form-gone"][0]


def test_a_year_is_not_accepted_as_a_table_metric():
    notes = "2027年工作计划。停机小时从186降到120。"
    bad = {"layout": "table", "title": "停机小时从186降到120",
           "blocks": [{"type": "table", "columns": [{"key": "a", "label": "事项"}, {"key": "b", "label": "停机"}],
                       "rows": [{"a": "停机小时", "b": 2027}]}]}
    good = {"layout": "table", "title": "停机小时从186降到120",
            "blocks": [{"type": "table", "columns": [{"key": "a", "label": "事项"}, {"key": "b", "label": "停机", "format": "num"}],
                        "rows": [{"a": "停机小时", "b": 186}]}]}
    nested = {"layout": "panels", "title": "停机小时从186降到120",
              "blocks": [{"type": "panel", "blocks": [bad["blocks"][0]]}]}
    assert not front.figures_hold(bad, notes)
    assert not front.figures_hold(nested, notes)
    assert front.figures_hold(good, notes)


def test_looks_matches_several_pages():
    assert B.LOOKS.search("几种页面")
    assert B.LOOKS.search("多种页面")


def test_named_seed_and_user_enter_the_seed():
    assert desk._seed({"seed": 7, "user": "a", "project": "p", "request": "汇报"}) == 7
    a = desk._seed({"user": "ann", "project": "p1", "request": "工作汇报"})
    b = desk._seed({"user": "bo", "project": "p1", "request": "工作汇报"})
    assert a != b


def test_prose_pages_give_form_candidates():
    pages = [{"title": "岸桥巡检服务", "message": "每周点检。",
              "blocks": [{"type": "text", "text": "我们提供岸桥巡检、液压保养和备件保障。2026年点检1240台次。"}]}]
    got = front.got_from_pages(pages, "我们提供岸桥巡检、液压保养和备件保障。建议每周液压点检。请客户安排现场踏勘。")
    forms = front.formbank.pick(front.bank(), got, 4, 7)
    assert forms, f"prose request fitted 0 forms: {got}"


def test_rejected_form_is_not_recorded(monkeypatch):
    pages = [{
        "title": "停机小时从186降到120",
        "message": "液压泄漏要从72小时降到40小时。",
        "blocks": [{"type": "text", "text": "停机小时从186降到120。液压泄漏72小时。"}],
        "k": 1,
    }]
    forms = [
        {"id": "bad", "slide": {"layout": "panels", "blocks": []}},
        {"id": "good", "slide": {"layout": "stack", "blocks": []}},
    ]

    def fake_write(f, notes, ask, **k):
        if f["id"] == "bad":
            return ({"layout": "panels", "title": "夜班招聘",
                     "blocks": [{"type": "text", "text": "夜班增加4名持证技师。"}]}, [])
        return ({"layout": "stack", "title": "停机小时从186降到120",
                 "blocks": [{"type": "text", "text": "停机小时从186降到120。液压泄漏72小时。"}]}, [])

    monkeypatch.setattr(front.formbank, "write", fake_write)
    monkeypatch.setattr(front.formbank, "pick", lambda *a, **k: forms)
    monkeypatch.setattr(front.formbank, "fits", lambda *a, **k: True)
    monkeypatch.setattr(front, "bank", lambda: forms)
    monkeypatch.setattr(front, "_page_overflows", lambda *a, **k: False)
    out, info = front.dress_written(pages, "停机小时从186降到120。液压泄漏72小时。", lambda *a, **k: {}, 7, "zh")
    assert info["forms"] == ["good"], info
    assert (out[0].get("front") or {}).get("id") == "good"
    assert "bad" not in info["forms"]


def test_pack_roots_finds_a_local_release_zip_and_installs_it(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.delenv("DECK_STUDIO_KB_PACK", raising=False)
    monkeypatch.setattr(pack, "data_dir", lambda: tmp_path / "engine-home")
    monkeypatch.setattr(pack, "program_dir", lambda: tmp_path / "prog")
    (tmp_path / "engine-home").mkdir()
    (tmp_path / "prog").mkdir()
    rel = tmp_path / "kb-releases" / "2026.12.15-1"
    rel.mkdir(parents=True)
    slide = {"layout": "stack", "title": "虚构产能页",
             "blocks": [{"type": "cards", "items": [{"title": "北厂", "text": "产能稳住。"},
                                                    {"title": "南厂", "text": "检修按计划。"}]}]}
    dbp = tmp_path / "seed.sqlite"
    db = sqlite3.connect(dbp)
    db.execute("CREATE TABLE polished(ref TEXT PRIMARY KEY, status TEXT, slide TEXT, moment TEXT, "
               "doc_types TEXT, when_to_use TEXT, relation TEXT, needs TEXT, pattern TEXT, keywords TEXT)")
    db.execute("INSERT INTO polished VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("demo/p1", "done", json.dumps(slide), "kpi_dashboard", "[]", "when showing capacity",
                "capacity", "[]", "stack", "capacity"))
    db.commit()
    db.close()
    zpath = rel / "kb-pack-2026.12.15-1-full.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        z.write(dbp, "cases/templates/templates.sqlite")
    got = pack.install_local(tmp_path)
    assert got["ok"] and got["pages"] >= 1, got
    roots = pack.pack_roots(tmp_path)
    assert roots, "installed pack was not found"
    from deck_engine.studio.work import hand
    refs = [t["ref"] for t in hand.designs(tmp_path)]
    assert any(r.startswith("kb+/") for r in refs), refs


def test_pack_roots_installs_a_shared_release_zip_without_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.delenv("DECK_STUDIO_KB_PACK", raising=False)
    monkeypatch.setattr(pack, "data_dir", lambda: tmp_path / "engine-home")
    monkeypatch.setattr(pack, "program_dir", lambda: tmp_path / "prog")
    (tmp_path / "engine-home").mkdir()
    (tmp_path / "prog").mkdir()
    rel = tmp_path / "kb-releases" / "2026.12.15-1"
    rel.mkdir(parents=True)
    spec = {"archetype": "kpi_dashboard",
            "slots": [{"id": "t", "role": "title"}, {"id": "k1", "role": "kpi"},
                      {"id": "b1", "role": "body"}, {"id": "b2", "role": "body"}]}
    spec_id = "ab" + "c" * 62
    zpath = rel / "kb-pack-2026.12.15-1-full.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        z.writestr("manifest.json", json.dumps({"pages": [{"id": "p1", "spec": spec_id}]}))
        z.writestr(f"objects/{spec_id[:2]}/{spec_id}", json.dumps(spec))
    got = pack.install_local(tmp_path)
    assert got["ok"] and got["how"] == "zip-shared" and got["pages"] >= 1, got
    assert pack.pack_roots(tmp_path)
    from deck_engine.studio.work import hand
    refs = [t["ref"] for t in hand.designs(tmp_path)]
    assert any(r.startswith("kb+/") for r in refs), refs


def test_pack_roots_finds_an_installed_shared_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.delenv("DECK_STUDIO_KB_PACK", raising=False)
    monkeypatch.setattr(pack, "data_dir", lambda: tmp_path / "engine-home")
    monkeypatch.setattr(pack, "program_dir", lambda: tmp_path / "prog")
    (tmp_path / "engine-home").mkdir()
    (tmp_path / "prog").mkdir()
    page = tmp_path / "kb" / "shared" / "abcd1234ef00"
    page.mkdir(parents=True)
    (page / "p001.json").write_text(json.dumps({
        "archetype": "kpi_dashboard",
        "slots": [{"id": "t", "role": "title"}, {"id": "k1", "role": "kpi"}, {"id": "k2", "role": "kpi"},
                  {"id": "b1", "role": "body"}, {"id": "b2", "role": "body"}],
    }), "utf-8")
    got = pack.install_local(tmp_path)
    assert got["ok"] and got["how"] == "shared", got
    assert pack.pack_roots(tmp_path)


def test_written_plan_uses_real_fills_and_does_not_overflow(tmp_path, monkeypatch):
    store = new_store(tmp_path, monkeypatch)
    patch_model(monkeypatch)
    got = make_deck(store, "做一份工作汇报胶片", [("计划.md", P.PLAN)], seed=7)
    assert got.get("ok"), got.get("error")
    pages = (got.get("pages") or {}).get("pages") or []
    report = got.get("report") or {}
    fills = report.get("fills") or report.get("forms") or []
    real = [p for p in pages if (p.get("front") or {}).get("kind") == "form" or str(p.get("ref") or "").startswith("kb+/")]
    content = content_slides(got["spec"])
    assert content, "no content pages"
    ratio = len(real) / max(1, len(pages) or len(content))
    assert ratio >= 0.6, f"real fill ratio {ratio:.2f} fills={fills} pages={len(pages)} real={len(real)}"
    panels = [s for s in content if (s.get("layout") or "") == "panels"]
    assert len(panels) <= 2, f"panels pages {len(panels)} of {len(content)}"
    real_forms = [p for p in pages if (p.get("front") or {}).get("kind") == "form"]
    assert len(fills) == len(real_forms), (
        f"recorded forms {fills} != real form fills")
    assert len(fills) == len(set(fills)), f"the same form was recorded twice: {fills}"
    families = set(_families(got["spec"]))
    assert len(families) >= 2, f"content pages share one layout family: {_families(got['spec'])}"
    fails = _overflow_fails(got["spec"])
    assert not fails, fails


def test_two_seeds_change_content_designs_not_only_the_cover(tmp_path, monkeypatch):
    (tmp_path / "a").mkdir(exist_ok=True)
    store_a = new_store(tmp_path / "a", monkeypatch)
    patch_model(monkeypatch)
    a = make_deck(store_a, "做一份工作汇报胶片", [("计划.md", P.PLAN)], seed=7)
    (tmp_path / "b").mkdir(exist_ok=True)
    store_b = new_store(tmp_path / "b", monkeypatch)
    patch_model(monkeypatch)
    b = make_deck(store_b, "做一份工作汇报胶片", [("计划.md", P.PLAN)], seed=19)
    assert a.get("ok") and b.get("ok"), (a.get("error"), b.get("error"))
    assert _families(a["spec"]) != _families(b["spec"]), (
        f"two seeds kept the same content designs: {_families(a['spec'])}")


def test_two_users_change_content_designs(tmp_path, monkeypatch):
    (tmp_path / "ua").mkdir(exist_ok=True)
    store_a = new_store(tmp_path / "ua", monkeypatch)
    patch_model(monkeypatch)
    a = make_deck(store_a, "做一份工作汇报胶片", [("计划.md", P.PLAN)], seed=None, change={"user": "user-a"})
    (tmp_path / "ub").mkdir(exist_ok=True)
    store_b = new_store(tmp_path / "ub", monkeypatch)
    patch_model(monkeypatch)
    b = make_deck(store_b, "做一份工作汇报胶片", [("计划.md", P.PLAN)], seed=None, change={"user": "user-b"})
    assert a.get("ok") and b.get("ok"), (a.get("error"), b.get("error"))
    seed_a = (a["spec"].get("style") or {}).get("seed")
    seed_b = (b["spec"].get("style") or {}).get("seed")
    assert seed_a != seed_b, f"two users shared seed {seed_a}"
    assert _families(a["spec"]) != _families(b["spec"]), (
        f"two users kept the same content designs: {_families(a['spec'])}")
    blob_a = json.dumps(a["spec"], ensure_ascii=False)
    assert "图书馆" not in blob_a
    for s in content_slides(a["spec"]):
        assert "图书馆" not in slide_text(s)


def _form_ids(got: dict) -> list[str]:
    report = got.get("report") or {}
    fills = list(report.get("fills") or report.get("forms") or [])
    pages = (got.get("pages") or {}).get("pages") or []
    refs = [str(p.get("ref") or (p.get("front") or {}).get("id") or "") for p in pages]
    return fills or [r for r in refs if r]


def test_two_seeds_of_a_dense_request_use_different_template_forms(tmp_path, monkeypatch):
    (tmp_path / "d7").mkdir(exist_ok=True)
    store_a = new_store(tmp_path / "d7", monkeypatch)
    patch_model(monkeypatch)
    a = make_deck(store_a, P.DENSE_REQ, [("计划.md", P.PLAN)], seed=7)
    (tmp_path / "d19").mkdir(exist_ok=True)
    store_b = new_store(tmp_path / "d19", monkeypatch)
    patch_model(monkeypatch)
    b = make_deck(store_b, P.DENSE_REQ, [("计划.md", P.PLAN)], seed=19)
    assert a.get("ok") and b.get("ok"), (a.get("error"), b.get("error"))
    assert (a.get("brief") or {}).get("dense") and (b.get("brief") or {}).get("dense")
    assert "dense_mode" not in (a.get("report") or {})
    fa, fb = _form_ids(a), _form_ids(b)
    assert fa and fb, f"dense decks used no template forms: {fa} {fb}"
    assert fa != fb, f"two dense seeds kept the same forms: {fa}"


def test_dense_request_honours_a_user_picked_sample(tmp_path, monkeypatch):
    from deck_engine import engine
    from tests.plan_pack_fixture import template_pptx

    store = new_store(tmp_path, monkeypatch)
    patch_model(monkeypatch)
    sample = template_pptx()
    got = make_deck(store, "照着这个样例做一份密排汇报", [("样例.pptx", sample), ("计划.md", P.PLAN)], seed=7)
    brief = got.get("brief") or {}
    assert brief.get("way") == "same" or brief.get("sample"), brief
    assert brief.get("dense")
    assert "dense_mode" not in (got.get("report") or {})
    run_dir = Path(got.get("dir") or "")
    pptx = run_dir / "out.pptx" if run_dir else Path()
    assert pptx.is_file(), f"sample deck wrote no pptx: {got.get('error')} {got.get('report')}"
    from pptx import Presentation
    slides = list(Presentation(str(pptx)).slides)
    assert slides, "sample deck wrote no slides"
    # The sample has 2 pages: cards, then a plan table.
    assert len(slides) == 2, f"sample page count was not kept: {len(slides)}"
    assert slides[1].shapes, "sample table page is empty"
    assert any(getattr(sh, "has_table", False) for sh in slides[1].shapes), "sample table was not kept"
    del engine


def test_invented_kb_pack_fills_more_than_two_pages(tmp_path, monkeypatch):
    import sqlite3
    from deck_engine.studio.learnkit import pack

    store = new_store(tmp_path, monkeypatch)
    patch_model(monkeypatch)
    monkeypatch.setattr(pack, "data_dir", lambda: tmp_path / "engine-home")
    monkeypatch.setattr(pack, "program_dir", lambda: tmp_path / "prog")
    (tmp_path / "engine-home").mkdir()
    (tmp_path / "prog").mkdir()
    tpl = store / "kb-pack" / "cases" / "templates"
    tpl.mkdir(parents=True)
    slides = [
        ("demo/p1", "stack", [{"type": "cards", "items": [{"title": "点检", "text": "按周做完。"}, {"title": "液压", "text": "泄漏要降。"}]}]),
        ("demo/p2", "auto", [{"type": "kpis", "items": [{"label": "停机", "value": "1"}, {"label": "到货", "value": "1"}]},
                             {"type": "cards", "items": [{"title": "目标", "text": "小时下降。"}, {"title": "库存", "text": "备件到位。"}]}]),
        ("demo/p3", "split", [{"type": "table", "columns": [{"key": "a", "label": "事项"}, {"key": "b", "label": "数字"}],
                               "rows": [["点检", "1"], ["投诉", "1"]]}]),
        ("demo/p4", "stack", [{"type": "bullets", "items": [{"text": "夜班加人。"}, {"text": "值班表执行。"}, {"text": "清单归档。"}]}]),
    ]
    db = sqlite3.connect(tpl / "templates.sqlite")
    db.execute("CREATE TABLE polished(ref TEXT PRIMARY KEY, status TEXT, slide TEXT, moment TEXT, "
               "doc_types TEXT, when_to_use TEXT, relation TEXT, needs TEXT, pattern TEXT, keywords TEXT)")
    for ref, layout, blocks in slides:
        slide = {"layout": layout, "title": "虚构页", "blocks": blocks}
        db.execute("INSERT INTO polished VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (ref, "done", json.dumps(slide), "kpi_dashboard", "[]", "when showing a plan",
                    "plan", "[]", layout, "plan"))
    db.commit()
    db.close()
    got = make_deck(store, "做一份工作汇报胶片", [("计划.md", P.PLAN)], seed=7)
    assert got.get("ok"), got.get("error")
    pages = (got.get("pages") or {}).get("pages") or []
    kb = [p for p in pages if str(p.get("ref") or "").startswith("kb+/")]
    assert len(kb) >= 3, f"invented KB fill stayed thin: {[p.get('ref') for p in pages]}"
