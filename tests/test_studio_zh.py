"""The studio in Chinese: every label the Deck, Doc, App and workbook pages show has a line in static/zh.js, the table
holds real Chinese, one rule picks the language on every page, and in a browser no English sentence is left, the user's
own words are untouched, and the switch back restores the English."""
import itertools
import json
import re
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import zh_strings as Z   # noqa: E402

CJK = re.compile(r"[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]")
SRC = (Z.STATIC / "zh.js").read_text(encoding="utf-8")


def _json(name, a, b):
    return json.loads(a + re.search(r"^const %s = %s\n(.*?)^%s;" % (name, re.escape(a), re.escape(b)), SRC, re.S | re.M).group(1) + b)


T, P = _json("T", "{", "}"), _json("P", "[", "]")
HOLE = re.compile(r"\{([#*!]?)(\d+)\}")

# Shown as they are: names of products, models, files, keys and fonts; code; units; a mark in a badge.
NAMES = {"https://kb.example:8766", "Huawei-KB", "Deck Studio", "Doc Studio", "App Studio", "AI", "Cursor", "PowerPoint", "PDF", "Word", "Zip", "JSON", "English", "Ctrl+Enter",
         "Enter", "A1", "Aa", "d", "i", "v", "Arial", "Georgia", "Microsoft YaHei", "Noto Sans SC", "B", "I", "U", "X", "Y", "W", "H", "API key",
         "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "OPENVAULT_KEY", "CURSOR_API_KEY", "ASCEND_API_KEY=your-key", "ASCEND_API_KEY=...", "OPENVAULT_KEY=...",
         "DECK_STUDIO_LLM_BASE_URL", "DECK_STUDIO_LLM_MODEL", "APP_STUDIO_CURSOR_MODEL", "~/.deck-studio/.env", "https://api.cursor.com/v1", "https://host/v1",
         "https://netie.tailc6ff2e.ts.net:8766", "slides[{}]", "deck.pptx", "deck.pdf", "contact.png", "spec.json", "~/.deck-studio/kb"}
# Not words on a page: thrown inside a patch and shown to nobody, values, class names, content put on the user's slide, what is sent to a model.
CODE = {"no {}", "no parent for {}", "test failed at {}", "small muted ai-say busy", "small bad ai-say", "small ai-say good", "code-msg small bad",
        "code-msg small muted", "code-msg small good", "allow-scripts allow-same-origin allow-forms allow-downloads allow-modals", "ArrowRight", "ArrowDown", "PageDown", "ArrowLeft",
        "ArrowUp", "PageUp", "Backspace", "New text", "Chart title", "Series 1", "Series {}", "Item", "First", "Second", "First point\nSecond point",
        "Fix this problem the checker found on this slide ({}): {}. Change nothing else.", "application/octet-stream",
        "Inter, 'Segoe UI', Arial, 'Microsoft YaHei', sans-serif", "Georgia, 'Times New Roman', 'Songti SC', serif", "Consolas, 'Courier New', monospace",
        "Arial, 'Microsoft YaHei', sans-serif", "'Microsoft YaHei', 'PingFang SC', 'Noto Sans SC', sans-serif", "Georgia, serif", "out_of_bounds", "understand", "write", "review",
        "写 Excel 和看板"}
# Pieces the page puts together before it shows them: the whole sentence is what needs a line.
COMPOSED = {
    "{}: {} slides rebuilt by deck-engine with no model, in {}": "a.pptx: 9 slides rebuilt by deck-engine with no model, in consult with the accent #112233. Governance: 0 fail(s).",
    "with the accent {}": "a.pptx: 9 slides rebuilt by deck-engine with no model, in consult. Governance: 0 fail(s).",
    ". Governance: {} fail(s).": "a.pptx: 9 slides rebuilt by deck-engine with no model, in consult. Governance: 0 fail(s).",
    "+ pictures": "Chat + pictures", "\u00b7 already had {}": "nothing new \u00b7 already had glm-5 \u00b7 key saved", "Open": "Open Notes",
    "{} {} item(s)": "Copied 3 item(s)", "Chinese": "in Chinese", "\u00b7 {} repair round(s)": "glm \u00b7 1,200 in, 300 out, 0 cached \u00b7 2 repair round(s)"}


def known(text, t=None, rules=None, deep=0):
    """zh.js in Python, enough to say whether a text has a translation: the exact words, a pattern, or a list of known words."""
    t = T if t is None else t
    rules = RULES if rules is None else rules
    s = re.sub(r"\s+", " ", text).strip()
    if s in t: return True
    if s.startswith("\u00b7 "): return known(s[2:], t, rules, deep)
    if any(r.match(text.strip()) for r in rules): return True
    return deep < 3 and any(len(s.split(cut)) > 1 and test(known(x, t, rules, deep + 1) for x in s.split(cut)) for cut, test in ((" \u00b7 ", any), ("; ", all), (", ", all), (" and ", all)))


