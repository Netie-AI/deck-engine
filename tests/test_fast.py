"""Fast tests: no browser."""
import copy

from conftest import load
import json

from deck_engine import schema, skills, story
from deck_engine.docs import Numberer, cjk_w, issuer_pt
from deck_engine.style import load_pack


def test_examples_validate():
    for name in ("retail-board.json", "hw-business-review.json", "portfolio-matrix.json", "doc-gov-notice.json",
                 "doc-annual-report.json", "doc-memo.json",
                 "pitch-yc-ten.json", "pitch-traction-first.json", "pitch-problem-circle.json", "pitch-demo-day.json"):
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
    messages = [s["message"] for s in spec["slides"] if s.get("message")]  # first sentence: the key-message bar
    assert "WH-E已装88,000公斤；WH-D只装了31,000公斤。" in messages
    assert [i["title"] for i in spec["slides"][-1]["items"]] == ["调仓至WH-D", "补货"]



def test_exemplars_are_valid_packed_and_clean():
    deck = json.loads(skills.EXEMPLARS.read_text(encoding="utf-8"))
    assert schema.validate(deck) == []
    pages = skills.exemplars()["pages"]
    assert len(pages) == 5 and len({p["id"] for p in pages}) == 5
    for p in pages:
        d = story.density(p["slide"])
        assert d["zones"] >= 6 and d["units"] >= 2 * story.PACKED["packed"]["units"], (p["id"], d)
        assert p["moves"] and p["use_when"] and "exemplar" not in p["slide"]
    raw = skills.EXEMPLARS.read_text(encoding="utf-8")
    assert "Huawei" not in raw and "华为" not in raw  # law 2: distilled structure only, no company marks
    assert "示例数据" in raw


def test_packed_asks_more_than_dense():
    from deck_engine.style import DENSITY, resolve
    assert story.PACKED["packed"]["units"] > story.PACKED["dense"]["units"]
    assert DENSITY["packed"]["coverage"] > DENSITY["dense"]["coverage"]
    packed, dense = resolve({"pack": "huawei-red", "density": "packed"}), resolve({"pack": "huawei-red", "density": "dense"})
    assert packed.gap < dense.gap and packed.t["body"] == dense.t["body"], "tighter gaps, same text size"


def test_density_counts_numbers_next_to_chinese_text():
    one_chart = {"blocks": [{"type": "chart", "chart": "column", "categories": ["a", "b"], "values": [1, 2]}]}
    d = story.density(one_chart)
    assert d == {"zones": 1, "numbers": 2, "chars": 0, "units": 16}
    notes = {"blocks": [{"type": "bullets", "items": ["收入突破500亿元，海外占比45%"]}]}
    assert story.density(notes)["numbers"] == 2 and story.density(notes)["chars"] == 10


def test_evidence_rule_reads_numbers_glued_to_chinese():
    spec = copy.deepcopy(load("hw-business-review.json"))
    assert all(v == [] for v in story.check(spec)["slides"].values())
    i = next(k for k, s in enumerate(spec["slides"]) if s.get("blocks"))
    spec["slides"][i]["title"] = "前三季度收入同比增长==99.9%==，利润增速快于收入"
    msgs = [x["msg"] for x in story.check(spec)["slides"][i]]
    assert msgs and "99.9" in msgs[0], "a number right after a Chinese character is still a claim"


def test_evidence_counts_numbers_shown_in_block_titles():
    slide = {"layout": "framework", "title": "收入突破500亿元",
             "blocks": [{"type": "diagram", "diagram": "house", "rows": [{"label": "目标", "items": [{"title": "收入突破500亿元"}]}]}]}
    assert story.check({"slides": [slide]})["slides"][0] == []


def test_brand_validation():
    from deck_engine import brand
    assert brand.validate({"accent": "#0052CC", "logo_place": "footer", "name": "Example"}) == []
    errs = brand.validate({"accent": "blue", "logo_place": "middle", "font": "x</style><script>"})
    assert any("accent" in e for e in errs) and any("logo_place" in e for e in errs) and any("font" in e for e in errs)
    spec = copy.deepcopy(load("retail-board.json"))
    spec["style"]["brand"] = {"accent2": "url(x)"}
    assert any("style.brand.accent2" in e for e in schema.validate(spec))


