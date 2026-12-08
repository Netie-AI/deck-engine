"""App runtime charts drawn in Chrome from the real charts.js. Needs Chrome. Fictional rows."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[1] / "app_studio" / "runtime" / "static"
PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>%s</style></head>
<body><div id="host" style="width:520px"></div><script>%s</script></body></html>"""


def _texts(rows, opts):
    """[[text, class, left, right]] of every label of an hbar drawn 520px wide."""
    body = PAGE % ((STATIC / "app.css").read_text(encoding="utf-8"), (STATIC / "charts.js").read_text(encoding="utf-8"))
    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                browser = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                break
            except Exception:
                continue
        assert browser is not None, "no Chrome, Edge or Playwright Chromium found"
        try:
            page = browser.new_page()
            page.route("http://charts.test/**", lambda r: r.fulfill(status=200, content_type="text/html", body=body))
            page.goto("http://charts.test/")
            return page.evaluate(
                """([rows, opts]) => {
                    var host = document.getElementById('host');
                    window.Charts.draw(host, 'hbar', rows, opts);
                    return [...host.querySelectorAll('svg text')].map(function (t) {
                        var b = t.getBBox();
                        return [t.textContent, t.getAttribute('class'), b.x, b.x + b.width];
                    });
                }""",
                [rows, opts],
            )
        finally:
            browser.close()


ROWS = [{"region": "North", "yoy": 18.2}, {"region": "South", "yoy": 6.1}, {"region": "Southwest", "yoy": -2.4}]
OPTS = {"x": "region", "y": ["yoy"], "fmt": "pct100", "decimals": 1}


def test_a_bar_below_zero_keeps_its_value_clear_of_the_category_name():
    texts = _texts(ROWS, OPTS)
    names = {t[0]: t for t in texts if t[1] == "cx"}
    values = [t for t in texts if t[1] == "cv"]
    neg = [t for t in values if t[0].startswith("-")]
    assert len(values) == 3 and len(neg) == 1, json.dumps(texts)
    # the value printed left of the bar starts after the longest category name ends
    assert neg[0][2] >= max(t[3] for t in names.values()) + 4, json.dumps(texts)


def test_the_category_names_stay_where_they_were():
    """Room for the value below zero is added right of the names: the names themselves do not move."""
    above = _texts([dict(r, yoy=abs(r["yoy"])) for r in ROWS], OPTS)
    below = _texts(ROWS, OPTS)
    right = lambda texts: max(t[3] for t in texts if t[1] == "cx")  # noqa: E731
    assert abs(right(above) - right(below)) < 1.0
    assert [t[0] for t in below if t[1] == "cv"] == ["18.2%", "6.1%", "-2.4%"]
