"""Helpers for the edit scenarios: make a deck, send a follow-up, read pages, judge by render."""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deck_engine import engine
from deck_engine.studio import same
from deck_engine.studio.work import desk, router
from tests.scenarios_edits import papers, standin


def live() -> bool:
    return standin.live()


def app_client(tmp_path, monkeypatch) -> TestClient:
    class Now:
        def submit(self, fn):
            fn()

    app = FastAPI()
    app.include_router(same.build(lambda: tmp_path, Now(), None, Path(same.__file__).parent / "static"))
    app.include_router(router.build(lambda: tmp_path, Now(), None))
    if live():
        from deck_engine.studio.cases import ai
        ok, why = ai.ready()
        if not ok:
            raise RuntimeError(f"DECK_SCENARIO_LIVE=1 but no model is ready: {why}")
    else:
        monkeypatch.setattr(same.ai, "ready", lambda: (True, "ascend"))
        monkeypatch.setattr("deck_engine.studio.kb_fill.ask", standin.ask)
        monkeypatch.setattr(desk, "ready", lambda: True)
    c = TestClient(app)
    c.store = tmp_path
    return c


def done(c, r):
    j = {"state": "running"}
    # live generation of E3 / E7 is slower than the stand-in; 40s was cutting those jobs off
    loops = 12000 if live() else 2400
    for _ in range(loops):
        j = c.get(f"/api/work/jobs/{r.json()['job']}").json()
        if j["state"] != "running":
            break
        time.sleep(0.05)
    assert j["state"] == "done", j
    return j["result"]


def start_chat(c, paper: str, name: str = "周报.md"):
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    f = c.post(f"/api/same/projects/{pid}/files?filename={name}", content=paper.encode()).json()["added"][0]
    return pid, cid, f["id"]


def make_deck(c, paper: str = papers.PORT):
    pid, cid, fid = start_chat(c, paper)
    base = f"/api/work/projects/{pid}"
    plan = done(c, c.post(f"{base}/chats/{cid}/say", json={"text": "帮我弄个ppt", "files": [fid]}))
    out = done(c, c.post(f"{base}/chats/{cid}/go", json={"message": plan["id"], "change": {"answers": [{"q": "给谁看？", "a": "主管"}]}}))
    return pid, cid, out["run"], base


def say(c, base, cid, text, files=()):
    return done(c, c.post(f"{base}/chats/{cid}/say", json={"text": text, "files": list(files)}))


def add_file(c, pid, name, blob: bytes):
    return c.post(f"/api/same/projects/{pid}/files?filename={name}", content=blob).json()["added"][0]


def pages_of(store: Path, pid: str, rid: str) -> dict:
    p = store / "same" / "projects" / pid / "runs" / rid / "pages.json"
    return json.loads(p.read_text("utf-8")) if p.is_file() else {}


def run_of(store: Path, pid: str, rid: str) -> dict:
    return json.loads((store / "same" / "projects" / pid / "runs" / rid / "run.json").read_text("utf-8"))


def page_text(g: dict) -> str:
    return json.dumps(g, ensure_ascii=False)


def render_text(g: dict) -> str:
    """Words on every fitted slide, cover included."""
    from deck_engine.studio import pagewise
    spec = pagewise.build_spec(g["pages"], g["plan"], g["lang"], g["style"], g["seed"], g.get("source") or "")
    rep = engine.preview(spec, shots=[])["report"]
    bits = [json.dumps(g.get("plan") or {}, ensure_ascii=False)]
    for p in g.get("pages") or []:
        bits.append(str(p.get("notes") or ""))
        bits.append(json.dumps({k: p.get(k) for k in ("title", "subtitle", "message", "takeaway", "blocks")}, ensure_ascii=False))
    for p in rep.get("page_text") or []:
        words = p.get("text") if isinstance(p, dict) else p
        bits.append(" ".join(words) if isinstance(words, list) else str(words or ""))
        if isinstance(p, dict):
            bits.append(str(p.get("notes") or ""))
    return "\n".join(bits)


