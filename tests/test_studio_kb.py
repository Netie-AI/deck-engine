"""KB toolbox: ranking, slot assignment, budget repairs and the editable fill. Fictional data, no network."""
import json
import tempfile
from pathlib import Path

from deck_engine.studio import kb

SPEC = {"id": "demo", "size": [1280, 720], "tone": "fictional", "slots": [
    {"id": "S1", "role": "title", "box": [0.05, 0.05, 0.6, 0.12], "chars": 12, "size_pt": 24, "color": "#222222", "instruction": "t"},
    {"id": "S2", "role": "kpi", "box": [0.1, 0.3, 0.25, 0.4], "chars": 3, "size_pt": 28, "color": "#A83B33", "instruction": "k"},
    {"id": "S3", "role": "kpi", "box": [0.3, 0.3, 0.45, 0.4], "chars": 3, "size_pt": 28, "color": "#A83B33", "instruction": "k"},
    {"id": "S4", "role": "body", "box": [0.1, 0.5, 0.8, 0.56], "chars": 20, "size_pt": 12, "color": "#333333", "instruction": "b"}]}


def test_fit_and_rank():
    need = kb.need_of({"title": "x", "kpis": ["1", "2"], "bodies": ["b"]})
    assert kb.fit_score({"title": 1, "kpi": 2, "body": 1}, need) == 1.0
    assert kb.fit_score({"title": 1, "body": 1}, need) < 0.6          # both kpis missing
    ranked = kb.rank([{"id": "a", "archetype": "vs-comparison", "purpose": "before vs after", "counts": {"title": 1, "kpi": 2, "body": 1}},
                      {"id": "b", "archetype": "calendar-gantt", "purpose": "monthly plan", "counts": {"title": 1}}],
                     "before after comparison", need)
    assert ranked[0]["id"] == "a" and ranked[0]["score"] > ranked[1]["score"]


def test_assign_never_invents_a_figure():
    t = kb.assign(SPEC, {"title": "年度复盘 (示例)", "kpis": ["98%"], "bodies": ["流程打通：三步自动流转"]})
    assert t == {"S1": "年度复盘 (示例)", "S2": "98%", "S3": "", "S4": "流程打通：三步自动流转"}


def test_budget_report():
    bad = kb.budget_report(SPEC, {"S1": "这是一个明显超出字数预算的很长很长的页面标题"})
    assert bad and bad[0]["slot"] == "S1" and "shorten" in bad[0]["repair"]
    assert kb.budget_report(SPEC, {"S1": "年度复盘"}) == []


def test_fill_is_editable_pptx():
    from PIL import Image
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as t:
        bg = Path(t) / "bg.jpg"
        Image.new("RGB", (1280, 720), (250, 240, 238)).save(bg)
        out = kb.fill(bg, SPEC, {"S1": "年度复盘 (示例)", "S2": "98%", "S4": "流程打通"}, Path(t) / "x.pptx")
        p = Presentation(out)
        s = p.slides[0]
        names = [sh.name for sh in s.shapes]
        assert names[0] == "background (art)"
        assert "S3 kpi" not in names                      # empty kpi slot dropped, not filled
        texts = {sh.name: sh.text_frame.text for sh in s.shapes if sh.has_text_frame}
        assert texts == {"S1 title": "年度复盘 (示例)", "S2 kpi": "98%", "S4 body": "流程打通"}
        assert abs(p.slide_height / p.slide_width - 720 / 1280) < 0.001
        assert "S2 kpi: k" in s.notes_slide.notes_text_frame.text


def test_sync_pulls_only_what_changed_and_sends_the_token(tmp_path, monkeypatch):
    """kb sync: manifest since the last run, three pictures and the spec per page, token as a header only."""
    import json as _json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    from deck_engine.studio import kb
    seen = []

    class Hub(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            seen.append((u.path, q, self.headers.get("X-Hub-Token")))
            if u.path == "/api/sync":
                rows = [] if q.get("since") == "1000" else [{"kind": "template", "id": "j1", "n": 1, "mtime": 5,
                                                             "origin": {"owner": "01000354", "collection": "deck-engine"}}]
                body = _json.dumps({"now": 1000, "templates": rows}).encode()
            elif u.path == "/api/tplspec":
                body = _json.dumps({"id": "p001", "slots": [], "counts": {"title": 1}, "score": {"total": 88},
                                    "style": "dense", "archetype": "four-column-pillars"}).encode()
            elif u.path == "/api/tpl":
                body = b"\xff\xd8" + q["k"].encode()
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Hub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("DECK_STUDIO_KB_URL", f"http://127.0.0.1:{srv.server_address[1]}")
        monkeypatch.setenv("DECK_STUDIO_KB_TOKEN", "personal-token")
        monkeypatch.setenv("DECK_STUDIO_KB_DIR", str(tmp_path / "kb"))
        r = kb.sync(tmp_path, log=lambda *_: None)
        assert r["pages"] == 1
        d = tmp_path / "kb" / "hub" / "j1"
        assert {p.name for p in d.iterdir()} == {"p001.json", "p001.blank.jpg", "p001.slots.jpg", "p001.guide.jpg"}
        spec = _json.loads((d / "p001.json").read_text("utf-8"))
        assert spec["origin"]["owner"] == "01000354"           # who it came from travels with it
        assert all(t == "personal-token" for _, _, t in seen)  # header only
        assert all("personal-token" not in _json.dumps(q) for _, q, _ in seen)
        assert kb.sync(tmp_path, log=lambda *_: None)["pages"] == 0   # second run: nothing changed
        cat = kb.local_catalog(tmp_path)
        assert cat and cat[0]["ref"] == "local/hub/j1/p001" and cat[0]["quality"] == 88
    finally:
        srv.shutdown()


def test_local_catalog_reads_hub_tpl_pages_with_a_float_residue(tmp_path, monkeypatch):
    """Hub .tpl pages write residue as a share (float); the catalog crashed on them (18 Dec, 1390 pages)."""
    import json as _j
    d = tmp_path / "kb" / "all" / "t0001"
    d.mkdir(parents=True)
    (d / "p001.json").write_text(_j.dumps({"id": "x", "style": "dense", "residue": 0.12, "counts": {}, "slots": [],
                                           "labels": {}, "score": {"total": 70}, "origin": {}}), "utf-8")
    (d / "p001.blank.jpg").write_bytes(b"jpg")
    monkeypatch.delenv("DECK_STUDIO_KB_DIR", raising=False)
    cat = kb.local_catalog(tmp_path)
    assert len(cat) == 1 and cat[0]["pic_area"] == 0 and cat[0]["quality"] == 70
