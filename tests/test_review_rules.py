"""Rules measured on real review decks: template guidance never ships, no stand-alone
'not applicable' slides (example data only)."""
from deck_engine import critic, story


def _deck(blocks):
    return {"kind": "deck", "meta": {"title": "Example (example data, not real)"},
            "slides": [{"title": "Cutover plan: two rehearsals done, go-live on 14 March", "blocks": blocks}]}


def test_template_guidance_counts_as_a_placeholder():
    for t in ("单击此处添加文本", "Click to add text", "请在此填写项目名称", "此处输入说明", "待补充"):
        assert critic.PLACEHOLDER.search(t), t
    assert not critic.PLACEHOLDER.search("此处理流程已上线")


def test_a_slide_that_only_says_not_applicable_is_flagged():
    r = story.check(_deck([{"type": "text", "text": "本章节不适用"}]))
    assert any(x["rule"] == "not_applicable" for x in r["slides"][0])
    table = {"type": "table", "columns": ["Item", "Status"],
             "rows": [["Cutover", "N/A"], ["Migration plan and two rollback rehearsals", "Done"]]}
    r = story.check(_deck([table]))
    assert not any(x["rule"] == "not_applicable" for x in r["slides"][0])


def _claims(title, blocks):
    spec = {"kind": "deck", "meta": {"title": "Example (example data, not real)"},
            "slides": [{"title": title, "blocks": blocks}]}
    return [x for x in story.check(spec)["slides"][0] if x["rule"] == "evidence"]


def test_a_number_right_after_chinese_text_is_still_checked():
    assert _claims("总负载率只有65.3%", [{"type": "text", "text": "负载见下表"}])
    assert not _claims("总负载率只有65.3%", [{"type": "text", "text": "负载率65.3%"}])
    assert not _claims("Q3 margin held", [{"type": "text", "text": "Margin held"}])


def test_figures_in_item_titles_count_as_shown():
    funnel = {"type": "diagram", "diagram": "funnel",
              "levels": [{"label": "Leads", "title": "412 leads"}, {"label": "Won", "title": "74 won"}]}
    assert not _claims("74 of 412 leads closed", [funnel])
