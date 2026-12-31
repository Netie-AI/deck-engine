"""Run one generation scenario on the front-page path and measure the deck that came out."""
from __future__ import annotations

import json
import re
from pathlib import Path

from deck_engine.studio import same
from deck_engine.studio.work import brief as B
from deck_engine.studio.work import desk

from .standin import Writer, live, see_picture

CJK = re.compile(r"[\u3400-\u9fff]")
MARK = re.compile(r"==|\*\*")
FORM_SIG = re.compile(r"[^a-z0-9:+|-]+")


def patch_model(monkeypatch, writer: Writer | None = None) -> Writer | None:
    """CI: stand-in. Live: leave the real provider alone."""
    if live():
        return None
    w = writer or Writer()
    monkeypatch.setattr(same.ai, "ready", lambda: (True, "stand-in"))
    monkeypatch.setattr("deck_engine.studio.cases.ai.ready", lambda: (True, "stand-in"))
    monkeypatch.setattr("deck_engine.studio.model.available", lambda *_a, **_k: True)
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", w)
    monkeypatch.setattr("deck_engine.studio.model.see", see_picture)
    monkeypatch.setattr("deck_engine.studio.provider.see", see_picture)
    return w


def new_store(tmp_path: Path, monkeypatch) -> Path:
    store = tmp_path / "store"
    store.mkdir()
    monkeypatch.setenv("DECK_STUDIO_STORE", str(store))
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    return store


def add_text(store: Path, pid: str, name: str, text: str) -> dict:
    tmp = store / name
    tmp.write_text(text, encoding="utf-8")
    try:
        return same.add_file(store, pid, name, tmp)["added"][0]
    finally:
        tmp.unlink(missing_ok=True)


def add_bytes(store: Path, pid: str, name: str, blob: bytes) -> dict:
    tmp = store / name
    tmp.write_bytes(blob)
    try:
        return same.add_file(store, pid, name, tmp)["added"][0]
    finally:
        tmp.unlink(missing_ok=True)


def make_deck(store: Path, request: str, files: list[tuple[str, str | bytes]], *,
              lang: str = "zh", change: dict | None = None, seed: int | None = 7) -> dict:
    """Plan card + go, same as a person on the front page. Returns run, spec, report, brief."""
    pid = desk.new_project(store, request[:40] or "scenario", request[:200])
    chat = desk.new_chat(store, pid)
    cid = chat["cid"]
    fids = []
    for name, body in files:
        if isinstance(body, bytes):
            fids.append(add_bytes(store, pid, name, body)["id"])
        else:
            fids.append(add_text(store, pid, name, body)["id"])
    plan = desk.send(store, pid, cid, request, fids)
    brief = (plan.get("brief") or {}) if isinstance(plan, dict) else {}
    ch = {**(change or {})}
    if seed is not None:
        ch.setdefault("seed", seed)
    answers = [{"q": q.get("q"), "a": (q.get("options") or ["主管"])[0]} for q in brief.get("questions") or [] if q.get("q")]
    if answers:
        ch.setdefault("answers", answers[:3])
    try:
        out = desk.go(store, pid, cid, plan["id"], ch)
    except Exception as e:
        import traceback
        runs = sorted((store / "same" / "projects" / pid / "runs").glob("*"), key=lambda p: p.stat().st_mtime)
        if runs and (runs[-1] / "spec.json").is_file():
            rid = runs[-1].name
            rd = runs[-1]
            spec = json.loads((rd / "spec.json").read_text("utf-8"))
            run = json.loads((rd / "run.json").read_text("utf-8")) if (rd / "run.json").is_file() else {}
            pages = json.loads((rd / "pages.json").read_text("utf-8")) if (rd / "pages.json").is_file() else {}
            return {"ok": False, "pid": pid, "cid": cid, "rid": rid, "brief": brief, "plan": plan,
                    "spec": spec, "run": run, "pages": pages, "report": run.get("report") or {},
                    "dir": rd, "out": {"run": rid}, "error": f"{type(e).__name__}: {e}",
                    "go_error": f"{type(e).__name__}: {e}"}
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc(),
                "brief": brief, "plan": plan, "pid": pid, "cid": cid}
    rid = out.get("run")
    rd = store / "same" / "projects" / pid / "runs" / rid
    spec = json.loads((rd / "spec.json").read_text("utf-8")) if (rd / "spec.json").is_file() else {}
    run = json.loads((rd / "run.json").read_text("utf-8")) if (rd / "run.json").is_file() else {}
    pages = json.loads((rd / "pages.json").read_text("utf-8")) if (rd / "pages.json").is_file() else {}
    return {"ok": True, "pid": pid, "cid": cid, "rid": rid, "brief": brief, "plan": plan,
            "spec": spec, "run": run, "pages": pages, "report": run.get("report") or {},
            "dir": rd, "out": out}


