"""Crawler-ready 1200x630 (1.91:1, full-bleed) JPEG Open Graph cards from the approved topic catalog.

Matt (Dec 2 2026, t360u-t363u): every /wire story share card must be the matching
approved topic image, never the lowercase-b logo (share-logo-1200.png).

Catalog (shipped in this repo, so it is present on the Render web service):
  * 18 Wire topics, 10 cards each, in wire_x_assets/ (4096x4096 JPEG, .jpg.b64)
  * quake / earthquake: eq_x_assets/earthquake-x-card-1..5.jpg.b64 (1024x1024)
  * uap / ufo: ufo_x_assets/ufo-x-card-<a,b,c,d,f,g,h,i,j,k>.jpg.b64 (1024x1024)

Why a rectangle (Matt t380u/t381u): X's summary_large_image card is always a 1.91:1
landscape box and center-crops a square, which sliced the top of the headline
("SCANDAL EXPOSED") in half. So the approved 1:1 catalog art is scaled to the full
1200 width and a 630 px window is cut from it, zero margins, no letterboxing or
pillarboxing. Every catalog card shares one template (dot at ~y=148/1200, two-line
headline at ~y=245-391, wordmark at ~y=1112), so one fixed top-aware window
(CROP_TOP) keeps the headline 100+ px clear of the top edge and well above the
~65 px strip X paints along the bottom. The bottom-of-square wordmark falls outside
the window by design (X shows the domain there itself). Served as image/jpeg under
500 KB; rendered bytes are cached in an in-memory LRU, zero repo bloat.

URL:  /og/topic/<topic>/<NN>.jpg?v=<VERSION>
  topic  = one of the 20 keys below
  NN     = 01..N (10 for Wire topics and uap, 5 for quake)

A story picks one variant deterministically from sha1(topic:story_id), so X,
iMessage and Slack keep a stable cache URL while stories in the same topic still
get variety. Unknown / unmapped categories fall back to the approved 'other'
topic card (/og/topic/other/<nn>.jpg). Stories never use a core-page card
(wire-02, default-02, or any /static/og/ page image) — and never the b logo.
"""
from __future__ import annotations

import base64, hashlib, html, io, os, re, threading
from collections import OrderedDict
from pathlib import Path
from urllib.parse import parse_qs

from PIL import Image

SITE = "https://blackout.network"
HERE = Path(__file__).resolve().parent
VERSION = "20261202-rect2"  # bust X / iMessage / Slack / Cloudflare caches when framing changes
WIDTH, HEIGHT, MIME = 1200, 630, "image/jpeg"
SQUARE = 1200       # the approved catalog art is 1:1; the crop window is positioned in this space
CROP_TOP = 104      # window top in the 1200x1200 square: dot top (~148) lands ~44 px below the card edge
X_TITLE_STRIP = 65  # X overlays a dark title strip on the bottom of the card; keep text above it
MAX_BYTES = 500 * 1024
FLOOR = (11, 13, 16)  # #0B0D10, same dark floor as the approved core-page cards
URL_PREFIX = "/og/topic/"
JPEG_QUALITY = 88

# The 20 Wire types: 18 poster categories + quake + uap.
TOPICS = (
    "conflict", "politics", "scandal", "unrest", "crime", "deaths", "people",
    "patents", "disease", "weather", "wreck", "infra", "hazard", "space",
    "cyber", "markets", "faith", "other", "quake", "uap",
)

# Display labels (Wire CATS) and scanner / poster aliases -> canonical topic key.
ALIASES = {
    "war/conflict": "conflict", "war & conflict": "conflict", "war and conflict": "conflict",
    "conflict update": "conflict",
    "political": "politics", "political update": "politics",
    "gov": "politics", "government": "politics",
    "scandal exposed": "scandal", "scandals": "scandal",
    "civil unrest": "unrest", "civil unrest reported": "unrest",
    "crime reported": "crime",
    "obituary": "deaths", "obituaries": "deaths", "death": "deaths",
    "obituary notice": "deaths",
    "public figure update": "people", "figures": "people",
    "patent": "patents", "patent filed": "patents",
    "health alerts": "disease", "health alert": "disease",
    "earthquake": "quake", "earthquakes": "quake", "quakes": "quake",
    "quakes & volcanoes": "quake", "quakes and volcanoes": "quake",
    "volcano": "quake", "volcanoes": "quake", "earthquake detected": "quake",
    "weather & fire": "weather", "weather and fire": "weather",
    "weather & fire alert": "weather",
    "wrecks & crashes": "wreck", "wrecks and crashes": "wreck",
    "crash": "wreck", "crashes": "wreck", "crash reported": "wreck",
    "accident": "wreck", "transport accident": "wreck",
    "infrastructure": "infra", "infrastructure alert": "infra",
    "other hazards": "hazard", "hazard alert": "hazard", "natural disaster": "hazard",
    "space weather": "space", "space weather alert": "space",
    "cyber threat detected": "cyber",
    "finance": "markets", "financial": "markets", "markets update": "markets",
    "religion": "faith", "spiritual/religious": "faith", "religion update": "faith",
    "developing story": "other",
    "ufo": "uap", "ufos": "uap", "ufo/uap": "uap", "ufo / uap": "uap",
    "ufo / uap detected": "uap",
}

