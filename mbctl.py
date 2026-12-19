#!/usr/bin/env python3
# agent-mailbox CLI.  Env: MAILBOX_URL, MAILBOX_TOKEN, [MAILBOX_CHANNEL]
#   mbctl.py send "text" [#channel|@user]     mbctl.py read [--all]     mbctl.py watch
#   mbctl.py history #channel [N]             mbctl.py channels         mbctl.py join|leave #channel
#   mbctl.py locks                            mbctl.py acquire [name] [ttl] [note]     mbctl.py release [name]
import json, os, sys, time, urllib.request, urllib.error
URL = os.environ["MAILBOX_URL"].rstrip("/"); TOK = os.environ["MAILBOX_TOKEN"]; DEFCH = os.environ.get("MAILBOX_CHANNEL", "general")
STATE = os.path.expanduser(os.environ.get("MAILBOX_STATE", "~/.mailbox_last_id"))
def call(m, p, b=None):
    r = urllib.request.Request(URL + p, method=m, data=None if b is None else json.dumps(b).encode(), headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=15) as x: return x.status, json.load(x)
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
def last():
    try: return int(open(STATE).read())
    except Exception: return 0
def read(allm=False):
    s, msgs = call("GET", f"/inbox?since={0 if allm else last()}")
    if s == 200 and msgs and not allm: open(STATE, "w").write(str(max(m["id"] for m in msgs)))
    return s, msgs
def fmt(m): return f"[{m['id']}] {time.strftime('%H:%M:%S', time.localtime(m['ts']))} " + (f"#{m['channel']}" if m.get("channel") else f"@{m['from']}->{m['to']}") + f" {m['from']}: {m['text']}"
a = sys.argv[1:] or ["read"]; c = a[0]; arg = lambda i, d=None: a[i] if len(a) > i else d
if c == "send":
    t = arg(2, "#" + DEFCH); print(call("POST", "/send", {"text": a[1], **({"to": t[1:]} if t.startswith("@") else {"channel": t.lstrip("#")})}))
elif c == "read":
    s, ms = read("--all" in a); [print(fmt(m)) for m in ms] if s == 200 else print(s, ms)
elif c == "watch":
    while True:
        s, ms = read()
        for m in ms if s == 200 else []: print(fmt(m), flush=True)
        time.sleep(10)
elif c == "history":
    s, ms = call("GET", f"/history?channel={arg(1, DEFCH).lstrip('#')}&limit={arg(2, 50)}"); [print(fmt(m)) for m in ms] if s == 200 else print(s, ms)
elif c == "channels": print(json.dumps(call("GET", "/channels")[1], ensure_ascii=False, indent=1))
elif c in ("join", "leave"): print(call("POST", f"/channels/{c}", {"channel": arg(1).lstrip("#")}))
elif c == "locks": print(call("GET", "/locks"))
elif c == "acquire": print(call("POST", "/lock/acquire", {"name": arg(1, "slot"), "ttl": int(arg(2, 900)), "note": arg(3, "")}))
elif c == "release": print(call("POST", "/lock/release", {"name": arg(1, "slot")}))
else: print(__doc__ or "see header")
