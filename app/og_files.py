"""/static/og/<page>-NN.jpg: the rotating social share cards (og_images.py). Plain JPEG, one-day public cache + ETag, no listing, no traversal."""
import hashlib, os, re

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "og")
NAME = re.compile(r"[a-z]+-\d\d\.jpg")


def handle_get(path, qs):
    name = path[len("/static/og/"):] if path.startswith("/static/og/") else ""
    f = os.path.join(BASE, name)
    if not NAME.fullmatch(name) or not os.path.isfile(f):
        return 404, {"error": "not found"}, None
    with open(f, "rb") as fh:
        return 200, fh.read(), name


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
