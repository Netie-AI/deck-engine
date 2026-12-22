"""Native python-pptx render of the 16-layout catalogue. 1920x1080, editable charts/shapes/tables."""
from __future__ import annotations

import io
import math

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Pt

from . import charts_ext as CX
from .catalogue import LAYOUT_IDS
from .themes import Theme, get_theme
from .provenance import to_float

SLIDE_W, SLIDE_H = 1920, 1080
M = 48


def _font(theme: Theme, display=False) -> str:
    src = theme.font_display if display else theme.font_body
    return "Georgia" if "Georgia" in src else "Calibri"


class Canvas:
    def __init__(self, slide, theme: Theme, index: int, total: int):
        self.slide = slide
        self.theme = theme
        self.index = index
        self.total = total
        CX.set_fill(self.rect(0, 0, SLIDE_W, SLIDE_H, MSO_SHAPE.RECTANGLE), theme.bg)
        CX.set_line(self.slide.shapes[-1], None)

    def rect(self, x, y, w, h, kind=MSO_SHAPE.ROUNDED_RECTANGLE):
        sh = self.slide.shapes.add_shape(kind, CX.px(x), CX.px(y), CX.px(w), CX.px(h))
        if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
            try:
                sh.adjustments[0] = 0.08
            except Exception:
                pass
        CX.set_line(sh, None)
        return sh

    def panel(self, x, y, w, h, fill=None):
        sh = self.rect(x, y, w, h)
        CX.set_fill(sh, fill or self.theme.surface)
        CX.set_line(sh, self.theme.border, 0.75)
        return sh

    def text(self, x, y, w, h, s, size=16, color=None, bold=False, align="left", display=False):
        box = self.slide.shapes.add_textbox(CX.px(x), CX.px(y), CX.px(w), CX.px(h))
        tf = box.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[align]
        run = p.add_run()
        run.text = "" if s is None else str(s)
        run.font.size = Pt(size if size >= 14 else 14)
        run.font.bold = bold
        run.font.color.rgb = CX.rgb(color or self.theme.text)
        run.font.name = _font(self.theme, display)
        return box

    def chrome(self, title, subtitle=None):
        t = self.theme
        kind = t.chrome
        if kind == "headerbar":
            bar = self.rect(0, 0, SLIDE_W, 100, MSO_SHAPE.RECTANGLE)
            CX.set_fill(bar, t.accent)
            CX.set_line(bar, None)
            self.text(M, 22, 1600, 50, title, 26, t.on_accent, True, display=True)
            return 120
        if kind == "stripe":
            stripe = self.rect(0, 0, 16, SLIDE_H, MSO_SHAPE.RECTANGLE)
            CX.set_fill(stripe, t.accent)
            CX.set_line(stripe, None)
            self.text(M + 8, 28, 1700, 48, title, 28, t.text, True, display=True)
            if subtitle:
                self.text(M + 8, 98, 1700, 28, subtitle, 14, t.muted, False)
                return 140
            return 116
        if kind == "print":
            rule = self.rect(M, 28, SLIDE_W - 2 * M, 3, MSO_SHAPE.RECTANGLE)
            CX.set_fill(rule, t.accent)
            CX.set_line(rule, None)
            self.text(M, 40, 1700, 44, title, 28, t.text, True, display=True)
            rule2 = self.rect(M, 120, SLIDE_W - 2 * M, 1, MSO_SHAPE.RECTANGLE)
            CX.set_fill(rule2, t.accent)
            CX.set_line(rule2, None)
            return 132
        if kind == "rule":
            rule = self.rect(M, 36, 120, 6, MSO_SHAPE.RECTANGLE)
            CX.set_fill(rule, t.accent)
            CX.set_line(rule, None)
            self.text(M, 50, 1700, 48, title, 28, t.text, True, display=True)
            return 132
        self.text(M, 36, 1700, 48, title, 28, t.text, True, display=True)
        if subtitle:
            self.text(M, 106, 1700, 28, subtitle, 14, t.muted, False)
            return 148
        return 124

    def footer(self, provenance: dict | None):
        p = provenance or {}
        bits = [x for x in (p.get("source"), p.get("result_id"), p.get("fresh_at")) if x]
        bits.append(f"{self.index + 1}/{self.total}")
        bar = self.rect(0, 1036, SLIDE_W, 44, MSO_SHAPE.RECTANGLE)
        CX.set_fill(bar, self.theme.surface2)
        CX.set_line(bar, None)
        self.text(M, 1044, 1800, 28, "  ·  ".join(str(b) for b in bits), 14, self.theme.muted, False)

    def kpi_tile(self, x, y, w, h, kpi, hero=False):
        t = self.theme
        sh = self.panel(x, y, w, h, t.surface if not hero else t.accent)
        label = str(kpi.get("label") or "Measure")
        val = kpi.get("value")
        if to_float(val) is None:
            raise ValueError("KPI value is missing or non-finite")
        unit = str(kpi.get("unit") or "")
        shown = CX.fmt_num(val) + unit
        ink = t.on_accent if hero else t.text
        mute = t.on_accent if hero else t.muted
        self.text(x + 20, y + 16, w - 40, 28, label, 14, mute, True)
        self.text(x + 20, y + (36 if hero else 44), w - 40, (72 if hero else 48), shown, 44 if hero else 28, ink, True)
        delta = kpi.get("delta")
        if delta is not None:
            d = to_float(delta)
            if d is None:
                raise ValueError("KPI delta is non-finite")
            col = (t.on_accent if hero else (t.positive if d >= 0 else t.negative))
            self.text(x + 20, y + h - 60, w - 40, 24,
                      ("+" if d >= 0 else "") + CX.fmt_num(d) + " vs prior", 14, col, True)
        return sh


