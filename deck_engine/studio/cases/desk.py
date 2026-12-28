"""The desk: projects, kinds and what was learned, as plain files in the studio store on this computer.

STORE/cases/projects/<id>/  project.json, files/, digests/<name>.json, out/<n>/
STORE/cases/kinds/<id>/     kind.json (words and page names), template.pptx and old.json (the old deck and its values: they stay here)
STORE/cases/inbox/<id>/     files of a deck type that is being taught
STORE/cases/labels.json     names the person gave to lines the reader did not know, per kind
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import re
import secrets
import shutil
import threading
from pathlib import Path

from . import agree, ai, assets, compose, deck, exhibits, formats, needs, share, teach
from . import papers as P

LOCK = threading.RLock()
ID = re.compile(r"^[a-z0-9-]{4,40}$")
MAX_FILE = 200_000_000
MAX_FILES = 80


class DeskError(ValueError):
    pass


def _root(store: Path) -> Path:
    r = store / "cases"
    r.mkdir(parents=True, exist_ok=True)
    return r


def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, o) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(json.dumps(o, ensure_ascii=False, indent=1, default=str), "utf-8")
    t.replace(p)
    if p.name == "kind.json":
        from . import papers as P
        P._kind.cache_clear()


def safe(name: str) -> str:
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", Path(str(name).replace("\\", "/")).name).strip(" .")[-150:]
    if not n:
        raise DeskError("the file has no name")
    return n


# ------------------------------------------------------------------ kinds

def kinds(store: Path) -> list[dict]:
    out = []
    for k in P.kinds(store):
        t = k.get("template")
        out.append({"id": k["id"], "zh": k["zh"], "team": k.get("team") or "", "often": k.get("often") or "", "learned": bool(t), "status": k.get("status"), "version": k.get("version"),
                    "pages": len([p for p in t["pages"] if p["kind"] == "page"]) if t else len(k.get("pages") or []), "own_deck": bool(t) and (_root(store) / "kinds" / k["id"] / "template.pptx").is_file(),
                    "asks": [x["zh"] for x in k["fields"] if x.get("must")][:30], "papers": [r["zh"] for i, r in k["roles"].items() if i in papers_of(k)],
                    "class": k.get("class") or "type", "topic": k.get("topic") or "", "origin": k.get("origin") or "",
                    "en": k.get("en") or k["zh"]})
    return out


def papers_of(k: dict) -> list[str]:
    """Which papers a project of this kind needs, in the order that helps most."""
    need: dict[str, int] = {}
    for x in list(k["fields"]) + list(k["tables"]) + list(k["lists"]):
        if x.get("must") and x.get("wins"):
            need[x["wins"][0]] = need.get(x["wins"][0], 0) + (3 if "cols" in x else 1)
    return sorted((r for r in need if r in k["roles"] and r != "other"), key=lambda r: -need[r])


def kind(store: Path, kid: str) -> dict:
    k = json.loads(json.dumps(P.kind(kid, store)))
    names = (_read(_root(store) / "labels.json", {}) or {}).get(kid) or {}
    for f in k["fields"]:
        f["alias"] += [teach._alias(x) for x in names.get(f["id"]) or [] if teach._alias(x) not in f["alias"]]
    return k


def delete_kind(store: Path, kid: str) -> None:
    d = _root(store) / "kinds" / kid
    if not ID.match(kid) or not d.is_dir():
        raise DeskError("only deck types taught on this computer can be deleted")
    shutil.rmtree(d)


# ------------------------------------------------------------------ files

def _add(folder: Path, name: str, blob: bytes, k: dict) -> list[dict]:
    """One dropped file in: opened (zip, mail, old formats), read, kept. -> the digest of every file that came out; the first one
    carries "skipped": what inside it could not be opened and what to do."""
    P.CACHE = folder.parent.parent / "ocr"
    name = safe(name)
    if len(blob) > MAX_FILE:
        raise DeskError(f"{name}: over {MAX_FILE // 1_000_000} MB")
    try:
        got = formats.expand(name, blob)
    except formats.FormatError as e:
        raise DeskError(str(e)) from None
    bad = [ln for n, b in got if n == "__skipped__" for ln in b.decode().splitlines()]
    got = [(safe(n), b) for n, b in got if n != "__skipped__"]
    if len(list((folder / "files").glob("*"))) + len(got) > MAX_FILES:
        raise DeskError(f"at most {MAX_FILES} files here")
    out = []
    for n, b in got:
        try:
            dig = P.digest(k, n, b)             # read first: a file that cannot be read is not kept
        except P.PaperError as e:
            if len(got) == 1:
                raise
            bad.append(str(e))
            continue
        dig["stamp"] = _stamp(k, None)
        if n != name:
            dig["from"] = name
        (folder / "files").mkdir(parents=True, exist_ok=True)
        (folder / "files" / n).write_bytes(b)
        _keep(folder, dig)
        out.append(dig)
    if not out:
        raise DeskError("；".join(bad) or f"{name}：里面没有能读的文件")
    out[0]["skipped"] = bad
    return out


def _keep(folder: Path, dig: dict) -> None:
    """The digest beside the file; its pictures as files of their own."""
    for a in dig.get("assets") or []:
        b = a.pop("blob", None)
        if b:
            (folder / "assets").mkdir(parents=True, exist_ok=True)
            a["file"] = a["id"] + a["ext"]
            (folder / "assets" / a["file"]).write_bytes(b)
    _write(folder / "digests" / (dig["name"] + ".json"), dig)


def _stamp(k: dict, role: str | None) -> str:
    """Changes when what is read changes: not when a page of the deck gets another sentence."""
    how = json.dumps([k.get("detect"), *[k.get(x) for x in ("roles", "fields", "tables", "lists", "pairs")]], ensure_ascii=False, sort_keys=True)
    return f"r5 {k['id']} {hashlib.sha1(how.encode()).hexdigest()[:12]} {role or ''}"


def _digests(folder: Path, k: dict, roles: dict) -> list[dict]:
    """Every paper as this kind reads it. A digest made with an older kind, or by an older reader, is made again."""
    P.CACHE = folder.parent.parent / "ocr"
    out = []
    for f in sorted((folder / "files").glob("*")) if (folder / "files").is_dir() else []:
        d = _read(folder / "digests" / (f.name + ".json"))
        stamp = _stamp(k, roles.get(f.name))
        if not d or d.get("stamp") != stamp:
            src = (d or {}).get("from")
            d = P.digest(k, f.name, f.read_bytes(), roles.get(f.name))
            d["stamp"] = stamp
            if src:
                d["from"] = src
            _keep(folder, d)
        out.append(d)
    return out


def _assets(digs: list[dict]) -> list[dict]:
    """Every graph, picture and drawing once: the same one in two papers counts for the paper that says more about it."""
    out: list[dict] = []
    keep = {x["name"] for x in agree.versions(digs)[0]}
    for d in [x for x in digs if x["name"] in keep]:
        for a in d.get("assets") or []:
            a = dict(a, role=d["role"])
            same = next((x for x in out if a["kind"] == x["kind"] and (a["kind"] == "chart" and a["chart"] == x["chart"] or a.get("dh") and bin(int(a["dh"], 16) ^ int(x["dh"], 16)).count("1") <= 3)), None)
            if same is None:
                out.append(a)
            elif len(a["near"]) > len(same["near"]):
                out[out.index(same)] = a
    return out


def _load(folder: Path, got: list[dict]) -> list[dict]:
    """The pictures in memory, the drawings drawn. What cannot be drawn keeps its words and is said."""
    for a in got:
        if a.get("file") and (folder / "assets" / a["file"]).is_file():
            a["blob"] = (folder / "assets" / a["file"]).read_bytes()
    exhibits.draw_all(got, lambda n: (folder / "files" / n).read_bytes())
    return got


# ------------------------------------------------------------------ projects

def _pdir(store: Path, pid: str) -> Path:
    d = _root(store) / "projects" / pid
    if not ID.match(pid) or not (d / "project.json").is_file():
        raise DeskError("no such project")
    return d


def projects(store: Path) -> list[dict]:
    out = []
    for f in (_root(store) / "projects").glob("*/project.json"):
        p = _read(f)
        if p:
            out.append({"id": p["id"], "name": p["name"], "kind": p["kind"], "made": p["made"], "files": len(list((f.parent / "files").glob("*"))), "decks": len(p.get("decks") or [])})
    return sorted(out, key=lambda p: p["made"], reverse=True)


def new_project(store: Path, name: str, kid: str) -> dict:
    kind(store, kid)
    pid = secrets.token_hex(5)
    p = {"id": pid, "name": (name or "").strip()[:80] or "新项目", "kind": kid, "made": dt.datetime.now().isoformat(timespec="seconds"), "answers": {}, "names": {}, "roles": {}, "decks": []}
    _write(_root(store) / "projects" / pid / "project.json", p)
    return p


def change(store: Path, pid: str, **k) -> dict:
    with LOCK:
        d = _pdir(store, pid)
        p = _read(d / "project.json")
        for a, b in k.items():
            if a in ("answers", "names", "roles", "places", "told") and isinstance(b, dict):
                p[a] = {str(x)[:80]: str(y)[:2000] for x, y in {**p.get(a, {}), **b}.items() if y not in (None, "")}
            elif a == "name":
                p["name"] = str(b)[:80]
            elif a == "ban" and isinstance(b, list):        # words that must not stand on the deck
                p["ban"] = [str(x).strip()[:40] for x in b if str(x).strip()][:30]
            elif a == "deck":
                p["decks"] = (p.get("decks") or []) + [b]
        _write(d / "project.json", p)
        return p


def add_file(store: Path, pid: str, name: str, blob: bytes) -> dict:
    d = _pdir(store, pid)
    digs = _add(d, name, blob, kind(store, _read(d / "project.json")["kind"]))
    dig = digs[0]
    return {"name": dig["name"], "role": dig["role"], "fields": len(dig["fields"]), "tables": len(dig["tables"]), "note": dig["note"], "files": [x["name"] for x in digs], "skipped": dig["skipped"], "pictures": sum(len(x["assets"]) for x in digs)}


def answer(store: Path, pid: str, need: str, text: str, tool: str = "weknow") -> dict:
    """An answer pasted from the knowledge base or a colleague becomes a paper of its own, named after what it answers."""
    text = str(text).strip()
    if len(text) < 10:
        raise DeskError("回答太短")
    _, k, digs, s = facts(store, pid)
    zh = next((r["zh"] for r in needs.build(k, s, digs) if r["id"] == need), need)
    name = safe(f"{needs.TOOLS.get(tool, tool)} 回答 {zh}")[:90] + ".txt"
    got = add_file(store, pid, name, (f"回答来源：{needs.TOOLS.get(tool, tool)}\n问题：{zh}\n\n{text[:200000]}").encode())
    role = "kb" if "kb" in k["roles"] else "other"
    change(store, pid, roles={got["name"]: role})
    return dict(got, role=role)


def help_pack(store: Path, pid: str) -> str:
    v = view(store, pid)
    return needs.pack(v["project"]["name"], v["help"])


def drop_file(store: Path, pid: str, name: str) -> None:
    d = _pdir(store, pid)
    old = [d / "assets" / a["file"] for a in (_read(d / "digests" / (safe(name) + ".json")) or {}).get("assets") or [] if a.get("file")]
    for f in (d / "files" / safe(name), d / "digests" / (safe(name) + ".json"), *old):
        f.unlink(missing_ok=True)


def delete_project(store: Path, pid: str) -> None:
    shutil.rmtree(_pdir(store, pid))


def facts(store: Path, pid: str) -> tuple[dict, dict, list[dict], dict]:
    d = _pdir(store, pid)
    p = _read(d / "project.json")
    k = kind(store, p["kind"])
    digs = _digests(d, k, p["roles"])
    found = _read(d / "model.json", {}) or {}
    names = {x["name"] for x in digs}
    for fid, g in found.items():                # what the model found counts like a sentence of that paper
        if g["paper"] in names and P.typed(next((f["type"] for f in k["fields"] if f["id"] == fid), "text"), str(g["show"])):
            next(x for x in digs if x["name"] == g["paper"])["fields"].setdefault(fid, []).append(dict(g))
    return p, k, digs, agree.settle(k, digs, p["answers"])


def unknown_lines(k: dict, digs: list[dict]) -> list[dict]:
    """Labels in the papers the kind has no field for: the person says what they are once, and the tool knows it from then on."""
    out, seen = [], set()
    for d in digs:
        if d["role"] in ("deck", "photo"):
            continue
        taken = {tuple(r.get("cells") or []) for r in ()}
        skip = set()
        for t in teach._paper_tables(d):
            cells = [r["cells"] for r in t]
            if teach.header_of(k, cells) or not teach.is_kv([c + [""] * (max(map(len, cells)) - len(c)) for c in cells], lambda x: any(P.label_hit(x, f["alias"]) for f in k["fields"])):
                skip.add(t[0]["t"])
        for lab, val, r in teach.kv_lines(d["rows"], skip):
            key = P.norm(lab)
            if key in seen or tuple(r["cells"]) in taken or any(P.label_hit(lab, f["alias"]) for f in k["fields"]) or P.EMPTY.match(val) or any(P._head_of(t, [lab]) for t in k["tables"]) \
                    or any(re.search(h, lab, re.I) for x in k["lists"] for h in x["head"]):
                continue
            seen.add(key)
            out.append({"label": lab, "value": val[:80], "paper": d["name"], "type": teach.guess_type(val)})
    return out[:40]


def view(store: Path, pid: str) -> dict:
    p, k, digs, s = facts(store, pid)
    d = _pdir(store, pid)
    learned = k.get("template")
    fl = []
    for f in k["fields"]:
        g = s["fields"].get(f["id"])
        if g or f.get("must") or f.get("ask"):
            fl.append({"id": f["id"], "zh": f["zh"], "type": f["type"], "unit": f.get("unit") or "", "show": g["show"] if g else "", "state": g["state"] if g else "missing", "must": bool(f.get("must")),
                       "from": ("你填的" if g["role"] == "you" else f"{g['paper']}，{g['loc']}" + ("（AI 找到，请核对）" if g.get("how") == "model" else "")) if g else "", "clash": [{"show": c["show"], "from": f"{c['paper']}，{c['loc']}"} for c in (g or {}).get("clash") or []]})
    tl = [{"id": t["id"], "zh": t["zh"], "rows": len((s["tables"].get(t["id"]) or {}).get("rows") or []), "from": (s["tables"].get(t["id"]) or {}).get("paper") or "", "must": bool(t.get("must")), "ask": t.get("ask") or "",
           "head": [v or c for c, v in (s["tables"].get(t["id"]) or {"head": {}})["head"].items()], "sample": [[r.get(c, "") for c in s["tables"][t["id"]]["head"]] for r in s["tables"][t["id"]]["rows"][:4]] if t["id"] in s["tables"] else []} for t in k["tables"] if t.get("must") or t["id"] in s["tables"]]
    ll = [{"id": x["id"], "zh": x["zh"], "items": (s["lists"].get(x["id"]) or {}).get("items") or [], "must": bool(x.get("must"))} for x in k["lists"] if x.get("must") or x["id"] in s["lists"]]
    olds = []
    if learned:
        o = _read(_root(store) / "kinds" / k["id"] / "old.json", {}) or {}
        cust = (s["fields"].get("customer") or {}).get("show") or ""
        short = [n for n in o.get("names") or [] if re.fullmatch(r"[A-Z][A-Za-z0-9&]{1,11}", n) and n in str(((o.get("fields") or {}).get("customer") or {}).get("show") or "")]
        olds = [{"old": n, "new": p["names"].get(n) or cust} for n in short]
    ok, why = ai.ready()
    al = _assets(digs)
    pk = _pages(store, k)
    at = {a["id"]: pid for pid, xs in assets.place(pk, al, p.get("places")).items() for a in xs}
    pics = [{"id": a["id"], "kind": a["kind"], "title": a["title"] or a.get("head") or "", "from": exhibits.from_(a), "page": at.get(a["id"], "no"), "file": bool(a.get("file") or a["kind"] == "drawing"), "say": re.sub("==", "", exhibits.chart_block(a)[1]) if a["kind"] == "chart" else (a["near"] or [""])[0][:120]} for a in al]
    return {"pictures": pics, "pages": [{"id": x["id"], "zh": x["zh"]} for x in pk["pages"] if x["id"] != "cover"], "project": p, "kind": {"id": k["id"], "zh": k["zh"], "written": bool(k.get("written")), "learned": bool(learned), "own_deck": bool(learned) and (_root(store) / "kinds" / k["id"] / "template.pptx").is_file(), "note": k.get("note") or ""},
            "files": [{"name": x["name"], "role": x["role"], "role_zh": k["roles"].get(x["role"], {}).get("zh", x["role"]), "fields": len(x["fields"]), "tables": len(x["tables"]), "note": x.get("note") or "", "from": x.get("from") or "", "pictures": len([a for a in x.get("assets") or [] if a["kind"] != "lost"]), "empty": not x["rows"] and x["role"] != "photo" and not x.get("assets")} for x in digs],
            "roles": {i: r["zh"] for i, r in k["roles"].items()}, "need": [k["roles"][r]["zh"] for r in papers_of(k) if r not in {x["role"] for x in digs}], "fields": fl, "tables": tl, "lists": ll, "checks": s["checks"], "questions": s["questions"], "unknown": unknown_lines(k, digs),
            "help": needs.build(k, s, digs, next((x["report"].get("asks") or [] for x in reversed(p.get("decks") or []) if (x.get("report") or {}).get("asks")), [])),
            "names": olds, "photos": s["photos"], "ai": {"ready": ok, "why": why}, "templates": templates(store), "decks": [x for x in reversed(p.get("decks") or []) if (d / "out" / x["id"]).is_dir()]}


def _pages(store: Path, k: dict) -> dict:
    """The kind with the pages a picture can go to: a taught type has the pages of its own deck."""
    if not k.get("template") or k.get("as_base"):
        return k
    return dict(k, pages=share.pages_of(k, teach.own_words(k, _read(_root(store) / "kinds" / k["id"] / "old.json", {"fields": {}}), {"fields": {}}, {})))


def thumb(store: Path, pid: str, aid: str, render) -> bytes:
    """A small picture of one graph, photo or drawing for the page that places them."""
    from PIL import Image
    d = _pdir(store, pid)
    f = d / "assets" / f"{Path(aid).name}.thumb.jpg"
    if not f.is_file():
        a = next((dict(x, role=g["role"]) for q in sorted((d / "digests").glob("*.json")) for g in [_read(q) or {}] for x in g.get("assets") or [] if x["id"] == aid), None)
        if not a:
            raise FileNotFoundError(aid)
        if a.get("file"):               # a photo needs no browser: it does not wait behind a deck being made
            blob = (d / "assets" / a["file"]).read_bytes()
        elif a["kind"] == "chart":
            from ... import engine
            with render:
                blob = engine.render({"kind": "deck", "meta": {"title": "x", "lang": "zh"}, "style": {"pack": "hw-report", "density": "dense"}, "slides": [dict(exhibits.of_chart(a), source=exhibits.from_(a))]}, formats=("png",))["files"]["slides/01.png"]
        else:
            with render:
                blob = _load(d, [a])[0].get("blob")
        if not blob:
            raise FileNotFoundError(aid)
        im = Image.open(io.BytesIO(blob)).convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
        im.thumbnail((640, 420))
        f.parent.mkdir(parents=True, exist_ok=True)
        im.save(f, "JPEG", quality=82)
    return f.read_bytes()


def name_label(store: Path, pid: str, label: str, field: str) -> None:
    """The person said what a line is. It holds for every later project of this kind."""
    d = _pdir(store, pid)
    kid = _read(d / "project.json")["kind"]
    if field not in {f["id"] for f in kind(store, kid)["fields"]}:
        raise DeskError("no such fact")
    with LOCK:
        f = _root(store) / "labels.json"
        o = _read(f, {}) or {}
        have = o.setdefault(kid, {}).setdefault(field, [])
        if label not in have:
            have.append(label[:60])
        _write(f, o)


def ask_model(store: Path, pid: str) -> dict:
    ok, why = ai.ready()
    if not ok:
        raise DeskError(why)
    p, k, digs, s = facts(store, pid)
    miss = [f["id"] for f in k["fields"] if f["id"] not in s["fields"] and (f.get("ask") or f.get("must"))]
    got = ai.find_facts(k, [x for x in digs if x["role"] not in ("deck", "photo")], miss)
    d = _pdir(store, pid)
    _write(d / "model.json", {**(_read(d / "model.json", {}) or {}), **got})
    return {"asked": len(miss), "found": len(got)}


# ------------------------------------------------------------------ make

def make(store: Path, pid: str, style: str = "new", use_ai: bool = False, look: int | None = None, log=lambda x: None) -> dict:
    """style: "own" fills the team's own deck, "new" draws the pages with the engine, "kb" lets a model fill the company's redrawn pages."""
    d = _pdir(store, pid)
    p, k, digs, s = facts(store, pid)
    n = f"{len(p.get('decks') or []) + 1:02d}"
    made = None
    out = d / "out" / n
    out.mkdir(parents=True, exist_ok=True)
    log("整理图表和图片")
    al = _load(d, _assets(digs))
    name = safe(re.sub(r"[^\w\u4e00-\u9fff ._-]+", " ", f"{p['name']} {k['zh']} {dt.date.today():%Y%m%d}-{n}").strip() + ".pptx")
    rec = {"id": n, "file": name, "style": style, "at": dt.datetime.now().isoformat(timespec="seconds")}
    if style == "own":
        kd = _root(store) / "kinds" / k["id"]
        if not (kd / "template.pptx").is_file():
            raise DeskError("this deck type has no deck of its own on this computer: choose the new layout, or teach it with one of your decks")
        rw = None
        if use_ai and ai.ready()[0]:
            log("改写旧文字")
            rw = lambda lines: ai.reword(k, s, lines)      # noqa: E731
        cust = (s["fields"].get("customer") or {}).get("show") or ""
        names = {x["old"]: x["new"] or cust for x in view(store, pid)["names"]}
        log("填写你们的模板")
        r = teach.refill(k, (kd / "template.pptx").read_bytes(), _read(kd / "old.json"), s, assets.place(_template_pages(k), al, _own_places(store, k, p.get("places"))), names, rw)
        (out / name).write_bytes(r["pptx"])
        rec["report"] = r["report"]
        rec["used"] = r["report"].pop("used")
        rec["slides"] = len(k["template"]["pages"]) - len(r["report"]["dropped"]) + r["report"]["pages_new"]
        rec["open"] = len(r["report"]["left"]) + len(r["report"]["missing"]) + len(r["report"]["empty"])
        log("生成预览")
        rec["pictures"] = _preview(out / name, out)
    elif style == "kb":
        ok, why = ai.ready()
        if not ok or not templates(store):
            raise DeskError(why if not ok else "这台电脑还没有公司模板包")
        r = _with_templates(store, p, k, s, out, log, assets.place(k, al, p.get("places")))
        f = next(iter(sorted(out.glob("*.pptx"))), None)
        if not f:
            raise DeskError("模型没有做出可用的页面，请用另外两种方式")
        f.replace(out / name)
        rec.update(used=r["used"], slides=r["slides"], pictures=r["slides"], open=len(r["issues"]) + len([c for c in s["checks"] if c["state"] == "fail"]),
                   report={"fails": r["issues"], "score": r["score"], "check": [{"page": c["zh"], "text": c["detail"] or c["why"]} for c in s["checks"] if c["state"] == "fail"], "planned": r["planned"]})
    else:
        words = {}
        if k.get("template"):
            words = teach.own_words(k, _read(_root(store) / "kinds" / k["id"] / "old.json", {"fields": {}}), s, {x["old"]: x["new"] for x in view(store, pid)["names"]})
        kk = k if not k.get("template") or k.get("as_base") else dict(k, pages=share.pages_of(k, words))
        placed = assets.place(kk, al, p.get("places"))
        if use_ai or kk.get("written"):
            made = write_pages(store, pid, kk, s, digs, al, p, log)
            if made and made["findings"]:
                s["checks"] = [{"id": f"find:{i}", "zh": f["text"], "fix": f["fix"] or f["text"], "why": f["where"], "soft": f["level"] != "high", "state": "fail", "detail": f["text"]} for i, f in enumerate(made["findings"])] + s["checks"]
            if made and kk.get("written"):          # here a picture is evidence for a sentence: only where the model or the person put it
                placed = {i: [a for a in xs if (p.get("places") or {}).get(a["id"]) == i] for i, xs in placed.items()}
            placed = {i: [a for a in xs if a["id"] not in made["skip"] or (p.get("places") or {}).get(a["id"])] for i, xs in placed.items()} if made else placed
        r = deck.make(kk, s, placed, {"style": dict(deck.LOOKS[look % len(deck.LOOKS)], variety=True)} if look is not None else None, made=made, out=out, log=log)
        rec["used"] = {a["id"]: i + 1 for i, on in r["shown"].items() for a in on}
        (out / "deck.pptx").replace(out / name)
        rec.update(slides=len(r["pages"]), pictures=len(r["pages"]), open=len([c for c in s["checks"] if c["state"] == "fail"]) + len(r["gaps"]),
                   report={"fails": r["fails"], "gaps": r["gaps"], "score": r["report"].get("score"), "check": [{"page": c["zh"], "text": c["detail"] or c["why"]} for c in s["checks"] if c["state"] == "fail"] + [{"page": "沿用的旧句子" if not k.get("as_base") else "这句旧话没有放进新版式", "text": t[:160]} for n_, ts in words.items() for t in ts]})
        if made:
            rec["report"].update(findings=made["findings"], asks=made["asks"], dropped=made["dropped"], drafts=made["drafts"], examples=made["examples"])
    rec["report"]["versions"] = s.get("versions") or []
    used = rec.get("used") or {}
    left = [a for a in al if a["id"] not in used]
    rec["report"]["pictures"] = {"used": len(used), "left": [{"text": a["title"] if a["kind"] == "lost" else f"{a['title'] or a.get('head') or '图'}（{exhibits.from_(a)}）",
                                                             "why": "" if a["kind"] == "lost" else "你选了不用" if (p.get("places") or {}).get(a["id"]) == "no" else "扫描页，内容已经读成文字" if a["kind"] == "scan" else "这张图的内容已经重新画在胶片里" if made and a["id"] in made["skip"] else "结束页后面的备份页，要用请在上面选页面" if a.get("spare") else "旧胶片里的图，要用请在上面选页面" if a["role"] == "deck" else "这种胶片只放能当证据的图，要用请在上面选页面" if k.get("written") else "图太多，放到上限为止。要用请把别的选成不用"} for a in left]}
    scan = [f"{f['zh']} {s['fields'][f['id']]['show']}（{s['fields'][f['id']]['paper']}）" for f in k["fields"] if f["id"] in s["fields"] and P.SCAN in str(s["fields"][f["id"]].get("loc") or "")]
    rec["report"]["scan"] = scan
    change(store, pid, deck=rec)
    return rec


def write_pages(store: Path, pid: str, k: dict, s: dict, digs: list[dict], al: list[dict], p: dict, log=lambda x: None) -> dict | None:
    """The model's review and pages (compose.py). Kept with the project: the same papers and answers are not sent twice."""
    ok, why = ai.ready()
    if not ok:
        if k.get("written"):
            raise DeskError(f"这种胶片要靠模型读资料来写，现在没有可用的模型：{why}")
        return None
    use, _ = agree.versions([x for x in digs if x["role"] != "deck"])
    book = compose.Book(use, k.get("room") or compose.MOST)
    book.ban = tuple(p.get("ban") or ())
    ranked = compose.examples(digs, k.get("minutes") or 0)
    best = next((x for x in ranked if x["score"] >= 40), None)
    said = {q: a for q, a in (p.get("told") or {}).items() if a}
    key = hashlib.sha1((str(compose.RULES) + str(book.ban) + str(best and best["outline"]) + str(k.get("rules")) + book.text + json.dumps(said, ensure_ascii=False, sort_keys=True) + json.dumps([k["id"], [(x["id"], x.get("tell")) for x in k["pages"]]], ensure_ascii=False)).encode()).hexdigest()[:16]
    f = _pdir(store, pid) / "written.json"
    old = _read(f) or {}
    if old.get("key") != key:
        log("模型在审资料")
        notes = compose.review(k, s, book, ai._ask)
        _write(f, {"key": key, "notes": notes})
        w = compose.compose(k, s, book, notes, ai._ask, al, said, example=best["outline"] if best else "", log=log)
        old = {"key": key, "notes": notes, **w}
        _write(f, old)
    elif "pages" not in old:
        old.update(compose.compose(k, s, book, old["notes"], ai._ask, al, said, example=best["outline"] if best else "", log=log))
        _write(f, old)
    drafts = sum(bool(x.get("draft")) for g in old["pages"].values() for b in g["blocks"] for x in [b] + (b.get("items") or [] if b["b"] != "bullets" else []) + (b.get("rows") or []))
    return {"pages": old["pages"], "book": book, "assets": {a["id"]: a for a in al}, "skip": old.get("skip") or [], "heads": old.get("heads") or {}, "findings": old["notes"]["findings"], "asks": old["notes"]["asks"], "dropped": old["dropped"], "drafts": drafts, "examples": [{a: x[a] for a in ("name", "score", "why")} | {"used": x is best} for x in ranked]}