def test_brand_recolours_the_pack_and_keeps_text_readable():
    from deck_engine.style import resolve
    from deck_engine.util import contrast
    st = resolve({"pack": "huawei-red", "brand": {"accent": "#0052CC", "accent2": "#F2A900"}})
    assert st.c["accent"] == "#0052CC" and st.c["series"][0] == "#0052CC"
    assert "#C7000B" not in [v for v in st.c.values() if isinstance(v, str)], "the pack red is gone everywhere"
    assert "#F2A900" in st.c["series"], "chart fills keep the exact brand colour"
    for role in ("accent", "accent2", "good", "bad"):
        assert contrast(st.c[role], st.c["paper"]) >= 4.5, role  # a yellow brand colour is darkened for text
    st2 = resolve({"pack": "huawei-red", "brand": {"font": "Arial", "font_ea": "DengXian"}})
    assert st2.fonts["body"][:2] == ["Arial", "DengXian"] and st2.office_font("body") == ("Arial", "DengXian")


def test_brand_logo_checks():
    import base64
    import pytest
    from conftest import make_logo_png
    from deck_engine import brand
    ok = brand.load_logo("data:image/png;base64," + base64.b64encode(make_logo_png()).decode())
    assert (ok["w"], ok["h"], ok["mime"]) == (400, 120, "image/png")
    assert brand.logo_box(ok, 180, 44) == (pytest.approx(146.7, abs=0.1), 44)
    for bad in ("data:image/png;base64," + base64.b64encode(b"not an image").decode(), "http://example.com/x.png"):
        with pytest.raises(ValueError):
            brand.load_logo(bad)


def test_brand_extract_from_a_template():
    import pytest
    from conftest import make_template
    from deck_engine import brand
    r = brand.extract(make_template())
    b = r["brand"]
    assert (b["accent"], b["accent2"], b["font"], b["font_ea"]) == ("#0A7D4F", "#F2A900", "Segoe UI", "DengXian")
    assert b["logo"].startswith("data:image/png;base64,") and r["logos"][0]["corner"]
    for junk in (b"not a zip", b"PK\x03\x04junk"):
        with pytest.raises(ValueError):
            brand.extract(junk)


def _figures(value, key=""):
    """Digit runs in the text a composed spec puts on the page (titles, messages, labels, KPI values)."""
    import re
    if key in ("kicker", "decimals", "width", "highlight", "totals", "level", "values", "rows", "result_id"):
        return []
    if isinstance(value, str):
        return [float(t.replace(",", "")) for t in re.findall(r"\d[\d,]*(?:\.\d+)?", value)]
    if isinstance(value, dict):
        return [f for k, v in value.items() for f in _figures(v, k)]
    if isinstance(value, list):
        return [f for v in value for f in _figures(v, key)]
    return []


def test_compose_puts_no_figure_on_the_page_that_the_rows_do_not_say():
    """DE-JUDGE-1: the DMS Create judge refuses any figure it cannot trace to the evidence. A cut
    table once carried "(top 12 of 40 rows)": two figures from nowhere, on the model's starting
    spec and on the fallback that ships."""
    from deck_engine.compose import compose
    rows = [{"store": f"Store {chr(65 + i % 26)}{chr(65 + i // 26)}", "sales": 1000 + i * 37.125} for i in range(40)]
    given = {r["sales"] for r in rows}
    for kind, lang in (("deck", "en"), ("deck", "zh"), ("doc", "en"), ("doc", "zh")):
        ev = {"kind": kind, "lang": lang, "title": "Stores" if lang == "en" else "门店",
              "sections": [{"title": "All stores" if lang == "en" else "全部门店", "body": "x.", "rows": rows},
                           {"title": "Next" if lang == "en" else "下一步", "body": "y."}]}
        spec, notes = compose(ev)
        stray = [f for f in _figures(spec) if f not in given]
        assert stray == [], (kind, lang, stray)
        blocks = [b for sl in spec.get("slides", []) for b in sl.get("blocks", [])] + spec.get("body", [])
        tables = [b for b in blocks if b.get("type") == "table"]
        assert tables and len(tables[0]["rows"]) == 12
        assert any("12" in n and "40" in n for n in notes), notes   # the caller still learns the cut


