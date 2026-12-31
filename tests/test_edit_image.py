"""The picture editor on the server: the original stays, a version is a list, what is hidden is gone, a turn takes the marks along."""
import io
import json
import random
import struct
import zipfile
import zlib

import image_pics as P
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from deck_engine.studio import edit
from deck_engine.studio.edit import image as I
from deck_engine.studio.edit import image_ai as A
from deck_engine.studio.edit import image_draw as D
from deck_engine.studio.edit import image_out as O
from deck_engine.studio.edit import router


def opened(tmp_path, blob, name="t.png"):
    m = edit.open_file(tmp_path, name, blob)
    return m["id"], lambda *s: [edit.step(tmp_path, m["id"], x) for x in s]


def now(tmp_path, eid):
    return edit.path(tmp_path, eid)


def state(tmp_path, eid):
    return I.read(now(tmp_path, eid)[0])


def shown(tmp_path, eid, most=0):
    return I.result(now(tmp_path, eid)[0], most)


@pytest.fixture
def web(tmp_path):
    (tmp_path / "static").mkdir()
    app = FastAPI()
    app.include_router(router.build(lambda: tmp_path, tmp_path / "static"))
    c = TestClient(app)
    c.store = tmp_path
    return c


# ---------------------------------------------------------------- opening

def bomb(w, h):
    head = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    part = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", head) + part(b"IDAT", zlib.compress(b"\0" * 1000)) + part(b"IEND", b"")


def test_a_small_file_with_billions_of_pixels_is_refused_before_it_is_unpacked(web):
    for w, h in ((60000, 60000), (12000, 12000), (30000, 100)):
        r = web.post("/api/edit?filename=a.png", content=bomb(w, h))
        assert r.status_code == 422 and ("pixels" in r.json()["detail"]["error"]), r.text
    assert not list((web.store / "edit").iterdir())


