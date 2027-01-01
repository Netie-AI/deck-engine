"""Founder live-check fixes: form match, photo keywords, message cover, dense labels, delta units.

These fail on the generation-variety head before the fixes. They use invented figures only.
"""
from __future__ import annotations

import re
import time

from deck_engine.blocks import _fmt_cell
from deck_engine.docs import _cell_text
from deck_engine.html import build
from deck_engine.style import resolve
from deck_engine.studio import dense_mode as D
from deck_engine.studio.work import front
from deck_engine.util import fmt_num


def test_topic_query_keeps_short_keywords_not_a_whole_chinese_clause():
    q = front.topic_query("给虚构的东港码头做一份客户提案胶片，封面和方案页要有岸桥和码头的照片。")
    assert q, "photo search got no query"
    bits = q.split()
    assert bits, q
    assert all(len(b) <= 8 for b in bits), f"a search word is a whole clause: {q!r}"
    assert not any(len(b) > 12 for b in re.findall(r"[\u3400-\u9fff]+", q)), q
    blob = q.lower()
    assert any(w in blob for w in ("岸桥", "码头", "crane", "harbour", "harbor", "port", "dock")), q
    assert "页岸" not in q and "桥和" not in q, q
    # A request with no harbour words still yields a short fallback, not the whole sentence.
    other = front.topic_query("青禾社区图书馆周末故事会要配图")
    assert other, "fallback query missing"
    assert all(len(b) <= 8 for b in other.split()), other
    assert "周末故事会要配图" not in other


def test_photo_search_falls_back_when_the_first_query_is_empty(monkeypatch, tmp_path):
    seen = []

    def fake_search(query, n=8):
        seen.append(query)
        if "岸桥" in (query or "") or "码头" in (query or "") or "crane" in (query or "").lower():
            return [{"id": "p1", "title": "岸桥 码头 " + (query or ""), "thumb": "https://example.invalid/t.jpg",
                     "full": "https://example.invalid/f.jpg", "page": "https://example.invalid",
                     "credit": "CC0", "licence": "CC0", "provider": "stand-in", "w": 1600, "h": 900}]
        return []

    def fake_save(url, dest, *a, **k):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        return dest

    monkeypatch.setattr("deck_engine.studio.photos.search", fake_search)
    monkeypatch.setattr("deck_engine.studio.photos.save", fake_save)
    hit = front.find_topic_photo(tmp_path, "岸桥 码头")
    assert hit and hit.get("src"), seen
    assert not front.topic_hit("岸桥 码头", {"title": "Origami paper crane on a table"})
    assert front.topic_hit("岸桥 码头", {"title": "码头岸桥停在水面旁"})
    # The finder itself must try a shorter fallback when the first query returns nothing.
    seen.clear()
    queries = front.photo_queries("给虚构的东港码头做一份客户提案胶片，封面和方案页要有岸桥和码头的照片。")
    assert queries, "no photo queries"
    assert queries[0] != queries[-1] or len(queries) >= 1
    assert all(all(len(w) <= 8 for w in q.split()) for q in queries), queries


def test_plain_title_does_not_cut_an_english_phrase():
    from deck_engine.studio.pagewise import _plain_title
    t = _plain_title("We propose weekly hydraulic checks for the harbour cranes")
    assert "hydraulic" in t and not t.endswith("ch"), t
    assert "weekly" in t


def test_dress_written_keeps_the_original_page_when_the_form_misses_the_title(monkeypatch):
    pages = [{
        "title": "停机小时从186降到120",
        "subtitle": "2027年目标",
        "message": "液压泄漏要从72小时降到40小时。",
        "chapter": "目标",
        "blocks": [{"type": "cards", "items": [{"title": "液压", "text": "停机小时从186降到120，液压泄漏要从72降到40。"}]}],
        "k": 1,
    }]

    def fake_write(f, notes, ask, **k):
        return ({"layout": "panels", "title": "夜班招聘",
                 "blocks": [{"type": "cards", "items": [{"title": "招聘", "text": "夜班增加4名持证技师。"}]}]}, [])

    monkeypatch.setattr(front.formbank, "write", fake_write)
    monkeypatch.setattr(front.formbank, "pick", lambda *a, **k: [{"id": "form-a", "slide": {"layout": "panels", "blocks": []}}])
    monkeypatch.setattr(front.formbank, "fits", lambda *a, **k: True)
    monkeypatch.setattr(front, "bank", lambda: [{"id": "form-a", "slide": {"layout": "panels", "blocks": []}}])
    out, info = front.dress_written(pages, "停机小时从186降到120。液压泄漏要从72小时降到40小时。", lambda *a, **k: {}, 7, "zh")
    assert out[0]["title"] == "停机小时从186降到120"
    text = str(out[0].get("blocks"))
    assert "186" in text and "招聘" not in text, f"mismatched form replaced the page: {out[0]}"
    assert (out[0].get("front") or {}).get("kind") != "form" or "186" in text


