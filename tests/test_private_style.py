"""Synthetic private house-style profile. No real profile is read or copied."""
from __future__ import annotations

import json
from pathlib import Path

from deck_engine import engine, private_assets
from deck_engine.studio import pagewise
from deck_engine.studio import private_style as PS
from deck_engine.studio.work import desk
from deck_engine.style import list_packs, load_pack, resolve

HEAD = PS.HEAD

SCHEMA = "deck-engine.private-style-profile/1"
ACCENT = "#123456"
TITLE_INK = "#123456"
TABLE_H = "#334455"


def _syn(**extra) -> dict:
    body = {
        "schema": SCHEMA,
        "private": True,
        "do_not_publish": True,
        "engine_mapping": {
            "pack_overrides": {
                "colors": {
                    "accent": ACCENT, "title_ink": TITLE_INK,
                    "table_header": TABLE_H, "table_header_ink": "#FFFFFF",
                    "ink": "#111111",
                },
                "fonts": {
                    "display": ["Arial", "Microsoft YaHei"],
                    "body": ["Arial", "Microsoft YaHei"],
                    "num": ["Arial"],
                    "office_latin": "Arial", "office_ea": "Microsoft YaHei",
                },
                "type_px": {
                    "title": 40, "subtitle": 20, "h3": 20, "body": 18,
                    "small": 16, "foot": 14, "kpi": 50, "big": 160,
                },
                "margin_px": 80,
                "density": "dense",
                "chrome": {"tabs": True, "page_number": "br", "footer_rule": True,
                           "brand_text": "", "source_label": "Source: "},
            }
        },
        "palette": {"paper": "#FFFFFF", "ink": "#111111", "accent": ACCENT},
        "fonts": {"display": "Arial", "body": "Arial"},
        "type_scale_pt": {"title": 20},
        "titles": {"weight": 700},
        "density": {"name": "dense"},
        "margins_and_grid": {"margin_px": 80},
        "tables": {"header": TABLE_H},
        "charts": {"grid": False},
        "diagrams": {"stroke": 2},
        "cover": {"layout": "split"},
        "agenda": {"layout": "list"},
        "section_divider": {"bar": True},
        "closing": {"cta": "next steps"},
        "section_tabs": {"on": True},
        "header_footer_logo": {"logo": "top-right"},
        "archetypes": ["cards"],
        "documents_profile": {"heading": "report-blue", "body_pt": 12},
        "creativity": {"fixed": "colour roles", "free": "chart type"},
        "unknown_top": "drop me",
    }
    body.update(extra)
    return body


def _put(d: Path, data: dict | None = None, md: str | None = None) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    if data is not None:
        (d / "private_style.json").write_text(json.dumps(data), encoding="utf-8")
    if md is not None:
        (d / "private_style.md").write_text(md, encoding="utf-8")
    return d


def _use(monkeypatch, d: Path):
    monkeypatch.setenv("DECK_ENGINE_PRIVATE_STYLE", str(d))
    PS.clear_cache()


def test_no_profile_resolve_matches_public_packs(monkeypatch, tmp_path):
    monkeypatch.setenv("DECK_ENGINE_PRIVATE_STYLE", str(tmp_path / "missing"))
    PS.clear_cache()
    assert PS.load() is None
    assert PS.prompt_text(None, "deck", "en") == ""
    for p in list_packs("deck"):
        pack = load_pack(p["name"])
        st = resolve({"pack": p["name"], "seed": 1})
        assert st.c["accent"] == pack["colors"]["accent"]
        assert st.private_flags == {}
        assert st.private_warn == ""