def slide_text(slide: dict) -> str:
    bits = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("src", "uri", "licence", "icon", "layout", "type", "chart", "diagram"):
                    continue
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str):
            bits.append(o)
        elif isinstance(o, (int, float)) and not isinstance(o, bool):
            bits.append(str(o))

    walk(slide)
    return "".join(bits)


def cjk_count(text: str) -> int:
    return len(CJK.findall(text or ""))


def content_slides(spec: dict) -> list[dict]:
    skip = {"cover", "agenda", "section", "closing", "statement", "quote"}
    slides = list(spec.get("slides") or [])
    if slides:
        slides = slides[1:]
    return [s for s in slides if s.get("layout") not in skip]


def form_sig(slide: dict) -> str:
    if slide.get("layout") == "canvas":
        roles = [str(b.get("role") or b.get("type") or "box") for b in slide.get("boxes") or []]
        return "canvas:" + "|".join(roles[:8])
    blocks = slide.get("blocks") or []
    parts = [f"{b.get('type')}:{b.get('chart') or b.get('diagram') or b.get('style') or ''}" for b in blocks]
    return f"{slide.get('layout') or 'auto'}|" + "|".join(parts)


def unique_ratio(ids: list[str]) -> float:
    ids = [x for x in ids if x]
    return (len(set(ids)) / len(ids)) if ids else 0.0


def near_duplicates(spec: dict) -> list[tuple[int, int]]:
    slides = content_slides(spec)
    hits = []
    for i in range(len(slides)):
        for j in range(i + 1, len(slides)):
            a, b = form_sig(slides[i]), form_sig(slides[j])
            ta, tb = slide_text(slides[i]), slide_text(slides[j])
            same_form = a == b
            overlap = len(set(ta) & set(tb)) / max(1, len(set(ta) | set(tb)))
            if same_form and overlap >= 0.72:
                hits.append((i, j))
    return hits


def leftover_marks(spec: dict) -> list[str]:
    found = []
    for i, s in enumerate(spec.get("slides") or [], 1):
        t = slide_text(s)
        if MARK.search(t):
            found.append(f"p{i}:{MARK.search(t).group(0)}")
    return found


def images_of(spec: dict) -> list[dict]:
    out = []
    for s in spec.get("slides") or []:
        img = s.get("image")
        if isinstance(img, dict):
            out.append(img)
        for b in s.get("blocks") or []:
            if b.get("type") == "image" or b.get("src"):
                out.append(b)
        for b in s.get("boxes") or []:
            if isinstance(b.get("image"), dict) or b.get("role") in ("picture", "photo"):
                out.append(b.get("image") or b)
    return out


def render_pngs(spec: dict, out: Path) -> list[Path]:
    from deck_engine import engine
    out.mkdir(parents=True, exist_ok=True)
    engine.render(spec, formats=("png",), out_dir=out)
    shots = sorted((out / "slides").glob("*.png")) or [p for p in sorted(out.glob("*.png")) if p.name != "contact.png"]
    return shots


def look_report(spec: dict) -> dict:
    slides = content_slides(spec)
    sigs = [form_sig(s) for s in slides]
    layouts = [str(s.get("layout") or "auto") for s in slides]
    chars = [cjk_count(slide_text(s)) for s in slides]
    kpi_first = [bool((s.get("blocks") or [{}])[0].get("type") == "kpis") for s in slides]
    return {
        "pages": len(spec.get("slides") or []),
        "content": len(slides),
        "unique_ratio": round(unique_ratio(layouts), 3),
        "form_unique_ratio": round(unique_ratio(sigs), 3),
        "layouts": layouts,
        "kpi_first": kpi_first,
        "sigs": sigs,
        "chars": chars,
        "near": near_duplicates(spec),
        "marks": leftover_marks(spec),
        "images": len(images_of(spec)),
        "pack": (spec.get("style") or {}).get("pack"),
        "dense": (spec.get("style") or {}).get("density"),
    }


def brief_of(text: str, files: list[dict], store: Path) -> dict:
    return B.rules(text, files, [], store)