def _template_pages(k: dict) -> dict:
    """The pages of the team's own deck, by their number, as places for pictures."""
    return dict(k, pages=[{"id": str(x["n"]), "zh": x["zh"]} for x in k["template"]["pages"] if x["kind"] == "page" and x["use"] != "drop"])


def _own_places(store: Path, k: dict, chosen: dict | None) -> dict:
    """What the person picked, in the numbers of the team's own deck."""
    out = {}
    for aid, page in (chosen or {}).items():
        m = re.match(r"s(\d+)-", page)
        zh = next((x["zh"] for x in _pages(store, k)["pages"] if x["id"] == page), "")
        out[aid] = m[1] if m else next((str(x["n"]) for x in k["template"]["pages"] if zh and assets.like(zh, x["zh"]) >= .5), page)
    return out


def templates(store: Path) -> int:
    """How many redrawn company pages are on this computer (they come in the pack, never from the repo)."""
    from .. import kb_fill
    return len(kb_fill.polished(_root(store) / "templates"))


def _with_templates(store: Path, p: dict, k: dict, s: dict, out: Path, log, placed: dict | None = None) -> dict:
    """The company's own page designs, chosen and filled by the model from the settled facts only. Every figure is checked against them."""
    from .. import kb_fill as K
    state = _root(store) / "templates"
    names = {f["id"]: f for f in k["fields"]}
    lines = [f"{names[i]['zh']}: {g['show']}{(' ' + names[i]['unit']) if names[i].get('unit') else ''} ({g['paper'] or '项目组确认'})" for i, g in s["fields"].items() if i in names]
    for t in k["tables"]:
        got = s["tables"].get(t["id"])
        if got:
            cols = [c for c in got["head"]]
            lines += [f"\n表 {t['zh']}（{got['paper']}）", " | ".join(got["head"][c] or c for c in cols)] + [" | ".join(str(r.get(c) or "") for c in cols) for r in got["rows"][:20]]
    for x in k["lists"]:
        got = s["lists"].get(x["id"])
        if got:
            lines += [f"\n{x['zh']}（{got['paper']}）"] + [f"- {i}" for i in got["items"]]
    lines += ["\n评审要点核对"] + [f"- {c['zh']}: {({'pass': '通过', 'fail': '要补', 'unknown': '没有资料'})[c['state']]} {c['detail']}" for c in s["checks"]]
    want = [x["zh"] for x in k["pages"] if x["id"] != "cover"]
    brief = {"id": out.name, "title": p["name"], "prompt": f"做一份{k['zh']}胶片，给评审人看。页面按这个顺序，没有资料的页不做：{'、'.join(want)}。" + (f" 团队说明：{k['note']}" if k.get("note") else ""), "materials": "\n".join(lines), "lang": "zh",
             "doc_type": k["zh"], "slides": min(18, max(8, len([1 for x in k["pages"] if any(n in s["fields"] or n in s["tables"] or n in s["lists"] for n in x.get("needs") or [])])))}

    class NoWeb(K.Pictures):
        def web(self, *a, **b):         # project words are not typed into a picture search
            return None
    K.N_RENDERS = 1                     # in this process: a packed exe cannot start copies of itself
    pages = K.label_patterns(K.patterns(), state) + K.polished(state)
    r = K.build(brief, state, state, out, pages, K.Ledger(state / "usage.json"), NoWeb(state, out), K.Masker(None), see=False, workers=3, log=lambda *a: log(" ".join(map(str, a))[-120:]))
    spec = _read(out / "spec.json", {})
    # the pack has no cover pages, and the project's own graphs, photos and drawings are not for the model to draw: they are added here
    cover = bool(spec.get("slides")) and spec["slides"][0].get("layout") != "cover" and not (r.get("picks") or [{}])[0].get("ref")
    got = exhibits.slides([a for x in k["pages"] + [{"id": "more"}] for a in (placed or {}).get(x["id"]) or [] if a.get("blob") or a["kind"] == "chart"])[:exhibits.MOST]
    r["used"] = {}
    if spec.get("slides") and (cover or got):
        from ... import engine
        log("封面和资料里的图")
        at = max(1, len(spec["slides"]) - 1)
        spec["slides"][at:at] = [dict(sl, kicker="资料里的图") for sl, _ in got]
        if cover:
            spec["slides"].insert(0, deck.Deck(k, s).p_cover({}, 0))
        first = at + int(cover)
        r["used"] = {a["id"]: first + i + 1 for i, (_, on) in enumerate(got) for a in on}
        _write(out / "spec.json", spec)
        x = engine.render(spec, formats=("png", "pptx"), base_dir=state, out_dir=str(out))
        (out / "deck.pptx").write_bytes(exhibits.finish(x["files"]["deck.pptx"], {first + i: on[0] for i, (_, on) in enumerate(got) if on[0]["kind"] == "drawing"}))
        K.contact(out)
        r.update(slides=len(spec["slides"]), issues=[f"slide {i + 1} {y.get('rule')}: {str(y.get('msg'))[:140]}" for i, sl in enumerate(x["report"].get("slides") or []) for y in sl.get("issues") or [] if y.get("severity") == "fail"])
    return r


