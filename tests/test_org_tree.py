"""Org or role tree (diagram tree, T8, epic #76): schema, geometry, native boxes. No browser here; the Chrome
render and PPTX readback are in tests/test_render.py. Fictional data."""
import re

from deck_engine import blocks, diagrams, schema, skills
from deck_engine.style import resolve

ST = resolve({"pack": "consult"})
TREE = {"diagram": "tree", "root": {"label": "Claims director", "sub": "Fictional name", "children": [
    {"label": "Intake", "sub": "12 staff", "children": [{"label": "Web desk"}, {"label": "Phone desk"}]},
    {"label": "Assessment", "sub": "18 staff", "children": [{"label": "Motor"}, {"label": "Property"}, {"label": "Health"}]},
    {"label": "Analytics", "sub": "new", "accent": True}]}}


def deck_with(block):
    return {"kind": "deck", "meta": {"title": "t"}, "style": {"pack": "consult"},
            "slides": [{"layout": "auto", "title": "t", "blocks": [dict({"type": "diagram"}, **block)]}]}


def boxes(doc):
    return [tuple(float(v) for v in m) for m in re.findall(
        r'class="dg-tree-n" style="position:absolute;left:([\d.]+)px;top:([\d.]+)px;width:([\d.]+)px;height:([\d.]+)px', doc)]


def test_schema_and_skills():
    assert schema.validate(deck_with(TREE)) == []
    deep = {"diagram": "tree", "root": {"label": "A", "children": [{"label": "B", "children": [{"label": "C", "children": [{"label": "D"}]}]}]}}
    wide = {"diagram": "tree", "root": {"label": "A", "children": [{"label": str(i)} for i in range(9)]}}
    for bad, word in (({"diagram": "tree"}, "root"), (deep, "two levels"), (wide, "at most 8"),
                      ({"diagram": "tree", "root": {"label": "A", "children": [{"sub": "x"}]}}, "label")):
        assert any(word in e for e in schema.validate(deck_with(bad))), word
    assert "tree" in diagrams.KINDS and "tree (org or role chart)" in skills.DECK_FIELDS["diagram"]
    assert "`tree`" in skills.DIRECTOR.read_text(encoding="utf-8")


def test_one_box_per_node_rows_line_up_and_reports_stack_under_their_head():
    doc = diagrams.render(TREE, 1600, 700, ST)
    bx = boxes(doc)
    assert len(bx) == 1 + 3 + 5
    # document order: the root, then each head followed by its own reports
    root, l1, l2 = bx[0], [bx[1], bx[4], bx[8]], bx[2:4] + bx[5:8]
    assert len({b[1] for b in l1}) == 1 and l1[0][1] > root[1] + root[3]          # first level is one row under the root
    assert abs(root[0] + root[2] / 2 - 800) < 1                                      # the root is centred
    intake, assess = l1[0], l1[1]
    for b in l2[:2]:
        assert intake[0] < b[0] < intake[0] + intake[2] and b[1] > intake[1] + intake[3]
    for b in l2[2:]:
        assert assess[0] < b[0] < assess[0] + assess[2]
    assert max(b[1] + b[3] for b in bx) <= 700 + 0.5


def test_the_marked_node_takes_the_accent_and_the_root_does_not():
    doc = diagrams.render(TREE, 1600, 700, ST)
    acc = ST.c["accent"]
    heads = re.findall(r'class="dg-tree-n" style="[^"]*background:(#[0-9A-Fa-f]{6})', doc)
    assert heads[8] == acc and heads[0] != acc and acc not in heads[1:8]
    plain = {"diagram": "tree", "root": {"label": "A", "children": [{"label": "B"}]}}
    heads = re.findall(r'class="dg-tree-n" style="[^"]*background:(#[0-9A-Fa-f]{6})', diagrams.render(plain, 800, 400, ST))
    assert heads[0] == acc                                                           # nothing marked: the root leads


def test_no_svg_so_no_picture_and_lines_are_boxes():
    doc = diagrams.render(TREE, 1600, 700, ST)
    assert "<svg" not in doc and doc.count('data-x="box"') > 9


def test_min_height_covers_what_it_draws():
    b = dict({"type": "diagram"}, **TREE)
    assert blocks.min_height(b, 1600, ST) >= diagrams.tree_need(TREE, ST)


def test_eight_narrow_columns_keep_every_word_and_line_inside_its_box():
    from deck_engine.util import est_lines
    names = ["Customer onboarding and intake", "Infrastructure", "Payments", "Fraud", "Analytics", "Legal", "Training and quality assurance", "Facilities"]
    kids = [{"label": n} for n in names]
    kids[1]["children"] = [{"label": "Telecommunications", "sub": "9 staff"}, {"label": "Health"}, {"label": "Procurement and supplier management", "sub": "4 staff"}]
    spec = {"diagram": "tree", "root": {"label": "Operations", "children": kids}}
    doc = diagrams.render(spec, 1700, 760, ST)
    bx = boxes(doc)
    texts = re.findall(r'font-size:calc\((\d+)px\*var\(--fit,1\)\);line-height:1.25;font-weight:700;[^>]*>([^<]*)<', doc)
    assert len(bx) == len(texts) == 12 and max(b[1] + b[3] for b in bx) <= 760.5
    for (x, y, bw, bh), (px, t) in zip(bx, texts):
        px = int(px)
        assert px >= 14 and max(diagrams._word_w(w, px) for w in t.split()) <= bw - 14, t
        assert est_lines(t, px, bw - 22, True) * px * 1.25 <= bh, t
    tele, health, proc = bx[3], bx[4], bx[5]
    assert health[3] < proc[3] and tele[1] + tele[3] < health[1]          # each box as tall as its own text


def test_type_grows_with_spare_height():
    size = lambda h: int(re.search(r"font-size:calc\((\d+)px", diagrams.render(TREE, 1600, h, ST)).group(1))
    assert size(900) > size(diagrams.tree_need(TREE, ST, 1600))
