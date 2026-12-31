"""The template-first harness: what the model may see, which figures may stand, which questions go back to a person."""
import json

import pytest

from deck_engine.studio import kb_fill as k


def test_masker_hides_names_mails_and_digits(tmp_path):
    f = tmp_path / "mask.txt"
    f.write_text("Acme Bank\nLim Wei\n", "utf-8")
    out = k.Masker(str(f))("acme bank, lim wei, a.b@acme.example, 4 racks of 96 kW")
    assert "acme" not in out.lower() and "lim" not in out.lower() and "@" not in out
    assert not any(c.isdigit() for c in out)


@pytest.mark.parametrize("text,bad", [
    ("total 241", []), ("up 32%", []), ("182 racks", []), ("grew 99.9%", ["99.9"]), ("777 servers", ["777"]),
    ("on 2026-12-21 at 09:30, 7x24", []),
])
def test_a_figure_stands_in_the_materials_or_follows_from_one_line(text, bad):
    ok = k.Figures("Racks: 182 now, 241 planned", "| site | kW |\n| A | 88 |\n| B | 120 |")
    got = k.untraced({"title": text}, ok)
    assert [b.replace(" ", "") for b in got] == bad


def test_column_sum_is_allowed_and_a_wrong_sum_is_not():
    ok = k.Figures("| site | kW |\n| A | 88 |\n| B | 120 |\n| C | 95 |")
    assert k.untraced({"t": "303 kW"}, ok) == []
    assert k.untraced({"t": "350 kW"}, ok)


def test_questions_are_ranked_merged_and_capped():
    raw = [{"rank": 2, "field": "PO date", "ask": "a?"}, {"rank": 1, "field": "Owner", "ask": "b?"}, {"field": "po_date", "ask": "c?"}, {"field": "x"}, "junk"]
    q = k.questions(raw + [{"field": f"f{i}", "ask": "q?"} for i in range(30)])
    assert [m["field"] for m in q[:2]] == ["Owner", "PO date"] and len(q) == 12
    assert sum(m["field"].lower().startswith("po") for m in q) == 1


def test_gather_refuses_a_fact_whose_figure_is_in_no_document(monkeypatch):
    monkeypatch.setattr(k, "ask", lambda *a, **kw: {"facts": [{"slide": 1, "field": "kW", "value": "88 kW", "doc": "survey"}, {"slide": 1, "field": "cost", "value": "SGD 5,120", "doc": "PO"}], "missing": []})
    got = k.gather([{"moment": "site_survey", "title": "Site"}], [[{"needs": []}]], "Rack load 88 kW")
    assert [f["field"] for f in got["facts"]] == ["kW"] and [f["field"] for f in got["refused"]] == ["cost"]


def test_an_answer_without_its_outer_key_is_asked_again(monkeypatch):
    answers = iter(['{"slide": 1}', json.dumps({"facts": []})])
    monkeypatch.setattr(k.provider, "complete", lambda *a, **kw: (next(answers), {}))
    monkeypatch.setattr(k.time, "sleep", lambda s: None)
    assert k.ask("s", "p", need="facts") == {"facts": []}


def test_ledger_makes_a_used_page_dearer_and_can_take_it_back(tmp_path):
    led = k.Ledger(tmp_path / "usage.json")
    t = {"ref": "r1", "bg": "b1", "item": "i1"}
    free = led.cost(t)
    led.take(t)
    assert led.cost(t) > free and k.Ledger(tmp_path / "usage.json").cost(t) == led.cost(t)
    led.give_back(t)
    assert led.cost(t) == free


def test_engine_pages_are_all_native_and_carry_a_moment():
    pats = k.patterns()
    assert len(pats) >= 90
    assert len({p["ref"] for p in pats}) == len(pats)


def test_a_short_name_is_a_word_of_its_own(tmp_path):
    (tmp_path / "m.txt").write_text("LTA\nAcme Bank\n", "utf-8")
    m = k.Masker(str(tmp_path / "m.txt"))
    assert m("Delta electronics") == "Delta electronics"
    assert "LTA" not in m("新加坡LTA项目") and "LTA" not in m("LTA-2") and "Acme" not in m("Acme Banking")


def test_a_schema_error_survives_the_render_pool():
    import pickle
    from deck_engine.engine import SpecError
    assert pickle.loads(pickle.dumps(SpecError(["slides[0]: a", "slides[1]: b"]))).errors == ["slides[0]: a", "slides[1]: b"]


@pytest.mark.parametrize("kind", list(k.COVERS))
def test_cover_words_stand_on_a_plain_area(kind, tmp_path):
    from PIL import Image
    Image.new("RGB", (1600, 1200), "#88AACC").save(tmp_path / "p.jpg")
    s = k.cover_slide(kind, {"title": "Ascend cluster delivery review for the year", "subtitle": "Three conditions to close", "meta": "Dec"}, {"src": str(tmp_path / "p.jpg")})
    words = [b for b in s["boxes"] if b.get("text")]
    plain = [b for b in s["boxes"] if b.get("shape") and b["w"] > .3 and b["h"] > .2]
    photo = next(b for b in s["boxes"] if b.get("image"))
    for w in words:
        inside = any(p["x"] <= w["x"] and w["x"] + w["w"] <= p["x"] + p["w"] + .001 and p["y"] <= w["y"] and w["y"] + w["h"] <= p["y"] + p["h"] + .001 for p in plain)
        below = w["y"] >= photo["y"] + photo["h"]
        assert inside or below or k.COVERS[kind].get("fade"), (kind, w)
    ys = sorted((w["y"], w["h"]) for w in words)
    assert all(a + h <= b + 1e-6 for (a, h), (b, _) in zip(ys, ys[1:]))


def test_contrast_reads_the_shape_under_the_words():
    from deck_engine.layouts import _ground
    band, photo = {"x": 0, "y": .6, "w": 1, "h": .4, "shape": {"kind": "rect", "fill": "#17171B"}}, {"x": 0, "y": 0, "w": 1, "h": 1, "image": {"src": "a"}}
    word = {"x": .1, "y": .7, "w": .5, "h": .1, "text": "t"}
    assert _ground([photo, band, word], 2) == "#17171B"
    assert _ground([band, photo, word], 2) == ""                         # the photo covers the band
    assert _ground([photo, band, dict(word, y=.55)], 2) == ""            # half on the photo: not known


def test_jpeg_preview_bytes_are_labelled_jpeg_not_png(monkeypatch):
    """Repair shots from engine.preview are JPEG. Labelling them PNG blocks the model."""
    seen = {}

    def complete(role, messages, max_tokens=0, schema=None):
        seen["url"] = messages[1]["content"][1]["image_url"]["url"]
        return '{"ok": true}', {"input_tokens": 1, "output_tokens": 1}

    monkeypatch.setattr(k.provider, "complete", complete)
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 24
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
    k.ask("s", "p", 20, None, images=[jpeg])
    assert seen["url"].startswith("data:image/jpeg;base64,"), seen["url"][:40]
    k.ask("s", "p", 20, None, images=[png])
    assert seen["url"].startswith("data:image/png;base64,"), seen["url"][:40]


def test_fixed_chinese_words_of_a_template_are_found_in_an_english_deck():
    slide = {"layout": "canvas", "boxes": [{"text": "\u8b70\u7a0b", "font": "\u9ed1\u4f53"}, {"text": "Target"}]}
    assert k.foreign(slide, "en") == ["\u8b70\u7a0b"] and k.foreign(slide, "zh") == []
