"""Canvas compose: the model invents a free page; a miss falls back to arrange; same-mode skips compose."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from deck_engine.studio import pagewise as P

PG = {
    "title": "Cost fell 12 percent",
    "subtitle": "H1",
    "message": "Cut travel first",
    "takeaway": "Freeze the plan",
    "notes": "",
    "chapter": "Result",
    "k": 1,
    "facts": ["H1"],
    "blocks": [
        {"type": "kpis", "items": [{"label": "a", "value": "12"}, {"label": "b", "value": "3"}]},
        {"type": "table", "columns": [{"key": "a", "label": "Who"}, {"key": "b", "label": "What"}],
         "rows": [{"a": "A", "b": "B"}, {"a": "C", "b": "D"}]},
        {"type": "cards", "items": [{"title": "One", "text": "Keep this"}, {"title": "Two", "text": "And this"}]},
    ],
}

# a free canvas, not a title-band cage: kicker + title left of a panel, blocks inside, takeaway at the foot
BOXES = [
    {"role": "kicker", "x": 0.05, "y": 0.04, "w": 0.40, "h": 0.04, "size": 16, "color": "#C7000B"},
    {"role": "title", "x": 0.05, "y": 0.09, "w": 0.90, "h": 0.10, "size": 36, "bold": True},
    {"role": "subtitle", "x": 0.05, "y": 0.20, "w": 0.90, "h": 0.04, "size": 18},
    {"role": "message", "x": 0.05, "y": 0.24, "w": 0.90, "h": 0.05, "size": 18},
    {"role": "panel", "x": 0.04, "y": 0.31, "w": 0.92, "h": 0.52, "fill": "#F6F7F8", "shape": "round"},
    {"i": 0, "x": 0.06, "y": 0.33, "w": 0.88, "h": 0.12},
    {"i": 1, "x": 0.06, "y": 0.47, "w": 0.54, "h": 0.34},
    {"i": 2, "x": 0.62, "y": 0.47, "w": 0.32, "h": 0.34},
    {"role": "takeaway", "x": 0.05, "y": 0.86, "w": 0.90, "h": 0.07, "fill": "#FDF0F1", "size": 18},
    {"role": "source", "x": 0.05, "y": 0.955, "w": 0.90, "h": 0.03, "size": 14},
]


def test_placed_keeps_every_block_and_chrome():
    boxes = P.placed({"boxes": BOXES}, PG, "H1 figures, invented")
    roles = {b.get("role") for b in boxes}
    assert "title" in roles and "takeaway" in roles and "kicker" in roles
    assert "subtitle" in roles and "message" in roles and "source" in roles
    assert [b["i"] for b in boxes if "i" in b] == [0, 1, 2]


def test_placed_rejects_a_dropped_block():
    """placed() used to drop one block silently when the model omitted it. That is a miss now."""
    assert P.placed({"boxes": [{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.4}]}, PG) is None
    overlap = {"boxes": [
        {"i": 0, "x": 0.1, "y": 0.3, "w": 0.6, "h": 0.5},
        {"i": 1, "x": 0.2, "y": 0.35, "w": 0.6, "h": 0.5},
        {"i": 2, "x": 0.66, "y": 0.3, "w": 0.29, "h": 0.5},
    ]}
    assert P.placed(overlap, PG) is not None          # overlap is a craft fail, not a silent drop


def test_fill_missing_puts_back_omitted_chrome():
    only_blocks = {"boxes": [
        {"i": 0, "x": 0.05, "y": 0.32, "w": 0.9, "h": 0.12},
        {"i": 1, "x": 0.05, "y": 0.46, "w": 0.58, "h": 0.36},
        {"i": 2, "x": 0.66, "y": 0.46, "w": 0.29, "h": 0.36},
    ]}
    boxes = P.placed(only_blocks, PG, "Source line")
    roles = {b.get("role") for b in boxes}
    assert {"title", "subtitle", "message", "takeaway", "kicker", "source"} <= roles


def test_canvas_html_keeps_every_piece_of_page_content():
    pg = copy.deepcopy(PG)
    pg["own"] = {"layout": "canvas", "boxes": P.placed({"boxes": BOXES}, pg, "H1 figures, invented")}
    sl = P.own_slide(pg, "H1 figures, invented")
    from deck_engine import html as H
    doc, _ = H.build({"kind": "deck", "meta": {"title": "t", "lang": "en"},
                      "style": {"pack": "huawei-red"}, "slides": [sl]})
    for piece in (PG["title"], PG["subtitle"], PG["message"], PG["takeaway"], PG["chapter"], "H1 figures, invented"):
        assert piece in doc, piece
    assert "Keep this" in doc and ">12<" in doc or "12" in doc


def test_compose_sets_canvas_own_from_a_small_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pg = copy.deepcopy(PG)
    seen = []

    def ask(system, prompt, need):
        seen.append((system, prompt, need))
        assert need == "boxes" and "HINT" not in system
        assert "Cost fell 12 percent" in prompt and "chars" in prompt
        return {"boxes": BOXES}

    out = P.compose(pg, ask, "English", "Invent a left-rail title", 0, seed=7, source="H1 figures, invented")
    assert out["own"]["layout"] == "canvas"
    sl = P.own_slide(out, "H1 figures, invented")
    assert sl["layout"] == "canvas" and sl["boxes"] and "blocks" not in sl
    assert any(b.get("role") == "title" and "12 percent" in str(b.get("text")) for b in sl["boxes"])


def test_compose_falls_back_when_the_model_returns_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pg = copy.deepcopy(PG)

    def ask(system, prompt, need):
        return {"boxes": []}

    out = P.compose(pg, ask, "English", "any skeleton", 1)
    assert "own" not in out
    lay, bs = P.arrange(out["blocks"], out["k"])
    assert lay in ("stack", "panels") and bs


def test_compose_repair_sees_the_previous_attempt(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pg = copy.deepcopy(PG)
    prompts = []

    def ask(system, prompt, need):
        prompts.append(prompt)
        if "Previous attempt" in prompt:
            return {"boxes": BOXES}
        return {"boxes": [{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.4}]}

    out = P.compose(pg, ask, "English", "any", 0, seed=1)
    assert any("Previous attempt" in p for p in prompts)
    assert out.get("own", {}).get("layout") == "canvas"


def test_harness_key_covers_full_input_and_seed(tmp_path, monkeypatch):
    from deck_engine.studio import harness
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    keys = []
    real = harness.Run

    class Spy(real):
        def __init__(self, kind, key, **kw):
            keys.append(key)
            super().__init__(kind, key, **kw)

    monkeypatch.setattr(harness, "Run", Spy)

    def ask(system, prompt, need):
        return {"boxes": BOXES}

    P.compose(copy.deepcopy(PG), ask, "English", "a", 0, seed=1, source="s")
    other = copy.deepcopy(PG)
    other["blocks"] = other["blocks"] + [{"type": "points", "items": ["extra"]}]
    P.compose(other, ask, "English", "a", 0, seed=1, source="s")
    P.compose(copy.deepcopy(PG), ask, "English", "a", 0, seed=99, source="s")
    assert len(keys) == 3 and keys[0] != keys[1] and keys[0] != keys[2]
    blob = json.dumps(keys[0], ensure_ascii=False)
    assert "Cost fell 12 percent" in blob and '"seed": 1' in blob


def test_bind_boxes_uses_live_page_content():
    pg = copy.deepcopy(PG)
    pg["own"] = {"layout": "canvas", "boxes": [
        {"role": "title", "x": 0.05, "y": 0.08, "w": 0.9, "h": 0.1},
        {"i": 0, "x": 0.05, "y": 0.3, "w": 0.9, "h": 0.2},
    ]}
    pg["title"] = "Cost fell 19 percent"
    pg["blocks"][0]["items"][0]["value"] = "19"
    boxes = P.bind_boxes(pg, "")
    assert boxes[0]["text"] == "Cost fell 19 percent"
    assert boxes[0].get("wrap") is True
    assert boxes[1]["block"]["items"][0]["value"] == "19"


def test_inspire_is_not_a_fixed_family_cycle():
    assert not hasattr(P, "FAMILIES")
    a = P.inspire(PG, 0, "a consulting delivery review", {"pack": "consult", "density": "dense"},
                  concept="left rail title, chart large")
    b = P.inspire(PG, 1, "a consulting delivery review", {"pack": "consult", "density": "dense"},
                  concept="title over a dark band, cards as the hero")
    assert "Invent" in a and "consult" in a and "Attempt" not in a
    assert "left rail" in a and "dark band" in b and a != b
    assert "MUST appear" in P.DESIGN and "must not overlap" in P.DESIGN
    assert P.KNOBS[1] != P.KNOBS[2]


def test_directions_are_the_models_concepts():
    def ask(system, prompt, need):
        assert need == "concepts" and "contrasting" in system
        return {"concepts": [{"name": "rail", "idea": "title in a left rail"},
                             {"name": "band", "idea": "dark title band"}]}

    got = P.directions([PG], 3, ask, "a review")
    assert got[0].startswith("rail:") and "left rail" in got[0]
    assert P.SPLITS[0] not in got[0]
    assert "dark title band" in got[1] and P.SPLITS[1] not in got[1]
    assert got[2] == P.SPLITS[2]


def test_compose_accepts_a_one_block_page(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pg = {**copy.deepcopy(PG), "blocks": [PG["blocks"][0]]}
    one = [
        {"role": "kicker", "x": 0.05, "y": 0.04, "w": 0.4, "h": 0.04, "size": 16, "color": "#C7000B"},
        {"role": "title", "x": 0.05, "y": 0.09, "w": 0.90, "h": 0.10, "size": 36, "bold": True},
        {"role": "subtitle", "x": 0.05, "y": 0.20, "w": 0.90, "h": 0.04, "size": 18},
        {"role": "message", "x": 0.05, "y": 0.24, "w": 0.90, "h": 0.05, "size": 18},
        {"i": 0, "x": 0.05, "y": 0.32, "w": 0.90, "h": 0.52},
        {"role": "takeaway", "x": 0.05, "y": 0.86, "w": 0.90, "h": 0.07, "fill": "#FDF0F1", "size": 18},
        {"role": "source", "x": 0.05, "y": 0.955, "w": 0.90, "h": 0.03, "size": 14},
    ]

    def ask(system, prompt, need):
        return {"boxes": one}

    out = P.compose(pg, ask, "English", "Invent a left-rail title", 0, seed=3, source="H1 figures, invented")
    assert out["own"]["layout"] == "canvas"
    assert [b.get("i") for b in out["own"]["boxes"] if "i" in b] == [0]


def test_fill_missing_does_not_stack_chrome_on_content():
    """Live Gemini compose put kicker on the KPI row. Restored chrome must sit in free space."""
    live = json.loads((Path(__file__).resolve().parent / "live_143_pages.json").read_text(encoding="utf-8"))
    pg = live[0]
    boxes = [b for b in pg["own"]["boxes"] if b.get("role") != "kicker"]
    got = P.fill_missing(boxes, pg, "H1 figures, invented")
    extra = [b for b in got if b.get("role") == "kicker"]
    if extra:
        k = extra[0]
        body = [b for b in boxes if isinstance(b.get("i"), int) or b.get("role") in ("title", "message", "takeaway")]
        assert not any(P._overlap(k, b) for b in body)


def test_live_143_boxes_fail_overlap_so_repair_runs():
    """Attached live boxes: kicker collides with the KPI band. Craft must fail, not score 80."""
    from deck_engine.studio import craft
    live = json.loads((Path(__file__).resolve().parent / "live_143_pages.json").read_text(encoding="utf-8"))
    src = "H1 figures, invented"
    for pg in live:
        boxes = P.bind_boxes(pg, src)
        n, bad = craft.score(boxes, need=P.needed(pg, src), n_blocks=len(pg["blocks"]))
        assert "overlap" in bad and n < 80, (n, bad)


def test_front_page_has_a_layout_picker():
    js = Path(__file__).resolve().parents[1] / "deck_engine" / "studio" / "static" / "work.js"
    css = Path(__file__).resolve().parents[1] / "deck_engine" / "studio" / "static" / "work.css"
    text, style = js.read_text(encoding="utf-8"), css.read_text(encoding="utf-8")
    assert "pickrow" in text and "r.alts" in text and "pickPage" in text
    assert "x.first" in text
    assert "几种排版，点选打开" in text
    assert ".pickrow" in style
    assert "/pick" in text


def test_kb_first_uses_house_patterns_and_labels_them(tmp_path):
    from deck_engine.studio.work import hand
    from deck_engine.studio import kb_fill as K
    pats = K.patterns()
    assert pats
    moments = {t["moment"] for t in pats}
    assert "kpi_dashboard" not in moments or len(moments) > 1
    assert hand.kb_first(tmp_path)


def test_photos_stay_off_on_ascend_until_opt_in(monkeypatch):
    from deck_engine.studio import photos, provider
    monkeypatch.setattr(provider, "which", lambda: "ascend")
    monkeypatch.setattr(provider, "destination", lambda: "ascend")
    monkeypatch.delenv("DECK_STUDIO_PHOTOS", raising=False)
    assert photos.allowed() is False
    assert photos.allowed(True) is True
    monkeypatch.setenv("DECK_STUDIO_PHOTOS", "1")
    assert photos.allowed() is True


def test_photos_drop_watermarked_stock_and_need_a_relevant_pick():
    from deck_engine.studio import photos
    stock = {"id": "s1", "title": "Ferry", "full": "https://image.shutterstock.com/preview/ferry.jpg",
             "page": "https://www.shutterstock.com/x", "licence": "CC0", "provider": "Openverse"}
    nc = {"id": "n1", "title": "Harbour", "full": "https://example.org/h.jpg", "licence": "CC-BY-NC", "provider": "Openverse"}
    ok = {"id": "o1", "title": "Bluefin ferry at the pier", "full": "https://upload.wikimedia.org/ferry.jpg",
          "page": "https://commons.wikimedia.org/wiki/File:Ferry.jpg", "licence": "CC0", "provider": "Wikimedia Commons"}
    ranked = photos._rank([stock, nc, ok])
    assert [x["id"] for x in ranked] == ["o1"]
    assert photos.pick("ferry at a harbour", ranked) is None
    assert photos.pick("ferry at a harbour", ranked, ask=lambda *a, **k: {"i": 0}) is None
    assert photos.pick("ferry at a harbour", ranked, ask=lambda *a, **k: {"i": 1})["id"] == "o1"
    assert photos.pick("office meeting", ranked, ask=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no"))) is None
    with pytest.raises(photos.PhotoError):
        photos.take(stock)


def test_kb_first_dresses_new_pages_including_canvas(tmp_path, monkeypatch):
    from deck_engine.studio.work import desk, hand
    r = {"pages": [
        {"own": {"layout": "canvas", "boxes": [{"i": 0, "x": 0.1, "y": 0.1, "w": 0.4, "h": 0.4}]}, "blocks": PG["blocks"]},
        {"blocks": PG["blocks"], "title": "no canvas yet"},
    ], "first": 0, "plan": {"title": "t"}, "spec": {"style": {"pack": "huawei-red"}}, "report": {"fails": 0}}
    seen = []
    monkeypatch.setattr(hand, "kb_first", lambda store: True)
    monkeypatch.setattr(hand, "dress", lambda pages, todo, *a, **k: seen.append(list(todo)) or (False, 0, 0))
    desk._kb_first(tmp_path, r, "zh", {}, 0, "src", [], lambda t: None, None)
    assert seen == [[0, 1]]


def test_nested_together_shares_the_cap(monkeypatch):
    import threading
    import time
    from deck_engine.studio import deck_like
    monkeypatch.setenv("DECK_STUDIO_PARALLEL", "2")
    deck_like._together_gate = None
    live, peak, lock = [], [0], threading.Lock()

    def work(_x):
        def inner(_y):
            with lock:
                live.append(1)
                peak[0] = max(peak[0], len(live))
            time.sleep(0.04)
            with lock:
                live.pop()
            return 1
        return deck_like.together(inner, list(range(3)))

    deck_like.together(work, list(range(3)))
    assert peak[0] <= 2
