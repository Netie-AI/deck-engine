"""OCR in tiers, cheapest first.

tier 0  native text (to_text.py): nothing to do here.
tier 1  local RapidOCR on each page or picture with no text layer, on the laptop: the `rapidocr`
        package first (3.x, PP-OCR models, per-line confidence), then the older `rapidocr_onnxruntime`.
        When neither imports, every result says "tier 1 unavailable" and the pages go on to tier 2
        (or stay unread).
tier 2  only pages whose mean tier-1 confidence is below INTAKE_OCR_ESCALATE (default 0.6) go to the
        vision model through model.see, and only when reach.check() allows (intranet provider).
        At most INTAKE_OCR_MAX_SEE pages (default 12) per file.
tier 3  key numbers (amounts, quantities, dates) found in OCR text are listed as "OCR source, not
        checked" for the uploader to confirm (flags()). Native text is never flagged.
"""
from __future__ import annotations

import base64
import io
import os
import re

from deck_engine.studio import model

from . import reach

SEE_PROMPT = ("Read every word and number on this page in reading order, exactly as printed. Plain text, one "
              "line per printed line; table rows as cells separated by ' | '. Do not translate, summarise or "
              "add anything.")
_ENGINE: dict = {}


def threshold() -> float:
    try:
        return float(os.environ.get("INTAKE_OCR_ESCALATE") or 0.6)
    except ValueError:
        return 0.6


def max_see() -> int:
    try:
        return int(os.environ.get("INTAKE_OCR_MAX_SEE") or 12)
    except ValueError:
        return 12


def _load_engine():
    """The RapidOCR engine, or ImportError. Loaded once per process (model files are big)."""
    try:
        from rapidocr import RapidOCR                  # rapidocr 3.x (onnxruntime inside)
    except ImportError:
        from rapidocr_onnxruntime import RapidOCR      # the older name; raises ImportError when absent too
    import logging
    for name in ("RapidOCR", "rapidocr", "rapidocr_onnxruntime"):
        logging.getLogger(name).setLevel(logging.WARNING)
    eng = RapidOCR()
    for name in ("RapidOCR", "rapidocr", "rapidocr_onnxruntime"):
        logging.getLogger(name).setLevel(logging.WARNING)
    return eng


def engine():
    """(engine or None, note). The note says plainly when tier 1 is unavailable."""
    if "engine" not in _ENGINE:
        try:
            _ENGINE["engine"], _ENGINE["note"] = _load_engine(), ""
        except ImportError:
            _ENGINE["engine"], _ENGINE["note"] = None, ("tier 1 unavailable: RapidOCR is not installed "
                                                        "(pip install rapidocr onnxruntime)")
        except Exception as e:   # model files missing or onnxruntime broken: still visible, not fatal
            _ENGINE["engine"], _ENGINE["note"] = None, f"tier 1 unavailable: RapidOCR failed to start ({type(e).__name__})"
    return _ENGINE["engine"], _ENGINE["note"]


def reset() -> None:
    _ENGINE.clear()


def _boxes(result) -> list[tuple[list, str, float]]:
    """rapidocr_onnxruntime returns ([box, text, score], ...) or None; rapidocr 2.x/3.x an object with
    boxes, txts and scores (txts None when nothing was found)."""
    if result is None:
        return []
    if hasattr(result, "txts"):
        boxes = list(getattr(result, "boxes", None) if getattr(result, "boxes", None) is not None else [])
        txts, scores = list(result.txts or []), list(result.scores or [])
        return [(boxes[i] if i < len(boxes) else [[0, i], [0, i], [0, i + 1], [0, i + 1]], t, float(s))
                for i, (t, s) in enumerate(zip(txts, scores))]
    out = []
    for item in result:
        try:
            box, text, score = item[0], str(item[1]), float(item[2])
        except (TypeError, ValueError, IndexError):
            continue
        out.append((box, text, score))
    return out


def _lines(boxes: list[tuple[list, str, float]]) -> str:
    """Boxes on the same printed line joined with a space, lines top to bottom."""
    rows: list[list] = []
    for box, text, _ in sorted(boxes, key=lambda b: (sum(p[1] for p in b[0]) / 4, b[0][0][0])):
        ys = [p[1] for p in box]
        yc, h = sum(ys) / 4, max(ys) - min(ys) or 1
        if rows and abs(rows[-1][0] - yc) < h / 2:
            rows[-1][1].append((box[0][0], text))
        else:
            rows.append([yc, [(box[0][0], text)]])
    return "\n".join(" ".join(t for _, t in sorted(r[1])) for r in rows)


def tier1(png: bytes) -> tuple[str, float]:
    """(text, mean confidence) from the local engine. Raises ImportError when it is unavailable."""
    eng, note = engine()
    if eng is None:
        raise ImportError(note)
    import numpy as np
    from PIL import Image
    im = np.array(Image.open(io.BytesIO(png)).convert("RGB"))
    res = eng(im)
    res = res[0] if isinstance(res, tuple) else res
    boxes = _boxes(res)
    if not boxes:
        return "", 0.0
    return _lines(boxes), sum(b[2] for b in boxes) / len(boxes)


