"""Chinese display headings break between words (studio scale run, round 1). All text is fictional.

Chrome breaks Chinese between any two characters, so big cover and agenda titles split words
(分析报 / 告, 调 / 出). The loader marks word boundaries (Intl.Segmenter, browser.WORDS_JS), the CSS
breaks only there, and the PPTX gets the same lines as explicit breaks instead of PowerPoint's own.
"""
import io
import json

from pptx import Presentation

from deck_engine import engine

WORDS = ["城市", "共享", "单车", "运营", "分析", "报告", "区域", "效率", "调车", "方案", "滨江", "新区", "调出",
         "负责人", "完成", "日期", "确认", "2000辆车", "新平台", "月故障"]   # digits stay with their characters
SPEC = {
    "kind": "deck", "meta": {"title": "共享单车运营（示例数据）", "lang": "zh", "source": "示例数据，非真实"},
    "style": {"pack": "hw-report", "seed": 2},
    "slides": [
        {"layout": "cover", "title": "城市共享单车运营分析报告", "subtitle": "示例数据，虚构城市"},
        {"layout": "agenda", "title": "本报告分四部分：走势、区域效率、调车方案、附录",
         "items": [{"title": "骑行走势"}, {"title": "区域效率"}, {"title": "调车方案"}, {"title": "附录"}]},
        {"layout": "closing", "title": "请批准从滨江新区调出2000辆车，并确认负责人和完成日期"},
        # a lone character opening a clause (月 after the comma) and a prefix (新) stay with the word after them
        {"layout": "section", "title": "园区切到新平台后，月故障工单从214降到81"},
    ]}


def _headings(pptx: bytes) -> list[str]:
    prs = Presentation(io.BytesIO(pptx))
    out = []
    for i, s in enumerate(prs.slides):
        title = SPEC["slides"][i]["title"]
        for sh in s.shapes:
            if sh.has_text_frame and sh.text_frame.text.replace("\v", "").replace("\n", "") == title:
                out.append(sh.text_frame.text)
    return out


def test_chinese_display_headings_break_between_words():
    res = engine.render(json.loads(json.dumps(SPEC)), formats=("html", "pptx"))
    heads = _headings(res["files"]["deck.pptx"])
    assert len(heads) == 4, heads
    assert sum(h.count("\v") for h in heads) >= 3, heads          # the big titles do wrap
    for h in heads:
        for w in WORDS:
            if w in h.replace("\v", ""):
                assert w in h, f"'{w}' split across lines: {h!r}"
        assert not any(line.startswith(("，", "、", "：")) for line in h.split("\v")), h


def test_english_headings_are_untouched():
    spec = {"kind": "deck", "meta": {"title": "Example", "lang": "en"}, "style": {"pack": "consult"},
            "slides": [{"layout": "cover", "title": "A cover title long enough to wrap onto a second line at this size"}]}
    res = engine.render(spec, formats=("pptx",))
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    texts = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame and "cover title" in sh.text_frame.text]
    assert texts and "\v" not in texts[0]                          # PowerPoint wraps Latin text itself
