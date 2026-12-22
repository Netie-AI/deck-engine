"""Crisp responsive HTML preview of the 16-layout catalogue. Same numbers as the PPTX path."""
from __future__ import annotations

from html import escape

from . import charts_ext as CX
from .catalogue import LAYOUT_IDS
from .themes import Theme, get_theme
from .provenance import to_float


def _e(s) -> str:
    return escape("" if s is None else str(s), quote=True)


def _kpi_html(kpi: dict, theme: Theme, hero=False) -> str:
    val = kpi.get("value")
    if to_float(val) is None:
        raise ValueError("KPI value is missing or non-finite")
    unit = _e(kpi.get("unit") or "")
    delta = kpi.get("delta")
    dhtml = ""
    if delta is not None:
        d = to_float(delta)
        if d is None:
            raise ValueError("KPI delta is non-finite")
        cls = "up" if d >= 0 else "down"
        dhtml = f'<span class="delta {cls}">{_e(("+" if d >= 0 else "") + CX.fmt_num(d))} vs prior</span>'
    cls = "kpi hero" if hero else "kpi"
    return (
        f'<article class="{cls}"><div class="k-lab">{_e(kpi.get("label") or "Measure")}</div>'
        f'<div class="k-val">{_e(CX.fmt_num(val))}{unit}</div>{dhtml}</article>'
    )


def _prov(d: dict, i: int, n: int) -> str:
    p = d.get("provenance") or {}
    bits = [x for x in (p.get("source"), p.get("result_id"), p.get("fresh_at"), f"{i+1}/{n}") if x]
    return f'<footer class="prov">{_e("  ·  ".join(str(b) for b in bits))}</footer>'


def _title(d: dict) -> str:
    return f'<header class="hd"><h1>{_e(d.get("title") or "")}</h1></header>'


def _takeaways(d: dict) -> str:
    items = "".join(f"<li>{_e(t)}</li>" for t in (d.get("takeaways") or []))
    return f'<ol class="takes">{items}</ol>'


def render_slide_html(d: dict, theme: Theme, index: int, total: int) -> str:
    lid = d.get("layout")
    fn = SLIDES.get(lid)
    if fn is None:
        raise ValueError(f"unknown layout: {lid}")
    inner = fn(d, theme)
    return (
        f'<section class="slide layout-{_e(lid)} theme-{_e(theme.id)} chrome-{_e(theme.chrome)}" '
        f'data-layout="{_e(lid)}" data-theme="{_e(theme.id)}" style="{theme.css_vars()}">'
        f"{inner}{_prov(d, index, total)}</section>"
    )


def s_hero(d, theme):
    kpis = d.get("kpis") or []
    k = _kpi_html(kpis[0], theme) if kpis else ""
    return (
        f'<div class="hero-grid"><div class="hero-band"><div class="kicker">THESIS</div>'
        f'<h1>{_e(d.get("title") or "Thesis")}</h1><p class="thesis">{_e(d.get("thesis") or d.get("claim") or "")}</p>'
        f'</div><div class="hero-kpi">{k}</div></div>'
    )


def s_mosaic(d, theme):
    kpis = list(d.get("kpis") or [])
    hero = _kpi_html(kpis[0], theme, True) if kpis else ""
    rest = "".join(_kpi_html(k, theme) for k in kpis[1:5])
    return f'{_title(d)}<div class="mosaic"><div class="mosaic-hero">{hero}</div><div class="mosaic-rest">{rest}</div></div>'


def s_waterfall(d, theme):
    svg = CX.svg_waterfall(640, 360, d.get("drivers") or [], theme)
    callouts = d.get("callouts") or []
    rail = "".join(f"<li>{_e(x)}</li>" for x in callouts)
    return f'{_title(d)}<div class="split60"><div class="vis">{svg}</div><aside><h2>Top moves</h2><ol>{rail}</ol></aside></div>'


