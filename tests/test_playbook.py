"""The playbook (deck_engine/studio/work/playbook/cases.json): every control it names is on a page in that language, every file it
points to is there, every finished file passes governance and says only what its papers say, and the marks of the guide are named."""
import csv
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import pytest

from deck_engine import engine, schema
from deck_engine.studio.work import playbook as PB

ROOT = Path(__file__).resolve().parent.parent
CASES = PB.cases()["cases"]
DEMOS = ROOT / "deck_engine/studio/work/demos"


@pytest.fixture(scope="module")
def pages():
    """All words the pages can show, from the files that draw them."""
    from app_studio import ready
    text = "\n".join(f.read_text("utf-8") for d in ("deck_engine/studio/static", "media_engine/static", "vid_engine/static", "app_studio/static", "app_studio/runtime/static", "doc_studio/workbook/static", "doc_studio/static")
                     for f in sorted((ROOT / d).glob("*")) if f.suffix in (".js", ".html"))
    text += (ROOT / "deck_engine/studio/work/lanes.py").read_text("utf-8")          # the buttons a result brings with it
    for lang in ("en", "zh"):
        for i in ready.APPS:
            text += json.dumps(ready.build(i, lang, True)[0], ensure_ascii=False)
    return text + "\n".join(f'"{p.stem}"' for p in (ROOT / "deck_engine/packs").glob("*.json"))


@pytest.mark.parametrize("c", CASES, ids=lambda c: c["id"])
def test_every_control_the_case_names_is_on_a_page(c, pages):
    gone = [f"{lang}: {n}" for lang in ("zh", "en") for s in c[lang]["steps"] for n in PB.NAME.findall(s) if not re.search(r"""["'`>]\+?\s?""" + re.escape(n) + r"""["'`<(（ ]""", pages)]
    assert not gone, gone


def test_a_wrong_name_would_be_found(pages):
    assert not re.search(r"""["'`>]""" + "开始做做" + r"""["'`<]""", pages)
    with pytest.raises(AssertionError):
        test_every_control_the_case_names_is_on_a_page({"zh": {"steps": ["按 [[做一做看]]"]}, "en": {"steps": []}}, pages)


def test_both_languages_say_the_same_steps_and_point_to_files_that_exist():
    assert len({c["id"] for c in CASES}) == len(CASES) >= 25
    from app_studio import ready
    for c in CASES:
        assert len(c["zh"]["steps"]) == len(c["en"]["steps"]) and len(c["zh"]["then"]) == len(c["en"]["then"]), c["id"]
        do = c["do"]
        assert not do.get("demo") or (DEMOS / do["demo"] / "demo.json").is_file(), c["id"]
        assert not do.get("spec") or PB.spec_of(c), c["id"]
        assert not do.get("ready") or do["ready"] in ready.APPS, c["id"]
        pic = c.get("pic") or f"{c['id']}.jpg"
        for lang in ("zh", "en"):
            p = pic.replace("LANG", lang)
            f = ROOT / "app_studio/static/ready" / Path(p).name if p.startswith("/app/") else PB.HERE / "pics" / p.replace("/", "-")
            assert f.is_file() or do.get("command"), (c["id"], p)
    assert not re.search(r"[\u2013\u2014]", (PB.HERE / "cases.json").read_text("utf-8"))


GOLDEN = sorted(DEMOS.glob("*/golden.json"))


@pytest.mark.parametrize("f", GOLDEN, ids=lambda f: f.parent.name)
def test_a_finished_file_passes_governance(f):
    s = json.loads(f.read_text("utf-8"))
    assert schema.validate(s) == []
    r = engine.render(s, formats=("png",), base_dir=f.parent)["report"]
    assert r["fails"] == 0 and r["score"] >= 90, (r["score"], [i for x in r["slides"] for i in x["issues"]])