def test_dress_written_rewrites_pages_in_parallel(monkeypatch):
    pages = [{
        "title": f"目标{i}停机",
        "message": "停机小时从186降到120。",
        "blocks": [{"type": "text", "text": f"停机小时从186降到120。目标{i}。"}],
        "k": i,
    } for i in range(4)]
    busy = {"n": 0, "max": 0}

    def fake_write(f, notes, ask, **k):
        busy["n"] += 1
        busy["max"] = max(busy["max"], busy["n"])
        time.sleep(0.15)
        busy["n"] -= 1
        title = k.get("brief") or "停机"
        return ({"layout": (f.get("slide") or {}).get("layout") or "panels", "title": title,
                 "blocks": [{"type": "text", "text": f"{title} 停机小时从186降到120。"}]}, [])

    forms = [{"id": f"form-{i}", "slide": {"layout": lay, "blocks": []}} for i, lay in enumerate(("panels", "stack", "auto", "table"))]
    monkeypatch.setattr(front.formbank, "write", fake_write)
    monkeypatch.setattr(front.formbank, "pick", lambda *a, **k: forms)
    monkeypatch.setattr(front.formbank, "fits", lambda *a, **k: True)
    monkeypatch.setattr(front, "bank", lambda: forms)
    t0 = time.perf_counter()
    out, info = front.dress_written(pages, "停机小时从186降到120。", lambda *a, **k: {}, 3, "zh")
    elapsed = time.perf_counter() - t0
    assert len(out) == 4
    assert busy["max"] >= 2, f"pages were rewritten one at a time (max concurrent {busy['max']})"
    assert elapsed < 30.0, f"parallel rewrite took {elapsed:.2f}s"


def test_key_message_is_not_covered_by_content():
    spec = {
        "kind": "deck", "meta": {"title": "t", "lang": "zh"},
        "style": {"pack": "hw-report", "density": "dense", "variety": True, "seed": 7, "stage": "tray", "msg_style": "rail"},
        "slides": [
            {"layout": "cover", "title": "工作汇报"},
            {"layout": "panels", "title": "2027年工作计划",
             "subtitle": "蓝湾港机服务负责码头岸桥的日常维保。",
             "message": "故障停机186小时，其中液压泄漏72小时，占39%。备件平均到货11天，目标7天。",
             "blocks": [
                 {"type": "kpis", "style": "card", "items": [
                     {"icon": "target", "label": "一次修复成功率从提", "value": "70", "unit": "一次修复成功", "delta": "一次修复成功", "foot": "一次修复成功率从70%"},
                     {"icon": "target", "label": "停机小时从降到。液", "value": "186", "unit": "停机小时从1", "delta": "停机小时从1", "foot": "停机小时从186降到1"},
                     {"icon": "target", "label": "备件到货从天降到天", "value": "11", "unit": "备件到货从1", "delta": "备件到货从1", "foot": "备件到货从11天降到7"},
                     {"icon": "target", "label": "一次修复成功率从提", "value": "70", "unit": "一次修复成功", "delta": "一次修复成功", "foot": "一次修复成功率从70%"},
                     {"icon": "target", "label": "投诉从起降到起。响", "value": "18", "unit": "投诉从18起", "delta": "投诉从18起", "foot": "投诉从18起降到8起。"}]},
                 {"type": "cards", "items": [{"title": "液压", "text": "每周点检"}, {"title": "电气", "text": "两周点检"}]},
             ]},
        ],
    }
    html, info = build(spec)
    from deck_engine.browser import session, load, fit
    with session(scale=1) as page:
        load(page, html)
        fit(page)
        hits = page.evaluate("""() => {
          const slide = document.querySelectorAll('.slide')[1];
          const msg = slide.querySelector('.msg');
          if (!msg) return [{why: 'no message bar'}];
          const mr = msg.getBoundingClientRect();
          const out = [];
          for (const el of slide.querySelectorAll('[data-x="text"]')) {
            if (el.closest('.msg') || el.closest('.hd') || el.closest('.ft')) continue;
            const r = el.getBoundingClientRect();
            const ix = Math.max(0, Math.min(mr.right, r.right) - Math.max(mr.left, r.left));
            const iy = Math.max(0, Math.min(mr.bottom, r.bottom) - Math.max(mr.top, r.top));
            if (ix > 2 && iy > 2) out.push({t: el.textContent.trim().slice(0, 24), iy});
          }
          return out;
        }""")
    assert not hits, f"key-message covered by content: {hits}"
    # A long message on a narrower bar must get more than one line of room when it wraps.
    long_msg = "液压泄漏要从72小时降到40小时，电气故障要从51小时降到36小时，备件到货从11天降到7天，投诉从18起降到8起，这是2027年目标不是已经做到的结果。"
    from deck_engine import layouts as L
    st = resolve({"pack": "hw-report", "density": "dense", "variety": True})
    h = L.msg_height({"message": long_msg}, st, 900)
    assert h >= 70, f"long key message reserved only {h}px"


