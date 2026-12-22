"""The studio editor's one change mechanism: JSON patch on a version's spec. Hand edits, the Code panel
and the AI chat all go through /check and /patch; the chat only proposes ops. Fictional template data."""
import json
import time

import pytest

from deck_engine import sources
from deck_engine.studio import editor, model


def test_patch_apply_ops_and_errors():
    spec = {"slides": [{"title": "A", "boxes": [{"x": 0.1}]}, {"title": "B"}], "style": {}}
    out = editor.apply(spec, [{"op": "replace", "path": "/slides/0/title", "value": "A2"},
                              {"op": "add", "path": "/slides/0/boxes/-", "value": {"x": 0.5}},
                              {"op": "move", "from": "/slides/1", "path": "/slides/0"},
                              {"op": "copy", "from": "/slides/1/title", "path": "/slides/0/subtitle"},
                              {"op": "remove", "path": "/slides/1/boxes/0"},
                              {"op": "add", "path": "/style/transition", "value": "fade"},
                              {"op": "test", "path": "/slides/0/title", "value": "B"}])
    assert [s["title"] for s in out["slides"]] == ["B", "A2"] and out["slides"][0]["subtitle"] == "A2"
    assert out["slides"][1]["boxes"] == [{"x": 0.5}] and out["style"]["transition"] == "fade"
    assert spec["slides"][0]["title"] == "A", "the input spec is never changed"
    for bad, want in (([{"op": "replace", "path": "/slides/5/title", "value": 1}], "no item 5"),
                      ([{"op": "remove", "path": "/nope"}], "nothing to remove"),
                      ([{"op": "jump", "path": "/slides"}], "add, remove"),
                      ([{"op": "test", "path": "/slides/0/title", "value": "Z"}], "test failed"),
                      ([{"op": "add", "path": "slides/0"}], "starts with /"),
                      ([], "a list")):
        with pytest.raises(editor.PatchError) as e:
            editor.apply(spec, bad)
        assert want in str(e.value), (want, str(e.value))
    tagged = editor.apply(editor.tag_slides(spec), [{"op": "move", "from": "/slides/1", "path": "/slides/0"},
                                                    {"op": "add", "path": "/slides/-", "value": {"title": "new"}}])
    assert editor.untag(tagged) == [1, 0, None] and "_k" not in tagged["slides"][0]
    assert editor.touched_slides([{"path": "/slides/3/title"}, {"path": "/slides/0", "from": "/slides/2"}]) == [0, 2, 3]


def test_chat_reply_parsing_and_picture_placeholders():
    ops, say = editor.parse_reply('```json\n{"say": "Shorter title.", "ops": [{"op": "replace", "path": "/slides/0/title", "value": "X"}]}\n```')
    assert ops[0]["value"] == "X" and say == "Shorter title."
    assert editor.parse_reply('[{"op": "remove", "path": "/slides/1"}]')[0][0]["op"] == "remove"
    with pytest.raises(editor.PatchError):
        editor.parse_reply("I cannot do that.")
    spec = {"slides": [{"image": {"src": "data:image/png;base64,AAAA", "licence": "own"}, "title": "t"}]}
    prompt = editor.user_prompt(spec, "make it pop", 0)
    assert "AAAA" not in prompt and "data:(picture kept)" in prompt and "/slides/0" in prompt
    back = editor.restore_pictures([{"op": "replace", "path": "/slides/0", "value": {"image": {"src": "data:(picture kept)", "licence": "own"}, "title": "u"}}], spec)
    assert back[0]["value"]["image"]["src"] == "data:image/png;base64,AAAA"
    assert "animations" in editor.system_prompt() and "canvas" in editor.system_prompt()


