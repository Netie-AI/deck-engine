"""Caption the pictures kb_extract pulled out, so a model can find a picture by what it shows.

    python -m deck_engine.studio.kb_caption run --bundle /out [--url URL] [--model M] [--budget 900]
    python -m deck_engine.studio.kb_caption find --bundle /out "server rack data centre"

Reads <bundle>/kb.sqlite (assets, read-only) and <bundle>/_assets/<file>, asks a vision model on an
OpenAI-style endpoint for one JSON label per picture, and stores it in <bundle>/labels.sqlite, table
asset_labels (its own file: kb_extract rebuilds kb.sqlite by swapping the file, which would wipe it):
what (zh), what_en, kind, subjects, has_text, good_for, model, at. Resumable: a labelled picture
is never sent again. Logos and small icons are skipped (icons are kept by palette and shape).

Company pictures stay inside: the endpoint must be local (localhost, a private address, a bare
container name such as netie-ollama) or a Huawei host. Anything else is refused before a byte is
sent. Defaults come from KB_VISION_URL and KB_VISION_MODEL. Studio family (law 3): the engine
itself never imports this.
"""
from __future__ import annotations

import argparse
import base64
import io
import ipaddress
import json
import os
import re
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

KINDS = ("photo", "device", "diagram", "chart", "screenshot", "people", "building", "map", "illustration", "other")
PROMPT = (
    "You label pictures taken from work slides so a designer can reuse them. Reply with JSON only:\n"
    '{"what": "<one short Chinese phrase: what the picture shows>", '
    '"what_en": "<same in English, under 12 words>", '
    '"kind": "<one of: ' + "|".join(KINDS) + '>", '
    '"subjects": ["<up to 5 short English nouns>"], '
    '"has_text": <true if words or numbers are readable in it>, '
    '"good_for": ["<up to 3 slide uses, e.g. cover background, product page, team page>"]}\n'
    "Never name or guess who a person is. Do not copy text that appears in the picture."
)
MIN_SIDE = 128          # smaller pictures are icons; the palette already describes them
MAX_SIDE = int(os.environ.get("KB_VISION_SIDE", "448"))   # CPU vision cost grows with pixels


def endpoint_allowed(url: str) -> bool:
    """Local or Huawei only, so company pictures never reach an outside service."""
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    if host == "localhost" or host.endswith(".huawei.com") or "." not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def _data_uri(path: Path) -> str:
    try:
        from PIL import Image
        im = Image.open(path)
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        if im.mode not in ("RGB", "L"):
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.convert("RGBA").split()[-1])
            im = bg
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        raw, mime = buf.getvalue(), "image/jpeg"
    except ImportError:
        raw, mime = path.read_bytes(), "image/" + path.suffix.lstrip(".").replace("jpg", "jpeg")
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


KIND_WORDS = (("chart", ("chart", "graph", "plot", "bar ", "pie ")), ("screenshot", ("screenshot", "screen", "interface", "website")),
              ("diagram", ("diagram", "flowchart", "architecture", "schematic")), ("map", ("map ",)),
              ("people", ("people", "person", "man ", "woman", "group of", "team")),
              ("building", ("building", "office", "skyline", "tower", "room")),
              ("device", ("server", "rack", "computer", "device", "machine", "cable", "chip", "equipment", "cabinet")),
              ("illustration", ("illustration", "cartoon", "drawing", "icon", "vector")))
STOP = set("the a an of in on with and is are this that to at by for from its it image picture shows photo there".split())


def _from_sentence(text: str) -> dict:
    """A plain caption (e.g. Florence-2) as a label: kind and subjects guessed from its words."""
    t = " ".join((text or "").split())
    if len(t) < 8:
        raise ValueError("caption too short")
    low = " " + t.lower() + " "
    kind = next((k for k, words in KIND_WORDS if any(w in low for w in words)), "photo")
    words = [w for w in re.findall(r"[a-z][a-z-]{3,}", low) if w not in STOP]
    subjects = list(dict.fromkeys(words))[:5]
    return {"what": "", "what_en": t[:120], "kind": kind, "subjects": subjects,
            "has_text": bool(re.search(r"\b(text|words|written|reads|title|label)\b", low)), "good_for": []}


