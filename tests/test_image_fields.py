"""Every field that names a picture, in decks, docs, posters, films and apps: what is not a picture is refused, and whatever
arrives is written so that it stays inside its attribute. The second holds without the first. No browser; made-up data."""
import copy
import io
import re

import pytest
from test_fast import _page_shape

from deck_engine import blocks, brand, docs, html, layouts, schema, util
from deck_engine.archetypes import ALL_ARCHETYPES

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
MARK = '" zqx="1'
WRONG = [PNG + MARK, PNG + "\n", PNG + " ", PNG[:-1], PNG + "=", PNG.replace("png", "png;x=y"), PNG.replace("image/png", "text/html"),
         PNG.replace("image/png", "image/x-other"), PNG.replace(";base64", ""), "data:image/png;base64,", "data:image/svg+xml,<svg/>",
         "https://example.com/a.png" + MARK, "https://example.com/a b.png", "https://example.com/<a>.png", "https://"]
MARKS = [{"shape": "box", "at": [.1, .1, .2, .2], "label": "A", "text": "b"}]


def _slide(**kw):
    return {"layout": "auto", "title": "T (fictional)", "source": "fictional", "blocks": [{"type": "text", "text": ["a"]}], **kw}


def _deck(slide=None, **kw):
    return {"kind": "deck", "meta": {"title": "T (fictional)"}, "style": {"pack": "consult"}, "slides": [slide or _slide()], **kw}


def _doc(**kw):
    return {"kind": "doc", "meta": {"title": "T", "lang": "en"}, "style": {"pack": "report-blue"}, "body": [], **kw}


def _places():
    """(name, the picture to a spec with the picture in that place)"""
    for lay in layouts.ARCHETYPES:
        yield f"deck slide {lay}", lambda im, lay=lay: _deck(_slide(layout=lay, image=im, items=[{"title": "a", "text": "b"}] * 3, boxes=[{"x": 0, "y": 0, "w": 9, "h": 9, "text": "a"}]))
    for lay in ALL_ARCHETYPES:
        yield f"deck items {lay}", lambda im, lay=lay: _deck(_slide(layout=lay, items=[{"title": "a", "text": "b", "image": im}] * 3))
    for frame in (None, "browser", "rounded", "border"):
        yield f"deck block image {frame}", lambda im, frame=frame: _deck(_slide(blocks=[{"type": "image", **im, "frame": frame}]))
    yield "deck block image marks", lambda im: _deck(_slide(blocks=[{"type": "image", **im, "marks": MARKS}]))
    for pack in ("consult", "bento-grid"):
        yield f"deck image_cards {pack}", lambda im, pack=pack: _deck(_slide(blocks=[{"type": "image_cards", "items": [{"title": "a", "image": im}] * 3}]), style={"pack": pack})
    yield "deck canvas box", lambda im: _deck(_slide(layout="canvas", blocks=[], boxes=[{"x": 0, "y": 0, "w": 600, "h": 400, "image": im}]))
    yield "deck meta.logo", lambda im: _deck(meta={"title": "T", "logo": im})
    yield "doc cover", lambda im: _doc(cover={"image": im})
    yield "doc body", lambda im: _doc(body=[{"type": "image", **im}])


PLACES = list(_places())


def _build(spec):
    return (html.build if spec["kind"] == "deck" else docs.build_html)(spec)[0]


def _stays(page: str) -> bool:
    names, _ = _page_shape(page)
    return not any("zqx" in n for n in names) and names[-1] == "/html"


@pytest.mark.parametrize("src", WRONG)
def test_what_is_not_a_picture_is_refused(src):
    with pytest.raises(ValueError):
        util.image_ref(src)
    with pytest.raises(ValueError):
        brand.load_logo(src)


def test_pictures_are_still_taken():
    for t in ("png", "jpeg", "jpg", "gif", "webp", "bmp", "svg+xml"):
        assert util.image_ref(PNG.replace("png", t)) == PNG.replace("png", t)
    assert util.image_ref("https://example.com/a.png?w=1&h=2") == "https://example.com/a.png?w=1&h=2"
    big = "data:image/jpeg;base64," + "QUJD" * 2_000_000
    assert util.image_ref(big) == big