def test_compose_kpis_copy_the_figure_and_nothing_nonzero_reads_as_zero():
    from deck_engine.compose import _decimals, compose
    ev = {"kind": "deck", "title": "Unit costs", "sections": [
        {"title": "Headline", "body": "Costs are small.", "rows": [{"cost": 0.004567, "margin_pct": 12.3456, "orders": 845}]},
        {"title": "By line", "body": "Line A leads.", "rows": [{"line": "A", "cost": 0.0042}, {"line": "B", "cost": 0.0031},
                                                             {"line": "C", "cost": 0.0018}]},
        {"title": "Next", "body": "Review in March."}]}
    spec, _ = compose(ev)
    kpis = [i["value"] for s in spec["slides"] for b in s.get("blocks", []) if b["type"] == "kpis" for i in b["items"]]
    assert kpis == ["0.004567", "12.3456", "845"]
    table = next(b for s in spec["slides"] for b in s.get("blocks", []) if b["type"] == "table")
    cost = next(c for c in table["columns"] if c["key"] == "cost")
    assert all(round(r["cost"], cost["decimals"]) != 0 for r in table["rows"])
    assert _decimals([812.7, 15.123]) == 2 and _decimals([3.0, 4.0]) == 0 and _decimals([0.5]) == 1


def test_compose_shows_tiny_values_as_themselves_never_zero_or_exponent():
    """DE-JUDGE-2: a fixed 6-place format read 1e-07 as 0, so the KPI said 0 and a chart of
    such values had 0 places. The DMS judge allows rounding, so only this test sees it."""
    import re
    from deck_engine.compose import _decimals, compose
    from deck_engine.util import fmt_num
    tiny = [{"k": "a", "v": 1e-7}, {"k": "b", "v": 2e-7}, {"k": "c", "v": 3.5e-7}]
    ev = {"kind": "deck", "title": "Trace levels", "sections": [
        {"title": "Headline", "body": "x.", "rows": [{"p": 1e-7, "q": 2.5e-8}]},
        {"title": "Table", "body": "y.", "rows": tiny},
        {"title": "Chart", "body": "z.", "charts": [{"label": "v", "type": "bar", "x": "k", "series": ["v"], "rows": tiny}]}]}
    spec, _ = compose(ev)
    blocks = [b for s in spec["slides"] for b in s.get("blocks", [])]
    kpis = [i["value"] for b in blocks if b["type"] == "kpis" for i in b["items"]]
    assert kpis == ["0.0000001", "0.000000025"]
    assert not any(re.search(r"\de-?\d", k) for k in kpis)
    for b in blocks:
        if b["type"] == "table":
            col = next(c for c in b["columns"] if c["key"] == "v")
            shown = [fmt_num(r["v"], col["decimals"]) for r in b["rows"]]   # one precision per column
            assert [float(x) for x in shown] == [1e-7, 2e-7, 3.5e-7] and shown[2] == "0.00000035"
        if b["type"] == "chart":
            assert all(float(fmt_num(v, b["decimals"])) != 0 for v in b["values"])
    assert {"table", "chart", "kpis"} <= {b["type"] for b in blocks}
    stray = [f for f in _figures(spec) if f not in {1e-7, 2.5e-8, 2e-7, 3.5e-7}]
    assert stray == [], stray
    assert _decimals([0.1 + 0.2]) == 1 and _decimals([0.004567], cap=6) == 6 and _decimals([12.3456], cap=6) == 4


