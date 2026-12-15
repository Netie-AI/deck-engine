"""One card per KB asset and per page, written by Claude (Claude Code CLI on the owner's subscription).

    python3 kb_cards.py run    --bundle /kb [--level both|asset|page] [--model sonnet] [--batch 10] [--workers 3]
    python3 kb_cards.py check  --bundle /kb [--model opus] [--sample 0.1]
    python3 kb_cards.py status --bundle /kb
    python3 kb_cards.py find   --bundle /kb "server rack"

A card says what the thing is and how to use it, so a model or a person can pick, combine and improve
assets without opening the original: pillar, kind, what (zh), what_en, nature, intent, use_for,
how_to_use, pairs_with, improve, keywords, has_text, quality 1-5. Cards live in <bundle>/cards.sqlite
(table cards); picture cards are also written to labels.sqlite asset_labels so `kb_caption find` keeps working.

Model path: `claude -p --model <m> --allowedTools Read`, which reads the picture files itself. Run it in a
container that has the Claude Code CLI and CLAUDE_CODE_OAUTH_TOKEN (no API key, no outside endpoint of ours).
Owner decision, 15 Dec 2026: Huawei KB pictures may be captioned by Claude (Sonnet, Opus spot-check); he
accepted the risk. The local-only guard in kb_caption.py stays for every other endpoint.

Resumable: a card is never asked for again unless it has an error. Stdlib only. Studio family (law 3).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PILLARS = ("Huawei", "Netie", "Personal", "Projects", "Reference")
KINDS = ("photo", "device", "diagram", "chart", "table", "screenshot", "people", "building", "map",
         "illustration", "cover", "text", "kpi", "other")
FIELDS = ("pillar", "kind", "what", "what_en", "nature", "intent", "use_for", "how_to_use", "pairs_with",
          "improve", "keywords", "has_text", "quality")

CARD_SPEC = (
    'For each item, Read the file, then output one JSON object:\n'
    '{"id": "<the id given>", "pillar": "<' + "|".join(PILLARS) + '>", '
    '"kind": "<' + "|".join(KINDS) + '>", '
    '"what": "<short Chinese phrase: what it shows>", "what_en": "<same in English, under 14 words>", '
    '"nature": "<what kind of material this is, e.g. product render, layered architecture diagram, '
    'monthly KPI page, section divider>", '
    '"intent": "<the message or job it was made for, one line>", '
    '"use_for": ["<up to 3 concrete slide or document uses>"], '
    '"how_to_use": "<one line: how to reuse it well (crop, placement, what text to put beside it)>", '
    '"pairs_with": ["<up to 3 kinds of pages or assets it combines well with>"], '
    '"improve": "<one line: how to make it better, or what to merge it with>", '
    '"keywords": ["<up to 6 search words, English or Chinese>"], '
    '"has_text": <true if readable words or numbers are in it>, '
    '"quality": <1-5: design quality and how reusable it is>}\n'
    "Rules: never name or guess who a person is; do not copy more than 8 words of text from the item; "
    "no phone numbers, emails or staff IDs. Huawei products and slides are pillar Huawei; bought design "
    "templates are Reference."
)


def db(bundle: Path) -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{bundle / 'cards.sqlite'}", timeout=60, uri=True)
    c.execute("create table if not exists cards(id text primary key, level text, file text, kb_set text,"
              " pillar text, kind text, what text, what_en text, nature text, intent text, use_for text,"
              " how_to_use text, pairs_with text, improve text, keywords text, has_text int, quality int,"
              " model text, at text, error text, check_model text, check_score int, check_note text)")
    c.execute("attach database ? as kb", (f"file:{bundle / 'kb.sqlite'}?mode=ro",))
    return c


def todo(c: sqlite3.Connection, level: str) -> list[tuple]:
    rows: list[tuple] = []
    if level in ("both", "asset"):
        rows += c.execute(
            "select a.id, '_assets/' || a.file, 'asset', '', '' from kb.assets a left join cards x on x.id = a.id"
            " where a.reusable = 1 and a.kind != 'icon' and min(a.w, a.h) >= 128"
            " and (x.id is null or x.error is not null)").fetchall()
    if level in ("both", "page"):
        rows += c.execute(
            "select p.ref, p.page_jpg, 'page', coalesce(p.archetype,''), coalesce(p.kb_set,'') from kb.pages p"
            " left join cards x on x.id = p.ref where p.page_jpg is not null and (x.id is null or x.error is not null)"
        ).fetchall()
    return rows


def claude(prompt: str, model: str, timeout: int = 900) -> str:
    cmd = ["claude", "-p", prompt, "--model", model, "--allowedTools", "Read", "--output-format", "json"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    out = json.loads(r.stdout or "{}")
    if out.get("is_error") or "result" not in out:
        raise RuntimeError((out.get("result") or r.stderr or "no result")[:300])
    return out["result"]


def parse_cards(text: str) -> list[dict]:
    """JSON objects in the reply (an array, or one object per line)."""
    m = re.search(r"\[.*\]", text or "", re.S)
    if m:
        try:
            return [d for d in json.loads(m.group(0)) if isinstance(d, dict)]
        except json.JSONDecodeError:
            pass
    out = []
    for m in re.finditer(r"\{[^{}]*\}", text or "", re.S):
        try:
            out.append(json.loads(m.group(0)))
        except json.JSONDecodeError:
            continue
    return out


def clean(d: dict) -> dict:
    lst = lambda v, n, w: [str(s)[:w] for s in (v or []) if str(s).strip()][:n] if isinstance(v, list) else []
    kind = str(d.get("kind", "other")).lower().strip()
    pillar = str(d.get("pillar", "Huawei")).strip().title()
    try:
        q = max(1, min(5, int(d.get("quality", 3))))
    except (TypeError, ValueError):
        q = 3
    return {"pillar": pillar if pillar in PILLARS else "Huawei", "kind": kind if kind in KINDS else "other",
            "what": str(d.get("what", ""))[:80], "what_en": str(d.get("what_en", ""))[:160],
            "nature": str(d.get("nature", ""))[:120], "intent": str(d.get("intent", ""))[:200],
            "use_for": lst(d.get("use_for"), 3, 60), "how_to_use": str(d.get("how_to_use", ""))[:200],
            "pairs_with": lst(d.get("pairs_with"), 3, 60), "improve": str(d.get("improve", ""))[:200],
            "keywords": lst(d.get("keywords"), 6, 30), "has_text": bool(d.get("has_text")), "quality": q}


def save(c: sqlite3.Connection, bundle: Path, row: tuple, card: dict | None, model: str, err: str | None):
    rid, file, level, _arch, kb_set = row
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    if card is None:
        c.execute("insert into cards(id, level, file, kb_set, model, at, error) values(?,?,?,?,?,?,?)"
                  " on conflict(id) do update set error=excluded.error, at=excluded.at", (rid, level, file, kb_set, model, now, err))
        return
    vals = [rid, level, file, kb_set] + [json.dumps(card[f], ensure_ascii=False) if isinstance(card[f], list)
                                         else int(card[f]) if isinstance(card[f], bool) else card[f] for f in FIELDS]
    c.execute("insert or replace into cards(id, level, file, kb_set, " + ", ".join(FIELDS) + ", model, at, error)"
              " values(" + ",".join("?" * (4 + len(FIELDS) + 3)) + ")", vals + [model, now, None])
    if level == "asset":  # keep kb_caption find working
        lab = sqlite3.connect(str(bundle / "labels.sqlite"), timeout=60)
        lab.execute("create table if not exists asset_labels(id text primary key, what text, what_en text, kind text,"
                    " subjects text, has_text int, good_for text, model text, at text, error text)")
        lab.execute("insert or replace into asset_labels values(?,?,?,?,?,?,?,?,?,null)",
                    (rid, card["what"], card["what_en"], card["kind"], json.dumps(card["keywords"][:5], ensure_ascii=False),
                     int(card["has_text"]), json.dumps(card["use_for"], ensure_ascii=False), "claude-" + model, now))
        lab.commit()
        lab.close()


def batch_prompt(bundle: Path, rows: list[tuple]) -> str:
    lines = []
    for rid, file, level, arch, kb_set in rows:
        hint = f" (a whole slide page; layout type guessed as {arch})" if level == "page" else " (a picture taken from a slide or document)"
        lines.append(f"- id {rid}: {bundle / file}{hint}")
    return ("You are cataloguing a company knowledge base of slides and pictures so people can reuse them.\n"
            + CARD_SPEC + "\nItems:\n" + "\n".join(lines)
            + "\nReply with a JSON array only, one object per item, same ids.")


def run(bundle: Path, level: str, model: str, size: int, workers: int, limit: int):
    c = db(bundle)
    rows = todo(c, level)[:limit or None]
    c.close()
    batches = [rows[i:i + size] for i in range(0, len(rows), size)]
    status = bundle / "cards-status.json"
    done = {"ok": 0, "err": 0}

    def one(b):
        try:
            got = {str(d.get("id")): d for d in parse_cards(claude(batch_prompt(bundle, b), model))}
            err = None
        except Exception as e:  # noqa: BLE001 - keep the loop going, the row keeps its error for a retry
            got, err = {}, f"{type(e).__name__}: {str(e)[:200]}"
        c2 = db(bundle)
        for r in b:
            d = got.get(str(r[0]))
            if d:
                save(c2, bundle, r, clean(d), model, None)
                done["ok"] += 1
            else:
                save(c2, bundle, r, None, model, err or "missing from reply")
                done["err"] += 1
        c2.commit()
        c2.close()
        status.write_text(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "todo": len(rows), **done,
                                      "model": model}, indent=1))

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, batches))
    print(json.dumps(done))


def check(bundle: Path, model: str, sample: float, redo_below: int = 4):
    """Opus looks at a sample of Sonnet cards next to the picture, scores 1-5, and rewrites any card under 4."""
    c = db(bundle)
    rows = c.execute("select id, file, level, coalesce(kb_set,''), " + ", ".join(FIELDS) +
                     " from cards where error is null and check_model is null and model != ?", (model,)).fetchall()
    random.seed(7)
    pick = [r for r in rows if random.random() < sample]
    for i in range(0, len(pick), 8):
        b = pick[i:i + 8]
        items = "\n".join(f"- id {r[0]}: {bundle / r[1]}\n  card: " +
                          json.dumps(dict(zip(FIELDS, r[4:])), ensure_ascii=False) for r in b)
        prompt = ("Check these knowledge-base cards. For each item, Read the file and judge the card: is it accurate, "
                  "specific and useful for reuse? Reply with a JSON array only: "
                  '[{"id": "...", "score": <1-5>, "note": "<one line>", "card": <a corrected card if score < '
                  f'{redo_below}, else null>}}]. A corrected card follows this spec:\n' + CARD_SPEC + "\nItems:\n" + items)
        try:
            res = {str(d.get("id")): d for d in parse_cards(claude(prompt, model))}
        except Exception as e:  # noqa: BLE001
            print("check batch failed:", e, file=sys.stderr)
            continue
        for r in b:
            d = res.get(str(r[0]))
            if not d:
                continue
            score = int(d.get("score") or 0)
            if score < redo_below and isinstance(d.get("card"), dict):
                save(c, bundle, (r[0], r[1], r[2], "", r[3]), clean(d["card"]), model, None)
            c.execute("update cards set check_model=?, check_score=?, check_note=? where id=?",
                      (model, score, str(d.get("note", ""))[:200], r[0]))
        c.commit()
    print(status_of(c))


def status_of(c: sqlite3.Connection) -> dict:
    q = lambda s: c.execute(s).fetchone()[0]
    return {"cards": q("select count(*) from cards where error is null"),
            "errors": q("select count(*) from cards where error is not null"),
            "pages": q("select count(*) from cards where level='page' and error is null"),
            "assets": q("select count(*) from cards where level='asset' and error is null"),
            "checked": q("select count(*) from cards where check_score is not null"),
            "check_avg": q("select round(avg(check_score),2) from cards where check_score is not null"),
            "redone": q("select count(*) from cards where check_score < 4"),
            "todo_assets": q("select count(*) from kb.assets a left join cards x on x.id=a.id where a.reusable=1 and"
                             " a.kind!='icon' and min(a.w,a.h)>=128 and (x.id is null or x.error is not null)"),
            "todo_pages": q("select count(*) from kb.pages p left join cards x on x.id=p.ref where p.page_jpg is not null"
                            " and (x.id is null or x.error is not null)")}


def find(bundle: Path, words: str, limit: int = 15) -> list[dict]:
    c = db(bundle)
    ws = [w.lower() for w in words.split() if w]
    out = []
    for r in c.execute("select id, level, file, pillar, kind, what, what_en, nature, intent, use_for, keywords, quality"
                       " from cards where error is null"):
        hay = " ".join(str(x) for x in r[3:]).lower()
        hit = sum(1 for w in ws if w in hay)
        if hit:
            out.append((hit, r))
    out.sort(key=lambda t: (-t[0], -(t[1][11] or 0)))
    return [dict(zip(("id", "level", "file", "pillar", "kind", "what", "what_en", "nature", "intent", "use_for",
                      "keywords", "quality"), r)) for _, r in out[:limit]]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["run", "check", "status", "find", "loop"])
    ap.add_argument("words", nargs="*")
    ap.add_argument("--bundle", default=os.environ.get("KB_BUNDLE", "/kb"))
    ap.add_argument("--level", default="both", choices=["both", "asset", "page"])
    ap.add_argument("--model", default=None)
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sample", type=float, default=0.1)
    a = ap.parse_args(argv)
    b = Path(a.bundle)
    if a.cmd == "run":
        run(b, a.level, a.model or "sonnet", a.batch, a.workers, a.limit)
    elif a.cmd == "check":
        check(b, a.model or "opus", a.sample)
    elif a.cmd == "status":
        print(json.dumps(status_of(db(b)), indent=1))
    elif a.cmd == "find":
        print(json.dumps(find(b, " ".join(a.words)), ensure_ascii=False, indent=1))
    elif a.cmd == "loop":  # all cards with Sonnet, then the Opus check, then every hour pick up new pages
        while True:
            run(b, a.level, a.model or "sonnet", a.batch, a.workers, 0)
            check(b, "opus", a.sample)
            time.sleep(3600)


if __name__ == "__main__":
    main()