def _wait(c, job):
    for _ in range(300):
        j = c.get(f"/api/jobs/{job}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.4)
    raise AssertionError("job did not finish")


def test_http_spec_check_patch_and_chat(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    saved = dict(sources.POLICY)
    try:
        c = TestClient(studio.create_app())
        r = c.post("/api/templates/hr-attrition", json={"generate": True}).json()
        did = _wait(c, r["job"])["result"]["deck"]
        # the working copy: spec plus where things sit
        w = c.get(f"/api/decks/{did}/spec").json()
        n = len(w["spec"]["slides"])
        assert w["id"] == did and len(w["geometry"]) == n
        content = next(g for g in w["geometry"] if g["blocks"])
        assert content["head"] and len(content["head"]) == 4 and all(len(b["box"]) == 4 for b in content["blocks"])
        k = content["i"]
        # check: good ops pass, bad ones come back with the schema's words, nothing is written
        good = [{"op": "add", "path": f"/slides/{k}/transition", "value": {"kind": "push", "dir": "left", "ms": 800}},
                {"op": "add", "path": f"/slides/{k}/animations", "value": [{"target": "title", "effect": "fade", "trigger": "click"},
                                                                         {"target": "blocks[0]", "effect": "fly", "trigger": "after", "dir": "left"}]}]
        assert c.post(f"/api/decks/{did}/check", json={"ops": good}).json() == {"ok": True, "errors": []}
        bad = c.post(f"/api/decks/{did}/check", json={"ops": [{"op": "add", "path": f"/slides/{k}/transition", "value": "spiral"}]}).json()
        assert not bad["ok"] and "transition" in bad["errors"][0]
        nope = c.post(f"/api/decks/{did}/check", json={"ops": [{"op": "replace", "path": "/slides/99/title", "value": "x"}]}).json()
        assert not nope["ok"] and "no item 99" in nope["errors"][0]
        assert c.post(f"/api/decks/{did}/patch", json={"ops": [{"op": "add", "path": f"/slides/{k}/transition", "value": "spiral"}]}).status_code == 422
        assert c.post(f"/api/decks/{did}/patch", json={"ops": []}).status_code == 422
        # patch: a new version with the change, checked and rendered; motion lands in the PPTX
        pr = c.post(f"/api/decks/{did}/patch", json={"ops": good, "label": "Motion on slide"}).json()
        assert pr["slides"] == [k]
        j = _wait(c, pr["job"])
        assert j["status"] == "done", j
        new = j["result"]["deck"]
        d = c.get(f"/api/decks/{new}").json()
        assert d["parent"] == did and d["label"] == "Motion on slide" and d["kind"] == "patch" and d["fails"] == 0
        assert c.get(f"/api/decks/{new}/spec").json()["spec"]["slides"][k]["transition"]["kind"] == "push"
        import io

        from pptx import Presentation
        prs = Presentation(io.BytesIO(c.get(f"/api/decks/{new}/file/deck.pptx").content))
        xml = prs.slides[k]._element.xml
        assert "p:timing" in xml and 'p:push dir="l"' in xml
        # a slide that moves keeps its composition seed
        mv = _wait(c, c.post(f"/api/decks/{new}/patch", json={"ops": [{"op": "move", "from": f"/slides/{n - 1}", "path": "/slides/1"}]}).json()["job"])
        assert mv["status"] == "done"
        moved = c.get(f"/api/decks/{mv['result']['deck']}/spec").json()["spec"]["slides"]
        assert moved[1] == c.get(f"/api/decks/{new}/spec").json()["spec"]["slides"][n - 1]
        # an untraced figure typed by hand ships as a draft: governance decides
        fig = _wait(c, c.post(f"/api/decks/{new}/patch", json={"ops": [{"op": "replace", "path": f"/slides/{k}/title", "value": "Attrition hit 9,431 people"}]}).json()["job"])
        assert c.get(f"/api/decks/{fig['result']['deck']}").json()["fails"] >= 1
        # chat: no key -> 409; with a stand-in model -> ops the editor applies itself, one repair round
        assert c.post(f"/api/decks/{new}/chat", json={"instruction": "shorter title", "slide": k}).status_code == 409
        replies = iter([json.dumps({"say": "x", "ops": [{"op": "add", "path": f"/slides/{k}/transition", "value": "spiral"}]}),
                        json.dumps({"say": "Wipe in.", "ops": [{"op": "replace", "path": f"/slides/{k}/transition", "value": "wipe"}]})])
        seen = []

        def ask(system, user, **kw):
            seen.append(user)
            return next(replies), {"model": "stand-in"}
        monkeypatch.setattr(model, "available", lambda: True)
        monkeypatch.setattr(model, "ask", ask)
        out = c.post(f"/api/decks/{new}/chat", json={"instruction": "use a wipe", "slide": k}).json()
        assert out["say"] == "Wipe in." and out["ops"][0]["value"] == "wipe" and out["errors"] == []
        assert len(seen) == 2 and "failed the check" in seen[1]
        assert c.get(f"/api/decks/{new}/spec").json()["spec"]["slides"][k]["transition"]["kind"] == "push", "chat applies nothing itself"
        monkeypatch.setattr(model, "ask", lambda *a, **k: ("no json here", {}))
        fail = c.post(f"/api/decks/{new}/chat", json={"instruction": "??", "slide": k}).json()
        assert fail["ops"] == [] and fail["errors"]
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)


def test_free_layout_geometry_is_not_a_figure_but_its_words_are():
    """A free-layout box's place and size and the motion timings are layout; the figure guard still reads
    the words and the chart points, and the content check counts a free slide's blocks and words."""
    from deck_engine.studio import content, trace
    spec = {"slides": [{"layout": "canvas", "transition": {"kind": "push", "ms": 900},
                        "boxes": [{"x": 0.0333, "y": 0.088, "w": 0.5, "h": 0.1306, "size": 44.5, "line_w": 3, "text": "Rose to 9,431"},
                                  {"x": 0.1, "y": 0.3, "w": 0.4, "h": 0.4, "block": {"type": "chart", "chart": "scatter", "points": [{"x": 0.3417, "y": 7.5}]}}],
                        "animations": [{"target": "boxes[0]", "duration": 650, "delay": 1234}]}]}
    found = sorted((u["figure"], u["path"]) for u in trace.check(spec, {}, ""))
    assert found == [("0.3417", "boxes[1].block.points[0].x"), ("7.5", "boxes[1].block.points[0].y"), ("9,431", "boxes[0].text")]
    figs, facts = content.slide_info({"layout": "canvas", "boxes": [
        {"text": "A title", "role": "title"}, {"block": {"type": "kpis", "items": [{"value": "1,212", "label": "Headcount"}]}},
        {"text": "Headcount grew by 48 people to 1,212 at the end of November.", "role": "body"}]})
    assert figs >= 2 and facts >= 1