def parse_label(text: str) -> dict:
    """First JSON object in the reply, cleaned to the known fields; a reply with no JSON is read as a
    plain caption. Raises ValueError when there is neither."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return _from_sentence(text)
    d = json.loads(m.group(0))
    kind = str(d.get("kind", "other")).lower().strip()
    return {
        "what": str(d.get("what", ""))[:60],
        "what_en": str(d.get("what_en", ""))[:120],
        "kind": kind if kind in KINDS else "other",
        "subjects": [str(s)[:30] for s in (d.get("subjects") or [])][:5],
        "has_text": bool(d.get("has_text")),
        "good_for": [str(s)[:40] for s in (d.get("good_for") or [])][:3],
    }


def ask(url: str, model: str, image: Path, timeout: float = float(os.environ.get("KB_VISION_TIMEOUT", "600"))) -> dict:
    body = {"model": model, "temperature": 0.1, "max_tokens": 300,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": _data_uri(image)}}]}]}
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        reply = json.load(r)
    return parse_label(reply["choices"][0]["message"]["content"])


def _db(bundle: Path) -> sqlite3.Connection:
    """labels.sqlite, with the current kb.sqlite attached read-only as kb."""
    db = sqlite3.connect(f"file:{bundle / 'labels.sqlite'}", timeout=30, uri=True)
    db.execute("create table if not exists asset_labels(id text primary key, what text, what_en text, kind text,"
               " subjects text, has_text int, good_for text, model text, at text, error text)")
    db.execute("attach database ? as kb", (f"file:{bundle / 'kb.sqlite'}?mode=ro",))
    return db


def todo(db: sqlite3.Connection) -> list[tuple]:
    return db.execute(
        "select a.id, a.file from kb.assets a left join asset_labels l on l.id = a.id"
        " where a.reusable = 1 and a.kind != 'icon' and min(a.w, a.h) >= ? and (l.id is null or l.error is not null)"
        " order by a.w * a.h desc", (MIN_SIDE,)).fetchall()


def run(bundle: Path, url: str, model: str, budget: float = 900, ask_fn=ask) -> dict:
    if not endpoint_allowed(url):
        raise SystemExit(f"refused: {urlparse(url).hostname} is not local or Huawei; pictures stay inside")
    db = _db(bundle)
    t0, done, errors = time.time(), 0, 0
    queue = todo(db)
    for aid, file in queue:
        if budget and time.time() - t0 > budget:
            break
        at = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            lab = ask_fn(url, model, bundle / "_assets" / file)
            db.execute("insert or replace into asset_labels values(?,?,?,?,?,?,?,?,?,null)",
                       (aid, lab["what"], lab["what_en"], lab["kind"], json.dumps(lab["subjects"], ensure_ascii=False),
                        int(lab["has_text"]), json.dumps(lab["good_for"], ensure_ascii=False), model, at))
            done += 1
        except Exception as e:  # noqa: BLE001 one bad picture never stops the run; it is retried next time
            db.execute("insert or replace into asset_labels(id, model, at, error) values(?,?,?,?)",
                       (aid, model, at, f"{type(e).__name__}: {str(e)[:200]}"))
            errors += 1
        db.commit()
    left = len(todo(db))
    labelled = db.execute("select count(*) from asset_labels where error is null").fetchone()[0]
    return {"labelled_now": done, "errors_now": errors, "labelled_total": labelled, "left": left,
            "seconds": round(time.time() - t0)}


def find(bundle: Path, query: str, limit: int = 12) -> list[dict]:
    """Pictures whose label matches the most query words (Chinese phrase, English, subjects, uses)."""
    db = _db(bundle)
    words = [w for w in re.split(r"[\s,;]+", query.lower()) if w]
    out = []
    for aid, file, what, en, kind, subj, uses in db.execute(
            "select l.id, a.file, l.what, l.what_en, l.kind, l.subjects, l.good_for from asset_labels l"
            " join kb.assets a on a.id = l.id where l.error is null"):
        hay = " ".join([what or "", en or "", kind or "", subj or "", uses or ""]).lower()
        score = sum(1 for w in words if w in hay)
        if score:
            out.append({"id": aid, "file": "_assets/" + file, "what": what, "what_en": en, "kind": kind,
                        "subjects": json.loads(subj or "[]"), "score": score})
    return sorted(out, key=lambda r: -r["score"])[:limit]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--bundle", required=True)
    r.add_argument("--url", default=os.environ.get("KB_VISION_URL", "http://127.0.0.1:11434/v1"))
    r.add_argument("--model", default=os.environ.get("KB_VISION_MODEL", "qwen2.5vl:3b"))
    r.add_argument("--budget", type=float, default=900)
    f = sub.add_parser("find")
    f.add_argument("--bundle", required=True)
    f.add_argument("query")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(json.dumps(run(Path(a.bundle), a.url, a.model, a.budget)))
    else:
        print(json.dumps(find(Path(a.bundle), a.query), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
