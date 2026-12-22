"""Marks on pictures (deck_engine/marks.py): every box, circle, arrow and bracket has an exact name, on the slide, in
PowerPoint and on paper; a drawing with placeholder names or a branch nobody can choose is reported."""
import copy
import io
import json
import re
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from deck_engine import engine, marks, schema

MARKS = [{"shape": "box", "at": [.25, .18, .138, .72], "label": "Rack B02", "text": "42U, 11U free."},
         {"shape": "circle", "at": [.44, .38, .12, .05], "label": "PDU-A 12 号空开", "text": "标签缺失。"},
         {"shape": "arrow", "at": [.6, .085], "label": "Cable tray, 300 mm"},
         {"shape": "bracket", "at": [.60, .2, .14, .3], "label": "Upper half: switches"}]


@pytest.fixture(scope="module")
def room(tmp_path_factory):
    im = Image.new("RGB", (1600, 1000), "#DDE3E8")
    d = ImageDraw.Draw(im)
    for i in range(5):
        d.rectangle((120 + i * 280, 180, 340 + i * 280, 900), fill="#2B3238")
    f = tmp_path_factory.mktemp("room") / "room.png"
    im.save(f)
    return f


def deck(room, ms, **k):
    return {"kind": "deck", "meta": {"title": "Survey", "lang": "en"}, "style": {"pack": "huawei-review"}, "slides": [
        {"layout": "stack", "title": "One breaker in row B has no label", "blocks": [{"type": "image", "src": str(room), "licence": "own", "marks": ms, **k}]}]}


@pytest.mark.parametrize("change, says", [
    ({"label": ""}, "carries the exact name"), ({"label": None}, "carries the exact name"), ({"label": "here"}, "says nothing"), ({"label": "Box 1"}, "says nothing"), ({"label": "箭头"}, "says nothing"),
    ({"label": "区域A"}, "says nothing"), ({"label": "点这里"}, "says nothing"), ({"label": "x" * 49}, "characters"), ({"label": "Cable tray, 300 mm"}, "already the name"), ({"shape": "star"}, "not in"),
    ({"at": [.9, .1, .3, .1]}, "leaves the picture"), ({"at": [.1, .1]}, "as shares"), ({"at": [.1, .1, 0, .1]}, "leaves the picture"), ({"at": [float("nan"), .1, .1, .1]}, "is not a number"), ({"at": [120, 80, 40, 40]}, "leaves the picture")])
def test_a_mark_without_an_exact_name_or_place_is_refused(room, change, says):
    ms = copy.deepcopy(MARKS)
    ms[0].update(change)
    errs = schema.validate(deck(room, ms))
    assert any(says in e and "marks[" in e for e in errs), errs


@pytest.mark.parametrize("name", ["PDU-A 12 号空开", "机柜 B02", "Send", "发送", "CRM", "UPS", "按钮「开始做」", "Button Make it", "UPS2"])
def test_real_names_pass(name):
    assert not marks.says_nothing(name)


def test_marks_are_never_dropped_silently(room):
    s = deck(room, MARKS)
    assert schema.validate(s) == []
    s["slides"][0]["image"] = {"src": str(room), "licence": "own", "marks": MARKS}
    assert any("would be lost" in e for e in schema.validate(s))


def test_every_mark_is_native_named_and_apart(room, tmp_path):
    from pptx import Presentation
    from pptx.util import Emu
    r = engine.render(deck(room, MARKS), formats=("pptx", "png"), base_dir="/")
    assert r["report"]["fails"] == 0, json.dumps(r["report"], ensure_ascii=False)[:1500]
    sl = Presentation(io.BytesIO(next(v for k, v in r["files"].items() if k.endswith(".pptx")))).slides[0]
    pills = {}
    for sh in sl.shapes:
        if sh.has_text_frame and re.match(r"\d  ", sh.text_frame.text):
            pills[sh.text_frame.text[3:]] = sh
    assert set(pills) == {m["label"] for m in MARKS}
    boxes = [(p.left, p.top, p.left + p.width, p.top + p.height) for p in pills.values()]
    assert not [1 for i, a in enumerate(boxes) for b in boxes[:i] if marks._over(a, b) > 0], "a name covers another name"
    assert all(b[0] >= 0 and b[1] >= 0 and b[2] <= Emu(12192000) and b[3] <= Emu(6858000) for b in boxes)
    assert sum(1 for f in r["report"]["pptx_fallbacks"] if f["kind"] == "image") == 1           # the photo itself, nothing else
    told = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
    assert "11U free." in told and "标签缺失。" in told