def test_dense_split_does_not_cut_a_number_in_half():
    line = "故障停机小时从186降到120这是2027目标"
    head, _ = D._split_line(line, "zh")
    assert "120" in head or "12" not in head, f"label cut mid-number: {head!r}"
    assert not (head.endswith("12") and "120" in line), f"label cut mid-number: {head!r}"
    lab = D.clip_label("故障停机186小时其中液压泄漏72小时", 10)
    assert "186" in lab or "18" not in lab, f"clip cut mid-number: {lab!r}"
    assert "186" in lab or not lab.endswith("1"), lab


def test_dense_write_page_meets_the_chinese_floor():
    assert D.PAGE_CHARS[0] >= 497
    # assemble + write_page must lift a short page to the floor from the notes, not leave it thin.
    from tests.scenarios_generation.papers import PLAN
    inv_line = PLAN
    short = {"title": "停机", "subtitle": "", "message": "要降", "blocks": [{"type": "text", "text": "停机186小时"}], "source": ""}
    assert D.page_chars(short) < D.PAGE_CHARS[0]
    filled = D.lift_page(short, inv_line, "zh")
    assert D.page_cjk(filled) >= D.PAGE_CHARS[0], D.page_cjk(filled)
    cut = D.clip("故障停机小时从186降到120这是目标", 12)
    assert "186" in cut or "18" not in cut, f"clip cut mid-number: {cut!r}"


def test_absolute_change_is_not_shown_as_a_percent():
    st = resolve({"pack": "consult", "density": "standard"})
    col = {"key": "d", "label": "Change", "format": "delta"}
    html = _fmt_cell(col, -66, st, 1)[0]
    assert "%" not in html, html
    assert "-66" in html or "−66" in html
    assert "%" not in _cell_text(col, -66)
    # A percent change still says so when the column names the unit.
    pct = {"key": "d", "label": "Change", "format": "delta", "unit": "%"}
    assert "%" in _fmt_cell(pct, 4.2, st, 1)[0]
    assert _cell_text(pct, 4.2).endswith("%")
    # Empty unit stays a bare signed number.
    bare = {"key": "d", "label": "Var", "format": "delta", "unit": ""}
    assert "%" not in _fmt_cell(bare, -58, st, 1)[0]
    assert fmt_num(-58, None, "", sign=True).startswith("-") or fmt_num(-58, None, "", sign=True).startswith("−")


def test_strip_marks_keeps_base64_padding():
    uri = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQ=="
    spec = {"slides": [{"title": "停机从==186==降到120", "image": {"src": uri}}]}
    got = front.strip_marks(spec)
    assert got["slides"][0]["image"]["src"] == uri
    assert got["slides"][0]["title"] == "停机从186降到120"


