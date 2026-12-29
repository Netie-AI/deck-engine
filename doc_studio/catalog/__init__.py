"""Product catalog harness: structured company and product data in, a print-quality PDF out.

Looks (page skeleton and chrome) are generic: family, spread, lineup, brochure. Page size is a
setting (A4 or A3, portrait or landscape). Nothing here is a machine-tool template. Specs come
only from the input; a gap prints as the word missing. Chrome PDF reuses the document renderer
(`deck_engine.browser`, `pdfread`, `engine.contact_sheet`).

No-key path maps tables into the schema; a configured studio model may write prose.
Spec values stay cells from the source. Examples are fictional and say so.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"
VERSION = "0.1.0"

from .plan import plan, LOOKS, SIZES  # noqa: E402
from .schema import validate  # noqa: E402
from .check import check, check_html  # noqa: E402
from .render import render, build  # noqa: E402
from .source import from_sources, merge_model, write  # noqa: E402

__all__ = ["ROOT", "EXAMPLES", "VERSION", "LOOKS", "SIZES", "plan", "validate", "check",
           "check_html", "render", "build", "from_sources", "merge_model", "write"]
