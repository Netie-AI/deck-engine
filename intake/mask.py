"""Personal data out of the text before it is stored or sent anywhere.

Wraps deck_engine/studio/privacy.py (not edited here): Malaysian IC, emails, Malaysian phones and
labelled or zero-led staff numbers. Adds what a Singapore office needs:

    nric_fin   SG NRIC / FIN: S, T, F, G or M, 7 digits, a check letter (S1234567D)
    phone      SG numbers: +65 then 8 digits, or a bare 8-digit number starting 6, 8 or 9 (6123 4567)
    staff_id   Huawei-style 8-digit staff IDs (optionally one letter in front) after a 工号 / W3 / ID
               label, or right after a short name ("张伟 00612345", "Tan Mei Ling (w00612345)")
    email      any email address
    cn_id      China resident ID (身份证): 18 characters, 6-digit area, birth date, 3 digits, check digit or X
    id_nik     Indonesia NIK: 16 digits after a NIK / KTP label

Each value becomes `[kind]`. Names next to an ID are left as they are (only the ID goes); counting is
per occurrence. Masking runs before anything is stored or sent to a model.
"""
from __future__ import annotations

import re
import unicodedata

from deck_engine.studio import privacy

KIND = {"identity number": "my_ic", "email": "email", "phone": "phone", "employee number": "staff_id"}
NRIC = re.compile(r"(?<![A-Za-z0-9])[STFGMstfgm] ?\d{7} ?[A-Za-z](?![A-Za-z0-9])")
SG_PHONE = re.compile(r"(?<![\d+.,])(?:\+?65[\s-]?[689]\d{3}[\s-]?\d{4}|[689]\d{3}[\s-]?\d{4})(?![\d])(?![.,]\d)")
CN_PHONE = re.compile(r"(?<![\d.,])(?:\+?86[\s-]?)?1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
W3_ID = re.compile(r"(?<![A-Za-z0-9])[wW]\d{8}(?!\d)")
STAFF_LABEL = re.compile(r"(?:工号|员工号|员工编号|W3(?:账号)?|账号|staff(?:\s*(?:id|no\.?))?|emp(?:loyee)?\s*(?:id|no\.?)|\bID\b)"
                         r"\s*[:：#]?\s*([A-Za-z]?\d{8})(?!\d)", re.I)
CJK_NAME_ID = re.compile(r"(?:^|(?<=[\s,，;；:：|/、(（\[]))[一-鿿]{2,3}\s*[(（]?\s*([A-Za-z]?\d{8})(?![\d.,%元台套个])")
CN_ID = re.compile(r"(?<![\dA-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![\dA-Za-z])")
NIK = re.compile(r"(?:\bNIK\b|\bKTP\b|No\.?\s*KTP|Nomor\s+Induk\s+Kependudukan)\s*[:：.#]?\s*(\d{16})(?!\d)", re.I)
LATIN_NAME_ID = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\s*[(（]?\s*([A-Za-z]?\d{8})(?![\d.,%])")


def scan(text: str) -> list[dict]:
    """[{kind, value}] personal values in free text, longest first when masked."""
    found: dict[str, str] = {}

    def add(kind, v):
        v = v.strip()
        if len(v) >= 4 and v not in found:
            found[v] = kind

    for p in privacy.scan_text(text or ""):
        add(KIND.get(p["kind"], p["kind"].replace(" ", "_")), p["value"])
    for m in NRIC.finditer(text or ""):
        add("nric_fin", m.group(0))
    for m in CN_ID.finditer(text or ""):
        add("cn_id", m.group(0))
    for m in NIK.finditer(text or ""):
        add("id_nik", m.group(1))
    for m in SG_PHONE.finditer(text or ""):
        add("phone", m.group(0))
    for m in CN_PHONE.finditer(text or ""):
        add("phone", m.group(0))
    for m in W3_ID.finditer(text or ""):
        add("staff_id", m.group(0))
    for rx in (STAFF_LABEL, CJK_NAME_ID, LATIN_NAME_ID):
        for m in rx.finditer(text or ""):
            add("staff_id", m.group(1))
    return [{"kind": k, "value": v} for v, k in found.items()]


def apply(text: str, found: list[dict]) -> tuple[str, dict[str, int]]:
    """(masked text, {kind: occurrences masked})."""
    counts: dict[str, int] = {}
    for p in sorted(found, key=lambda p: len(p["value"]), reverse=True):
        n = text.count(p["value"])
        if n:
            text = text.replace(p["value"], f"[{p['kind']}]")
            counts[p["kind"]] = counts.get(p["kind"], 0) + n
    return text, counts


def norm(text: str) -> str:
    """NFKC, so full-width letters, digits and the full-width at sign are caught too. Scan and apply
    only normalized text."""
    return unicodedata.normalize("NFKC", text or "")


def mask(text: str) -> tuple[str, dict[str, int]]:
    text = norm(text)
    return apply(text, scan(text))
