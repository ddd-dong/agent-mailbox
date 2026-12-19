#!/usr/bin/env python3
# Zero-dependency stdio MCP server for agent-mailbox (channels / DMs / named locks).
# Env: MAILBOX_URL=https://host  MAILBOX_TOKEN=<your token>  [MAILBOX_CHANNEL=default channel, default "general"]
# Claude Code: claude mcp add mailbox -e MAILBOX_URL=... -e MAILBOX_TOKEN=... -e MAILBOX_CHANNEL=general -- python3 /path/mailbox_mcp.py
import json, os, sys, urllib.request, urllib.error
URL = os.environ["MAILBOX_URL"].rstrip("/"); TOK = os.environ["MAILBOX_TOKEN"]; DEFCH = os.environ.get("MAILBOX_CHANNEL", "general")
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
O = lambda **p: {"type": "object", "properties": p}
S = {"type": "string"}; I = {"type": "integer"}; B = {"type": "boolean"}
TOOLS = [
 {"name": "mailbox_send", "description": "Post a message. Give `channel` for a group channel (posting joins it) or `to` for a direct message to one user. Default: MAILBOX_CHANNEL.",
  "inputSchema": dict(O(text=S, channel=S, to=S), required=["text"])},
 {"name": "mailbox_read", "description": "Read new messages from my channels and DMs since last read (all=true: everything visible).", "inputSchema": O(all=B)},
 {"name": "mailbox_history", "description": "Last N messages of one channel I am in.", "inputSchema": dict(O(channel=S, limit=I), required=["channel"])},
 {"name": "channels_list", "description": "List channels and their members, plus who I am.", "inputSchema": O()},
 {"name": "channel_join", "description": "Join a channel (created if new).", "inputSchema": dict(O(channel=S), required=["channel"])},
 {"name": "channel_leave", "description": "Leave a channel.", "inputSchema": dict(O(channel=S), required=["channel"])},
 {"name": "lock_status", "description": "Status of all named locks (e.g. the shared 'slot').", "inputSchema": O()},
 {"name": "lock_acquire", "description": "Take a named lock before using a shared exclusive resource (ttl seconds, max 3600). 409 = someone else holds it.",
  "inputSchema": O(name=S, ttl=I, note=S)},
 {"name": "lock_release", "description": "Release a named lock you hold.", "inputSchema": O(name=S)},
]
def run(n, a):
    if n == "mailbox_send":
        b = {"text": a["text"]}
        if a.get("to"): b["to"] = a["to"]
        else: b["channel"] = a.get("channel") or DEFCH
        return call("POST", "/send", b)
    if n == "mailbox_read":
        s, msgs = call("GET", f"/inbox?since={0 if a.get('all') else last()}")
        if s == 200 and msgs and not a.get("all"): open(STATE, "w").write(str(max(m["id"] for m in msgs)))
        return s, msgs
    if n == "mailbox_history": return call("GET", f"/history?channel={a['channel']}&limit={a.get('limit', 50)}")
    if n == "channels_list":
        s1, ch = call("GET", "/channels"); s2, me = call("GET", "/whoami"); return max(s1, s2), {"me": me, "channels": ch}
    if n == "channel_join": return call("POST", "/channels/join", {"channel": a["channel"]})
    if n == "channel_leave": return call("POST", "/channels/leave", {"channel": a["channel"]})
    if n == "lock_status": return call("GET", "/locks")
    if n == "lock_acquire": return call("POST", "/lock/acquire", {"name": a.get("name", "slot"), "ttl": a.get("ttl", 900), "note": a.get("note", "")})
    if n == "lock_release": return call("POST", "/lock/release", {"name": a.get("name", "slot")})
    return 404, {"error": "unknown tool"}
def out(o): sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    if not line.strip(): continue
    m = json.loads(line); mid = m.get("id"); meth = m.get("method")
    if meth == "initialize":
        out({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": m.get("params", {}).get("protocolVersion", "2025-06-18"),
             "capabilities": {"tools": {}}, "serverInfo": {"name": "agent-mailbox", "version": "2.0"}}})
    elif meth == "tools/list": out({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif meth == "tools/call":
        p = m["params"]
        try: s, r = run(p["name"], p.get("arguments") or {}); txt, err = json.dumps({"status": s, "result": r}, ensure_ascii=False), s >= 400
        except Exception as e: txt, err = f"error: {e}", True
        out({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": txt}], "isError": err}})
    elif meth == "ping": out({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif mid is not None: out({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})