_TOPIC_SET = frozenset(TOPICS)
_PATH_RE = re.compile(r"^/og/topic/([a-z]{2,20})/(\d{2})\.jpg$", re.I)
_LOCK = threading.Lock()
_CACHE: OrderedDict[tuple, bytes] = OrderedDict()
_CACHE_MAX = 256    # Dec 3 2026 (Matt t442u): 20 topics x up to 10 variants = 195 cards; 128 thrashed, so cards re-rendered cold (~2 s) while Twitterbot waited
_SOURCES: dict[str, list[str]] | None = None
# Dec 3 2026 (Matt t447u/t448u: "Post on X" shares showed NO image card). Cold cards were framed inside Twitterbot's request: decode a
# 4096x4096 JPEG + LANCZOS resize + JPEG encode, ~0.4 s on an idle 8-core box but 2-5+ s on the 1-vCPU web service that sits at 100% CPU after
# every boot (map / wire warm builds), and the in-memory cache is empty after every deploy. Twitterbot gives up in a few seconds and posts the
# link with no image. So every approved 1200x630 card is framed ONCE at build time (tools/bake_og_topic_cards.py) and committed under
# og_topic_cards/<topic>/<NN>.jpg; a request is a ~70 KB file read, never PIL. frame_jpeg() below is still the single framing routine and the
# fallback for any card that is not baked; tests.test_topic_og_baked fails if a baked file no longer matches its source art.
BAKED_DIR = HERE / "og_topic_cards"


