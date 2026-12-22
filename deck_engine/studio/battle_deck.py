"""Deck battle: many topics, packs, densities and seeds through the whole studio path, measured slide by slide.

    python -m deck_engine.studio.battle_deck --topics 24 --seed 7 -o out/battle-deck [--packs hw-report,consult]
                                             [--density dense|normal|mixed] [--web] [--only ID,ID]
    python -m deck_engine.studio.battle_deck --variants 4 --only q3-review -o out/variants   (one brief, 4 looks)

Each case is a brief (half Chinese, half English; public or fictional subjects only). From the seed every case gets
a pack, a density and a style seed. The studio then runs as a user would: web research when --web and the topic has
no data (build.web), outline, design with its repair rounds, render to PNG and PPTX. The writer is whatever the
studio is set to (on the NAS: the cli shim). For every case the record keeps the first answer (score, fails), the
final one, warns, repair rounds, thin pages, empty areas, overflow, the smallest font, untraced figures, web facts
used, seconds, tokens and models, and the dense-page checklist per slide (dense.py). battle.json keeps everything,
battle.md is the table, each case folder has deck.pptx, contact.png, spec.json and report.json.

Honesty, as app_studio.battle: every failure is recorded with its message, nothing here decides structure for the
model (the case is a brief, the rest is the studio's own path), and the writer and models are named in the table.
Fictional data says so in its source line.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from . import dense

PACKS = ("hw-report", "hw-vivid", "consult", "research", "cn-dashboard", "editorial", "dark-ops", "cinematic-blue")
DENSITIES = {"dense": ("dense",), "normal": ("standard",), "mixed": ("standard", "dense", "packed")}
FICTIONAL = "Fictional example data, not real"


def _rows(cols: list[str], data: list[list]) -> list[dict]:
    return [dict(zip(cols, r)) for r in data]


# Briefs: public subjects (best with --web) or fictional companies with their own small fictional tables.
TOPICS = [
    {"id": "ai-infra-market", "lang": "en", "kind": "market analysis", "web": True,
     "brief": "The global AI data-centre accelerator market: size, growth, main vendors and what it means for a buyer planning 2027 capacity."},
    {"id": "cn-ev-market", "lang": "zh", "kind": "市场分析", "web": True,
     "brief": "中国新能源汽车市场：近三年销量、渗透率、主要品牌份额，以及2027年的趋势判断。"},
    {"id": "solar-cost", "lang": "en", "kind": "research brief", "web": True,
     "brief": "Utility-scale solar: how far the cost per MWh has fallen in ten years and where it goes next."},
    {"id": "cn-semis", "lang": "zh", "kind": "研究简报", "web": True,
     "brief": "全球半导体市场规模与区域格局：存储、逻辑、模拟三大板块的增速对比。"},
    {"id": "llm-adoption", "lang": "en", "kind": "strategy", "web": True,
     "brief": "Enterprise adoption of large language models: what share of firms use them, for which jobs, and where the value shows."},
    {"id": "cn-cloud", "lang": "zh", "kind": "市场分析", "web": True,
     "brief": "中国公有云市场：规模、增速和主要厂商份额，给一家中型企业的上云建议。"},
    {"id": "dc-power", "lang": "en", "kind": "technical solution", "web": True,
     "brief": "Data-centre power and cooling: rack densities, liquid cooling adoption and PUE targets for an AI cluster build."},
    {"id": "cn-ai-policy", "lang": "zh", "kind": "战略", "web": True,
     "brief": "各国人工智能产业政策对比：投资规模、算力建设和人才计划。"},
    {"id": "q3-review", "lang": "en", "kind": "business review", "brief": "Q3 business review of Northwind Cycles (fictional): revenue by region, margin and the ask for Q4.",
     "data": {"name": "regions", "label": "Northwind Cycles Q3 by region (fictional)", "rows": _rows(
         ["region", "revenue_m", "growth_pct", "margin_pct"],
         [["North", 12.4, 8.1, 21.0], ["South", 9.8, 12.5, 18.2], ["East", 15.1, 4.3, 23.5], ["West", 7.2, -2.4, 15.9]])}},
    {"id": "cn-quarterly-ops", "lang": "zh", "kind": "季度运营", "brief": "星河物流（虚构）第三季度运营复盘：各仓库的出库量、准时率和成本，下季度改进计划。",
     "data": {"name": "warehouses", "label": "星河物流各仓库（虚构数据）", "rows": _rows(
         ["仓库", "出库量_万件", "准时率_pct", "单件成本_元"],
         [["华东仓", 128, 96.2, 3.4], ["华南仓", 97, 94.8, 3.9], ["华北仓", 85, 97.1, 3.1], ["西南仓", 42, 91.5, 4.6], ["华中仓", 66, 95.0, 3.6]])}},
    {"id": "launch-plan", "lang": "en", "kind": "product launch", "brief": "Launch plan for the Aurora smart lamp (fictional): target segments, channel mix, budget and milestones.",
     "data": {"name": "channels", "label": "Aurora launch budget by channel (fictional)", "rows": _rows(
         ["channel", "budget_k", "expected_units_k", "cost_per_unit"],
         [["Online store", 120, 18, 6.7], ["Retail partners", 200, 22, 9.1], ["Social ads", 90, 11, 8.2], ["Events", 60, 4, 15.0]])}},
    {"id": "cn-training", "lang": "zh", "kind": "培训总结", "brief": "新员工培训总结（虚构）：各模块考试成绩、满意度和改进建议。",
     "data": {"name": "modules", "label": "培训模块成绩（虚构数据）", "rows": _rows(
         ["模块", "平均分", "通过率_pct", "满意度"],
         [["产品知识", 86, 94, 4.5], ["交付流程", 81, 90, 4.2], ["安全规范", 92, 99, 4.6], ["客户沟通", 78, 85, 4.0]])}},
    {"id": "project-plan", "lang": "en", "kind": "project plan", "brief": "Project plan for migrating Fabrikam's (fictional) billing system: phases, effort, risks and go-live date.",
     "data": {"name": "phases", "label": "Fabrikam migration phases (fictional)", "rows": _rows(
         ["phase", "weeks", "effort_pd", "risk"],
         [["Discovery", 3, 40, "low"], ["Build", 8, 260, "medium"], ["Data migration", 4, 120, "high"], ["Cutover", 2, 50, "high"]])}},
    {"id": "cn-gpu-cluster", "lang": "zh", "kind": "技术方案", "brief": "为一家研究院（虚构）设计千卡训练集群方案：算力、网络、存储和分期建设。",
     "data": {"name": "phases", "label": "集群分期建设（虚构数据）", "rows": _rows(
         ["期次", "加速卡数", "算力_PFLOPS", "投资_百万元"],
         [["一期", 256, 120, 85], ["二期", 384, 180, 120], ["三期", 384, 180, 110]])}},
    {"id": "saas-metrics", "lang": "en", "kind": "business review", "brief": "Contoso Analytics (fictional) SaaS metrics review: ARR, churn and net retention by quarter.",
     "data": {"name": "quarters", "label": "Contoso Analytics quarterly SaaS metrics (fictional)", "rows": _rows(
         ["quarter", "arr_m", "churn_pct", "nrr_pct"],
         [["2025Q4", 18.2, 2.1, 108], ["2026Q1", 19.6, 1.9, 110], ["2026Q2", 21.3, 2.3, 109], ["2026Q3", 23.0, 1.7, 112]])}},
    {"id": "cn-retail", "lang": "zh", "kind": "业务回顾", "brief": "云帆零售（虚构）年度经营回顾：各品类销售额、毛利率和库存周转。",
     "data": {"name": "categories", "label": "云帆零售各品类（虚构数据）", "rows": _rows(
         ["品类", "销售额_亿元", "毛利率_pct", "周转天数"],
         [["生鲜", 18.5, 22.4, 6], ["日用", 12.1, 28.9, 34], ["家电", 9.6, 15.2, 52], ["服饰", 7.3, 38.5, 71]])}},
    {"id": "cyber-strategy", "lang": "en", "kind": "strategy", "web": True,
     "brief": "Ransomware trends and the cost of breaches: what a mid-size company should fund first."},
    {"id": "cn-battery", "lang": "zh", "kind": "研究简报", "web": True,
     "brief": "动力电池技术路线：磷酸铁锂与三元电池的装机占比、成本和能量密度对比。"},
    {"id": "support-ops", "lang": "en", "kind": "quarterly ops", "brief": "Customer support operations at Tailspin Air (fictional): volumes, first-response time and CSAT by channel.",
     "data": {"name": "channels", "label": "Tailspin Air support by channel (fictional)", "rows": _rows(
         ["channel", "tickets_k", "first_response_min", "csat"],
         [["Phone", 42, 3.5, 4.1], ["Email", 61, 240, 3.7], ["Chat", 55, 1.2, 4.4], ["Social", 18, 45, 3.9]])}},
    {"id": "cn-edu", "lang": "zh", "kind": "战略", "web": True,
     "brief": "人工智能在中小学教育中的应用现状与政策：覆盖率、主要场景和风险。"},
    {"id": "hiring-plan", "lang": "en", "kind": "project plan", "brief": "Hiring plan for Litware's (fictional) data team next year: roles, timing, cost and onboarding.",
     "data": {"name": "roles", "label": "Litware data team hiring plan (fictional)", "rows": _rows(
         ["role", "headcount", "start_quarter", "cost_k"],
         [["Data engineer", 4, "Q1", 560], ["ML engineer", 3, "Q2", 480], ["Analyst", 2, "Q1", 210], ["Data PM", 1, "Q3", 150]])}},
    {"id": "cn-factory", "lang": "zh", "kind": "季度运营", "brief": "远航制造（虚构）产线效率分析：各产线的OEE、良率和停机时间。",
     "data": {"name": "lines", "label": "远航制造各产线（虚构数据）", "rows": _rows(
         ["产线", "OEE_pct", "良率_pct", "停机_小时"],
         [["A线", 82, 98.1, 12], ["B线", 76, 96.4, 21], ["C线", 88, 99.0, 7], ["D线", 69, 95.2, 30]])}},
    {"id": "energy-transition", "lang": "en", "kind": "research brief", "web": True,
     "brief": "Global electricity mix: renewables' share of generation over the last decade and the outlook to 2030."},
    # use-case briefs with little behind them: the studio should ask for what is missing (needs.py), and with "generate
    # anyway" put the gaps on one checklist slide, never invented content. All fictional.
    {"id": "dtrb-thin", "lang": "en", "kind": "DTRB (thin brief)",
     "brief": "Prepare the DTRB review deck for the Fabrikam (fictional) 256-accelerator training cluster delivery."},
    {"id": "cn-site-survey", "lang": "zh", "kind": "工勘报告（无照片）",
     "brief": "为星河数据中心（虚构）二号机房写一份工勘报告：供电、制冷、承重和线缆路由。"},
    {"id": "cn-weekly-thin", "lang": "zh", "kind": "周报（信息少）", "brief": "写本周周报，我这周在做集群部署。"},
    {"id": "cn-pricing", "lang": "zh", "kind": "产品发布", "brief": "星辰耳机（虚构）新品定价方案：竞品价格带、目标毛利和三档价格建议。",
     "data": {"name": "tiers", "label": "星辰耳机价格档（虚构数据）", "rows": _rows(
         ["档位", "建议价_元", "成本_元", "预计销量_万"],
         [["入门", 299, 128, 40], ["标准", 499, 196, 25], ["旗舰", 899, 340, 8]])}},
]


SAFE_TITLES = ("kicker", "plain", "rule", "bar")
SAFE_CARDS = ("filled", "outline")
COVERS = ("split", "band", "type", "full-bleed")


def look_for(pack: str, k: int) -> dict:
    """The art direction of the k-th look on a pack: title treatment, card style, cover composition and palette, each
    taken from what the pack allows (plus a few safe extras) and each moving with k, so looks k and k+1 differ in
    every part the pack lets them. This is what makes seeds look clearly different, not only another colour."""
    from .. import style
    p = style.load_pack(pack)
    own_t, own_c = p.get("title_styles") or [], p.get("cards") or []
    # a pack with one title treatment or card style has a deliberate look (editorial, research): keep it
    titles = own_t if len(own_t) == 1 else list(dict.fromkeys(own_t + list(SAFE_TITLES)))
    cards = own_c if len(own_c) == 1 else list(dict.fromkeys(own_c + list(SAFE_CARDS)))
    covers = list((p.get("hero") or {}).get("covers") or []) or list(COVERS)
    covers = list(dict.fromkeys(covers + list(COVERS)))
    out = {"title_style": titles[k % len(titles)], "card": cards[k % len(cards)], "cover": covers[k % len(covers)]}
    if k % 2:
        out["palette"] = "vivid"
    for key, field in (("msg_style", "msg_styles"), ("bg_tone", "bg_tones"), ("chart_style", "chart_styles")):   # page shape, where the pack allows it
        opts = p.get(field) or []
        if len(opts) > 1:
            out[key] = opts[k % len(opts)]
    return out


def cases(n: int, seed: int, packs: list[str] | None = None, density: str = "mixed", only: list[str] | None = None) -> list[dict]:
    """The first n topics (in a seed-shuffled order that keeps the zh/en balance), each with a pack, density, style seed
    and a look. Packs are dealt round the shuffled pack list, so neighbouring cases never share a pack (8 cases, 8 packs)
    and the look (title, card, cover, palette) turns with the case index, one step further on a second lap."""
    rng = random.Random(seed)
    zh = [t for t in TOPICS if t["lang"] == "zh"]
    en = [t for t in TOPICS if t["lang"] == "en"]
    rng.shuffle(zh)
    rng.shuffle(en)
    order = [t for pair in zip(en, zh) for t in pair] + en[len(zh):] + zh[len(en):]
    if only:
        order = [t for t in TOPICS if t["id"] in only]
    deal = list(packs or PACKS)
    rng.shuffle(deal)
    out = []
    for i, t in enumerate(order[:n]):
        pack, lap = deal[i % len(deal)], i // len(deal)
        out.append({**t, "pack": pack, "density": rng.choice(DENSITIES[density]), "seed": rng.randint(1, 9999),
                    "look": look_for(pack, i + lap)})
    return out


def variant_cases(case: dict, k: int, seed: int, packs: list[str] | None = None) -> list[dict]:
    """The same brief k times, each with its own pack (all different while the list lasts), look and seed."""
    rng = random.Random(seed)
    deal = list(packs or PACKS)
    start = deal.index(case["pack"]) if case["pack"] in deal else 0
    out = []
    for n in range(k):
        pack = deal[(start + n) % len(deal)]
        out.append({**case, "pack": pack, "seed": rng.randint(1, 9999), "look": look_for(pack, n + (n // len(deal))),
                    "variant": n + 1})
    return out


def _one(case: dict, folder: Path, sets: list[dict], plan, u0, web: bool, log) -> dict:
    """One case through design and render: the record (what the table reports)."""
    from .. import engine
    from . import build, model
    cid = case["id"]
    folder.mkdir(parents=True, exist_ok=True)
    opts = {"brief": case["brief"], "lang": case["lang"], "pack": case["pack"], "density": case["density"],
            "seed": case["seed"], "look": case.get("look") or {}, "audience": "management",
            "web": bool(web and case.get("web") and not sets)}
    if sets:
        opts["source"] = FICTIONAL if case["lang"] == "en" else "虚构示例数据"
    rec = {"id": cid, "lang": case["lang"], "kind": case["kind"], "pack": case["pack"], "density": case["density"],
           "seed": case["seed"], "look": case.get("look") or {},
           "data": "fictional table" if sets else ("web" if opts["web"] else "brief only")}

    def stage(step, status, line="", **_k):
        log(f"  [{cid}] {step} {status} {str(line)[:160]}")
    gate = build.needs_gate(opts, sets, use_model=model.available())
    if gate:   # what the studio would have asked before writing; the battle then generates anyway, with placeholders
        rec["needs"] = {"usecase": gate["usecase"], "missing": len(gate["missing"]), "blocking": gate["blocking"],
                        "ready": gate["ready"], "asked": [m["ask"] for m in gate["missing"] if not m["can_generate"]]}
        opts["generate_anyway"] = True
    t0 = time.time()
    try:
        if plan is None:
            plan, u0 = build.outline(opts, sets)
        res = build.design(opts, sets, plan, stage=stage)
        rend = engine.render(res["bound"], formats=("png", "pptx"), out_dir=folder)
    except Exception as e:     # noqa: BLE001  (a battle records every failure)
        rec.update(error=f"{type(e).__name__}: {e}"[:400], secs=round(time.time() - t0))
        if opts.get("web_result"):
            rec["web"] = {k: opts["web_result"].get(k) for k in ("used", "facts", "tables", "rejected", "note")}
        log(f"[{cid}] error {rec['error'][:160]}")
        return rec
    rep = rend["report"]
    gov = res.get("report") or {}       # the studio's own check, dense fails and dense score included
    (folder / "spec.json").write_text(json.dumps(res["spec"], ensure_ascii=False, indent=1), "utf-8")
    (folder / "bound.json").write_text(json.dumps(res["bound"], ensure_ascii=False, indent=1), "utf-8")   # what was rendered: kb_deck and rank read it
    usage = [u0] + list(res.get("usage") or [])
    if res.get("web") and res["web"].get("usage"):
        usage.append(res["web"]["usage"])
    slides = dense.check(res["bound"], rep, case["density"])
    issues = [i for s in rep.get("slides") or [] for i in s.get("issues") or []]
    mins = [s.get("metrics", {}).get("min_font") for s in rep.get("slides") or [] if s.get("metrics", {}).get("min_font")]
    rec.update({
        "first": res.get("first"),
        "final": {"score": gov.get("score", rep.get("score")), "fails": gov.get("fails", rep.get("fails")),
                  "warns": gov.get("warns", rep.get("warns")), "render_score": rep.get("score")},
        "rounds": res.get("rounds"), "slides": len(res["bound"].get("slides") or []),
        "thin": sum(1 for i in issues if i["rule"] in build.THIN),
        "empty_areas": sum(1 for i in issues if i["rule"] == "empty_area"),
        "overflow": sum(1 for i in issues if i["rule"] in ("overflow", "offslide", "out_of_bounds")),
        "min_font": min(mins) if mins else None,
        "untraced": len(res.get("untraced") or []),
        "web": {k: (res.get("web") or {}).get(k) for k in ("used", "facts", "tables", "rejected", "note")} if res.get("web") else None,
        "secs": round(time.time() - t0),
        "models": [u.get("model") for u in usage if isinstance(u, dict)],
        "tokens_in": sum(u.get("input_tokens", 0) for u in usage if isinstance(u, dict)),
        "tokens_out": sum(u.get("output_tokens", 0) for u in usage if isinstance(u, dict)),
        "fails": [f"{i['rule']}: {str(i.get('msg'))[:140]}" for i in issues if i.get("severity") == "fail"][:8],
        "notes": (res.get("notes") or [])[:6],
        "needs_missing": [m["item"] for m in gov.get("needs_missing") or []],   # what the checklist slide lists
        "dense": slides, "dense_pass": sum(1 for s in slides if s["pass"]), "dense_checked": sum(1 for s in slides if s["content"]),
        "dense_score": dense.score(slides)})
    (folder / "battle-record.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), "utf-8")
    log(f"[{cid}] {rec['final']['score']} ({rec['final']['fails']} fails) after {rec['rounds']} round(s), {rec['secs']}s, "
        f"dense {rec['dense_pass']}/{rec['dense_checked']}")
    return rec


def _sets_of(case: dict) -> list[dict]:
    from . import data as D
    if not case.get("data"):
        return []
    d = case["data"]
    return [D.finish(d["name"], json.loads(json.dumps(d["rows"])), set(), label=d["label"])]


def run(n: int, seed: int, out: Path, packs: list[str] | None = None, density: str = "mixed", web: bool = False,
        only: list[str] | None = None, log=print) -> list[dict]:
    from . import model
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for case in cases(n, seed, packs, density, only):
        results.append(_one(case, out / case["id"], _sets_of(case), None, {}, web, log))
        _save(out, results)
    _save(out, results)
    (out / "battle.md").write_text(table(results, model.info()), "utf-8")
    _looks(out, results)
    return results


def _looks(out: Path, results: list[dict]) -> dict | None:
    """Look distance between the decks of one battle (mean distance of each deck to the others)."""
    from . import look
    sigs = {r["id"]: look.deck_signature(out / r["id"]) for r in results if not r.get("error")}
    sigs = {k: v for k, v in sigs.items() if v}
    if len(sigs) < 2:
        return None
    m = look.matrix(sigs)
    look.save(out / "looks.json", m)
    return m


def variants(case_id: str, k: int, seed: int, out: Path, packs: list[str] | None = None, density: str = "dense",
             web: bool = False, log=print) -> dict:
    """The same brief and the same outline rendered k times with different packs, looks and seeds, then the pairwise
    look distance: the proof that seeds look different. Writes variants.json and variants.md."""
    from . import build, look, model
    base = cases(1, seed, packs, density, [case_id])[0]
    out.mkdir(parents=True, exist_ok=True)
    sets = _sets_of(base)
    opts0 = {"brief": base["brief"], "lang": base["lang"], "pack": base["pack"], "density": base["density"],
             "seed": base["seed"], "audience": "management", "web": bool(web and base.get("web") and not sets)}
    plan, u0 = build.outline(opts0, sets)          # one storyline: only the look changes
    recs, sigs = [], {}
    for c in variant_cases(base, k, seed, packs):
        name = f"v{c['variant']}-{c['pack']}"
        rec = _one(c, out / name, sets, plan, u0, web, log)
        rec["variant"] = name
        recs.append(rec)
        if not rec.get("error"):
            sigs[name] = look.deck_signature(out / name)
    m = look.matrix({n: s for n, s in sigs.items() if s}) if len(sigs) > 1 else {"names": list(sigs), "d": {}, "mean": {}, "closest": None}
    res = {"case": case_id, "k": k, "seed": seed, "variants": recs, "look": m,
           "same_look_below": look.SAME, "clearly_different_from": look.CLEAR}
    look.save(out / "variants.json", res)
    lines = [f"Writer: {model.info().get('provider_label')}", "", f"Case {case_id}, {k} variants, one storyline.", "",
             "| Variant | Pack | Title | Card | Cover | Seed | Final | Dense | Mean look distance |", "|---|---|---|---|---|---|---|---|---|"]
    for r in recs:
        lk = r.get("look") or {}
        if r.get("error"):
            lines.append(f"| {r['variant']} | {r['pack']} | error: {r['error'][:60]} | | | | | | |")
            continue
        lines.append(f"| {r['variant']} | {r['pack']} | {lk.get('title_style')} | {lk.get('card')} | {lk.get('cover')} | {r['seed']} | "
                     f"{r['final']['score']} ({r['final']['fails']} fails) | {_pct(r.get('dense_score'))} | {m['mean'].get(r['variant'], 'n/a')} |")
    if m["d"]:
        lines += ["", "Pairwise look distance (0 same, " + f"under {look.SAME} reads as the same look, {look.CLEAR}+ clearly different):", "", look.table(m), ""]
        same = [p for p, v in m["d"].items() if v < look.SAME]
        lines.append(f"Pairs that look the same: {', '.join(same) if same else 'none'}. Closest pair: {m['closest']['pair']} at {m['closest']['d']}.")
    (out / "variants.md").write_text("\n".join(lines) + "\n", "utf-8")
    return res


def _save(out: Path, results: list[dict]) -> None:
    (out / "battle.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), "utf-8")


def table(results: list[dict], info: dict) -> str:
    lines = [f"Writer: {info.get('provider_label')} ({info.get('llm_model') or info.get('model')})", "",
             "| Case | Lang | Pack | Density | Data | Needs | First | Final | Rounds | Thin | Empty | Overflow | Min font | Untraced | Web facts | Dense pass | Dense score | Seconds | Tokens in/out |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        if r.get("error"):
            lines.append(f"| {r['id']} | {r['lang']} | {r['pack']} | {r['density']} | {r['data']} | {_needs(r)} | error | "
                         f"{r['error'][:70]} | | | | | | | | | | | |")
            continue
        f, z = r.get("first") or {}, r["final"]
        web = (r.get("web") or {}).get("facts") if r.get("web") else "-"
        lines.append(f"| {r['id']} | {r['lang']} | {r['pack']} | {r['density']} | {r['data']} | {_needs(r)} | {f.get('score', '?')} "
                     f"({f.get('fails', '?')} fails) | {z['score']} ({z['fails']} fails, {z['warns']} warns) | {r['rounds']} | "
                     f"{r['thin']} | {r['empty_areas']} | {r['overflow']} | {r['min_font']} | {r['untraced']} | {web} | "
                     f"{r['dense_pass']}/{r['dense_checked']} | {_pct(r.get('dense_score'))} | {r['secs']} | {r['tokens_in']}/{r['tokens_out']} |")
    ok = [r for r in results if not r.get("error")]
    if ok:
        lines += ["", f"Cases {len(results)}, errors {len(results) - len(ok)}, mean final score "
                  f"{sum(r['final']['score'] or 0 for r in ok) / len(ok):.1f}, decks with no fails {sum(1 for r in ok if not r['final']['fails'])}, "
                  f"dense pages passing {sum(r['dense_pass'] for r in ok)}/{sum(r['dense_checked'] for r in ok)}."]
        ds = [r["dense_score"] for r in ok if r.get("dense_score") is not None]
        lines += ["", f"Dense score (share of content slides passing the checklist): mean {_pct(sum(ds) / len(ds)) if ds else 'n/a'} "
                  f"over {len(ds)} deck(s); cover, section, statement, agenda, quote and closing slides are n/a."]
        asked = [r for r in ok if r.get("needs")]
        if asked:
            lines += ["", f"Use-case check: {len(asked)} case(s) matched a use case; "
                      f"{sum(r['needs']['blocking'] for r in asked)} gap(s) only the user can fill, "
                      f"{sum(len(r['needs']['asked']) for r in asked)} question(s) asked."]
        lines += ["", "Dense-page checklist (per content slide): " + "; ".join(f"{k}: {v}" for k, v in dense.CHECKS.items())]
        lines += ["", "| Case | Slide | Layout | Status | Failed |", "|---|---|---|---|---|"]
        for r in ok:
            for s in r.get("dense") or []:
                lines.append(f"| {r['id']} | {s['i'] + 1} | {s['layout']} | {s['status']} | {', '.join(s['failed']) or '-'} |")
    return "\n".join(lines) + "\n"


def _pct(v) -> str:
    return "n/a" if v is None else f"{round(100 * v)}%"


def _needs(r: dict) -> str:
    n = r.get("needs")
    if not n:
        return "-"
    listed = len(r.get("needs_missing") or [])
    return f"{n['usecase']}: {n['blocking']} blocking of {n['missing']}" + (f", {listed} on checklist" if listed else "")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m deck_engine.studio.battle_deck")
    ap.add_argument("--topics", type=int, default=24)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("-o", "--out", default="out/battle-deck")
    ap.add_argument("--packs", default="", help="comma list; default: " + ",".join(PACKS))
    ap.add_argument("--density", choices=list(DENSITIES), default="mixed")
    ap.add_argument("--web", action="store_true", help="research topics without data on the web (the provider must search)")
    ap.add_argument("--only", default="", help="comma list of case ids")
    ap.add_argument("--variants", type=int, default=0, help="K: render one brief (--only ID, default the first case) with K "
                    "packs, looks and seeds and report the pairwise look distance")
    a = ap.parse_args(argv)
    if a.variants:
        only = [c for c in a.only.split(",") if c]
        cid = only[0] if only else cases(1, a.seed, None, a.density)[0]["id"]
        res = variants(cid, a.variants, a.seed, Path(a.out), [p for p in a.packs.split(",") if p] or None,
                       "dense" if a.density == "mixed" else DENSITIES[a.density][0], a.web)
        print((Path(a.out) / "variants.md").read_text("utf-8"))
        return 0
    res = run(a.topics, a.seed, Path(a.out), [p for p in a.packs.split(",") if p] or None, a.density, a.web,
              [c for c in a.only.split(",") if c] or None)
    from . import model
    print(table(res, model.info()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
