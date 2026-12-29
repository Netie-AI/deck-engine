import json
import os
import sys
from pathlib import Path

import pytest

# Tests never pick up a real key from the studio's key file, the checkout's .env or the saved
# Windows environment (a key already in the shell's environment is the caller's choice).
os.environ["DECK_STUDIO_ENV"] = "off"

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
EXAMPLES = ROOT / "examples"


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.fixture
def policy():
    """Restore the image and data policies after tests that build the API app (it locks both down)."""
    from deck_engine import sources
    from deck_engine.util import IMAGE_POLICY
    saved, saved_data = dict(IMAGE_POLICY), dict(sources.POLICY)
    yield IMAGE_POLICY
    IMAGE_POLICY.clear()
    IMAGE_POLICY.update(saved)
    sources.POLICY.clear()
    sources.POLICY.update(saved_data)


def make_logo_png(color=(0, 82, 204, 255)) -> bytes:
    """A fictional logo for tests (no company mark in the repo, law 2)."""
    import io
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (400, 120), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, 110, 110), 20, fill=color)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def make_template(accent="0A7D4F", accent2="F2A900", font="Segoe UI", font_ea="DengXian") -> bytes:
    """A .pptx whose theme carries a brand and whose slide master carries a logo in the top-right corner."""
    import copy
    import io
    from lxml import etree
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.util import Emu
    prs = Presentation()
    th = prs.slide_masters[0].part.part_related_by(RT.THEME)
    root = etree.fromstring(th.blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    for k, v in (("accent1", accent), ("accent2", accent2)):
        el = root.find(f".//a:clrScheme/a:{k}", ns)
        for c in list(el):
            el.remove(c)
        etree.SubElement(el, "{%s}srgbClr" % ns["a"]).set("val", v)
    root.find(".//a:minorFont/a:latin", ns).set("typeface", font)
    root.find(".//a:minorFont/a:ea", ns).set("typeface", font_ea)
    th._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    pic = s.shapes.add_picture(io.BytesIO(make_logo_png()), Emu(7600000), Emu(150000), Emu(1300000))
    master = prs.slide_masters[0]
    rid = master.part.relate_to(s.part.related_part(pic._element.blipFill.blip.rEmbed), RT.IMAGE)
    el = copy.deepcopy(pic._element)
    el.blipFill.blip.rEmbed = rid
    master.shapes._spTree.append(el)
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


def _as_found():
    """Starting a server locks the engine down (no files, no remote pictures) for the whole process: what comes after begins as it was."""
    from deck_engine import sources
    from deck_engine.util import IMAGE_POLICY
    saved = dict(sources.POLICY), dict(IMAGE_POLICY)
    yield
    for d, was in zip((sources.POLICY, IMAGE_POLICY), saved):
        d.clear()
        d.update(was)


open_policies = pytest.fixture(autouse=True, name="open_policies")(_as_found)
open_policies_of_a_file = pytest.fixture(autouse=True, scope="module", name="open_policies_of_a_file")(_as_found)       # a server that one test file starts once for all its tests


@pytest.fixture(autouse=True)
def _no_real_private_style(monkeypatch, tmp_path):
    """Tests never read a house-style profile from this computer. A test that needs one writes a synthetic file."""
    monkeypatch.setenv("DECK_ENGINE_PRIVATE_STYLE", str(tmp_path / "no-private-style-profile"))
    try:
        from deck_engine.studio import private_style as PS
        PS.clear_cache()
    except Exception:
        pass


_BROWSER = {}


def browser_found() -> bool:
    """True when Playwright can start Chrome, Edge or its own Chromium here (checked once per run)."""
    if "ok" not in _BROWSER:
        ok = False
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                for ch in ("chrome", "msedge", None):
                    try:
                        b = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                        b.close()
                        ok = True
                        break
                    except Exception:
                        continue
        except Exception:
            ok = False
        _BROWSER["ok"] = ok
    return _BROWSER["ok"]


@pytest.fixture
def needs_browser():
    """Tests that open a page in headless Chrome. Without a browser they are skipped with the reason, never passed;
    on CI (GITHUB_ACTIONS=true, or APP_STUDIO_REQUIRE_BROWSER=1) a missing browser is a failure."""
    if browser_found():
        return
    msg = "no Chrome, Edge or Playwright Chromium can start here (python -m playwright install --with-deps chromium)"
    if os.environ.get("APP_STUDIO_REQUIRE_BROWSER") == "1" or os.environ.get("GITHUB_ACTIONS") == "true":
        pytest.fail(msg)
    pytest.skip(msg)


def make_pdf(pages) -> bytes:
    """A small PDF for tests, built with PDFium. Each page is a dict:
    {"text": [(x, y, size, "line"), ...], "rect": (x, y, w, h, (r, g, b)), "color": (r, g, b)}.
    Text uses the standard Helvetica font; y counts up from the bottom of a 612 x 792 page."""
    import ctypes
    import io
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    doc = pdfium.PdfDocument.new()
    for spec in pages:
        page = doc.new_page(612, 792)
        for x, y, size, line in spec.get("text", []):
            obj = raw.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", size)
            wide = ctypes.create_string_buffer((line + "\x00").encode("utf-16-le"))
            raw.FPDFText_SetText(obj, ctypes.cast(wide, ctypes.POINTER(raw.FPDF_WCHAR)))
            r, g, b = spec.get("color", (0, 0, 0))
            raw.FPDFPageObj_SetFillColor(obj, r, g, b, 255)
            raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, y)
            raw.FPDFPage_InsertObject(page.raw, obj)
        if spec.get("rect"):
            x, y, w, h, (r, g, b) = spec["rect"]
            obj = raw.FPDFPageObj_CreateNewRect(x, y, w, h)
            raw.FPDFPageObj_SetFillColor(obj, r, g, b, 255)
            raw.FPDFPath_SetDrawMode(obj, raw.FPDF_FILLMODE_ALTERNATE, False)
            raw.FPDFPage_InsertObject(page.raw, obj)
        raw.FPDFPage_GenerateContent(page.raw)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _no_lessons_in_home(monkeypatch):
    """Tests never read or write the real ~/.deck-studio lessons; test_lessons.py turns them on itself."""
    monkeypatch.setenv("DECK_STUDIO_LESSONS", "0")