def _preview(pptx: Path, out: Path) -> int:
    """Pictures of a filled deck, where PowerPoint or LibreOffice is on this computer. None is fine: the file itself is the result."""
    import tempfile
    from ... import learn
    to = out / "slides"
    try:
        with tempfile.TemporaryDirectory() as t:
            shots = []
            try:
                shots = learn._powerpoint_export(pptx, Path(t) / "ppt")[0]
            except Exception:       # no PowerPoint here, or it is busy
                pass
            if not shots:
                pdf = learn._libreoffice_pdf(pptx, Path(t))
                return len(learn._pdf_render(pdf, to)) if pdf else 0
            to.mkdir(parents=True, exist_ok=True)
            for i, f in enumerate(shots, 1):
                shutil.copy(f, to / f"{i:02d}.png")
            return len(shots)
    except Exception:
        return 0


# ------------------------------------------------------------------ teach

def _tdir(store: Path, tid: str) -> Path:
    d = _root(store) / "inbox" / tid
    if not ID.match(tid) or not d.is_dir():
        raise DeskError("no such lesson")
    return d


def new_lesson(store: Path) -> dict:
    tid = secrets.token_hex(5)
    d = _root(store) / "inbox" / tid
    (d / "files").mkdir(parents=True)
    _write(d / "lesson.json", {"id": tid, "roles": {}, "made": dt.datetime.now().isoformat(timespec="seconds")})
    return {"id": tid}


