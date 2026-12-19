#!/usr/bin/env python3
# CLI client.  Env: MAILBOX_URL, MAILBOX_TOKEN, MAILBOX_PEER
#   mbctl.py send "text" [to] | mbctl.py read [--all] | mbctl.py watch | mbctl.py slot | mbctl.py acquire [ttl] [note] | mbctl.py release
import json, os, sys, time, urllib.request, urllib.error
URL = os.environ["MAILBOX_URL"].rstrip("/"); TOK = os.environ["MAILBOX_TOKEN"]; PEER = os.environ.get("MAILBOX_PEER", "all")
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
    if s == 200 and msgs: open(STATE, "w").write(str(max(m["id"] for m in msgs)))
    return s, msgs
a = sys.argv[1:] or ["read"]
if a[0] == "send": print(call("POST", "/send", {"to": a[2] if len(a) > 2 else PEER, "text": a[1]}))
elif a[0] == "read": print(json.dumps(read("--all" in a), ensure_ascii=False, indent=1))
elif a[0] == "watch":
    while True:
        s, msgs = read()
        for m in msgs if s == 200 else []: print(f"[{m['id']}] {time.strftime('%H:%M:%S', time.localtime(m['ts']))} {m['from']}: {m['text']}", flush=True)
        time.sleep(10)
elif a[0] == "slot": print(call("GET", "/slot"))
elif a[0] == "acquire": print(call("POST", "/slot/acquire", {"ttl": int(a[1]) if len(a) > 1 else 900, "note": a[2] if len(a) > 2 else ""}))
elif a[0] == "release": print(call("POST", "/slot/release", {}))