@pytest.mark.parametrize("name,make", PLACES, ids=[n for n, _ in PLACES])
def test_every_picture_field(name, make, monkeypatch):
    good = {"src": PNG, "licence": "own", "alt": "x"}
    page = _build(make(good))
    assert _stays(page)
    shown = PNG in page
    for src in (PNG + MARK, "https://example.com/a.png" + MARK):
        spec = make({**good, "src": src})
        if shown:
            with pytest.raises(ValueError):
                _build(spec)
        if src.startswith("data:") and not name.startswith("deck items"):
            assert any("src" in e for e in schema.validate(spec)), name
    # the writer holds on its own: every text of the picture, with the check of the source out of the way
    for mod in (blocks, docs):
        monkeypatch.setattr(mod, "image_ref", lambda src, base_dir=None: str(src))
    text = "a" + MARK
    page = _build(make({"src": PNG + MARK, **{k: text for k in ("alt", "fit", "focus", "url", "window_title", "filter", "licence", "caption")}}))
    assert _stays(page) and ("&quot; zqx=" in page or not shown)
    assert "zqx" not in _build(make({**good, "fit": "0;zqx:1", "focus": "0;zqx:1"}))


def test_the_walk_over_the_places_reaches_the_writers():
    seen = [n for n, make in PLACES if PNG in _build(make({"src": PNG, "licence": "own"}))]
    assert len(seen) >= 20 and {"deck meta.logo", "deck canvas box", "doc cover", "doc body", "deck slide cover"} <= set(seen), seen


def test_fit_and_focus_still_work():
    page = _build(_deck(_slide(blocks=[{"type": "image", "src": PNG, "licence": "own", "fit": "contain", "focus": "50% 30%"}])))
    assert "object-fit:contain;object-position:50% 30%" in page


def test_a_brand_logo_is_written_as_what_was_read():
    page = _build(_deck(style={"pack": "consult", "brand": {"name": "Example", "logo": PNG}}))
    assert "brand-logo" in page and _stays(page)
    with pytest.raises(ValueError):
        _build(_deck(style={"pack": "consult", "brand": {"logo": PNG + MARK}}))


def test_poster_pictures():
    from media_engine import plan, poster
    spec = plan.clean({"use": "event", "lang": "en", "layout": "cover", "text": {"title": "Safety week (fictional)"}})
    page = poster.html(spec, PNG + MARK, PNG + MARK, {"focus": "50% 40%"})
    assert _stays(page) and "zqx" in page


def test_film_pictures():
    from vid_engine import compile as film
    from vid_engine import spec as S
    assert S._safe_asset_path(PNG) and S._safe_asset_path("a/b.png")
    assert not any(S._safe_asset_path(x) for x in WRONG if x.startswith("data:"))
    assert '"' not in film._esc(PNG + MARK)


def test_an_app_has_no_picture_field():
    """An app is data: no field of app.json names a picture. A new one has to come with a test here."""
    from app_studio import spec as A
    words = {w for fields in A.FIELDS.values() for w in fields} | set(A.FIELDS)
    assert not {"src", "image", "logo", "photo", "picture"} & words


def test_a_picture_in_a_drawing_from_a_file_keeps_to_its_type():
    import base64

    from pptx import Presentation

    from deck_engine.studio.cases import drawing
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pic = slide.shapes.add_picture(io.BytesIO(base64.b64decode(PNG.split(",")[1])), 0, 0, 914400, 914400)
    part = slide.part.rels[pic._element.blipFill.blip.rEmbed].target_part
    part._content_type = "image/png" + MARK
    svg = drawing.svg([pic._element], (0, 0, 914400, 914400), slide)
    assert PNG in svg and _stays(f"<html>{svg}</html>")


def test_the_pages_of_the_studio_escape_what_they_put_in_a_picture_tag():
    from pathlib import Path
    root = Path(schema.__file__).resolve().parents[1]
    pages = [p for d in ("deck_engine", "doc_studio", "media_engine", "app_studio", "vid_engine") for p in (root / d).rglob("*") if p.suffix in (".html", ".js")]
    loose = [f"{p.name}: {m[0][-60:]}" for p in pages for m in re.finditer(r"<img[^>`]*? src=\"\$\{(?!esc\(|location\.origin\}\$\{encodeURI\()[^}]*\}", p.read_text("utf-8"))]
    assert loose == [], loose
