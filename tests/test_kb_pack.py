"""KB packs: de-identified, signed, versioned, delta updates. Decks made here; no company content."""
from __future__ import annotations

import functools
import http.server
import json
import shutil
import threading
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("cryptography")

from deck_engine.studio import kb, kb_extract, kb_pack  # noqa: E402


def _deck(path: Path, n: int, secret: str):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.core_properties.author = secret
    prs.core_properties.title = f"{secret} 转正答辩"
    for i in range(n):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        t = sl.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(8), Inches(0.8))
        t.text_frame.text = f"示例标题 {i + 1}: 收入增长12%"
        t.text_frame.paragraphs[0].runs[0].font.size = Pt(28)
        b = sl.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(5), Inches(2))
        b.text_frame.text = f"{secret} 的说明文字 {i}"
        b._element.nvSpPr.cNvPr.set("descr", f"alt text by {secret}")
        sl.notes_slide.notes_text_frame.text = f"notes: call {secret} on 91234567"
    prs.save(path)


@pytest.fixture()
def owner(tmp_path):
    src = tmp_path / "originals" / "张三 转正答辩.pptx"
    src.parent.mkdir()
    _deck(src, 3, "张三")
    kbdir = tmp_path / "kb"
    kb_extract.run([src], kbdir, chunk=5, render=False)
    for f in kbdir.glob("*/*/p*.json"):          # pictures need LibreOffice; a blank stand-in is enough here
        if not f.name.endswith(".text.json"):
            f.with_name(f.stem + ".blank.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    return tmp_path, kbdir


def test_pack_strips_names_and_installs(owner, monkeypatch):
    tmp, kbdir = owner
    out = tmp / "releases"
    rep = kb_pack.build(kbdir, out, key_file=tmp / "pack.key", log=lambda *_: None)
    assert rep["pages_shared"] == 3 and rep["signed"]
    rel = next(p for p in out.iterdir() if p.name[0].isdigit())
    blob = b""
    with zipfile.ZipFile(rel / f"kb-pack-{rep['version']}-full.zip") as z:
        for n in z.namelist():
            data = z.read(n)
            if n.endswith(".pptx"):
                import io
                with zipfile.ZipFile(io.BytesIO(data)) as d:
                    assert not [x for x in d.namelist() if "notesSlide" in x]
                    blob += b"".join(d.read(x) for x in d.namelist())
            else:
                blob += data
    assert "张三".encode() not in blob and b"91234567" not in blob and "转正答辩".encode() not in blob
    site = tmp / "site"
    kb_pack.publish(rel, site, log=lambda *_: None)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        user = tmp / "userA"
        monkeypatch.setenv("DECK_STUDIO_KB_DIR", str(user / "kb"))
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        r = kb_pack.update(url, user, log=lambda *_: None)
        assert r["changed"] and r["check"] == "signed" and r["pages"] == 3
        assert kb_pack.update(url, user, log=lambda *_: None)["changed"] is False
        cat = kb.local_catalog(user)
        assert len(cat) == 3 and all(c["editable"] for c in cat)
        spec = json.loads(next((user / "kb" / "shared").glob("*/p001.json")).read_text("utf-8"))
        dest = kb_extract.fill_native(user / "kb", spec, {"S1": "新标题"}, tmp / "f.pptx")
        assert dest.exists()
    finally:
        srv.shutdown()


def test_delta_and_pinned_key(owner, monkeypatch):
    tmp, kbdir = owner
    out = tmp / "releases"
    first = kb_pack.build(kbdir, out, key_file=tmp / "pack.key", log=lambda *_: None)
    extra = tmp / "originals" / "李四 项目汇报.pptx"
    _deck(extra, 2, "李四")
    kb_extract.run([extra], kbdir, chunk=5, render=False)
    for f in kbdir.glob("*/*/p*.json"):
        b = f.with_name(f.stem + ".blank.jpg")
        if not f.name.endswith(".text.json") and not b.exists():
            b.write_bytes(b"\xff\xd8\xff\xd9" + f.name.encode())
    second = kb_pack.build(kbdir, out, key_file=tmp / "pack.key", log=lambda *_: None)
    assert second["previous"] == first["version"] and second["delta_zip"]
    user = tmp / "userB"
    monkeypatch.setenv("DECK_STUDIO_KB_DIR", str(user / "kb"))
    kb_pack.import_zip(out / first["version"] / first["full_zip"], user, log=lambda *_: None)
    r = kb_pack.import_zip(out / second["version"] / second["delta_zip"], user, log=lambda *_: None)
    assert r["version"] == second["version"] and r["pages"] == 5
    other = tmp / "other"
    shutil.copytree(kbdir, other)
    rogue = kb_pack.build(other, tmp / "rogue", key_file=tmp / "rogue.key", log=lambda *_: None)
    with pytest.raises(ValueError, match="another key"):
        kb_pack.import_zip(tmp / "rogue" / rogue["version"] / rogue["full_zip"], user, log=lambda *_: None)


def test_site_health_prune_and_app_update(owner, monkeypatch, tmp_path):
    tmp, kbdir = owner
    out, site, key = tmp / "releases", tmp / "site", tmp / "pack.key"
    a = kb_pack.build(kbdir, out, key_file=key, log=lambda *_: None)
    kb_pack.publish(out / a["version"], site, log=lambda *_: None)
    b = kb_pack.build(kbdir, out, key_file=key, log=lambda *_: None)
    kb_pack.publish(out / b["version"], site, log=lambda *_: None)
    assert kb_pack.verify_site(site)["ok"]
    assert b["delta_zip"] and json.loads((out / b["version"] / "manifest.json").read_text())["objects"].keys() == \
        json.loads((out / a["version"] / "manifest.json").read_text())["objects"].keys()      # same KB, same objects
    victim = next((site / "objects").glob("*/*.json"))
    victim.write_bytes(b"{}")
    assert not kb_pack.verify_site(site)["ok"]
    assert kb_pack.prune(site, keep=1, log=lambda *_: None)["releases"] == [b["version"]]
    exe = tmp / "app" / "DeckStudio.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"old build")
    new = tmp / "DeckStudio-built.exe"
    new.write_bytes(b"new build")
    kb_pack.publish_app(new, site, key, "2026.12.16.0100", log=lambda *_: None)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        user = tmp / "userC"
        r = kb_pack.app_update(exe, "2026.12.15.0900", url, user, log=lambda *_: None)
        assert r["changed"] and exe.read_bytes() == b"new build"
        assert kb_pack.app_update(exe, "2026.12.16.0100", url, user, log=lambda *_: None)["changed"] is False
        assert not exe.with_name("DeckStudio.old.exe").exists()
    finally:
        srv.shutdown()


def test_gate_reads_charts_and_masters(tmp_path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    for who in ("王五客户", "通用"):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        cd = CategoryChartData()
        cd.categories = [who, "B"]
        cd.add_series("S", (1, 2))
        sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(4), Inches(3), cd)
    import copy
    box = prs.slides[0].shapes.add_textbox(0, 0, Inches(2), Inches(1))
    box.text_frame.text = "汇报人 王五"
    prs.slide_masters[0].shapes._spTree.append(copy.deepcopy(box._element))
    box._element.getparent().remove(box._element)
    src = tmp_path / "s.pptx"
    prs.save(src)
    rep: dict = {}
    kept = kb_pack.scrub_deck(src, [1, 2], tmp_path / "o.pptx", {}, kb_pack._deny_rx({"王五"}), rep)
    assert kept == [2] and rep["master_runs_cleared"] == 1
    blob = b"".join(zipfile.ZipFile(tmp_path / "o.pptx").read(n) for n in zipfile.ZipFile(tmp_path / "o.pptx").namelist())
    assert "王五".encode() not in blob


def test_alt_text_paths_on_layouts_go(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[6])
    lay = prs.slide_layouts[6].shapes._spTree
    import copy
    box = prs.slides[0].shapes.add_textbox(0, 0, 100, 100)
    el = copy.deepcopy(box._element)
    el.nvSpPr.cNvPr.set("descr", r"C:\Users\y00648172\AppData\x.jpg")
    el.nvSpPr.cNvPr.set("name", "Picture of 王五")
    lay.append(el)
    src = tmp_path / "s.pptx"
    prs.save(src)
    rep: dict = {}
    assert kb_pack.scrub_deck(src, [1], tmp_path / "o.pptx", {}, kb_pack._deny_rx({"王五"}), rep) == [1]
    z = zipfile.ZipFile(tmp_path / "o.pptx")
    blob = b"".join(z.read(n) for n in z.namelist())
    assert b"00648172" not in blob and "王五".encode() not in blob
    assert kb_pack.audit_file(tmp_path / "o.pptx", kb_pack._deny_rx({"王五"})) == []
