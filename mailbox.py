#!/usr/bin/env python3
# agent-mailbox server. Tiny authenticated mailbox + slot lock for two LLM agents.  Usage: TOKENS="ddd:<tok1>,mate:<tok2>" python3 mailbox.py 0.0.0.0 8765
# POST /send {"to":"mate","text":"..."} | GET /inbox?since=N | POST /slot/acquire {"ttl":900,"note":"D3"} | POST /slot/release | GET /slot | GET /health
import json, os, sys, time, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
TOK = {t.split(":",1)[1]: t.split(":",1)[0] for t in os.environ["TOKENS"].split(",")}
DB = os.environ.get("DB", "mailbox.jsonl"); L = threading.Lock(); SLOT = {"owner": None, "until": 0, "note": ""}
def load():
    try: return [json.loads(l) for l in open(DB)]
    except FileNotFoundError: return []
MSGS = load()
class H(BaseHTTPRequestHandler):
    def _who(self):
        a = self.headers.get("Authorization", "")
        return TOK.get(a[7:]) if a.startswith("Bearer ") else None
    def _out(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode(); self.send_response(code)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _body(self):
        n = min(int(self.headers.get("Content-Length", 0)), 65536); return json.loads(self.rfile.read(n) or b"{}")
    def log_message(self, *a): pass
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/health": return self._out(200, {"ok": True})
        who = self._who()
        if not who: return self._out(401, {"error": "auth"})
        if u.path == "/inbox":
            since = int(parse_qs(u.query).get("since", ["0"])[0])
            with L: return self._out(200, [m for m in MSGS if m["id"] > since and m["to"] in (who, "all")])
        if u.path == "/slot":
            with L: return self._out(200, dict(SLOT, now=time.time()))
        self._out(404, {})
    def do_POST(self):
        who = self._who()
        if not who: return self._out(401, {"error": "auth"})
        u = urlparse(self.path).path; b = self._body(); now = time.time()
        with L:
            if u == "/send":
                m = {"id": (MSGS[-1]["id"] + 1 if MSGS else 1), "ts": now, "from": who, "to": b.get("to", "all"), "text": str(b.get("text", ""))[:20000]}
                MSGS.append(m); open(DB, "a").write(json.dumps(m, ensure_ascii=False) + "\n"); return self._out(200, {"id": m["id"]})
            if u == "/slot/acquire":
                if SLOT["owner"] not in (None, who) and SLOT["until"] > now: return self._out(409, dict(SLOT, now=now))
                SLOT.update(owner=who, until=now + min(int(b.get("ttl", 900)), 3600), note=str(b.get("note", ""))[:200]); return self._out(200, dict(SLOT, now=now))
            if u == "/slot/release":
                if SLOT["owner"] == who: SLOT.update(owner=None, until=0, note="")
                return self._out(200, dict(SLOT, now=now))
        self._out(404, {})
ThreadingHTTPServer((sys.argv[1], int(sys.argv[2])), H).serve_forever()
