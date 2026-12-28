"""Stdio MCP server for DeepSeek Harness. JSON-RPC, Content-Length framing.

Does not import DeepSeek Harness source. Tools talk to deck-engine on this
computer only. No shell. No keys in responses.
"""
from __future__ import annotations

import json
import socket
import sys
from typing import Any

PROTOCOL = "2024-11-05"
SERVER = {"name": "deck-engine", "version": "0.1.0"}
HOST, PORT = "127.0.0.1", 8795

TOOLS = [
    {"name": "deck_catalog", "description": "Packs, layouts and chart kinds this Deck Engine install can draw.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "deck_check", "description": "Validate a deck spec JSON object. Returns ok and errors.",
     "inputSchema": {"type": "object", "required": ["spec"],
                     "properties": {"spec": {"type": "object"}}}},
    {"name": "deck_compose", "description": "Lay out evidence as a deck spec with no model (the floor).",
     "inputSchema": {"type": "object", "required": ["evidence"],
                     "properties": {"evidence": {"type": "object"}}}},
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
        return _result(req_id, {
            "protocolVersion": PROTOCOL,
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


def _read_message(stdin) -> dict | None:
    header = b""
    while b"\r\n\r\n" not in header:
        ch = stdin.read(1)
        if not ch:
            return None
        header += ch
        if len(header) > 4096:
            return None
    n = 0
    for ln in header.decode("ascii", errors="replace").split("\r\n"):
        if ln.lower().startswith("content-length:"):
            try:
                n = int(ln.split(":", 1)[1].strip())
            except ValueError:
                return None
    if n <= 0 or n > 4_000_000:
        return None
    body = stdin.read(n)
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        return None


def _write_message(stdout, msg: dict) -> None:
    raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    stdout.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
    stdout.flush()


def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    while True:
        msg = _read_message(stdin)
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