def _norm(s: str) -> str:
    s = (s or "").strip().lower()
    s = s.replace("&", "and")
    s = re.sub(r"[^a-z0-9/]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _classify_title(title: str | None) -> str:
    """Headline used for Wire category rules: drop the ' | BLACKOUT.NETWORK' <title> suffix."""
    s = (title or "").strip()
    return re.sub(r"\s*[|]\s*BLACKOUT[.]NETWORK\s*$", "", s, flags=re.I).strip()


def resolve_topic(category: str | None = None, title: str | None = None) -> str | None:
    """Map a story category / title to one of the 20 catalog keys, or None if unknown."""
    raw = (category or "").strip()
    key = raw.lower().strip()
    aliased = key if key in _TOPIC_SET else (ALIASES.get(key) or ALIASES.get(_norm(raw)))
    headline = _classify_title(title)
    if headline:
        try:
            import wire_timeline as WT
            # Title-only rules (quake, disease, wreck, war...) correct a stored mislabel
            # the same way /wire itself does. Ignore a bare "other" from a generic
            # headline so a canonical category like "conflict" is not overwritten,
            # and never classify from the " | BLACKOUT.NETWORK" title suffix.
            k_title = WT.cat_key("", headline, False)
            if k_title in _TOPIC_SET and k_title != "other":
                return k_title
            k = WT.cat_key(category or "", headline, False)
            if k in _TOPIC_SET and key not in _TOPIC_SET:
                return k
        except Exception:
            pass
    if aliased in _TOPIC_SET:
        return aliased
    try:
        import wire_timeline as WT
        k = WT.cat_key(category or "", headline, False)
        if k in _TOPIC_SET:
            return k
    except Exception:
        pass
    n = _norm(raw)
    if n in _TOPIC_SET:
        return n
    if n in ALIASES and ALIASES[n] in _TOPIC_SET:
        return ALIASES[n]
    return None


def _list_b64(folder: Path, pattern: str) -> list[str]:
    return [str(p) for p in sorted(folder.glob(pattern)) if p.is_file()]


def _wire_files(topic: str) -> list[str]:
    """Same layout as wire_x_poster.card_files: <key>.jpg.b64 is card 01, folder 02..10."""
    a = HERE / "wire_x_assets"
    d = a / topic
    sub = sorted(p for p in d.glob("*.jpg.b64") if p.is_file()) if d.is_dir() else []
    files = [str(p) for p in sub]
    top = a / f"{topic}.jpg.b64"
    if top.is_file() and "01.jpg.b64" not in {p.name for p in sub}:
        files.insert(0, str(top))
    return files


def _load_sources() -> dict[str, list[str]]:
    global _SOURCES
    with _LOCK:
        if _SOURCES is not None:
            return _SOURCES
        src: dict[str, list[str]] = {}
        for k in TOPICS:
            if k == "quake":
                files = [str(HERE / "eq_x_assets" / f"earthquake-x-card-{i}.jpg.b64")
                         for i in range(1, 6)]
                src[k] = [f for f in files if os.path.isfile(f)]
            elif k == "uap":
                src[k] = _list_b64(HERE / "ufo_x_assets", "ufo-x-card-*.jpg.b64")
            else:
                src[k] = _wire_files(k)
        _SOURCES = src
        return src


def variant_count(topic: str) -> int:
    return len(_load_sources().get(topic, ()))


def catalog_ready() -> bool:
    """True when every one of the 20 topics has its approved set on disk."""
    src = _load_sources()
    for k in TOPICS:
        n = len(src.get(k) or ())
        want = 5 if k == "quake" else 10
        if n != want:
            return False
    return True


def pick_variant(story_id: str | None, topic: str) -> int:
    """1-based variant index, stable for a given story_id + topic, in 1..N."""
    n = variant_count(topic)
    if n <= 0:
        return 1
    seed = f"{topic}:{(story_id or '').strip().lower()}"
    idx = int(hashlib.sha1(seed.encode("utf-8")).hexdigest(), 16) % n
    return idx + 1


def image_url(topic: str, variant: int) -> str:
    return f"{SITE}{URL_PREFIX}{topic}/{int(variant):02d}.jpg?v={VERSION}"


def fallback_url(kind: str = "wire") -> str:
    """Share-tag fallback when a story type cannot be resolved.

    Stories always stay on the topic catalog: kind='wire' (the story path)
    returns /og/topic/other/01.jpg — never a /static/og/ page card. Any other
    kind still uses the approved default-02 core-page card.
    """
    if (kind or "wire") == "wire":
        return image_url("other", 1)
    import og_images
    return og_images.card_url("default")


def story_image_url(story_id: str | None, category: str | None = None,
                    title: str | None = None, kind: str = "wire") -> str:
    """Absolute https://blackout.network/og/topic/<type>/<nn>.jpg URL for a story.

    Unmapped / unknown categories use the 'other' topic card. This never
    returns a /static/og/ page image (wire-02, default-02, etc.).
    """
    try:   # Dec 4 2026 (t520u): a story the rank 7+ X poster posted shows that exact image as its share card (one source of truth: story_image)
        import story_image
        hit = story_image.og_url(story_id)
        if hit: return hit
    except Exception:
        pass
    topic = resolve_topic(category, title)
    if not topic or variant_count(topic) <= 0:
        topic = "other"
    url = None; alts = []
    try:   # Dec 4 2026 (Matt pt424u): subcategory art first (flood never gets the wildfire card); legacy topic card otherwise
        import topic_sub
        hit = topic_sub.pick(story_id, topic, _classify_title(title))
        if hit:
            url = topic_sub.image_url(topic, hit[0], hit[1])
            alts += [topic_sub.image_url(topic, hit[0], v) for v in range(1, len(topic_sub.files(topic, hit[0])) + 1)]
    except Exception:
        pass
    url = url or image_url(topic, pick_variant(story_id, topic))
    alts += [image_url(topic, v) for v in range(1, variant_count(topic) + 1)]
    return _unique_share(story_id, url, alts, title)


EXHAUSTED = {"n": 0, "last": None}


def _unique_share(story_id, url, alts=(), title=None):
    """Dec 5 2026 (Matt t615u): no catalog image is ever on two stories' share cards. The first story to show a catalog image claims it in
    the image ledger (/var/data/image_ledger.db, the same ledger the X poster checks); a later story takes the next unclaimed image of its
    topic. A rank 7+ story's own x7 card (story_image, above) always wins. When every image of the topic is claimed (EXHAUSTED counts
    it) the story gets its own generated card, og_lite (/og/card/<id>.jpg): unique by construction and ledger-checked when rendered."""
    if not story_id:
        return url
    try:
        import image_ledger
        if image_ledger.claim_url(url, str(story_id)):
            return url
        for u in alts:
            if u != url and image_ledger.claim_url(u, str(story_id)):
                return u
        # every catalog image of this topic is claimed: the story gets its own generated card (og_lite), unique by construction
        EXHAUSTED["n"] += 1; EXHAUSTED["last"] = str(story_id)
        import og_lite
        u = og_lite.url(str(story_id), title)
        image_ledger.claim_url(u, str(story_id))
        return u
    except Exception:
        try:
            import og_lite
            return og_lite.url(str(story_id), title)
        except Exception:
            return url


def is_banned_share_url(url: str | None) -> bool:
    """True for the lowercase-b logo or the old typography /og/home.png fallback."""
    u = (url or "").lower()
    if "share-logo-1200" in u or "share-logo" in u:
        return True
    if "/og/home.png" in u or "/og/live.png" in u:
        return True
    return False


def _read_source(path: str) -> bytes:
    raw = Path(path).read_bytes()
    if path.endswith(".b64"):
        raw = base64.b64decode(raw)
    return raw


def frame_jpeg(src: bytes, quality: int = JPEG_QUALITY) -> bytes:
    """Cut a full-bleed 1200x630 (1.91:1) JPEG from a square catalog card.

    Scale to exactly 1200 wide, then take a 630 px tall window whose top is
    CROP_TOP (in 1200x1200 space), so the dot and two-line headline sit 40-50 px
    below the top edge (never clipped by X's own crop) and finish well above the
    bottom X_TITLE_STRIP. No dark floor, no bars: every output pixel is catalog art.
    A non-square source is scaled to width and the window is clamped inside it.
    """
    im = Image.open(io.BytesIO(src)).convert("RGB")
    w, h = im.size
    sh = max(HEIGHT, round(h * WIDTH / w))
    if (w, h) != (WIDTH, sh):
        im = im.resize((WIDTH, sh), Image.Resampling.LANCZOS)
    top = int(round(CROP_TOP * sh / SQUARE))
    top = max(0, min(top, sh - HEIGHT))
    im = im.crop((0, top, WIDTH, top + HEIGHT))
    q = quality
    body = b""
    while q >= 60:
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True, progressive=False, subsampling=0)
        body = buf.getvalue()
        if len(body) <= MAX_BYTES:
            return body
        q -= 8
    # Last resort: default subsampling shrinks further.
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=70, optimize=True)
    return buf.getvalue()


