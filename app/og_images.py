"""Social share cards for the core pages (Matt, Dec 2 2026 t331u; approved set t335u).

Matt reviewed the 30-card contact sheets and approved ONE 1200x630 card per core page. Only those ten JPEGs live in static/og/;
the other twenty were removed and are never served. Each page's og:image / twitter:image points at its approved card.

Extensible: to add variants later, drop more <slug>-NN.jpg files in static/og/, list them in CARDS below (tuple per page) and bump
VERSION. A page with several cards rotates round-robin (atomic, never the same card twice in a row); a page with one card always
emits it. The tests fail if static/og/ holds any file that CARDS does not list.

- Hooked in server.H.send(): every text/html 200 for an exact core path goes through rewrite(). Redirects, errors, story pages
  (/wire/<id>), /share/*, /grid/<sub> and every other page keep their existing tags. Story pages use the approved topic catalog
  (topic_og.py) — never the lowercase-b logo.
- HTML stays Cache-Control: no-store (server.send). The card files are served by og_files.py with a one-day public cache + ETag.
- Image URLs carry ?v=<VERSION> so iMessage / SMS / X / Slack fetch the new card instead of any stale cached preview.
- BN_OG_ROTATE=0 turns it off and leaves every page's previous tags untouched (Render env var, restart applies it).
"""
from __future__ import annotations

import html, os, random, re, threading
from pathlib import Path
from urllib.parse import parse_qs

SITE = "https://blackout.network"
BASE = Path(__file__).resolve().parent
OG_DIR = BASE / "static" / "og"
URL_PREFIX = "/static/og/"
VERSION = "20261202"   # cache-bust for the approved cards; bump when a card file changes
WIDTH, HEIGHT, MIME = 1200, 630, "image/jpeg"

# slug -> (title, subline); same copy as drawn on the cards (alt text for screen readers and link previews)
PAGES = {
    "home": ("Global threat monitoring", "Sourced early-warning signals, ranked 0 to 10 around the clock."),
    "wire": ("The Wire", "Official agencies, sensors and wires, every signal ranked 0 to 10."),
    "map": ("Heat Map", "Every story with a place, pinned live and ranked 0 to 10."),
    "weather": ("Weather", "Warnings, radar and storm paths on one map, for anywhere you search."),
    "grid": ("The Grid", "Power, internet, cloud, cable and water outages as they happen."),
    "markets": ("Markets", "Index moves, bank stress and the money stories behind them."),
    "comms": ("Comms", "Staying in touch when the usual ways fail."),
    "newsletter": ("Newsletter", "The stories that matter, ranked and sourced. 7 AM and 7 PM ET. Free."),
    "setup": ("Install and alerts", "Add blackout.network to your phone and turn on threat alerts."),
    "default": ("Global threat monitoring", "Free, sourced early-warning signals. Not official alerts."),
}
# Approved cards (Matt t335u): one per page. Add filenames here to rotate more later.
CARDS = {
    "home": ("home-02.jpg",), "wire": ("wire-02.jpg",), "map": ("map-01.jpg",), "weather": ("weather-03.jpg",), "grid": ("grid-02.jpg",),
    "markets": ("markets-03.jpg",), "comms": ("comms-02.jpg",), "newsletter": ("newsletter-03.jpg",), "setup": ("setup-02.jpg",),
    "default": ("default-02.jpg",),
}
# Exact public paths (no subpaths, no stories) that get a rotating card.
PATHS = {"/": "home", "/wire": "wire", "/map": "map", "/weather": "weather", "/grid": "grid", "/markets": "markets",
         "/comms": "comms", "/newsletter": "newsletter", "/setup": "setup"}

_lock = threading.Lock()
_last: dict[str, int] = {}


def enabled() -> bool:
    return os.environ.get("BN_OG_ROTATE", "1").strip().lower() not in ("0", "false", "no", "off")


def image_url(filename: str) -> str:
    return f"{SITE}{URL_PREFIX}{filename}?v={VERSION}"


def card_url(slug: str = "default") -> str:
    """Absolute URL of the approved card for a core-page slug; default-02 if the slug is unknown."""
    if slug not in CARDS:
        slug = "default"
    return image_url(CARDS[slug][0])


def all_files() -> list[str]:
    return [f for fs in CARDS.values() for f in fs]


def slug_for(path: str) -> str | None:
    if not path:
        return None
    p = path.split("?", 1)[0].split("#", 1)[0]
    p = (p.rstrip("/") or "/").lower()
    return PATHS.get(p)


def next_variant(slug: str) -> int:
    """Index into CARDS[slug]: round-robin, atomic across threads, random start, never the same card twice in a row (when there are 2+)."""
    n = len(CARDS[slug])
    with _lock:
        last = _last.get(slug)
        i = random.randrange(n) if last is None else (last + 1) % n
        _last[slug] = i
        return i


def peek_variant(slug: str) -> int:
    with _lock:
        return _last.get(slug) or 0


def forced_variant(slug: str, path: str) -> int | None:
    """?og=NN picks the approved card whose filename ends -NN.jpg; anything else is ignored (an unapproved card can never be forced)."""
    q = (path or "").split("?", 1)[1].split("#", 1)[0] if "?" in (path or "") else ""
    want = (parse_qs(q).get("og") or [""])[0]
    for i, f in enumerate(CARDS[slug]):
        if want and f == f"{slug}-{want.zfill(2)}.jpg":
            return i
    return None


def meta_tags(slug: str, i: int) -> str:
    title, sub = PAGES[slug]
    url = html.escape(image_url(CARDS[slug][i]), quote=True)
    alt = html.escape(f"{title}. {sub} blackout.network", quote=True)
    return (
        f'<meta property="og:image" content="{url}">'
        f'<meta property="og:image:secure_url" content="{url}">'
        f'<meta property="og:image:type" content="{MIME}">'
        f'<meta property="og:image:width" content="{WIDTH}">'
        f'<meta property="og:image:height" content="{HEIGHT}">'
        f'<meta property="og:image:alt" content="{alt}">'
        f'<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:image" content="{url}">'
        f'<meta name="twitter:image:alt" content="{alt}">'
    )


# every existing image / card meta tag in the head, either attribute order, either quote style
_OLD = re.compile(rb"<meta\b[^>]*?\b(?:property|name)\s*=\s*[\"']?(?:og:image(?::[a-z_]+)?|twitter:image(?::[a-z_]+)?|twitter:card)[\"']?[^>]*>", re.I)


def rewrite(b: bytes, path: str, method: str = "GET") -> bytes:
    """Return the page with its image meta tags swapped for the next rotating card; unchanged for any other page or on any error."""
    try:
        slug = slug_for(path)
        if not slug or not enabled() or not isinstance(b, (bytes, bytearray)):
            return b
        lo = b.lower()
        end = lo.find(b"</head>")
        if end < 0 or b"<html" not in lo[:6000]:
            return b
        i = forced_variant(slug, path)
        if i is None:
            i = next_variant(slug) if method == "GET" else peek_variant(slug)
        head = _OLD.sub(b"", b[:end])
        return head + meta_tags(slug, i).encode("utf-8") + b[end:]
    except Exception:
        return b


def default_url() -> str:
    """Approved fallback card for any page that has no card of its own (not applied to stories or other pages today)."""
    return image_url(CARDS["default"][0])
