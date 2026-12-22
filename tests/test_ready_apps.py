"""The ready-made apps (app_studio/ready): each scores 100 in both languages, works empty, and the ERP's order really becomes stock
moves and an invoice. Also the runtime parts they brought: links, search, hand-overs, printed pages, calculated columns, 3D."""
import json
import math
import struct

import pytest

from app_studio import ready, spec as SP, sqlcheck
from app_studio.runtime.server import App, calc

BOTH = [(i, lang) for i in ready.APPS for lang in ("en", "zh")]


def _bad(rep):
    return [f"{i['severity']} {i['rule']}: {i['msg']}" for i in rep["issues"] if i["severity"] in ("fail", "warn")]


@pytest.mark.parametrize("app_id,lang", BOTH)
def test_every_ready_app_scores_100(app_id, lang, tmp_path):
    rep = ready.make(app_id, lang, tmp_path / "a", browser=False)
    assert rep["score"] == 100, _bad(rep)


@pytest.mark.parametrize("app_id", list(ready.APPS))
def test_every_ready_app_opens_in_a_browser(app_id, tmp_path, needs_browser):
    lang = "zh" if list(ready.APPS).index(app_id) % 2 else "en"
    rep = ready.make(app_id, lang, tmp_path / "a")
    assert rep["score"] == 100 and not [i for i in rep["issues"] if i["rule"] == "run" and i["severity"] != "info"], _bad(rep)


@pytest.mark.parametrize("app_id", list(ready.APPS))
def test_every_ready_app_works_empty(app_id, tmp_path):
    rep = ready.make(app_id, "zh", tmp_path / "a", rows=False, browser=False)
    assert rep["fails"] == 0, _bad(rep)
    app = App(tmp_path / "a")
    assert not any(app.list_rows(t, {})["total"] for t in app.tables)      # nothing invented is left in it


def test_the_catalog_has_a_picture_and_both_languages_for_each():
    from pathlib import Path
    pics = Path(ready.__file__).resolve().parents[1] / "static" / "ready"
    for r in ready.catalog():
        assert r["name"]["en"] and r["name"]["zh"] and r["about"]["en"] and r["about"]["zh"]
        assert all((pics / f"{r['id']}-{x}.jpg").is_file() for x in ("en", "zh")), r["id"]


@pytest.fixture(scope="module")
def erp(tmp_path_factory):
    out = tmp_path_factory.mktemp("erp") / "a"
    ready.make("erp", "en", out, browser=False)
    return out


@pytest.fixture
def app(erp, tmp_path):
    import shutil
    shutil.copy(erp / "app.db", tmp_path / "app.db")
    return App(erp, tmp_path / "app.db")


def _call(app, method, path, body=None):
    path, _, q = path.partition("?")
    st, ct, blob = app.handle(method, "/api/" + path, q, json.dumps(body).encode() if body is not None else None, "Ana")
    return st, json.loads(blob) if "json" in ct else blob.decode()