def test_the_figures_of_the_finished_staffing_deck_are_the_rows():
    """Worked out again from the timesheet: a finished example must not teach wrong figures."""
    d = DEMOS / "a-analysis"
    rows = list(csv.DictReader((d / "files/工时明细 2026.csv").open(encoding="utf-8-sig")))
    s = json.loads((d / "golden.json").read_text("utf-8"))["slides"]
    get = lambda col, **k: round(sum(float(r[col]) for r in rows if all(r[a] == b for a, b in k.items())), 1)      # noqa: E731
    months = sorted({r["月份"] for r in rows})
    chart = s[2]["blocks"][0]
    assert {x["name"]: x["values"] for x in chart["series"]} == {n: [get("加班工时", 部门=n, 月份=m) for m in months] for n in {r["部门"] for r in rows}}
    for r in s[2]["blocks"][1]["rows"]:
        head = len({x["员工编号"] for x in rows if x["部门"] == r["d"] and x["月份"] == "2026-11"})
        assert (r["h"], r["a"], r["b"], r["c"]) == (head, *(get("加班工时", 部门=r["d"], 月份=m) for m in ("2026-08", "2026-09", "2026-11"))) and r["p"] == round(r["c"] / head, 1), r
    for r in s[3]["blocks"][1]["rows"]:
        assert (r["a"], r["o"]) == (get("实际工时", 部门="交付一部", 月份="2026-11", 项目=r["p"]), get("加班工时", 部门="交付一部", 月份="2026-11", 项目=r["p"])) and r["r"] == round(r["o"] / r["a"] * 100, 1), r
    for r in s[4]["blocks"][1]["rows"]:
        a, e = get("实际工时", 部门=r["d"], 月份="2026-11"), get("实际工时", 部门=r["d"], 月份="2026-11", 用工类型="外包")
        assert (r["a"], r["e"], r["p"]) == (a, e, round(e / a * 100, 1)), r
    assert round(get("成本（元）", 月份="2026-11") / 1e4, 1) == 168.4 and round(get("成本（元）", 月份="2026-01") / 1e4, 1) == 143.1


def test_the_figures_of_the_finished_review_deck_are_the_boq():
    import openpyxl
    d = DEMOS / "c-review"
    ws = openpyxl.load_workbook(d / "files/BOQ_v1.2.xlsx", data_only=True).active
    boq = {r[3]: (r[4], r[7]) for r in ws.iter_rows(values_only=True) if isinstance(r[0], int)}
    t = json.loads((d / "golden.json").read_text("utf-8"))["slides"][3]["blocks"][1]
    total = sum(v for _, v in boq.values())
    assert {r["m"]: (r["q"], r["a"]) for r in t["rows"]} == boq and t["total"]["a"] == total == 2507530
    assert all(r["p"] == round(r["a"] / total * 100, 1) for r in t["rows"])


def test_the_figures_of_the_finished_rollout_deck_are_the_plan():
    import docx
    d = DEMOS / "g-rollout"
    plan = [[c.text for c in r.cells] for r in docx.Document(d / "files/Quillboard_rollout_plan.docx").tables[0].rows][1:]
    s = json.loads((d / "golden.json").read_text("utf-8"))["slides"]
    users, live = [int(r[1]) for r in plan], 0
    assert s[2]["blocks"][0]["categories"] == [r[0] for r in plan] and s[2]["blocks"][0]["series"][0]["values"] == users
    for r, x in zip(plan, s[2]["blocks"][1]["rows"], strict=True):
        live += int(r[1])
        assert (x["o"], str(x["u"]), x["w"], x["g"], x["r"]) == (*r[:4], live)
    assert [i["value"] for i in s[1]["blocks"][0]["items"]] == [str(len(plan)), str(sum(users)), "240", str(sum(users) - 240)] and s[4]["blocks"][0]["items"][1]["value"] == str((sum(users) - 240) * 14)