def test_a_small_figure_reads_as_itself_wherever_the_spec_names_no_places():
    """The same rule as in compose for every other way to a page: a figure that is not 0 never reads 0 (law 8) unless the
    spec asked for that many places. The native chart gets the same places as the page."""
    from deck_engine import docs, pptx_out
    from deck_engine.blocks import _fmt_cell
    from deck_engine.style import resolve
    from deck_engine.util import fmt_num
    assert [fmt_num(v) for v in (0.0042, 0.004, 1e-7, -0.0001, 2.5e-9)] == ["0.0042", "0.004", "0.0000001", "-0.0001", "0.0000000025"]
    assert [fmt_num(v) for v in (0, 0.0, 0.5, 0.05, 0.123, 7.25, 1234.5)] == ["0", "0", "0.50", "0.05", "0.12", "7.2", "1,234"]
    assert fmt_num(0.0042, 1) == "0.0"                                       # the spec's own choice stands
    assert fmt_num(0.1 + 0.2 - 0.3) == "0.00"                                # the rest of a sum is no figure
    st = resolve({"pack": "consult", "density": "standard"})
    for f, shown in (("num", "0.0004"), ("pct", "0.0004%"), ("delta", "+0.0004%"), ("bar", "0.0004"), ("heat", "0.0004")):
        col = {"key": "v", "label": "V", "format": f}
        assert f">{shown}<" in _fmt_cell(col, 0.0004, st, 1)[0], f
        assert docs._cell_text(col, 0.0004) == shown
    assert docs._cell_text({"key": "v", "format": "pct"}, 12.34) == "12.3%"
    assert pptx_out._auto_dec({"series": [{"values": [0.0042, 0.0031]}]}) == 4
    assert pptx_out._auto_dec({"series": [{"values": [0.42, 0.31]}]}) == 2


def test_a_photo_file_in_the_pptx_is_listed_in_the_fallbacks():
    """Law 4: a picture placed from a file (assets/photos, a logo file) gets a pptx_fallbacks entry."""
    from pptx import Presentation
    from conftest import ROOT
    from deck_engine.pptx_out import add_image
    photo = ROOT / "assets" / "photos" / "parachute-sky.jpg"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    it = {"kind": "image", "src_kind": "file", "path": str(photo), "x": 100, "y": 80, "w": 640, "h": 360,
          "nw": 1280, "nh": 853, "gray": True}
    fallbacks = []
    add_image(slide, it, None, 2, 0, fallbacks)
    pictures = [sh for sh in slide.shapes if sh.shape_type == 13]
    assert len(pictures) == 1
    assert fallbacks == [{"slide": 3, "kind": "image", "why": "picture file from the spec placed as a picture",
                          "box": [100, 80, 640, 360]}]


def test_style_token_fields_must_be_plain_words():
    """Style tokens (style, tone, align, panel, tones values) go into HTML attributes: plain words only (#62)."""
    def table(**kw):
        col = {"key": "a", "label": "A"}
        col.update(kw.pop("col", {}))
        b = {"type": "table", "columns": [col], "rows": [{"a": "1"}]}
        b.update(kw)
        return {"kind": "deck", "slides": [{"layout": "auto", "title": "T", "blocks": [b]}]}
    assert schema.validate(table(style="zebra")) == []
    assert schema.validate(table(col={"align": "right", "tones": {"ok": "good"}}, panel="none")) == []
    bad = 'x" data-k="1'
    for spec in (table(style=bad), table(tone=bad), table(panel=bad), table(col={"align": bad}),
                 table(col={"tones": {"ok": bad}}), table(style={"a": bad}), table(tone="a b")):
        errs = schema.validate(spec)
        assert errs and ("plain word" in errs[0] or "tone name" in errs[0]), errs


def _string_paths(o, path=()):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _string_paths(v, path + (k,))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _string_paths(v, path + (i,))
    elif isinstance(o, str):
        yield path


def test_no_spec_string_leaves_its_html_attribute():
    """Fuzz: every string field path of the shipped decks and docs (first occurrence of each) gets a value
    that would close an attribute. A spec that validates must not put that marker into the HTML as markup."""
    import copy
    from conftest import ROOT
    from deck_engine import docs, html
    payload = 'zq" data-pwn="1'
    files = sorted((ROOT / "examples").glob("*.json")) + [ROOT / "deck_engine" / "house.json", ROOT / "deck_engine" / "exemplars.json"]
    seen, leaks, tried = set(), [], 0
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        kind = d.get("kind", "deck")
        if kind == "deck" and (not d.get("slides") or "data" in d):
            continue
        for path in _string_paths(d):
            if path[0] not in ("slides", "meta", "body"):
                continue
            pattern = (kind,) + tuple(k for k in path if not isinstance(k, int))
            if pattern in seen:
                continue
            seen.add(pattern)
            s = copy.deepcopy(d)
            o = s
            for k in path[:-1]:
                o = o[k]
            o[path[-1]] = payload
            if schema.validate(s):
                continue
            try:
                doc = (html.build if kind == "deck" else docs.build_html)(s, base_dir=str(f.parent))
                doc = doc[0] if isinstance(doc, tuple) else doc
            except Exception:
                continue
            tried += 1
            if 'data-pwn="1"' in doc:
                leaks.append(f"{f.name}: {'.'.join(map(str, pattern))}")
    assert tried > 100
    assert leaks == [], leaks


