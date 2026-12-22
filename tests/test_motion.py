"""Slide transitions and element animations: the spec vocabulary, schema checks, and the native
PowerPoint XML (p:transition, p:timing) they become. Example data is fictional."""
import io
import re

from lxml import etree
from pptx import Presentation

from deck_engine import engine, motion, schema

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def _spec():
    return {"meta": {"title": "Motion test (fictional)"}, "style": {"pack": "consult", "transition": "fade"},
            "slides": [
                {"layout": "cover", "title": "Motion test", "subtitle": "Fictional example"},
                {"layout": "canvas", "title": "Free page", "transition": {"kind": "push", "dir": "up", "ms": 900},
                 "boxes": [{"x": 0.08, "y": 0.08, "w": 0.6, "h": 0.12, "text": "A free title", "size": 56, "bold": True, "role": "title"},
                           {"x": 0.08, "y": 0.3, "w": 0.4, "h": 0.4, "shape": "ellipse", "fill": "#2453C9", "opacity": 0.5},
                           {"x": 0.55, "y": 0.3, "w": 0.35, "h": 0.3, "text": "Line one\nLine two", "bullets": True, "italic": True,
                            "underline": True, "font": "serif", "line": 1.5, "fill": "#F2F2F2", "line_color": "#333333", "line_w": 2,
                            "radius": 16, "size": 28}],
                 "animations": [{"target": "boxes[0]", "type": "entrance", "effect": "fly", "trigger": "with", "dir": "left", "duration": 600},
                                {"target": "boxes[1]", "type": "entrance", "effect": "zoom", "trigger": "after", "delay": 200},
                                {"target": "boxes[2]", "type": "entrance", "effect": "wipe", "trigger": "click", "dir": "bottom"},
                                {"target": "boxes[1]", "type": "emphasis", "effect": "pulse", "trigger": "click"},
                                {"target": "boxes[2]", "type": "exit", "effect": "fade", "trigger": "click", "duration": 400}]},
                {"layout": "auto", "title": "A content page with a title", "transition": "wipe",
                 "blocks": [{"type": "bullets", "items": ["First point of the page", "Second point of the page"]}],
                 "animations": [{"target": "title", "effect": "fade", "trigger": "click"},
                                {"target": "blocks[0]", "effect": "appear", "trigger": "after"}]},
            ]}


def test_schema_accepts_the_vocabulary_and_names_bad_values():
    assert schema.validate(_spec()) == []
    bad = _spec()
    bad["style"]["transition"] = "spiral"
    bad["slides"][1]["animations"][0].update(effect="bounce")
    bad["slides"][1]["animations"][1].update(target="boxes[9]")
    bad["slides"][1]["animations"][2].update(trigger="hover", duration=-5)
    bad["slides"][1]["boxes"][1]["shape"] = "star"
    bad["slides"][2]["animations"][0]["target"] = "body"
    errs = "\n".join(schema.validate(bad))
    for want in ("style.transition: 'spiral'", "animations[0].effect", "boxes[9] is not on this slide", "animations[2].trigger",
                 "animations[2].duration", "boxes[1].shape", "slides[2].animations[0].target"):
        assert want in errs, (want, errs)


def test_transition_xml_kinds_dirs_and_durations():
    assert motion.transition_xml("none") is None and motion.transition_xml(None) is None
    assert '<p:fade/>' in motion.transition_xml("fade")
    x = motion.transition_xml({"kind": "push", "dir": "up", "ms": 900})
    assert 'p:push dir="u"' in x and 'p14:dur="900"' in x and "mc:Fallback" in x
    assert 'p:wipe dir="r"' in motion.transition_xml({"kind": "wipe", "dir": "right"})
    assert "p159:morph" in motion.transition_xml("morph")
    for kind in ("fade", "push", "wipe", "morph"):   # every form parses
        etree.fromstring(motion.transition_xml({"kind": kind, "ms": 700}))