def test_a_marked_picture_in_a_document_keeps_its_marks(room):
    from deck_engine import docs
    s = {"kind": "doc", "meta": {"title": "Survey", "lang": "en"}, "style": {"pack": "memo"}, "body": [{"type": "image", "src": room.name, "licence": "own", "marks": MARKS, "caption": "Row B"}]}
    b = docs.drawn(s, room.parent)["body"][0]
    import base64
    im = Image.open(io.BytesIO(base64.b64decode(b["src"].split(",", 1)[1]))).convert("RGB").resize((400, 200))
    red = sum(1 for p in im.getdata() if p[0] > 160 and p[1] < 70 and p[2] < 90)
    assert red > 300 and b["caption"] == "Row B" and "marks" not in b


def test_nine_small_targets_find_room(room):
    ms = [{"shape": "circle", "at": [.1 + (i % 3) * .3, .2 + (i // 3) * .3, .04, .04], "label": f"Port {'ABCDEFGHI'[i]}{i}7"} for i in range(9)]
    r = engine.render(deck(room, ms), formats=("png",), base_dir="/")
    assert r["report"]["fails"] == 0
    assert any("at most" in e for e in schema.validate(deck(room, ms + [{**ms[0], "label": "Port J97"}])))


def test_placeholder_names_and_blind_branches_are_reported():
    one = lambda **d: [r for r, _ in marks.nameless({"blocks": [{"type": "diagram", **d}]})]                      # noqa: E731
    assert one(diagram="process", items=[{"label": "Step 1"}, {"label": "Step 2"}]) == ["vague_label"]
    assert one(diagram="process", items=[{"label": "模块A"}, {"label": "模块B"}]) == ["vague_label"]
    assert one(diagram="process", items=[{"label": "Step 1", "text": "Send the form"}, {"label": "Site survey"}]) == []
    nodes = [{"id": "a", "label": "Over 5 days?"}, {"id": "b", "label": "Manager signs"}, {"id": "c", "label": "Booked"}]
    assert one(diagram="decision", nodes=nodes, edges=[{"from": "a", "to": "b", "label": "yes"}, {"from": "a", "to": "c"}]) == ["unlabelled_arrow"]
    assert one(diagram="decision", nodes=nodes, edges=[{"from": "a", "to": "b", "label": "yes"}, {"from": "a", "to": "c", "label": "no"}, {"from": "b", "to": "c"}]) == []


def test_the_house_and_the_examples_keep_the_law():
    root = Path(__file__).resolve().parent.parent
    bad = []
    for f in [root / "deck_engine" / "house.json", root / "deck_engine" / "exemplars.json", *sorted((root / "examples").glob("*.json"))]:
        def walk(x, at):
            if isinstance(x, dict):
                if isinstance(x.get("blocks"), list):
                    bad.extend((f.name, at, m) for m in marks.nameless(x))
                for k, v in x.items():
                    walk(v, f"{at}.{k}")
            elif isinstance(x, list):
                for i, v in enumerate(x):
                    walk(v, f"{at}[{i}]")
        walk(json.loads(f.read_text(encoding="utf-8")), "")
    assert not bad, "\n".join(map(str, bad))


def test_a_drawing_without_its_list_is_refused():
    s = lambda **d: schema.validate({"kind": "deck", "slides": [{"layout": "stack", "title": "The plan holds", "blocks": [{"type": "diagram", **d}]}]})     # noqa: E731
    assert any("drawn from 'steps'" in e and "found 'items'" in e for e in s(diagram="process", items=[{"label": "Survey"}]))
    assert s(diagram="process", steps=[{"label": "Survey"}, {"label": "Install"}]) == []
    assert all(s(diagram=k) for k in schema.NEEDS)


def test_a_picture_is_not_read_as_words():
    """'/XXX/' inside picture data is no placeholder; the same letters in the text are. A document may ask for its contents page."""
    import base64

    from deck_engine import engine
    b = io.BytesIO()
    Image.new("RGB", (60, 40), "#DDE3E8").save(b, "PNG")
    raw = b.getvalue() + b"\0" * (-len(b.getvalue()) % 3) + base64.b64decode("/XXX/AAA")
    uri = "data:image/png;base64," + base64.b64encode(raw).decode()
    assert "/XXX/" in uri
    s = {"kind": "doc", "meta": {"title": "Survey", "lang": "en"}, "style": {"pack": "memo"}, "toc": True,
         "body": [{"type": "heading", "level": 1, "text": "Row B"}, {"type": "paragraph", "text": "All is well."}, {"type": "image", "src": uri, "licence": "own", "caption": "Row B"}]}
    r = engine.render(s, formats=("pdf",))["report"]
    assert r["fails"] == 0 and any("Contents" in t for p in r["page_text"] for t in p["text"])
    s["body"][1]["text"] = "Load: XXX kW"
    assert engine.render(s, formats=("pdf",))["report"]["fails"] == 1
