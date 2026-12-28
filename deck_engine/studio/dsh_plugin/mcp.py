"""Stdio MCP server for DeepSeek Harness.

MCP stdio is newline-delimited JSON-RPC (one JSON object per line, no
Content-Length). DSH 0.2.2-rc.5 uses @modelcontextprotocol/sdk StdioClientTransport.

Does not import DeepSeek Harness source. Tools talk to deck-engine on this
computer only. No shell. No keys in responses.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path
from typing import Any

PROTOCOL = "2024-11-05"
SUPPORTED = ("2024-11-05", "2025-03-26", "2025-11-25")
SERVER = {"name": "deck-engine", "version": "0.1.0"}
HOST, PORT = "127.0.0.1", 8795
MAX_LINE = 4_000_000

TOOLS = [
    {"name": "deck_catalog", "description": "Packs, layouts and chart kinds this Deck Engine install can draw.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "deck_check", "description": "Validate a deck spec JSON object. Returns ok and errors.",
     "inputSchema": {"type": "object", "required": ["spec"],
                     "properties": {"spec": {"type": "object"}}}},
    {"name": "deck_compose", "description": "Lay out evidence as a deck spec with no model (the floor).",
     "inputSchema": {"type": "object", "required": ["evidence"],
                     "properties": {"evidence": {"type": "object"}}}},
    {"name": "deck_build",
     "description": "Make a real deck from a request and optional files. Reuses the Studio write loop. Returns the PPTX path.",
     "inputSchema": {"type": "object", "required": ["request"],
                     "properties": {
                         "request": {"type": "string"},
                         "files": {"type": "array", "items": {
                             "type": "object",
                             "properties": {"name": {"type": "string"}, "text": {"type": "string"}}}},
                         "pack": {"type": "string"},
                         "lang": {"type": "string"},
                         "out": {"type": "string"}}}},
    {"name": "deck_edit",
     "description": "Change one existing deck spec and write a new PPTX. Reuses Studio revise. Returns the PPTX path.",
     "inputSchema": {"type": "object", "required": ["spec", "instruction"],
                     "properties": {
                         "spec": {"type": "object"},
                         "instruction": {"type": "string"},
                         "slide": {"type": "integer"},
                         "pack": {"type": "string"},
                         "lang": {"type": "string"},
                         "out": {"type": "string"}}}},
    {"name": "studio_status", "description": "Whether local Deck Studio is listening on 127.0.0.1:8795.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "dropconvert_status", "description": "Whether local DropConvert is up (optional source).",
     "inputSchema": {"type": "object", "properties": {}}},
]


def _result(req_id, result=None, error=None) -> dict:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        msg["error"] = error
    else:
        msg["result"] = result
    return msg


def _text(obj) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(obj, ensure_ascii=False)}]}


def _safe_name(name: str, i: int) -> str:
    n = Path(str(name or f"file{i}.txt")).name
    if not n or n in (".", "..") or "/" in n or "\\" in n:
        return f"file{i}.txt"
    return n[:80]


def _workdir(out: str | None) -> Path:
    raw = (out or os.environ.get("DECK_ENGINE_OUT") or "").strip()
    if raw:
        d = Path(raw).expanduser()
        d.mkdir(parents=True, exist_ok=True)
        return d
    d = Path(tempfile.mkdtemp(prefix="deck-engine-mcp-"))
    return d


def _render_pptx(spec: dict, dest: Path) -> Path:
    from deck_engine import engine
    dest.mkdir(parents=True, exist_ok=True)
    engine.render(spec, formats=("pptx",), out_dir=dest)
    pptx = next(dest.glob("*.pptx"), None)
    if pptx is None:
        raise RuntimeError("no pptx written")
    return pptx


def _files(args: dict) -> list[tuple[str, str]]:
    out = []
    for i, f in enumerate(args.get("files") or []):
        if not isinstance(f, dict):
            continue
        name = _safe_name(str(f.get("name") or ""), i)
        text = str(f.get("text") or "")
        if text.strip():
            out.append((name, text[:8000]))
    return out


def _build_deck(args: dict) -> dict:
    request = str(args.get("request") or "").strip()
    if not request:
        return {"ok": False, "errors": ["request is required"], "path": ""}
    dest = _workdir(args.get("out") if isinstance(args.get("out"), str) else None)
    store = dest / "store"
    store.mkdir(parents=True, exist_ok=True)
    from deck_engine.studio.work import desk
    rec = desk.make_deck(
        store, request, _files(args),
        lang=str(args.get("lang") or "en"),
        pack=str(args.get("pack") or ""),
    )
    if rec.get("path"):
        target = dest / Path(rec["path"]).name
        try:
            shutil.copy2(rec["path"], target)
            rec = {**rec, "path": str(target)}
        except OSError:
            pass
    if rec.get("spec"):
        try:
            spec_txt = Path(rec["spec"]).read_text(encoding="utf-8")
            (dest / "spec.json").write_text(spec_txt, encoding="utf-8")
            rec = {**rec, "spec": str(dest / "spec.json")}
        except OSError:
            pass
    return rec


def _edit_deck(args: dict) -> dict:
    spec = args.get("spec")
    instruction = str(args.get("instruction") or "").strip()
    if not isinstance(spec, dict):
        return {"ok": False, "errors": ["spec must be an object"], "path": ""}
    if not instruction:
        return {"ok": False, "errors": ["instruction is required"], "path": ""}
    dest = _workdir(args.get("out") if isinstance(args.get("out"), str) else None)
    store = dest / "store"
    store.mkdir(parents=True, exist_ok=True)
    slide = args.get("slide")
    if slide is not None:
        try:
            slide = int(slide)
        except (TypeError, ValueError):
            slide = None
    from deck_engine.studio.work import desk
    rec = desk.edit_deck(
        store, spec, instruction,
        lang=str(args.get("lang") or spec.get("lang") or "en"),
        slide=slide,
        pack=str(args.get("pack") or (spec.get("style") or {}).get("pack") or ""),
    )
    if rec.get("path"):
        target = dest / Path(rec["path"]).name
        try:
            shutil.copy2(rec["path"], target)
            rec = {**rec, "path": str(target)}
        except OSError:
            pass
    if rec.get("spec"):
        try:
            (dest / "spec.json").write_text(Path(rec["spec"]).read_text(encoding="utf-8"), encoding="utf-8")
            rec = {**rec, "spec": str(dest / "spec.json")}
        except OSError:
            pass
    return rec


def call_tool(name: str, arguments: dict | None) -> dict:
    args = arguments if isinstance(arguments, dict) else {}
    if name == "deck_catalog":
        from deck_engine.style import list_packs
        from deck_engine import layouts, charts
        return _text({"packs": list_packs(), "layouts": layouts.CONTENT, "charts": charts.KINDS})
    if name == "deck_check":
        spec = args.get("spec")
        if not isinstance(spec, dict):
            return _text({"ok": False, "errors": ["spec must be an object"]})
        from deck_engine import schema
        errs = schema.validate(spec)
        return _text({"ok": not errs, "errors": errs or []})
    if name == "deck_compose":
        ev = args.get("evidence")
        if not isinstance(ev, dict):
            return _text({"ok": False, "errors": ["evidence must be an object"]})
        from deck_engine import compose
        spec, notes = compose.compose(ev)
        return _text({"ok": True, "spec": spec, "notes": notes})
    if name == "deck_build":
        return _text(_build_deck(args))
    if name == "deck_edit":
        return _text(_edit_deck(args))
    if name == "studio_status":
        sock = socket.socket()
        sock.settimeout(0.3)
        try:
            sock.connect((HOST, PORT))
            up = True
        except OSError:
            up = False
        finally:
            sock.close()
        return _text({"up": up, "url": f"http://{HOST}:{PORT}/"})
    if name == "dropconvert_status":
        from deck_engine.dc_source import probe
        return _text(probe())
    return {"content": [{"type": "text", "text": f"unknown tool {name}"}], "isError": True}


def handle(msg: dict) -> dict | None:
    """One JSON-RPC request. Notifications return None."""
    if not isinstance(msg, dict):
        return _result(None, error={"code": -32600, "message": "invalid request"})
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    if method == "initialize":
        want = str(params.get("protocolVersion") or PROTOCOL)
        return _result(req_id, {
            "protocolVersion": want if want in SUPPORTED else PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER,
        })
    if method == "notifications/initialized" or method == "initialized":
        return None
    if method == "tools/list":
        return _result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        name = str(params.get("name") or "")
        try:
            return _result(req_id, call_tool(name, params.get("arguments")))
        except Exception as e:  # noqa: BLE001  (tool error, message only)
            return _result(req_id, {"content": [{"type": "text", "text": str(e)[:400]}], "isError": True})
    if method == "ping":
        return _result(req_id, {})
    if req_id is None:
        return None
    return _result(req_id, error={"code": -32601, "message": f"unknown method {method}"})


def _read_message(stdin) -> tuple[dict | None, dict | None]:
    """(msg, parse_error). Both None is EOF. A parse error keeps the server running."""
    while True:
        line = stdin.readline()
        if not line:
            return None, None
        if isinstance(line, str):
            raw = line.encode("utf-8")
        else:
            raw = line
        if len(raw) > MAX_LINE:
            return None, {"jsonrpc": "2.0", "id": None,
                          "error": {"code": -32700, "message": "parse error"}}
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            continue
        try:
            obj = json.loads(text)
        except ValueError:
            return None, {"jsonrpc": "2.0", "id": None,
                          "error": {"code": -32700, "message": "parse error"}}
        if not isinstance(obj, dict):
            return None, {"jsonrpc": "2.0", "id": None,
                          "error": {"code": -32600, "message": "invalid request"}}
        return obj, None


def _write_message(stdout, msg: dict) -> None:
    raw = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
    stdout.write(raw)
    stdout.flush()


def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    while True:
        msg, err = _read_message(stdin)
        if err is not None:
            _write_message(stdout, err)
            continue
        if msg is None:
            return
        reply = handle(msg)
        if reply is not None:
            _write_message(stdout, reply)


def main(argv=None) -> int:
    serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