def test_timing_groups_clicks_with_and_after():
    anims = [{"target": "a", "effect": "fade", "trigger": "with", "duration": 500},
             {"target": "b", "effect": "fly", "trigger": "after", "delay": 100, "duration": 300},
             {"target": "a", "type": "exit", "effect": "fade", "trigger": "click"},
             {"target": "missing", "effect": "fade"}]
    xml, notes = motion.timing_xml(anims, {"a": [5], "b": [7, 8]})
    root = etree.fromstring(xml)
    seq = root.find(f".//{P}seq/{P}cTn")
    assert seq.get("nodeType") == "mainSeq"
    groups = seq.find(f"{P}childTnLst").findall(f"{P}par")
    assert len(groups) == 2   # the auto group (with, after) and one click
    first_conds = groups[0].find(f"{P}cTn/{P}stCondLst").findall(f"{P}cond")
    assert first_conds[0].get("delay") == "indefinite" and first_conds[1].get("evt") == "onBegin"
    subs = groups[0].find(f"{P}cTn/{P}childTnLst").findall(f"{P}par")
    assert [s.find(f"{P}cTn/{P}stCondLst/{P}cond").get("delay") for s in subs] == ["0", "500"]   # 'after' waits for the fade
    effects = [c for c in root.iter(f"{P}cTn") if c.get("presetClass")]
    assert [e.get("nodeType") for e in effects] == ["withEffect", "afterEffect", "withEffect", "clickEffect"]
    assert {e.get("presetClass") for e in effects} == {"entr", "exit"}
    ids = [int(c.get("id")) for c in root.iter(f"{P}cTn")]
    assert len(ids) == len(set(ids)), "cTn ids must be unique"
    assert notes == ["animation on missing: nothing on the slide to animate"]
    assert motion.timing_xml([], {}) == (None, [])


def test_pptx_carries_transitions_and_animations_on_real_shapes(tmp_path):
    res = engine.render(_spec(), formats=("pptx",), out_dir=tmp_path)
    blob = (tmp_path / "deck.pptx").read_bytes()
    prs = Presentation(io.BytesIO(blob))
    slides = list(prs.slides)
    assert len(slides) == 3
    # transitions: none on the first slide, push with its duration, wipe
    x0, x1, x2 = (etree.tostring(s._element).decode() for s in slides)
    assert "p:transition" not in x0
    assert 'push dir="u"' in x1 and 'p14:dur="900"' in x1
    assert "p:wipe" in x2
    # animations point at shapes that exist on their slide
    for s, want in ((slides[1], 5), (slides[2], 2)):
        el = s._element
        timing = el.find(f"{P}timing")
        assert timing is not None
        spids = {int(t.get("spid")) for t in timing.iter(f"{P}spTgt")}
        have = {sh.shape_id for sh in s.shapes}
        assert spids and spids <= have, (spids, have)
        effects = [c for c in timing.iter(f"{P}cTn") if c.get("presetClass")]
        assert len({(e.get("presetID"), e.get("presetClass")) for e in effects}) >= min(want, 2)
        kids = [c.tag.split("}")[1] for c in el]
        assert kids.index("timing") > kids.index("cSld")   # schema order: cSld, clrMapOvr, transition, timing
    # canvas box faces became native shapes: the ellipse and the filled, outlined text box
    names = [sh.auto_shape_type for sh in slides[1].shapes if sh.shape_type == 1]
    from pptx.enum.shapes import MSO_SHAPE
    assert MSO_SHAPE.OVAL in names and MSO_SHAPE.ROUNDED_RECTANGLE in names
    runs = [r for sh in slides[1].shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs]
    assert any(r.font.italic and r.font.underline for r in runs if "Line one" in r.text)
    bul = next(sh for sh in slides[1].shapes if sh.has_text_frame and sh.text_frame.text.startswith("Line one"))
    assert all(p._p.find("{http://schemas.openxmlformats.org/drawingml/2006/main}pPr/"
                         "{http://schemas.openxmlformats.org/drawingml/2006/main}buChar") is not None
               for p in bul.text_frame.paragraphs)   # bullets: true is a native bullet per line
    assert res["report"]["slides"]


def test_canvas_html_draws_the_new_box_fields():
    from deck_engine import html
    doc, _ = html.build(_spec())
    assert "border-radius:50%" in doc and 'data-oval="1"' in doc
    assert "rgba(36,83,201,0.50)" in doc   # opacity rides on the fill
    assert "font-style:italic" in doc and 'data-u="1"' in doc and "line-height:1.5" in doc
    assert 'data-bu="\u2022"' in doc and "Line one" in doc and re.search(r"border:2px solid #333333", doc)  # bullets: native paragraphs
