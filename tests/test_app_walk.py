"""The app walk opens a screen and waits for the screen the click asked for (#47). Needs Chrome."""
from playwright.sync_api import sync_playwright

from app_studio.stack import _open

# A stand-in for the runtime: the first screen is drawn with an empty hash; a click on its tab sets the
# hash, and hashchange redraws the screen later (here 400 ms), first loading, then loaded (300 ms more).
PAGE = """<!doctype html><html><body>
<nav class="tabs"><a role="tab" id="tab-home" href="#/s/home" aria-selected="true">Home</a></nav>
<main id="main"><section class="w" data-state="ok" id="first"></section></main>
<script>
window.draws = 0;
window.addEventListener('hashchange', function () {
  setTimeout(function () {
    window.draws += 1;
    var m = document.getElementById('main');
    m.innerHTML = '<section class="w" data-state="loading" id="redrawn"></section>';
    setTimeout(function () { document.getElementById('redrawn').setAttribute('data-state', 'ok'); }, 300);
  }, 400);
});
</script></body></html>"""


def _page(p):
    browser = None
    for ch in ("chrome", "msedge", None):
        try:
            browser = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
            break
        except Exception:
            continue
    assert browser is not None, "no Chrome, Edge or Playwright Chromium found"
    page = browser.new_page()
    page.route("http://walk.test/**", lambda r: r.fulfill(status=200, content_type="text/html", body=PAGE))
    page.goto("http://walk.test/")
    return browser, page


def test_open_waits_for_the_redraw_its_click_causes():
    with sync_playwright() as p:
        browser, page = _page(p)
        try:
            assert _open(page, "home", 5000)
            assert page.evaluate("() => window.draws") == 1
            assert page.locator('#redrawn[data-state="ok"]').count() == 1
            # same tab again: the hash does not change, nothing is redrawn, and _open does not wait for it
            assert _open(page, "home", 5000)
            page.wait_for_timeout(600)
            assert page.evaluate("() => window.draws") == 1
        finally:
            browser.close()