def _rx(en):
    out, at = "", 0
    for m in HOLE.finditer(en):
        out += re.escape(en[at:m.start()]) + (r"-?\d[\d,.]*" if m.group(1) == "#" else r"[\s\S]+?"); at = m.end()
    return re.compile(out + re.escape(en[at:]) + r"\Z")


RULES = [_rx(en) for en, _zh in P]


def covered(text, t=None, rules=None):
    """A template counts when some filling of its holes (a number, or nothing) has a translation."""
    n = text.count("{}")
    if not re.search(r"[A-Za-z]{2}", text.replace("{}", "")): return True
    for fill in itertools.product(("7", ""), repeat=min(n, 7)):
        s = text
        for x in fill: s = s.replace("{}", x, 1)
        if known(s, t, rules): return True
    return False


def missing(t=None, rules=None):
    return {k: w for k, w in Z.all_shown().items() if k not in NAMES and k not in CODE and not covered(COMPOSED.get(k, k), t, rules)
            and not any(x.split()[1] in ("B", "setProp") and re.fullmatch(r"[a-z_]+", k) for x in w)}      # B(label, icon), setProp(label, field)


def test_every_label_has_chinese():
    got = missing()
    assert not got, "no Chinese in static/zh.js for:\n" + "\n".join(f"  {k!r}  {w[0]}" for k, w in got.items())
    # the check can fail: take one exact label and one pattern away and both are missed
    t = {k: v for k, v in T.items() if k != "Run the panel"}
    rules = [r for r, (en, _z) in zip(RULES, P) if en != "{#0} more page(s) in the PDF"]
    assert set(missing(t, rules)) == {"Run the panel", "{} more page(s) in the PDF"}


def test_the_reader_sees_labels_and_not_code():
    src = 'h("b", { title: "Tip here" }, on ? "shown" : `${n} rows`, x === "compared" ? null : "New one"); el.addEventListener("click", f); toast("Oops"); $(".cls a")'
    assert [t for t, _l, _w in Z.shown(src)] == ["Tip here", "shown", "{} rows", "New one", "Oops"]
    assert len(Z.all_shown()) > 700


def test_table_holds_chinese():
    keep = {"Cursor agent"}
    for en, zh in list(T.items()) + [tuple(x) for x in P]:
        assert en.strip() == en and en and zh.strip(), en
        assert CJK.search(zh) or en in keep, (en, zh)
        assert "\u2014" not in zh and (zh != en or CJK.search(en)), en
        assert not {m.groups() for m in HOLE.finditer(zh)} - {m.groups() for m in HOLE.finditer(en)}, f"a value the English does not have: {en}"
    raw = re.findall(r'^  ("(?:[^"\\]|\\.)*"): ', SRC, re.M)
    assert len(raw) == len(set(raw)), [x for x in raw if raw.count(x) > 1][:5]
    assert len({en for en, _ in P}) == len(P)


def test_server_labels_have_chinese():
    """The fixed words the server sends: stages, formats, looks, questions asked by rules, the rules panel."""
    from app_studio import formats as AF, panel as AP, router as AR, work as AW
    from deck_engine.studio import app as deck, formats as F, panel as DP
    from deck_engine.style import list_packs
    from doc_studio import formats as DF, panel as OP, router as DR, work as DW
    words = [t for mod in (deck, DR, AR) for rows in mod.STAGES.values() for _k, t in rows]
    words += [x for f in F.public() for x in (f["label"], f["about"], f["density"], f"{f['slides']} slides")]
    words += [x for m in (DF, AF) for f in m.public() for x in (f["label"]["en"], f["about"]["en"], f"{f['label']['en']} \u00b7 {f['label']['zh']}")]
    words += [p["label"] for kind in ("deck", "doc") for p in list_packs(kind)]
    words += [q[0][0] for m in (DW, AW) for rows in m.QUESTIONS.values() for q in rows]
    words += [o for m in (DW, AW) for rows in m.QUESTIONS.values() for q in rows for o in q[1][0]]
    words += [s for m in (DP, OP, AP) for rows in m.QUESTIONS.values() for row in rows for s in row]
    lost = sorted({w for w in words if re.search(r"[A-Za-z]{2}", w) and not known(w)})
    assert not lost, lost