@_pytest.fixture(autouse=True)
def _no_memory_in_home(tmp_path, monkeypatch):
    """Tests never open the real ~/.deck-studio memory. A test that passes its own store still wins."""
    if not __import__("os").environ.get("DECK_STUDIO_STORE"):
        monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path / "_memory_store"))



# connections.apply / dsh pick write these into this process. Restore them after every
# test (hooks, not a fixture: must run after monkeypatch teardown). A dummy DeepSeek
# key plus DECK_STUDIO_PROVIDER=deepseek made later tests call api.deepseek.com (401)
# and renamed pace.json keys from x:make to x:make:deepseek-chat.
_STUDIO_PROCESS_ENV = (
    "DECK_STUDIO_PROVIDER", "DECK_STUDIO_LLM_BASE_URL", "DECK_STUDIO_LLM_MODEL",
    "DECK_STUDIO_LLM_MAX_TOKENS", "DECK_STUDIO_LLM_FALLBACK", "DECK_STUDIO_LLM_VISION_MODEL",
    "DECK_STUDIO_LLM_PROXY", "ASCEND_API_TIER", "DECK_STUDIO_KEY_REACH",
    "DECK_STUDIO_ROUTE_FAST", "DECK_STUDIO_ROUTE_STRONG", "DECK_STUDIO_ROUTE_VISION",
    "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY", "DECK_STUDIO_LLM_KEY",
    "ASCEND_API_KEY",
)
_studio_env_saved: dict[str, dict[str, str | None]] = {}


@_pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    _studio_env_saved[item.nodeid] = {n: os.environ.get(n) for n in _STUDIO_PROCESS_ENV}


@_pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item, nextitem):
    saved = _studio_env_saved.pop(item.nodeid, None)
    if not saved:
        return
    for n, v in saved.items():
        if v is None:
            os.environ.pop(n, None)
        else:
            os.environ[n] = v