def test_synthetic_profile_maps_and_explicit_choices_win(monkeypatch, tmp_path):
    d = _put(tmp_path / "style", _syn())
    _use(monkeypatch, d)
    ps = PS.load()
    assert ps is not None
    st = resolve({"seed": 1, "margin_scale": 1.0})
    assert st.c["accent"] == ACCENT
    assert st.c["title_ink"] == TITLE_INK
    assert st.c["table_header"] == TABLE_H
    assert st.fonts["display"][0] == "Arial"
    assert st.t["title"] == round(40 * 0.95)
    assert st.margin == 80
    assert st.density == "dense"
    red = load_pack("huawei-red")
    st_pack = resolve({"pack": "huawei-red", "seed": 1})
    assert st_pack.c["accent"] == red["colors"]["accent"]
    st_acc = resolve({"seed": 1, "accent": "#00AA00"})
    assert st_acc.c["accent"].lower() == "#00aa00"
    data = _syn()
    data["engine_mapping"]["pack_overrides"]["fonts"] = {
        "display": "Georgia", "body": "Calibri", "office_latin": "Georgia",
    }
    _put(d, data)
    PS.clear_cache()
    st_f = resolve({"seed": 1, "margin_scale": 1.0})
    assert st_f.fonts["display"][0] == "Georgia"
    assert st_f.fonts["body"][0] == "Calibri"
    assert st_f.fonts.get("office_latin") == "Georgia"
    bare = {"colors": {"accent": "#111111"}, "type": {"title": 20, "foot": 14}}
    mapped = PS.apply_pack(bare, PS.load())
    assert mapped["fonts"]["display"][0] == "Georgia"
    assert mapped["fonts"]["body"][0] == "Calibri"


def test_invalid_json_schema_colour_and_size_are_ignored(monkeypatch, tmp_path):
    d = tmp_path / "bad"
    d.mkdir()
    (d / "private_style.json").write_text("{not json", encoding="utf-8")
    _use(monkeypatch, d)
    assert PS.load() is None and "json" in PS.warning()
    _put(d, {"schema": "other/1", "engine_mapping": {"pack_overrides": {"colors": {"accent": ACCENT}}}})
    PS.clear_cache()
    assert PS.load() is None and "schema" in PS.warning()
    st = resolve({"seed": 1})
    assert st.private_warn and "schema" in st.private_warn
    _put(d, _syn())
    data = json.loads((d / "private_style.json").read_text(encoding="utf-8"))
    data["engine_mapping"]["pack_overrides"]["colors"]["accent"] = "#12"
    (d / "private_style.json").write_text(json.dumps(data), encoding="utf-8")
    PS.clear_cache()
    assert PS.load() is None and "colour" in PS.warning()
    note = _syn()
    note["palette"] = {"paper": "warm cream", "accent": ACCENT}
    _put(d, note)
    PS.clear_cache()
    assert PS.load() is not None
    red = _syn()
    red["engine_mapping"]["pack_overrides"]["colors"]["accent"] = "red"
    _put(d, red)
    PS.clear_cache()
    assert PS.load() is None and "colour" in PS.warning()
    (d / "private_style.json").write_bytes(b"{" + b"a" * (PS.JSON_MAX + 8) + b"}")
    PS.clear_cache()
    assert PS.load() is None and "large" in PS.warning()
    spec = {
        "kind": "deck",
        "meta": {"title": "Fictional mill", "lang": "en"},
        "style": {"seed": 1},
        "slides": [{"layout": "cover", "title": "Fictional mill review"}],
    }
    PS.clear_cache()
    _put(d, {"schema": "nope"})
    PS.clear_cache()
    rep = engine.render(spec, formats=("html",))["report"]
    assert any("schema" in str(w) for w in (rep.get("warnings") or []))


def test_path_confinement_rejects_parent_escape(tmp_path):
    base = tmp_path / "style"
    base.mkdir()
    secret = tmp_path / "outside"
    secret.mkdir()
    (secret / "private_style.json").write_text("{}", encoding="utf-8")
    assert PS._safe_child(base, "../outside/private_style.json") is None
    (base / "private_style.json").write_text("{}", encoding="utf-8")
    got = PS._safe_child(base, "private_style.json")
    assert got is not None and got.parent == base.resolve()
    assert PS._safe_child(base, Path("..") / "outside" / "private_style.json") is None


