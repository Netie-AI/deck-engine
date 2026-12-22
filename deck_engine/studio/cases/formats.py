"""Whatever a colleague drops: one file in, the files the reader understands out. Nothing is refused without saying what to do.

zip, eml, msg       opened, each file inside is taken on its own
doc xls ppt, WPS (wps et dps), OpenDocument, rtf, xlsb, vsd    saved as today's format by the Office on this computer, else LibreOffice;
                    xls also without any Office (cells only)
heic, svg, tif      become ordinary pictures
no or wrong ending  the content decides
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

NATIVE = {".docx", ".xlsx", ".pptx", ".pdf", ".csv", ".txt", ".md", ".html", ".htm", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
TEXT = {".json", ".xml", ".log", ".yaml", ".yml", ".tsv", ".ini", ".sql", ".mermaid"}
TWIN = {".docm": ".docx", ".dotx": ".docx", ".dotm": ".docx", ".xlsm": ".xlsx", ".xltx": ".xlsx", ".xltm": ".xlsx", ".pptm": ".pptx", ".ppsx": ".pptx", ".ppsm": ".pptx", ".potx": ".pptx", ".potm": ".pptx"}
OLD = {".doc": ".docx", ".wps": ".docx", ".rtf": ".docx", ".odt": ".docx", ".xls": ".xlsx", ".xlsb": ".xlsx", ".et": ".xlsx", ".ods": ".xlsx", ".ppt": ".pptx", ".pps": ".pptx", ".dps": ".pptx", ".odp": ".pptx", ".vsd": ".pdf", ".vsdx": ".pdf"}
HOW = {".rar": "先解压，再把里面的文件放进来", ".7z": "先解压，再把里面的文件放进来", ".dwg": "在 CAD 里导出 PDF 再放进来", ".dxf": "在 CAD 里导出 PDF 再放进来", ".mpp": "在 Project 里另存为 Excel 或 PDF",
       ".xmind": "导出图片或 PDF 再放进来", ".one": "导出 PDF 再放进来", ".mp4": "视频和录音不读，请放文字纪要", ".mp3": "视频和录音不读，请放文字纪要", ".m4a": "视频和录音不读，请放文字纪要", ".wav": "视频和录音不读，请放文字纪要"}
ALL = sorted(NATIVE | TEXT | set(TWIN) | set(OLD) | {".zip", ".eml", ".msg", ".heic", ".heif", ".svg"})
MAX_FILES, MAX_BYTES, MAX_DEPTH = 200, 1_000_000_000, 3


class FormatError(ValueError):
    pass


def sniff(blob: bytes) -> str:
    """The ending the content deserves."""
    h = blob[:16]
    if h.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                n = set(z.namelist())
        except zipfile.BadZipFile:
            return ""
        for part, e in (("word/document.xml", ".docx"), ("xl/workbook.xml", ".xlsx"), ("xl/workbook.bin", ".xlsb"), ("ppt/presentation.xml", ".pptx"), ("visio/document.xml", ".vsdx")):
            if part in n:
                return e
        if "mimetype" in n:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                m = z.read("mimetype").decode("ascii", "ignore")
            return next((e for k, e in (("text", ".odt"), ("spreadsheet", ".ods"), ("presentation", ".odp")) if k in m.split(".")[-1]), ".zip")
        return ".zip"
    for sig, e in ((b"%PDF", ".pdf"), (b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF8", ".gif"), (b"BM", ".bmp"), (b"II*\0", ".tif"), (b"MM\0*", ".tif"), (b"{\\rtf", ".rtf"), (b"Rar!", ".rar"), (b"7z\xbc\xaf", ".7z")):
        if h.startswith(sig):
            return e
    if h[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return ".webp"
    if h[4:8] == b"ftyp" and blob[8:12] in (b"heic", b"heix", b"mif1", b"hevc", b"heim", b"msf1"):
        return ".heic"
    if h.startswith(b"\xd0\xcf\x11\xe0"):
        return _ole_kind(blob)
    t = _text(blob)
    if t is None:
        return ""
    s = t.lstrip()[:400].lower()
    return ".svg" if "<svg" in s else ".html" if s.startswith(("<!doctype html", "<html")) else ".eml" if re.match(r"(?s)((received|from|to|subject|date|mime-version|return-path|message-id): .*\n){2}", s + "\n") else ".txt"


def _ole_kind(blob: bytes) -> str:
    import olefile
    try:
        with olefile.OleFileIO(io.BytesIO(blob)) as o:
            names = {"/".join(x).lower() for x in o.listdir()}
    except Exception:
        return ""
    if "encryptedpackage" in names:
        raise FormatError("文件有密码。请在 Office 里去掉密码，另存一份再放")
    for part, e in (("worddocument", ".doc"), ("workbook", ".xls"), ("book", ".xls"), ("powerpoint document", ".ppt"), ("visiodocument", ".vsd"), ("__properties_version1.0", ".msg")):
        if part in names:
            return e
    return ""


def _text(blob: bytes) -> str | None:
    if blob[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return blob.decode("utf-16", "ignore")
    if b"\0" in blob[:4000]:
        return None
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def expand(name: str, blob: bytes, depth: int = 0) -> list[tuple[str, bytes]]:
    """[(name, bytes)] in formats the reader opens. Raises FormatError with the next step in plain words."""
    p = Path(name)
    given = name
    ext = p.suffix.lower()
    if not blob:
        raise FormatError(f"{p.name}：文件是空的")
    real = sniff(blob)
    if ext in HOW or real in HOW:
        raise FormatError(f"{p.name}：{HOW.get(real) or HOW[ext]}")
    if real in (".txt", "") and ext in (".docx", ".xlsx", ".pptx", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic"):
        raise FormatError(f"{p.name}：文件坏了或没有传完，打不开。请重新保存一份再放")
    # the content wins over the ending, except where one content has several meanings (a WPS file is an old Office file)
    if real and real != ext and not (real == ".txt" and (ext in TEXT | {".csv", ".md", ".html", ".htm", ".eml", ".txt"})) and TWIN.get(ext) != real and not (ext in OLD and OLD[ext] == OLD.get(real)) \
            and not (ext in (".jpg", ".jpeg") and real == ".jpg") and not (ext in (".tif", ".tiff") and real == ".tif") and not (ext == ".heif" and real == ".heic") and not (ext in (".htm", ".html") and real == ".html"):
        ext, p = real, Path(p.name if not ext or ext not in ALL else p.stem).with_suffix("")
        p = Path(p.name + real)
        name = p.name
    if ext == ".txt" and Path(given).suffix.lower() in (".xls", ".et") and "\t" in (_text(blob) or ""):      # many systems export a text table and call it .xls
        ext, p = ".tsv", Path(Path(given).stem + ".tsv")
    if ext in TWIN:
        return [(p.stem + TWIN[ext], _plain_twin(blob, TWIN[ext]))]
    if ext == ".zip":
        return _zip(p, blob, depth)
    if ext == ".eml":
        return _eml(p, blob, depth)
    if ext == ".msg":
        return _msg(p, blob, depth)
    if ext in (".heic", ".heif", ".gif", ".svg"):
        return [(p.stem + ".png" if ext != ".heic" and ext != ".heif" else p.stem + ".jpg", _picture(p.name, ext, blob))]
    if ext in OLD:
        return [(p.stem + OLD[ext], convert(p.name, blob, OLD[ext]))]
    if ext in TEXT:
        t = _text(blob)
        if t is None:
            raise FormatError(f"{p.name}：读不出文字")
        return [(p.stem + (".csv" if ext == ".tsv" else ".txt"), (_csv(t) if ext == ".tsv" else t).encode())]
    if ext in NATIVE:
        if ext in (".txt", ".csv", ".md"):
            t = _text(blob)
            if t is None:
                raise FormatError(f"{p.name}：读不出文字")
            blob = t.encode()
        return [(p.name, blob)]
    raise FormatError(f"{p.name}：这种文件打不开。请另存为 PDF、Word、Excel 或图片再放")


def _csv(t: str) -> str:
    import csv
    o = io.StringIO()
    csv.writer(o).writerows(csv.reader(io.StringIO(t), delimiter="\t"))
    return o.getvalue()


def _plain_twin(blob: bytes, to: str) -> bytes:
    """A macro file or template is the ordinary file under another content type. The macros are left out."""
    main = {".docx": "wordprocessingml.document.main+xml", ".xlsx": "spreadsheetml.sheet.main+xml", ".pptx": "presentationml.presentation.main+xml"}[to]
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        for i in z.infolist():
            d = z.read(i)
            if i.filename.endswith("vbaProject.bin") or "vbaData" in i.filename:
                continue
            if i.filename == "[Content_Types].xml":
                t = d.decode("utf-8")
                t = re.sub(r'application/vnd\.(?:ms-(?:word|excel|powerpoint)\.[A-Za-z]+\.macroEnabled(?:Template)?\.main\+xml|ms-(?:word|excel|powerpoint)\.[A-Za-z]+\.macroEnabled\.12|openxmlformats-officedocument\.(?:wordprocessingml\.template|spreadsheetml\.template|presentationml\.(?:template|slideshow))\.main\+xml|ms-[a-z]+\.(?:document|template|sheet|presentation|slideshow)\.macroEnabled(?:Template)?\.main\+xml)', "application/vnd.openxmlformats-officedocument." + main, t)
                t = re.sub(r'<(?:Default|Override)[^>]*vba[^>]*/>', "", t, flags=re.I)
                d = t.encode()
            elif i.filename.endswith(".rels"):
                d = re.sub(rb'<Relationship [^>]*vbaProject[^>]*/>', b"", d)
            w.writestr(i.filename, d)
    return out.getvalue()


def _zip(p: Path, blob: bytes, depth: int) -> list[tuple[str, bytes]]:
    if depth >= MAX_DEPTH:
        raise FormatError(f"{p.name}：压缩包套了太多层，请解压后再放")
    out, bad = [], []
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise FormatError(f"{p.name}：压缩包坏了") from None
    with z:
        inside = [i for i in z.infolist() if not i.is_dir() and not re.search(r"(^|/)(__MACOSX|\.|~\$|Thumbs\.db|desktop\.ini)", i.filename)]
        if len(inside) > MAX_FILES or sum(i.file_size for i in inside) > MAX_BYTES:
            raise FormatError(f"{p.name}：压缩包太大（最多 {MAX_FILES} 个文件、1 GB），请分几次放")
        for i in inside:
            n = i.filename
            if not i.flag_bits & 0x800 or re.search(r"[\u2500-\u259f]", n):             # Windows zips carry Chinese names in GBK
                try:
                    n = n.encode("cp437").decode("gb18030")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
            try:
                out += expand(Path(n).name, z.read(i), depth + 1)
            except RuntimeError:
                raise FormatError(f"{p.name}：压缩包有密码，请解压后再放") from None
            except FormatError as e:
                bad.append(str(e))
    return _unique(out) + ([("__skipped__", "\n".join(bad).encode())] if bad else [])


def _unique(files: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    seen: dict[str, bytes] = {}
    for n, b in files:
        if n == "__skipped__":
            seen[n] = seen[n] + b"\n" + b if n in seen else b
            continue
        q, i = n, 2
        while q in seen and seen[q] != b:
            q, i = f"{Path(n).stem} ({i}){Path(n).suffix}", i + 1
        seen[q] = b
    return list(seen.items())


def _more(parts: list[tuple[str, bytes]], depth: int) -> list[tuple[str, bytes]]:
    out, bad = [], []
    for n, b in parts:
        if len(b) < 6000 and Path(n).suffix.lower() in (".png", ".jpg", ".gif") and re.match(r"image\d+|logo|icon|outlook", n, re.I):
            continue                    # the logo in a signature
        try:
            out += expand(n, b, depth + 1)
        except FormatError as e:
            bad.append(str(e))
    return out + ([("__skipped__", "\n".join(bad).encode())] if bad else [])


def _eml(p: Path, blob: bytes, depth: int):
    import email
    from email import policy
    m = email.message_from_bytes(blob, policy=policy.default)
    files = [(a.get_filename() or "附件", a.get_payload(decode=True) or b"") for a in m.iter_attachments() if a.get_payload(decode=True)]
    return _unique([(p.name, blob)] + _more(files, depth))


def _msg(p: Path, blob: bytes, depth: int):
    import olefile
    with olefile.OleFileIO(io.BytesIO(blob)) as o:
        def prop(path: list[str], tag: str) -> str:
            for typ, enc in (("001F", "utf-16-le"), ("001E", "gb18030")):
                s = path + [f"__substg1.0_{tag}{typ}"]
                if o.exists(s):
                    return o.openstream(s).read().decode(enc, "ignore").rstrip("\0")
            return ""
        from email.message import EmailMessage
        m = EmailMessage()
        for key, tag in (("Subject", "0037"), ("From", "0C1A"), ("To", "0E04")):
            v = re.sub(r"[\r\n<>\0]+", " ", prop([], tag)).strip()
            if v:
                m["Subject" if key == "Subject" else "X-" + key] = v
        m.set_content(prop([], "1000") or " ")
        files = []
        for d in sorted({x[0] for x in o.listdir() if x[0].startswith("__attach")}):
            s = [d, "__substg1.0_37010102"]
            if o.exists(s):
                files.append((prop([d], "3707") or prop([d], "3704") or "附件", o.openstream(s).read()))
    return _unique([(p.stem + ".eml", m.as_bytes())] + _more(files, depth))


def _picture(name: str, ext: str, blob: bytes) -> bytes:
    from PIL import Image, ImageOps
    if ext == ".svg":
        return convert(name, blob, ".png")
    try:
        if ext in (".heic", ".heif"):
            import pillow_heif
            pillow_heif.register_heif_opener()
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(blob)))
        b = io.BytesIO()
        im.convert("RGB").save(b, "JPEG" if ext in (".heic", ".heif") else "PNG", quality=90)
        return b.getvalue()
    except Exception as e:
        raise FormatError(f"{name}：图片打不开（{type(e).__name__}），请另存为 JPG") from e


# ------------------------------------------------------------------ old formats

PS = r"""param([string]$src,[string]$out,[string]$app)
$ErrorActionPreference='Stop'
if ($app -eq 'word') { $a=New-Object -ComObject Word.Application; try { $a.Visible=$false; $a.DisplayAlerts=0; $a.AutomationSecurity=3; $d=$a.Documents.Open($src,$false,$true,$false); $f=12; if ($out -like "*.pdf") { $f=17 }; $d.SaveAs2($out,$f); $d.Close($false) } finally { $a.Quit() } }
if ($app -eq 'excel') { $a=New-Object -ComObject Excel.Application; try { $a.Visible=$false; $a.DisplayAlerts=$false; $a.AutomationSecurity=3; $d=$a.Workbooks.Open($src,0,$true); $d.SaveAs($out,51); $d.Close($false) } finally { $a.Quit() } }
if ($app -eq 'ppt') { $a=New-Object -ComObject PowerPoint.Application; try { $a.AutomationSecurity=3; $d=$a.Presentations.Open($src,-1,0,0); $d.SaveAs($out,24); $d.Close() } finally { if ($a.Presentations.Count -eq 0) { $a.Quit() } } }
"""


def _office(src: Path, out: Path) -> bool:
    """The Office on this Windows computer saves the file in today's format. Macros are switched off."""
    app = {".docx": "word", ".xlsx": "excel", ".pptx": "ppt"}.get(out.suffix) or ("word" if src.suffix.startswith(".doc") else None)
    if os.name != "nt" or not app or not shutil.which("powershell"):
        return False
    ps = src.parent / "save.ps1"
    ps.write_text(PS, "ascii")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps), "-src", str(src), "-out", str(out), "-app", app], capture_output=True, timeout=240)
        return r.returncode == 0 and out.is_file()
    except (OSError, subprocess.TimeoutExpired):
        return False


