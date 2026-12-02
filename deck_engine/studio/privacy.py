"""Personal data in uploads: found, masked for the model, kept off the slides.

A payslip or an HR export carries identity numbers, names and contact details that a deck almost
never needs. The scan finds them in the raw sheet (by pattern, or by the label next to them), the
understanding call sees them masked, and governance fails a slide that prints an identifier.
"""
from __future__ import annotations

import re

IC = re.compile(r"(?<!\d)\d{6}-\d{2}-\d{4}(?!\d)")                  # MyKad / NRIC
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\d)(?:\+?60|0)1\d[- ]?\d{3,4}[- ]?\d{4}(?!\d)")
# label -> kind; the value is what follows the label in the same cell ("NAME: X") or the next cell
LABELS = [
    (re.compile(r"^(employee\s*)?name\b|^nama\b", re.I), "name"),
    (re.compile(r"^i\s*/?\s*c\b|^nric\b|^mykad\b|^ic\s*no\b|identity", re.I), "identity number"),
    (re.compile(r"passport", re.I), "passport number"),
    (re.compile(r"^tax\b|^income\s*tax\s*no|^lhdn|^tin\b", re.I), "tax number"),
    (re.compile(r"^epf\b|^kwsp\b", re.I), "EPF number"),
    (re.compile(r"^socso\b|^perkeso\b", re.I), "SOCSO number"),
    (re.compile(r"^emp(loyee)?\s*(#|no|id|number)|^staff\s*(#|no|id)", re.I), "employee number"),
    (re.compile(r"account|^acc\s*no|^bank\b", re.I), "account number"),
    (re.compile(r"^(tel|phone|mobile|h/?p)\b", re.I), "phone"),
    (re.compile(r"^e-?mail\b", re.I), "email"),
    (re.compile(r"^address\b|^alamat\b", re.I), "address"),
]
IDS = {"identity number", "passport number", "tax number", "EPF number", "SOCSO number", "employee number",
       "account number", "phone", "email"}


