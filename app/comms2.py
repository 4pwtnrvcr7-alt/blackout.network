""" Comms 2.0 page builder (Matt, Dec 3 2026 t153u; real since Dec 4 2026 pt180u).

/comms serves this app for real: accounts, an encrypted vault and end-to-end messages on the /comms/auth/* and
/comms/relay/* APIs (net.js is inlined into app.js at the /*{{NET}}*/ marker). /comms2 now redirects to /comms.
The HTML, CSS and JS are inlined into one response (app/comms2_static/*), so the page is a single request.
"""
import base64
import json
import os
import re
import sitenav

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "comms2_static")
PATH = "/comms2"
LIVE = "/comms"
HEADERS = {"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "private, no-store"}
_cache = {}


def _read(name):
    f = os.path.join(STATIC, name)
    mt = os.path.getmtime(f)
    c = _cache.get(name)
    if c is None or c[0] != mt:
        with open(f, "r", encoding="utf-8") as fh:
            c = (mt, fh.read())
        _cache[name] = c
    return c[1]


def _drawer():
    try:
        return sitenav.UI.drawer(sitenav, "")   # the shared #bn-menu site menu (opened from the in-app menu pill)
    except Exception:
        return ""


def page(real=True):
    html = _read("index.html")
    css = _read("app.css").replace("</", "<\\/")
    js = _read("app.js").replace("/*{{NET}}*/", _read("net.js")).replace("</script", "<\\/script")
    return (html.replace("{{THEME}}", sitenav.UI.THEME_SCRIPT)
                .replace("{{DRAWER}}", _drawer())
                .replace("/*{{CSS}}*/", css)
                .replace("/*{{JS}}*/", js))


_AV_RE = re.compile(r"/comms2/avatars/([a-z0-9_-]{1,32})\.jpg")
_AV_FILE = os.path.join(STATIC, "avatars.json")   # {name: base64 JPEG}; text so it ships through the text-only push tools
_av_cache = {}


def _avatar(name):
    try:
        mt = os.path.getmtime(_AV_FILE)
    except OSError:
        return None
    if _av_cache.get("mt") != mt:
        with open(_AV_FILE, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        _av_cache.clear()
        _av_cache.update({"mt": mt, "img": {k: base64.b64decode(v) for k, v in raw.items() if isinstance(v, str)}})
    return _av_cache["img"].get(name)


def handle_get(path, qs=None, headers=None):
    p = (path or "").rstrip("/") or "/"
    m = _AV_RE.fullmatch(p)
    if m:
        b = _avatar(m.group(1))
        if b is None:
            return 404, "Not found", "text/plain"
        return 200, b, "image/jpeg", {"Cache-Control": "public, max-age=86400", "X-Robots-Tag": "noindex"}
    if p == PATH:   # Comms 2.0 is now the real /comms
        return 302, "", "text/plain", dict(HEADERS, Location=LIVE)
    return 404, "Not found", "text/plain"
