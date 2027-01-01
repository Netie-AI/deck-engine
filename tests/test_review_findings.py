"""Regression tests for the PR 166 review findings. Invented figures only."""
from __future__ import annotations

import json
from pathlib import Path

from deck_engine.studio.work import desk, front


def test_settle_keeps_a_filled_template_page():
    spec = {
        "kind": "deck", "meta": {"title": "汇报", "lang": "zh"},
        "style": {"pack": "hw-report", "seed": 3},
        "slides": [
            {"layout": "cover", "title": "汇报"},
            {"layout": "agenda", "title": "目录", "items": [{"title": "现场"}]},
            {"layout": "canvas", "title": "现场要每周点检",
             "boxes": [
                 {"id": "t", "role": "title", "x": 0.06, "y": 0.08, "w": 0.8, "h": 0.12, "text": "现场要每周点检", "size": 32},
                 {"id": "b", "role": "text", "x": 0.06, "y": 0.28, "w": 0.8, "h": 0.4, "text": "码头岸桥每周点检一次。", "size": 20},
             ],
             "own": {"layout": "canvas"}},
        ],
    }
    originals = [
        {"title": "现场要每周点检", "layout": "auto",
         "blocks": [{"type": "text", "text": "旧页没有模板"}]},
    ]
    got = front.settle_spec(spec, originals)
    page = got["slides"][2]
    assert page.get("layout") == "canvas", page.get("layout")
    assert page.get("boxes"), "template boxes were dropped"
    assert not any((b.get("text") or "") == "旧页没有模板" for b in page.get("blocks") or [])


def test_spread_leaves_canvas_pages_alone():
    spec = {
        "kind": "deck", "meta": {"title": "汇报", "lang": "zh"},
        "style": {"pack": "hw-report"},
        "slides": [
            {"layout": "cover", "title": "汇报"},
            {"layout": "canvas", "title": "一", "boxes": [{"id": "a", "role": "text", "x": 0.1, "y": 0.2, "w": 0.5, "h": 0.2, "text": "第一页"}]},
            {"layout": "canvas", "title": "二", "boxes": [{"id": "b", "role": "text", "x": 0.1, "y": 0.2, "w": 0.5, "h": 0.2, "text": "第二页"}]},
        ],
    }
    got = front.spread_layouts(spec, 7)
    assert [s.get("layout") for s in got["slides"][1:]] == ["canvas", "canvas"]


def test_canvas_overflow_is_shrunk():
    slide = {
        "layout": "canvas", "title": "现场",
        "boxes": [
            {"id": "t", "role": "title", "x": 0.06, "y": 0.08, "w": 0.5, "h": 0.12, "text": "现场", "size": 32},
            {"id": "p", "role": "text", "x": 0.06, "y": 0.24, "w": 0.5, "h": 0.5,
             "text": "液压点检改成每周一次，张示例负责，三月底前完成规程。每周记录泄漏点和油温，异常当班上报。夜班增加持证技师。", "size": 22},
            {"id": "pic", "role": "picture", "x": 0.62, "y": 0.22, "w": 0.32, "h": 0.42,
             "image": {"src": "data:image/png;base64,AAAA", "fit": "cover"}},
        ],
    }
    got = front.shrink_slide(slide)
    pic = next(b for b in got["boxes"] if b.get("role") == "picture")
    assert float(pic["w"]) < 0.32 or float(pic["h"]) < 0.42
    body = next(b for b in got["boxes"] if b.get("id") == "p")
    assert len(str(body.get("text") or "")) <= len(slide["boxes"][1]["text"])


def test_own_picture_does_not_land_on_a_fixed_overlap():
    from tests.scenarios_generation.papers import crane_png
    spec = {
        "kind": "deck", "meta": {"title": "汇报", "lang": "zh"},
        "style": {"pack": "hw-report"},
        "slides": [
            {"layout": "cover", "title": "汇报"},
            {"layout": "canvas", "title": "岸桥现场要每周点检",
             "boxes": [
                 {"id": "t", "role": "title", "x": 0.06, "y": 0.08, "w": 0.88, "h": 0.12, "text": "岸桥现场要每周点检", "size": 28},
                 {"id": "busy", "role": "text", "x": 0.60, "y": 0.20, "w": 0.34, "h": 0.46, "text": "码头岸桥液压点检", "size": 18},
             ]},
        ],
    }
    out = front.place_own_pictures(spec, [("岸桥.png", crane_png(), "岸桥 码头")])
    pics = [b for b in out["slides"][1].get("boxes") or [] if (b.get("image") or {}).get("src")]
    if pics:
        pic = pics[0]
        busy = next(b for b in out["slides"][1]["boxes"] if b.get("id") == "busy")
        overlap = not (float(pic["x"]) + float(pic["w"]) <= float(busy["x"])
                       or float(busy["x"]) + float(busy["w"]) <= float(pic["x"])
                       or float(pic["y"]) + float(pic["h"]) <= float(busy["y"])
                       or float(busy["y"]) + float(busy["h"]) <= float(pic["y"]))
        assert not overlap, pic


