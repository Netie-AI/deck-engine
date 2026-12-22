"""A doc heading that types its own number prints it twice (一、一、总体目标), because the pack
numbers headings. Governance fails it and the repair line tells the caller's model what to do.
The render tests lay the doc out in Chrome. Data is fictional (the shipped examples)."""
import copy

import pytest

from conftest import load
from deck_engine import docs, engine, skills


@pytest.mark.parametrize("text,typed", [
    ("一、总体目标", "一、"), ("（一）统一平台入口", "（一）"), ("第三章 环境质量", "第三章"),
    ("1. The answer", "1."), ("2.1 What has to be true", "2.1"), ("1、背景", "1、"),
    ("Chapter 4: Costs", "Chapter 4:"), ("**二、**重点任务", "二、"), ("(1) Scope", "(1)"),
    ("The answer", None), ("2026年工作计划", None), ("十大任务", None), ("一体化平台", None),
    ("3 things we learned", None), ("1.5x faster", None), ("95%以上", None), ("Q3 review", None),
    ("第1季度回顾", None), ("3.5 million users in one year", None), ("2.1 亿元投资", None), ("3.2倍增长", None),
    ("1.2 GW of new load", None), ("Part 2 of the rollout", None), ("Section 232 tariffs", None), ("2.1 总体架构", "2.1"),
])
def test_typed_number(text, typed):
    assert docs.typed_number(text) == typed


def _gov(texts, number=True):
    spec = copy.deepcopy(load("doc-gov-notice.json"))
    heads = [b for b in spec["body"] if b.get("type") == "heading"]
    for b, t in zip(heads, texts):
        b["text"] = t
        if not number:
            b["number"] = False
    return spec


def test_typed_number_fails_and_names_what_prints():
    spec = _gov(["一、总体目标"])
    rep = docs.render(spec, formats=("pdf",))["report"]
    dn = [i for i in rep["issues"] if i["rule"] == "double_number"]
    assert len(dn) == 1 and dn[0]["severity"] == "fail" and not rep["ok"]
    assert "'一、'" in dn[0]["msg"] and "prints '一、 一、总体目标'" in dn[0]["msg"]
    with pytest.raises(engine.QualityError):
        docs.render(spec, formats=("pdf",), strict=True)
    lines = skills.repair_notes(rep)
    assert any(x.startswith("fail (double_number)") and "number\": false" in x for x in lines)


def test_unnumbered_heading_may_carry_its_own_number():
    rep = docs.render(_gov(["一、总体目标"], number=False), formats=("pdf",))["report"]
    assert not [i for i in rep["issues"] if i["rule"] == "double_number"]


def test_memo_level_three_has_no_pack_number():
    """memo numbers levels 1 and 2 only, so a typed number on a level-3 heading is the only one."""
    spec = copy.deepcopy(load("doc-memo.json"))
    spec["body"].insert(1, {"type": "heading", "level": 2, "text": "Context"})
    spec["body"].insert(2, {"type": "heading", "level": 3, "text": "1. Scope"})
    rep = docs.render(spec, formats=("pdf",))["report"]
    assert not [i for i in rep["issues"] if i["rule"] == "double_number"]


@pytest.mark.parametrize("name", ["doc-annual-report.json", "doc-gov-notice.json", "doc-memo.json"])
def test_examples_have_no_typed_numbers(name):
    spec = load(name)
    assert not [b["text"] for b in spec["body"] if b.get("type") == "heading" and docs.typed_number(b["text"])]


def test_compose_takes_a_typed_number_off_a_section_title():
    from deck_engine import compose
    ev = {"kind": "doc", "title": "Fictional notes", "lang": "en", "sections": [
        {"title": "1. Sales", "body": "Sales rose."}, {"title": "3.5 million visits", "body": "Visits rose."}]}
    spec, _ = compose.compose(ev)
    assert [b["text"] for b in spec["body"] if b["type"] == "heading"][:2] == ["Sales", "3.5 million visits"]
