"""The independent test: a model writes the papers of an invented project in its own words and layout, and the reader has to cope.

    python -m deck_engine.studio.cases.foreign OUT -n 12 [--seed 900]      write them (needs a model)
    python -m deck_engine.studio.cases.foreign OUT --measure               read them back and compare

The model only sees invented facts and never the reader's label lists, so its papers show what the rules miss.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
from pathlib import Path

from . import simulate as S

SYSTEM = """You write realistic business papers for an INVENTED IT infrastructure delivery project, to test a document reader. Use only the facts given. Every paper must hold every fact listed for it, exactly (same numbers and dates, any date style you like, English or Chinese as told).
Choose your own labels, headings, order, sentences and table columns, the way different companies really write; do not write every paper the same way. Prefer wording a real person at that kind of company would use.
JSON only: {"papers": [{"role": "...", "name": "file name without extension", "format": "docx" | "xlsx" | "pdf", "parts": [{"h": "heading"} | {"p": "paragraph"} | {"list": ["..."]} | {"table": [["header", ...], ["cell", ...]]} | {"kv": [["label", "value"], ...]}]}]}"""
ROLES = {"po": "purchase order from the buyer: po_no, po_date, customer, project, amount, ma_years, ma_start, boq (name, model, qty, unit price, amount), payment",
         "minutes": "minutes of the solution review: project, decision, arrival, accept_date, conditions (what, owner, due date, status)",
         "survey": "site survey: rack_limit (power limit per rack), total_limit (power available on site), rack_free, cooling, floor (floor load limit), as a table of item, need, found, result",
         "plan": "delivery plan: milestones (arrival, install_start, accept_date, final_date, with start and end and owner), raci (who does what: vendor, customer, subcontractor), team effort",
         "sow": "statement of work: needs, scope_in, scope_out, sla, os, acceptance cases (case, method, criteria)",
         "design": "solution design: racks, rack_kw, total_kw, weight (per rack), network, os", "risk": "risk register: risk, level, action, owner, due"}
HOLDS = {"po": ["customer", "project", "po_no", "po_date", "amount", "ma_years", "ma_start"], "minutes": ["decision"], "survey": ["rack_limit", "total_limit", "rack_free", "cooling", "floor"],
         "plan": ["arrival", "install_start", "accept_date", "final_date"], "sow": ["sla", "os"], "design": ["racks", "rack_kw", "total_kw", "weight", "network"]}


def facts(t: dict, i: int) -> dict:
    w = lambda v: v[i] if isinstance(v, tuple) else v.isoformat() if hasattr(v, "isoformat") else v      # noqa: E731
    f = {x: w(t[x]) for x in ("customer", "project", "po_no", "po_date", "arrival", "install_start", "accept_date", "final_date", "ma_start", "ma_years", "sla", "racks", "rack_free", "rack_kw", "rack_limit", "total_kw", "total_limit", "cooling", "floor", "weight", "os", "network", "decision")}
    f["amount"] = f"{t['cur']} {t['amount']}"
    f["boq"] = [{"name": w(b["name"]), "model": b["model"], "qty": b["qty"], "unit_price": b["price"], "amount": b["amount"], "group": w(b["group"])} for b in t["boq"]]
    f["payment"] = [{"stage": w(a), "percent": p, "condition": w(c)} for a, p, c in t["payment"]]
    f["conditions"] = [{"what": w(a), "owner": o, "due": w(d)} for a, o, d in t["conditions"]]
    f["raci"] = [{"task": (z, e)[i], "vendor": a, "customer": b, "subcontractor": c} for z, e, a, b, c in t["raci"]]
    f["team"] = [{"role": w(a), "people": b, "days": c} for a, b, c in t["team"]]
    f["cases"] = [{"case": (x[0], x[1])[i], "method": (x[2], x[3])[i], "criteria": (x[4], x[5])[i]} for x in t["cases"]]
    f["risks"] = [{k: w(v) for k, v in x.items()} for x in t["risks"]]
    f["scope_in"], f["scope_out"], f["needs"] = ([w(x) for x in t[n]] for n in ("scope_in", "scope_out", "needs"))
    return f


def clean_project(seed: int) -> dict:
    """A project without problems on purpose: here the reader is tested, not the checks."""
    for s in range(seed * 40, seed * 40 + 40):
        t = S.make(s)
        if not t["problems"]:
            return t
    raise ValueError(seed)


def to_file(p: dict, lang: str) -> tuple[str, bytes]:
    import random
    w = S.W(random.Random(1), lang)
    fmt = p.get("format") if p.get("format") in ("docx", "xlsx", "pdf") else "docx"
    name = re.sub(r'[\\/:*?"<>|]+', " ", str(p.get("name") or p["role"]))[:60] + "." + fmt
    parts = [x for x in p.get("parts") or [] if isinstance(x, dict)]
    tab = lambda x: [[("" if c is None else str(c)) for c in r] for r in (x.get("table") or x.get("kv") or [])]      # noqa: E731
    if fmt == "docx":
        d = S._docx(name[:-5], w)
        for x in parts:
            if x.get("h"):
                d.add_heading(str(x["h"]), 1)
            elif x.get("p"):
                d.add_paragraph(str(x["p"]))
            elif x.get("list"):
                for i in x["list"]:
                    d.add_paragraph(str(i), style="List Bullet")
            elif tab(x):
                r = tab(x)
                n = max(len(q) for q in r)
                r = [q + [""] * (n - len(q)) for q in r]
                S._table(d, r[0], r[1:])
        return name, S._save(d)
    if fmt == "pdf":
        flow = []
        for x in parts:
            flow += [str(x["h"])] if x.get("h") else [str(x["p"])] if x.get("p") else [f"- {i}" for i in x["list"]] if x.get("list") else [tab(x)] if tab(x) else []
        return name, S._pdf(name[:-4], w, flow)
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active

    def cell(c):
        return float(c) if re.fullmatch(r"\d+\.\d+", c) else int(c) if re.fullmatch(r"\d{1,9}", c) else c
    for x in parts:
        if x.get("h") or x.get("p"):
            ws.append([str(x.get("h") or x["p"])])
        elif x.get("list"):
            for i in x["list"]:
                ws.append([str(i)])
        else:
            for r in tab(x):
                ws.append([cell(c) for c in r])
            ws.append([])
    return name, S._save(wb)


def write_one(out: Path, seed: int) -> str:
    from ..kb_fill import ask as model_ask
    lang = "zh" if seed % 3 else "en"
    d = out / f"foreign-{seed}"
    if (d / "papers.json").is_file():
        return f"{seed} there"
    t = clean_project(seed)
    f = facts(t, 0 if lang == "zh" else 1)
    got = []
    for roles in (["po", "minutes", "survey", "plan"], ["sow", "design", "risk"]):
        ask = f"Language: {'Chinese (English labels here and there are fine)' if lang == 'zh' else 'English'}\nCompany style no. {seed} (vary formats: at least one docx, one xlsx, one pdf)\nPapers to write:\n" + "\n".join(f"- role {r}: {ROLES[r]}" for r in roles) + "\nFacts:\n" + json.dumps(f, ensure_ascii=False)
        got += model_ask(SYSTEM, ask, max_tokens=16000, need="papers")["papers"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "papers.json").write_text(json.dumps({"seed": t["seed"], "lang": lang, "papers": got}, ensure_ascii=False, indent=1), "utf-8")
    return f"{seed} {len(got)} papers"


def near(digs: list[dict], v) -> str:
    """Where the value stands in the papers, as written there: this is what the rules did not catch."""
    from . import papers as P
    vs = v if isinstance(v, tuple) else (v,)
    for d in digs:
        for r in d["rows"]:
            for c in r["cells"]:
                for x in vs:
                    if (isinstance(x, (int, float)) and P.number_of(c) == x) or (isinstance(x, dict) and (P.money_of(c) or (0,))[0] == x["n"]) or (isinstance(x, str) and (P.date_of(c) == x or len(x) > 3 and P.norm(x)[:7] in P.norm(c))):
                        return f"{d['role']} | " + " | ".join(y[:46] for y in r["cells"][:5])
    return "nowhere"


def measure(out: Path, read=None, model: bool = False) -> dict:
    """`read(k, name, blob)` defaults to the rules; pass the model-assisted reader to compare."""
    from . import agree
    from . import papers as P
    k = P.kind("dtrb")
    read = read or P.digest
    c = {"projects": 0, "papers": 0, "roles_right": 0, "fields": 0, "right": 0, "wrong": 0, "missing": 0, "rows": 0, "rows_right": 0, "rows_extra": 0, "items": 0, "items_right": 0}
    miss = []
    for f in sorted(out.glob("foreign-*/papers.json")):
        o = json.loads(f.read_text("utf-8"))
        t = S.make(o["seed"])
        key = S.answer_key(t)
        wrote = {p["role"] for p in o["papers"]}
        digs = []
        for p in o["papers"]:
            p["file"], blob = to_file(p, o["lang"])
            (f.parent / p["file"]).write_bytes(blob)
            g = read(k, p["file"], blob)
            c["papers"] += 1
            c["roles_right"] += g["role"] == p["role"]
            if g["role"] != p["role"]:
                miss.append(f"{f.parent.name} role {p['file']}: {g['role']}, should be {p['role']}")
            digs.append(g)
        c["projects"] += 1
        s = agree.settle(k, digs)
        if model:                       # the second reader: only for what the rules did not find, each with its quote
            from . import ai
            got = ai.find_facts(k, digs, [i for r_ in HOLDS for i in HOLDS[r_] if r_ in wrote and i not in s["fields"]])
            for i, g in got.items():
                next(d for d in digs if d["name"] == g["paper"])["fields"].setdefault(i, []).append(g)
            s = agree.settle(k, digs)
        for role, ids in HOLDS.items():
            for fid in ids if role in wrote else []:
                v, g = key["fields"][fid], s["fields"].get(fid)
                c["fields"] += 1
                ok = g and any(P.same(g["value"], x) or isinstance(x, str) and len(x) > 3 and P.norm(x) in P.norm(str(g["value"])) for x in (v if isinstance(v, tuple) else (v,)))
                c["right" if ok else "wrong" if g else "missing"] += 1
                if not ok:
                    miss.append(f"{f.parent.name} {fid}: " + (f"read {g['value']!r} from {g['paper']} {g['loc']} ({g['how']} {g['label']!r}), " if g else "missing, ") + f"should be {v!r}. near: {near(digs, v)}")
        first = {"boq": "name", "payment": "name", "raci": "task", "risks": "risk", "cases": "case", "conditions": "cond", "team": "role"}
        frm = {"boq": "po", "payment": "po", "raci": "plan", "risks": "risk", "cases": "sow", "conditions": "minutes", "team": "plan", "milestones": "plan", "site": "survey"}
        for tid, role in frm.items():
            if role not in wrote:
                continue
            want = key["tables"][tid]
            got = (s["tables"].get(tid) or {}).get("rows") or []
            n = want if isinstance(want, int) else len(want)
            if isinstance(want, int):       # counted, the model may merge or add a line
                n, good = 4, min(4, len(got))
            else:
                good = 0
                for x in want:
                    nm = x[0] if isinstance(x[0], tuple) else x
                    hit = next((g for g in got if any(P.norm(y)[:6] in P.norm(g.get(first[tid]) or "") for y in nm)), None)
                    good += hit is not None and (tid != "boq" or P.number_of(hit.get("qty") or "") == x[1])
            c["rows"] += n
            c["rows_right"] += good
            c["rows_extra"] += max(0, len(got) - max(n, 6 if isinstance(want, int) else n))
            if good < n:
                miss.append(f"{f.parent.name} table {tid}: {good} of {n}, read {len(got)} rows, head {(s['tables'].get(tid) or {}).get('head')}. near: {near(digs, (want[0][0] if isinstance(want[0][0], tuple) else want[0])) if not isinstance(want, int) else ''}. heads: {[' | '.join(x[:14] for x in r['cells']) for d in digs if d['role'] == role for i, r in enumerate(d['rows']) if len(r['cells']) > 2 and r['t'] and (i == 0 or d['rows'][i - 1]['t'] != r['t'])][:4]}")
        for lid in ("scope_in", "scope_out", "needs") if "sow" in wrote else ():
            got = (s["lists"].get(lid) or {}).get("items") or []
            c["items"] += len(key["lists"][lid])
            good = sum(any(P.norm(y)[:6] in P.norm(g) for g in got for y in x) for x in key["lists"][lid])
            c["items_right"] += good
            if good < len(key["lists"][lid]):
                miss.append(f"{f.parent.name} list {lid}: {good} of {len(key['lists'][lid])}, read {got[:4]}. heads: {[r['cells'][0][:24] for d in digs if d['role'] == 'sow' for r in d['rows'] if len(r['cells']) == 1 and len(r['cells'][0]) < 26][:14]}")
    return {"counts": c, "miss": miss}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="foreign")
    ap.add_argument("out", type=Path)
    ap.add_argument("-n", type=int, default=12)
    ap.add_argument("--seed", type=int, default=900)
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--model", action="store_true", help="with --measure: a model looks for what the rules missed")
    a = ap.parse_args(argv)
    if not a.measure:
        with cf.ThreadPoolExecutor(6) as ex:
            for f in cf.as_completed([ex.submit(write_one, a.out, s) for s in range(a.seed, a.seed + a.n)]):
                print(f.result() if not f.exception() else f"failed: {type(f.exception()).__name__} {str(f.exception())[:200]}", flush=True)
    else:
        r = measure(a.out, model=a.model)
        print(json.dumps(r["counts"], ensure_ascii=False))
        print("\n".join(r["miss"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