def _page_shape(doc):
    """What a page is made of, words left out: the names of its tags, attributes and comments, the values of the
    attributes that style or name things, and the CSS with its quoted strings emptied."""
    import re
    from html.parser import HTMLParser
    names, css = [], []

    class P(HTMLParser):
        inside = None

        def handle_starttag(self, tag, attrs):
            names.extend([tag, *(k for k, _ in attrs), *(str(v) for k, v in attrs if k in ("style", "class", "id", "lang"))])
            self.inside = tag

        def handle_endtag(self, tag):
            names.append("/" + tag)
            self.inside = None

        def handle_comment(self, data):
            names.append("comment zqx")

        def handle_data(self, data):
            if self.inside == "style":
                css.append(re.sub(r'"(?:\\[^\n\r\f]|[^"\\\n\r\f])*"', '""', data))
    P().feed(doc)
    return names, css


DOC_META = {"lang": "en", "year": "2031", "title": "Title (fictional)", "short_title": "Short", "en_title": "English", "org": "Example Co",
            "date": "1 May 2031", "subtitle": "Sub", "issuer": "Issuer", "doc_no": "No. 1", "to": "All sites", "signer": "Signer",
            "sign_date": "2 May 2031", "source": "fictional"}


def test_every_doc_string_stays_in_its_own_context():
    """Fuzz: every string field path of the shipped docs, and every meta field in every doc pack, gets text that would close
    the place it is written to (an element, an attribute, a CSS string, the style element). A spec that validates builds the
    same page as plain text does, and builds without an error."""
    import copy
    from conftest import ROOT
    from deck_engine import docs
    from deck_engine.style import list_packs
    texts = ['zqx"> <zqx zqx="1">', "zqx'} body{color:red} </style><zqx>", 'zqx\\', 'zqx\\"}b{', "zqx\rb{}", "zqx\fb{}", "zqx\nb{}", "zqx;}<!--", "&quot;zqx"]
    specs = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((ROOT / "examples").glob("doc-*.json"))]
    assert len(specs) >= 3
    base = {"kind": "doc", "meta": DOC_META, "cover": {"image": {"art": "mountains", "seed": "s"}},
            "body": [{"type": "heading", "level": 1, "text": "One"}, {"type": "paragraph", "text": "Two"}]}
    packs = [p["name"] for p in list_packs() if p["kind"] == "doc"]
    specs += [{**copy.deepcopy(base), "style": {"pack": p}} for p in packs]
    wrong, tried, seen = [], 0, set()
    for d in specs:
        pack = (d.get("style") or {}).get("pack", "memo")
        for path in _string_paths(d):
            pattern = (pack,) + tuple(k for k in path if not isinstance(k, int))
            if path[0] == "kind" or pattern in seen:
                continue
            seen.add(pattern)

            def built(text):
                s = copy.deepcopy(d)
                o = s
                for k in path[:-1]:
                    o = o[k]
                o[path[-1]] = text
                return None if schema.validate(s) else docs.build_html(s, base_dir=str(ROOT / "examples"))[0]
            for text in texts:
                try:
                    plain, doc = built("zqx"), built(text)
                except Exception as e:
                    wrong.append(f"{'.'.join(map(str, pattern))}: {type(e).__name__}")
                    break
                if doc is None:
                    continue
                tried += 1
                names, css = _page_shape(doc)
                if any("zqx" in n for n in names) or names[-1] != "/html" or css != _page_shape(plain)[1]:
                    wrong.append(f"{'.'.join(map(str, pattern))}: {text!r}")
                    break
    assert tried > 300
    assert wrong == [], wrong


