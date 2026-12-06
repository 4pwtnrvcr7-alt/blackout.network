#!/usr/bin/env python3
"""BLACKOUT.NETWORK bulk feed shard worker (CD-108, 2026-12-05; Matt approved one extra $7 Starter at 6:10 PM ET).

Fetches its shard of the bulk feed list (BN_BULK_LIST, default bulk_feeds_shard1.jsonl) every BN_BULK_CYCLE_S with sources_bulk's fetcher
(per-host limit, conditional GETs, relevance + spam rails) and serves the resulting items to the main scanner, which pulls them:
  GET /items?since=N  (header X-BN-Bulk-Token = BN_BULK_TOKEN) -> {"items": [...], "last": seq, "since": N, "stats": {...}}
  GET /healthz        -> {"ok": true, configured, cycles, last cycle stats}   (no secrets)
It never talks to the web hub, never writes a database, never posts anywhere. Kill switch: BN_BULK=0 (serves nothing, fetches nothing)."""
import json, os, sys, hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "worker_src")); sys.path.insert(1, HERE)
os.environ.setdefault("BN_BULK_LIST", "bulk_feeds_shard1.jsonl")
os.environ.setdefault("BN_WEB_ONLY", "0")
os.environ["BN_BULK_REMOTE_URL"] = ""          # a shard never pulls from another shard
import sources_bulk as B

def stats():
    return {"configured": B.ST["configured"], "cycles": B.ST["cycles"], "last": B.ST["last"], "enabled": B.enabled(), "ring": len(B._RING), "seq": B._SEQ[0]}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/healthz"): return self._send(200, {"ok": True, "role": "bulk_shard", **stats()})
        if u.path == "/items":
            tok = self.headers.get("X-BN-Bulk-Token") or ""
            if not B.TOKEN or not hmac.compare_digest(tok, B.TOKEN): return self._send(403, {"error": "forbidden"})
            if not B.enabled(): return self._send(200, {"items": [], "last": 0, "since": 0, "stats": stats()})
            try: since = int((parse_qs(u.query).get("since") or ["0"])[0])
            except ValueError: since = 0
            items, last = B.take_since(since)
            return self._send(200, {"items": items, "last": last, "since": since, "stats": stats()})
        return self._send(404, {"error": "not found"})

if __name__ == "__main__":
    if B.enabled(): B._start()
    print(f"bulk shard: list={B.LIST} enabled={B.enabled()} configured={len(B.load()) if B.enabled() else 0}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "10000"))), H).serve_forever()