def said_strings(g: dict) -> list[str]:
    """Every content string long enough that a mid-sentence cut would show."""
    out = []

    def walk(x):
        if isinstance(x, str) and len(x.strip()) >= 8:
            out.append(x.strip())
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(g.get("pages") or [])
    return out


def assert_kept_full(before: dict, after: dict) -> None:
    """Original sentences stay whole. A prefix cut is a fail."""
    blob = page_text(after) + "\n" + render_text(after)
    for s in said_strings(before):
        if s.endswith("（续）"):
            continue
        assert s in blob, f"truncated or lost: {s!r}"


def last_desk(c, base, cid) -> dict:
    msgs = c.get(f"{base}/chats/{cid}").json()["chat"]["messages"]
    return next(m for m in reversed(msgs) if m.get("role") == "desk")


def preview_fails(g: dict) -> list[dict]:
    """Governance fails on the fitted pages. The old quality score is not used."""
    from deck_engine.studio import pagewise
    spec = pagewise.build_spec(g["pages"], g["plan"], g["lang"], g["style"], g["seed"], g.get("source") or "")
    rep = engine.preview(spec, shots=[])["report"]
    bad = []
    texts = {p.get("slide"): p for p in (rep.get("page_text") or [])}
    for i, s in enumerate(rep.get("slides") or [], 1):
        for x in s.get("issues") or []:
            if x.get("severity") == "fail" and x.get("rule") in ("overflow", "offslide", "out_of_bounds", "min_font", "empty_block", "shrunk"):
                bad.append({"slide": i, **x})
        raw = texts.get(i) or texts.get(s.get("i"))
        words = raw.get("text") if isinstance(raw, dict) else ""
        line = " ".join(words) if isinstance(words, list) else str(words or "")
        if not line.strip() and not (s.get("title") or "").strip():
            bad.append({"slide": i, "rule": "empty", "msg": "empty page"})
    return bad


def shot_pages(g: dict, dest: Path, prefix: str) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    from deck_engine.studio import pagewise
    spec = pagewise.build_spec(g["pages"], g["plan"], g["lang"], g["style"], g["seed"], g.get("source") or "")
    n = len(spec["slides"])
    pics = engine.preview(spec, shots=list(range(n)), width=960).get("images") or {}
    out = []
    for i, blob in pics.items():
        raw = blob.split(",", 1)[-1] if isinstance(blob, str) else blob
        import base64
        data = base64.b64decode(raw) if isinstance(raw, str) else raw
        p = dest / f"{prefix}-{int(i) + 1:02d}.jpg"
        p.write_bytes(data)
        out.append(p)
    return out


def invented_pptx() -> bytes:
    """A one-slide deck of last year's figures, invented."""
    from pptx import Presentation
    from pptx.util import Emu, Pt
    p = Presentation()
    p.slide_width, p.slide_height = Emu(12192000), Emu(6858000)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "青石港务 2025 年报"
    box = s.shapes.add_textbox(Emu(800000), Emu(1800000), Emu(10000000), Emu(3000000))
    tf = box.text_frame
    tf.text = "收入 820 万元"
    tf.paragraphs[0].font.size = Pt(28)
    q = tf.add_paragraph()
    q.text = "完成装卸 1,640 单"
    q.font.size = Pt(24)
    buf = io.BytesIO()
    p.save(buf)
    return buf.getvalue()


def png_bytes(color=(40, 90, 140)) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (640, 360), color)
    ImageDraw.Draw(im).rectangle((40, 40, 600, 320), outline=(255, 255, 255), width=6)
    ImageDraw.Draw(im).text((80, 150), "Qingshi night shift board", fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def figures_in(text: str) -> set[str]:
    import re
    return set(re.findall(r"\d+(?:\.\d+)?%?", text.replace(",", "")))
