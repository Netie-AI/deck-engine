"""Fictional fixtures for the intake tests (names, numbers and projects are made up)."""
from __future__ import annotations

import io
from pathlib import Path

import pytest

PROVIDER_ENV = ("OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL", "DECK_STUDIO_CURSOR", "DECK_STUDIO_PROVIDER",
                "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY", "ASCEND_API_KEY", "DECK_STUDIO_LLM_BASE_URL",
                "DECK_STUDIO_LLM_KEY", "DECK_STUDIO_LLM_MODEL", "DECK_STUDIO_LLM_FALLBACK",
                "DECK_STUDIO_LLM_VISION_MODEL", "DECK_STUDIO_LLM_PROXY", "CURSOR_API_KEY", "INTAKE_PROVIDERS",
                "INTAKE_ASK_BELOW", "INTAKE_OCR_ESCALATE", "INTAKE_OCR_MAX_SEE", "INTAKE_UPLOADER")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A fresh store, no model, and tier 1 reset. Returns the store path."""
    for n in PROVIDER_ENV:
        monkeypatch.delenv(n, raising=False)
    store = tmp_path / "store"
    monkeypatch.setenv("DECK_STUDIO_STORE", str(store))
    from intake import ocr
    ocr.reset()
    yield store
    ocr.reset()


class FakeEngine:
    """Stands in for RapidOCR: returns the next (text, score) for each call, 1.x result shape."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0

    def __call__(self, img):
        self.calls += 1
        text, score = self.answers[min(self.calls - 1, len(self.answers) - 1)]
        if not text:
            return None, 0.1
        lines = text.split("\n")
        return [[[[10, 10 + 40 * i], [300, 10 + 40 * i], [300, 40 + 40 * i], [10, 40 + 40 * i]], ln, str(score)]
                for i, ln in enumerate(lines)], 0.1


def fake_tier1(monkeypatch, answers) -> FakeEngine:
    from intake import ocr
    eng = FakeEngine(answers)
    ocr.reset()
    monkeypatch.setattr(ocr, "_load_engine", lambda: eng)
    return eng


def no_tier1(monkeypatch):
    from intake import ocr

    def boom():
        raise ImportError("No module named 'rapidocr'")
    ocr.reset()
    monkeypatch.setattr(ocr, "_load_engine", boom)


def intranet_model(monkeypatch, *, ask=None, see=None, provider_name="ascend"):
    """Pretend a model is set up on the given provider; ask/see are the stubs (they record calls)."""
    from deck_engine.studio import model, provider
    calls = {"ask": [], "see": []}
    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(provider, "which", lambda: provider_name)

    def _ask(system, user, **kw):
        calls["ask"].append({"system": system, "user": user, **kw})
        if ask is None:
            raise model.ModelError("no stub")
        return ask(system, user, **kw), {}

    def _see(prompt, images, **kw):
        calls["see"].append({"prompt": prompt, "images": images})
        if see is None:
            raise model.ModelError("no stub")
        return see(prompt, images), {}
    monkeypatch.setattr(model, "ask", _ask)
    monkeypatch.setattr(model, "see", _see)
    return calls


def png(text: str = "", size=(900, 200)) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", size, "white")
    if text:
        ImageDraw.Draw(im).text((20, 30), text, fill="black", font=ImageFont.load_default(size=36))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def docx(path: Path, heading: str, paras: list[str]) -> Path:
    from docx import Document
    d = Document()
    d.add_heading(heading, 1)
    for p in paras:
        d.add_paragraph(p)
    d.save(path)
    return path


def pptx(path: Path, slides: list[tuple[str, str]], picture: bytes | None = None) -> Path:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    for title, body in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        s.placeholders[1].text = body
    if picture:
        s = prs.slides.add_slide(prs.slide_layouts[6])
        s.shapes.add_picture(io.BytesIO(picture), Inches(1), Inches(1))
    prs.save(path)
    return path


def xlsx(path: Path, sheets: dict[str, list[list]]) -> Path:
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(path)
    return path


def test_fake_engine_speaks_the_rapidocr_1x_shape():
    eng = FakeEngine([("a\nb", 0.8)])
    res, _ = eng(None)
    assert [r[1] for r in res] == ["a", "b"] and float(res[0][2]) == 0.8