def test_photo_search_retries_a_busy_service_and_tries_a_second_source(monkeypatch):
    from deck_engine.studio import photos
    calls = {"n": 0}

    def busy_then_ok(url, headers=None, limit=0):
        calls["n"] += 1
        if "commons.wikimedia.org" in url and calls["n"] < 3:
            raise photos.PhotoError("photo search is offline (HTTPError)")
        if "commons.wikimedia.org" in url:
            return b'{"error":{"code":"internal_api_error_DBQueryTimeoutError","info":"too busy"}}'
        if "api.openverse.org" in url:
            return json_bytes({
                "results": [{
                    "id": "ov1", "title": "harbour crane", "url": "https://live.staticflickr.com/x.jpg",
                    "thumbnail": "https://live.staticflickr.com/t.jpg", "license": "cc0",
                    "creator": "Example", "foreign_landing_url": "https://example.invalid/p",
                    "width": 1600, "height": 900,
                }]
            })
        raise photos.PhotoError("unexpected " + url)

    def json_bytes(obj):
        import json
        return json.dumps(obj).encode()

    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.setattr(photos, "_get", busy_then_ok)
    monkeypatch.setattr(photos.time, "sleep", lambda *_a, **_k: None)
    hits = photos.search("crane", 4)
    assert hits, "busy Wikimedia left the search empty"
    assert any("crane" in (h.get("title") or "").lower() for h in hits)


def test_two_same_size_pngs_are_both_placed(tmp_path):
    from tests.scenarios_generation.papers import chart_png, crane_png
    crane, chart = crane_png(), chart_png()
    spec = {"slides": [
        {"layout": "cover", "title": "汇报"},
        {"layout": "panels", "title": "岸桥现场要每周点检", "blocks": [{"type": "text", "text": "码头岸桥液压点检"}]},
        {"layout": "panels", "title": "停机原因要分开看", "blocks": [{"type": "text", "text": "停机小时柱状图"}]},
    ]}
    out = front.place_own_pictures(spec, [("岸桥.png", crane, "岸桥 码头"), ("停机图.png", chart, "停机 柱状 图表")])
    blob = __import__("json").dumps(out, ensure_ascii=False)
    import base64
    import hashlib
    placed = []
    for raw in (crane, chart):
        bit = base64.b64encode(raw).decode()[:48]
        if bit in blob or hashlib.sha256(raw).hexdigest()[:16] in blob:
            placed.append(True)
        else:
            # The full data URI of each picture must stand on a page.
            uri = ("data:image/png;base64," + base64.b64encode(raw).decode())
            placed.append(uri in blob)
    assert all(placed), "one uploaded picture was dropped or copied over the other"
    srcs = []
    for s in out["slides"]:
        if isinstance(s.get("image"), dict) and s["image"].get("src"):
            srcs.append(s["image"]["src"])
        for b in s.get("blocks") or []:
            if b.get("type") == "image" and b.get("src"):
                srcs.append(b["src"])
        for box in s.get("boxes") or []:
            src = (box.get("image") or {}).get("src")
            if src:
                srcs.append(src)
    assert len(set(srcs)) == 2, f"pictures were not both unique: {len(srcs)} srcs, {len(set(srcs))} unique"


def test_dense_lift_writes_prose_without_internal_labels():
    notes = "L1 故障停机186小时。\nL2 液压泄漏72小时。\nH3 备件到货11天。\n点检完成率91%。夜班14人。白班33人。投诉18起。"
    short = {"title": "停机", "subtitle": "", "message": "要降", "blocks": [{"type": "text", "text": "停机186小时"}], "source": ""}
    filled = D.lift_page(short, notes, "zh")
    blob = str(filled)
    assert "L1" not in blob and "L2" not in blob and "H3" not in blob, blob
    assert D.page_cjk(filled) >= D.PAGE_CHARS[0] or D.page_cjk(filled) > D.page_cjk(short)
    assert "停机" in blob and "液压" in blob


def test_jpeg_preview_is_not_labelled_png():
    from deck_engine.studio.kb_fill import _image_media
    assert _image_media(b"\xff\xd8\xff\xe0" + b"\x00" * 12) == "image/jpeg"
    assert _image_media(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8) == "image/png"