def test_the_pack_holds_words_papers_and_finished_pages():
    z = zipfile.ZipFile(io.BytesIO(PB.pack()))
    names = z.namelist()
    assert {"README.md", "全部提示词.md", "All prompts.md"} <= set(names) and sum(n.endswith("finished.json") for n in names) >= 6 and sum("/资料/" in n for n in names) >= 20
    assert all(c["en"]["title"] in z.read("All prompts.md").decode() for c in CASES) and "[[" not in z.read("全部提示词.md").decode()


@pytest.fixture
def web(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    from deck_engine.studio import model
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    return TestClient(studio.create_app(), base_url="http://127.0.0.1:8795")


def done(c, r):
    j = r.json()["job"]
    for _ in range(1500):                                         # a check, not a clock: five minutes on a busy computer
        x = c.get(f"/api/work/jobs/{j}").json()
        if x["state"] != "running":
            assert x["state"] == "done", x
            return x["result"]
        time.sleep(.2)
    raise AssertionError("still running")


def test_a_finished_file_opens_changes_and_downloads_without_a_model(web):
    r = web.post("/api/work/playbook/a-analysis/finished")
    a = r.json()
    run = done(web, r)["run"]
    base = f"/api/work/projects/{a['pid']}"
    parts = web.get(f"{base}/runs/{run}/parts").json()
    assert parts["pages"][1]["parts"][0]["form"] == "stacked"
    spec = lambda i: json.loads(next(Path(p) for p in [*_store(web).rglob(f"runs/{i}/spec.json")]).read_text("utf-8"))              # noqa: E731
    before = spec(run)
    two = done(web, web.post(f"{base}/runs/{run}/swap", json={"page": 3, "block": 0, "form": "line", "chat": a["cid"]}))["run"]
    after = spec(two)
    assert after["slides"][2]["blocks"][0]["chart"] == "line"
    same = [i for i in range(len(before["slides"])) if i != 2]
    assert [after["slides"][i] for i in same] == [before["slides"][i] for i in same], "a swap on one page changed another"
    assert web.get(f"/api/same/projects/{a['pid']}/runs/{two}/file").content[:2] == b"PK"
    doc = web.post("/api/work/playbook/w-notice/finished")
    d = done(web, doc)
    assert web.get(f"/api/same/projects/{doc.json()['pid']}/runs/{d['run']}/file").content[:2] == b"PK"
    assert web.post("/api/work/playbook/i-book/finished").status_code == 404 and web.post("/api/work/playbook/nope/finished").status_code == 404
    assert web.get("/api/work/playbook/..%2Fcases.json").status_code == 404 and web.get("/api/work/playbook/a-analysis.jpg").status_code == 200


def _store(web):
    from deck_engine.studio import app as studio
    return studio.STORE


def test_the_marking_page_gives_picture_slide_and_word_and_wants_names(web):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (800, 500), "#DDE3E8").save(b, "PNG")
    import base64
    img = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
    ok = {"image": img, "marks": [{"shape": "circle", "at": [.4, .4, .1, .1], "label": "PDU-A breaker 12"}], "title": "Row B", "lang": "en"}
    assert Image.open(io.BytesIO(web.post("/api/annotate/png", json=ok).content)).width > 600
    assert all(web.post(f"/api/annotate/{f}", json=ok).content[:2] == b"PK" for f in ("pptx", "docx"))
    bad = web.post("/api/annotate/png", json={**ok, "marks": [{**ok["marks"][0], "label": "here"}]})
    assert bad.status_code == 422 and "says nothing" in bad.text
    assert web.post("/api/annotate/png", json={**ok, "image": "data:image/png;base64,AAAA"}).status_code == 422
    assert web.post("/api/annotate/png", json={**ok, "image": "file:///etc/passwd"}).status_code == 422
    assert "Mark a photo" in web.get("/annotate/").text


