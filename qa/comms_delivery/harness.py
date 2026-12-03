import sys, os, json, threading
sys.path.insert(0, os.environ["APPDIR"])
os.environ.setdefault("COMMS_INVITE_CODE", "testcode")
os.environ["BN_COMMS_VAULT_DB"] = os.environ.get("VDB", "/tmp/comms-delivery-qa/vault.db")
import comms
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def hd(self): return {k.lower(): v for k, v in self.headers.items()}
    def out(self, res):
        code, body = res[0], res[1]; ctype = res[2] if len(res) > 2 else "application/json"; extra = res[3] if len(res) > 3 else {}
        b = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store")
        for k, v in extra.items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def body(self):
        n = int(self.headers.get("Content-Length") or 0); raw = self.rfile.read(n) if n else b""
        try: d = json.loads(raw) if raw else {}
        except Exception: d = {}
        return d if isinstance(d, dict) else {}, raw
    def do_GET(self):
        u = urlparse(self.path); qs = {k: v if len(v) > 1 else v[0] for k, v in parse_qs(u.query).items()}
        if u.path.startswith("/comms/relay/poll_many"):
            qs = {"r": parse_qs(u.query).get("r", [])}
        self.out(comms.handle_get(u.path, qs, headers=self.hd()))
    def do_POST(self):
        u = urlparse(self.path); d, raw = self.body()
        if u.path == "/comms/invite": return self.out(comms.invite_submit(d, ip=self.client_address[0], headers=self.hd(), raw=raw))
        self.out(comms.handle_post(u.path, d, ip=self.client_address[0], headers=self.hd(), raw=raw))
    def do_PUT(self):
        u = urlparse(self.path); d, raw = self.body(); self.out(comms.handle_put(u.path, d, ip=self.client_address[0], headers=self.hd(), raw=raw))
ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8799"))), H).serve_forever()