def mask(v: str) -> str:
    s = str(v)
    if len(s) <= 4:
        return "*" * len(s)
    keep = max(2, len(s) // 5)
    return s[:keep] + re.sub(r"[^\s\-/]", "*", s[keep:-2]) + s[-2:]


def _label_kind(text: str) -> str | None:
    head = re.split(r"[:：]", text, maxsplit=1)[0].strip()
    if len(head) > 40:
        return None
    for rx, kind in LABELS:
        if rx.search(head):
            return kind
    return None


def scan_grid(grid: list[list]) -> list[dict]:
    """[{kind, value, masked, cell}] for the personal values in a raw sheet."""
    from .extract import a1
    found: dict[tuple, dict] = {}

    def add(kind, value, r, c):
        v = str(value).strip()
        if len(v) < 2 or (kind, v) in found:
            return
        found[(kind, v)] = {"kind": kind, "value": v, "masked": mask(v), "cell": a1(r, c)}

    for r, row in enumerate(grid):
        for c, v in enumerate(row):
            if v in (None, ""):
                continue
            s = str(v)
            for rx, kind in ((IC, "identity number"), (EMAIL, "email"), (PHONE, "phone")):
                for m in rx.finditer(s):
                    add(kind, m.group(0), r, c)
            kind = _label_kind(s) if isinstance(v, str) else None
            if not kind:
                continue
            after = re.split(r"[:：]", s, maxsplit=1)
            if len(after) == 2 and after[1].strip():
                add(kind, after[1].strip(), r, c)
                continue
            nxt = next(((cc, x) for cc, x in enumerate(row[c + 1:], c + 1) if x not in (None, "")), None)
            if nxt and (not isinstance(nxt[1], str) or not _label_kind(nxt[1])):
                add(kind, nxt[1], r, nxt[0])
    return list(found.values())


def scan_rows(rows: list[dict]) -> list[dict]:
    """Pattern matches in a tidy table (ids, emails, phones in any cell)."""
    found: dict[tuple, dict] = {}
    for i, r in enumerate(rows[:5000]):
        for k, v in r.items():
            if not isinstance(v, str):
                continue
            for rx, kind in ((IC, "identity number"), (EMAIL, "email"), (PHONE, "phone")):
                for m in rx.finditer(v):
                    key = (kind, m.group(0))
                    if key not in found:
                        found[key] = {"kind": kind, "value": m.group(0), "masked": mask(m.group(0)), "cell": f"row {i + 1} {k}"}
    return list(found.values())


def scan(ds: dict) -> list[dict]:
    out = scan_grid(ds["grid"]) if ds.get("grid") else []
    seen = {(p["kind"], p["value"]) for p in out}
    out += [p for p in scan_rows(ds.get("rows") or []) if (p["kind"], p["value"]) not in seen]
    return out


def masked_grid(grid: list[list], private: list[dict]) -> list[list]:
    """The grid with personal values replaced by [kind], for the model."""
    vals = sorted({p["value"] for p in private}, key=len, reverse=True)
    kinds = {p["value"]: p["kind"] for p in private}
    out = []
    for row in grid:
        nr = []
        for v in row:
            if isinstance(v, str):
                for x in vals:
                    if x in v:
                        v = v.replace(x, f"[{kinds[x]}]")
            elif v is not None and str(v) in kinds:
                v = f"[{kinds[str(v)]}]"
            nr.append(v)
        out.append(nr)
    return out


def leaks(spec: dict, private: list[dict]) -> list[dict]:
    """Personal values printed on slides: [{slide, kind, masked, severity}]. Identifiers fail, names warn."""
    if not private:
        return []
    import json
    out = []
    for i, s in enumerate(spec.get("slides") or []):
        blob = json.dumps({k: v for k, v in s.items() if k != "notes"}, ensure_ascii=False)
        for p in private:
            v = p["value"]
            if len(v) >= 4 and v in blob:
                out.append({"slide": i, "kind": p["kind"], "masked": p["masked"],
                            "severity": "fail" if p["kind"] in IDS else "warn"})
    return out


# free text (documents, notes, OCR): identifiers by pattern or by the label just before them
LABELLED_ID = re.compile(r"(?:\bID\b|\bNo\.?\b|工号|员工号|staff\s*(?:no|id|number)|employee\s*(?:no|id|number))"
                         r"[^\d\n]{0,40}?(?<!\d)(?<!\d[.,])(\d{6,10})(?!\d)(?![.,]\d)", re.I)
# 8 digits with a leading zero: a staff number, not a figure. A full stop after it ends the sentence;
# only a digit on the other side of a point, comma or colon makes it part of a number or a time.
ZERO_ID = re.compile(r"(?<![\d/-])(?<!\d[.,:])0\d{7}(?![\d/-])(?![.,:]\d)")


def scan_text(text: str) -> list[dict]:
    """[{kind, value, masked}] for identifiers in free text."""
    found: dict[tuple, dict] = {}

    def add(kind, v):
        if (kind, v) not in found and len(v) >= 4:
            found[(kind, v)] = {"kind": kind, "value": v, "masked": mask(v), "cell": "text"}

    for rx, kind in ((IC, "identity number"), (EMAIL, "email"), (PHONE, "phone")):
        for m in rx.finditer(text or ""):
            add(kind, m.group(0))
    for m in LABELLED_ID.finditer(text or ""):
        add("employee number", m.group(1))
    for m in ZERO_ID.finditer(text or ""):
        add("employee number", m.group(0))
    return list(found.values())


def mask_text(text: str, private: list[dict]) -> str:
    """The text with each personal value replaced by [kind]."""
    for p in sorted(private, key=lambda p: len(p["value"]), reverse=True):
        text = text.replace(p["value"], f"[{p['kind']}]")
    return text
