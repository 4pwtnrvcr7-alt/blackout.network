"""Short shared-cache headers for the public read-only data APIs (Dec 3 2026, Matt t451u "cleaning automatically" / speed pass).

Every response on the site is Cache-Control: no-store by default (server.H.send). For a small allowlist of public, identical-for-everyone
GET endpoints this swaps that for a short public cache so a browser, and Cloudflare once a Cache Rule makes these paths eligible, can
answer repeat hits without a round trip to the Oregon origin:

    Cache-Control:     public, max-age=10, s-maxage=20, stale-while-revalidate=40
    CDN-Cache-Control: max-age=20, stale-while-revalidate=40

Only status 200, only GET/HEAD, never when the response sets a cookie, never when the request carries an admin passcode, Authorization,
an internal token or an admin/passcode/internal/token query parameter. HTML pages stay no-store (they vary by visitor country for the
consent banner), as do admin, auth, newsletter, comms, POST and every path not listed here.
Kill switch: BN_EDGE_CACHE=0. TTLs: BN_EDGE_MAX_AGE (10), BN_EDGE_S_MAXAGE (20), BN_EDGE_SWR (40)."""
import os

PATHS = frozenset(("/api/wire_tl", "/api/wire_tl/pool", "/api/wire_tl/meta", "/api/signal/map3"))
_BAD_Q = ("admin", "passcode", "internal", "token", "key=", "secret")
_BAD_H = ("X-Admin-Passcode", "Authorization", "X-BN-Internal", "X-BN-Sig", "X-Sync-Sig")

def _i(k, d):
    try: return max(0, int(os.environ.get(k, d)))
    except Exception: return int(d)

def on():
    return os.environ.get("BN_EDGE_CACHE", "1") != "0"

def policy(h, code):
    """The (Cache-Control, CDN-Cache-Control) pair to send instead of no-store, or None to leave the response alone."""
    try:
        if not on() or code != 200 or h.command not in ("GET", "HEAD"):
            return None
        raw = h.path or ""
        path, _, q = raw.partition("?")
        if path not in PATHS:
            return None
        ql = q.lower()
        if any(b in ql for b in _BAD_Q):
            return None
        hd = getattr(h, "headers", None)
        if hd is not None and any(hd.get(k) for k in _BAD_H):
            return None
        ma, sm, swr = _i("BN_EDGE_MAX_AGE", "10"), _i("BN_EDGE_S_MAXAGE", "20"), _i("BN_EDGE_SWR", "40")
        return (f"public, max-age={ma}, s-maxage={sm}, stale-while-revalidate={swr}", f"max-age={sm}, stale-while-revalidate={swr}")
    except Exception:
        return None
