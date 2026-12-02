"""Fast tests: no browser."""
import copy

from conftest import load
from deck_engine import schema, story
from deck_engine.docs import Numberer, cjk_w, issuer_pt
from deck_engine.style import load_pack


def test_examples_validate():
    for name in ("retail-board.json", "hw-business-review.json", "portfolio-matrix.json", "doc-gov-notice.json",
                 "doc-annual-report.json", "doc-memo.json"):
        assert schema.validate(load(name)) == [], name


def test_schema_reports_readable_paths():
    spec = copy.deepcopy(load("retail-board.json"))
    spec["style"]["pack"] = "no-such-pack"
    spec["slides"][1]["blocks"][0]["categories"] = ["a"]
    errs = schema.validate(spec)
    assert any(e.startswith("style.pack") for e in errs)
    assert any("slides[1].blocks[0]" in e for e in errs)


def test_doc_pack_on_deck_is_refused():
    spec = copy.deepcopy(load("retail-board.json"))
    spec["style"]["pack"] = "gov-official"
    assert any("is a doc pack" in e for e in schema.validate(spec))


def test_colours_must_be_hex():
    spec = copy.deepcopy(load("retail-board.json"))
    spec["style"]["accent"] = "red;background:url(http://x/)"
    assert any(e.startswith("style.accent") for e in schema.validate(spec))


def test_size_limits():
    spec = copy.deepcopy(load("retail-board.json"))
    spec["slides"] = spec["slides"] * 50
    assert any("limit" in e for e in schema.validate(spec))


def test_evidence_rule_catches_a_number_the_slide_does_not_show():
    spec = copy.deepcopy(load("retail-board.json"))
    assert story.check(spec)["slides"][1] == []
    spec["slides"][1]["title"] = "Three moves lift operating margin from 8.1% to 11.5% within 12 months"
    msgs = [x["msg"] for x in story.check(spec)["slides"][1]]
    assert msgs and "11.5" in msgs[0]


def test_ghost_deck_and_ending():
    spec = load("hw-business-review.json")
    res = story.check(spec)
    assert len(res["ghost"]) == len(spec["slides"])
    assert res["deck"] == []  # ends on a decision slide
    spec = copy.deepcopy(spec)
    spec["slides"] = spec["slides"][:-1]  # drop the closing slide
    assert any(x["rule"] == "ending" for x in story.check(spec)["deck"])


def test_gov_numbering_and_issuer_fit():
    pack = load_pack("gov-official")
    n = Numberer(pack["numbering"])
    assert [n.next(1), n.next(2), n.next(2), n.next(3), n.next(4), n.next(1)] == ["一、", "（一）", "（二）", "1.", "（1）", "二、"]
    assert cjk_w("2026年11月30日") == 7
    # a ten-character issuer line must shrink below 42pt to fit 156 mm
    assert issuer_pt(pack, "天海市数据管理局文件") < 42


def test_memo_numbering():
    n = Numberer(load_pack("memo")["numbering"])
    assert [n.next(1), n.next(2), n.next(1)] == ["1. ", "1.1 ", "2. "]


def test_point_charts_validate_points_not_categories():
    spec = copy.deepcopy(load("portfolio-matrix.json"))
    assert schema.validate(spec) == []
    scatter = spec["slides"][1]["blocks"][0]
    scatter["points"] = scatter["points"][:1]
    assert any("2 to 40 points" in e for e in schema.validate(spec))
    bubble = spec["slides"][2]["blocks"][0]
    bubble["points"][0].pop("size")
    assert any("positive numeric size" in e for e in schema.validate(spec))


def test_heat_cell_text_keeps_contrast():
    from deck_engine.blocks import _heat_style
    from deck_engine.style import resolve
    from deck_engine.util import luminance
    for pack in ("huawei-red", "consult", "research", "cn-dashboard", "editorial", "dark-ops", "cinematic-blue"):
        st = resolve({"pack": pack})
        for v in range(0, 101, 5):
            css = _heat_style({"key": "v"}, v, (0, 100), st)
            bg, ink = css.split("background:")[1].split(";")[0], css.split("color:")[1]
            a, b = sorted((luminance(bg), luminance(ink)))
            assert (b + 0.05) / (a + 0.05) >= 4.49, (pack, v, bg, ink)


def test_heat_is_darker_where_the_value_is_larger():
    # A risk column with higher_is_better false still reads darkest at the highest risk.
    from deck_engine.blocks import _heat_style
    from deck_engine.style import resolve
    from deck_engine.util import luminance
    st = resolve({"pack": "huawei-red"})
    col = {"key": "risk", "higher_is_better": False}
    bg = {v: _heat_style(col, v, (0.18, 0.55), st).split("background:")[1].split(";")[0] for v in (0.18, 0.55)}
    assert luminance(bg[0.55]) < luminance(bg[0.18])


def test_chromium_args_stay_empty_unless_set(monkeypatch):
    monkeypatch.delenv("DECK_ENGINE_CHROMIUM_ARGS", raising=False)
    from deck_engine.browser import _chromium_args
    assert _chromium_args() == []
    monkeypatch.setenv("DECK_ENGINE_CHROMIUM_ARGS", "--disable-dev-shm-usage --no-sandbox")
    assert _chromium_args() == ["--disable-dev-shm-usage", "--no-sandbox"]


def test_number_and_unit_never_split():
    from deck_engine.util import rich
    out = rich("缺口最大，为190公斤，增长==12.5%==，RS622XKR，Q3，v1.5")
    assert '<span class="nw">190公斤</span>' in out
    assert '<span class="nw">12.5%</span>' in out
    assert "RS622XKR" in out and '"nw">622' not in out and '"nw">3' not in out and '"nw">1.5' not in out


def test_chinese_deck_gets_chinese_column_labels_and_whole_notes():
    from deck_engine.compose import compose, zh_label
    assert zh_label("capacity_kg") == "容量（公斤）"
    assert zh_label("lead_time_days") == "交期（天）"
    assert zh_label("reorder_level_kg") == "补货线（公斤）"
    assert zh_label("cctv_camera_id") is None
    ev = {"kind": "deck", "title": "两座仓库接近满载", "lang": "zh", "source": "示例数据",
          "sections": [{"title": "WH-E负载率97.8%", "body": "WH-E已装88,000公斤；WH-D只装了31,000公斤。",
                        "rows": [{"location_id": "WH-E", "capacity_kg": 90000, "load_pct": 97.8},
                                 {"location_id": "WH-D", "capacity_kg": 120000, "load_pct": 25.8}]},
                       {"title": "下一步", "body": "调仓至WH-D；补货"}]}
    spec, _ = compose(ev)
    blocks = [b for s in spec["slides"] for b in s.get("blocks", [])]
    labels = [c["label"] for b in blocks if b["type"] == "table" for c in b["columns"]]
    assert labels == ["地点编号", "容量（公斤）", "负载（%）"]
    notes = [b["text"] for b in blocks if b["type"] == "callout"]
    assert "WH-E已装88,000公斤；WH-D只装了31,000公斤。" in notes
    assert spec["slides"][-1]["items"] == ["调仓至WH-D", "补货"]