def test_what_is_no_picture_or_only_half_of_one_says_so(web):
    whole = P.blob(P.room(300, 200)[0])
    for blob, word in ((b"%PDF-1.4 hello", "not a picture"), (whole[:len(whole) // 2], "part of the picture"), (b"", "not a picture"), (b"8BPS" + b"\0" * 60, "not a picture")):
        r = web.post("/api/edit?filename=a.png", content=blob)
        assert r.status_code == 422 and word in r.json()["detail"]["error"], r.text


def test_a_photo_stands_as_the_camera_says_and_its_notes_stay_behind(web):
    im, _ = P.room(400, 300)
    ex = Image.Exif()
    ex[274], ex[271], ex[272] = 6, "MarkerCameraMaker", "MarkerModel"
    ex.get_ifd(0x8825).update({1: "N", 2: (1.0, 20.0, 30.0), 3: "E", 4: (103.0, 50.0, 0.0)})
    m = web.post("/api/edit?filename=site.jpg", content=P.blob(im, "JPEG", quality=92, exif=ex, comment=b"MarkerComment")).json()
    v = web.get(f"/api/edit/{m['id']}/view").json()
    assert (v["state"]["w"], v["state"]["h"]) == (300, 400) and v["info"]["place"] and v["info"]["camera"]
    r = web.get(f"/api/edit/{m['id']}/file")
    got = Image.open(io.BytesIO(r.content))
    assert got.size == (300, 400) and got.format == "JPEG" and b"Marker" not in r.content and not got.getexif() and "comment" not in got.info
    door = got.resize((30, 40)).getpixel((30 - 1 - 14, 34))             # the door was at the right, so after the turn it is below
    assert door[0] > 150 and door[2] < 170
    for fmt in ("png", "jpg", "webp", "pdf", "pptx"):
        blob = web.get(f"/api/edit/{m['id']}/image/out.{fmt}").content
        inside = b"".join(zipfile.ZipFile(io.BytesIO(blob)).read(n) for n in zipfile.ZipFile(io.BytesIO(blob)).namelist()) if fmt == "pptx" else blob
        assert blob and b"Marker" not in inside, fmt


def test_nothing_done_and_nothing_to_take_out_is_the_same_file(web):
    blob = P.blob(P.room(200, 100)[0])
    i = web.post("/api/edit?filename=a.png", content=blob).json()["id"]
    assert web.get(f"/api/edit/{i}/file").content == blob


def test_other_kinds_of_pictures_open(tmp_path):
    im = P.room(120, 80)[0]
    gif = io.BytesIO()
    im.convert("P").save(gif, "GIF", save_all=True, append_images=[Image.new("P", im.size, 3)])
    deep = Image.fromarray((np.linspace(0, 65535, 120 * 80).reshape(80, 120)).astype(np.uint16))
    for name, blob in (("a.gif", gif.getvalue()), ("a.bmp", P.blob(im, "BMP")), ("a.webp", P.blob(im, "WEBP")), ("a.tif", P.blob(im, "TIFF")), ("a.jpg", P.blob(im.convert("CMYK"), "JPEG")), ("d.png", P.blob(deep)), ("g.png", P.blob(im.convert("L")))):
        i, _ = opened(tmp_path, blob, name)
        got = shown(tmp_path, i)
        assert got.size == (120, 80) and got.mode == "RGB", name
        if name == "d.png":
            assert got.getpixel((0, 0))[0] < 5 and got.getpixel((119, 79))[0] > 250
        elif name != "g.png":
            assert abs(np.asarray(got).astype(int) - np.asarray(im)).mean() < (20 if name == "a.gif" else 14), name


def test_a_photo_of_an_iphone_opens(web):
    heif = pytest.importorskip("pillow_heif")
    b = io.BytesIO()
    heif.from_pillow(P.room(160, 100)[0]).save(b, quality=80)
    m = web.post("/api/edit?filename=IMG_1.HEIC", content=b.getvalue()).json()
    r = web.get(f"/api/edit/{m['id']}/image/base")
    assert r.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(r.content)).size == (160, 100), "a browser cannot read it, so it gets a copy"
    d = web.get(f"/api/edit/{m['id']}/file")
    assert "IMG_1.jpg" in d.headers["content-disposition"] and d.content[:2] == b"\xff\xd8"


def test_colours_of_another_profile_are_brought_to_the_screen(web):
    from PIL import ImageCms
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    odd = icc.replace(b"s\0R\0G\0B", b"x\0R\0G\0B").replace(b"\0s\0R\0G\0B", b"\0x\0R\0G\0B").replace(b"sRGB", b"xRGB")
    im = P.room(200, 100)[0]
    for prof, kind in ((icc, "image/png"), (odd, "image/jpeg")):
        i = web.post("/api/edit?filename=a.png", content=P.blob(im, icc_profile=prof)).json()["id"]
        assert web.get(f"/api/edit/{i}/image/base").headers["content-type"] == kind, "the page gets the picture the download is made from"
        assert np.abs(np.asarray(shown(web.store, i)).astype(int) - np.asarray(im)).max() <= 3


def test_a_result_of_a_chat_opens_here(web, monkeypatch):
    from deck_engine.studio.work import desk
    (web.store / "run").mkdir()
    (web.store / "run" / "out.png").write_bytes(P.blob(P.room(300, 200)[0]))
    monkeypatch.setattr(desk, "_run", lambda s, p, r: (web.store / "run", {"ext": "png", "title": "周五: 开放日海报"}))
    m = web.post("/api/edit/run", json={"pid": "p", "cid": "c", "rid": "r"}).json()
    assert m["kind"] == "image" and m["name"] == "周五 开放日海报.png" and web.post("/api/edit/run", json={"pid": "p", "cid": "c", "rid": "r"}).json()["id"] == m["id"]


def test_a_second_picture_loses_its_notes_and_a_path_is_no_name(web):
    ex = Image.Exif()
    ex[271] = "MarkerMaker"
    i = web.post("/api/edit?filename=a.png", content=P.blob(P.room(300, 200)[0])).json()["id"]
    p = web.post(f"/api/edit/{i}/image/pic", content=P.blob(P.room(80, 60)[0], "JPEG", exif=ex)).json()
    assert (p["w"], p["h"]) == (80, 60) and b"Marker" not in web.get(f"/api/edit/{i}/image/pic/{p['src']}").content
    assert web.get(f"/api/edit/{i}/image/pic/..%2Fmeta.json").status_code == 404
    for bad in ("../meta.json", "0" * 20 + ".png", "x"):
        assert web.post(f"/api/edit/{i}/step", json={"step": {"do": "add", "layer": {"kind": "pic", "src": bad, "x": 0, "y": 0, "w": 9, "h": 9}}}).status_code == 422


# ---------------------------------------------------------------- the list

def test_the_original_stays_and_a_version_is_a_short_list(tmp_path):
    blob = P.blob(P.room(800, 500)[0])
    i, do = opened(tmp_path, blob)
    do({"do": "turn", "by": 90}, {"do": "add", "layer": {"kind": "arrow", "x1": 1, "y1": 1, "x2": 90, "y2": 90}}, {"do": "adjust", "set": {"light": 20}})
    d = tmp_path / "edit" / i
    assert (d / "v0000.png").read_bytes() == blob and [f.name for f in sorted(d.glob("v*"))] == ["v0000.png", "v0001.json", "v0002.json", "v0003.json"]
    assert max(f.stat().st_size for f in d.glob("*.json")) < 3000


def test_turning_round_and_round_softens_nothing(tmp_path):
    im = P.room(301, 200)[0]
    i, do = opened(tmp_path, P.blob(im))
    do(*[{"do": "turn", "by": 90}] * 5, {"do": "flip", "way": "h"}, {"do": "flip", "way": "v"}, {"do": "turn", "by": -90}, {"do": "straighten", "angle": 8}, {"do": "straighten", "angle": 0}, {"do": "turn", "by": 180})
    s = state(tmp_path, i)
    assert not s["flip"] and s["turn"] == 0
    do({"do": "crop", "box": [0, 0, 301, 200]})
    assert np.array_equal(np.asarray(shown(tmp_path, i)), np.asarray(im))


def test_steps_at_random_with_undo_and_redo(tmp_path):
    """Whatever he does and undoes: the version on disk is the one from before, byte for byte, and every one can be drawn."""
    r = random.Random(5)
    w, h = 320, 200
    i, _ = opened(tmp_path, P.blob(P.room(w, h)[0]))
    seen, at = [json.dumps(state(tmp_path, i), sort_keys=True)], 0
    for n in range(90):
        s = state(tmp_path, i)
        ids = [q["id"] for q in s["layers"]]
        if r.random() < .3:
            k = r.randrange(len(seen))
            edit.go(tmp_path, i, k)
            at = k
            assert json.dumps(state(tmp_path, i), sort_keys=True) == seen[k]
            continue
        some = [{"do": "add", "layer": r.choice(P.layers(w, h))}, {"do": "turn", "by": r.choice([90, -90, 180])}, {"do": "flip", "way": r.choice("hv")}, {"do": "straighten", "angle": r.uniform(-20, 20)},
                {"do": "crop", "ratio": r.choice(list(I.RATIOS))}, {"do": "crop", "box": [r.uniform(-20, 200), r.uniform(-20, 100), r.uniform(20, 400), r.uniform(20, 300)]}, {"do": "size", "long": r.choice([0, 90, 500])},
                {"do": "adjust", "set": {r.choice(D.ADJ): r.randint(-100, 100)}}, {"do": "look", "look": r.choice(list(D.LOOKS))}]
        if ids:
            q = r.choice(s["layers"])
            some += [{"do": "del", "ids": [q["id"]]}, {"do": "order", "ids": [q["id"]], "to": r.randrange(9)}, {"do": "set", "sets": {q["id"]: {"x": 5, "y": 9} if "x" in q else {"x1": 3}}}] * 2
        edit.step(tmp_path, i, r.choice(some))
        seen, at = [*seen[:at + 1], json.dumps(state(tmp_path, i), sort_keys=True)], at + 1
        s = state(tmp_path, i)
        assert I._held(s, s["crop"], .55), "no empty corner"
        if n % 6 == 0:
            im = shown(tmp_path, i)
            assert im.size == D.out_size(s)


def test_a_mark_stays_on_its_thing_through_every_turn(tmp_path):
    im = Image.new("RGB", (400, 260), (90, 90, 90))
    ImageDraw.Draw(im).rectangle([300, 60, 339, 79], fill=(0, 200, 0))
    i, do = opened(tmp_path, P.blob(im))
    do({"do": "add", "layer": {"kind": "box", "x": 300, "y": 60, "w": 40, "h": 20, "width": 2}}, {"do": "add", "layer": {"kind": "arrow", "x1": 200, "y1": 200, "x2": 320, "y2": 70}}, {"do": "add", "layer": {"kind": "num", "x": 320, "y": 70, "r": 4}},
       {"do": "add", "layer": {"kind": "bracket", "x": 285, "y": 60, "w": 10, "h": 20, "side": "left", "width": 1}})
    for s in ({"do": "turn", "by": 90}, {"do": "flip", "way": "h"}, {"do": "straighten", "angle": 11}, {"do": "flip", "way": "v"}, {"do": "turn", "by": -90}, {"do": "straighten", "angle": -6}, {"do": "turn", "by": 180}):
        do(s)
        st = state(tmp_path, i)
        g = np.asarray(D.ground({**st, "long": 0}, im, D.out_size(st))).astype(int)
        ys, xs = np.where((g[..., 1] > 150) & (g[..., 0] < 60))
        cx, cy = xs.mean() + .5 + st["crop"][0], ys.mean() + .5 + st["crop"][1]
        box, arrow, num, br = st["layers"]
        mid = lambda q: D.at(D.local(q), D.box_of(q)[2] / 2, D.box_of(q)[3] / 2)
        for x, y in (mid(box), (arrow["x2"], arrow["y2"]), (num["x"], num["y"])):
            assert abs(x - cx) < 1.5 and abs(y - cy) < 1.5, (s, x, y, cx, cy)
        # the tip of the bracket points away from the thing, the open side to it
        pts = [D.at(D.local(br), *p) for p in D.brace(br)]
        far = [np.hypot(x - cx, y - cy) for x, y in (pts[len(pts) // 2], pts[0], pts[-1])]
        flat = [abs((pts[len(pts) // 2][0] - cx) * dx + (pts[len(pts) // 2][1] - cy) * dy) for dx, dy in [((cx - mid(br)[0]) / 25, (cy - mid(br)[1]) / 25)]]
        assert flat[0] > abs(((pts[0][0] - cx) * (cx - mid(br)[0]) + (pts[0][1] - cy) * (cy - mid(br)[1])) / 25), (s, far)


def test_numbers_that_are_none_and_things_that_do_not_exist_are_refused(tmp_path):
    i, _ = opened(tmp_path, P.blob(P.room(100, 80)[0]))
    for bad in ({"do": "add", "layer": {"kind": "box", "x": "1", "y": 0, "w": 5, "h": 5}}, {"do": "add", "layer": {"kind": "box", "x": float("nan"), "y": 0, "w": 5, "h": 5}}, {"do": "add", "layer": {"kind": "script"}},
                {"do": "add", "layer": {"kind": "text", "x": 1, "y": 1, "text": "  "}}, {"do": "add", "layer": {"kind": "box", "x": 1, "y": 0, "w": 5, "h": 5, "color": "red;"}}, {"do": "set", "sets": {"nope": {}}}, {"do": "del", "ids": ["x"]}, {"do": "run"}, {}, {"do": "many", "steps": []},
                {"do": "size", "long": "9"}):
        with pytest.raises(edit.EditError):
            edit.step(tmp_path, i, bad)
    assert now(tmp_path, i)[1]["now"] == 0


# ---------------------------------------------------------------- hidden is gone

def named(name):
    return P.room(800, 500, name=name)[0]


HIDE = {"kind": "hide", "x": 800 * .3 - 4, "y": 500 * .08 - 4, "w": 800 * .26 + 8, "h": 500 * .07 + 8, "seed": 3}


@pytest.mark.parametrize("how", ["cover", "mosaic", "blur"])
@pytest.mark.parametrize("fmt", ["png", "jpg", "webp", "pdf", "pptx"])
def test_a_hidden_name_is_not_in_the_file(tmp_path, how, fmt):
    """The place holds no more than a few means of large cells: with another name under a cover the file is the same, and under a mosaic every cell is one colour."""
    i, do = opened(tmp_path, P.blob(named("王小明 工号 A7310")))
    do({"do": "add", "layer": {"kind": "text", "x": 250, "y": 42, "size": 14, "text": "王小明 SECRETNAME"}}, {"do": "add", "layer": {**HIDE, "how": how}})
    p, m = now(tmp_path, i)
    blob = O.make(p, m, fmt, 95)[0]
    assert "王小明".encode() not in blob and b"SECRETNAME" not in blob
    if fmt == "pptx":
        z = zipfile.ZipFile(io.BytesIO(blob))
        assert not any(b"SECRETNAME" in z.read(n) or "王小明".encode() in z.read(n) for n in z.namelist())
        pics = [n for n in z.namelist() if n.startswith("ppt/media/")]
        assert len(pics) == 1
        got = Image.open(io.BytesIO(z.read(pics[0])))
    elif fmt == "pdf":
        import pypdfium2
        got = pypdfium2.PdfDocument(blob)[0].render(scale=800 / 785.2).to_pil().convert("RGB")
        k = (got.width - 2 * 28.35 * 800 / 785.2) / 800
        got = got.crop([round(28.35 * 800 / 785.2), round((got.height - 500 * k) / 2), round(28.35 * 800 / 785.2 + 800 * k), round((got.height + 500 * k) / 2)])
    else:
        got = Image.open(io.BytesIO(blob))
    a = np.asarray(got.convert("RGB")).astype(float)
    y0, x0 = 36, 236
    part = a[y0 + 3:y0 + 40, x0 + 3:x0 + 210]
    if how == "cover":
        assert part.std(axis=(0, 1)).max() < 3
    if how == "mosaic" and fmt == "png":
        nx, ny = D.cells(HIDE["w"], HIDE["h"])
        assert len({tuple(c) for c in a[36:80, 236:452].reshape(-1, 3)}) <= nx * ny and ny == 3
    if how != "cover":
        fine = np.abs(np.diff(part, axis=1)).mean()
        clear = np.abs(np.diff(np.asarray(named("王小明 工号 A7310")).astype(float)[y0 + 3:y0 + 40, x0 + 3:x0 + 210], axis=1)).mean()
        assert fine < clear * .25, (fine, clear)


def test_two_names_under_a_cover_give_the_same_file(tmp_path):
    out = []
    for name in ("王小明 工号 A7310", "陈大文 工号 B2046"):
        i, do = opened(tmp_path, P.blob(named(name)))
        do({"do": "add", "layer": {**HIDE, "how": "cover"}}, {"do": "adjust", "set": {"sharp": 80, "light": 10}})
        p, m = now(tmp_path, i)
        out.append(np.asarray(Image.open(io.BytesIO(O.make(p, m, "png")[0]))))
    y, x = 36, 236
    assert np.array_equal(out[0][y:80, x:452], out[1][y:80, x:452])


def test_a_cover_stays_on_the_name_when_the_picture_is_turned_and_cut(tmp_path):
    a, b = [], []
    for name, out in (("王小明 工号 A7310", a), ("                ", b)):
        i, do = opened(tmp_path, P.blob(named(name)))
        do({"do": "add", "layer": {**HIDE, "how": "cover"}}, {"do": "turn", "by": 90}, {"do": "flip", "way": "h"}, {"do": "straighten", "angle": 9}, {"do": "size", "long": 600})
        out.append(np.asarray(shown(tmp_path, i)).astype(int))
    assert np.abs(a[0] - b[0]).max() < 6, "with and without the name the finished picture is the same"


def test_what_was_cut_off_is_not_in_the_slide(tmp_path):
    im = Image.new("RGB", (400, 200), (255, 255, 255))
    ImageDraw.Draw(im).rectangle([300, 0, 400, 200], fill=(255, 0, 0))
    i, do = opened(tmp_path, P.blob(im))
    do({"do": "crop", "box": [0, 0, 250, 200]})
    z = zipfile.ZipFile(io.BytesIO(O.make(*now(tmp_path, i), "pptx")[0]))
    got = Image.open(io.BytesIO(z.read(next(n for n in z.namelist() if "media" in n)))).convert("RGB")
    assert got.size == (250, 200) and got.getextrema() == ((255, 255),) * 3


# ---------------------------------------------------------------- light, letters, files

def test_light_goes_the_way_it_says(tmp_path):
    im = P.room(300, 200)[0]
    mean = lambda a: float(np.asarray(a.convert("L")).mean())
    at = lambda **k: D.lit(im, D.summed(k, "none"), 300)
    assert mean(at(light=40)) > mean(im) + 10 > mean(at(light=-40)) + 20
    assert np.asarray(at(contrast=50).convert("L")).std() > np.asarray(im.convert("L")).std() > np.asarray(at(contrast=-50).convert("L")).std()
    g = np.asarray(at(colour=-100)).astype(int)
    assert np.abs(g[..., 0] - g[..., 2]).max() <= 1
    w = np.asarray(at(warm=60)).astype(int) - np.asarray(im)
    assert w[..., 0].mean() > 3 and w[..., 2].mean() < -3
    edge = lambda a: np.abs(np.diff(np.asarray(a.convert("L")).astype(int), axis=1)).mean()
    assert edge(at(sharp=80)) > edge(im) > edge(at(sharp=-80))


def test_light_for_a_part_leaves_the_rest_alone(tmp_path):
    im = Image.new("RGB", (300, 200), (100, 100, 100))
    i, do = opened(tmp_path, P.blob(im))
    do({"do": "add", "layer": {"kind": "tone", "x": 50, "y": 50, "w": 100, "h": 100, "adj": {"light": 60}, "id": "tone1"}})
    a = np.asarray(shown(tmp_path, i))[..., 0].astype(int)
    assert a[100, 100] > 130 and a[20, 20] == a[100, 250] == 100
    do({"do": "set", "sets": {"tone1": {"out": True}}})
    a = np.asarray(shown(tmp_path, i))[..., 0].astype(int)
    assert a[100, 100] == 100 and a[20, 20] > 130


def test_lines_break_as_a_reader_expects():
    q = {"kind": "text", "size": 20, "font": "hei", "bold": False, "align": "left", "w": 20 * 6.7, "text": "机房门口请看，不要放东西。Cable tray extraordinarily"}
    rows = D.lay(q)["rows"]
    assert not any(r[0] in "，。" for r in rows) and "".join(rows).replace(" ", "") == q["text"].replace(" ", "")
    assert "Cable" in " ".join(rows) and max(len(D.lay({**q, "w": 0, "text": r})["rows"]) for r in rows) == 1
    assert D.missing({"text": "好😀", "font": "hei", "bold": False}) in (["😀"], []) and D.missing({"text": "机房 door 1", "font": "hei", "bold": True}) == []


def test_the_slide_has_shapes_of_powerpoint(tmp_path):
    from pptx import Presentation
    i, do = opened(tmp_path, P.blob(P.room(1600, 1000)[0]))
    do({"do": "many", "steps": [{"do": "add", "layer": q} for q in P.layers(1600, 1000)]})
    sh = Presentation(io.BytesIO(O.make(*now(tmp_path, i), "pptx")[0])).slides[0].shapes
    kinds = [s.name for s in sh]
    assert kinds == ["Picture", "荧光笔", "方框", "圆圈", "箭头", "直线", "括号", "序号", "序号", "文字", "文字", "文字"]
    assert "机房现场，请看右边的门：Door 3" in [s.text_frame.text for s in sh if s.has_text_frame]
    box, k = sh[2], 6858000 / 1000
    assert abs(box.left - ((12192000 - 1600 * k) / 2 + 1600 * .77 * k)) < 3 and abs(box.width - 1600 * .16 * k) < 3


def test_on_a_slide_and_on_in_the_slide_editor_when_there_is_one(web, monkeypatch):
    i = web.post("/api/edit?filename=a.png", content=P.blob(P.room(300, 200)[0])).json()["id"]
    monkeypatch.delitem(edit.KINDS, "slides", raising=False)
    assert web.post(f"/api/edit/{i}/image/slide").json() == {"id": None}
    monkeypatch.setitem(edit.KINDS, "slides", edit.Kind("slides", ("pptx",), lambda p, q: {}, None))
    j = web.post(f"/api/edit/{i}/image/slide").json()["id"]
    assert web.get(f"/api/edit/{j}").json()["name"] == "a.pptx" and web.get(f"/api/edit/{j}/file").content[:2] == b"PK"


def test_the_download_says_its_name_and_kind(web):
    i = web.post("/api/edit?filename=现场 照片.jpg", content=P.blob(P.room(300, 200)[0], "JPEG")).json()["id"]
    assert web.post(f"/api/edit/{i}/step", json={"step": {"do": "size", "long": 150}, "at": 0}).status_code == 200
    r = web.get(f"/api/edit/{i}/image/out.webp?q=60")
    assert r.headers["content-type"] == "image/webp" and Image.open(io.BytesIO(r.content)).size == (150, 100) and "%E7%8E%B0%E5%9C%BA%20%E7%85%A7%E7%89%87.webp" in r.headers["content-disposition"]
    assert len(web.get(f"/api/edit/{i}/image/out.jpg?q=95").content) > len(web.get(f"/api/edit/{i}/image/out.jpg?q=40").content)
    assert web.get(f"/api/edit/{i}/image/out.svg").status_code == 404
    assert web.get("/api/edit-image/font/hei").content[:4] == b"wOF2" and web.get("/api/edit-image/font/x").status_code == 404
    assert web.get(f"/api/edit/{i}/image/base").headers["content-type"] == "image/jpeg"


# ---------------------------------------------------------------- a wish in words

def asked(tmp_path, answers, wish="改一下", seen=True, layers=(), **x):
    i, do = opened(tmp_path, P.blob(P.room(1600, 1000)[0]))
    if layers:
        do(*[{"do": "add", "layer": q} for q in layers])
    said, answers = [], list(answers)

    def ask(prompt, uri):
        said.append(prompt)
        return answers.pop(0), seen
    return i, A.say(now(tmp_path, i)[0], {"wish": wish, **x}, ask), said


def test_a_wish_becomes_steps_that_do_not_count_yet(tmp_path):
    i, r, _ = asked(tmp_path, [{"steps": [{"do": "light", "light": 20}, {"do": "crop", "ratio": "16:9"}, {"do": "mark", "shape": "arrow", "at": [.78, .2, .14, .58], "from": [.95, .05]}]}], "调亮，裁成 16:9，右上角加箭头指着门")
    assert now(tmp_path, i)[1]["now"] == 0 and len(r["lines"]) == 3
    edit.step(tmp_path, i, {"do": "many", "steps": r["steps"], "say": r["say"]}, by="model")
    s, m = state(tmp_path, i), now(tmp_path, i)[1]
    assert s == r["state"] and m["now"] == 1 and m["steps"][0]["by"] == "model", "what he saw is what he gets, in one step"
    q = s["layers"][0]
    assert abs(s["crop"][2] / s["crop"][3] - 16 / 9) < .01 and q["y1"] < 100 and .78 * 1600 <= q["x2"] <= .92 * 1600 and .2 * 1000 <= q["y2"] <= .5 * 1000


def test_places_in_pixels_are_sent_back_and_never_guessed(tmp_path):
    bad = {"steps": [{"do": "hide", "at": [300, 80, 260, 70]}]}
    _, r, said = asked(tmp_path, [bad, {"steps": [{"do": "hide", "at": [.3, .08, .26, .07]}]}])
    assert "between 0 and 1" in said[1]
    q = r["state"]["layers"][0]
    assert q["x"] < .3 * 1600 and q["x"] + q["w"] > .56 * 1600 and q["y"] < 80 and q["y"] + q["h"] > 150 and "全盖住" in r["note"], "covered with a margin, and he is asked to look"
    with pytest.raises(edit.EditError):
        asked(tmp_path, [bad, bad])


def test_a_model_without_eyes_does_not_say_where_things_are(tmp_path):
    i, r, _ = asked(tmp_path, [{"steps": [{"do": "hide", "at": [.3, .08, .26, .07]}]}], "把牌子上的名字打码", seen=False)
    assert r["steps"] is None and "看不到图片" in r["note"]
    _, r, _ = asked(tmp_path, [{"steps": [{"do": "hide", "at": [0, 0, 1, 1]}]}], "把这里打码", seen=False, area=[480, 80, 416, 70])
    q = r["state"]["layers"][0]
    assert (round(q["x"]), round(q["y"]), round(q["w"]), round(q["h"])) == (480, 80, 416, 70), "the marked place, not the one the model made up"
    _, r, _ = asked(tmp_path, [{"steps": [{"do": "light", "light": 20}, {"do": "mark", "shape": "box", "at": [.1, .1, .1, .1]}]}], "调亮一点，把门框出来", seen=False)
    assert [y["do"] for y in r["steps"]] == ["adjust"] and "只做了一部分" in r["note"]


def test_one_question_and_what_cannot_be_done(tmp_path):
    _, r, _ = asked(tmp_path, [{"ask": "整张调亮，还是只调门后面？", "choices": ["整张", "门后面"]}])
    assert r["ask"] and r["choices"] == ["整张", "门后面"]
    _, r, said = asked(tmp_path, [{"steps": [{"do": "light", "light": 20}]}], answer="整张")
    assert "整张" in said[0] and r["steps"]
    _, r, _ = asked(tmp_path, [{"cannot": "把人换到别的地方"}])
    assert r["steps"] is None and "做不到" in r["note"]


def test_a_thing_that_is_there_can_be_changed_and_a_strange_one_not(tmp_path):
    t = {"kind": "text", "id": "abcd", "x": 100, "y": 100, "size": 40, "text": "门"}
    _, r, said = asked(tmp_path, [{"steps": [{"do": "change", "id": "abcd", "set": {"color": "#1F5FAE", "src": "x", "text": "大门"}}, {"do": "delete", "ids": ["zzzz"]}]}], layers=[t], ids=["abcd"])
    q = r["state"]["layers"][0]
    assert q["color"] == "#1F5FAE" and q["text"] == "大门" and "src" not in q and "(SELECTED)" in said[0] and len(r["steps"]) == 1


def test_the_model_gets_the_picture_without_what_is_hidden(tmp_path):
    import base64
    i, do = opened(tmp_path, P.blob(named("王小明 工号 A7310")))
    do({"do": "add", "layer": {**HIDE, "how": "cover", "color": "#00FF00"}})
    got = []
    A.say(now(tmp_path, i)[0], {"wish": "亮一点"}, lambda p, u: (got.append(u) or {"steps": [{"do": "light", "light": 10}]}, True))
    a = np.asarray(Image.open(io.BytesIO(base64.b64decode(got[0].split(",")[1]))).convert("RGB")).astype(int)
    assert np.abs(a[45:72, 246:440] - (0, 255, 0)).max() < 12