def test_one_rule_for_the_language():
    for f in [Z.STATIC / "work.html", Z.STATIC / "cases.html", Z.ROOT / "media_engine" / "static" / "index.html", Z.ROOT / "vid_engine" / "static" / "index.html", *Z.PAGES]:
        s = f.read_text(encoding="utf-8")
        if f.suffix == ".html":                 # the shell holds the rule: a script that asks it while it loads comes after it
            first = s.index('<script src="/static/shell.js"')
            early = [m for m in re.findall(r'<script src="([^"]+)"', s[:first])]
            for src in early:
                js = next(x for x in Z.ROOT.rglob("static/" + src.rsplit("/", 1)[1]) if "node_modules" not in x.parts).read_text(encoding="utf-8")
                assert not re.search(r"^(?:const|let|var)[^\n]*(?:dsShell|dsLang)", js, re.M), (f.name, src)
    for f in list(Z.STATIC.glob("*.js")) + list(Z.STATIC.glob("*.html")) + Z.PAGES:
        s = f.read_text(encoding="utf-8")
        assert f.name == "shell.js" or not re.search(r"navigator\.language|getItem\(\"ds-lang\"\)|get\(\"ds-lang\"\)", s), f"{f.name} has a language rule of its own"


# ---------------------------------------------------------------- in a browser

OK_WORDS = NAMES | {"Claude", "CSV", "Excel", "SQLite", "KB", "NAS", "Tailscale", "CC0", "Wikimedia", "Commons", "Studio", "Deck", "Doc", "App", "DTRb", "key", "zip", "logo", "EN", "CRM", "HR"}
LEFT = """() => {
  const out = [], w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  const own = (el) => el.closest("script,style,code,pre,kbd,textarea,iframe,[data-raw]");
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    if (n.nodeType === 3) { if (n.data.trim() && !own(n.parentElement)) out.push(n.data.trim()); continue; }
    if (!n.closest("[data-raw]")) for (const k of ["title", "placeholder", "aria-label"]) if (n.getAttribute(k)) out.push(n.getAttribute(k).trim());
  }
  return [...new Set(out)];
}"""


def english(texts):
    """Texts with two English words in a row that are no names."""
    bad = []
    for t in texts:
        rest = re.sub(r"\S*[_/:\\.@$<>]\S+", " ", t)                     # paths, keys, addresses, code
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z'+-]*", rest) if w not in OK_WORDS and not w.isupper()]
        if len(words) >= 2 and not (CJK.search(t) and len(words) < 5) or (len(words) == 1 and t.lower() == words[0].lower() and T.get(t)): bad.append(t)
    return bad


