"""Doc governance: no empty pages (#79). Page breaks that can only make an empty page are dropped
in the PDF and the DOCX; any page left with nothing but header, footer and page number fails.
The last two tests lay the doc out in Chrome. Data is fictional (the shipped examples)."""
import copy
import io
import zipfile

from conftest import load
from deck_engine import docs, docx_out
from deck_engine.style import load_pack

PB = {"type": "pagebreak"}
P = {"type": "paragraph", "text": "Fictional text."}
H1 = {"type": "heading", "level": 1, "text": "Fictional heading"}


def _dead(body, pack="memo", **spec):
    return docs.dead_breaks(dict(spec, body=body), load_pack(pack))


def test_dead_breaks_doubled_trailing_and_before_a_page_starting_heading():
    assert _dead([P, PB, P]) == set()
    assert _dead([P, PB, PB, P]) == {2}                       # the second of two
    assert _dead([P, PB]) == {1}                              # nothing after it
    assert _dead([P, PB, PB]) == {1, 2}
    assert _dead([P, PB], meta={"signer": "Fictional Office"}) == set()   # the signer follows
    assert _dead([PB, P]) == set()                            # memo: the title is on page 1
    assert _dead([PB, P], pack="report-blue") == {0}          # after the cover and contents
    assert _dead([P, PB, H1, P], pack="report-blue") == {1}   # h1 starts a page itself there
    assert _dead([P, PB, H1, P]) == set()                     # memo h1 does not


def test_blank_pages_ignores_running_header_and_folio():
    hdr = "Org | Fictional title"
    assert docs.blank_pages([f"{hdr}\nBody one\n1", f"{hdr}\n2"]) == [2]
    assert docs.blank_pages([f"{hdr}\nBody one\n1", f"{hdr}\nBody two\n- 2 -"]) == []
    assert docs.blank_pages(["", "Body\n2"]) == [1]
    assert docs.blank_pages(["only page"]) == []
    pages = [f"{hdr}\nBody one\n1", f"{hdr}\n2", f"{hdr}\n3", f"{hdr}\n4"]
    drawn = [(0, 3), (0, 27), (1, 3), (0, 3)]                # figure page, photo page, empty page
    assert docs.blank_pages(pages, drawn) == [4]


def _probe():
    spec = copy.deepcopy(load("doc-memo.json"))
    spec["body"][4:4] = [PB, PB]
    spec["body"].append(PB)
    return spec


def test_docx_drops_the_same_breaks():
    spec = _probe()
    _, info = docs.build_html(spec)
    data, _ = docx_out.build(spec, info["pack"], info, {}, None)
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    assert xml.count('w:type="page"') == 1                   # 3 breaks in the spec, 1 kept


def test_probe_renders_without_an_empty_page():
    rep = docs.render(_probe(), formats=("pdf",))["report"]
    assert rep["fails"] == 0 and not [i for i in rep["issues"] if i["rule"] == "blank_page"]
    assert [i["msg"][:8] for i in rep["issues"] if i["rule"] == "page_break"] == ["body[5]:", "body[12]"]


def test_a_page_holding_only_part_of_a_figure_is_not_blank():
    """A figure taller than the text block runs onto a page with no text of its own (#79 probe)."""
    spec = copy.deepcopy(load("doc-memo.json"))
    spec["body"].insert(2, {"type": "image", "art": "mountains", "ratio": 1.9, "caption": "Tall fictional art"})
    res = docs.render(spec, formats=("pdf",))
    assert not [i for i in res["report"]["issues"] if i["rule"] == "blank_page"], res["report"]["issues"]


def test_an_empty_page_fails(monkeypatch):
    """The backstop: with break dropping turned off the same spec has an empty page 2, which fails."""
    monkeypatch.setattr(docs, "dead_breaks", lambda spec, pack: set())
    rep = docs.render(_probe(), formats=("pdf",))["report"]
    blank = [i for i in rep["issues"] if i["rule"] == "blank_page"]
    assert [b["msg"][:6] for b in blank] == ["page 2"] and not rep["ok"]