def test_an_order_ships_and_becomes_an_invoice_and_one_undo_takes_all_back(app):
    units = lambda: {r["sku"]: r["units"] for r in app.run_query("stock_list", {})["rows"]}      # noqa: E731
    before, no = units(), app.run_query("to_ship", {})["rows"][0]["no"]
    lines = app.run_sql("SELECT sku, qty, price FROM order_lines WHERE order_no = ?", (no,))["rows"]
    assert _call(app, "POST", f"t/orders/{no}/do/invoice")[0] == 409             # not shipped yet
    st, j = _call(app, "POST", f"t/orders/{no}/do/ship")
    assert st == 201 and j["lines"] == len(lines)
    assert {k: before[k] - v for k, v in units().items() if v != before[k]} == {x["sku"]: x["qty"] for x in lines}
    st, inv = _call(app, "POST", f"t/orders/{no}/do/invoice")
    assert st == 201 and inv["id"].startswith("INV-") and inv["row"]["order_no"] == no
    copied = app.run_sql("SELECT sku, qty, price, amount FROM invoice_lines WHERE invoice_no = ?", (inv["id"],))["rows"]
    assert [(x["sku"], x["qty"], x["price"]) for x in copied] == [(x["sku"], x["qty"], x["price"]) for x in lines]
    assert all(math.isclose(x["amount"], x["qty"] * x["price"]) for x in copied)
    assert _call(app, "GET", f"t/orders/{no}")[1]["actions"][1]["made"] == inv["id"]             # the order shows its invoice
    assert _call(app, "POST", f"t/orders/{no}/do/invoice")[0] == 409                               # and gives no second one
    total = sum(x["qty"] * x["price"] for x in lines) * 1.09
    page = _call(app, "GET", f"print/invoices/{inv['id']}")[1]
    assert f"{total:,.2f}" in page and inv["id"] in page and "<script>" not in page
    assert _call(app, "POST", f"undo/{inv['audit']}")[0] == 200
    assert _call(app, "GET", f"t/invoices/{inv['id']}")[0] == 404
    assert not app.run_sql("SELECT 1 FROM invoice_lines WHERE invoice_no = ?", (inv["id"],))["rows"]
    assert _call(app, "GET", f"t/orders/{no}")[1]["row"]["status"] == "Shipped"


def test_a_hand_over_that_fails_halfway_leaves_nothing(app):
    no = app.run_query("to_ship", {})["rows"][0]["no"]
    app.tables["orders"]["actions"][0]["lines"]["map"]["kind"] = "nonsense"
    n = app.list_rows("moves", {})["total"]
    assert _call(app, "POST", f"t/orders/{no}/do/ship")[0] == 422
    assert app.list_rows("moves", {})["total"] == n and _call(app, "GET", f"t/orders/{no}")[1]["row"]["status"] == "Confirmed"


def test_a_note_links_two_records_and_is_found_from_both(app):
    st, _ = _call(app, "POST", "notes/customers/1", {"text": "Waits for @[SO-2003](orders/SO-2003) <b>"})
    assert st == 201
    assert _call(app, "GET", "t/customers/1")[1]["notes"][0]["user"] == "Ana"
    m = _call(app, "GET", "t/orders/SO-2003")[1]["mentions"]
    assert [(x["tbl"], x["rid"], x["title"]) for x in m] == [("customers", "1", app.get_row("customers", "1")["row"]["name"])]
    assert _call(app, "POST", "notes/customers/1", {"text": "@[x](orders/SO-9)"})[0] == 422          # no such order
    assert _call(app, "POST", "notes/customers/1", {"text": "  "})[0] == 422
    nid = _call(app, "GET", "t/customers/1")[1]["notes"][0]["id"]
    assert app.handle("DELETE", f"/api/notes/{nid}", user="Ben")[0] == 403                              # another person's note stays
    assert _call(app, "DELETE", f"notes/{nid}")[0] == 200


def test_search_finds_records_of_every_table_and_takes_signs_as_signs(app):
    rows = _call(app, "GET", "find?q=INV-4001")[1]["rows"]
    assert rows[0]["table"] == "invoices" and rows[0]["id"] == "INV-4001"
    assert {r["table"] for r in _call(app, "GET", "find?q=Harbourline")[1]["rows"]} == {"customers"}
    assert _call(app, "GET", "find?q=%25")[1]["rows"] == []                     # a percent sign is not "everything"
    assert _call(app, "GET", "find?q=")[1]["rows"] == []


def test_calc_counts_and_refuses_everything_else():
    assert calc("qty * price * (1 - off)", {"qty": 3, "price": 10, "off": .1}) == 27
    assert calc("a / b", {"a": 1, "b": 0}) is None and calc("a - b", {"a": 5}) == 5
    for x in ("__import__('os')", "a ** 9", "a.b", "a if b else c", "a +"):
        with pytest.raises(ValueError):
            calc(x, {"a": 1, "b": 1, "c": 1})


