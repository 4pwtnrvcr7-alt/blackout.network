"""Static add-on routes: /guides/<file>, /maps/<file>, /img/<file> and /audio/<file>.
Serves only plain files from those static/ subfolders; no directory listing, no path traversal."""
import os, re
BASE = os.path.dirname(os.path.abspath(__file__))
DIRS = {
    "/guides": os.path.join(BASE, "static", "guides"),
    "/maps": os.path.join(BASE, "static", "maps"),
    "/img": os.path.join(BASE, "static", "img"),
    "/audio": os.path.join(BASE, "static", "audio"),
}
TYPES = {".html": "text/html", ".pdf": "application/pdf", ".json": "application/json", ".svg": "image/svg+xml",
         ".png": "image/png", ".jpg": "image/jpeg", ".js": "application/javascript", ".css": "text/css",
         ".ico": "image/x-icon", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg"}
ROOT_ALIASES = {"/favicon.svg": ("img", "favicon.svg", "image/svg+xml"), "/safari-pinned-tab.svg": ("img", "safari-pinned-tab.svg", "image/svg+xml"),
                "/browserconfig.xml": ("img", "browserconfig.xml", "application/xml"), "/bimi/logo.svg": ("bimi", "logo.svg", "image/svg+xml")}
def handle_get(path, qs):
    if path == "/theme.css":
        with open(os.path.join(BASE, "static", "theme.css"), "rb") as fh: return 200, fh.read(), "text/css"
    if path in ("/bn-progress.js", "/bn-progress.css", "/bn-ga-events.js", "/bn-refresh.js", "/bn-refresh.css"):   # bn-refresh: shared #293 Refresh fill button
        with open(os.path.join(BASE, "static", path[1:]), "rb") as fh: return 200, fh.read(), TYPES[os.path.splitext(path)[1]]
    if path == "/favicon.ico":
        with open(os.path.join(BASE, "static", "img", "favicon.ico"), "rb") as fh: return 200, fh.read(), "image/x-icon"
    if path in ROOT_ALIASES:   # t382: root-level icon aliases + BIMI logo (SVG Tiny PS, https://blackout.network/bimi/logo.svg)
        sub, name, ct = ROOT_ALIASES[path]
        with open(os.path.join(BASE, "static", sub, name), "rb") as fh: return 200, fh.read(), ct
    for pre, d in DIRS.items():
        if path.startswith(pre + "/"):
            name = path[len(pre) + 1:]
            if not re.fullmatch(r"[A-Za-z0-9_\-]+(\.[A-Za-z0-9]+)", name): return 404, {"error": "not found"}
            f = os.path.join(d, name); ext = os.path.splitext(name)[1].lower()
            if ext not in TYPES: return 404, {"error": "not found"}
            if os.path.isfile(f):
                with open(f, "rb") as fh: return 200, fh.read(), TYPES[ext]
            # Text-safe sibling master (binary files cannot be pushed as raw blobs via the GitHub file API)
            b64p = f + ".b64"
            if os.path.isfile(b64p):
                import base64
                with open(b64p, "r", encoding="ascii") as fh:
                    return 200, base64.b64decode(fh.read()), TYPES[ext]
            return 404, {"error": "not found"}
    return 404, {"error": "not found"}