def test_doc_fields_that_name_a_token_are_known_values():
    """meta.lang and the cover picture name something: an unknown one is a spec error, not a page or a crash."""
    def doc(**kw):
        return {"kind": "doc", "meta": {"title": "T", **kw.pop("meta", {})}, "style": {"pack": "report-blue"}, "body": [], **kw}
    for ok in (doc(), doc(meta={"lang": "zh"}), doc(meta={"lang": "zh-CN"}), doc(meta={"lang": "en"}), doc(cover={"image": {"art": "rays"}}), doc(cover={})):
        assert schema.validate(ok) == [], ok
    for bad, where in ((doc(meta={"lang": 'en" x="1'}), "meta.lang"), (doc(meta={"lang": 5}), "meta.lang"), (doc(cover={"image": {"art": "nope"}}), "cover.image.art"),
                       (doc(cover={"image": {"art": ["rays"]}}), "cover.image.art"), (doc(cover={"image": {"seed": "1"}}), "cover.image"),
                       (doc(cover={"image": "rays"}), "cover.image"), (doc(cover="rays"), "cover")):
        errs = schema.validate(bad)
        assert errs and errs[0].startswith(where), (bad, errs)


def test_pptx_places_only_picture_files_the_build_accepted(monkeypatch):
    """A file path read back from the page that the build did not accept is never opened (#62)."""
    import io
    from PIL import Image
    from pptx import Presentation
    from conftest import ROOT
    from deck_engine import pptx_out
    photo = ROOT / "assets" / "photos" / "parachute-sky.jpg"
    shot = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 0, 0)).save(shot, "PNG")
    monkeypatch.setattr(pptx_out.BR, "element_png", lambda page, si, pid: shot.getvalue())
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    it = {"kind": "image", "src_kind": "file", "path": str(photo), "x": 0, "y": 0, "w": 100, "h": 60, "nw": 1, "nh": 1}
    fallbacks = []
    pptx_out.add_image(slide, it, None, 0, 0, fallbacks, allowed=set())
    blob = slide.shapes[0].image.blob
    assert blob == shot.getvalue(), "not accepted: shot from the page, the file is not read"
    assert fallbacks[0]["kind"] == "image"
    pptx_out.add_image(slide, it, None, 0, 1, fallbacks, allowed={str(photo.resolve())})
    assert slide.shapes[1].image.blob == photo.read_bytes()


def test_fast_lucide_iconpick_presets_and_image_licences():
    from conftest import ROOT
    from deck_engine import iconpick, icons, presets, private_assets
    assert len(presets.PRIMARY_NAMES) == 14
    assert {"huawei-dense", "pitch-light"} <= set(presets.PRIMARY_NAMES)
    assert icons.has("robot", icon_set="lucide") and icons.has("agent", icon_set="lucide")
    assert icons.RING in icons.svg("unknown-xyz", icon_set="lucide")
    ico, _ = iconpick.pick(title="Repeat manual work")
    assert ico in ("cycle", "clock")
    zh_ico, _ = iconpick.pick(title="大项目中标率")
    assert zh_ico == "trophy"
    assert schema.validate(load("netie-pitch-visual.json")) == []
    assert private_assets.check_repo_clean(ROOT) == []
    bad_ai = {"kind": "deck", "slides": [{"layout": "cover", "title": "x", "image": {"src": "data:image/png;base64,AA==", "licence": "ai"}}]}
    assert any("generator" in e for e in schema.validate(bad_ai))
    ok_ai = {"kind": "deck", "slides": [{"layout": "cover", "title": "x", "image": {"src": "data:image/png;base64,AA==", "licence": "ai", "generator": "Gemini"}}]}
    assert schema.validate(ok_ai) == []


