"""A finished deck as a way of working that other people can use: which design, which pages in which order, which form each
page takes and WHICH PAPER FEEDS WHICH PAGE. New papers go in, the same deck comes out with their facts.

    learn(run, files)     a recipe from a finished deck and the papers it was made from
    match(recipe, files)  which of the new papers plays which part; what is missing comes back as a question
    like(recipe, ...)     what pagewise.write needs to write the same pages again
    share / install       the part that travels: kinds, counts, forms and colours. No title, no file name, no header, no figure

The person's own recipe keeps the page titles and the names of the papers (`mine`), on this computer only. A shared one is
built again from an allow list and read back by `check`, so a field nobody thought of cannot leak.
"""
from __future__ import annotations

import io
import json
import re
import secrets
import zipfile
from pathlib import Path

from .. import visuals
from . import formbank, suite
from .same import SameError

V = 1
ID = re.compile(r"[a-f0-9]{10}")
SLOT = re.compile(r"S\d{1,2}")
KINDS = {"table": ("表格", "table"), "notes": ("文字资料", "notes"), "slides": ("胶片", "slides"), "picture": ("图片", "pictures"), "web": ("网页", "web pages")}
COLS = {"date": ("日期", "date"), "number": ("数字", "figure"), "percent": ("百分比", "share"), "state": ("状态", "state"), "name": ("名称", "name"), "text": ("说明", "text")}
TABLES = "*tables*"          # where a line comes from when it was worked out from the tables of the project
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".heic", ".tif", ".tiff", ".gif"}
SECRET = re.compile(r"[\w.+-]+@[\w-]+\.\w+|\d{5,}|https?://|[<>{}\\]")
MOST = 400_000


class RecipeError(SameError):
    """Safe to show."""


def home(store: Path) -> Path:
    return store / "recipes"


# ------------------------------------------------------------------ what a paper is

