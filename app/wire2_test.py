# Wire 2.0 test page (/test). Matt 5:02 PM ET Nov 29 2026: "Put it on the website just make it blackout.network/test".
# Unlinked, noindex. Data is pushed by the Wire 2.0 engine (POST /test/ingest, gzip JSON snapshot); this node only stores
# the latest snapshot and serves it. Only the SHA-256 of the engine key is stored here (no secret in the repo).
import os, json, gzip, hmac, hashlib, time
KEY_SHA = "33da7963179d8a55efb5ce2ce4b6f0faec086be9b99d03109dd7af71dc422077"
SNAP = os.path.join("/tmp", "wire2_snapshot.json")
HDR = (("X-Robots-Tag", "noindex, nofollow, noarchive"), ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"))
HERE = os.path.dirname(os.path.abspath(__file__))
def _raw(h, code, body, ctype):
    h.send_response(code); h.send_header("Content-Type", ctype)
    for k, v in HDR: h.send_header(k, v)
    h.send_header("Content-Length", str(len(body))); h.end_headers()
    if h.command != "HEAD": h.wfile.write(body)
    return True
def handle_get(h, path):
    if path in ("/test", "/test/", "/test/index.html"):
        return _raw(h, 200, open(os.path.join(HERE, "wire2_test.html"), "rb").read(), "text/html; charset=utf-8")
    if path in ("/test/api", "/test/api/"):
        try: b = open(SNAP, "rb").read()
        except FileNotFoundError: b = json.dumps({"items": [], "stats": None, "pushed": None}).encode()
        return _raw(h, 200, b, "application/json; charset=utf-8")
    return _raw(h, 404, b'{"error":"not found"}', "application/json")
def handle_post(h, path):
    if path not in ("/test/ingest", "/test/ingest/"): return _raw(h, 404, b'{"error":"not found"}', "application/json")
    k = h.headers.get("X-W2-Key") or ""
    if not hmac.compare_digest(hashlib.sha256(k.encode()).hexdigest(), KEY_SHA): return _raw(h, 403, b'{"error":"forbidden"}', "application/json")
    n = int(h.headers.get("Content-Length") or 0)
    if n <= 0 or n > 3_000_000: return _raw(h, 413, b'{"error":"size"}', "application/json")
    raw = h.rfile.read(n)
    try:
        d = json.loads(gzip.decompress(raw) if h.headers.get("Content-Encoding") == "gzip" else raw)
        d["pushed"] = time.time()
        tmp = SNAP + ".tmp"; open(tmp, "w").write(json.dumps(d)); os.replace(tmp, SNAP)
    except Exception as ex: return _raw(h, 400, json.dumps({"error": str(ex)[:120]}).encode(), "application/json")
    return _raw(h, 200, b'{"ok":true}', "application/json")
