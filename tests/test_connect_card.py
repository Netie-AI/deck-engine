"""One key pasted on the home page, everything else found: against the stand-in plaza (tests/stand_in_plaza.py)."""
import re
import threading
import time

import pytest

import stand_in_plaza
from deck_engine.studio import autoconnect, connections, model, provider

KEYS = ("ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE", "ASCEND_API_KEY")


@pytest.fixture()
def studio(monkeypatch, tmp_path):
    """(client, plaza server): a clean computer whose Ascend address is the stand-in."""
    from fastapi.testclient import TestClient
    from deck_engine.studio import app as appmod
    for n in (*connections.SET_BY_PAGE, *KEYS, "OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL", "DECK_STUDIO_CURSOR", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    plaza = stand_in_plaza.start()
    at(monkeypatch, f"http://127.0.0.1:{plaza.server_port}/v1")
    monkeypatch.setenv("INTAKE_PROVIDERS", "ascend,custom")
    monkeypatch.setattr(model, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(appmod, "STORE", tmp_path)
    yield TestClient(appmod.create_app()), plaza
    plaza.shutdown()


def at(monkeypatch, base):
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "ascend")
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", base)


def paste(c, text):
    r = c.post("/api/providers/ascend/connect", json={"paste": text})
    assert r.status_code == 200, r.text
    assert not re.search(r"sk-(free|default|max|wrong)", r.text)            # a key never comes back
    return r.json()


def saved(tmp_path):
    f = tmp_path / ".env"
    return dict(ln.split("=", 1) for ln in f.read_text("utf-8").splitlines()) if f.exists() else {}


def test_one_key_without_a_label_is_enough(studio, tmp_path):
    c, _ = studio
    r = paste(c, "  sk-default\n")
    assert r["ok"] and r["model"] == "deepseek-v4.1-flash" and r["routes"]["strong"] == "glm-5.2" and r["vision"] == "qwen3.8-27b"
    assert saved(tmp_path) == {"ASCEND_API_DEF": "sk-default"}              # the price list says which group it is
    p = next(q for q in c.get("/api/providers").json()["providers"] if q["kind"] == "ascend")
    assert [m["id"] for m in p["found"] if m["up"]] == ["deepseek-v4.1-flash", "glm-5.2", "qwen3.8-27b", "qwen4-35b-a3b"] and len(p["found"]) == 5
    assert c.get("/api/work").json()["ai"]["ready"] and c.get("/api/providers/progress").json() == {"on": False}


def test_several_keys_at_once_each_go_to_their_place(studio, tmp_path):
    c, _ = studio
    r = paste(c, "sk-max, sk-free\nsk-default")
    assert r["ok"] and saved(tmp_path) == {"ASCEND_API_MAX": "sk-max", "ASCEND_API_FREE": "sk-free", "ASCEND_API_DEF": "sk-default"}
    assert [k["slot"] for k in r["keys"]] == ["free", "def", "max"]


def test_max_gets_no_daily_work_while_a_cheaper_key_has_a_model(studio):
    c, _ = studio
    r = paste(c, "sk-max sk-free sk-default")
    dear = {m["id"] for m in r["models"] if m["dear"]}
    assert "deepseek-v4.1-pro" in dear and not dear & {r["model"], r["vision"], *r["routes"].values(), *r["fallback"]}
    q = c.post("/api/providers/ascend/pick", json={"model": "deepseek-v4.1-pro"}).json()
    assert q["ok"] and paste(c, "")["model"] == "deepseek-v4.1-pro"           # a hand pick wins, also after the next look
    assert c.post("/api/providers/ascend/pick", json={"model": ""}).json()["ok"] and paste(c, "")["model"] == "deepseek-v4.1-flash"


def test_the_better_name_behind_max_is_not_the_writer(studio, monkeypatch):
    c, _ = studio
    monkeypatch.setitem(stand_in_plaza.GROUPS, "sk-free", ("free", 0, ["qwen4-35b-a3b"]))                      # the list prefers deepseek: only max has one
    monkeypatch.setitem(stand_in_plaza.GROUPS, "sk-max", ("max", 10, ["deepseek-v4.1-pro", "glm-5.2", "qwen3.8-27b"]))
    r = paste(c, "sk-free sk-max")
    assert r["model"] == r["routes"]["fast"] == "qwen4-35b-a3b" and r["fallback"] == []
    assert r["routes"]["strong"] == "glm-5.2" and r["vision"] == "qwen3.8-27b"      # no cheaper model is strong, or can see: here max is worth it


def test_with_only_a_max_key_its_models_do_the_work(studio):
    c, _ = studio
    r = paste(c, "sk-max")
    assert r["ok"] and r["model"] and r["fallback"] and [k["group"] for k in r["keys"]] == ["max"]


def test_a_max_key_in_the_place_without_a_label_is_still_dear(studio, monkeypatch):
    c, _ = studio
    monkeypatch.setenv("ASCEND_API_KEY", "sk-max")                          # typed into the env file by hand
    r = paste(c, "sk-default")
    assert [k["slot"] for k in r["keys"]] == ["def", "key"] and r["model"] == "deepseek-v4.1-flash" and "deepseek-v4.1-pro" not in r["fallback"]


def test_without_a_price_list_no_group_is_guessed(studio, tmp_path, monkeypatch):
    c, _ = studio
    monkeypatch.setattr(autoconnect, "price_list", lambda *a: (set(), {}))
    assert paste(c, "sk-default sk-free")["ok"]
    assert saved(tmp_path) == {"ASCEND_API_KEY": "sk-default", "ASCEND_API_DEF": "sk-free"}
    assert autoconnect.group_of(["a"], {"default": {"a"}}) == ""             # max is not on the list: nothing is decided


def test_a_saved_key_that_works_is_not_written_over(studio, tmp_path, monkeypatch):
    c, _ = studio
    monkeypatch.setitem(stand_in_plaza.GROUPS, "sk-default2", stand_in_plaza.GROUPS["sk-default"])
    monkeypatch.setitem(stand_in_plaza.GROUPS, "sk-max2", stand_in_plaza.GROUPS["sk-max"])
    monkeypatch.setitem(stand_in_plaza.GROUPS, "sk-max3", stand_in_plaza.GROUPS["sk-max"])
    paste(c, "sk-default sk-max")
    r = paste(c, "sk-default2")
    assert r["ok"] and saved(tmp_path)["ASCEND_API_DEF"] == "sk-default" and saved(tmp_path)["ASCEND_API_KEY"] == "sk-default2"
    r = paste(c, "sk-max2")
    assert not r["ok"] and r["why"]["code"] == "full" and saved(tmp_path)["ASCEND_API_MAX"] == "sk-max"
    monkeypatch.delitem(stand_in_plaza.GROUPS, "sk-max")                      # the old one is refused now: the new one takes its place, and it is said
    r = paste(c, "sk-max3")
    assert r["ok"] and [n["code"] for n in r["new"]] == ["new"] and saved(tmp_path)["ASCEND_API_MAX"] == "sk-max3"


@pytest.mark.parametrize("text, code", [("sk-wrong-1", "key"), ("hello there", "text"), ("https://models.example/v1", "text")])
def test_a_key_that_is_none_is_not_saved(studio, tmp_path, text, code):
    c, _ = studio
    r = paste(c, text)
    assert not r["ok"] and r["why"]["code"] == code and saved(tmp_path) == {} and not (tmp_path / "providers.json").exists()


def test_a_wrong_key_leaves_the_working_one(studio, tmp_path):
    c, _ = studio
    paste(c, "sk-default")
    r = c.post("/api/providers/ascend/connect", json={"keys": {"def": "sk-wrong-1"}}).json()
    assert r["why"]["code"] == "key" and saved(tmp_path) == {"ASCEND_API_DEF": "sk-default"}


def test_every_trouble_says_what_to_do_in_both_languages(studio, tmp_path, monkeypatch):
    c, plaza = studio
    at(monkeypatch, "http://127.0.0.1:9/v1")
    r = paste(c, "sk-default")
    assert r["why"]["code"] == "network" and "VPN" in r["why"]["zh"] and saved(tmp_path) == {}
    login = stand_in_plaza.start(trouble="login")
    at(monkeypatch, f"http://127.0.0.1:{login.server_port}/v1")
    assert paste(c, "sk-default")["why"]["code"] == "login"
    login.shutdown()
    at(monkeypatch, f"http://127.0.0.1:{plaza.server_port}/v1")
    monkeypatch.setitem(stand_in_plaza.GROUPS, "sk-none", ("none", 1, []))
    assert paste(c, "sk-none")["why"]["code"] == "empty"
    plaza.RequestHandlerClass.spent = {"sk-default"}
    r = paste(c, "sk-default")
    assert r["why"]["code"] == "busy" and saved(tmp_path) == {"ASCEND_API_DEF": "sk-default"}      # the key is good: it is kept for the next try
    plaza.RequestHandlerClass.spent = set()
    monkeypatch.setattr(stand_in_plaza.Plaza, "_probe", lambda *a: None)
    assert paste(c, "")["why"]["code"] == "silent"
    for zh, en in autoconnect.WHY.values():
        assert re.search("[\u4e00-\u9fff]", zh) and not re.search("[\u4e00-\u9fff]", en.replace("创建", ""))
        assert not re.search(r"\b[45]\d\d\b|Error|\u2014", zh + en)


def ask():
    return provider.complete("reason", [{"role": "user", "content": "Reply with the word ok"}], max_tokens=50)[1]


def test_a_key_at_its_limit_is_followed_by_the_next_and_that_is_said(studio):
    c, plaza = studio
    paste(c, "sk-free sk-default sk-max")
    plaza.RequestHandlerClass.spent = {"sk-free"}
    plaza.RequestHandlerClass.calls = []
    u = ask()
    assert u["model"] == "deepseek-v4.1-flash" and [x["group"] for x in plaza.RequestHandlerClass.calls] == ["default"]
    assert len(u["fallback_from"]) == 1 and "free key" in u["fallback_from"][0] and "429" in u["fallback_from"][0]


def test_keys_that_were_never_looked_at_are_spent_cheapest_first(studio, monkeypatch):
    _, plaza = studio
    for n, k in (("ASCEND_API_MAX", "sk-max"), ("ASCEND_API_DEF", "sk-default"), ("ASCEND_API_FREE", "sk-free")):
        monkeypatch.setenv(n, k)
    ask()
    assert [x["group"] for x in plaza.RequestHandlerClass.calls] == ["free"]
    monkeypatch.setenv("DECK_STUDIO_LLM_MODEL", "glm-5.2")                  # free has no such model: the next key, not the end
    ask()
    assert [x["group"] for x in plaza.RequestHandlerClass.calls] == ["free", "default"]


def test_the_line_in_the_window_that_starts_it(studio, monkeypatch):
    c, _ = studio
    assert model.start_line() == "no model yet: paste your Ascend key on the page"
    assert "OPENVAULT" not in model.start_line() and ".env" not in provider.ASCEND_MISSING
    paste(c, "sk-default")
    assert model.start_line() == "model: Ascend Model Plaza · deepseek-v4.1-flash"


def test_the_quickstart_has_the_words_of_the_page():
    root = autoconnect.Path(__file__).parents[1]
    static = root / "deck_engine/studio/static"
    js, doc = (static / "connect.js").read_text("utf-8") + (static / "shell.js").read_text("utf-8"), (root / "docs/QUICKSTART-zh.md").read_text("utf-8")
    part = doc.split("## 让 AI 帮你写")[1].split("\n## ")[0]
    named = re.findall("「(.+?)」", part)
    assert len(named) >= 6 and [n for n in named if n not in js] == []


def boxes(c, **keys):
    r = c.post("/api/providers/ascend/connect", json={"keys": keys})
    assert r.status_code == 200 and not re.search(r"sk-(free|default|max|wrong)", r.text), r.text
    return r.json()


def test_a_key_in_the_wrong_box_goes_to_the_right_one(studio, tmp_path):
    c, _ = studio
    r = boxes(c, free="sk-max", max="sk-free")
    assert r["ok"] and saved(tmp_path) == {"ASCEND_API_MAX": "sk-max", "ASCEND_API_FREE": "sk-free"}
    assert {(n["box"], n["slot"]) for n in r["new"]} == {("free", "max"), ("max", "free")}


def test_several_keys_in_one_box_are_spread(studio, tmp_path):
    c, _ = studio
    assert boxes(c, free="sk-free sk-default, sk-max")["ok"]
    assert saved(tmp_path) == {"ASCEND_API_FREE": "sk-free", "ASCEND_API_DEF": "sk-default", "ASCEND_API_MAX": "sk-max"}


def test_a_second_key_of_a_group_is_a_spare_and_never_the_free_one(studio, tmp_path, monkeypatch):
    c, _ = studio
    monkeypatch.setitem(stand_in_plaza.GROUPS, "sk-default2", stand_in_plaza.GROUPS["sk-default"])
    assert boxes(c, free="sk-default2", **{"def": "sk-default"})["ok"]
    assert saved(tmp_path) == {"ASCEND_API_DEF": "sk-default", "ASCEND_API_KEY": "sk-default2"}           # media work spends the free one unasked


def test_a_key_typed_into_its_own_box_replaces_and_one_that_moves_leaves_no_copy(studio, tmp_path, monkeypatch):
    c, _ = studio
    monkeypatch.setitem(stand_in_plaza.GROUPS, "sk-default2", stand_in_plaza.GROUPS["sk-default"])
    monkeypatch.setenv("ASCEND_API_KEY", "sk-default")
    boxes(c, **{"def": "sk-default"})
    assert saved(tmp_path) == {"ASCEND_API_DEF": "sk-default"} and not autoconnect.os.environ.get("ASCEND_API_KEY")
    boxes(c, **{"def": "sk-default2"})
    assert saved(tmp_path) == {"ASCEND_API_DEF": "sk-default2"}


def test_each_key_says_whether_it_works(studio):
    c, plaza = studio
    plaza.RequestHandlerClass.spent = {"sk-free"}
    r = boxes(c, free="sk-free", max="sk-max", **{"def": "sk-wrong-1"})
    assert r["ok"] and [(k["slot"], k["models"], (k["why"] or {}).get("code")) for k in r["keys"]] == [("free", 2, "busy"), ("max", 5, None)]
    assert [(n["box"], n["code"]) for n in r["new"] if n["code"]] == [("def", "key")]
    p = next(q for q in r["state"]["providers"] if q["kind"] == "ascend")
    assert p["tried"] == r["keys"] and p["slots"] == {"max": True, "def": False, "free": True, "key": False}


# ---------------------------------------------------------------- in the browser

@pytest.fixture()
def page(studio):
    import uvicorn
    from playwright.sync_api import sync_playwright
    c, plaza = studio
    srv = uvicorn.Server(uvicorn.Config(c.app, host="127.0.0.1", port=0, log_level="error"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    while not srv.started:
        time.sleep(.05)
    with sync_playwright() as p:
        b = None
        for ch in ("chrome", "msedge", None):
            try:
                b = p.chromium.launch(channel=ch, args=["--no-sandbox"]) if ch else p.chromium.launch(args=["--no-sandbox"])
                break
            except Exception:
                continue
        assert b is not None, "no Chrome, Edge or Playwright Chromium"
        pg = b.new_context(viewport={"width": 1366, "height": 768}, locale="zh-CN").new_page()
        pg.errs = []
        pg.on("pageerror", lambda e: pg.errs.append(str(e)))
        pg.goto(f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/")
        yield pg, plaza
        b.close()
    srv.should_exit = True
    th.join(10)


PASTE = "([s, t]) => { const d = new DataTransfer(); d.setData('text', t); document.querySelector('#ck-' + s).dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true, cancelable: true})); }"


def test_a_boss_puts_in_his_keys_on_the_home_page(page):
    pg, plaza = page
    on = lambda: pg.evaluate("document.activeElement.id || document.activeElement.textContent")
    say = lambda s: pg.locator(f"#ck-say-{s}").inner_text()
    pg.wait_for_selector(".ck")
    pg.wait_for_function("document.activeElement.id === 'ck-free'")          # a key typed at once never lands in the talk
    assert pg.locator(".ck-key:visible label b").all_inner_texts() == ["free", "default", "max"] and pg.locator(".ck .badge").inner_text() == "还没连上"
    pg.click(".ck details summary")                                          # how to get one: a press away, so the boxes and the line to write in stay in sight
    assert pg.locator(".ck-steps a").get_attribute("target") == "_blank" and "建三个 key" in pg.locator(".ck-steps").inner_text()
    pg.evaluate(PASTE, ["free", "sk-free"])
    assert on() == "ck-def"
    pg.evaluate(PASTE, ["def", "sk-wrong-1"])
    assert on() == "ck-max"
    pg.evaluate(PASTE, ["max", "sk-default"])                               # the wrong box
    assert on() == "连接" and plaza.RequestHandlerClass.calls == [] and pg.locator(".lv").count() == 0       # nothing starts by itself
    pg.keyboard.press("Enter")
    pg.wait_for_selector(".ck .badge.good", timeout=60000)
    note = pg.locator(".ck .note").inner_text()
    assert "连上了" in note and "max 那一格的 key 是 default 组的，已经帮你放到 default 那一格" in note
    assert "✓ 能用，2 个模型" in say("free") and "× 不对" in say("def") and "401" not in pg.locator(".ck").inner_text()
    assert pg.locator("#ck-def").input_value() == "sk-wrong-1" and pg.locator("#ck-free").input_value() == pg.locator("#ck-max").input_value() == ""
    assert "找到 5 个模型" in pg.locator(".ck").inner_text() and pg.locator(".ck-list li").count() == 5 and "模型已连上" in pg.locator(".sh-model").inner_text()
    pg.select_option(".ck-found select", "glm-5.2")
    pg.wait_for_function("document.querySelector('.ck-found select option').textContent === '自动挑选' && document.querySelector('.ck-found select').value === 'glm-5.2'", timeout=20000)
    pg.wait_for_function("fetch('/api/usage').then((r) => r.json()).then((u) => !!u.prices)", timeout=20000)      # the prices come with the connection
    pg.goto(pg.url.split("#")[0] + "#/connect")
    pg.wait_for_selector(".more2")
    assert not pg.locator(".more2").get_attribute("open") and pg.locator(".ck-found select").input_value() == "glm-5.2"
    assert "✓ 能用，5 个模型" in say("def") and "已存好" in pg.locator("#ck-def").get_attribute("placeholder") and pg.locator(".ck-go .btn").inner_text() == "再找一次"
    pg.once("dialog", lambda d: d.accept())
    pg.locator("#ck-say-free .ck-del").click()
    pg.wait_for_function("document.querySelector('.ck .note.ok') && !document.querySelector('#ck-say-free .ck-del')", timeout=60000)
    assert "✓" in say("def") and pg.locator("#ck-free").get_attribute("placeholder") == "把 key 粘贴在这里"
    assert pg.errs == [] and "sk-" not in pg.evaluate("JSON.stringify(Object.values(localStorage))")


def test_three_keys_pasted_into_one_box_are_spread(page):
    pg, _ = page
    pg.wait_for_selector(".ck")
    pg.evaluate(PASTE, ["free", "sk-free\nsk-default\nsk-max"])
    assert [pg.locator(f"#ck-{s}").input_value() for s in ("free", "def", "max")] == ["sk-free", "sk-default", "sk-max"]
    assert pg.evaluate("getComputedStyle(document.querySelector('#ck-max')).webkitTextSecurity") == "disc"      # not readable over a shoulder