# ---- the annotator of the guides
PAGE = """<body style="margin:0;font:16px sans-serif"><div class="app"><button id="a" style="position:absolute;left:300px;top:200px">Make it</button>
<textarea id="b" aria-label="" style="position:absolute;left:300px;top:300px;width:200px"></textarea><button id="c" style="position:absolute;left:600px;top:200px">Download</button>
<button id="d" style="position:absolute;left:800px;top:400px">Next</button><div style="position:absolute;left:780px;top:380px;width:200px;height:90px;background:#fff"></div></div></body>"""


@pytest.mark.parametrize("marks, says", [
    ([dict(on="#a", text="press")], None), ([dict(on="#b", text="type here", area="Message box")], None),
    ([dict(on="#gone", text="press")], "#gone"), ([dict(on="#a", text="")], "does not say what to do"), ([dict(on="#a", text="press", name="Make them")], "is not on the page"),
    ([dict(on="#b", text="type")], "no short name"), ([dict(on="#a", text="one"), dict(on="#c", text="two", area="Make it")], "is also mark"),
    ([dict(on="#d", text="press", how="circle")], "is covered")])
def test_the_annotator_stops_on_a_mark_that_is_not_exact(marks, says, needs_browser):
    sys.path.insert(0, str(ROOT / "docs/guide"))
    import annotate
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1200, "height": 700})
        pg.set_content(PAGE)
        r = pg.evaluate(annotate.MARK_JS, {"marks": [annotate.m(i, x["on"], x["text"], x.get("how", "box"), name=x.get("name", ""), area=x.get("area", "")) for i, x in enumerate(marks, 1)], "clip": {"x": 0, "y": 0, "width": 1200, "height": 700}, "soft": 1, "zh": False})
        words = pg.evaluate("[...document.querySelectorAll('#gmarks text')].map(t => t.textContent)")
        b.close()
    if says:
        assert any(says in x for x in r["missing"]), r
    else:
        assert not r["missing"] and any(w in ('"Make it" button', '"Message box" area') for w in words), (r, words)


def test_the_commands_of_the_log_case_run_as_they_are_written(tmp_path):
    import os
    import shutil
    import subprocess
    c = next(c for c in CASES if c["id"] == "x-log")
    for f in PB.papers(c):
        shutil.copy(f, tmp_path)
    for lang in ("zh", "en"):
        cmds = [re.search(r"python (-m app_studio logbook [^；;]+)", s)[1].split() for s in c[lang]["steps"]]
        assert [x[3] for x in cmds] == ["learn", "fill", "check"]
        for x in cmds:
            r = subprocess.run([sys.executable, *x], cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True)
            assert r.returncode == 0, (x, r.stdout[-600:], r.stderr[-600:])
    import openpyxl
    wb = openpyxl.load_workbook(tmp_path / "新日报.xlsx")
    assert "12月日报" in wb.sheetnames and wb["12月日报"]["C3"].value == "示例周会" and "12月日报" not in openpyxl.load_workbook(tmp_path / "我的日报.xlsx").sheetnames


def test_a_ready_made_app_can_be_started_from_the_chat_without_papers_or_a_model(web, needs_browser):
    """In the real page: the button was grey, because everything else needs papers."""
    import socket
    import threading

    import uvicorn
    from playwright.sync_api import sync_playwright
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(web.app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(.05)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome")
            pg = b.new_page()
            pg.route("**/fonts.g*", lambda r: r.abort())
            pg.goto(f"http://127.0.0.1:{port}/#/")
            state = {}
            for text in ("做一个ERP，管订单和库存", "这个月人力分析，给领导看"):
                pg.goto(f"http://127.0.0.1:{port}/#/")
                pg.wait_for_selector(".composer2 textarea", timeout=60000)
                pg.fill(".composer2 textarea", text)
                pg.click(".send")
                pg.wait_for_selector(".plan .go .accent", timeout=60000)
                state[text] = pg.is_enabled(".plan .go .accent")
                pg.goto("about:blank")
            b.close()
        assert list(state.values()) == [True, False], state          # a report without papers still waits for them
    finally:
        srv.should_exit = True