def _series_of(data: dict):
    if data.get("series"):
        return data.get("categories") or [str(i + 1) for i in range(len(data["series"][0].get("values") or []))], data["series"]
    if data.get("p50"):
        cats = data.get("categories") or [str(i + 1) for i in range(len(data["p50"]))]
        return cats, [{"name": "p50", "values": data["p50"]}]
    return [], []


def layout_hero_thesis(c: Canvas, d: dict):
    t = c.theme
    band = c.rect(0, 0, 820, 1036, MSO_SHAPE.RECTANGLE)
    CX.set_fill(band, t.accent)
    CX.set_line(band, None)
    c.text(M, 80, 720, 40, "THESIS", 14, t.on_accent, True)
    c.text(M, 130, 720, 120, d.get("title") or "Thesis", 32, t.on_accent, True, display=True)
    c.text(M, 280, 720, 400, d.get("thesis") or d.get("claim") or "", 18, t.on_accent, False)
    kpis = d.get("kpis") or []
    if kpis:
        c.kpi_tile(900, 280, 920, 420, kpis[0], hero=False)
    c.footer(d.get("provenance"))


def layout_kpi_mosaic(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Measures")
    kpis = list(d.get("kpis") or [])
    if not kpis:
        c.text(M, top + 40, 1600, 40, "no KPI evidence", 16, c.theme.muted)
        c.footer(d.get("provenance"))
        return
    hero, rest = kpis[0], kpis[1:5]
    c.kpi_tile(M, top + 8, 900, 820, hero, hero=True)
    if rest:
        gw, gh = 430, 390
        for i, k in enumerate(rest[:4]):
            col, row = i % 2, i // 2
            c.kpi_tile(980 + col * (gw + 16), top + 8 + row * (gh + 16), gw, gh, k, hero=False)
    c.footer(d.get("provenance"))


def layout_waterfall_bridge(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Bridge")
    drivers = d.get("drivers") or []
    CX.add_waterfall(c.slide, M, top + 8, 1240, 820, drivers, c.theme)
    rail = c.panel(1320, top + 8, 552, 820)
    c.text(1340, top + 24, 512, 28, "Top moves", 16, c.theme.muted, True)
    callouts = d.get("callouts") or []
    if not callouts:
        ranked = sorted((x for x in drivers if str(x.get("kind")) != "total"),
                        key=lambda x: abs(to_float(x.get("value")) or 0), reverse=True)[:3]
        callouts = [f"{x.get('label')}: {CX.fmt_num(x.get('value'))}" for x in ranked]
    for i, line in enumerate(callouts[:6]):
        c.text(1340, top + 70 + i * 90, 512, 80, f"{i+1}. {line}", 16, c.theme.text, False)
    c.footer(d.get("provenance"))
    return rail


def layout_forecast_fan(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Forecast")
    cats = d.get("categories") or []
    CX.add_forecast_fan(c.slide, M, top + 8, 1280, 820, cats, d.get("p10") or [], d.get("p50") or [],
                        d.get("p90") or [], c.theme)
    card = c.panel(1360, top + 40, 512, 560)
    c.text(1380, top + 56, 472, 28, "Assumptions", 16, c.theme.muted, True)
    for i, line in enumerate((d.get("assumptions") or [])[:5]):
        c.text(1380, top + 104 + i * 86, 472, 80, str(line), 14, c.theme.text, False)
    c.footer(d.get("provenance"))
    return card


def layout_split_chart_narrative(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Read")
    cats, series = _series_of(d)
    CX.add_column_chart(c.slide, M, top + 8, 1100, 820, cats, series, c.theme)
    c.panel(1180, top + 8, 692, 820)
    c.text(1200, top + 24, 652, 28, "Takeaways", 16, c.theme.muted, True)
    for i, line in enumerate((d.get("takeaways") or [])[:6]):
        c.text(1200, top + 70 + i * 100, 652, 90, f"{i+1}. {line}", 16, c.theme.text, False)
    c.footer(d.get("provenance"))


def layout_split_narrative_chart(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Read")
    c.panel(M, top + 8, 700, 820)
    c.text(M + 20, top + 24, 660, 28, "Takeaways", 16, c.theme.muted, True)
    for i, line in enumerate((d.get("takeaways") or [])[:6]):
        c.text(M + 20, top + 70 + i * 100, 660, 90, f"{i+1}. {line}", 16, c.theme.text, False)
    cats, series = _series_of(d)
    CX.add_line_chart(c.slide, 780, top + 8, 1092, 820, cats, series, c.theme)
    c.footer(d.get("provenance"))


def layout_matrix_2x2(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Matrix")
    # four quadrant fills behind the scatter
    gx, gy, gw, gh = M, top + 20, 1400, 800
    c.panel(gx, gy, gw / 2 - 4, gh / 2 - 4, c.theme.surface2)
    c.panel(gx + gw / 2 + 4, gy, gw / 2 - 4, gh / 2 - 4, c.theme.surface)
    c.panel(gx, gy + gh / 2 + 4, gw / 2 - 4, gh / 2 - 4, c.theme.surface)
    c.panel(gx + gw / 2 + 4, gy + gh / 2 + 4, gw / 2 - 4, gh / 2 - 4, c.theme.surface2)
    CX.add_scatter(c.slide, gx, gy, gw, gh, d.get("points") or [], c.theme)
    c.text(gx + 8, gy + 8, 300, 24, d.get("y_label") or "Y", 14, c.theme.muted, True)
    c.text(gx + gw - 200, gy + gh - 32, 190, 24, d.get("x_label") or "X", 14, c.theme.muted, True, align="right")
    rail = c.panel(1480, top + 20, 392, 800)
    c.text(1500, top + 36, 352, 24, "Placed", 14, c.theme.muted, True)
    for i, p in enumerate((d.get("points") or [])[:8]):
        c.text(1500, top + 70 + i * 70, 352, 60,
               f"{p.get('label')}: {CX.fmt_num(p.get('x'))}, {CX.fmt_num(p.get('y'))}",
               14, c.theme.text, False)
    c.footer(d.get("provenance"))
    return rail


def layout_scorecard_comparison(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Scorecard")
    tbl = d.get("table") or {}
    CX.add_scorecard_table(c.slide, M, top + 8, SLIDE_W - 2 * M, 820,
                           tbl.get("columns") or ["Name", "Value"],
                           tbl.get("rows") or [], c.theme)
    c.footer(d.get("provenance"))


def layout_heatmap_cohort(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Heatmap")
    hm = d.get("heatmap") or {}
    CX.add_heatmap_table(c.slide, M, top + 8, SLIDE_W - 2 * M, 820,
                         hm.get("row_labels") or [], hm.get("col_labels") or [],
                         hm.get("values") or [], c.theme)
    c.footer(d.get("provenance"))


def layout_funnel_cascade(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Cascade")
    CX.add_funnel(c.slide, 300, top + 20, 1320, 800, d.get("funnel") or [], c.theme)
    c.footer(d.get("provenance"))


def layout_timeline_chevrons(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Timeline")
    miles = d.get("milestones") or []
    CX.add_chevrons(c.slide, M, 420, SLIDE_W - 2 * M, 160, miles, c.theme)
    for i, m in enumerate(miles[:6]):
        x = M + i * ((SLIDE_W - 2 * M) / max(len(miles), 1))
        c.text(x, 620, 300, 80, str(m.get("note") or ""), 14, c.theme.text, False)
    c.footer(d.get("provenance"))


def layout_sparkline_multiples(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Multiples")
    items = list(d.get("sparklines") or [])
    cols = 3 if len(items) != 4 else 2
    if len(items) <= 3:
        cols = max(len(items), 1)
    rows = max(1, math.ceil(len(items) / cols)) if items else 1
    gw = (SLIDE_W - 2 * M - (cols - 1) * 16) / max(cols, 1)
    gh = (820 - (rows - 1) * 16) / max(rows, 1)
    for i, sp in enumerate(items[:6]):
        col, row = i % cols, i // cols
        x = M + col * (gw + 16)
        y = top + 8 + row * (gh + 16)
        c.panel(x, y, gw, gh)
        c.text(x + 16, y + 12, gw - 32, 24, str(sp.get("label") or f"S{i+1}"), 14, c.theme.muted, True)
        latest = sp.get("latest")
        if latest is not None:
            c.text(x + 16, y + 36, gw - 32, 32, CX.fmt_num(latest), 22, c.theme.text, True)
        vals = sp.get("values") or []
        CX.add_sparkline(c.slide, x + 12, y + 80, gw - 24, gh - 100, vals, c.theme, c.theme.series_at(i))
    c.footer(d.get("provenance"))


def layout_dumbbell_benchmark(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Benchmark")
    c.text(M, top, 400, 24, f"{d.get('left_name') or 'Left'} vs {d.get('right_name') or 'Right'}",
           14, c.theme.muted, True)
    CX.add_dumbbells(c.slide, M, top + 36, SLIDE_W - 2 * M, 800, d.get("dumbbell") or [], c.theme,
                     d.get("left_name") or "Left", d.get("right_name") or "Right")
    c.footer(d.get("provenance"))


def layout_risk_action_register(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Register")
    # impact x likelihood 2x2
    gx, gy, gw, gh = M, top + 8, 820, 820
    for qi, (dx, dy, lab) in enumerate(((0, 0, "high / low"), (1, 0, "high / high"),
                                        (0, 1, "low / low"), (1, 1, "low / high"))):
        c.panel(gx + dx * (gw / 2 + 4), gy + dy * (gh / 2 + 4), gw / 2 - 8, gh / 2 - 8,
                c.theme.surface2 if (dx + dy) % 2 else c.theme.surface)
        c.text(gx + dx * (gw / 2 + 4) + 12, gy + dy * (gh / 2 + 4) + 8, 300, 20, lab, 14, c.theme.muted, True)
    for i, r in enumerate(d.get("risks") or []):
        imp = to_float(r.get("impact")) or 0
        lik = to_float(r.get("likelihood")) or 0
        # 1-5 scales, generic
        dx = 1 if lik >= 3 else 0
        dy = 0 if imp >= 3 else 1
        cx = gx + dx * (gw / 2 + 4) + 20 + (i % 2) * 160
        cy = gy + dy * (gh / 2 + 4) + 50 + (i % 3) * 40
        pill = c.rect(cx, cy, 140, 32)
        CX.set_fill(pill, c.theme.accent)
        CX.set_line(pill, None)
        c.text(cx, cy + 4, 140, 24, str(r.get("label") or f"R{i+1}"), 14, c.theme.on_accent, True, align="center")
    # action cards
    for i, r in enumerate((d.get("risks") or [])[:4]):
        y = top + 8 + i * 210
        c.panel(920, y, 952, 196)
        c.text(940, y + 16, 900, 24, f"{r.get('label')}  ·  owner {r.get('owner')}", 16, c.theme.text, True)
        c.text(940, y + 50, 900, 24,
               f"impact {CX.fmt_num(r.get('impact'))}  ·  likelihood {CX.fmt_num(r.get('likelihood'))}",
               14, c.theme.muted, False)
        c.text(940, y + 88, 900, 90, str(r.get("action") or ""), 16, c.theme.text, False)
    c.footer(d.get("provenance"))


def layout_decision_brief(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Decision")
    opts = list(d.get("options") or [])[:3]
    n = max(len(opts), 1)
    gw = (SLIDE_W - 2 * M - (n - 1) * 24) / n
    rec = str(d.get("recommended") or "")
    for i, o in enumerate(opts):
        x = M + i * (gw + 24)
        is_rec = bool(o.get("recommended")) or str(o.get("name")) == rec
        fill = c.theme.accent if is_rec else c.theme.surface
        sh = c.rect(x, top + 8, gw, 820)
        CX.set_fill(sh, fill)
        CX.set_line(sh, c.theme.accent if is_rec else c.theme.border, 2 if is_rec else 0.75)
        ink = c.theme.on_accent if is_rec else c.theme.text
        mute = c.theme.on_accent if is_rec else c.theme.muted
        c.text(x + 24, top + 32, gw - 48, 28, "RECOMMENDED" if is_rec else f"OPTION {i+1}", 14, mute, True)
        c.text(x + 24, top + 70, gw - 48, 60, str(o.get("name") or f"Option {i+1}"), 24, ink, True, display=True)
        if o.get("score") is not None:
            c.text(x + 24, top + 140, gw - 48, 40, CX.fmt_num(o.get("score")), 28, ink, True)
        for j, line in enumerate((o.get("points") or [])[:6]):
            c.text(x + 24, top + 200 + j * 70, gw - 48, 64, str(line), 16, ink, False)
    c.footer(d.get("provenance"))


def layout_evidence_appendix(c: Canvas, d: dict):
    top = c.chrome(d.get("title") or "Evidence")
    rows = []
    cols = ["source", "result_id", "rows", "fresh_at"]
    for lin in d.get("lineage") or []:
        rows.append([lin.get("source"), lin.get("result_id"), lin.get("rows"), lin.get("fresh_at")])
    tbl = d.get("table") or {}
    if tbl.get("rows"):
        CX.add_scorecard_table(c.slide, M, top + 8, SLIDE_W - 2 * M, 420,
                               tbl.get("columns") or cols, tbl.get("rows") or rows, c.theme)
    else:
        CX.add_scorecard_table(c.slide, M, top + 8, SLIDE_W - 2 * M, 420, cols, rows, c.theme)
    y = top + 450
    for i, lin in enumerate((d.get("lineage") or [])[:3]):
        c.panel(M, y + i * 160, SLIDE_W - 2 * M, 148)
        c.text(M + 16, y + i * 160 + 12, 1700, 24, str(lin.get("result_id") or ""), 14, c.theme.muted, True)
        c.text(M + 16, y + i * 160 + 44, 1700, 90, str(lin.get("sql") or ""), 14, c.theme.text, False)
    c.footer(d.get("provenance"))


RENDERERS = {
    "hero_thesis": layout_hero_thesis,
    "kpi_mosaic": layout_kpi_mosaic,
    "waterfall_bridge": layout_waterfall_bridge,
    "forecast_fan": layout_forecast_fan,
    "split_chart_narrative": layout_split_chart_narrative,
    "split_narrative_chart": layout_split_narrative_chart,
    "matrix_2x2": layout_matrix_2x2,
    "scorecard_comparison": layout_scorecard_comparison,
    "heatmap_cohort": layout_heatmap_cohort,
    "funnel_cascade": layout_funnel_cascade,
    "timeline_chevrons": layout_timeline_chevrons,
    "sparkline_multiples": layout_sparkline_multiples,
    "dumbbell_benchmark": layout_dumbbell_benchmark,
    "risk_action_register": layout_risk_action_register,
    "decision_brief": layout_decision_brief,
    "evidence_appendix": layout_evidence_appendix,
}


def render_pptx(plan: dict) -> bytes:
    slides = list((plan or {}).get("slides") or [])
    if not slides:
        raise ValueError("plan has no slides")
    deck_theme = get_theme((plan or {}).get("theme"))
    prs = Presentation()
    prs.slide_width = Emu(SLIDE_W * CX.EMU_PER_PX)
    prs.slide_height = Emu(SLIDE_H * CX.EMU_PER_PX)
    blank = prs.slide_layouts[6]
    for i, data in enumerate(slides):
        if not isinstance(data, dict):
            raise ValueError(f"slide {i} is empty")
        theme = get_theme(data.get("theme") or deck_theme.id)
        s = prs.slides.add_slide(blank)
        c = Canvas(s, theme, i, len(slides))
        lid = data.get("layout")
        if lid not in RENDERERS:
            raise ValueError(f"unknown layout: {lid}")
        RENDERERS[lid](c, data)
        if len(s.shapes) < 2:
            raise ValueError(f"slide {i} rendered empty")
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def layouts_covered() -> tuple[str, ...]:
    return tuple(RENDERERS.keys())


assert tuple(RENDERERS) == LAYOUT_IDS
