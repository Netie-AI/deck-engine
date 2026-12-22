"""Variation engine (nl111): 16 layouts, critic, provenance, 4-route contract, flag safety.

Fictional data only. No Chrome. Does not import studio/ or core layout/chart modules.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from deck_engine.variation.catalogue import LAYOUT_IDS, showcase_bundle, showcase_plan
from deck_engine.variation.director import compose, insights_from_rows, normalize_bundle
from deck_engine.variation.diversity_critic import MIN_UNIQUE_RATIO, diversify, review as critic_review
from deck_engine.variation.flag import FLAG
from deck_engine.variation.html_render import render_html
from deck_engine.variation.pptx_render import render_pptx
from deck_engine.variation.provenance import check as provenance_check
from deck_engine.variation.themes import THEME_IDS, verify_all

ROOT = Path(__file__).resolve().parent.parent
VAR = ROOT / "deck_engine" / "variation"
BANNED_IMPORTS = (
    "from ..layouts", "from ..charts", "from ..pptx_out", "from ..engine",
    "from ..schema", "from ..blocks", "from ..html", "from ..browser",
    "from ..motion", "from ..office", "from ..skills",
    "from deck_engine.layouts", "from deck_engine.charts ", "from deck_engine.pptx_out",
    "from deck_engine.engine", "from deck_engine.schema",
    "from deck_engine.studio", "import deck_engine.studio",
    "from app_studio", "import app_studio",
)


@pytest.fixture
def flag_on(monkeypatch):
    monkeypatch.setenv(FLAG, "1")


@pytest.fixture
def flag_off(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    monkeypatch.setenv(FLAG, "0")


@pytest.fixture
def client_on(flag_on):
    from deck_engine.variation.router import create_app
    return TestClient(create_app())


@pytest.fixture
def client_off(flag_off):
    from deck_engine.variation.router import create_app
    return TestClient(create_app())


def test_package_stays_inside_the_allowed_boundary():
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(VAR.glob("*.py")))
    for banned in BANNED_IMPORTS:
        assert banned not in text, banned
    for name in ("layouts.py", "charts.py", "pptx_out.py", "engine.py", "schema.py"):
        # variation/ may mention the names in comments; the files themselves must be untouched
        assert (ROOT / "deck_engine" / name).exists()


def test_flag_defaults_off(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    from deck_engine.variation.flag import enabled
    assert enabled() is False


def test_themes_are_wcag_aa():
    assert len(THEME_IDS) == 8
    assert verify_all() == []


def test_catalogue_has_sixteen_distinct_layouts():
    assert len(LAYOUT_IDS) == 16
    assert len(set(LAYOUT_IDS)) == 16


# ---------------------------------------------------------------- 16-layout native render

def _open_pptx(blob: bytes) -> Presentation:
    return Presentation(io.BytesIO(blob))


def test_showcase_pptx_has_sixteen_native_slides():
    plan = showcase_plan()
    blob = render_pptx(plan)
    assert blob[:2] == b"PK"
    z = zipfile.ZipFile(io.BytesIO(blob))
    xmls = [n for n in z.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")]
    assert len(xmls) == 16
    for n in xmls:
        data = z.read(n)
        assert b"NaN" not in data and b"Infinity" not in data
        assert data.strip().startswith(b"<?xml") or b"<p:sld" in data

    prs = _open_pptx(blob)
    assert len(prs.slides) == 16
    native_hits = {"chart": 0, "table": 0, "shape": 0}
    for i, slide in enumerate(prs.slides):
        assert len(slide.shapes) >= 3, f"slide {i} empty"
        texts = []
        kinds = []
        for sh in slide.shapes:
            kinds.append(sh.shape_type)
            if sh.has_chart:
                native_hits["chart"] += 1
            if sh.has_table:
                native_hits["table"] += 1
            if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE:
                native_hits["shape"] += 1
            if sh.has_text_frame:
                t = sh.text_frame.text
                assert "NaN" not in t and "Infinity" not in t and "inf" not in t.lower()
                texts.append(t)
        assert any(texts) or sh.has_chart or sh.has_table, f"slide {i} has no content"
        assert (
            any(sh.has_chart or sh.has_table for sh in slide.shapes)
            or MSO_SHAPE_TYPE.AUTO_SHAPE in kinds
        ), f"slide {i} missing native chart/table/shape"
    assert native_hits["chart"] >= 6
    assert native_hits["table"] >= 2
    assert native_hits["shape"] >= 8


def test_showcase_html_covers_every_layout_and_multiple_themes():
    plan = showcase_plan()
    html = render_html(plan)
    assert "<!doctype html>" in html.lower() or html.lower().startswith("<!doctype")
    for lid in LAYOUT_IDS:
        assert f'data-layout="{lid}"' in html, lid
    themes_used = {s.get("theme") for s in plan["slides"]}
    assert len(themes_used) >= 2
    for tid in themes_used:
        assert f'data-theme="{tid}"' in html
    assert "NaN" not in html and "Infinity" not in html


def test_showcase_provenance_passes():
    plan = showcase_plan()
    rec = provenance_check(plan, plan["evidence"])
    assert rec["ok"], rec["fails"][:8]


# ---------------------------------------------------------------- diversity critic

def _rep_plan(n=5, layout="hero_thesis"):
    return {
        "slides": [{"layout": layout, "title": f"T{i}", "thesis": "same",
                    "kpis": [{"label": "n", "value": 1.0}]} for i in range(n)],
        "evidence": {"values": [1.0]},
    }


def test_repetitive_plan_fails_consecutive_and_unique_ratio():
    plan = _rep_plan(5)
    r = critic_review(plan)
    assert r["ok"] is False
    rules = {f["rule"] for f in r["fails"]}
    assert "consecutive_layout" in rules
    assert "unique_ratio" in rules
    assert r["unique_ratio"] < MIN_UNIQUE_RATIO


def test_auto_diversify_reaches_unique_ratio():
    plan = _rep_plan(8)
    fixed = diversify(plan)
    r = critic_review(fixed)
    assert r["unique_ratio"] >= MIN_UNIQUE_RATIO
    assert r["ok"], r["fails"]
    ids = [s["layout"] for s in fixed["slides"]]
    assert all(a != b for a, b in zip(ids, ids[1:]))
    assert len(set(ids)) / len(ids) >= MIN_UNIQUE_RATIO


def test_text_streak_is_broken():
    slides = [{"layout": lid, "title": lid, "thesis": "t", "lineage": [{"rows": 1.0}],
               "options": [{"name": "A", "score": 1.0}],
               "kpis": [{"label": "n", "value": 1.0}]}
              for lid in ("hero_thesis", "decision_brief", "evidence_appendix",
                          "hero_thesis", "decision_brief")]
    plan = {"slides": slides, "evidence": {"values": [1.0]}}
    r = critic_review(plan)
    assert any(f["rule"] == "text_streak" for f in r["fails"])
    fixed = diversify(plan)
    r2 = critic_review(fixed)
    assert r2["ok"], r2["fails"]


def test_nonfinite_fails_critic():
    plan = {"slides": [{"layout": "hero_thesis", "title": "x", "kpis": [{"label": "n", "value": float("nan")}]}]}
    r = critic_review(plan)
    assert any(f["rule"] == "nonfinite" for f in r["fails"])


# ---------------------------------------------------------------- provenance

def test_invented_figure_fails_provenance():
    plan = {
        "slides": [{"layout": "hero_thesis", "title": "Growth hit 99.9 percent",
                    "kpis": [{"label": "n", "value": 1.0}]}],
        "evidence": {"values": [1.0, 2.0, 3.0]},
    }
    rec = provenance_check(plan)
    assert rec["ok"] is False
    assert any(abs(f["value"] - 99.9) < 1e-9 for f in rec["fails"])


def test_source_backed_figure_passes_provenance():
    plan = {
        "slides": [{"layout": "hero_thesis", "title": "Anchor",
                    "kpis": [{"label": "n", "value": 12.5, "delta": 2.5}]}],
        "evidence": {"values": [10.0, 12.5]},
    }
    rec = provenance_check(plan)
    assert rec["ok"], rec["fails"]


def test_nonfinite_fails_provenance():
    plan = {
        "slides": [{"layout": "hero_thesis", "title": "x", "kpis": [{"label": "n", "value": float("inf")}]}],
        "evidence": {"values": [1.0]},
    }
    rec = provenance_check(plan)
    assert rec["ok"] is False
    assert any(f.get("rule") == "nonfinite" for f in rec["fails"])


# ---------------------------------------------------------------- 4-route contract + flag

def test_flag_off_returns_disabled_on_all_four_routes(client_off):
    r = client_off.get("/variation/skill")
    assert r.status_code == 403
    assert r.json()["error"] == "disabled"
    assert r.json()["flag"] == FLAG
    for path, body in (
        ("/variation/compose", {"bundle": {"rows": [{"a": 1}]}}),
        ("/variation/check", {"plan": {"slides": []}}),
        ("/variation/render", {"plan": {"slides": []}, "format": "html"}),
    ):
        resp = client_off.post(path, json=body)
        assert resp.status_code == 403, path
        assert resp.json()["error"] == "disabled"


def test_four_routes_when_flag_on(client_on):
    sk = client_on.get("/variation/skill")
    assert sk.status_code == 200, sk.text
    body = sk.json()
    assert len(body["layouts"]) == 16
    assert len(body["themes"]) == 8
    assert "/variation/compose" in body["contract"]

    bundle = showcase_bundle()
    c = client_on.post("/variation/compose", json={"bundle": bundle, "use_model": False})
    assert c.status_code == 200, c.text
    plan = c.json()["plan"]
    assert c.json()["provider"]["name"]
    assert len(plan["slides"]) == 16

    chk = client_on.post("/variation/check", json={"plan": plan})
    assert chk.status_code == 200, chk.text
    assert chk.json()["ok"] is True
    assert chk.json()["provenance"]["ok"] is True

    html = client_on.post("/variation/render", json={"plan": plan, "format": "html"})
    assert html.status_code == 200, html.text[:400]
    assert b"data-layout=" in html.content

    pptx = client_on.post("/variation/render", json={"plan": plan, "format": "pptx"})
    assert pptx.status_code == 200, pptx.text[:400]
    assert pptx.content[:2] == b"PK"
    assert pptx.headers["x-variation-slides"] == "16"


def test_compose_from_arbitrary_rows_is_dataset_agnostic(flag_on):
    rows = [
        {"dim": "A", "bucket": "U", "t": "2024-01", "v": 10.0, "w": 2.0},
        {"dim": "A", "bucket": "V", "t": "2024-02", "v": 12.0, "w": 3.0},
        {"dim": "B", "bucket": "U", "t": "2024-03", "v": 9.0, "w": 4.0},
        {"dim": "B", "bucket": "V", "t": "2024-04", "v": 14.0, "w": 5.0},
        {"dim": "C", "bucket": "U", "t": "2024-05", "v": 11.0, "w": 1.0},
        {"dim": "C", "bucket": "V", "t": "2024-06", "v": 13.0, "w": 2.0},
    ]
    # no industry vocabulary in the payload -- just generic column names
    plan = compose({"rows": rows, "brief": "minimal dark print"}, use_model=False, seed=3)
    assert plan["provider"]["name"] == "offline"
    assert plan["slides"]
    assert plan["theme"] in THEME_IDS
    ids = [s["layout"] for s in plan["slides"]]
    assert all(lid in LAYOUT_IDS for lid in ids)
    if len(ids) >= 5:
        r = critic_review(plan)
        assert r["ok"], r["fails"]
    src = json.dumps(plan)
    for word in ("warehouse", "huawei", "jpmorgan", "retail", "pipeline"):
        assert word not in src.lower()


def test_insights_from_rows_uses_column_shape_not_names():
    rows = [{"k": "x", "n": 3.0}, {"k": "y", "n": 1.0}, {"k": "z", "n": 0.5}]
    ins = insights_from_rows(rows)
    kinds = {tuple(sorted(i.keys())) for i in ins}
    assert any("funnel" in i or "kpis" in i or "table" in i for i in ins)
    assert kinds  # produced something
    b = normalize_bundle({"rows": rows})
    assert b["insights"]


def test_cli_flag_off(flag_off):
    from deck_engine.variation.__main__ import main
    assert main(["skill"]) == 2


def test_cli_skill_and_showcase(flag_on, tmp_path, capsys):
    from deck_engine.variation.__main__ import main
    assert main(["skill"]) == 0
    out = capsys.readouterr().out
    pack = json.loads(out)
    assert pack["version"] == "nl111"
    dest = tmp_path / "show"
    assert main(["showcase", "-o", str(dest), "-f", "html"]) == 0
    html = dest.with_suffix(".html").read_text(encoding="utf-8")
    assert 'data-layout="hero_thesis"' in html


def test_provider_receipt_never_requires_openvault(flag_on, monkeypatch):
    monkeypatch.delenv("OPENVAULT_URL", raising=False)
    monkeypatch.delenv("OPENVAULT_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("CLAUDE_SHIM_URL", raising=False)
    monkeypatch.delenv("DMS_LLM_DIRECT", raising=False)
    plan = compose(showcase_bundle(), use_model=True, seed=0)
    assert plan["provider"]["name"] == "offline"
    assert "openvault" not in json.dumps(plan["provider"]).lower()


def test_render_rejects_unknown_layout():
    with pytest.raises(ValueError):
        render_pptx({"slides": [{"layout": "not_a_layout", "title": "x"}]})


def test_engine_compose_does_not_call_llm_or_read_keys(monkeypatch):
    """Law 3: even with keys present and use_model=True, the engine stays offline."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setenv("CURSOR_API_KEY", "cursor-test")
    monkeypatch.setenv("CLAUDE_SHIM_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("DMS_LLM_DIRECT", "1")
    import urllib.request

    def boom(*_a, **_k):
        raise AssertionError("variation engine must not open a network socket")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    src = "\n".join(p.read_text(encoding="utf-8") for p in sorted(VAR.glob("*.py")))
    assert "urllib.request" not in src
    assert "subprocess" not in src
    plan = compose(showcase_bundle(), use_model=True, seed=0)
    assert plan["provider"]["name"] == "offline"
    assert plan["provider"]["reason"] == "engine_no_llm"


def test_empty_evidence_pool_fails_closed():
    slide = {"layout": "hero_thesis", "title": "Growth hit 99.9 percent",
             "kpis": [{"label": "n", "value": 1.0}]}
    for evidence in ({"note": "x"}, {"values": []}, None):
        plan = {"slides": [slide], "evidence": evidence} if evidence is not None else {"slides": [slide]}
        rec = provenance_check(plan)
        assert rec["ok"] is False, evidence
        assert any(abs(f.get("value", 0) - 99.9) < 1e-9 for f in rec["fails"])


def test_render_route_refuses_untraced_figures(client_on):
    plan = {
        "theme": "editorial_light",
        "slides": [{"layout": "hero_thesis", "title": "Growth hit 99.9 percent",
                    "thesis": "claim", "kpis": [{"label": "n", "value": 1.0}]}],
        "evidence": {"values": [1.0]},
    }
    r = client_on.post("/variation/render", json={"plan": plan, "format": "html"})
    assert r.status_code == 422, r.text[:400]
    body = r.json()
    assert body["error"] == "governance"
    assert "data-layout" not in r.text


def test_svg_color_rejects_script_injection():
    from deck_engine.variation.charts_ext import svg_line
    from deck_engine.variation.themes import get_theme
    theme = get_theme("editorial_light")
    bad = [{"name": "s", "values": [1.0, 2.0, 3.0],
            "color": '#000"/><script>alert(1)</script>'}]
    html = svg_line(200, 100, ["a", "b", "c"], bad, theme)
    assert "<script" not in html.lower()
    assert "alert(1)" not in html


@pytest.mark.parametrize("slide", [
    {"layout": "split_chart_narrative", "title": "s",
     "categories": ["a", "b", "c"],
     "series": [{"name": "Observed", "values": [99.9, 1.0, 1.0]}],
     "takeaways": ["plain"]},
    {"layout": "forecast_fan", "title": "s",
     "categories": ["a", "b"], "p10": [99.9, 1.0], "p50": [1.0, 1.0], "p90": [1.0, 1.0]},
    {"layout": "heatmap_cohort", "title": "s",
     "heatmap": {"row_labels": ["r"], "col_labels": ["c"], "values": [[99.9]]}},
    {"layout": "sparkline_multiples", "title": "s",
     "sparklines": [{"label": "S1", "values": [99.9, 1.0], "latest": 1.0}]},
    {"layout": "scorecard_comparison", "title": "s",
     "table": {"columns": ["Entity", "Score"], "rows": [["A", 99.9]]}},
])
def test_list_valued_invented_figures_fail_provenance_and_render(client_on, slide):
    plan = {"theme": "editorial_light", "slides": [slide], "evidence": {"values": [1.0]}}
    rec = provenance_check(plan)
    assert rec["ok"] is False
    assert any(abs(f.get("value", 0) - 99.9) < 1e-9 for f in rec["fails"]), rec["fails"]
    r = client_on.post("/variation/render", json={"plan": plan, "format": "html"})
    assert r.status_code == 422, r.text[:500]
    assert r.json()["error"] == "governance"
    assert "data-layout" not in r.text


def test_evidence_slides_do_not_seed_the_pool():
    plan = {
        "slides": [{"layout": "hero_thesis", "title": "Growth hit 99.9 percent",
                    "kpis": [{"label": "n", "value": 1.0}]}],
        "evidence": {"values": [1.0], "slides": [{"kpis": [{"value": 99.9}]}]},
    }
    rec = provenance_check(plan)
    assert rec["ok"] is False
    assert any(abs(f.get("value", 0) - 99.9) < 1e-9 for f in rec["fails"])


@pytest.mark.parametrize("cell,pool", [
    ("1e2", [1.0]),
    ("99_9", [99.0, 9.0]),
    ("9.99e1", [9.99]),
])
def test_numeric_string_cells_use_float_not_token(client_on, cell, pool):
    """Render uses float(); provenance must use the same value, not TOKEN scraps."""
    heatmap = {
        "layout": "heatmap_cohort", "title": "s",
        "heatmap": {"row_labels": ["r"], "col_labels": ["c"], "values": [[cell]]},
    }
    series = {
        "layout": "split_chart_narrative", "title": "s",
        "categories": ["a"], "series": [{"name": "Observed", "values": [cell]}],
        "takeaways": ["plain"],
    }
    for slide in (heatmap, series):
        plan = {"theme": "editorial_light", "slides": [slide], "evidence": {"values": pool}}
        rec = provenance_check(plan)
        assert rec["ok"] is False, (cell, rec["fails"][:6])
        rendered = float(cell)
        assert any(abs(f.get("value", 0) - rendered) < 1e-9 for f in rec["fails"]), rec["fails"][:6]
        r = client_on.post("/variation/render", json={"plan": plan, "format": "html"})
        assert r.status_code == 422, r.text[:400]
        assert r.json()["error"] == "governance"
        assert "data-layout" not in r.text


def test_rendered_sql_unit_owner_strings_are_traced():
    plan = {
        "slides": [{"layout": "evidence_appendix", "title": "t",
                    "kpis": [{"label": "n", "value": 1.0, "unit": "99.9x"}],
                    "lineage": [{"sql": "limit 99.9", "source": "src 99.9",
                                 "owner": "own 99.9", "when": "99.9"}]}],
        "evidence": {"values": [1.0]},
    }
    rec = provenance_check(plan)
    assert rec["ok"] is False
    assert any(abs(f.get("value", 0) - 99.9) < 1e-9 for f in rec["fails"])




# ---------------------------------------------------------------- fail closed, and no second way

@pytest.mark.parametrize("title", ["1950 orders were late", "RM99.9 saved", "RM50 less", "9 fewer", "Since 2019", "On 2025-04-01"])
def test_unknown_figures_years_and_dates_in_text_fail(title):
    plan = {"slides": [{"layout": "hero_thesis", "title": title, "thesis": "t", "kpis": [{"label": "n", "value": 10.0}]}],
            "evidence": {"rows": [{"month": "2024-01", "n": 10.0, "m": 1.0}]}}
    assert provenance_check(plan)["ok"] is False          # 9 = 10 - 1 is nobody's declared transform
    plan["slides"][0]["title"] = "Since 2024, Q4 view of 2024-01"
    assert provenance_check(plan)["ok"] is True


def test_a_declared_transform_needs_operands_in_the_evidence():
    slide = {"layout": "hero_thesis", "title": "9 fewer", "thesis": "t", "kpis": [{"label": "n", "value": 10.0}]}
    good = {"values": [10.0, 1.0], "derived": [{"op": "delta", "of": [10, 1]}]}
    bad = {"values": [10.0, 1.0], "derived": [{"op": "delta", "of": [11, 2]}, {"op": "eval", "of": [9, 0]}, "9"]}
    assert provenance_check({"slides": [slide]}, good)["ok"] is True
    assert provenance_check({"slides": [slide]}, bad)["ok"] is False


def test_an_unfit_layout_is_refused_not_rendered_empty(client_on):
    plan = {"slides": [{"layout": "forecast_fan", "title": "t", "thesis": "same"}], "evidence": {"values": [1.0]}}
    r = client_on.post("/variation/render", json={"plan": plan, "format": "pptx"})
    assert r.status_code == 422 and r.json()["error"] == "governance" and r.json()["fit"]["fails"][0]["rule"] == "unfit_layout"


def test_rows_beside_a_plan_win_over_the_plans_own_evidence(client_on):
    plan = {"slides": [{"layout": "hero_thesis", "title": "t", "thesis": "x", "kpis": [{"label": "n", "value": 99.9}]}],
            "evidence": {"values": [99.9]}}
    for path in ("/variation/check", "/variation/render"):
        r = client_on.post(path, json={"plan": plan, "bundle": {"rows": [{"n": 1.0}], "evidence": {"values": [99.9]}}, "format": "html"})
        assert r.json().get("ok") is not True and b"data-layout" not in r.content, path


def test_missing_cells_are_not_drawn_as_zero():
    rows = [{"t": "2024-01", "a": "X", "b": "U", "v": 3.0}, {"t": "2024-02", "a": "Y", "b": "V", "v": None}, {"t": "2024-03", "a": "Z", "b": "U", "v": 5.0}]
    ins = insights_from_rows(rows)
    series = next(i for i in ins if i.get("series"))
    assert series["categories"] == ["2024-01", "2024-03"] and series["series"][0]["values"] == [3.0, 5.0]
    assert not any(i.get("heatmap") for i in ins)            # the grid is not complete


def test_a_deck_from_rows_passes_its_own_gates():
    from deck_engine.variation.director import govern
    plan = compose({"rows": [{"dim": d, "t": f"2024-0{i + 1}", "v": 10.0 + i * i, "w": 2.0 + i} for i, d in enumerate("ABCDEF")]})
    g = govern(plan)
    assert g["ok"], (g["critic"]["fails"], g["fit"], g["provenance"]["fails"][:5])


def test_the_engine_and_the_studio_do_not_use_the_bench():
    for p in [*(ROOT / "deck_engine").rglob("*.py"), *(ROOT / "app_studio").rglob("*.py")]:
        if VAR not in p.parents:
            text = p.read_text(encoding="utf-8")
            assert "deck_engine.variation" not in text and "from .variation" not in text and "from ..variation" not in text, p