def s_fan(d, theme):
    svg = CX.svg_fan(640, 360, d.get("categories") or [], d.get("p10") or [], d.get("p50") or [], d.get("p90") or [], theme)
    assumes = "".join(f"<li>{_e(x)}</li>" for x in (d.get("assumptions") or []))
    return f'{_title(d)}<div class="split60"><div class="vis">{svg}</div><aside class="card"><h2>Assumptions</h2><ul>{assumes}</ul></aside></div>'


def s_split_cn(d, theme):
    cats = d.get("categories") or []
    series = d.get("series") or []
    svg = CX.svg_line(640, 360, cats, series, theme)
    return f'{_title(d)}<div class="split60"><div class="vis">{svg}</div><aside><h2>Takeaways</h2>{_takeaways(d)}</aside></div>'


def s_split_nc(d, theme):
    cats = d.get("categories") or []
    series = d.get("series") or []
    svg = CX.svg_line(640, 360, cats, series, theme)
    return f'{_title(d)}<div class="split40"><aside><h2>Takeaways</h2>{_takeaways(d)}</aside><div class="vis">{svg}</div></div>'


def s_matrix(d, theme):
    svg = CX.svg_scatter(640, 400, d.get("points") or [], theme, d.get("x_label") or "X", d.get("y_label") or "Y")
    pts = "".join(
        f"<li>{_e(p.get('label'))}: {_e(CX.fmt_num(p.get('x')))}, {_e(CX.fmt_num(p.get('y')))}</li>"
        for p in (d.get("points") or [])
    )
    return f'{_title(d)}<div class="split60"><div class="vis matrix">{svg}</div><aside><h2>Placed</h2><ul>{pts}</ul></aside></div>'


def s_scorecard(d, theme):
    tbl = d.get("table") or {}
    cols = tbl.get("columns") or []
    head = "".join(f"<th>{_e(c)}</th>" for c in cols)
    body = []
    status_i = next((i for i, c in enumerate(cols) if str(c).lower() in ("status", "flag", "state")), None)
    for row in tbl.get("rows") or []:
        tds = []
        for j, c in enumerate(cols):
            val = row[j] if j < len(row) else ""
            cls = ""
            if status_i is not None and j == status_i:
                cls = f' class="badge {_e(str(val).lower())}"'
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                if to_float(val) is None:
                    raise ValueError("non-finite table value")
                val = CX.fmt_num(val)
            tds.append(f"<td{cls}>{_e(val)}</td>")
        body.append("<tr>" + "".join(tds) + "</tr>")
    return f'{_title(d)}<div class="table-wrap"><table class="score"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def s_heatmap(d, theme):
    hm = d.get("heatmap") or {}
    table = CX.svg_heatmap(hm.get("row_labels") or [], hm.get("col_labels") or [], hm.get("values") or [], theme)
    return f'{_title(d)}<div class="table-wrap">{table}</div>'


def s_funnel(d, theme):
    stages = d.get("funnel") or []
    vals = [to_float(s.get("value")) for s in stages]
    if any(v is None for v in vals):
        raise ValueError("non-finite funnel value")
    mx = max(vals) if vals else 1.0
    blocks = []
    for i, s in enumerate(stages):
        frac = 35 + 65 * (vals[i] / mx if mx else 0)
        blocks.append(
            f'<div class="funnel-step" style="width:{frac:.1f}%;background:{theme.series_at(i)};color:{theme.on_accent if i == 0 else theme.text}">'
            f'{_e(s.get("label"))} <strong>{_e(CX.fmt_num(vals[i]))}</strong></div>'
        )
    return f'{_title(d)}<div class="funnel">{"".join(blocks)}</div>'


def s_timeline(d, theme):
    miles = d.get("milestones") or []
    items = []
    for i, m in enumerate(miles):
        items.append(
            f'<div class="chevron" style="background:{theme.series_at(i)};color:{theme.on_accent}">'
            f'<b>{_e(m.get("label"))}</b><span>{_e(m.get("when"))}</span><small>{_e(m.get("note"))}</small></div>'
        )
    return f'{_title(d)}<div class="timeline">{"".join(items)}</div>'