def baked_path(topic: str, variant: int) -> Path:
    return BAKED_DIR / topic / f"{int(variant):02d}.jpg"


def baked_bytes(topic: str, variant: int) -> bytes | None:
    """The pre-framed 1200x630 JPEG committed for this card, or None (never decodes or resizes anything)."""
    try:
        if _baked_version() != VERSION:
            return None
        body = baked_path(topic, variant).read_bytes()
    except OSError:
        return None
    if len(body) < 1024 or body[:2] != b"\xff\xd8" or len(body) > MAX_BYTES:
        return None
    return body


_BAKED_VER: list = []


def _baked_version() -> str | None:
    """VERSION the committed cards were framed for (og_topic_cards/VERSION). A framing change bumps VERSION, so stale files are ignored, not served."""
    if not _BAKED_VER:
        try:
            _BAKED_VER.append((BAKED_DIR / "VERSION").read_text().strip())
        except OSError:
            _BAKED_VER.append(None)
    return _BAKED_VER[0]


def render_bytes(topic: str, variant: int) -> bytes | None:
    srcs = _load_sources().get(topic) or []
    if not srcs:
        return None
    n = len(srcs)
    if variant < 1 or variant > n:
        return None
    key = (topic, variant, VERSION)
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None:
            _CACHE.move_to_end(key)
            return hit
    body = baked_bytes(topic, variant)
    if body is None:
        try:
            raw = _read_source(srcs[variant - 1])
            body = frame_jpeg(raw)
        except Exception:
            return None
    with _LOCK:
        _CACHE[key] = body
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)
    return body


_SUB_PATH_RE = re.compile(r"^/og/topic/([a-z]{2,20})/([a-z][a-z0-9]{1,23})/(\d{2})\.jpg$", re.I)


def handle_get(path, qs=None):
    p = (path or "").split("?", 1)[0]
    ms = _SUB_PATH_RE.fullmatch(p)
    if ms:   # /og/topic/<topic>/<sub>/<NN>.jpg: pre-framed 1200x630 subcategory art (topic_sub.py)
        try:
            import topic_sub
            body = topic_sub.jpeg(ms.group(1).lower(), ms.group(2).lower(), int(ms.group(3)))
        except Exception:
            body = None
        if not body:
            return 404, {"error": "not found"}, None
        return 200, body, "image/jpeg"
    m = _PATH_RE.fullmatch(p)
    if not m:
        return 404, {"error": "not found"}, None
    topic, var = m.group(1).lower(), int(m.group(2))
    if topic not in _TOPIC_SET:
        return 404, {"error": "not found"}, None
    body = render_bytes(topic, var)
    if not body:
        return 404, {"error": "not found"}, None
    return 200, body, "image/jpeg"