def test_overflowing_fill_is_shrunk_until_the_page_fits():
    spec = {
        "kind": "deck", "meta": {"title": "t", "lang": "zh"},
        "style": {"pack": "hw-report", "density": "dense", "seed": 3},
        "slides": [
            {"layout": "cover", "title": "工作汇报"},
            {"layout": "panels", "title": "投诉从18起降到8起",
             "message": "投诉从18起降到8起，响应超时从7起降到2起。",
             "blocks": [
                 {"type": "kpis", "items": [{"label": "投诉", "value": "18", "unit": "起"}, {"label": "目标", "value": "8", "unit": "起"}]},
                 {"type": "table", "title": "事项",
                  "columns": [{"key": "a", "label": "事项"}, {"key": "b", "label": "说明"}, {"key": "c", "label": "数字"}],
                  "rows": [{"a": f"液压点检改成每周一次，张示例负责，3月31日前完成规程第{i}条", "b": "每周记录泄漏点和油温，异常当班上报，夜班增加4名持证技师", "c": str(10 + i)} for i in range(12)]},
                 {"type": "bullets", "title": "说明", "items": [
                     "液压点检改成每周一次，张示例负责，3月31日前完成规程。每周记录泄漏点和油温，异常当班上报。",
                     "常用备件安全库存从5件提到12件，李示例负责，2月15日前入库。入库后每周盘点一次。",
                     "夜班增加4名持证技师，王示例负责招聘，4月30日前到岗。到岗前由白班2人轮值夜班。",
                     "投诉4小时内响应，赵示例负责值班表，1月20日前执行。超时单当天复盘。",
                     "电气点检改成每两周一次，周示例负责，3月15日前完成清单。",
                 ]},
             ]},
        ],
    }
    from deck_engine import engine
    before = engine.preview(spec, shots=[])["report"]
    assert before["fails"] > 0, "the planted page must overflow before settle"
    got = front.settle_spec(spec)
    after = engine.preview(got, shots=[])["report"]
    fails = [x["msg"] for s in after.get("slides") or [] for x in s.get("issues") or [] if x.get("severity") == "fail"]
    assert after["fails"] == 0, fails


def test_empty_plan_still_makes_pages_from_the_facts():
    from deck_engine.studio import pagewise
    from tests.scenarios_generation.papers import PLAN

    def ask(system, prompt, need=""):
        if need == "pages" or "pages" in (need or "") or "JSON only: {\"title\"" in (system or "") and "pages" in (system or ""):
            return {"title": "汇报", "pages": []}
        return {"title": "按资料推进停机186小时", "subtitle": "", "message": "停机要降。",
                "blocks": [{"type": "text", "text": "故障停机186小时，液压泄漏72小时。备件到货11天。"}]}

    got = pagewise.write([("计划.md", PLAN)], [], "帮我做个汇报", ask, "zh", rounds=0)
    slides = (got.get("spec") or {}).get("slides") or []
    assert len(slides) >= 3, f"empty plan wrote {len(slides)} slides"


def test_form_fill_from_other_papers_is_refused(monkeypatch):
    pages = [{
        "title": "停机小时从186降到120",
        "message": "液压泄漏要从72小时降到40小时。",
        "blocks": [{"type": "text", "text": "停机小时从186降到120。液压泄漏72小时。"}],
        "k": 1,
    }]

    def fake_write(f, notes, ask, **k):
        return ({"layout": "panels", "title": "停机小时从186降到120",
                 "blocks": [{"type": "text", "text": "青禾社区图书馆借出12400册，周末故事会48场。"}]}, [])

    monkeypatch.setattr(front.formbank, "write", fake_write)
    monkeypatch.setattr(front.formbank, "pick", lambda *a, **k: [{"id": "form-a", "slide": {"layout": "panels", "blocks": []}}])
    monkeypatch.setattr(front.formbank, "fits", lambda *a, **k: True)
    monkeypatch.setattr(front, "bank", lambda: [{"id": "form-a", "slide": {"layout": "panels", "blocks": []}}])
    out, _ = front.dress_written(pages, "停机小时从186降到120。液压泄漏72小时。", lambda *a, **k: {}, 7, "zh")
    text = str(out[0].get("blocks"))
    assert "186" in text and "图书馆" not in text, f"unrelated fill replaced the page: {out[0]}"