def lesson_file(store: Path, tid: str, name: str, blob: bytes) -> dict:
    digs = _add(_tdir(store, tid), name, blob, P.kind("dtrb", store))
    return {"name": digs[0]["name"], "role": digs[0]["role"], "note": digs[0]["note"], "files": [x["name"] for x in digs], "skipped": digs[0]["skipped"]}


def lesson(store: Path, tid: str) -> dict:
    """What was put in, sorted, and what to ask: the name of this deck type, how often, for whom, which file is what."""
    d = _tdir(store, tid)
    o = _read(d / "lesson.json")
    k = P.kind("dtrb", store)
    digs = _digests(d, k, o["roles"])
    for x in digs:
        if x["name"].lower().endswith(".pptx") and x["name"] not in o["roles"]:
            x["role"] = "deck"                  # in a lesson a PowerPoint is an example unless the person says otherwise
        x["text"] = " ".join(c for r in x["rows"][:400] for c in r["cells"])
    s = teach.sort_files(digs, store)
    decks = [f for f in s["files"] if f["role"] == "deck"]
    fresh = [f["name"] for f in decks if not f["same_as"]]
    newest = max((f["name"] for f in decks), key=lambda n: ((d / "files" / n).stat().st_size > 0, n), default="")
    stem = re.sub(r"\s+", " ", teach.VERSION.sub("", Path(newest).stem)).strip(" _-") if newest else ""
    guess = s["kind"] if s["kind"]["sure"] >= .5 else {"id": "", "zh": "", "sure": s["kind"]["sure"]}
    return {"id": tid, "files": [dict(f, role_zh=k["roles"].get(f["role"], {}).get("zh", f["role"])) for f in s["files"]], "roles": {i: r["zh"] for i, r in k["roles"].items()}, "decks": len(decks), "different_decks": len(fresh), "papers": len(s["files"]) - len(decks),
            "guess": guess, "name": guess["zh"] or stem[:40], "example": newest}


