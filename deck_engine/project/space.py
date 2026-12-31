"""Project space operations: dump papers, index, ask, map. Studio and the CLI share this."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import ask as ASK
from . import mapout, ontology, read, store
from .shared_memory import remember, store_root

MENTION = re.compile(r"@([^\s@]{1,40})")
DUMP = re.compile(r"^(看这些资料|看看这些|这些资料|dump|here are the files)?[\s.。!！]*$", re.I)
PPTX = re.compile(r"\.pptx$", re.I)


def create(store_dir: Path, name: str, about: str = "") -> dict:
    return store.create(store_dir, name, about)


def list_projects(store_dir: Path) -> list[dict]:
    return store.list_projects(store_dir)


def rename(store_dir: Path, pid: str, name: str, about: str | None = None) -> dict:
    return store.rename(store_dir, pid, name, about)


def delete(store_dir: Path, pid: str) -> None:
    store.delete(store_dir, pid)


def add_file(store_dir: Path, pid: str, name: str, blob: bytes, reader=None) -> dict:
    item = store.add_bytes(store_dir, pid, name, blob)
    d, rec = store.load(store_dir, pid)
    build(store_dir, pid, reader=reader)
    rec = store.load(store_dir, pid)[1]
    item["offer"] = offer_of(rec, [item])
    return item


def drop_file(store_dir: Path, pid: str, fid: str, reader=None) -> dict:
    rec = store.drop_file(store_dir, pid, fid)
    build(store_dir, pid, reader=reader)
    return rec


def _rows(d: Path, rec: dict, reader=None) -> list[dict]:
    files = []
    for item in rec.get("files") or []:
        path = store.file_path(d, item)
        blob = path.read_bytes()
        try:
            rows = read.rows_of(item["name"], blob, reader)
        except Exception:
            try:
                rows = [{"loc": "file", "text": blob.decode("utf-8", "replace")[:2000]}]
            except Exception:
                rows = []
        (d / "files" / f"{item['id']}.txt").write_text("\n".join(r["text"] for r in rows), "utf-8")
        files.append({"id": item["id"], "name": item["name"], "rows": rows})
    return files


def build(store_dir: Path, pid: str, ask=None, reader=None) -> dict:
    d, rec = store.load(store_dir, pid)
    files = _rows(d, rec, reader)
    onto = ontology.build(files, ask=ask, was=store.read_onto(d))
    onto["name"] = rec.get("name")
    onto["about"] = rec.get("about")
    onto["at"] = time.time()
    onto["decks"] = _decks_of(d, rec.get("files") or [])
    store.write_index(d, onto)
    _remember_index(d, rec, onto)
    return onto


def index_folder(folder: Path, files: list[dict] | None = None, ask=None, reader=None) -> dict:
    """Index an existing studio project folder (same/projects/<id>) in place."""
    folder = Path(folder)
    rec = store._read(folder / "project.json", {}) or {}
    items = files
    if items is None:
        items = []
        for f in rec.get("files") or []:
            items.append(f)
    packed = []
    for item in items:
        fid, name = item["id"], item["name"]
        txt = folder / "files" / f"{fid}.txt"
        hits = [p for p in (folder / "files").glob(f"{fid}.*") if p.suffix.lower() not in (".txt", ".orig")]
        rows = []
        if hits:
            try:
                rows = read.rows_of(name, hits[0].read_bytes(), reader)
            except Exception:
                rows = []
        if not rows and txt.is_file():
            rows = [{"loc": f"p {i}", "text": line} for i, line in enumerate(txt.read_text("utf-8").splitlines(), 1) if line.strip()]
        packed.append({"id": fid, "name": name, "rows": rows})
    onto = ontology.build(packed, ask=ask, was=store.read_onto(folder))
    onto["name"] = rec.get("name")
    onto["about"] = rec.get("about")
    onto["at"] = time.time()
    onto["decks"] = _decks_of(folder, items)
    store.write_index(folder, onto)
    _remember_index(folder, rec, onto)
    return onto


def _decks_of(folder: Path, items: list[dict]) -> list[dict]:
    out = []
    for item in items:
        name = item.get("name") or ""
        hits = [p for p in (folder / "files").glob(f"{item['id']}.*") if p.suffix.lower() not in (".txt", ".orig")]
        if not hits:
            continue
        try:
            got = read.structure_of(name, hits[0].read_bytes())
        except Exception:
            got = None
        if got:
            out.append(got)
    return out


def _remember_index(folder: Path, rec: dict, onto: dict) -> None:
    """Write facts and finished-file structure into project memory through open(store)."""
    root = store_root(folder)
    pid = folder.name
    for deck in onto.get("decks") or []:
        titles = "; ".join(t for t in (deck.get("titles") or []) if t)[:280]
        remember(root, f"{deck.get('file')}: {deck.get('pages')} pages: {titles}", pid, typ="style")
    for fact in (onto.get("facts") or [])[:24]:
        line = f"{fact.get('name')} {fact.get('loc')}: {fact.get('quote') or fact.get('text')}"
        remember(root, line[:400], pid, typ="fact")


def load_onto(folder: Path) -> dict:
    return store.read_onto(folder)


def ask(folder: Path, query: str, asker=None, project_id: str | None = None, lang: str = "en",
        store_dir: Path | None = None) -> dict:
    onto = store.read_onto(folder)
    if not onto.get("facts"):
        onto = index_folder(folder, ask=asker)
    root = Path(store_dir) if store_dir else store_root(folder)
    return ASK.answer(onto, query, ask=asker, project_id=project_id or folder.name, lang=lang, store=root)


def make_map(folder: Path, out: Path, title: str = "", lang: str = "en", look: dict | None = None, render: bool = True) -> dict:
    onto = store.read_onto(folder)
    if not onto.get("facts"):
        onto = index_folder(folder)
    rec = store._read(folder / "project.json", {}) or {}
    title = title or rec.get("name") or "Project map"
    lang = lang or ("zh" if re.search(r"[\u4e00-\u9fff]", title + (rec.get("about") or "")) else "en")
    look = look or rec.get("style") or rec.get("look") or {}
    return mapout.write_map(onto, Path(out), title, lang, look=look, render=render)


def take_mention(text: str, projects: list[dict]) -> tuple[str, str]:
    """Return (project id or '', text without the @name). Longest project name wins, so @Harbour sales works."""
    raw = text or ""
    at = raw.find("@")
    if at < 0:
        return "", text
    rest = raw[at + 1:]
    ranked = sorted((p for p in projects if str(p.get("name") or "").strip()), key=lambda p: -len(str(p.get("name") or "")))
    hit = None
    used = 0
    low = rest.lower()
    for p in ranked:
        name = str(p.get("name") or "").strip()
        nlow = name.lower()
        if low == nlow or low.startswith(nlow) and (len(low) == len(nlow) or low[len(nlow)] in " \t,，:：?？!！"):
            hit, used = p, len(name)
            break
    if not hit:
        m = MENTION.search(raw)
        if not m:
            return "", text
        want = m.group(1).strip().lower()
        hit = next((p for p in ranked if str(p.get("name") or "").lower() == want), None)
        if not hit:
            hit = next((p for p in ranked if str(p.get("name") or "").lower().startswith(want) or want in str(p.get("name") or "").lower()), None)
        if not hit:
            return "", text
        clean = (raw[:m.start()] + raw[m.end():]).strip()
        return hit["id"], clean or text
    clean = (raw[:at] + rest[used:]).strip()
    return hit["id"], clean or text


def offer_of(rec: dict, added: list[dict] | None = None) -> dict:
    files = added or rec.get("files") or []
    decks = [f["name"] for f in files if PPTX.search(f.get("name") or "")]
    fresh = not (rec.get("about") or "").strip()
    questions = []
    if fresh:
        questions.append({"q": "这些资料是做什么用的？", "q_en": "What are these documents for?",
                          "options": ["汇报进展", "对齐行动", "给客户看", "自己备忘"],
                          "options_en": ["progress review", "align actions", "for a customer", "my own notes"]})
        questions.append({"q": "想做成哪份旧胶片或格式的样子？", "q_en": "Which past deck or format should this follow?",
                          "options": ["项目里已有的胶片", "一份新的两页行动图", "先不做成文件"],
                          "options_en": ["a deck already in the project", "a new two-page action map", "do not make a file yet"]})
    for name in decks:
        questions.append({"q": f"刚放进了演示「{name}」。照着它做，还是改进它？",
                          "q_en": f"A presentation named {name} was added. Make slides like it, or improve it?",
                          "options": [f"照着 {name} 做胶片", f"改进 {name}", "只当作资料"],
                          "options_en": [f"make slides like {name}", f"improve {name}", "keep as papers only"]})
    return {"fresh": fresh, "decks": decks, "questions": questions[:3]}


def is_dump(text: str) -> bool:
    t = (text or "").strip()
    return (not t) or bool(DUMP.match(t))


def dump_brief(rec: dict, files: list[dict], lang: str = "zh") -> dict:
    offer = offer_of(rec, files)
    qs = []
    for q in offer["questions"]:
        qs.append({"q": q["q"] if lang == "zh" else q["q_en"],
                   "options": q["options"] if lang == "zh" else (q.get("options_en") or q["options"])})
    title = rec.get("name") or ("项目" if lang == "zh" else "Project")
    request = "把资料收成两页行动图和一张跟踪表" if lang == "zh" else "Turn the papers into a two-page action map and a tracking sheet"
    return {"make": "deck", "title": title, "about": rec.get("about") or "", "request": request,
            "kind": "", "way": "new", "sample": "", "project": rec.get("id") or "", "why": "", "lang": lang,
            "questions": qs, "dump": True, "map": True, "pages": 2}


def demo(out: Path, store_dir: Path | None = None, render: bool = True) -> dict:
    """Invented harbour papers in, ontology, a cited answer, a two-page map and a workbook out."""
    root = Path(__file__).resolve().parents[2] / "examples" / "project-space"
    store_dir = Path(store_dir or (Path(out) / "store"))
    rec = create(store_dir, "Harbour sales", "Fictional harbour devices: weekly notes, minutes, pipeline.")
    pid = rec["id"]
    for name in ("harbour-notes.md", "harbour-minutes.md", "harbour-pipeline.csv"):
        add_file(store_dir, pid, name, (root / name).read_bytes())
    d, rec = store.load(store_dir, pid)
    onto = store.read_onto(d)
    asked = ask(d, "How many orders have no rollback plan?", lang="en")
    mapped = make_map(d, Path(out), title="Harbour sales: actions and tracking", lang="en", render=render)
    remember(store_dir, "Harbour sales reviews stay on two pages.", pid, typ="preference")
    summary = {"project": rec, "facts": len(onto.get("facts") or []), "links": len(onto.get("links") or []),
               "answer": asked, "map": mapped["files"], "report": mapped["report"]}
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "demo.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), "utf-8")
    return summary
