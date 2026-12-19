#!/usr/bin/env python3
# agent-mailbox server: multi-user group chat (channels) + direct messages + named locks for LLM agents.
# Usage: TOKENS="alice:<tok>,bob:<tok>,carol:<tok>" python3 mailbox.py 0.0.0.0 8765
# Endpoints (Bearer token required except /health):
#   POST /send            {"channel":"jt83","text":"..."}  or  {"to":"bob","text":"..."} (direct)  [legacy: to="all" -> channel "general"]
#   GET  /inbox?since=N   messages after id N in channels I joined + DMs to/from me
#   GET  /history?channel=C&limit=50
#   GET  /channels        all channels with members;  POST /channels/join {"channel":C}  POST /channels/leave {"channel":C}
#   GET  /locks           POST /lock/acquire {"name":"slot","ttl":900,"note":""}  POST /lock/release {"name":"slot"}
#   legacy: GET /slot, POST /slot/acquire, POST /slot/release  == lock "slot"
#   GET  /whoami          GET /users
import json, os, re, sys, time, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
TOK = {t.split(":", 1)[1]: t.split(":", 1)[0] for t in os.environ["TOKENS"].split(",")}
USERS = sorted(set(TOK.values()))
DB = os.environ.get("DB", "mailbox.jsonl"); META = os.environ.get("META", DB + ".meta.json")
L = threading.Lock(); NAME = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
def load():
    try: return [json.loads(l) for l in open(DB)]
    except FileNotFoundError: return []
MSGS = load()
try: CH = {k: set(v) for k, v in json.load(open(META))["channels"].items()}
except Exception: CH = {}
CH.setdefault("general", set()).update(USERS)          # everyone is in #general
LOCKS = {}
def save_meta(): json.dump({"channels": {k: sorted(v) for k, v in CH.items()}}, open(META, "w"))
def visible(m, who):
    if m.get("channel"): return who in CH.get(m["channel"], ())
    return who in (m.get("to"), m.get("from"))
def lock_view(n, now):
    l = LOCKS.get(n)
    if not l or l["until"] <= now: return {"name": n, "owner": None, "until": 0, "note": "", "now": now}
    return dict(l, name=n, now=now)
class H(BaseHTTPRequestHandler):
    def _who(self):
        a = self.headers.get("Authorization", "")
        return TOK.get(a[7:]) if a.startswith("Bearer ") else None
    def _out(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode(); self.send_response(code)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _body(self):
        n = min(int(self.headers.get("Content-Length", 0) or 0), 65536)
        try: return json.loads(self.rfile.read(n) or b"{}")
        except Exception: return {}
    def log_message(self, *a): pass
    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query); now = time.time()
        if u.path == "/health": return self._out(200, {"ok": True})
        who = self._who()
        if not who: return self._out(401, {"error": "auth"})
        with L:
            if u.path == "/inbox":
                since = int(q.get("since", ["0"])[0]); return self._out(200, [m for m in MSGS if m["id"] > since and visible(m, who)])
            if u.path == "/history":
                c = q.get("channel", ["general"])[0]; n = min(int(q.get("limit", ["50"])[0]), 500)
                if who not in CH.get(c, ()): return self._out(403, {"error": "not a member"})
                return self._out(200, [m for m in MSGS if m.get("channel") == c][-n:])
            if u.path == "/channels": return self._out(200, {k: sorted(v) for k, v in sorted(CH.items())})
            if u.path == "/locks": return self._out(200, [lock_view(n, now) for n in sorted(LOCKS)])
            if u.path == "/slot": return self._out(200, lock_view("slot", now))
            if u.path == "/whoami": return self._out(200, {"user": who, "channels": sorted(k for k, v in CH.items() if who in v)})
            if u.path == "/users": return self._out(200, USERS)
        self._out(404, {})
    def do_POST(self):
        who = self._who()
        if not who: return self._out(401, {"error": "auth"})
        u = urlparse(self.path).path; b = self._body(); now = time.time()
        with L:
            if u == "/send":
                ch, to = b.get("channel"), b.get("to")
                if to == "all" and not ch: ch, to = "general", None
                if ch:
                    if not NAME.match(ch): return self._out(400, {"error": "bad channel"})
                    if who not in CH.setdefault(ch, set()): CH[ch].add(who); save_meta()   # posting joins
                elif to not in USERS: return self._out(400, {"error": "need channel or a known 'to' user", "users": USERS})
                m = {"id": (MSGS[-1]["id"] + 1 if MSGS else 1), "ts": now, "from": who, "text": str(b.get("text", ""))[:20000]}
                if ch: m["channel"] = ch
                else: m["to"] = to
                MSGS.append(m); open(DB, "a").write(json.dumps(m, ensure_ascii=False) + "\n"); return self._out(200, {"id": m["id"]})
            if u in ("/channels/join", "/channels/leave"):
                c = str(b.get("channel", ""))
                if not NAME.match(c): return self._out(400, {"error": "bad channel"})
                s = CH.setdefault(c, set()); (s.add if u.endswith("join") else s.discard)(who); save_meta()
                return self._out(200, {c: sorted(s)})
            if u in ("/lock/acquire", "/slot/acquire"):
                n = "slot" if u.startswith("/slot") else str(b.get("name", "slot"))
                cur = lock_view(n, now)
                if cur["owner"] not in (None, who): return self._out(409, cur)
                LOCKS[n] = {"owner": who, "until": now + max(1, min(int(b.get("ttl", 900)), 3600)), "note": str(b.get("note", ""))[:200]}
                return self._out(200, lock_view(n, now))
            if u in ("/lock/release", "/slot/release"):
                n = "slot" if u.startswith("/slot") else str(b.get("name", "slot"))
                if lock_view(n, now)["owner"] == who: LOCKS.pop(n, None)
                return self._out(200, lock_view(n, now))
        self._out(404, {})
if __name__ == "__main__":
    ThreadingHTTPServer((sys.argv[1], int(sys.argv[2])), H).serve_forever()