def _port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    import uvicorn
    from deck_engine.studio import app as studio, model
    mp = pytest.MonkeyPatch()
    mp.setenv("DECK_STUDIO_PREWARM", "0")
    mp.setattr(studio, "STORE", tmp_path_factory.mktemp("zh"))
    mp.setattr(model, "available", lambda: False)
    port = _port()
    server = uvicorn.Server(uvicorn.Config(studio.create_app(), host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True); th.start()
    while not server.started: time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", studio
    server.should_exit = True; th.join(10); mp.undo()


@pytest.fixture(scope="module")
def chrome():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = None
        for ch in ("chrome", "msedge", None):
            try: b = p.chromium.launch(channel=ch) if ch else p.chromium.launch(); break
            except Exception: continue
        assert b is not None, "no Chrome, Edge or Playwright Chromium"
        yield b
        b.close()


def _open(chrome, url, lang="zh", width=1280, **kw):
    pg = chrome.new_context(viewport={"width": width, "height": 900}, **kw).new_page()
    pg.route(re.compile(r"fonts\.(googleapis|gstatic)\.com"), lambda r: r.abort())
    pg.errs = []
    pg.on("pageerror", lambda e: pg.errs.append(str(e)))
    if lang: pg.add_init_script(f"try {{ if (!localStorage.getItem('ds-lang')) localStorage.setItem('ds-lang', '{lang}') }} catch (e) {{}}")   # a sandboxed frame has none
    pg.goto(url, wait_until="domcontentloaded")
    return pg


HOMES = {"/deck/": ".composer textarea", "/doc/": ".composer textarea", "/app/": ".composer textarea", "/doc/workbook/": "#look"}


@pytest.mark.parametrize("path", HOMES)
def test_home_pages_have_no_english_left(site, chrome, path):
    pg = _open(chrome, site[0] + path)
    pg.wait_for_selector(HOMES[path])
    pg.wait_for_function("document.documentElement.lang === 'zh-CN' && !!window.dsZh")
    pg.wait_for_timeout(500)
    texts = pg.evaluate(LEFT)
    assert len(texts) > 10 and not english(texts), english(texts)
    # the check can fail: a sentence with no line in the table is found
    pg.evaluate("document.body.append(Object.assign(document.createElement('p'), { textContent: 'A brand new sentence nobody translated' }))")
    assert english(pg.evaluate(LEFT)) == ["A brand new sentence nobody translated"]
    pg.set_viewport_size({"width": 430, "height": 900}); pg.wait_for_timeout(200)
    wide = pg.evaluate("document.documentElement.scrollWidth")
    assert wide <= 430, f"{path} is {wide}px wide on a 430px screen"
    assert not pg.errs, pg.errs
    pg.context.close()


def test_deck_load_does_not_wait_on_google_fonts(site, chrome):
    """/deck/ must fire load with no Google Fonts request: the chat goto waits for load."""
    pg = chrome.new_context(viewport={"width": 1280, "height": 900}).new_page()
    google = []
    held = []
    pg.on("request", lambda r: google.append(r.url) if re.search(r"fonts\.(googleapis|gstatic)\.com", r.url) else None)
    pg.route(re.compile(r"fonts\.(googleapis|gstatic)\.com"), lambda r: r.abort())
    pg.route("**/api/format-preview/**", lambda r: held.append(r))
    # Give boot time to paint format cards before load, so a preview that starts early would hold load.
    def slow_css(route):
        time.sleep(2)
        route.continue_()
    pg.route("**/static/studio.css*", slow_css)
    pg.goto(site[0] + "/deck/", wait_until="load", timeout=15000)
    assert pg.evaluate("document.readyState") == "complete"
    assert google == [], google
    for r in held:
        r.continue_()
    pg.context.close()


def test_the_users_words_stay_and_the_switch_goes_back(site, chrome):
    base, studio = site
    from fastapi.testclient import TestClient
    c = TestClient(studio.create_app())
    pid = c.post("/api/projects").json()["id"]
    f = studio.STORE / "projects" / pid / "project.json"
    p = json.loads(f.read_text(encoding="utf-8"))
    p.update(title="Remove", request={"prompt": "Run the panel"})
    f.write_text(json.dumps(p), encoding="utf-8")
    assert T["Remove"] and T["Run the panel"]
    pg = _open(chrome, f"{base}/deck/")
    pg.wait_for_selector("#recent .t")
    pg.wait_for_function("document.querySelector('a.new').textContent.trim() === '\u65b0\u5efa\u80f6\u7247'")
    assert pg.inner_text("#recent .t") == "Remove" and pg.inner_text(".rc b") == "Remove"
    # words typed in a field and in an editable box are left alone; the same words as a label are not
    got = pg.evaluate("""async () => {
      const box = document.createElement("div");
      box.innerHTML = '<textarea>Remove</textarea><input value="Remove"><p contenteditable="true">Remove</p><code>Remove</code><b data-raw>Remove</b><i>Remove</i>';
      document.body.append(box); await new Promise((r) => setTimeout(r, 50));
      const out = [...box.children].map((e) => e.value ?? e.textContent); box.remove(); return out; }""")
    assert got == ["Remove"] * 5 + [T["Remove"]]
    pg.goto(f"{base}/deck/#/p/{pid}/chat")
    pg.wait_for_selector(".bubble")
    assert pg.inner_text("#ptitle") == "Remove" and pg.inner_text(".bubble") == "Run the panel"
    assert pg.inner_text("#tabs button >> nth=0") == T["Conversation"]
    pg.click(".sh-lang"); pg.click(".sh-pop button:text-is('English')")
    pg.wait_for_function("document.querySelector('#tabs button')?.textContent === 'Conversation'")
    assert pg.evaluate("document.documentElement.lang") == "en" and "New deck" in pg.inner_text("a.new")
    assert not [t for t in pg.evaluate(LEFT) if CJK.search(t) and t not in ("\u4e2d\u6587",) and "\u4ea4\u4ed8" not in t]
    pg.click(".sh-lang"); pg.click(".sh-pop button:text-is('\u4e2d\u6587')")
    pg.wait_for_function(f"document.querySelector('#tabs button')?.textContent === '{T['Conversation']}'")
    assert not pg.errs, pg.errs
    pg.context.close()


@pytest.mark.parametrize("browser_lang,want", [("en-US", "en"), ("zh-CN", "zh"), ("ms-MY", "zh")])
def test_every_page_starts_in_the_same_language(site, chrome, browser_lang, want):
    ctx = chrome.new_context(locale=browser_lang)
    for path, sel, zh in (("/", "nav.engines a", "\u65b0\u5bf9\u8bdd"), ("/deck/", "a.new", "\u65b0\u5efa\u80f6\u7247"), ("/doc/workbook/", "#fresh", "\u65b0\u5efa\u8868\u683c")):
        pg = ctx.new_page()
        pg.route(re.compile(r"fonts\.(googleapis|gstatic)\.com"), lambda r: r.abort())
        pg.goto(site[0] + path, wait_until="domcontentloaded")
        pg.wait_for_function(f"(document.querySelector('{sel}') || {{textContent: ''}}).textContent.trim() !== ''")
        pg.wait_for_timeout(600)
        assert (pg.inner_text(sel).strip() == zh) == (want == "zh"), (path, browser_lang, pg.inner_text(sel))
        pg.close()
    ctx.close()
