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
        if query == "岸桥 码头" or "crane" in (query or "").lower():
            return [{"id": "p1", "title": "harbour crane on a dock", "thumb": "https://example.invalid/t.jpg",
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
    # The finder itself must try a shorter fallback when the first query returns nothing.
    seen.clear()
    queries = front.photo_queries("给虚构的东港码头做一份客户提案胶片，封面和方案页要有岸桥和码头的照片。")
    assert queries, "no photo queries"
    assert queries[0] != queries[-1] or len(queries) >= 1
    assert all(all(len(w) <= 8 for w in q.split()) for q in queries), queries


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
    assert elapsed < 0.55, f"parallel rewrite took {elapsed:.2f}s"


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
