"""Every example of the front page and the playbook lands in its own lane: by the rules alone, and with a model that has nothing to add."""
import json
import re

import pytest
from app_studio import ready
from test_spend import CANNED, plaza  # noqa: F401

from deck_engine.studio.work import brief, desk
from deck_engine.studio.work import router as R

LANE = {"slides": "deck", "docs": "doc", "sheets": "sheet", "apps": "app"}
OWN = {"h-poster": "poster", "m-film": "film"}


def papers(folder):
    return [{"id": f.name, "name": f.name, "head": f.read_text("utf-8")[:400] if f.suffix in (".md", ".txt", ".csv") else ""} for f in sorted((folder / "files").glob("*"))]


def words():
    """(where, the words, the papers, what must be made, the ready-made app or None)"""
    for f in sorted(R.DEMOS.glob("*/demo.json")):
        x = json.loads(f.read_text("utf-8"))
        yield f.parent.name, x["say"], papers(f.parent), x["make"], "erp" if f.parent.name == "j-erp" else None
    for c in json.loads((R.PLAY / "cases.json").read_text("utf-8"))["cases"]:
        do, make = c["do"], OWN.get(c["id"]) or LANE.get(c["part"])
        if not make or do.get("open"):          # its words are for the page it opens
            continue
        for lang in ("zh", "en"):
            for i, t in enumerate(re.split(r" \(or: ", c[lang].get("say") or "")):
                if t:
                    yield f"{c['id']} {lang} {i}", t.rstrip(")") if i else t, papers(R.DEMOS / do["demo"]) if do.get("demo") else [], make, do.get("ready")


CASES = list(words())


@pytest.mark.parametrize("where,said,files,make,app", CASES, ids=[c[0] for c in CASES])
def test_the_words_of_every_example_lead_to_its_lane(tmp_path, where, said, files, make, app):
    b = brief.rules(said, files, [], tmp_path)
    assert (b["make"], b.get("ready")) == (make, app) and not brief.media(said) and brief.intent(said, "", bool(files)) == "make"


def test_the_first_thing_named_is_the_thing_and_its_parts_do_not_decide(tmp_path):
    lane = lambda t: (lambda b: (b["make"], b.get("ready")))(brief.rules(t, [], [], tmp_path))      # noqa: E731
    for t in ("做一个ERP，管订单、库存、采购和开票", "做一个ERP管采购和开票", "做一个CRM：客户、合同、验收", "an ERP with purchase orders and acceptance"):
        assert lane(t)[0] == "app" and lane(t)[1], t
    for t in ("采购申请", "帮我做采购材料，ERP 要用", "机房的风险清单"):              # the kind of work is the thing here
        assert lane(t) == ("deck", None), t
    assert lane("机房工勘报告") == ("doc", None) and lane("ERP 上线胶片") == ("deck", None)


@pytest.mark.parametrize("app", ready.APPS)
def test_a_ready_app_is_found_by_its_own_name(tmp_path, app):
    en, zh = ready.APPS[app][:2]
    for t in (f"做一个{zh}系统", f"{en} app", f"an app for {en.lower()}"):
        b = brief.rules(t, [], [], tmp_path)
        assert (b["make"], b.get("ready")) == ("app", app), t


@pytest.mark.parametrize("demo", [d.parent.name for d in sorted(R.DEMOS.glob("*/demo.json"))])
def test_the_card_of_every_tile_on_the_stand_in(plaza, tmp_path, demo):  # noqa: F811
    """The whole way from the tile to the plan card, asking a model that corrects nothing: later steps may not move it to another lane."""
    from deck_engine.studio import same
    plaza.canned = [{"has": "You read what somebody typed into a work assistant", "say": {"make": ""}}, *json.loads(CANNED.read_text("utf-8"))[:1]]
    d = R.DEMOS / demo
    x, c, ids = json.loads((d / "demo.json").read_text("utf-8")), desk.new_chat(tmp_path), []
    for f in sorted((d / "files").glob("*")):
        t = tmp_path / f"in-{f.name}"
        t.write_bytes(f.read_bytes())
        ids += [a["id"] for a in same.add_file(tmp_path, c["pid"], f.name, t)["added"]]
    m = desk.send(tmp_path, c["pid"], c["cid"], x["say"], ids)
    b = m["brief"]
    assert m["kind"] == "plan" and b["make"] == x["make"] and not b.get("no_model") and b.get("ready") == ("erp" if demo == "j-erp" else None)
    assert not b["way"] == "same" or demo == "e-same"
