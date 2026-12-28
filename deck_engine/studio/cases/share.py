"""What goes from colleague to owner and back: structure, not content.

give     a zip with the deck types of this computer: page names, headers, labels, rules. No values, no customer names, no slides.
         The person may add the decks and papers themselves; that is a separate choice and the zip says so.
merge    many of those zips into one pack: the same type taught by several people becomes one, with every label they met
install  a pack on a computer: checked for size, shape and unsafe patterns before anything is kept

    python -m deck_engine.studio.cases.share merge FOLDER -o cases-pack.zip      (folder: D:, the BIWIN drive or a NAS share)
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

from . import papers as P
from . import teach

KEYS = ("id", "zh", "en", "version", "status", "base", "team", "often", "note", "detect", "roles", "fields", "tables", "lists", "pairs", "pages", "checks", "template", "as_base", "seen", "sources", "ideas", "topic", "class", "style", "origin")
MAX = 400_000_000


def pages_of(k: dict, words: dict[int, list[str]] | None = None) -> list[dict]:
    """Pages of a taught type for the engine's own layout: each table page and each page of facts, in the order of the team's deck."""
    names = {t["id"]: t for t in k["tables"]}
    heads = {(h["n"], h["table"]): h for h in k["template"]["homes"]}
    out = [dict(id="cover", section="", moment="cover", zh="封面", needs=[])]
    for p in k["template"]["pages"]:
        if p["kind"] != "page" or p["use"] in ("drop",):
            continue
        own = (words or {}).get(p["n"]) or []
        for i, tid in enumerate(dict.fromkeys(p["tables"])):
            t = names[tid]
            cols = list(heads[(p["n"], tid)]["cols"].values())
            out.append({"id": f"s{p['n']}-{i}", "section": p["section"], "moment": "spec_table", "zh": p["zh"], "needs": [tid], "optional": p["use"] == "if", "table": tid,
                        "cols": [[c, _word(t["cols"][c][0]), 1] for c in cols if c in t["cols"] and c != "no"], "say": p["zh"] + "：共 {n} 条", "words": own if i == 0 else []})
        if p["fields"] and not p["tables"]:
            out.append({"id": f"s{p['n']}-f", "section": p["section"], "moment": "business_insight", "zh": p["zh"], "needs": p["fields"], "facts": p["fields"], "optional": True, "words": own})
        if not own and not p["fields"] and not p["tables"]:         # a page of a graph or a picture: a place for the new one
            out.append({"id": f"s{p['n']}-p", "section": p["section"], "moment": "spec_table", "zh": p["zh"], "needs": [], "optional": True})
        if own and not p["fields"] and not p["tables"]:
            out.append({"id": f"s{p['n']}-w", "section": p["section"], "moment": "value_props", "zh": p["zh"], "needs": [], "optional": True, "words": own})
    return out


def _word(alias: str) -> str:
    return re.sub(r"\\(.)", r"\1", re.sub(r"\(\?[:!<=].*?\)|\([^)]*\)\??|\?|\.\*|\\b", "", alias)).strip() or alias


# ------------------------------------------------------------------ give

SECRET = re.compile(r"[\w.+-]+@[\w-]+\.\w+|(?<!\d)\d{7,}(?!\d)|https?://\S+|(?:SGD|USD|RMB|CNY|MYR|S\$|US\$|￥|¥)\s*\d")


def clean_kind(k: dict, old: dict) -> tuple[dict, list[str]]:
    """The type without anything of the project it was learned from. Returns (kind, words that were replaced)."""
    o = {x: k[x] for x in KEYS if x in k}
    names = sorted({n for n in old.get("names") or [] if len(n) >= 2} | {str(v["show"]) for v in (old.get("fields") or {}).values() if len(str(v["show"])) >= 2 and not re.fullmatch(r"[\d.,%A-Za-z ]{1,6}", str(v["show"]))}, key=len, reverse=True)
    hit: list[str] = []

    def scrub(x):
        if isinstance(x, str):
            for n in names:
                rx = re.compile(rf"(?<![A-Za-z0-9]){re.escape(n)}(?![A-Za-z0-9])" if n.isascii() else re.escape(n), re.I)
                y = rx.sub("客户", x)
                if y != x:
                    hit.append(n)
                    x = y
            # numbers of five digits and more, amounts, links and addresses are content, never structure
            return re.sub(r"\d{5,}", "#", SECRET.sub("#", x))
        if isinstance(x, list):
            return [scrub(y) for y in x]
        if isinstance(x, dict):
            return {a: (scrub(b) if a not in ("id", "version") else b) for a, b in x.items()}
        return x
    own = {t["id"] for t in o["tables"] if t.get("learned")} | {f["id"] for f in o["fields"] if f.get("learned")}
    keep = json.loads(json.dumps(o))
    # only what was learned here can hold a name: the vocabulary that came with the app stays as it is
    for part in ("tables", "fields"):
        for x in keep[part]:
            if x["id"] in own:
                x.update({a: scrub(b) for a, b in x.items() if a not in ("id", "wins", "type")})
            else:
                src = {y["id"]: y for y in P.kind("dtrb")[part]}.get(x["id"], {})
                if part == "tables":
                    x["cols"] = {c: [a if a in (src.get("cols") or {}).get(c, []) else scrub(a) for a in al] for c, al in x["cols"].items()}
                else:
                    x["alias"] = [a if a in src.get("alias", []) else scrub(a) for a in x["alias"]]
    keep["template"] = scrub(keep["template"])
    for a in ("zh", "en", "team", "note", "often", "detect"):
        if a in keep:
            keep[a] = scrub(keep[a] or "")
    return keep, sorted(set(hit))


def leaks(k: dict, old: dict) -> list[str]:
    """Anything of the old project still in the part that travels. Checked on the finished text, not on what was replaced."""
    text = json.dumps({a: k[a] for a in ("zh", "team", "note", "template", "fields", "tables") if a in k}, ensure_ascii=False)
    base = json.dumps(P.kind("dtrb"), ensure_ascii=False)
    out = [n for n in old.get("names") or [] if len(n) >= 2 and re.search(rf"(?<![A-Za-z0-9]){re.escape(n)}(?![A-Za-z0-9])" if n.isascii() else re.escape(n), text) and n not in base]
    return out + [m[0] for m in SECRET.finditer(json.dumps(k.get("template") or {}, ensure_ascii=False))]


def give(store: Path, out: Path, kinds: list[str] | None = None, originals: bool = False, who: str = "") -> dict:
    root = store / "cases"
    rec = {"made": dt.datetime.now().isoformat(timespec="seconds"), "who": who[:60], "kinds": [], "originals": originals}
    labels = {}
    try:
        labels = json.loads((root / "labels.json").read_text("utf-8"))
    except (OSError, ValueError):
        pass
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((root / "kinds").glob("*/kind.json")):
            k = json.loads(f.read_text("utf-8"))
            if kinds and k["id"] not in kinds:
                continue
            old = json.loads((f.parent / "old.json").read_text("utf-8")) if (f.parent / "old.json").is_file() else {}
            c, gone = clean_kind(k, old)
            bad = leaks(c, old)
            if bad:
                raise ValueError(f"{k['zh']}: still holds {', '.join(bad[:5])}")
            z.writestr(f"kinds/{k['id']}/kind.json", json.dumps(c, ensure_ascii=False, indent=1))
            rec["kinds"].append({"id": k["id"], "zh": c["zh"], "team": c.get("team") or "", "pages": len(c["template"]["pages"]), "replaced": len(gone)})
            if originals:
                for n in ("template.pptx", "old.json"):
                    if (f.parent / n).is_file():
                        z.write(f.parent / n, f"originals/{k['id']}/{n}")
        z.writestr("labels.json", json.dumps({a: {f: [x for x in v if not SECRET.search(x)] for f, v in b.items()} for a, b in labels.items()}, ensure_ascii=False, indent=1))
        if originals:
            for d in sorted((root / "projects").glob("*/files/*")):
                z.write(d, f"originals/projects/{d.parent.parent.name}/{d.name}")
        z.writestr("give.json", json.dumps(rec, ensure_ascii=False, indent=1))
    rec["file"], rec["bytes"] = out.name, out.stat().st_size
    return rec


# ------------------------------------------------------------------ check, merge, install

def risky(rx: str) -> bool:
    """A pattern that could hang the reader: nested repeats, or longer than any label."""
    if len(rx) > 240 or re.search(r"[+*}]\)?[+*{]|\([^)]*[+*][^)]*\)[+*{]", rx):
        return True
    try:
        re.compile(rx)
        return False
    except re.error:
        return True


def check_kind(k: dict) -> list[str]:
    """Why a deck type from outside is not taken. Empty: it is fine."""
    try:
        bad = []
        if not re.fullmatch(r"[a-z0-9-]{3,40}", k["id"]):
            bad.append("id")
        for f in k["fields"]:
            bad += [f"{f['id']}: {a[:40]}" for a in f["alias"] + (f.get("say") or []) if risky(a) and a not in _base_words()]
            if f["type"] not in ("text", "date", "money", "number", "code"):
                bad.append(f"{f['id']}: type")
        for t in k["tables"]:
            bad += [f"{t['id']}: {a[:40]}" for al in t["cols"].values() for a in al if risky(a) and a not in _base_words()]
            if not set(t["need"]) <= set(t["cols"]):
                bad.append(f"{t['id']}: need")
        for x in k["lists"]:
            bad += [a[:40] for a in x["head"] if risky(a) and a not in _base_words()]
        for r in k["roles"].values():
            bad += [r[a][:40] for a in ("detect", "file") if r[a] not in _base_words() and risky(r[a])]
        if not isinstance(k["pages"], list) or not isinstance(k["checks"], list):
            bad.append("pages")
        return bad
    except (KeyError, TypeError, AttributeError) as e:
        return [f"{type(e).__name__}: {e}"]


def _base_words() -> set[str]:
    out = set()

    def walk(x):
        if isinstance(x, str):
            out.add(x)
        elif isinstance(x, dict):
            for y in x.values():
                walk(y)
        elif isinstance(x, list):
            for y in x:
                walk(y)
    walk(P.kind("dtrb"))
    return out


def merge(folder: Path, out: Path, log=print, templates: Path | None = None) -> dict:
    """All contributions in a folder (and below) into one pack. The newest type wins its page list; labels are united and counted."""
    kinds: dict[str, dict] = {}
    labels: dict[str, dict[str, dict[str, int]]] = {}
    rep = {"files": 0, "kinds": 0, "refused": [], "from": [], "new_labels": 0}
    seen: set[str] = set()
    for f in sorted(folder.rglob("*.zip")):
        try:
            with zipfile.ZipFile(f) as z:
                if "give.json" not in z.namelist():
                    continue
                h = hashlib.sha256(f.read_bytes()).hexdigest()
                if h in seen:
                    continue
                seen.add(h)
                meta = json.loads(z.read("give.json"))
                rep["files"] += 1
                rep["from"].append(meta.get("who") or f.name)
                for n in z.namelist():
                    if not re.fullmatch(r"kinds/[a-z0-9-]{3,40}/kind\.json", n):
                        continue
                    k = json.loads(z.read(n))
                    bad = check_kind(k)
                    if bad:
                        rep["refused"].append({"file": f.name, "kind": str(k.get("zh"))[:40], "why": bad[:3]})
                        continue
                    key = next((i for i, x in kinds.items() if i == k["id"] or alike(x, k) > .7), k["id"])
                    if key in kinds:
                        kinds[key] = unite(kinds[key], k)
                    else:
                        kinds[key] = dict(k, seen=1)
                for kid, fs in json.loads(z.read("labels.json")).items() if "labels.json" in z.namelist() else []:
                    for fid, al in fs.items():
                        for a in al:
                            d = labels.setdefault(kid, {}).setdefault(fid, {})
                            d[a[:60]] = d.get(a[:60], 0) + 1
        except (OSError, ValueError, zipfile.BadZipFile, KeyError) as e:
            rep["refused"].append({"file": f.name, "kind": "", "why": [f"{type(e).__name__}: {str(e)[:80]}"]})
    base = P.kind("dtrb")
    mine = json.loads(json.dumps(base))
    for k in list(kinds.values()) + [mine]:
        for f in k["fields"]:
            for a, n in (labels.get(k["id"]) or {}).get(f["id"], {}).items():
                al = teach._alias(a)
                if al not in f["alias"] and not SECRET.search(a):
                    f["alias"].append(al)
                    rep["new_labels"] += 1
        # a header several teams use for a known column is worth having in the type that ships with the app
        if k is not mine:
            for t in k["tables"]:
                b = next((x for x in mine["tables"] if x["id"] == t["id"]), None)
                for c, al in t["cols"].items() if b else []:
                    for a in al:
                        if c in b["cols"] and a not in b["cols"][c] and "客户" not in a and "#" not in a:
                            b["cols"][c].append(a)
                            rep["new_labels"] += 1
    ver = dt.datetime.now().strftime("%Y.%m.%d.%H%M")
    mine["version"] = ver
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for k in kinds.values():
            z.writestr(f"kinds/{k['id']}/kind.json", json.dumps(k, ensure_ascii=False, indent=1))
        if rep["new_labels"]:
            z.writestr("kinds/dtrb/kind.json", json.dumps(mine, ensure_ascii=False, indent=1))
        if templates and (templates / "templates.sqlite").is_file():
            z.write(templates / "templates.sqlite", "templates/templates.sqlite")
            for f in sorted((templates / "polished").glob("*.jpg")):
                z.write(f, f"templates/polished/{f.name}")
        z.writestr("cases-pack.json", json.dumps({"version": ver, "kinds": [{"id": k["id"], "zh": k["zh"], "team": k.get("team"), "seen": k.get("seen", 1)} for k in kinds.values()]}, ensure_ascii=False, indent=1))
    rep.update(kinds=len(kinds), pack=str(out), version=ver)
    log(json.dumps(rep, ensure_ascii=False))
    return rep


def alike(a: dict, b: dict) -> float:
    """Two people taught the same type under two names: most of their page titles agree."""
    x, y = ({P.norm(p["zh"]) for p in k["template"]["pages"] if p["kind"] == "page"} for k in (a, b))
    return len(x & y) / max(1, min(len(x), len(y))) if min(len(x), len(y)) >= 4 else 0.0


def unite(a: dict, b: dict) -> dict:
    new, was = (b, a) if str(b.get("version")) >= str(a.get("version")) else (a, b)
    out = json.loads(json.dumps(new))
    out["id"] = a["id"]
    out["seen"] = a.get("seen", 1) + b.get("seen", 1)
    for part, words in (("fields", "alias"),):
        by = {x["id"]: x for x in out[part]}
        for x in was[part]:
            if x["id"] in by:
                by[x["id"]][words] += [w for w in x[words] if w not in by[x["id"]][words]]
            else:
                out[part].append(dict(x, must=False))
    by = {x["id"]: x for x in out["tables"]}
    for x in was["tables"]:
        if x["id"] in by:
            for c, al in x["cols"].items():
                have = by[x["id"]]["cols"].setdefault(c, [])
                have += [w for w in al if w not in have]
        else:
            out["tables"].append(dict(x, must=False))
    return out


def install(store: Path, blob: bytes) -> dict:
    """A pack or a contribution from a colleague, checked and put on this computer. A type taught here is never overwritten."""
    if len(blob) > MAX:
        raise ValueError("the pack is too big")
    done, refused, kept = [], [], []
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise ValueError("this is not a pack: it should be a cases-pack zip") from None
    with z:
        if sum(i.file_size for i in z.infolist()) > MAX:
            raise ValueError("the pack is too big")
        if not {"cases-pack.json", "give.json"} & set(z.namelist()):
            raise ValueError("this is not a pack: it should be a cases-pack zip")
        for n in z.namelist():
            if not re.fullmatch(r"kinds/[a-z0-9-]{3,40}/kind\.json", n):
                continue
            try:
                k = json.loads(z.read(n))
            except ValueError:
                refused.append({"kind": n, "why": ["not JSON"]})
                continue
            bad = check_kind(k)
            if bad:
                refused.append({"kind": str(k.get("zh"))[:40], "why": bad[:3]})
                continue
            d = store / "cases" / "kinds" / k["id"]
            if (d / "template.pptx").is_file():
                kept.append(k["zh"])
                continue
            d.mkdir(parents=True, exist_ok=True)
            (d / "kind.json").write_text(json.dumps(k, ensure_ascii=False, indent=1), "utf-8")
            done.append(k["zh"])
        pages = 0
        if "templates/templates.sqlite" in z.namelist():
            t = store / "cases" / "templates"
            (t / "polished").mkdir(parents=True, exist_ok=True)
            for n in z.namelist():
                if n == "templates/templates.sqlite" or re.fullmatch(r"templates/polished/[\w.+-]+\.jpg", n):
                    (t / n.removeprefix("templates/")).write_bytes(z.read(n))
            from .. import kb_fill
            pages = len(kb_fill.polished(t))
    return {"installed": done, "refused": refused, "kept_yours": kept, "templates": pages}


def install_once(store: Path, folder: Path, log=print) -> None:
    """Packs that lie next to the program are taken on start, each one once."""
    seen = store / "cases" / "packs.json"
    try:
        have = json.loads(seen.read_text("utf-8"))
    except (OSError, ValueError):
        have = []
    for f in sorted(folder.glob("cases-pack*.zip")):
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        if h in have:
            continue
        try:
            r = install(store, f.read_bytes())
            log(f"{f.name}: {len(r['installed'])} deck types, {r['templates']} company pages" + (f", {len(r['refused'])} refused" if r["refused"] else ""))
            have.append(h)
        except ValueError as e:
            log(f"{f.name}: {e}")
    if have:
        seen.parent.mkdir(parents=True, exist_ok=True)
        seen.write_text(json.dumps(have), "utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="share")
    ap.add_argument("cmd", choices=("merge", "install", "give"))
    ap.add_argument("path", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--templates", type=Path, help="merge: a folder made by kb_polish export, to send the redrawn company pages along")
    ap.add_argument("--store", type=Path, default=Path.home() / ".deck-studio")
    a = ap.parse_args(argv)
    if a.cmd == "merge":
        r = merge(a.path, a.out or a.path / f"cases-pack-{dt.date.today():%Y%m%d}.zip", templates=a.templates)
        return 1 if r["refused"] else 0
    print(json.dumps(install(a.store, a.path.read_bytes()) if a.cmd == "install" else give(a.store, a.path), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