def set_role(store: Path, tid: str, name: str, role: str) -> None:
    with LOCK:
        d = _tdir(store, tid)
        o = _read(d / "lesson.json")
        o["roles"][safe(name)] = role
        _write(d / "lesson.json", o)


def learn(store: Path, tid: str, about: dict, log=lambda x: None) -> dict:
    d = _tdir(store, tid)
    o = _read(d / "lesson.json")
    base = P.kind("dtrb", store)
    les = lesson(store, tid)
    decks = [f["name"] for f in les["files"] if f["role"] == "deck"]
    if not decks:
        raise DeskError("放一份以前做过的 PPT，工具才能学到页面和样式")
    main = about.get("example") if about.get("example") in decks else les["example"]
    order = [main] + [x for x in decks if x != main]
    digs = _digests(d, base, {**{n: "deck" for n in decks}, **o["roles"]})
    log("读页面和表格")
    same = les["guess"]["id"] == "dtrb" and les["guess"]["sure"] >= .5
    # versions of the example say nothing new about what stays the same; other projects do
    other = [x for x in order[1:] if next(f for f in les["files"] if f["name"] == x)["same_as"] != main and next(f for f in les["files"] if f["name"] == main)["same_as"] != x]
    r = teach.learn([(n, (d / "files" / n).read_bytes()) for n in [main] + other[:4]], digs, base, dict(about, rules=same))
    k = r["kind"]
    k["as_base"] = same
    kd = _root(store) / "kinds" / k["id"]
    kd.mkdir(parents=True, exist_ok=True)
    (kd / "template.pptx").write_bytes((d / "files" / main).read_bytes())
    _write(kd / "old.json", r["old"])
    _write(kd / "kind.json", k)
    _write(kd / "report.json", dict(r["report"], example=main, others=other[:4], papers=[x["name"] for x in digs if x["role"] != "deck"]))
    shutil.rmtree(d, ignore_errors=True)
    return {"kind": k["id"], "report": r["report"]}


