"""Table shape (#52): a model that writes columns as strings or rows as lists gets a schema error
(and a repair line from /check), not a crash inside the renderer. No browser."""
import copy

from conftest import load
from deck_engine import schema


def _doc_with(table):
    spec = copy.deepcopy(load("doc-memo.json"))
    spec["body"] = [{"type": "heading", "level": 1, "text": "Fictional"}, dict({"type": "table", "caption": "t"}, **table)]
    return spec


def test_doc_table_string_columns_and_list_rows_are_schema_errors():
    errs = schema.validate(_doc_with({"columns": ["Region", "Sales"], "rows": [["North", 1], ["South", 2]]}))
    assert "body[1].columns[0]: must be an object {key, label}, got str 'Region'" in errs
    assert "body[1].columns[1]: must be an object {key, label}, got str 'Sales'" in errs
    assert "body[1].rows[0]: must be an object keyed by column key, got list" in errs


def test_doc_table_missing_columns_total_and_bad_body():
    assert schema.validate(_doc_with({"rows": []})) == ["body[1].columns: table needs columns, a list of {key, label} objects"]
    errs = schema.validate(_doc_with({"columns": [{"key": "r", "label": "R"}], "rows": [{"r": 1}], "total": ["x"]}))
    assert errs == ["body[1].total: must be an object keyed by column key"]
    spec = _doc_with({"columns": [{"key": "r"}]})
    spec["body"].append("a stray string")
    assert schema.validate(spec) == ["body[2]: must be an object with a type"]
    spec["body"] = {"type": "paragraph"}
    assert schema.validate(spec) == ["body: must be a list of blocks"]


def test_deck_table_string_columns_and_non_object_block():
    spec = copy.deepcopy(load("portfolio-matrix.json"))
    i, j = next((i, j) for i, s in enumerate(spec["slides"]) for j, b in enumerate(s.get("blocks") or []) if b.get("type") == "table")
    spec["slides"][i]["blocks"][j]["columns"] = ["Store", "Sales"]
    spec["slides"][i]["blocks"].append(7)
    errs = schema.validate(spec)
    assert f"slides[{i}].blocks[{j}].columns[0]: must be an object {{key, label}}, got str 'Store'" in errs
    assert any(e.endswith(": must be an object with a type") for e in errs)


def test_examples_still_validate():
    for name in ("doc-gov-notice.json", "doc-annual-report.json", "doc-memo.json", "retail-board.json",
                 "hw-business-review.json", "portfolio-matrix.json"):
        assert schema.validate(load(name)) == [], name


def test_check_endpoint_returns_422_not_500(policy):
    from fastapi.testclient import TestClient
    from deck_engine.api import create_app
    c = TestClient(create_app())
    r = c.post("/check", json={"spec": _doc_with({"columns": ["Region"], "rows": [["North"]]})})
    assert r.status_code == 422 and r.json()["error"] == "spec", r.text
    assert any("columns[0]: must be an object" in e for e in r.json()["errors"])
