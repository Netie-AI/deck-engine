"""Quality bar for the three engines: registry, compose, figure tracing, SQL result ids.

No browser. CI runs this next to tests/test_fast.py. PNG overflow goldens stay in test_render.py.
PPTX smoke rebuilds titles and one native chart with python-pptx (no Chrome).
"""
from __future__ import annotations

import copy
import html as html_mod
import io
import json
import re

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from deck_engine import charts, pptx_out
from deck_engine.compose import compose
from deck_engine.critic import PLACEHOLDER, review as critic_review
from deck_engine.html import build as html_build
from deck_engine.layouts import CONTENT, frame
from deck_engine.schema import validate
from deck_engine.studio import templates, trace
from deck_engine.studio.build import bind as studio_bind
from deck_engine.style import list_packs, load_pack, resolve
from deck_engine.util import est_lines, plain

# Huawei / Chinese consulting, McKinsey-clean, minimal tech. Driven by pack JSON, not hard-coded slides.
# PPTX/CJK tests below cover these three; HTML compose tests already land in this file from #8.
STYLES = ("huawei-red", "consult", "cinematic-blue")
HW_TEMPLATES = ("hw-kpi-strip", "hw-chart-callout", "hw-action-table")
MONTHS = ["2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
AMOUNTS = [15, 18, 21, 24, 27, 30]
RID = "sql:orders-monthly"
CJK = re.compile(r"[㐀-鿿]")


def _evidence(pack: str) -> dict:
    rows = [{"month": m, "amount": a} for m, a in zip(MONTHS, AMOUNTS, strict=True)]
    return {
        "kind": "deck",
        "title": "Orders doubled from 15 to 30 in six months",
        "subtitle": "Example data, not real",
        "audience": "Ops review",
        "org": "Example Co",
        "date": "2026-12-02",
        "lang": "en",
        "pack": pack,
        "seed": 3,
        "source": f"{RID} (fictional)",
        "sections": [
            {
                "id": "p1",
                "result_id": RID,
                "title": "Orders rose from 15 to 30",
                "body": "January was 15. June was 30.",
                "charts": [{
                    "label": "Amount by month",
                    "type": "line",
                    "x": "month",
                    "series": ["amount"],
                    "rows": rows,
                }],
            },
            {
                "id": "p2",
                "result_id": RID,
                "title": "June closed at 30",
                "body": "The last month is 30, double the opening 15.",
                "rows": rows,
            },
        ],
        "asks": ["Approve the extra pick line - Ops - 12 Dec"],
    }


def _sets() -> dict[str, list[dict]]:
    return {"orders": [{"month": m, "amount": a} for m, a in zip(MONTHS, AMOUNTS, strict=True)]}


def _cjk_evidence(pack: str) -> dict:
    """Fixed fictional Chinese spec: short titles so two-line cap holds on dense Huawei type."""
    rows = [{"month": m, "amount": a} for m, a in zip(MONTHS, AMOUNTS, strict=True)]
    return {
        "kind": "deck",
        "title": "订单从15增至30，六个月翻倍",
        "subtitle": "示例数据，非真实数据",
        "audience": "经营分析",
        "org": "示例公司",
        "date": "2026-12-02",
        "lang": "zh",
        "pack": pack,
        "seed": 3,
        "source": f"{RID} (fictional)",
        "sections": [
            {
                "id": "p1",
                "result_id": RID,
                "title": "订单从15升至30",
                "body": "一月15，六月30。",
                "charts": [{
                    "label": "月订单",
                    "type": "line",
                    "x": "month",
                    "series": ["amount"],
                    "rows": rows,
                }],
            },
            {
                "id": "p2",
                "result_id": RID,
                "title": "六月收于30",
                "body": "末月30，是期初15的两倍。",
                "rows": rows,
            },
        ],
        "asks": ["批准加开拣货线 - 运营 - 12月12日"],
    }


def _assert_cjk_titles_fit(spec: dict, pack: str) -> None:
    """No Chrome: layout frame + est_lines. Titles cap at 2 lines; body box stays positive."""
    st = resolve({"pack": pack, "seed": spec.get("style", {}).get("seed", 3),
                  "density": spec.get("style", {}).get("density")})
    for i, s in enumerate(spec["slides"]):
        title = plain(s.get("title") or "")
        assert title, f"{pack} slide {i + 1}: empty title"
        fr = frame(s, st)
        lines = est_lines(title, st.t["title"], fr["title_w"], bold=True)
        assert lines <= 2, f"{pack} slide {i + 1}: title {lines} lines (cap 2): {title!r}"
        x, y, w, h = fr["body"]
        if s.get("layout") in CONTENT:
            assert h > 80, f"{pack} slide {i + 1}: body height {h:.0f}px would overflow the frame"
        if CJK.search(title):
            assert fr["title_w"] > 400, pack


def _pptx_smoke(spec: dict, pack: str) -> bytes:
    """One native text box per title plus the first chart as a PowerPoint chart. No browser."""
    st = resolve({"pack": pack, "seed": spec.get("style", {}).get("seed", 3),
                  "density": spec.get("style", {}).get("density")})
    prs = Presentation()
    prs.slide_width, prs.slide_height = pptx_out.E(1920), pptx_out.E(1080)
    blank = prs.slide_layouts[6]
    font = ",".join(st.fonts.get("display") or ["Microsoft YaHei"])
    ink = st.c["ink"]
    if ink.startswith("#") and len(ink) == 7:
        r, g, b = int(ink[1:3], 16), int(ink[3:5], 16), int(ink[5:7], 16)
        color = f"rgb({r}, {g}, {b})"
    else:
        color = "rgb(26, 26, 28)"
    for s in spec["slides"]:
        slide = prs.slides.add_slide(blank)
        title = plain(s.get("title") or "")
        pptx_out.add_text(slide, {
            "kind": "text", "x": 80, "y": 48, "w": 1600, "h": 110,
            "paras": [[{"t": title, "size": st.t["title"], "bold": True, "italic": False,
                        "color": color, "font": font, "ls": 0}]],
            "align": "left", "anchor": "t", "line_px": st.t["title"] * 1.18,
            "pad": [0, 0, 0, 0], "nowrap": False, "lines": 1,
        }, st)
        for b in s.get("blocks") or []:
            if not isinstance(b, dict) or b.get("type") != "chart":
                continue
            ch = {k: v for k, v in b.items() if k != "type"}
            ch.setdefault("chart", "column")
            doc = charts.render(ch, 800, 400, st)
            native = json.loads(html_mod.unescape(re.search(r'data-chart="([^"]*)"', doc).group(1)))
            pptx_out.add_chart(slide, {"x": 80, "y": 180, "w": 800, "h": 400, "spec": native}, st)
            break
    bio = io.BytesIO()
    prs.save(bio)
    return bio.getvalue()


def _reopen_pptx(data: bytes) -> Presentation:
    assert data[:2] == b"PK"
    return Presentation(io.BytesIO(data))


def _ghost_review(spec: dict) -> dict:
    """The /check path without Chrome: html.build then critic.review (api.py -> engine.render -> critic)."""
    _html, info = html_build(spec)
    info.pop("_style", None)
    measured = []
    for rec in info["slides"]:
        measured.append({
            "i": rec["i"],
            "issues": [],
            "metrics": {
                "min_font": 16,
                "min_prose": 16,
                "title_lines": 1,
                "coverage": 0.8,
                "empty_square_px": 0,
            },
        })
    return critic_review(info, measured, [], spec)


def _ungrounded(rep: dict) -> list[dict]:
    return [x for s in rep.get("slides") or [] for x in s.get("issues") or [] if x.get("rule") == "ungrounded"]


def test_registry_lists_the_three_deck_styles_and_department_templates():
    names = {p["name"] for p in list_packs("deck")}
    assert set(STYLES) <= names
    for name in STYLES:
        pack = load_pack(name)
        assert pack["kind"] == "deck" and pack["name"] == name
        assert pack["colors"]["accent"].startswith("#")
    ids = templates.ids()
    assert ids and "finance-month-end" in ids
    assert set(HW_TEMPLATES) <= set(ids)
    assert all(templates.catalog()), "every template has a gallery row"
    hw = [t for t in templates.catalog() if t["id"] in HW_TEMPLATES]
    assert len(hw) == 3 and all(t["pack"] == "huawei-red" and t["dept"] == "Operations" and t["slides"] >= 6 for t in hw)


def test_compose_stamps_sql_result_ids_and_rejects_an_invented_figure():
    spec, notes = compose(_evidence("consult"))
    assert spec["meta"].get("require_result_id") is True
    assert notes == [] or isinstance(notes, list)
    assert validate(spec) == []
    missing = trace.missing_result_ids(spec)
    assert missing == [], missing
    untraced = trace.check(spec, _sets())
    assert untraced == [], untraced
    bad = copy.deepcopy(spec)
    for s in bad["slides"]:
        if s.get("layout") not in ("cover", "agenda", "closing"):
            s["title"] = "Orders reached 99 in June"
            break
    found = [u for u in trace.check(bad, _sets()) if "99" in str(u.get("figure"))]
    assert found, "an invented 99 must fail the figure guard"


def test_golden_deck_per_style_builds_html_without_placeholders():
    """Per-style stand-in for a PNG golden: compose, validate, HTML, no empty slots, figures tagged."""
    sets = _sets()
    for pack in STYLES:
        spec, _ = compose(_evidence(pack))
        assert spec["style"]["pack"] == pack
        assert validate(spec) == [], pack
        html, info = html_build(spec)
        assert "1920" in html and "1080" in html, pack
        text = " ".join(str(s.get("title") or "") for s in spec["slides"])
        assert PLACEHOLDER.search(text) is None, pack
        assert PLACEHOLDER.search(html) is None, pack
        assert "{{" not in html and "TODO" not in html, pack
        assert trace.missing_result_ids(spec) == [], pack
        assert trace.check(spec, sets) == [], pack
        assert len(info["slides"]) == len(spec["slides"])
        data_slides = [s for s in spec["slides"] if any(
            isinstance(b, dict) and b.get("type") in ("chart", "kpis", "table")
            for b in s.get("blocks") or []
        )]
        assert data_slides and all(s.get("result_id") == RID for s in data_slides), pack


def test_check_fails_ungrounded_when_a_data_block_drops_result_id():
    """POST /check path: tagged spec is clean; stripping one block id is a fail."""
    spec, _ = compose(_evidence("consult"))
    good = _ghost_review(spec)
    assert _ungrounded(good) == []

    bad = copy.deepcopy(spec)
    stripped = False
    for s in bad["slides"]:
        for b in s.get("blocks") or []:
            if isinstance(b, dict) and b.get("type") in ("chart", "kpis", "table") and b.get("result_id"):
                b.pop("result_id", None)
                stripped = True
                break
        if stripped:
            break
    assert stripped, "compose must stamp result_id on a data block"
    rep = _ghost_review(bad)
    hits = _ungrounded(rep)
    assert hits, "dropping result_id must fail ungrounded on critic.review / POST /check"
    assert rep["fails"] > 0 and rep["ok"] is False
    assert all(x.get("severity") == "fail" for x in hits)


def test_cjk_pptx_per_style_fits_and_traces_result_ids():
    """Huawei first, then consult and cinematic-blue: CJK titles fit, figures tagged, pptx reopens."""
    sets = _sets()
    for pack in STYLES:
        spec, _ = compose(_cjk_evidence(pack))
        assert spec["style"]["pack"] == pack
        assert spec["meta"].get("lang") == "zh"
        assert validate(spec) == [], pack
        html, info = html_build(spec)
        assert "1920" in html and "1080" in html, pack
        text = " ".join(str(s.get("title") or "") for s in spec["slides"])
        assert CJK.search(text), pack
        assert PLACEHOLDER.search(text) is None, pack
        _assert_cjk_titles_fit(spec, pack)
        assert trace.missing_result_ids(spec) == [], pack
        assert trace.check(spec, sets) == [], pack
        data_slides = [s for s in spec["slides"] if any(
            isinstance(b, dict) and b.get("type") in ("chart", "kpis", "table")
            for b in s.get("blocks") or []
        )]
        assert data_slides and all(s.get("result_id") == RID for s in data_slides), pack
        raw = _pptx_smoke(spec, pack)
        prs = _reopen_pptx(raw)
        assert len(prs.slides) == len(spec["slides"]) == len(info["slides"])
        titles = [plain(s.get("title") or "") for s in spec["slides"]]
        got = [sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame]
        assert got == titles, pack
        assert any(sh.shape_type == MSO_SHAPE_TYPE.CHART for s in prs.slides for sh in s.shapes), pack


def test_huawei_consulting_templates_bind_and_fit():
    """Three fictional Huawei-style recipes: KPI strip, chart plus callout, action table."""
    for tid in HW_TEMPLATES:
        t = templates.instantiate(tid)
        assert t["style"]["pack"] == "huawei-red"
        bound, all_sets, _ = studio_bind(t["recipe"]["spec"], t["datasets"])
        assert validate(bound) == [], tid
        assert "{{" not in json.dumps(bound, ensure_ascii=False), tid
        pool = {**{ds["name"]: ds["rows"] for ds in t["datasets"]}, **all_sets}
        assert trace.check(bound, pool) == [], tid
        html, info = html_build(bound)
        assert "1920" in html and len(info["slides"]) >= 6, tid
        _assert_cjk_titles_fit(bound, "huawei-red")
        raw = _pptx_smoke(bound, "huawei-red")
        prs = _reopen_pptx(raw)
        assert len(prs.slides) == len(bound["slides"])
        assert any(sh.shape_type == MSO_SHAPE_TYPE.CHART for s in prs.slides for sh in s.shapes), tid