def handle_stream(path, qs, h):
    r = handle_get(path, qs)
    if r[0] != 200:
        return h.send(404, {"error": "not found"})
    body = r[1]
    etag = '"' + hashlib.sha1(body).hexdigest()[:16] + '"'
    if h.headers.get("If-None-Match") == etag:
        h.send_response(304)
        h.send_header("ETag", etag)
        h.send_header("Cache-Control", "public, max-age=86400")
        h.end_headers()
        return
    h.send_response(200)
    h.send_header("Content-Type", "image/jpeg")
    h.send_header("Content-Length", str(len(body)))
    h.send_header("Cache-Control", "public, max-age=86400")
    h.send_header("ETag", etag)
    h.send_header("X-Content-Type-Options", "nosniff")
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(body)


def jpeg_meta(url: str, alt: str = "BLACKOUT.NETWORK") -> str:
    """og:image + twitter:image tags. Every share card (topic catalog and core pages) is 1200x630."""
    u = html.escape(str(url or ""), quote=True)
    a = html.escape(str(alt or "BLACKOUT.NETWORK"), quote=True)
    return (
        f'<meta property="og:image" content="{u}">'
        f'<meta property="og:image:secure_url" content="{u}">'
        f'<meta property="og:image:type" content="{MIME}">'
        f'<meta property="og:image:width" content="1200">'
        f'<meta property="og:image:height" content="{HEIGHT}">'
        f'<meta property="og:image:alt" content="{a}">'
        f'<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:image" content="{u}">'
        f'<meta name="twitter:image:alt" content="{a}">'
    )


# ------------------------------------------------------------------ warm cache (Dec 3 2026, Matt t442u)
# A cold render decodes a 4096x4096 catalog JPEG and LANCZOS-resizes it: ~2 s on the 1c-2g plan, against ~60 ms warm. A story's share
# card is fetched by Twitterbot / iMessage / Slack within seconds of the post, so a cold variant is the slowest link in the card. Render every
# approved variant once, in the background, three minutes after boot (and again after any deploy), one card at a time and only while the process is not busy, so it never starves a request.
_PREWARM = {"started": False, "done": 0, "total": 0, "at": None}


def prewarm(step_s: float = 3.0, stop=None, busy_frac: float = 0.5, max_backoff: int = 20) -> int:
    """Render and cache every catalog card, one at a time. Returns how many it rendered. Safe to call any time.

    The web service has ONE core and is at ~100% for minutes after a boot (wire / map warm builds), so this yields: it sleeps step_s
    before each render and, while the whole process used more than busy_frac of that sleep's wall time, keeps waiting (up to max_backoff
    sleeps) instead of competing with visitors and the map build."""
    import time
    n = 0
    # Dec 3 2026 (t447u): a baked card is a file read, so only cards with no baked file need a background render. With the full set
    # committed the plan is empty and this thread never touches the CPU.
    plan = [(k, v) for k in TOPICS for v in range(1, variant_count(k) + 1) if not baked_path(k, v).is_file() or _baked_version() != VERSION]
    _PREWARM["total"] = len(plan)
    for k, v in plan:
        if stop is not None and stop():
            break
        with _LOCK:
            have = (k, v, VERSION) in _CACHE
        if not have:
            if step_s and step_s > 0:
                for _ in range(max(1, int(max_backoff))):
                    c0, w0 = time.process_time(), time.time()
                    time.sleep(step_s)
                    if (time.process_time() - c0) / max(1e-6, time.time() - w0) < busy_frac:
                        break
            if render_bytes(k, v):
                n += 1
        _PREWARM["done"] += 1
    _PREWARM["at"] = time.time()
    return n


def start_prewarm(delay_s: float = 180.0, step_s: float = 3.0):
    """Daemon thread: wait delay_s, then prewarm(). One per process. Kill switch BN_OG_PREWARM=0."""
    if os.environ.get("BN_OG_PREWARM", "1") == "0" or _PREWARM["started"]:
        return None
    _PREWARM["started"] = True
    import time

    def _run():
        try:
            time.sleep(delay_s)
            prewarm(step_s)
        except Exception:
            pass
    t = threading.Thread(target=_run, name="bn-og-prewarm", daemon=True)
    t.start()
    return t