def test_wrapped_see_does_not_open_the_ascend_gate(monkeypatch):
    def wrapped(prompt, images, **k):
        return "seen", {}

    wrapped.__module__ = "somewhere.else"
    monkeypatch.setattr("deck_engine.studio.model.see", wrapped)
    monkeypatch.setattr("deck_engine.studio.model.available", lambda *_a, **_k: True)
    monkeypatch.setattr("deck_engine.studio.provider.destination", lambda: "deepseek")
    monkeypatch.delenv("INTAKE_PROVIDERS", raising=False)
    assert desk._may_see() is False


def test_figure_count_ignores_keys_and_ids():
    pages = [{"title": "停机", "k": 17, "blocks": [
        {"type": "text", "text": "停机186小时。", "facts": ["K12"], "id": "b99"},
    ]}]
    got = front.got_from_pages(pages, "停机186小时。")
    assert got.get("figures", 0) <= 2, got


def test_auto_pages_drawn_as_panels_are_counted():
    slide = {"layout": "panels", "title": "现场",
             "blocks": [{"type": "kpis", "items": [{"label": "停机", "value": "186"}]},
                        {"type": "text", "text": "每周点检"}]}
    assert front.drawn_layout(slide) == "panels"
    auto = {"layout": "auto", "title": "现场",
            "blocks": [{"type": "cards", "items": [{"title": "点检", "text": "每周"}]}]}
    assert front.drawn_layout(auto) != "auto"


def test_spread_counts_panels_and_does_not_offer_auto():
    slides = [{"layout": "cover", "title": "汇报"}]
    for i in range(4):
        slides.append({"layout": "panels", "title": f"页{i}",
                       "blocks": [{"type": "text", "text": f"第{i}页每周点检一次。"},
                                  {"type": "bullets", "items": ["记录油温", "当班上报"]}]})
    spec = {"kind": "deck", "meta": {"title": "汇报", "lang": "zh"},
            "style": {"pack": "hw-report"}, "slides": slides}
    got = front.spread_layouts(spec, 3)
    panels = sum(1 for s in got["slides"] if front.drawn_layout(s) == "panels")
    assert panels <= 2, [s.get("layout") for s in got["slides"]]
    assert "auto" not in front._SPREAD


def test_describe_keeps_the_user_about(tmp_path, monkeypatch):
    store = tmp_path / "store"
    pid = "aaaaaaaaaaaa"
    d = store / "same" / "projects" / pid
    (d / "pictures").mkdir(parents=True)
    from tests.scenarios_generation.papers import crane_png
    (d / "pictures" / "pic1.png").write_bytes(crane_png())
    (d / "project.json").write_text(json.dumps({
        "name": "p", "about": "", "files": [],
        "pictures": [{"id": "pic1", "ext": ".png", "name": "岸桥.png", "use": True, "about": "用户写的岸桥现场", "file": "f1"}],
    }), encoding="utf-8")
    monkeypatch.setattr(desk, "_may_see", lambda: True)
    monkeypatch.setattr("deck_engine.studio.model.see", lambda prompt, images, **k: ("码头岸桥起重机", {}))
    desk.describe_pictures(store, pid)
    proj = json.loads((d / "project.json").read_text("utf-8"))
    assert proj["pictures"][0]["about"] == "用户写的岸桥现场"
    assert "岸桥" in (proj["pictures"][0].get("seen_about") or "")


def test_unused_pictures_are_not_described(tmp_path, monkeypatch):
    store = tmp_path / "store"
    pid = "aaaaaaaaaaaa"
    d = store / "same" / "projects" / pid
    (d / "pictures").mkdir(parents=True)
    from tests.scenarios_generation.papers import crane_png
    (d / "pictures" / "pic1.png").write_bytes(crane_png())
    (d / "project.json").write_text(json.dumps({
        "name": "p", "about": "", "files": [],
        "pictures": [{"id": "pic1", "ext": ".png", "name": "岸桥.png", "use": False, "about": "不要用", "file": "f1"}],
    }), encoding="utf-8")
    seen = []
    monkeypatch.setattr(desk, "_may_see", lambda: True)
    monkeypatch.setattr("deck_engine.studio.model.see", lambda prompt, images, **k: seen.append(prompt) or ("x", {}))
    desk.describe_pictures(store, pid)
    assert seen == []


def test_picture_request_is_required_and_special_cases_are_gone():
    assert front.wants_pictures("码头岸桥巡检汇报") is False
    assert front.wants_pictures("封面要有照片") is True
    src = Path(front.__file__).read_text("utf-8")
    for bad in ("parachute", "origami", "_EN_GLOSS", "Tests write the file", "一份客", "周末"):
        assert bad not in src, bad
    assert "harbour" not in src and "crane" not in src
    assert "做一" not in front.TOPIC_STOP


def test_topic_hit_needs_a_shared_word():
    assert front.topic_hit("图书馆 故事会", {"title": "社区图书馆的书架"})
    assert not front.topic_hit("图书馆 故事会", {"title": "mountain road at dusk"})


def test_failed_photo_download_is_not_a_photo(tmp_path, monkeypatch):
    dest = tmp_path / "pictures" / "topic.jpg"
    dest.parent.mkdir()
    dest.write_bytes(b"old")
    monkeypatch.setattr("deck_engine.studio.photos.search", lambda q, n=8: [
        {"title": q, "thumb": "https://example.invalid/t.jpg", "full": "https://example.invalid/f.jpg",
         "credit": "CC0", "licence": "CC0"}])
    monkeypatch.setattr("deck_engine.studio.photos.save", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    assert front.find_topic_photo(tmp_path, "图书馆") is None