def kind_view(store: Path, kid: str) -> dict:
    k = kind(store, kid)
    kd = _root(store) / "kinds" / kid
    t = k.get("template")
    names = {f["id"]: f["zh"] for f in k["fields"]} | {x["id"]: x["zh"] for x in k["tables"]}
    return {"id": kid, "zh": k["zh"], "team": k.get("team") or "", "often": k.get("often") or "", "note": k.get("note") or "", "learned": bool(t), "report": _read(kd / "report.json", {}) or {},
            "pages": [{"n": p["n"], "zh": p["zh"], "kind": p["kind"], "section": p["section"], "use": p["use"], "facts": [names.get(x, x) for x in p["fields"]], "tables": [names.get(x, x) for x in p["tables"]], "pictures": p["pictures"], "attachments": p["attachments"], "words": p["words"], "guide": p["guide"], "in": p["in"], "of": p["of"]} for p in t["pages"]] if t else
            [{"n": i + 1, "zh": p["zh"], "kind": "page", "section": p["section"], "use": "always", "facts": [names.get(x, x) for x in p["needs"]], "tables": [], "pictures": 0, "attachments": 0, "words": 0, "guide": [], "in": 1, "of": 1} for i, p in enumerate(k["pages"])],
            "papers": [k["roles"][r]["zh"] for r in papers_of(k)], "fields": [{"id": f["id"], "zh": f["zh"], "type": f["type"], "learned": bool(f.get("learned"))} for f in k["fields"] if f.get("must")]}