def test_do_not_publish_on_output_when_profile_is_private(monkeypatch, tmp_path):
    d = _put(tmp_path / "style", _syn())
    _use(monkeypatch, d)
    spec = {
        "kind": "deck",
        "meta": {"title": "Fictional mill", "lang": "en"},
        "style": {"seed": 1},
        "slides": [{"layout": "cover", "title": "Fictional mill review"}],
    }
    rep = engine.render(spec, formats=("html",))["report"]
    assert rep.get("private_style") is True
    assert rep.get("do_not_publish") is True
    html = engine.render(spec, formats=("html",))["files"]["deck.html"].decode("utf-8")
    assert "--title-ink:" + TITLE_INK in html
    from deck_engine import html as H
    doc, _ = H.build({
        "kind": "deck",
        "meta": {"title": "Fictional mill", "lang": "en"},
        "style": {"seed": 1},
        "slides": [{"title": "Fictional mill output",
                    "blocks": [{"type": "table", "columns": [{"key": "a", "label": "A"}],
                                "rows": [{"a": "1"}]}]}],
    })
    assert "tbl-house" in doc
    assert "--table-header:" + TABLE_H in doc


def test_same_mode_sample_wins_and_gaps_named(monkeypatch, tmp_path):
    d = _put(tmp_path / "style", _syn())
    _use(monkeypatch, d)
    ps = PS.load()
    t = PS.prompt_text(ps, "deck", "en", sample_wins=True)
    assert HEAD in t
    assert "follow the sample" in t.lower()
    assert "table header" in t.lower()
    t2 = PS.prompt_text(ps, "deck", "en", sample_wins=False)
    assert "follow the sample" not in t2.lower()
    doc = PS.prompt_text(ps, "doc", "en")
    assert "documents profile" in doc.lower()
    assert "type_scale_pt" not in doc
    g = desk._guide(tmp_path, "")
    assert HEAD in g
    gdoc = desk._guide(tmp_path, "minutes")
    assert "documents profile" in gdoc.lower()
    h = pagewise._house("en", like=None)
    assert HEAD in h
    h2 = pagewise._house("en", like={"pages": [1]})
    assert "follow the sample" in h2.lower()
    assert PS.apply_report({}).get("private_style") is True
    assert PS.apply_report({}).get("do_not_publish") is True


def test_prompt_cap_truncates_at_section_boundary(monkeypatch, tmp_path):
    sections = []
    for i in range(20):
        sections.append(f"## Block {i}\n" + ("x" * 400))
    md = "\n\n".join(sections)
    d = _put(tmp_path / "style", _syn(), md=md)
    _use(monkeypatch, d)
    ps = PS.load()
    t = PS.prompt_text(ps, "deck", "en")
    assert len(t) <= PS.PROMPT_CAP
    assert t.startswith((HEAD, "#")) or HEAD in t[:80]
    assert "Fixed (must follow)" in t
    assert not t.endswith("x") or t.count("## Block") < 20


def test_repo_clean_flags_a_profile_inside_the_repo(tmp_path):
    repo = tmp_path / "fake_repo"
    (repo / "docs").mkdir(parents=True)
    leaked = repo / "docs" / "private_style.json"
    leaked.write_text(json.dumps(_syn()), encoding="utf-8")
    hits = private_assets.check_repo_clean(repo)
    assert hits and any("private style profile" in h for h in hits), hits
    leaked.unlink()
    other = repo / "docs" / "notes.md"
    other.write_text('{"schema": "deck-engine.private-style-profile/1"}', encoding="utf-8")
    hits = private_assets.check_repo_clean(repo)
    assert hits and any("schema" in h for h in hits), hits
    from conftest import ROOT
    assert private_assets.check_repo_clean(ROOT) == []


def test_document_packs_resolve_without_type_key():
    for name in ("gov-official", "memo", "report-blue"):
        st = resolve({"pack": name, "seed": 1})
        assert st.t["title"] >= 14 and st.c["ink"] and st.c["paper"]