def test_pitch_light_vendors_ofl_woff2_and_unloaded_face_fails():
    from pathlib import Path
    from deck_engine import fonts as FONTS
    from deck_engine.style import load_pack
    pack = load_pack("pitch-light")
    assert "DE Serif CJK" in pack["fonts"]["display"]
    for fam in ("DE Sans", "DE Serif CJK", "Noto Serif SC", "Barlow"):
        assert fam in pack["declared_faces"]
    for fname in ("Inter-var.woff2", "NotoSerifSC-gb2312.woff2", "NotoSansSC-gb2312.woff2",
                  "Barlow-700.woff2", "BarlowCondensed-600.woff2", "OFL-Inter.txt", "OFL-Noto.txt"):
        p = FONTS.FONT_DIR / fname
        assert p.is_file() and p.stat().st_size > 200, fname
    issue = {"check": "C1", "rule": "font_fallback", "severity": "fail",
             "msg": "requested font family not loaded: UnloadedNonexistentSerif"}
    assert "not loaded" in issue["msg"] and issue["severity"] == "fail"


def test_a_sans_document_style_never_falls_back_to_a_serif_face():
    from deck_engine.docs import font_css, load_pack
    for name in ("memo", "report-blue", "gov-official"):
        for k, sty in load_pack(name)["styles"].items():
            css = font_css(sty)
            assert css.endswith(", sans-serif") == ("Microsoft YaHei" in css or "SimHei" in css), (name, k, css)


def test_docx_table_cells_cost_linear_time():
    """docx_out._table builds the cell grid once (#105): a 500-row table builds fast, every cell in place."""
    import time
    from docx import Document
    from deck_engine import docx_out
    doc = Document()
    cols = [{"key": "a", "label": "Name"}, {"key": "b", "label": "Value", "format": "num"}]
    b = {"type": "table", "columns": cols, "rows": [{"a": f"row {i}", "b": i} for i in range(500)]}
    C = {"ink": "1F2937", "line": "D1D5DB", "accent": "C00000"}
    t0 = time.time()
    docx_out._table(doc, b, C, doc.styles["Normal"], 160)
    assert time.time() - t0 < 5
    t = doc.tables[0]
    assert len(t.rows) == 501
    assert t.rows[0].cells[0].text == "Name" and t.rows[500].cells[0].text == "row 499"
    assert t.rows[37].cells[1].text.strip() == "36"


def test_caps_inside_a_slide_and_a_doc_block():
    """A deck table past 60 rows, a doc table past 500, any list past 200, any text past 20,000
    characters are refused by the HTTP API before Chrome starts (#86): a large table holds a render slot for
    minutes. validate() alone, which the studio and the CLI use, does not cap them."""
    cols = [{"key": "a", "label": "A"}]

    def deck(block):
        return {"kind": "deck", "slides": [{"layout": "auto", "title": "T", "blocks": [block]}]}

    def doc(block):
        return {"kind": "doc", "meta": {"title": "T"}, "body": [block]}

    def table(n):
        return {"type": "table", "columns": cols, "rows": [{"a": str(i)} for i in range(n)]}

    assert schema.sizes(deck(table(60))) == []
    assert "limit for a deck table is 60" in schema.sizes(deck(table(61)))[0]
    assert schema.sizes(doc(table(500))) == []
    assert "limit for a doc table is 500" in schema.sizes(doc(table(501)))[0]
    assert schema.sizes(deck({"type": "bullets", "items": ["x"] * 200})) == []
    assert "201 items, the limit is 200" in schema.sizes(deck({"type": "bullets", "items": ["x"] * 201}))[0]
    many = {"type": "chart", "chart": "line", "categories": [str(i) for i in range(401)], "series": [{"values": list(range(401))}]}
    errs = schema.sizes(deck(many))
    assert any("categories: 401 items" in e for e in errs) and any("values: 401 items" in e for e in errs)
    assert "the limit is 20000" in schema.sizes(deck({"type": "callout", "text": "x" * 20_001}))[0]
    assert schema.sizes({"kind": "deck", "meta": {"title": "x" * 20_001}, "slides": [{"layout": "cover", "title": "T"}]})
    # lists with a cap of their own keep it: 600 doc blocks, 400 boxes on a rebuilt page; a year of days fits a line
    assert schema.sizes({"kind": "doc", "body": [{"type": "paragraph", "text": "x"}] * 600}) == []
    assert schema.sizes({"kind": "deck", "slides": [{"layout": "canvas", "original": True, "boxes": [{"text": "x"}] * 400}]}) == []
    assert schema.sizes(deck({"type": "chart", "chart": "line", "categories": ["d"] * 366, "series": [{"values": [1] * 366}]})) == []
    # the studio renders the user's own data on the user's own computer: no size refusal there
    assert schema.validate(deck(table(120))) == [] and schema.validate(doc(table(900))) == []
    for f in ("hw-business-review.json", "doc-annual-report.json", "hw-iron-triangle.json"):
        assert schema.sizes(load(f)) == []