def set_kind(store: Path, kid: str, uses: dict | None = None, **k) -> None:
    kd = _root(store) / "kinds" / kid
    with LOCK:
        o = _read(kd / "kind.json")
        if not o:
            raise DeskError("this deck type came with the app and is not changed here: teach your own version")
        for p in o["template"]["pages"]:
            u = (uses or {}).get(str(p["n"]))
            if u in ("always", "if", "fixed", "check", "drop"):
                p["use"] = u
        for a in ("zh", "team", "often", "note"):
            if k.get(a) is not None:
                o[a] = str(k[a])[:600]
        o["version"] = dt.datetime.now().strftime("%Y.%m.%d.%H%M%S")
        _write(kd / "kind.json", o)


def main(argv=None) -> int:
    """python -m deck_engine.studio.cases.desk demo STORE --seed 3 --style kb      one invented project, start to finish"""
    import argparse
    from . import simulate
    ap = argparse.ArgumentParser(prog="desk")
    ap.add_argument("cmd", choices=("demo",))
    ap.add_argument("store", type=Path)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--style", default="new", choices=("new", "kb"))
    a = ap.parse_args(argv)
    t = simulate.make(a.seed)
    pid = new_project(a.store, t["project"][0], "dtrb")["id"]
    for n, b in simulate.papers(t, 2).items():
        add_file(a.store, pid, n, b)
    r = make(a.store, pid, a.style, log=lambda m: print(dt.datetime.now().strftime("%H:%M:%S"), m, flush=True))
    print(json.dumps({"project": pid, **{x: r[x] for x in ("file", "slides", "open")}, "fails": r["report"]["fails"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