def s_spark(d, theme):
    cards = []
    for i, sp in enumerate(d.get("sparklines") or []):
        svg = CX.svg_line(280, 90, [str(j + 1) for j in range(len(sp.get("values") or []))],
                          [{"name": " ", "values": sp.get("values") or [], "color": theme.series_at(i)}], theme)
        latest = sp.get("latest")
        lv = _e(CX.fmt_num(latest)) if latest is not None else ""
        cards.append(f'<article class="spark"><div class="k-lab">{_e(sp.get("label"))}</div>'
                     f'<div class="k-val">{lv}</div>{svg}</article>')
    return f'{_title(d)}<div class="sparks">{"".join(cards)}</div>'


def s_dumbbell(d, theme):
    items = d.get("dumbbell") or []
    vals = []
    for it in items:
        a, b = to_float(it.get("left")), to_float(it.get("right"))
        if a is None or b is None:
            raise ValueError("non-finite dumbbell value")
        vals.extend([a, b])
    lo, hi = (min(vals), max(vals)) if vals else (0.0, 1.0)
    if hi == lo:
        hi = lo + 1
    rows = []
    for it in items:
        a, b = float(it["left"]), float(it["right"])
        p1 = (a - lo) / (hi - lo) * 100
        p2 = (b - lo) / (hi - lo) * 100
        delta = b - a
        rows.append(
            f'<div class="db-row"><span class="db-lab">{_e(it.get("label"))}</span>'
            f'<div class="db-track"><i class="stem" style="left:{min(p1,p2):.1f}%;width:{abs(p2-p1):.1f}%"></i>'
            f'<i class="dot left" style="left:{p1:.1f}%"></i><i class="dot right" style="left:{p2:.1f}%"></i></div>'
            f'<span class="delta {"up" if delta>=0 else "down"}">{_e(("+" if delta>=0 else "") + CX.fmt_num(delta))}</span></div>'
        )
    legend = _e(f'{d.get("left_name") or "Left"} vs {d.get("right_name") or "Right"}')
    return f'{_title(d)}<p class="kicker">{legend}</p><div class="dumbbells">{"".join(rows)}</div>'


def s_risk(d, theme):
    pills = []
    cards = []
    for r in d.get("risks") or []:
        pills.append(f'<span class="rpill">{_e(r.get("label"))} ({_e(CX.fmt_num(r.get("impact")))} x {_e(CX.fmt_num(r.get("likelihood")))})</span>')
        cards.append(
            f'<article class="rcard"><h3>{_e(r.get("label"))} · owner {_e(r.get("owner"))}</h3>'
            f'<p>{_e(r.get("action"))}</p></article>'
        )
    return (
        f'{_title(d)}<div class="split40"><div class="quad"><div class="q">high impact</div>'
        f'<div class="pills">{"".join(pills)}</div></div><div class="rcards">{"".join(cards)}</div></div>'
    )


def s_decision(d, theme):
    rec = str(d.get("recommended") or "")
    cols = []
    for i, o in enumerate(d.get("options") or []):
        is_rec = bool(o.get("recommended")) or str(o.get("name")) == rec
        pts = "".join(f"<li>{_e(p)}</li>" for p in (o.get("points") or []))
        score = f'<div class="k-val">{_e(CX.fmt_num(o.get("score")))}</div>' if o.get("score") is not None else ""
        cols.append(
            f'<article class="opt {"rec" if is_rec else ""}"><div class="kicker">{"RECOMMENDED" if is_rec else "OPTION "+str(i+1)}</div>'
            f'<h2>{_e(o.get("name"))}</h2>{score}<ul>{pts}</ul></article>'
        )
    return f'{_title(d)}<div class="opts">{"".join(cols)}</div>'