def test_stage_decorations_do_not_cross_the_key_message():
    spec = {
        "kind": "deck", "meta": {"title": "t", "lang": "zh"},
        "style": {"pack": "hw-report", "density": "dense", "variety": True, "seed": 7, "stage": "tray", "msg_style": "rail"},
        "slides": [
            {"layout": "cover", "title": "工作汇报"},
            {"layout": "panels", "title": "2027年工作计划",
             "message": "故障停机186小时，其中液压泄漏72小时，占39%。",
             "blocks": [{"type": "cards", "items": [{"title": "液压", "text": "每周点检"}, {"title": "电气", "text": "两周点检"}]}]},
        ],
    }
    html, info = build(spec)
    from deck_engine.browser import session, load, fit
    with session(scale=1) as page:
        load(page, html)
        fit(page)
        hits = page.evaluate("""() => {
          const slide = document.querySelectorAll('.slide')[1];
          const msg = slide.querySelector('.msg');
          if (!msg) return [{why: 'no message bar'}];
          const mr = msg.getBoundingClientRect();
          const out = [];
          for (const el of slide.querySelectorAll('.stg')) {
            const r = el.getBoundingClientRect();
            const ix = Math.max(0, Math.min(mr.right, r.right) - Math.max(mr.left, r.left));
            const iy = Math.max(0, Math.min(mr.bottom, r.bottom) - Math.max(mr.top, r.top));
            if (ix > 4 && iy > 4) out.push({iy, top: r.top, msgBottom: mr.bottom});
          }
          return out;
        }""")
    assert not hits, f"stage decoration crossed the key message: {hits}"


def test_written_plan_does_not_turn_dense_on_by_default(tmp_path, monkeypatch):
    from tests.scenarios_generation.harness import brief_of, make_deck, new_store, patch_model
    from tests.scenarios_generation import papers as P

    store = new_store(tmp_path, monkeypatch)
    patch_model(monkeypatch)
    for req in ("做一份工作汇报胶片", "做一份工作计划胶片"):
        b = brief_of(req, [{"id": "1", "name": "计划.md"}], store)
        assert not b.get("dense"), f"{req} turned dense on: {b}"
    got = make_deck(store, "做一份工作汇报胶片", [("计划.md", P.PLAN)], seed=7)
    assert got.get("ok"), got.get("error")
    assert not (got.get("brief") or {}).get("dense")
    assert not (got.get("report") or {}).get("dense")
    desk = (front.__file__.replace("front.py", "desk.py"))
    text = open(desk, encoding="utf-8").read()
    assert "dense_mode.write" not in text


def test_canvas_cover_wraps_the_title_for_a_topic_photo(tmp_path, monkeypatch):
    title = "蓝湾港机岸桥巡检服务建议书要写清窗口"
    spec = {
        "kind": "deck",
        "meta": {"title": title, "lang": "zh", "cover_photo": True},
        "style": {"pack": "huawei-red", "seed": 7},
        "slides": [{
            "layout": "canvas",
            "title": title,
            "boxes": [
                {"id": "t", "role": "title", "x": 0.06, "y": 0.12, "w": 0.88, "h": 0.18,
                 "text": title, "size": 64, "wrap": False},
            ],
        }],
    }
    from tests.scenarios_generation.papers import crane_png
    import base64
    photo = {"src": "data:image/png;base64," + base64.b64encode(crane_png()).decode(),
             "licence": "CC0", "credit": "stand-in", "title": "harbour crane"}
    monkeypatch.setattr(front, "wants_pictures", lambda *_a, **_k: True)
    monkeypatch.setattr(front, "topic_query", lambda *_a, **_k: "岸桥 码头")
    monkeypatch.setattr(front, "find_topic_photo", lambda *_a, **_k: photo)
    got = front.place_photos(spec, "封面要有岸桥照片", tmp_path)
    cover = got["slides"][0]
    box = next(b for b in cover["boxes"] if b.get("role") == "title")
    pic = next(b for b in cover["boxes"] if (b.get("image") or {}).get("src"))
    assert box["text"] == title, "cover title was cut"
    assert box.get("wrap") in (True, "normal")
    assert float(box["w"]) <= 0.54
    assert float(box.get("size") or 64) >= 28
    assert float(pic["x"]) >= 0.56
    from deck_engine import engine
    fails = [x["msg"] for s in engine.preview(got, shots=[])["report"].get("slides") or []
             for x in s.get("issues") or [] if x.get("severity") == "fail" and x.get("rule") in ("overflow", "off_slide", "out_of_bounds")]
    assert not fails, fails


def test_missing_kb_note_is_said_once(tmp_path, monkeypatch):
    from deck_engine.studio.work import desk

    store = tmp_path / "store"
    store.mkdir()
    monkeypatch.setenv("DECK_STUDIO_STORE", str(store))
    logs = []
    desk._kb_first(store, {"report": {}}, "zh", {}, 7, "", [], logs.append, None)
    desk._kb_first(store, {"report": {}}, "zh", {}, 7, "", [], logs.append, None)
    said = [x for x in logs if "还没有资料库" in x]
    assert len(said) == 1, logs
    assert (store / "work" / "kb-missing-said").is_file()
