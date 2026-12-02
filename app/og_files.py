"""/static/og/<page>-NN.jpg: the rotating social share cards (og_images.py). Plain JPEG, one-day public cache + ETag, no listing, no traversal.

Cards may be stored as raw .jpg or as .jpg.b64 (GitHub push_files cannot take binaries). Decoded bytes are cached in memory."""
import base64, hashlib, os, re, threading

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "og")
NAME = re.compile(r"[a-z]+-\d\d\.jpg")
_CACHE = {}
_LOCK = threading.Lock()


def read_card(name):
    if not NAME.fullmatch(name):
        return None
    with _LOCK:
        hit = _CACHE.get(name)
    if hit is not None:
        return hit
    raw = os.path.join(BASE, name)
    body = None
    if os.path.isfile(raw):
        with open(raw, "rb") as fh:
            body = fh.read()
    else:
        b64 = raw + ".b64"
        if os.path.isfile(b64):
            try:
                with open(b64, "rb") as fh:
                    body = base64.b64decode(fh.read())
            except Exception:
                return None
    if not body:
        return None
    with _LOCK:
        _CACHE.setdefault(name, body)
        return _CACHE[name]


def handle_get(path, qs):
    name = path[len("/static/og/"):] if path.startswith("/static/og/") else ""
    body = read_card(name)
    if body is None:
        return 404, {"error": "not found"}, None
    return 200, body, name


def handle_stream(path, qs, h):
    r = handle_get(path, qs)
    if r[0] != 200:
        return h.send(404, {"error": "not found"})
    body = r[1]
    etag = '"' + hashlib.sha1(body).hexdigest()[:16] + '"'
    if h.headers.get("If-None-Match") == etag:
        h.send_response(304); h.send_header("ETag", etag); h.send_header("Cache-Control", "public, max-age=86400"); h.end_headers(); return
    h.send_response(200); h.send_header("Content-Type", "image/jpeg"); h.send_header("Content-Length", str(len(body)))
    h.send_header("Cache-Control", "public, max-age=86400"); h.send_header("ETag", etag); h.send_header("X-Content-Type-Options", "nosniff")
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(body)
