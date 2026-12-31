"""A .pptx as its parts: read what is needed, change what a step is about, copy the rest as the bytes it is.

python-pptx writes every part again and gives the slides new names. Here a part nobody touched keeps its compressed bytes, so a step on
a file of 100 MB costs a copy, and what the editor does not know (macros, SmartArt, animations, ink) cannot be lost."""
from __future__ import annotations

import io
import posixpath
import re
import struct
import zipfile
import zlib
from pathlib import Path

from lxml import etree

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
PARSE = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)
TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp", "svg": "image/svg+xml", "webp": "image/webp",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


KNOWN: dict[tuple, object] = {}                             # what was read from a part, by its checksum: 60 slides are not read again for a step on one


def known(key: tuple, make):
    if key not in KNOWN:
        if len(KNOWN) > 6000:
            KNOWN.clear()
        KNOWN[key] = make()
    return KNOWN[key]


def parse(b: bytes):
    return etree.fromstring(b, PARSE)


def dump(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


class Pack:
    def __init__(self, src: Path | bytes):
        self.raw = src if isinstance(src, bytes) else Path(src).read_bytes()
        self.zip = zipfile.ZipFile(io.BytesIO(self.raw))
        self.info = {i.filename: i for i in self.zip.infolist() if not i.is_dir()}
        self.new: dict[str, bytes | None] = {}              # what a step wrote; None: the part goes
        self.trees: dict[str, object] = {}
        self.dirty: set[str] = set()
        self._rels: dict[str, dict] = {}

    # ---- reading
    def names(self) -> list[str]:
        return [n for n in [*self.info, *(n for n in self.new if n not in self.info)] if self.new.get(n, b"") is not None]

    def has(self, name: str) -> bool:
        return self.new[name] is not None if name in self.new else name in self.info

    def read(self, name: str) -> bytes:
        if name in self.dirty:
            return dump(self.trees[name])
        if name in self.new:
            if self.new[name] is None:
                raise KeyError(name)
            return self.new[name]
        return self.zip.read(self.info[name])

    def crc(self, name: str) -> int:
        return self.info[name].CRC if name in self.info and name not in self.new and name not in self.dirty else zlib.crc32(self.read(name))

    def xml(self, name: str, edit: bool = False):
        """The tree of a part. edit: it is written again when the file is saved."""
        if name not in self.trees:
            self.trees[name] = parse(self.read(name))
        if edit:
            self.dirty.add(name)
        return self.trees[name]

    def write(self, name: str, blob: bytes) -> None:
        self.trees.pop(name, None)
        self.dirty.discard(name)
        self._rels.pop(name, None)
        self.new[name] = blob

    def drop(self, name: str) -> None:
        self.write(name, b"")
        self.new[name] = None

    # ---- relations
    @staticmethod
    def rels_name(part: str) -> str:
        d, f = posixpath.split(part)
        return f"{d}/_rels/{f}.rels" if d else f"_rels/{f}.rels"

    def rels(self, part: str) -> dict[str, tuple[str, str, bool]]:
        """{rId: (kind, part name or address, outside the file)}; kind is the last word of the type."""
        name = self.rels_name(part)
        d = posixpath.dirname(part)

        def make():
            out = {}
            for r in self.xml(name).iter(REL + "Relationship"):
                t, ext = r.get("Target") or "", r.get("TargetMode") == "External"
                out[r.get("Id")] = ((r.get("Type") or "").rsplit("/", 1)[-1], t if ext else t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(d, t)), ext)
            return out
        if part not in self._rels:
            self._rels[part] = {} if not self.has(name) else dict(known(("rels", part, self.crc(name)), make)) if name in self.info and name not in self.new and name not in self.dirty else make()
        return self._rels[part]

    def to(self, part: str, kind: str) -> str | None:
        return next((t for k, t, x in self.rels(part).values() if k == kind and not x and self.has(t)), None)

    def relate(self, part: str, kind: str, target: str, ext: bool = False) -> str:
        """A relation from part to target; the one that is there already is used again."""
        got = self.rels(part)
        for i, v in got.items():
            if v == (kind, target, ext):
                return i
        name = self.rels_name(part)
        if not self.has(name):
            self.write(name, b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>')
        root = self.xml(name, True)
        n = next(i for i in range(1, 100000) if f"rId{i}" not in got)
        e = etree.SubElement(root, REL + "Relationship", Id=f"rId{n}", Type=kind if "/" in kind else RT + kind, Target=target if ext else posixpath.relpath(target, posixpath.dirname(part) or "."))
        if ext:
            e.set("TargetMode", "External")
        got[f"rId{n}"] = (kind.rsplit("/", 1)[-1], target, ext)
        return f"rId{n}"

    def unrelate(self, part: str, rid: str) -> None:
        root = self.xml(self.rels_name(part), True)
        for r in list(root):
            if r.get("Id") == rid:
                root.remove(r)
        self.rels(part).pop(rid, None)

    def kind(self, name: str) -> str | None:
        """The content type of a part."""
        ct = self.xml("[Content_Types].xml")
        for e in ct.iter(CT + "Override"):
            if (e.get("PartName") or "").lstrip("/") == name:
                return e.get("ContentType")
        ext = name.rsplit(".", 1)[-1].lower()
        return next((e.get("ContentType") for e in ct.iter(CT + "Default") if (e.get("Extension") or "").lower() == ext), None)

    def add(self, name: str, blob: bytes, kind: str) -> str:
        """A new part. name with {n}: the first number that is free."""
        if "{n}" in name:
            name = next(q for i in range(1, 1000000) if not self.has(q := name.replace("{n}", str(i))) and q not in self.info)
        self.write(name, blob)
        if self.kind(name) != kind:
            ct, ext = self.xml("[Content_Types].xml", True), name.rsplit(".", 1)[-1].lower()
            if TYPES.get(ext) == kind and not any((e.get("Extension") or "").lower() == ext for e in ct.iter(CT + "Default")):
                ct.insert(0, ct.makeelement(CT + "Default", {"Extension": ext, "ContentType": kind}))
            else:
                etree.SubElement(ct, CT + "Override", PartName="/" + name, ContentType=kind)
        return name

    def picture(self, blob: bytes, ext: str) -> str:
        """A picture part; the same bytes are one part."""
        crc = zlib.crc32(blob)
        for n in self.names():
            if n.startswith("ppt/media/") and n.endswith("." + ext) and self.crc(n) == crc and self.read(n) == blob:
                return n
        return self.add(f"ppt/media/image{{n}}.{ext}", blob, TYPES[ext])

    def reach(self, start: str = "") -> set[str]:
        """Every part that something in the file still points to."""
        seen, todo = set(), [t for _, t, x in self.rels(start).values() if not x] if not start else [start]
        while todo:
            n = todo.pop()
            if n in seen or not self.has(n):
                continue
            seen.add(n)
            todo += [t for _, t, x in self.rels(n).values() if not x]
        return seen

    def sweep(self, before: set[str]) -> None:
        """Parts that were in use before the step and are not any more go, so a deleted page does not travel with the file."""
        gone = before - self.reach()
        for n in gone:
            self.drop(n)
            if self.has(self.rels_name(n)):
                self.drop(self.rels_name(n))
        if gone:
            ct = self.xml("[Content_Types].xml", True)
            for e in list(ct):
                if (e.get("PartName") or "").lstrip("/") in gone:
                    ct.remove(e)

    # ---- writing
    def save(self) -> bytes:
        out, idx = io.BytesIO(), []
        view = memoryview(self.raw)
        for n in self.names():
            i = self.info.get(n)
            when = i.date_time if i else (2026, 1, 1, 0, 0, 0)
            d, t = (max(when[0], 1980) - 1980) << 9 | when[1] << 5 | when[2], when[3] << 11 | when[4] << 5 | when[5] // 2
            if i and n not in self.new and n not in self.dirty:
                a = i.header_offset
                ln, lx = struct.unpack("<HH", self.raw[a + 26:a + 30])
                body, how, crc, size = view[a + 30 + ln + lx:a + 30 + ln + lx + i.compress_size], i.compress_type, i.CRC, i.file_size
            else:
                b = self.read(n)
                crc, size, how, body = zlib.crc32(b), len(b), 8, b
                if re.search(r"\.(png|jpe?g|gif|webp|xlsx|mp4|wmv)$", n, re.I):
                    how = 0
                else:
                    z = zlib.compressobj(6, zlib.DEFLATED, -15)
                    body = z.compress(b) + z.flush()
            name = n.encode("utf-8")
            flag = 0 if n.isascii() else 0x800
            head = struct.pack("<HHHHHIIIHH", 20, flag, how, t, d, crc, len(body), size, len(name), 0)
            idx.append((head, name, out.tell(), i.external_attr if i else 0))
            out.write(b"PK\x03\x04" + head + name)
            out.write(body)
        at = out.tell()
        for head, name, off, attr in idx:
            out.write(b"PK\x01\x02" + struct.pack("<H", 20) + head + struct.pack("<HHHII", 0, 0, 0, attr, off) + name)
        n = len(idx)
        out.write(b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, n, n, out.tell() - at, at, 0))
        return out.getvalue()
