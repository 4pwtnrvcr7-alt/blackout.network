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
def _ssr(n=50):   # first 50 rows server-rendered so the list shows before (or without) JS
    import html as H
    try: d = json.load(open(SNAP))
    except Exception: return '<div class="it">Waiting for the engine&hellip;</div>'
    t = lambda x: time.strftime("%I:%M:%S %p", time.localtime(x)) if x else "?"
    def lag(i):
        s = (i.get("wire") or 0) - (i.get("pub") or 0)
        if not i.get("pub") or not (0 <= s < 21600): return "n/a"   # untrusted/future/stale source dates: no lag shown
        return f"{round(s)}s" if s < 90 else f"{s/60:.1f}m"
    out, top = [], 0
    for i in (d.get("items") or [])[:n]:
        u = i.get("url") or ""; u = H.escape(u) if u.startswith(("http://", "https://")) else "#"
        top = max(top, i.get("wire") or 0)
        out.append(f'<div class="it {H.escape(i.get("cat") or "")}"><span class="tag">{H.escape(i.get("cat") or "")}</span><a href="{u}" target="_blank" rel="noreferrer">{H.escape(i.get("title") or "")}</a>'
                   f'<div class="m">{H.escape(i.get("src") or "")} · published {t(i.get("pub"))} → seen {t(i.get("seen"))} → wire {t(i.get("wire"))} · lag {lag(i)}</div></div>')
    return "".join(out) + f"<script>window.__TOP=0</script>"
def handle_get(h, path):
    if path in ("/test", "/test/", "/test/index.html"):
        page = open(os.path.join(HERE, "wire2_test.html"), encoding="utf-8").read()
        return _raw(h, 200, page.replace("<!--SSR-->", _ssr()).encode("utf-8"), "text/html; charset=utf-8")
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