def data_uri(png: bytes) -> str:
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    if max(im.size) > 1600:
        k = 1600 / max(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.standard_b64encode(b.getvalue()).decode()


def run(images: list[dict]) -> dict:
    """OCR every image page. Returns {"tiers", "pages": {page: {"text", "tier", "conf"}}, "low_conf_pages",
    "unread_pages", "notes"}."""
    out = {"tiers": [0], "pages": {}, "low_conf_pages": [], "unread_pages": [], "notes": []}
    if not images:
        return out
    limit, weak = threshold(), []
    for im in images:
        p = im["page"]
        try:
            text, conf = tier1(im["png"])
        except ImportError as e:
            if str(e) not in out["notes"]:
                out["notes"].append(str(e))
            text, conf = "", 0.0
        else:
            if 1 not in out["tiers"]:
                out["tiers"].append(1)
        prev = out["pages"].get(p)
        if prev and prev["text"]:          # two pictures on one slide: keep both
            text, conf = (prev["text"] + "\n" + text).strip(), min(prev["conf"], conf) if text else prev["conf"]
        out["pages"][p] = {"text": text, "tier": 1, "conf": round(conf, 3)}
        if conf < limit:
            weak.append(im)
    out["low_conf_pages"] = sorted({im["page"] for im in weak})
    if weak:
        ok, why = reach.check()
        if not ok:
            out["notes"].append(f"tier 2 not used: {why}")
        else:
            for n, im in enumerate(weak):
                if n >= max_see():
                    out["notes"].append(f"tier 2 stopped at {max_see()} pages (INTAKE_OCR_MAX_SEE)")
                    break
                try:
                    text, _ = model.see(SEE_PROMPT, [data_uri(im["png"])], max_tokens=4096)
                except model.ModelError as e:
                    out["notes"].append(f"tier 2 failed on page {im['page']}: {str(e)[:160]}")
                    continue
                if text.strip():
                    out["pages"][im["page"]] = {"text": text.strip(), "tier": 2, "conf": None}
                    if 2 not in out["tiers"]:
                        out["tiers"].append(2)
    out["unread_pages"] = sorted(p for p, v in out["pages"].items() if not v["text"].strip())
    return out


def merge(markdown: str, kind: str, result: dict) -> str:
    """Put each page's OCR text under its marker, labelled with tier and confidence."""
    word = "slide" if kind == "slides" else "page"
    md = markdown
    for p in sorted(result["pages"]):
        v = result["pages"][p]
        if not v["text"].strip():
            label = f"(no text read on this {word})"
        else:
            how = f"OCR tier {v['tier']}" + (f", confidence {v['conf']:.2f}" if v["conf"] is not None else ", vision model")
            label = f"({how}; numbers not checked)\n{v['text'].strip()}"
        marker = f"[{word} {p}]"
        rx = re.compile(r"^" + re.escape(marker) + r"$", re.M)
        if rx.search(md):
            md = rx.sub(lambda m: m.group(0) + "\n" + label, md, count=1)   # a function's return is literal
        else:
            md = (md + "\n\n" if md.strip() else "") + marker + "\n" + label
    return md


# ---------------------------------------------------------------- tier 3: numbers to confirm

CUR = r"(?:RM|SGD|S\$|USD|US\$|IDR|Rp|CNY|RMB|EUR|MYR|\$|¥|￥|€)"
AMOUNT = re.compile(rf"{CUR}\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|mil|million|万|亿))?"
                    rf"|\d[\d,]*(?:\.\d+)?\s?(?:万元|元|万|亿|{CUR})(?![A-Za-z])"
                    r"|(?<![\d.])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])", re.I)
QTY = re.compile(r"(?<![\d.])\d+(?:\.\d+)?\s?(?:pcs|units?|sets?|nos|台|套|个|块|张|根|米|节点|机柜|nodes?|servers?|racks?|"
                 r"kW|kVA|TB|GB|PB)(?![A-Za-z])", re.I)
DATE = re.compile(r"(?<!\d)(?:\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})(?!\d)")
MAX_FLAGS = 50


def flags(pages: dict, masked_text_of) -> list[dict]:
    """[{page, kind, value, tier, note}] for amounts, quantities and dates in OCR text. `masked_text_of`
    masks a page's text first, so a phone number is never flagged (or stored) as an amount."""
    out, seen = [], set()
    for p in sorted(pages):
        v = pages[p]
        text = masked_text_of(v["text"] or "")
        for kind, rx in (("date", DATE), ("amount", AMOUNT), ("quantity", QTY)):
            for m in rx.finditer(text):
                val = m.group(0).strip()
                if (p, val) in seen or len(out) >= MAX_FLAGS:
                    continue
                seen.add((p, val))
                out.append({"page": p, "kind": kind, "value": val, "tier": v["tier"],
                            "note": "OCR source, not checked"})
    return out