def col_kind(values: list) -> str:
    v = [str(x).strip() for x in values if x not in (None, "") and str(x).strip()]
    if not v:
        return "text"
    share = lambda p: sum(bool(re.fullmatch(p, x, re.I)) for x in v) / len(v)
    if share(r"(?:19|20)\d\d[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?(?:[ T].*)?|\d{1,2}月(?:\d{1,2}日)?|[QH][1-4]|(?:19|20)\d\d[QH][1-4]|W\d{1,2}") > .7:
        return "date"
    if share(r"[+-]?\d[\d,]*(?:\.\d+)?\s*%") > .7:
        return "percent"
    if share(r"[+-]?\d[\d,]*(?:\.\d+)?") > .7:
        return "number"
    if len(v) >= 6 and len(set(v)) <= max(2, len(v) // 3) and max(map(len, v)) <= 12:
        return "state"
    return "name" if sum(map(len, v)) / len(v) <= 14 else "text"


def seen(f: dict) -> dict:
    """f: {name, rows?, text?, web?} -> what plays a part in matching it."""
    ext = Path(f.get("name") or "").suffix.lower()
    rows = f.get("rows") or []
    kind = "web" if f.get("web") else "table" if rows else "picture" if ext in PICTURES else "slides" if ext in (".ppt", ".pptx") else "notes"
    heads = [str(h) for h in rows[0]] if rows else []
    return {"kind": kind, "cols": [col_kind([r.get(h) for r in rows[:200]]) for h in rows[0]][:24] if rows else [], "heads": heads[:24], "name": str(f.get("name") or ""),
            "marks": sorted({w for w in formbank.COMMON if w in (f.get("text") or "")})[:12]}


def _bits(t: str) -> set[str]:
    t = re.sub(r"\d+|\.\w{2,5}$", " ", t.lower())
    return set(re.findall(r"[a-z]{2,}", t)) | {r[i:i + 2] for r in re.findall(r"[\u3400-\u9fff]{2,}", t) for i in range(len(r) - 1)}


def alike(slot: dict, s: dict) -> float:
    """0 to 1: how well a paper fits a part. Kinds must agree; then the columns, then (on this computer) headers and names."""
    if slot["kind"] != s["kind"]:
        return 0.0
    a, b = list(slot.get("cols") or []), list(s["cols"])
    cols = 2 * sum(min(a.count(k), b.count(k)) for k in set(a)) / max(1, len(a) + len(b)) if a or b else None
    marks = len(set(slot.get("marks") or []) & set(s["marks"])) / max(1, len(slot.get("marks") or [])) if slot.get("marks") else None
    mine = slot.get("mine") or {}
    heads = len(set(mine.get("heads") or []) & set(s["heads"])) / max(1, len(mine.get("heads") or [])) if mine.get("heads") else None
    x, y = _bits(mine.get("name") or ""), _bits(s["name"])
    name = len(x & y) / len(x) if x else None
    parts = [(v, w) for v, w in ((heads, 4), (cols, 2), (name, 2), (marks, 1)) if v is not None]
    return round(sum(v * w for v, w in parts) / sum(w for _, w in parts), 3) if parts else .4


# ------------------------------------------------------------------ learn

def origins(files: list[tuple[str, str]], number) -> dict[str, str]:
    """line id -> the paper it stands in. number: doc_studio.like.number, which gives the ids."""
    out, at = {}, 0
    for name, text in files:
        n = len(number([(name, text)], "")[0])
        out |= {f"L{at + i}": name for i in range(1, n + 1)}
        at += n
    return out


def learn(pages: list[dict], style: dict, files: list[dict], facts: list[dict], where: dict[str, str], name: str = "", lang: str = "zh") -> dict:
    """pages: pages.json of the run. files: [{name, rows?, text?}]. facts: the collected facts, with their lines. where: origins()."""
    slots, by = [], {}
    for f in files:
        s = seen(f)
        by[f["name"]] = f"S{len(slots) + 1}"
        slots.append({"id": by[f["name"]], "kind": s["kind"], "cols": s["cols"], "marks": s["marks"], "mine": {"heads": s["heads"], "name": s["name"]}})
    had = {f["id"]: f for f in facts}
    out = []
    for p in pages:
        used: dict[str, int] = {}
        for h in dict.fromkeys([*(p.get("facts") or []), *(x for b in p.get("blocks") or [] for x in b.get("facts") or [])]):
            for ln in (had.get(h) or {}).get("src") or []:
                for s in [x["id"] for x in slots if x["kind"] == "table"] if where.get(ln) == TABLES else [by[where[ln]]] if where.get(ln) in by else []:
                    used[s] = used.get(s, 0) + 1
        bs = [formbank.mask({k: v for k, v in b.items() if k in SHAPE}) for b in p["blocks"]]
        out.append({"shows": list(dict.fromkeys(visuals.family(b) or "points" for b in p["blocks"])), "forms": [visuals.form(b) for b in p["blocks"]], "blocks": bs, "k": int(p.get("k") or 0), "from": sorted(used, key=lambda s: -used[s])[:4],
                    "chapter": p.get("chapter") if p.get("chapter") in formbank.COMMON else "", "mine": {"title": p["title"], "chapter": p.get("chapter") or "", "blocks": [str(b.get("title") or "") for b in p["blocks"]]}})
    if not out:
        raise RecipeError("这份胶片没有可以学的页")
    return {"v": V, "id": secrets.token_hex(5), "zh": (name or "我的做法")[:24], "lang": lang, "style": suite.only(style), "slots": slots, "pages": out}


SHAPE = ("type", "chart", "diagram", "categories", "series", "values", "columns", "rows", "items", "nodes", "steps", "events", "style", "cols", "panel")


# ------------------------------------------------------------------ use

def label(slot: dict, lang: str = "zh") -> str:
    """What the part is, in words a person can act on."""
    i = 0 if lang == "zh" else 1
    if (slot.get("mine") or {}).get("name"):
        return slot["mine"]["name"]
    cols = list(dict.fromkeys(slot.get("cols") or []))
    said = ("、" if i == 0 else ", ").join(f"{COLS[c][i]}×{n}" if (n := slot["cols"].count(c)) > 1 else COLS[c][i] for c in cols)
    return KINDS[slot["kind"]][i] + ((f"（{said}）" if i == 0 else f" ({said})") if said else "")


def match(r: dict, files: list[dict], least: float = .35) -> dict:
    """{"by": {slot: file name}, "score": {slot: 0..1}, "missing": [slot], "extra": [file name]}. One paper plays one part, the best pairs first."""
    got = [seen(f) for f in files]
    pairs = sorted(((alike(s, g), i, j) for i, s in enumerate(r["slots"]) for j, g in enumerate(got)), key=lambda x: (-x[0], x[1], x[2]))
    by, score, taken = {}, {}, set()
    for v, i, j in pairs:
        sid = r["slots"][i]["id"]
        if v >= least and sid not in by and j not in taken:
            by[sid], score[sid] = got[j]["name"], v
            taken.add(j)
    need = {s for p in r["pages"] for s in p["from"]}
    return {"by": by, "score": score, "missing": [s["id"] for s in r["slots"] if s["id"] not in by and s["id"] in need], "extra": [g["name"] for j, g in enumerate(got) if j not in taken]}


def questions(r: dict, m: dict, lang: str = "zh") -> list[str]:
    out = []
    for s in r["slots"]:
        if s["id"] in m["missing"]:
            on = [str(i) for i, p in enumerate(r["pages"], 1) if s["id"] in p["from"]]
            out.append(f"还缺一份：{label(s)}。第 {'、'.join(on)} 页内容要用它" if lang == "zh" else f"One paper is missing: {label(s, 'en')}. Content page {', '.join(on)} needs it")
    return out


def like(r: dict, m: dict, facts: list[dict], where: dict[str, str]) -> dict:
    """The deck to write again, page by page, each page with the facts of its own papers first. For pagewise.write(like=...)."""
    pages, kind = [], {s["id"]: s["kind"] for s in r["slots"]}
    for p in r["pages"]:
        mine = p.get("mine") or {}
        files = {m["by"][s] for s in p["from"] if s in m["by"]} | ({TABLES} if any(kind.get(s) == "table" for s in p["from"] if s in m["by"]) else set())
        own = [f["id"] for f in facts if any(where.get(ln) in files for ln in f.get("src") or [])]
        blocks = [{**b, "title": t} for b, t in zip(p["blocks"], mine.get("blocks") or [""] * len(p["blocks"]))]
        job = mine.get("title") or f"{'、'.join(visuals.FAMILIES[s][0] for s in p['shows'] if s in visuals.FAMILIES) or '要点'}（按新资料写一句新的结论）"
        pages.append({"title": job, "chapter": mine.get("chapter") or p.get("chapter") or "", "blocks": blocks, "k": p["k"], "from": own[:14], "facts": []})
    return {"pages": pages, "seed": 0, "style": r["style"]}


# ------------------------------------------------------------------ keep, share, install

def save(store: Path, r: dict) -> dict:
    d = home(store)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f"{r['id']}.tmp"
    tmp.write_text(json.dumps(r, ensure_ascii=False), "utf-8")
    tmp.replace(d / f"{r['id']}.json")
    return r


def load(store: Path, rid: str) -> dict:
    f = home(store) / f"{rid}.json"
    if not ID.fullmatch(rid or "") or not f.is_file():
        raise RecipeError("没有这个做法")
    return json.loads(f.read_text("utf-8"))


def every(store: Path) -> list[dict]:
    out = []
    for f in sorted(home(store).glob("*.json"), key=lambda f: -f.stat().st_mtime):
        try:
            out.append(json.loads(f.read_text("utf-8")))
        except ValueError:
            continue
    return out


def card(r: dict) -> dict:
    return {"id": r["id"], "zh": r["zh"], "pages": len(r["pages"]), "papers": [label(s) for s in r["slots"]], "look": (r["style"].get("suite") or {}).get("zh", ""), "shared": "mine" not in r["pages"][0]}


def find(store: Path, text: str) -> dict | None:
    """按「名字」 or using "name": a recipe the words name."""
    said = re.search(r"(?:[按用照][着]?[「\"“]|using\s+[\"“'])(.+?)[」\"”']", text or "", re.I)
    return next((r for r in every(store) if said and r["zh"] == said[1].strip()), None)


def public(r: dict) -> dict:
    """The part that travels, built field by field."""
    return {"v": V, "id": r["id"], "zh": r["zh"], "lang": "en" if r.get("lang") == "en" else "zh", "style": suite.only(r["style"]),
            "slots": [{"id": s["id"], "kind": s["kind"], "cols": list(s["cols"]), "marks": [x for x in s.get("marks") or [] if x in formbank.COMMON]} for s in r["slots"]],
            "pages": [{"shows": list(p["shows"]), "forms": list(p["forms"]), "blocks": formbank.mask(p["blocks"]), "k": p["k"], "from": list(p["from"]), "chapter": p["chapter"] if p.get("chapter") in formbank.COMMON else ""} for p in r["pages"]]}


def check(r) -> list[str]:
    """Everything wrong with a recipe from outside. Only known fields and known words are accepted."""
    if not isinstance(r, dict) or r.get("v") != V:
        return ["not a recipe of this version"]
    bad = [f"unknown field {k}" for k in set(r) - {"v", "id", "zh", "lang", "style", "slots", "pages"}]
    if not ID.fullmatch(str(r.get("id"))) or r.get("lang") not in ("zh", "en"):
        bad.append("id or lang")
    if not isinstance(r.get("zh"), str) or not 1 <= len(r["zh"]) <= 24 or SECRET.search(r["zh"]):
        bad.append("the name holds a number, an address or a link: give it a plain name")
    bad += suite.check(r.get("style") if isinstance(r.get("style"), dict) else {"?": 1})
    slots, pages = r.get("slots"), r.get("pages")
    if not isinstance(slots, list) or len(slots) > 40 or not isinstance(pages, list) or not 1 <= len(pages) <= 40:
        return [*bad, "slots or pages"]
    ids = set()
    for s in slots:
        if not isinstance(s, dict) or set(s) != {"id", "kind", "cols", "marks"} or not SLOT.fullmatch(str(s["id"])) or s["kind"] not in KINDS or not all(c in COLS for c in s["cols"]) or not all(x in formbank.COMMON for x in s["marks"]):
            bad.append("a part with something else in it")
        else:
            ids.add(s["id"])
    for i, p in enumerate(pages, 1):
        if not isinstance(p, dict) or set(p) != {"shows", "forms", "blocks", "k", "from", "chapter"} or not all(x in visuals.FAMILIES for x in p["shows"]) or not isinstance(p["k"], int) or p["chapter"] and p["chapter"] not in formbank.COMMON or not set(p["from"]) <= ids or not isinstance(p["blocks"], list) or len(p["blocks"]) > 8:
            bad.append(f"page {i} with something else in it")
            continue
        if left := formbank.leaks({"blocks": p["blocks"]}, {}):
            bad.append(f"page {i} still holds words: {left[0][:20]}")
        elif any(not isinstance(b, dict) or set(b) - set(SHAPE) for b in p["blocks"]) or [visuals.form(b) for b in p["blocks"]] != p["forms"]:
            bad.append(f"page {i}: its blocks and its forms differ")
    return bad


def share(r: dict) -> bytes:
    """A zip with one small file. It is read back with the rules of the receiver before it leaves."""
    p = public(r)
    if bad := check(json.loads(json.dumps(p))):
        raise RecipeError("还不能分享：" + "；".join(bad[:4]))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("recipe.json", json.dumps(p, ensure_ascii=False, indent=1))
    return out.getvalue()


def install(store: Path, blob: bytes) -> dict:
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            i = z.getinfo("recipe.json")
            if i.file_size > MOST:
                raise RecipeError("这个文件太大，不是做法")
            r = json.loads(z.read(i))
    except (zipfile.BadZipFile, KeyError, ValueError) as e:
        raise e if isinstance(e, RecipeError) else RecipeError("这不是做法文件") from None
    if bad := check(r):
        raise RecipeError("没有装：" + "；".join(bad[:4]))
    if (home(store) / f"{r['id']}.json").is_file():          # your own one keeps its place and its titles
        r["id"] = secrets.token_hex(5)
    return save(store, r)


def files_of(d: Path, p: dict) -> list[dict]:
    """The papers of a project the way learn and match read them."""
    from . import same
    from .work import front
    texts = dict(same._texts(d, p))
    out = []
    for f in same._papers(p):
        if f["name"] == "你写的话.txt":
            continue
        q = next((x for x in (d / "files").glob(f"{f['id']}.*") if x.suffix.lower() == Path(f["name"]).suffix.lower()), None)
        out.append({"name": f["name"], "rows": front._table_file(q) if q else [], "text": texts.get(f["name"], ""), "web": bool(f.get("web") or f.get("url"))})
    return out


def lines_of(d: Path, p: dict) -> dict[str, str]:
    from doc_studio.like import number

    from . import same
    files = same._texts(d, p)
    if (d / "files" / "findings.txt").is_file() and files:       # the answers from all tables stand in one text
        files = [(TABLES, files[0][1]), *files[1:]]
    return origins(files, number)


__all__ = ["RecipeError", "card", "check", "every", "files_of", "find", "install", "learn", "like", "lines_of", "load", "match", "questions", "save", "share"]