def s_appendix(d, theme):
    tbl = d.get("table") or {}
    if not tbl.get("rows"):
        tbl = {
            "columns": ["source", "result_id", "rows", "fresh_at"],
            "rows": [[lin.get("source"), lin.get("result_id"), lin.get("rows"), lin.get("fresh_at")]
                     for lin in (d.get("lineage") or [])],
        }
    fake = {"title": d.get("title"), "table": tbl, "provenance": d.get("provenance")}
    sqls = "".join(
        f'<pre class="sql"><code>{_e(lin.get("sql") or "")}</code><div class="kicker">{_e(lin.get("result_id"))} · {_e(lin.get("fresh_at"))}</div></pre>'
        for lin in (d.get("lineage") or [])
    )
    return s_scorecard(fake, theme) + f'<div class="sqls">{sqls}</div>'


SLIDES = {
    "hero_thesis": s_hero,
    "kpi_mosaic": s_mosaic,
    "waterfall_bridge": s_waterfall,
    "forecast_fan": s_fan,
    "split_chart_narrative": s_split_cn,
    "split_narrative_chart": s_split_nc,
    "matrix_2x2": s_matrix,
    "scorecard_comparison": s_scorecard,
    "heatmap_cohort": s_heatmap,
    "funnel_cascade": s_funnel,
    "timeline_chevrons": s_timeline,
    "sparkline_multiples": s_spark,
    "dumbbell_benchmark": s_dumbbell,
    "risk_action_register": s_risk,
    "decision_brief": s_decision,
    "evidence_appendix": s_appendix,
}

assert tuple(SLIDES) == LAYOUT_IDS

