"""One value per field out of many papers: which paper wins, what conflicts, what is missing, and what a reviewer would ask.

The rules live in the kind (`wins`, `checks`). A conflict is never settled in silence: the winning paper's value is used, the
others are kept next to it and a question is asked. An answer of the user beats every paper and is marked as theirs.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import papers as P

HOW = {"label": 0, "row": 0, "milestone": 1, "next line": 1, "sum": 2, "sentence": 3}


def _best(found: list[dict]) -> dict:
    return min(found, key=lambda f: HOW.get(f["how"], 4))


def from_tables(k: dict, tables: dict, paper: dict) -> dict[str, list[dict]]:
    """Fields that stand in a table instead of on a line: dates in the milestone table, limits in the survey table."""
    out: dict[str, list[dict]] = {}
    for tid, (label, value, how) in {"milestones": ("name", "end", "milestone"), "site": ("item", "actual", "row")}.items():
        for r in (tables.get(tid) or {}).get("rows") or []:
            for f in k["fields"]:
                if tid == "milestones" and f["type"] != "date":
                    continue
                if tid == "site" and any(f["id"] in x for x in k.get("pairs") or []) and P.number_of(r.get("need") or "") is not None:
                    continue            # the pair rule has read this line, each side for its own field
                if P.label_hit(r.get(label, ""), f["alias"]):
                    raw = r.get("start") if tid == "milestones" and f["id"].endswith("_start") and r.get("start") else r.get(value, "")
                    v = P.typed(f["type"], raw or "")
                    if v:
                        out.setdefault(f["id"], []).append({"value": v[0], "show": v[1], "paper": paper["name"], "role": paper["role"], "loc": r.get("_loc") or "", "label": r[label][:60], "how": how})
    return out


VERSION = re.compile(r"[ _\-（(]*(?:v\s*\d+(?:\.\d+)*|20\d{6}|\d{4}|最终版?|终稿|final|副本|copy|\(\d+\))[)）]*(?=$|[ _\-.])", re.I)


def versions(papers: list[dict]) -> tuple[list[dict], list[dict]]:
    """The same paper in two versions: the newer one counts, the older is not a second opinion. -> (papers that count, what changed)"""
    by: dict[tuple, list[dict]] = {}
    for p in papers:
        st = Path(p["name"]).stem
        base = P.norm(VERSION.sub("", st))
        by.setdefault((p["role"], base) if base and base != P.norm(st) else (p["role"], p["name"]), []).append(p)
    out, notes = [], []
    for ps in by.values():
        if len(ps) == 1 or ps[0]["role"] == "photo":
            out += ps
            continue
        key = lambda p: [int(x) for x in re.findall(r"\d+", Path(p["name"]).stem)]      # noqa: E731
        ps.sort(key=key)
        new, old = ps[-1], ps[-2]
        out.append(new)
        ch = []
        for fid in new["fields"]:
            if old["fields"].get(fid) and not P.same(old["fields"][fid][0]["value"], new["fields"][fid][0]["value"]):
                ch.append({"id": fid, "old": old["fields"][fid][0]["show"], "new": new["fields"][fid][0]["show"]})
        notes.append({"new": new["name"], "old": [p["name"] for p in ps[:-1]], "changes": ch})
    return out, notes


def near_codes(papers: list[dict], boq: dict | None) -> list[dict]:
    """A model number on a page that differs from the configuration list in one digit: CE9885 on the page, CE9855 in the list."""
    if not boq:
        return []
    rx = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2,5})[- ]?(\d{4,5})(?![0-9])")
    have = {m[1] + m[2] for r in boq["rows"] for m in rx.finditer(" ".join(str(r.get(c) or "") for c in ("name", "model")))}
    out, seen = [], set()
    for p in papers:
        for r in p["rows"]:
            if P.SCAN in r["loc"]:
                continue
            for m in rx.finditer(" ".join(r["cells"])):
                c = m[1] + m[2]
                if c in have or c in seen or c[:4].isdigit():
                    continue
                twin = [h for h in have if len(h) == len(c) and h[:len(m[1])] == m[1] and sum(a != b for a, b in zip(h, c)) == 1]
                if twin:
                    seen.add(c)
                    out.append({"page": c, "list": twin[0], "loc": r["loc"], "paper": p["name"]})
    return out


def _amount(s) -> float | None:
    v = P.money_of(s) if s else None
    return v[0] if v else None


def CP_place(loc: str) -> str:
    m = re.search(r"(?:slide|page)\s*(\d+)", str(loc))
    return f"第{m[1]}页" if m else str(loc)


CJK = re.compile(r"[\u4e00-\u9fff]")


def settle(k: dict, papers: list[dict], answers: dict | None = None, extra: list[dict] = (), lang: str = "zh") -> dict:
    """{"fields": {id: {...}}, "tables", "lists", "conflicts", "checks", "questions"} from the digests of all papers."""
    answers = answers or {}
    order = {r: i for i, r in enumerate(k["roles"])}
    # documents brought back for a gap (a datasheet, a rule, an answer) are read by the writer, never taken as facts of the project
    use, changed = versions([p for p in papers if p["role"] not in ("deck", "photo") and not (k["roles"].get(p["role"]) or {}).get("ref")])
    # tables: the paper named first in `wins` that has one, else any
    tables: dict[str, dict] = {}
    for spec in k["tables"]:
        have = [dict(p["tables"][spec["id"]], role=p["role"]) for p in use if spec["id"] in p["tables"]]
        if have:
            tables[spec["id"]] = min(have, key=lambda t: (spec["wins"].index(t["role"]) if t["role"] in spec["wins"] else 9, -len(t["rows"])))
    lists: dict[str, dict] = {}
    for spec in k["lists"]:
        have = [dict(p["lists"][spec["id"]], role=p["role"]) for p in use if spec["id"] in p["lists"] and p["lists"][spec["id"]]["items"]]
        if have:
            lists[spec["id"]] = min(have, key=lambda t: spec["wins"].index(t["role"]) if t["role"] in spec["wins"] else 9)
    fields: dict[str, dict] = {}
    conflicts = []
    for f in list(k["fields"]) + list(extra):
        per = []
        for p in use:
            found = list(p["fields"].get(f["id"]) or []) + (from_tables(k, p["tables"], p).get(f["id"]) or [])
            if found:
                per.append(_best(found))
        wins = f.get("wins") or []
        per.sort(key=lambda x: (wins.index(x["role"]) if x["role"] in wins else 5 + order.get(x["role"], 9) / 100, HOW.get(x["how"], 4)))
        if f["type"] == "text" and len(per) > 1:       # the same name in two languages: the deck's own language goes on the slide
            per.sort(key=lambda x: (x["role"] not in wins, bool(CJK.search(str(x["value"]))) != (lang == "zh")))
        got = None
        if per:
            got = dict(per[0], others=[x for x in per[1:]], state="ok")
            # a paper that has no say in this field (not in `wins`) backs a value up but does not dispute it from a sentence
            clash = [x for x in per[1:] if not P.same(x["value"], got["value"]) and (x["role"] in wins or x["how"] != "sentence") and f["type"] != "text"]
            if f["type"] == "text" and f["id"] in ("project", "customer"):
                cjk = lambda v: bool(re.search(r"[\u4e00-\u9fff]", str(v)))      # noqa: E731  a name in the other language is not another name
                clash = [x for x in per[1:] if x["how"] == "label" and cjk(x["value"]) == cjk(got["value"]) and P.norm(x["value"]) not in P.norm(got["value"]) and P.norm(got["value"]) not in P.norm(x["value"])]
            if clash:
                got["state"] = "conflict"
                got["clash"] = clash
        a = answers.get(f["id"])
        if a not in (None, ""):
            v = P.typed(f["type"], a)
            if v:
                got = {"value": v[0], "show": v[1], "paper": "", "role": "you", "loc": "", "label": f["zh"], "how": "answer", "others": per, "state": "answered"}
        if got:
            fields[f["id"]] = got
            if got["state"] == "conflict":
                conflicts.append(f["id"])
    if "deal" in fields and "project" in fields:            # the opportunity number has a line of its own
        g = fields["project"]
        bare = P._clean(str(g["show"]).replace(str(fields["deal"]["show"]), "")).strip(" -_，,")
        if bare:
            fields["project"] = dict(g, value=bare, show=bare)
    boq = tables.get("boq")
    if boq:
        amounts = [(_amount(r.get("amount")), r) for r in boq["rows"]]
        nums = [a for a, _ in amounts if a is not None]
        src = {"paper": boq["paper"], "role": boq["role"], "loc": boq["loc"], "others": [], "state": "ok"}
        cur = (P.money_of(boq["head"].get("amount", "") + " 1") or (0, ""))[1] or ((fields.get("amount") or {}).get("value") or {}).get("cur", "")
        if nums and len(nums) == len(boq["rows"]):
            boq["sum"] = sum(nums)
            boq["cur"] = cur
            svc = [a for a, r in amounts if re.search(r"服务|维保|service|support|maintenance", (r.get("group") or r.get("name") or ""), re.I)]
            if svc and "service_amount" not in fields:
                fields["service_amount"] = dict(src, value={"n": sum(svc), "cur": cur}, show=f"{cur} {sum(svc):,.0f}".strip(), label="服务行合计", how="sum")
            if "amount" not in fields:
                fields["amount"] = dict(src, value={"n": sum(nums), "cur": cur}, show=f"{cur} {sum(nums):,.0f}".strip(), label="配置清单合计", how="sum")
    photos = sum(1 for p in papers if p["role"] == "photo") + sum(p.get("pictures") or 0 for p in papers if p["role"] == "survey")
    checks = [run_check(c, k, fields, tables, lists, use) for c in k["checks"]]
    # papers that disagree are the first thing a reviewer finds: a check of its own, so a deck never says "ready" over one
    for fid in conflicts:
        g = fields[fid]
        zh = next(f["zh"] for f in list(k["fields"]) + list(extra) if f["id"] == fid)
        checks.insert(0, {"id": "clash:" + fid, "zh": f"{zh}几份资料一致", "fix": f"{zh}对不上，先统一", "why": "评审人会逐份核对", "soft": False, "state": "fail",
                          "detail": "，".join(f"{Path(x['paper']).stem[:16]} 写 {x['show']}" for x in [g] + g["clash"][:2])})
    for x in near_codes(use, boq):
        checks.insert(0, {"id": "code:" + x["page"], "zh": "型号和配置清单一致", "fix": f"{x['page']} 改成 {x['list']}，或更新清单", "why": "型号差一位，备货和报价都会错", "soft": False, "state": "fail",
                          "detail": f"{Path(x['paper']).stem[:18]} {CP_place(x['loc'])}写 {x['page']}，配置清单是 {x['list']}"})
    out = {"fields": fields, "tables": tables, "lists": lists, "conflicts": conflicts, "checks": checks, "photos": photos, "versions": changed}
    out["questions"] = questions(k, out, extra)
    return out


# ------------------------------------------------------------------ checks

def lines_of(tables: dict, papers: list[dict]) -> list[dict]:
    """Quantity of the same item in the order and in the configuration list."""
    by: dict[str, list] = {}
    for p in papers:
        t = p["tables"].get("boq")
        for r in (t or {}).get("rows") or []:
            q = P.number_of(r.get("qty") or "")
            key = P.norm(r.get("model") or "") or P.norm(r.get("name") or "")
            if q is not None and key:
                by.setdefault(key, []).append((p["role"], p["name"], q, r.get("name") or key))
    return [{"key": key, "rows": v} for key, v in by.items() if len({x[0] for x in v}) > 1 and len({x[2] for x in v}) > 1]


def run_check(c: dict, k: dict, fields: dict, tables: dict, lists: dict, papers: list[dict]) -> dict:
    r = {"id": c["id"], "zh": c["zh"], "fix": c.get("fix") or c["zh"], "why": c["why"], "soft": bool(c.get("soft")), "state": "unknown", "detail": ""}
    kind = c["kind"]
    val = lambda i: (fields.get(i) or {}).get("value")      # noqa: E731
    text = " \n".join(" ".join(x["cells"]) for p in papers for x in p["rows"])
    if kind == "has":
        ok = c["of"] in fields or c["of"] in tables or c["of"] in lists
        r.update(state="pass" if ok else "fail", detail="" if ok else "资料里没有找到")
    elif kind in ("filled", "col", "mention"):
        t = tables.get(c["of"])
        if t:
            if kind == "mention":
                hit = [x for x in t["rows"] if re.search(c["words"], " ".join(str(v) for v in x.values()), re.I)]
                r.update(state="pass" if hit else "fail", detail="" if hit else "表里没有这一行")
            elif c["col"] not in t["head"]:
                r.update(state="fail", detail=f"表里没有“{c['zh'][-12:]}”这一列" if kind == "filled" else "表里没有这一列")
            elif kind == "col":
                r["state"] = "pass"
            else:
                bad = [str(next((v for kk, v in x.items() if v and not kk.startswith("_")), ""))[:24] for x in t["rows"] if P.EMPTY.match(x.get(c["col"]) or "")]
                r.update(state="fail" if bad else "pass", detail="空着：" + "、".join(bad[:4]) if bad else "")
    elif kind == "says":
        if re.search(c["words"], text, re.I | re.S):
            r["state"] = "pass"
        elif re.search(c["when"], text, re.I):
            r.update(state="fail", detail="资料里提到 POC，但没有这句话")
    elif kind == "le":
        a, b = val(c["a"]), val(c["b"])
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            n = {f["id"]: f for f in k["fields"]}
            r.update(state="pass" if a <= b else "fail", detail=f"{n[c['a']]['zh']} {a:g}，{n[c['b']]['zh']} {b:g}")
    elif kind == "order":
        have = [(i, val(i)) for i in c["of"] if val(i)]
        if len(have) > 1:
            n = {f["id"]: f["zh"] for f in k["fields"]}
            bad = [f"{n[a]} {x} 晚于 {n[b]} {y}" for (a, x), (b, y) in zip(have, have[1:]) if x > y]
            r.update(state="fail" if bad else "pass", detail="；".join(bad))
    elif kind == "sum100":
        t = tables.get(c["of"])
        n = [P.number_of(x.get(c["col"]) or "") for x in (t or {}).get("rows") or []]
        if n and None not in n:
            s = sum(n)
            r.update(state="pass" if abs(s - 100) < .01 or abs(s - 1) < 1e-4 else "fail", detail="" if abs(s - 100) < .01 or abs(s - 1) < 1e-4 else f"合计 {s:g}%")
    elif kind == "sumeq":
        t, a = tables.get(c["of"]), val(c["to"])
        if t and t.get("sum") is not None and a and (fields[c["to"]].get("how") != "sum"):
            ok = abs(t["sum"] - a["n"]) <= max(1.0, a["n"] * 1e-4)
            r.update(state="pass" if ok else "fail", detail=f"清单合计 {t['sum']:,.0f}，订单 {a['n']:,.0f}")
    elif kind == "qty":
        roles = {p["role"] for p in papers if "boq" in p["tables"]}
        if len(roles) > 1:
            bad = lines_of(tables, papers)
            r.update(state="fail" if bad else "pass", detail="；".join(f"{x['rows'][0][3][:20]}：" + "，".join(f"{y[1][:24]} 写 {y[2]:g}" for y in x["rows"]) for x in bad[:3]))
    return r


# ------------------------------------------------------------------ questions

def questions(k: dict, s: dict, extra: list[dict] = (), most: int = 12) -> list[dict]:
    """What to ask, the ones that change the deck first. {"id", "ask", "why", "options": [{"value", "from"}], "kind"}"""
    qs = []
    for f in list(k["fields"]) + list(extra):
        g = s["fields"].get(f["id"])
        if g and g["state"] == "conflict":
            opts = [{"value": g["show"], "from": f"{g['paper']}，{g['loc']}"}]
            for x in g["clash"]:
                if all(o["value"] != x["show"] for o in opts):
                    opts.append({"value": x["show"], "from": f"{x['paper']}，{x['loc']}"})
            qs.append((0, {"id": f["id"], "kind": "conflict", "ask": f"{f['zh']}：几份资料写得不一样，用哪个？", "why": f"现在先用“{g['show']}”（{k['roles'][g['role']]['zh']} 优先）", "options": opts}))
        elif not g and f.get("must"):
            qs.append((1, {"id": f["id"], "kind": "missing", "ask": f["ask"], "why": "资料里没有找到", "options": []}))
        elif not g and f.get("ask"):
            qs.append((3, {"id": f["id"], "kind": "missing", "ask": f["ask"], "why": "资料里没有找到", "options": []}))
    for t in list(k["tables"]) + list(k["lists"]):
        if t.get("must") and t["id"] not in s["tables"] and t["id"] not in s["lists"]:
            qs.append((2, {"id": t["id"], "kind": "paper", "ask": t["ask"], "why": "没有它，这一页会空着", "options": []}))
    for c in s["checks"]:
        if c["state"] == "fail" and not c["soft"] and c["id"] in ("boq_sum", "qty", "rack_power", "dates", "risk_owner", "risk_due", "case_criteria", "poc"):
            qs.append((0 if c["id"] in ("boq_sum", "qty", "rack_power", "dates") else 2, {"id": "check:" + c["id"], "kind": "check", "ask": f"{c['zh']}：{c['detail']}", "why": c["why"], "options": []}))
    return [q for _, q in sorted(qs, key=lambda x: x[0])][:most]