def test_a_calculated_column_follows_and_cannot_be_typed(app):
    r = app.run_sql("SELECT * FROM order_lines LIMIT 1")["rows"][0]
    j = _call(app, "PATCH", f"t/order_lines/{r['id']}", {"qty": 7, "amount": 1})[1]
    assert j["row"]["amount"] == round(7 * r["price"], 6)


def test_a_typo_in_a_hand_over_or_a_page_is_found_before_it_ships():
    spec, files = ready.build("erp", "en")
    sets = {d["name"]: d for d in ready.sets(files)}
    assert SP.validate(spec, sets) == ([], [])

    def errors(change):
        s = json.loads(json.dumps(spec))
        change(s["tables"]["orders"])
        return " ".join(SP.validate(s, sets)[0])
    assert "'custmer'" in errors(lambda t: t["actions"][1]["map"].update(custmer="$customer_id"))
    assert "not a column of the row" in errors(lambda t: t["actions"][1]["map"].update(customer_id="$client"))
    assert "needs" in errors(lambda t: t["actions"][1]["map"].pop("customer_id"))
    assert "not one of its options" in errors(lambda t: t["actions"][0]["set"].update(status="Gone"))
    assert "print.fields" in errors(lambda t: t["print"]["fields"].append("nope"))
    s = json.loads(json.dumps(spec))
    s["tables"]["order_lines"]["columns"]["amount"]["calc"] = "qty * nme"
    assert "calc" in " ".join(SP.validate(s, sets)[0])


def test_pairs_are_allowed_and_a_join_that_repeats_rows_is_still_a_fail(tmp_path):
    out = tmp_path / "a"
    ready.make("bookings", "en", out, browser=False)
    app = App(out)
    app.queries = {"pairs": app.queries["clashes"]}
    assert not [i for i in sqlcheck.run(app)[0] if i["rule"] == "fanout"]
    app.queries = {"repeats": {"sql": "SELECT COUNT(*) AS n FROM bookings b JOIN bookings e ON b.thing = e.thing"}}
    assert [i for i in sqlcheck.run(app)[0] if i["rule"] == "fanout"]


def test_power_is_no_rate_and_a_rate_still_is():
    assert sqlcheck.col_kind("kw", {"label": "功率（千瓦）"}) is None
    assert sqlcheck.col_kind("x", {"label": "合格率"}) == "rate"


@pytest.mark.parametrize("say,want", [("做一个ERP，管订单和库存", "erp"), ("build me a full CRM", "crm360"), ("做一个CRM", "crm360"), ("a help desk with tickets", "servicedesk"), ("机房机柜布局", "dcroom"), ("app to design 3D printed parts", "parts3d"),
                                      ("会议室预约", "bookings"), ("我们的 OKR", "goals"), ("合同管理", "contracts"), ("报销系统", "expenses"), ("项目管理工具", "projects"), ("设备台账", "assets"), ("招聘和请假", "hr"), ("安全巡检", "inspections"), ("design requests board", "designdesk"),
                                      ("这个月人力分析，给领导看", None), ("a tracker for these site visits", None), ("three quotes, recommend one", None)])
def test_words_find_the_right_app(say, want):
    assert ready.match(say) == want


def test_the_chat_offers_the_ready_app_only_without_papers(tmp_path):
    from deck_engine.studio.work import brief
    b = brief.understand("做一个ERP，管订单、库存", [], [], tmp_path)
    assert (b["make"], b["ready"], len(b["questions"])) == ("app", "erp", 1)
    assert "ready" not in brief.rules("做一个ERP看板", [{"id": "1", "name": "订单.csv", "head": ""}], [], tmp_path)
    assert "ready" not in brief.rules("用PPT介绍我们的ERP项目", [], [], tmp_path)