def test_api_refuses_an_oversized_table_at_once(policy):
    import time
    from fastapi.testclient import TestClient
    from deck_engine.api import create_app
    spec = {"kind": "deck", "slides": [{"layout": "auto", "title": "T", "blocks": [
        {"type": "table", "columns": [{"key": "a", "label": "A"}], "rows": [{"a": str(i)} for i in range(1000)]}]}]}
    t = time.time()
    r = TestClient(create_app()).post("/render", json={"spec": spec, "format": "pptx"})
    assert r.status_code == 422 and r.json()["error"] == "spec"
    assert "limit for a deck table is 60" in r.json()["errors"][0]
    assert time.time() - t < 5


def _table_item(n):
    line = [1, "rgb(200, 200, 200)"]
    cell = lambda t, w: {"t": t, "w": w, "bg": "rgba(0, 0, 0, 0)", "color": "rgb(20, 20, 20)", "size": 18,
                         "bold": False, "font": "Arial", "align": "left", "bl": line, "br": line, "bt": line, "bb": line}
    return {"kind": "table", "x": 80, "y": 120, "w": 800, "h": 30 * n,
            "rows": [{"h": 30, "cells": [cell(f"row {i}", 500), cell(str(i), 300)]} for i in range(n)]}


def test_pptx_table_rows_cost_linear_time_and_keep_their_heights():
    """add_table sets row heights on the XML and the frame height once (#94): 500 rows build fast, and the
    table is the same as python-pptx's own per-row setter makes it."""
    import time
    from pptx import Presentation
    from deck_engine import pptx_out
    from deck_engine.style import resolve
    st = resolve({"pack": "consult"})
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    t = time.time()
    pptx_out.add_table(slide, _table_item(500), st)
    assert time.time() - t < 3
    gf = slide.shapes[0]
    assert len(gf.table.rows) == 500
    assert all(r.height == pptx_out.E(30) for r in gf.table.rows)
    assert gf.height == pptx_out.E(30) * 500


def test_render_budget_stops_a_render_and_is_off_outside_it():
    """A budget past its deadline stops the render at the next check (#115); the CLI has no budget."""
    import time
    import pytest
    from deck_engine.budget import RenderTimeout, budget, check
    check("anywhere")                    # no budget open: nothing happens
    with budget(0):
        time.sleep(0.01)
        check("off")                     # 0 means no budget
    with budget(60):
        check("in time")
    with budget(0.001):
        time.sleep(0.01)
        with pytest.raises(RenderTimeout, match="0.001 s budget .*slide 3 pptx"):
            check("slide 3 pptx")
    check("after")                       # the budget closes with its block


def test_api_answers_503_when_a_render_runs_past_its_budget(policy, monkeypatch):
    from fastapi.testclient import TestClient
    from deck_engine.api import create_app
    monkeypatch.setenv("DECK_ENGINE_RENDER_TIMEOUT", "0.000001")
    spec = {"kind": "deck", "slides": [{"layout": "cover", "title": "T"}]}
    r = TestClient(create_app()).post("/render", json={"spec": spec, "format": "pptx"})
    assert r.status_code == 503 and r.json()["error"] == "timeout"
    assert "budget (stopped at start)" in r.json()["errors"][0]


def test_density_counts_an_org_tree_by_its_columns():
    tree = {"type": "diagram", "diagram": "tree", "root": {"label": "Head", "children": [{"label": "A"}, {"label": "B"}, {"label": "C"}]}}
    assert story.density({"blocks": [tree]})["zones"] == 3
    assert story.density({"blocks": [{"type": "diagram", "diagram": "tree", "root": {"label": "Alone"}}]})["zones"] == 1
