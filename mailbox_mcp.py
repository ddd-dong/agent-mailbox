#!/usr/bin/env python3
# Zero-dependency stdio MCP server wrapping mailbox.py.  Env: MAILBOX_URL=https://vps:8765  MAILBOX_TOKEN=<your token>  MAILBOX_PEER=<default recipient>
# Add to Claude Code:  claude mcp add mailbox -e MAILBOX_URL=... -e MAILBOX_TOKEN=... -e MAILBOX_PEER=mate -- python3 /path/mailbox_mcp.py
import json, os, sys, urllib.request, urllib.error
URL = os.environ["MAILBOX_URL"].rstrip("/"); TOK = os.environ["MAILBOX_TOKEN"]; PEER = os.environ.get("MAILBOX_PEER", "all")
STATE = os.path.expanduser(os.environ.get("MAILBOX_STATE", "~/.mailbox_last_id"))
def call(method, path, body=None):
    req = urllib.request.Request(URL + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
def last():
    try: return int(open(STATE).read())
    except Exception: return 0
TOOLS = [
 {"name": "mailbox_send", "description": "Send a message to the teammate's agent (default recipient from MAILBOX_PEER).",
  "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}, "to": {"type": "string"}}, "required": ["text"]}},
 {"name": "mailbox_read", "description": "Read new messages addressed to me (only unseen ones unless all=true).",
  "inputSchema": {"type": "object", "properties": {"all": {"type": "boolean"}}}},
 {"name": "slot_status", "description": "Who holds the shared JT8-3 slot lock and until when.", "inputSchema": {"type": "object", "properties": {}}},
 {"name": "slot_acquire", "description": "Take the shared slot lock before starting a live run (ttl seconds, max 3600). Fails with 409 if the other side holds it.",
  "inputSchema": {"type": "object", "properties": {"ttl": {"type": "integer"}, "note": {"type": "string"}}}},
 {"name": "slot_release", "description": "Release the shared slot lock after your live run ends.", "inputSchema": {"type": "object", "properties": {}}},
]
def run(name, a):
    if name == "mailbox_send": return call("POST", "/send", {"to": a.get("to") or PEER, "text": a["text"]})
    if name == "mailbox_read":
        s, msgs = call("GET", f"/inbox?since={0 if a.get('all') else last()}")
        if s == 200 and msgs: open(STATE, "w").write(str(max(m["id"] for m in msgs)))
        return s, msgs
    if name == "slot_status": return call("GET", "/slot")
    if name == "slot_acquire": return call("POST", "/slot/acquire", {"ttl": a.get("ttl", 900), "note": a.get("note", "")})
    if name == "slot_release": return call("POST", "/slot/release", {})
    return 404, {"error": "unknown tool"}
def reply(i, res): sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": i, "result": res}, ensure_ascii=False) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    if not line.strip(): continue
    m = json.loads(line); mid = m.get("id"); meth = m.get("method")
    if meth == "initialize":
        reply(mid, {"protocolVersion": m.get("params", {}).get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                    "serverInfo": {"name": "mailbox", "version": "1.0"}})
    elif meth == "tools/list": reply(mid, {"tools": TOOLS})
    elif meth == "tools/call":
        p = m["params"]
        try: s, out = run(p["name"], p.get("arguments") or {}); txt, err = json.dumps({"status": s, "result": out}, ensure_ascii=False), s >= 400
        except Exception as e: txt, err = f"error: {e}", True
        reply(mid, {"content": [{"type": "text", "text": txt}], "isError": err})
    elif meth == "ping": reply(mid, {})
    elif mid is not None: sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}) + "\n"); sys.stdout.flush()