CSS = """
:root { font-family: var(--font-body, Calibri, sans-serif); }
body { margin: 0; background: #111; color: #eee; }
.deck { display: flex; flex-direction: column; gap: 24px; padding: 24px; max-width: 1200px; margin: 0 auto; }
.slide {
  aspect-ratio: 16/9; background: var(--bg); color: var(--text);
  border: 1px solid var(--border); border-radius: 8px; overflow: hidden;
  display: flex; flex-direction: column; padding: 28px 32px 0;
  font-family: var(--font-body); position: relative;
  container-type: inline-size;
}
.slide h1 { font-family: var(--font-display); font-size: clamp(22px, 2.4cqi, 32px); margin: 0 0 12px; }
.slide h2 { font-size: 16px; margin: 0 0 8px; color: var(--muted); }
.kicker { font-size: 14px; letter-spacing: .12em; color: var(--muted); font-weight: 700; }
.prov { margin-top: auto; background: var(--surface2); color: var(--muted); font-size: 14px;
  padding: 8px 32px; margin-left: -32px; margin-right: -32px; }
.kpi { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px 20px; }
.kpi.hero { background: var(--accent); color: var(--on_accent); border-color: transparent; }
.k-lab { font-size: 14px; color: var(--muted); font-weight: 700; }
.kpi.hero .k-lab { color: var(--on_accent); opacity: .85; }
.k-val { font-size: clamp(28px, 4cqi, 48px); font-weight: 700; font-family: var(--font-num); }
.delta { display: inline-block; margin-top: 8px; font-size: 14px; font-weight: 700; padding: 2px 8px; border-radius: 999px; }
.delta.up { color: var(--positive); }
.delta.down { color: var(--negative); }
.hero-grid { display: grid; grid-template-columns: 42% 1fr; gap: 24px; flex: 1; min-height: 0; }
.hero-band { background: var(--accent); color: var(--on_accent); margin: -28px 0 -0 -32px; padding: 48px 40px; }
.hero-band .kicker, .hero-band h1, .hero-band .thesis { color: var(--on_accent); }
.thesis { font-size: 18px; line-height: 1.45; }
.mosaic { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; flex: 1; min-height: 0; }
.mosaic-hero { grid-row: span 1; }
.mosaic-rest { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.split60 { display: grid; grid-template-columns: 3fr 2fr; gap: 20px; flex: 1; min-height: 0; }
.split40 { display: grid; grid-template-columns: 2fr 3fr; gap: 20px; flex: 1; min-height: 0; }
.vis { background: var(--surface); border-radius: 8px; padding: 8px; min-height: 0; }
aside.card, aside { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px 20px; }
.table-wrap { overflow: auto; flex: 1; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th { background: var(--accent); color: var(--on_accent); padding: 8px; text-align: left; }
td { border-bottom: 1px solid var(--border); padding: 8px; }
.heat td, .heat th { text-align: center; }
.badge { font-weight: 700; text-transform: lowercase; }
.badge.up, .badge.ok, .badge.good { background: var(--positive); color: var(--on_accent); }
.badge.down, .badge.bad { background: var(--negative); color: var(--on_accent); }
.badge.watch { background: var(--warning); color: var(--on_accent); }
.funnel { display: flex; flex-direction: column; gap: 10px; align-items: center; flex: 1; justify-content: center; }
.funnel-step { padding: 14px 16px; border-radius: 6px; text-align: center; font-size: 16px; font-weight: 600; }
.timeline { display: flex; gap: 8px; flex: 1; align-items: center; }
.chevron { clip-path: polygon(0 0, 88% 0, 100% 50%, 88% 100%, 0 100%, 12% 50%);
  padding: 18px 28px 18px 36px; flex: 1; display: flex; flex-direction: column; gap: 4px; font-size: 14px; }
.sparks { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; flex: 1; }
.spark { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
.dumbbells { display: flex; flex-direction: column; gap: 14px; flex: 1; }
.db-row { display: grid; grid-template-columns: 160px 1fr 80px; gap: 12px; align-items: center; }
.db-track { position: relative; height: 18px; background: var(--surface2); border-radius: 9px; }
.db-track .stem { position: absolute; top: 6px; height: 6px; background: var(--border); border-radius: 3px; }
.db-track .dot { position: absolute; top: 0; width: 18px; height: 18px; border-radius: 50%; margin-left: -9px; }
.db-track .dot.left { background: var(--muted); }
.db-track .dot.right { background: var(--accent); }
.opts { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; flex: 1; }
.opt { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px; }
.opt.rec { background: var(--accent); color: var(--on_accent); border-color: transparent; }
.opt.rec .kicker, .opt.rec h2 { color: var(--on_accent); }
.rcard { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px; margin-bottom: 10px; }
.rpill { display: inline-block; background: var(--accent); color: var(--on_accent); border-radius: 999px; padding: 4px 10px; margin: 4px; font-size: 14px; }
.sql { background: var(--surface2); padding: 12px 16px; font-size: 14px; overflow: auto; }
.sqls { display: flex; flex-direction: column; gap: 8px; margin-top: 12px; }
.chrome-headerbar { padding-top: 0; }
.chrome-headerbar .hd { background: var(--accent); color: var(--on_accent); margin: 0 -32px 16px; padding: 20px 32px; }
.chrome-headerbar .hd h1 { color: var(--on_accent); margin: 0; }
.chrome-stripe { box-shadow: inset 8px 0 0 var(--accent); }
.chrome-print .hd h1 { border-top: 3px solid var(--text); border-bottom: 1px solid var(--text); padding: 8px 0; }
.chrome-rule .hd h1 { border-top: 6px solid var(--accent); padding-top: 10px; display: inline-block; }
@media (max-width: 800px) {
  .hero-grid, .mosaic, .split60, .split40, .opts, .sparks, .timeline { grid-template-columns: 1fr; display: flex; flex-direction: column; }
  .timeline { flex-wrap: wrap; }
  .slide { aspect-ratio: auto; min-height: 420px; }
}
"""


def render_html(plan: dict) -> str:
    slides = list((plan or {}).get("slides") or [])
    if not slides:
        raise ValueError("plan has no slides")
    deck_theme = get_theme((plan or {}).get("theme"))
    parts = []
    for i, d in enumerate(slides):
        if not isinstance(d, dict):
            raise ValueError(f"slide {i} is empty")
        theme = get_theme(d.get("theme") or deck_theme.id)
        parts.append(render_slide_html(d, theme, i, len(slides)))
    title = _e(((plan or {}).get("meta") or {}).get("title") or "Variation deck")
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'/>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'/>"
        f"<title>{title}</title><style>{CSS}</style></head>"
        f"<body><main class='deck'>{''.join(parts)}</main></body></html>"
    )
