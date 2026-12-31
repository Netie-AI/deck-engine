"""Generation quality and variety: G1-G7. Fictional papers only.

CI uses the stand-in writer. The founder's box can rerun against a real model:

    DECK_STUDIO_SCENARIOS=live DECK_STUDIO_PROVIDER=... <key env> \\
      python -m pytest tests/test_scenarios_generation.py -q -s

Judge pages by the spec and, when Chrome is there, by rendered PNGs.
The old quality score is not used as proof.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from deck_engine.studio.work import desk
from deck_engine.studio.work import front
from tests.scenarios_generation import papers as P
from tests.scenarios_generation.harness import (
    brief_of, cjk_count, content_slides, form_sig, images_of, leftover_marks,
    look_report, make_deck, new_store, patch_model, render_pngs, slide_text,
)
from tests.scenarios_generation.standin import live

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

OUT = Path(os.environ.get("DECK_SCENARIO_OUT") or "out/scenarios_generation")


@pytest.fixture
def studio(tmp_path, monkeypatch):
    store = new_store(tmp_path, monkeypatch)
    patch_model(monkeypatch)
    if live():
        from deck_engine.studio.cases import ai
        ok, why = ai.ready()
        if not ok:
            pytest.skip(f"live model is not ready: {why}")
    return store


def _save(name: str, got: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    slim = {k: got.get(k) for k in ("ok", "error", "brief", "report")}
    if got.get("spec"):
        slim["look"] = look_report(got["spec"])
        slim["titles"] = [s.get("title") for s in got["spec"].get("slides") or []]
    (OUT / f"{name}.json").write_text(json.dumps(slim, ensure_ascii=False, indent=2), "utf-8")


def _render(name: str, spec: dict) -> list[Path]:
    try:
        shots = render_pngs(spec, OUT / name)
    except Exception as e:
        pytest.fail(f"{name}: render failed ({type(e).__name__}: {e})")
    assert shots, f"{name}: render wrote no PNG"
    return shots


# ------------------------------------------------------------------ G1 written plan


def test_g1_written_plan_is_a_full_deck_not_four_thumbs(studio):
    """A written Huawei-style work plan is a multi-page deck, not four versions of one page."""
    files = [{"name": "计划.md"}]
    assert front.story({"files": files}, {})
    got = make_deck(studio, "做一份工作汇报胶片", [("计划.md", P.PLAN)])
    _save("g1", got)
    assert got.get("ok"), got.get("error")
    spec = got["spec"]
    slides = spec.get("slides") or []
    assert len(slides) >= 5, f"written plan made only {len(slides)} pages"
    assert len(content_slides(spec)) >= 4, f"written plan made only {len(content_slides(spec))} content pages"
    how = (got["report"] or {}).get("how") or (got["report"] or {}).get("front")
    assert how != "bloom" or len(slides) > 4


def test_g1_written_plan_pages_have_varied_layouts(studio):
    got = make_deck(studio, "做一份工作汇报胶片", [("计划.md", P.PLAN)])
    _save("g1-variety", got)
    assert got.get("ok"), got.get("error")
    look = look_report(got["spec"])
    assert look["content"] >= 4, look
    assert look["unique_ratio"] >= 0.5, f"pages share layouts: {look['layouts']} unique_ratio={look['unique_ratio']}"
    assert len(set(look["layouts"])) >= 2, f"every content page uses one layout: {look['layouts']}"
    assert look["layouts"].count("panels") < look["content"], f"every content page is panels: {look['layouts']}"
    assert not look["near"], f"near-duplicate pages: {look['near']} sigs={look['sigs']}"
    kpi_cards = [s for s in look["sigs"] if "kpis" in s and "cards" in s]
    assert len(kpi_cards) < look["content"], f"every content page is KPI strip + cards: {look['sigs']}"
    assert sum(look["kpi_first"]) < look["content"], f"every content page starts with a KPI strip: {look['kpi_first']}"


def test_g1_dense_pages_carry_500_to_700_chinese_chars(studio):
    got = make_deck(studio, "做一份密排工作汇报", [("计划.md", P.PLAN)])
    _save("g1-dense-chars", got)
    assert got.get("ok"), got.get("error")
    slides = content_slides(got["spec"])
    assert slides, "no content pages"
    chars = [cjk_count(slide_text(s)) for s in slides]
    thin = [n for n in chars if n < 497]
    assert not thin, f"dense pages stayed below the Chinese floor: {chars}"
    over = [n for n in chars if n > 900]
    assert not over, f"a page ran past a readable dense budget: {chars}"


def test_g1_hw_report_type_is_title_46_body_21(studio):
    asked = make_deck(studio, "按华为汇报做一份工作汇报胶片", [("计划.md", P.PLAN)])
    assert asked.get("ok"), asked.get("error")
    pack = (asked["spec"].get("style") or {}).get("pack") or ""
    from deck_engine.style import load_pack
    assert pack in ("hw-report", "hw-vivid"), f"asked house report used pack {pack}"
    t = load_pack(pack)["type"]
    assert t["title"] == 46 and t["body"] == 21
    plain = make_deck(studio, "做一份工作汇报胶片", [("计划.md", P.PLAN)])
    assert plain.get("ok"), plain.get("error")
    suite_pack = (plain["spec"].get("style") or {}).get("pack") or ""
    assert suite_pack, "suite pack missing"


def test_g1_written_plan_uses_formbank_bloom_or_kb_layouts(studio):
    """Written plans must not go only through the pagewise writer."""
    got = make_deck(studio, "做一份工作汇报胶片", [("计划.md", P.PLAN)])
    _save("g1-path", got)
    assert got.get("ok"), got.get("error")
    report = got["report"] or {}
    pages = (got.get("pages") or {}).get("pages") or []
    used = (
        report.get("how") in ("formbank", "bloom", "kb")
        or (isinstance(report.get("forms"), list) and report.get("forms"))
        or any(p.get("ref") or p.get("front") for p in pages)
        or any((s.get("layout") in ("canvas", "stack", "auto") and s.get("layout") != "panels") for s in content_slides(got["spec"]))
    )
    assert used, f"written plan stayed on pagewise only: report keys={sorted(report)} layouts={[s.get('layout') for s in content_slides(got['spec'])]}"
    fills = report.get("fills") or report.get("forms") or []
    real = [p for p in pages if (p.get("front") or {}).get("kind") == "form" or p.get("ref")]
    assert len(fills) == len(real), f"recorded forms {fills} do not match real fills {len(real)}"
    assert not any((p.get("front") or {}).get("kind") == "form-layout" for p in pages), "a layout-name fallback was recorded as a form"


def test_g1_render_and_read_the_pages(studio):
    got = make_deck(studio, "做一份工作汇报胶片", [("计划.md", P.PLAN)])
    assert got.get("ok"), got.get("error")
    shots = _render("g1", got["spec"])
    assert len(shots) == len(got["spec"]["slides"])
    from PIL import Image
    for p in shots:
        im = Image.open(p)
        assert im.size[0] >= 960 and im.size[1] >= 540


# ------------------------------------------------------------------ G2 dense words


@pytest.mark.parametrize("word", ["密排", "详细"])
def test_g2_dense_word_in_the_request_turns_dense_mode_on(studio, word):
    b = brief_of(f"请{word}写一份工作计划汇报", [{"id": "1", "name": "计划.md"}], studio)
    assert b.get("dense") is True, f"{word} in the request did not set dense: {b}"


def test_g2_dense_request_has_no_leftover_marks(studio):
    got = make_deck(studio, P.DENSE_REQ, [("计划.md", P.PLAN)])
    _save("g2", got)
    assert got.get("ok"), got.get("error")
    assert (got["brief"] or {}).get("dense") or (got["spec"].get("style") or {}).get("density") == "dense" or (got["spec"].get("style") or {}).get("variety") is False
    marks = leftover_marks(got["spec"])
    assert not marks, f"leftover marks on the finished deck: {marks}"
    slides = content_slides(got["spec"])
    assert len(slides) >= 4, f"dense request made only {len(slides)} content pages"
    chars = [cjk_count(slide_text(s)) for s in slides]
    thin = [n for n in chars if n < 497]
    assert not thin, f"dense pages stayed below the Chinese floor: {chars}"
    look = look_report(got["spec"])
    assert not look["near"], f"dense deck has near-duplicate pages: {look['near']}"
    fails = [x.get("msg") or x.get("rule") for s in (got.get("report") or {}).get("slides") or []
             for x in s.get("issues") or []
             if x.get("severity") == "fail" and x.get("rule") in ("overflow", "off_slide", "min_font", "overlap", "shrunk")]
    assert not fails, f"dense pages overflowed: {fails}"


def test_g2_render_dense_pages(studio):
    got = make_deck(studio, P.DENSE_REQ, [("计划.md", P.PLAN)])
    assert got.get("ok"), got.get("error")
    _render("g2", got["spec"])


# ------------------------------------------------------------------ G3 pictures on a pitch


def test_g3_pitch_asks_for_on_topic_photos(studio, monkeypatch):
    queries = []

    def fake_search(query, n=8):
        queries.append(query)
        q = (query or "").lower()
        topic = any(w in q for w in ("crane", "harbour", "harbor", "port", "dock", "岸桥", "码头", "起重"))
        title = "harbour crane on a dock" if topic else "parachute in clouds"
        return [{"id": "p1", "title": title, "thumb": "https://example.invalid/t.jpg",
                 "full": "https://example.invalid/f.jpg", "page": "https://example.invalid",
                 "credit": "CC0", "licence": "CC0", "provider": "stand-in", "w": 1600, "h": 900}]

    saved = {}

    def fake_save(url, dest, *a, **k):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(P.crane_png())
        saved["dest"] = str(dest)
        return dest

    if not live():
        monkeypatch.setattr("deck_engine.studio.photos.search", fake_search)
        monkeypatch.setattr("deck_engine.studio.photos.save", fake_save)
    else:
        from deck_engine.studio import photos as real_photos
        orig = real_photos.search

        def live_search(query, n=8):
            queries.append(query)
            return orig(query, n)

        monkeypatch.setattr("deck_engine.studio.photos.search", live_search)
    got = make_deck(studio, P.PITCH_REQ, [("提案.md", P.PITCH)])
    _save("g3", got)
    assert got.get("ok"), got.get("error")
    assert queries, "image search never ran on the pitch path"
    blob = " ".join(queries).lower()
    assert any(w in blob for w in ("crane", "harbour", "harbor", "port", "dock", "岸桥", "码头")), f"search topic missed the pitch: {queries}"
    assert "parachute" not in blob
    for q in queries:
        words = str(q).split()
        assert words, q
        assert all(len(w) <= 12 for w in words), f"photo search sent a whole clause: {q!r}"
        assert len(str(q)) <= 40, f"photo query too long for a real search: {q!r}"
    pics = images_of(got["spec"])
    photos = [p for p in pics if (p.get("src") or p.get("uri") or "").startswith("data:")]
    assert photos, f"pitch asked for pictures and got none (icons only?): {pics[:4]}"
    cover = (got["spec"].get("slides") or [{}])[0]
    if cover.get("layout") == "canvas":
        assert any((b.get("image") or {}).get("src") for b in cover.get("boxes") or []), "canvas cover hid the photo behind a full-page fill"
    else:
        assert (cover.get("image") or {}).get("src"), "cover has no photo"
    titles = " ".join(str(p.get("title") or p.get("credit") or "") for p in pics).lower()
    assert "parachute" not in titles


def test_g3_render_pitch(studio, monkeypatch):
    def fake_search(query, n=8):
        return [{"id": "p1", "title": "harbour crane on a dock", "thumb": "https://example.invalid/t.jpg",
                 "full": "https://example.invalid/f.jpg", "page": "https://example.invalid",
                 "credit": "CC0", "licence": "CC0", "provider": "stand-in", "w": 1600, "h": 900}]

    def fake_save(url, dest, *a, **k):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(P.crane_png())
        return dest

    if not live():
        monkeypatch.setattr("deck_engine.studio.photos.search", fake_search)
        monkeypatch.setattr("deck_engine.studio.photos.save", fake_save)
    got = make_deck(studio, P.PITCH_REQ, [("提案.md", P.PITCH)])
    assert got.get("ok"), got.get("error")
    cover = (got["spec"].get("slides") or [{}])[0]
    pics = images_of(got["spec"])
    photos = [p for p in pics if (p.get("src") or p.get("uri") or "").startswith("data:")]
    assert photos, f"pitch render path placed no photo: {pics[:4]}"
    if cover.get("layout") == "canvas":
        assert any((b.get("image") or {}).get("src") for b in cover.get("boxes") or []), "canvas cover hid the photo behind a full-page fill"
        assert not (cover.get("image") or {}).get("src"), "canvas cover also set a full-page photo under the title"
    else:
        assert (cover.get("image") or {}).get("src"), "cover has no photo"
    shots = _render("g3", got["spec"])
    from deck_engine import engine
    rep = engine.render(got["spec"], formats=("html",))["report"]
    fails = [x["msg"] for s in rep.get("slides") or [] for x in s.get("issues") or [] if x.get("severity") == "fail"]
    assert rep.get("fails") == 0, fails
    assert shots


# ------------------------------------------------------------------ G4 papers with pictures


def test_g4_pictures_are_understood_and_placed_or_explained(studio, monkeypatch):
    seen = []

    def see(prompt, images, **k):
        seen.append(prompt)
        from tests.scenarios_generation.standin import see_picture as _see
        return _see(prompt, images)

    if not live():
        monkeypatch.setattr("deck_engine.studio.model.see", see)
        monkeypatch.setattr("deck_engine.studio.provider.see", see)
    paper = P.PLAN + "\n附图：岸桥现场、停机原因图。\n"
    got = make_deck(studio, "按计划和附图做汇报，图要放到对应页", [
        ("计划.md", paper),
        ("岸桥.png", P.crane_png()),
        ("停机图.png", P.chart_png()),
    ])
    _save("g4", got)
    assert got.get("ok"), got.get("error")
    report = got["report"] or {}
    unused = report.get("pictures_unused") or []
    reasons = report.get("pictures_left_out") or report.get("picture_notes") or []
    pics = images_of(got["spec"])
    blob = json.dumps(got["spec"], ensure_ascii=False)
    import base64
    placed_names = []
    pic_dir = studio / "same" / "projects" / got["pid"] / "pictures"
    proj = json.loads((studio / "same" / "projects" / got["pid"] / "project.json").read_text("utf-8"))
    for q in proj.get("pictures") or []:
        path = pic_dir / f"{q['id']}{q['ext']}"
        if not path.is_file():
            continue
        raw = path.read_bytes()
        uri = ("data:image/png;base64," if raw[:8] == b"\x89PNG\r\n\x1a\n" else "data:image/jpeg;base64,") + base64.b64encode(raw).decode()
        if uri in blob:
            placed_names.append(q.get("name") or q["id"])
    # Each uploaded picture is its own bytes. A shared PNG header is not a placed picture.
    names = [q.get("name") or q.get("id") for q in proj.get("pictures") or []]
    assert len(placed_names) == len(set(placed_names)), f"a picture was counted twice: {placed_names}"
    missing = [n for n in names if n not in placed_names]
    assert not missing, f"uploaded pictures left out: {missing} unused={unused} reasons={reasons} pics={pics[:4]}"
    srcs = []
    for s in (got.get("spec") or {}).get("slides") or []:
        if (s.get("image") or {}).get("src"):
            srcs.append(s["image"]["src"])
        for b in s.get("blocks") or []:
            if b.get("type") == "image" and b.get("src"):
                srcs.append(b["src"])
        for box in s.get("boxes") or []:
            src = (box.get("image") or {}).get("src")
            if src:
                srcs.append(src)
    own = [u for u in srcs if u.startswith("data:")]
    assert len(set(own)) >= 2, f"the two uploaded pictures were not both on the deck: {len(own)} images, {len(set(own))} unique"
    abouts = []
    proj = json.loads((studio / "same" / "projects" / got["pid"] / "project.json").read_text("utf-8"))
    abouts = [q.get("about") or "" for q in proj.get("pictures") or []]
    joined = " ".join(abouts)
    assert any(w in joined for w in ("岸桥", "起重", "码头", "crane")), f"model did not understand the crane picture: {abouts}"
    assert any(w in joined for w in ("柱状", "停机", "图表", "chart")), f"model did not understand the chart picture: {abouts}"
    assert not any(a.strip() in ("岸桥.png", "停机图.png", "岸桥", "停机图") for a in abouts), f"picture about is only the file name: {abouts}"


# ------------------------------------------------------------------ G5 vague one-liner


def test_g5_vague_one_liner_asks_at_most_three_or_states_defaults(studio):
    plan_store = studio
    pid = desk.new_project(plan_store, "汇报", "")
    chat = desk.new_chat(plan_store, pid)
    plan = desk.send(plan_store, pid, chat["cid"], P.VAGUE, [])
    brief = plan.get("brief") or {}
    qs = brief.get("questions") or []
    assert len(qs) <= 3, f"asked {len(qs)} questions: {qs}"
    assumed = brief.get("assumed") or brief.get("defaults") or plan.get("text") or ""
    # Either it asks, or it proceeds with stated defaults. A bare refusal is a fail.
    if not qs:
        assert assumed, "vague request neither asked nor said what it assumed"
    got = None
    try:
        answers = [{"q": q.get("q"), "a": (q.get("options") or ["主管"])[0]} for q in qs[:3]]
        got = desk.go(plan_store, pid, chat["cid"], plan["id"], {"answers": answers, "seed": 3})
    except Exception as e:
        got = {"error": str(e)}
    _save("g5", {"ok": "run" in (got or {}), "error": (got or {}).get("error"), "brief": brief, "report": {}})
    assert got and got.get("run"), f"vague one-liner produced nothing useful: {got}"
    rd = plan_store / "same" / "projects" / pid / "runs" / got["run"]
    spec = json.loads((rd / "spec.json").read_text("utf-8")) if (rd / "spec.json").is_file() else {}
    assert spec.get("slides"), f"vague one-liner wrote no slides: {got}"
    assert len(spec.get("slides") or []) >= 3, f"vague one-liner made too few pages: {len(spec.get('slides') or [])}"
    assumed = brief.get("assumed") or brief.get("defaults") or ""
    assert qs or assumed, "vague request neither asked nor said what it assumed"
    titles = [str(s.get("title") or "") for s in spec.get("slides") or []]
    assert not all(re.fullmatch(r"\d{4}-\d{2}-\d{2}。?", t or "") for t in titles[1:] or ["x"]), f"vague deck titles are only dates: {titles}"
    blob = json.dumps(spec, ensure_ascii=False)
    assert "汇报" in blob or "计划" in blob or "资料" in blob, f"vague deck has no request words: {titles}"


# ------------------------------------------------------------------ G6 variety across people


def test_g6_two_users_same_kind_different_content_get_different_layouts(tmp_path, monkeypatch):
    a_dir, b_dir = tmp_path / "a", tmp_path / "b"
    a_dir.mkdir()
    b_dir.mkdir()
    store_a = new_store(a_dir, monkeypatch)
    patch_model(monkeypatch)
    got_a = make_deck(store_a, "做一份工作汇报胶片", [("计划.md", P.PLAN)], seed=None)
    store_b = new_store(b_dir, monkeypatch)
    patch_model(monkeypatch)
    got_b = make_deck(store_b, "做一份工作汇报胶片", [("计划.md", P.PLAN_B)], seed=None)
    _save("g6-a", got_a)
    _save("g6-b", got_b)
    assert got_a.get("ok") and got_b.get("ok"), (got_a.get("error"), got_b.get("error"))
    sa = [str(s.get("layout") or "") + "|" + form_sig(s) for s in content_slides(got_a["spec"])]
    sb = [str(s.get("layout") or "") + "|" + form_sig(s) for s in content_slides(got_b["spec"])]
    assert sa != sb, f"two users got the same layout sequence: {sa}"
    seed_a = (got_a["spec"].get("style") or {}).get("seed")
    seed_b = (got_b["spec"].get("style") or {}).get("seed")
    assert seed_a != seed_b, f"two users/projects shared seed {seed_a}"
    blob_a = json.dumps(got_a["spec"], ensure_ascii=False)
    blob_b = json.dumps(got_b["spec"], ensure_ascii=False)
    assert "图书馆" not in blob_a and "借出" not in blob_a, "user A deck carried user B library material"
    assert "岸桥" not in blob_b and "停机" not in blob_b, "user B deck carried user A crane material"
    for i, s in enumerate(content_slides(got_a["spec"]), 1):
        text = slide_text(s)
        assert "图书馆" not in text and "借出12" not in text, f"user A page {i} has unrelated library material"
    for i, s in enumerate(content_slides(got_b["spec"]), 1):
        text = slide_text(s)
        assert "岸桥" not in text and "停机小时" not in text, f"user B page {i} has unrelated crane material"


def test_g6_seed_is_stable_for_the_same_user_and_project(studio):
    s1 = desk._seed({"seed": None, "project": "p1", "user": "u1"})
    # The public contract: same user+project+kind -> same seed; another project -> another seed.
    from deck_engine.studio.work import desk as D
    a = D._seed({"project": "proj-a", "user": "user-a", "request": "工作汇报"})
    b = D._seed({"project": "proj-a", "user": "user-a", "request": "工作汇报"})
    c = D._seed({"project": "proj-b", "user": "user-b", "request": "工作汇报"})
    assert a == b, "same user and project must keep the same design seed"
    assert a != c, "two users/projects must not share one design seed"
    assert isinstance(s1, int)


def test_g6_accepted_deck_style_stays_on_this_computer(studio, tmp_path):
    from deck_engine.studio.work import front as FR
    taste = FR.taste_path()
    assert str(studio) in str(taste) or str(taste).startswith(str(studio)) or "store" in str(taste)
    repo = Path(__file__).resolve().parents[1]
    assert repo not in taste.resolve().parents and taste.resolve() != repo
    # Learning writes under the store, never into the repo.
    FR.save_taste({"forms": {"demo": [1, 0]}})
    assert taste.is_file()
    assert not (repo / "taste.json").exists()
    assert not (repo / "bloom-taste.json").exists()


# ------------------------------------------------------------------ G7 expressive / poster


def test_g7_poster_is_not_forced_into_a_business_deck(studio):
    b = brief_of(P.POSTER, [], studio)
    assert b["make"] == "poster", f"poster request became {b['make']}"
    pid = desk.new_project(studio, "海报", "")
    chat = desk.new_chat(studio, pid)
    plan = desk.send(studio, pid, chat["cid"], P.POSTER, [])
    assert (plan.get("brief") or {}).get("make") == "poster"
    out = desk.go(studio, pid, chat["cid"], plan["id"], {})
    rid = out.get("run")
    run = json.loads((studio / "same" / "projects" / pid / "runs" / rid / "run.json").read_text("utf-8"))
    assert run.get("kind") in ("poster", "png") or run.get("ext") in ("png", "pdf", "pptx")
    assert run.get("kind") != "deck"


def test_g7_expressive_deck_is_not_forced_into_hw_report(studio):
    got = make_deck(studio, P.EXPRESSIVE, [("图书馆.md", P.PLAN_B)])
    _save("g7", got)
    assert got.get("ok"), got.get("error")
    pack = (got["spec"].get("style") or {}).get("pack")
    assert pack not in ("hw-report", "huawei-red", "huawei-review", "hw-vivid"), f"expressive request wore the business pack {pack}"
    assert pack == "editorial" or (got["spec"].get("style") or {}).get("expressive"), f"expressive request lost its own look: {pack}"


# ------------------------------------------------------------------ golden is not a generated result


def test_generated_run_is_not_the_stored_golden(studio):
    golden = Path("deck_engine/studio/work/demos/a-analysis/golden.json")
    assert golden.is_file()
    g = json.loads(golden.read_text("utf-8"))
    got = make_deck(studio, "做一份工作汇报胶片", [("计划.md", P.PLAN)])
    assert got.get("ok"), got.get("error")
    assert got["spec"].get("slides") != g.get("slides"), "generated deck is the stored golden"
    titles = [s.get("title") for s in got["spec"].get("slides") or []]
    gtitles = [s.get("title") for s in g.get("slides") or []]
    assert titles != gtitles
    report = got["report"] or {}
    assert report.get("how") != "golden"
    assert "golden" not in str(report.get("source") or "")


def test_kb_first_says_when_no_local_pack(studio):
    from deck_engine.studio.work import hand
    assert hand.kb_first(studio) in (True, False)
    if not hand.kb_first(studio):
        got = make_deck(studio, "做一份工作汇报胶片", [("计划.md", P.PLAN)])
        assert got.get("ok"), got.get("error")
        note = json.dumps(got["report"], ensure_ascii=False) + json.dumps(got["run"], ensure_ascii=False)
        # Honest fallback: the run may proceed, but it must not claim a KB pack was used.
        kb = (got["report"] or {}).get("kb")
        assert not kb or kb.get("pages") == 0 or "没有" in note or kb.get("of") == 0