def _libre(src: Path, out: Path) -> bool:
    from ...learn import _soffice
    exe = _soffice()
    if not exe:
        return False
    try:
        r = subprocess.run([exe, f"-env:UserInstallation={(src.parent / 'lo').resolve().as_uri()}", "--headless", "--convert-to", out.suffix[1:], "--outdir", str(out.parent), str(src)], capture_output=True, timeout=240)
        return r.returncode == 0 and out.is_file()
    except (OSError, subprocess.TimeoutExpired):
        return False


def _xls_cells(blob: bytes) -> bytes | None:
    """An old .xls without any Office here: its cells, in a new workbook."""
    try:
        import xlrd
        from openpyxl import Workbook
        b = xlrd.open_workbook(file_contents=blob)
        wb = Workbook()
        wb.remove(wb.active)
        for s in b.sheets():
            ws = wb.create_sheet(s.name[:31])
            for r in range(s.nrows):
                ws.append([xlrd.xldate_as_datetime(c.value, b.datemode) if c.ctype == 3 else (c.value if c.ctype in (1, 2) else None) for c in s.row(r)])
        o = io.BytesIO()
        wb.save(o)
        return o.getvalue()
    except Exception:
        return None


def convert(name: str, blob: bytes, to: str) -> bytes:
    ext = Path(name).suffix.lower()
    with tempfile.TemporaryDirectory(prefix="nd-") as t:
        src, out = Path(t) / ("in" + ext), Path(t) / "o" / ("in" + to)
        out.parent.mkdir()
        src.write_bytes(blob)
        if _office(src, out) or _libre(src, out):
            return out.read_bytes()
    if ext in (".xls", ".et"):
        b = _xls_cells(blob)
        if b:
            return b
    new = {".docx": "docx", ".xlsx": "xlsx", ".pptx": "pptx", ".pdf": "PDF", ".png": "PNG"}[to]
    raise FormatError(f"{Path(name).name}：旧格式，这台电脑没有能打开它的 Office。请打开后另存为 {new} 再放")