def test_a_ready_app_opens_over_http_and_keeps_its_rows_as_data(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app_studio import router as AR, stack
    from deck_engine.studio import app as studio
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(stack, "browse", lambda *a, **k: [])
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    c = TestClient(studio.create_app())
    for a in c.get("/api/app/ready").json()["apps"]:                      # the gallery's pictures are served, not only on disk
        assert all(c.get(f"/app/static/ready/{a['id']}-{x}.jpg").headers["content-type"] == "image/jpeg" for x in ("en", "zh")), a["id"]
    assert c.get("/app/static/ready/..%2Fappstudio.js").status_code == 404
    assert len(c.get("/api/app/ready").json()["apps"]) == len(ready.APPS)
    r = c.post("/api/app/ready/goals", json={"lang": "zh", "rows": True}).json()
    assert r["score"] == 100
    p = c.get(f"/api/app/projects/{r['id']}").json()
    assert "OKR" in p["title"] and set(AR._project(r["id"])["datasets"]) == {"goals", "results", "checkins"}
    assert c.get(f"/api/app/versions/{r['version']}/run/api/spec").json()["app"]["lang"] == "zh"
    assert c.post("/api/app/ready/nope", json={}).status_code == 404
    import io
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(c.get("/api/app/ready/goals/tables.zip?lang=zh").content))
    assert "goals.csv" in z.namelist() and "客户" in z.read("goals.csv").decode("utf-8-sig")


JS = """(ts) => { const b = window.Space.stl(ts); let s = ''; new Uint8Array(b).forEach(x => { s += String.fromCharCode(x); }); return btoa(s); }"""


def test_the_3d_view_saves_closed_shapes_and_draws_near_things_last(needs_browser, tmp_path):
    import base64
    from pathlib import Path

    from playwright.sync_api import sync_playwright
    src = (Path(ready.__file__).resolve().parents[1] / "runtime" / "static" / "space.js").read_text("utf-8")
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome")
        except Exception:
            b = p.chromium.launch()
        pg = b.new_page()
        pg.set_content("<div id=h style='width:700px'></div>")
        pg.add_script_tag(content=src)
        blob = base64.b64decode(pg.evaluate(JS, [{"x": 1, "y": 2, "z": 0, "w": 10, "d": 20, "h": 5, "shape": "box"}, {"x": 40, "y": 0, "z": 0, "w": 10, "d": 10, "h": 8, "shape": "cylinder"}]))
        seen = pg.evaluate("""() => { window.Space.draw(document.getElementById('h'), [{x:0,y:0,z:0,w:1,d:1,h:1,label:'front'},{x:0,y:1.1,z:0,w:1,d:1,h:1,label:'back'},{x:3,y:0,z:0,w:1,d:1,h:1,label:'right'}], {});
          const at = (n) => { const b = [...document.querySelectorAll('g.thing')].find(e => e.getAttribute('aria-label') === n).getBBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
          return {front: at('front'), back: at('back'), right: at('right'), order: [...document.querySelectorAll('g.thing')].map(g => g.getAttribute('aria-label'))}; }""")
        b.close()
    n = struct.unpack_from("<I", blob, 80)[0]
    assert len(blob) == 84 + 50 * n
    tri = [struct.unpack_from("<12f", blob, 84 + 50 * i)[3:] for i in range(n)]
    vol, edges = 0.0, {}
    for t in tri:
        a, b_, c = t[:3], t[3:6], t[6:]
        vol += (a[0] * (b_[1] * c[2] - b_[2] * c[1]) - a[1] * (b_[0] * c[2] - b_[2] * c[0]) + a[2] * (b_[0] * c[1] - b_[1] * c[0])) / 6
        for u, v in ((a, b_), (b_, c), (c, a)):
            edges[(u, v)] = edges.get((u, v), 0) + 1
    assert math.isclose(vol, 10 * 20 * 5 + math.pi * 25 * 8, rel_tol=.002)                    # outward faces, the right size
    assert all(k == 1 and edges.get((v, u)) == 1 for (u, v), k in edges.items())               # closed: every edge has its partner
    assert seen["front"][1] > seen["back"][1] and seen["right"][0] > seen["front"][0]          # as on a floor plan, not mirrored
    assert seen["order"].index("back") < seen["order"].index("front")
