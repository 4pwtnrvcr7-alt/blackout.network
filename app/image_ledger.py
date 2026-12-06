"""No duplicate imagery, ever (Matt t615u, Dec 5 2026).

Once an image has been on an @BLKOUTNTW post or a /wire/<id> share card it is never used for another story: not the same file (sha256), not the
same URL (a topic-catalog card), and not a near-duplicate (64-bit dHash + 64-bit DCT pHash, Hamming distance).

One ledger, on the web node's persistent disk (/var/data/image_ledger.db, sqlite), so it survives scanner restarts and deploys.
  * web: topic_og.story_image_url claims a catalog URL for one story; a second story gets its own story card (/og/wire/<id>.png) instead.
  * scanner (x7): POST /internal/x7/ledger (BN_WORKER_SECRET-signed) to check a candidate before posting and to add what was posted;
    first boot seeds it from @BLKOUTNTW's own media and link-card og:images.
"""
import io, math, os, re, sqlite3, threading, time

DIRS = ("/var/data",)          # the web persistent disk only; nowhere else (a dev clone or the disk-less scanner never writes a ledger)
DH_NEAR = 4          # dHash bits: at or under this is the same picture
DH_MAYBE = 10        # ... or under this when the pHash agrees too
PH_NEAR = 10
_LK = threading.RLock()
_DB = {}


# ------------------------------------------------------------------ perceptual hashes (Pillow only)
def _gray(b, w, h):
    from PIL import Image
    im = Image.open(io.BytesIO(b)) if isinstance(b, (bytes, bytearray)) else b
    return im.convert("L").resize((w, h), Image.LANCZOS)


def dhash(b):
    """64-bit difference hash."""
    g = list(_gray(b, 9, 8).getdata())
    v = 0
    for y in range(8):
        for x in range(8):
            v = (v << 1) | (1 if g[y * 9 + x] > g[y * 9 + x + 1] else 0)
    return v


_COS = [[math.cos(math.pi * (2 * x + 1) * u / 64.0) for x in range(32)] for u in range(8)]


def phash(b):
    """64-bit DCT perceptual hash (top-left 8x8 of a 32x32 DCT, median threshold, DC excluded from the median)."""
    g = list(_gray(b, 32, 32).getdata())
    rows = [[sum(_COS[u][x] * g[y * 32 + x] for x in range(32)) for u in range(8)] for y in range(32)]
    co = [[sum(_COS[v][y] * rows[y][u] for y in range(32)) for u in range(8)] for v in range(8)]
    flat = [co[v][u] for v in range(8) for u in range(8)]
    med = sorted(flat[1:])[31]
    out = 0
    for f in flat: out = (out << 1) | (1 if f > med else 0)
    return out


def hashes(b):
    try: return dhash(b), phash(b)
    except Exception: return None, None


def ham(a, b):
    return bin((int(a) ^ int(b)) & 0xFFFFFFFFFFFFFFFF).count("1")


def near(dh1, ph1, dh2, ph2):
    if dh1 is None or dh2 is None: return False
    d = ham(dh1, dh2)
    if d <= DH_NEAR: return True
    return d <= DH_MAYBE and ph1 is not None and ph2 is not None and ham(ph1, ph2) <= PH_NEAR


def url_key(u):
    """Ledger key for an image URL: the path only (no host, no ?v= cache buster), so one catalog file is one key."""
    u = str(u or "").strip()
    u = re.sub(r"^https?://[^/]+", "", u)
    return u.split("?", 1)[0].split("#", 1)[0].lower()


def _s64(v):
    if v is None: return None
    v = int(v) & 0xFFFFFFFFFFFFFFFF
    return v - (1 << 64) if v >= (1 << 63) else v


def _u64(v):
    return None if v is None else int(v) & 0xFFFFFFFFFFFFFFFF


# ------------------------------------------------------------------ store (web node)
def _path():
    p = os.environ.get("BN_IMAGE_LEDGER")
    if p: return p
    for d in DIRS:
        if os.path.isdir(d) and os.access(d, os.W_OK): return os.path.join(d, "image_ledger.db")
    return None


def _db():
    p = _path()
    if not p: return None
    with _LK:
        con = _DB.get(p)
        if con is None:
            con = sqlite3.connect(p, timeout=5, check_same_thread=False)
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("CREATE TABLE IF NOT EXISTS img (id INTEGER PRIMARY KEY, url TEXT, sha TEXT, story TEXT, dh INTEGER, ph INTEGER, src TEXT, ts INTEGER)")
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS img_url ON img(url) WHERE url != ''")
            con.execute("CREATE INDEX IF NOT EXISTS img_sha ON img(sha)")
            con.execute("CREATE INDEX IF NOT EXISTS img_story ON img(story)")
            con.commit(); _DB[p] = con
        return con


def add(url="", sha="", story="", dh=None, ph=None, src=""):
    """Record one used image. The first story to use a URL keeps it. True when the ledger is writable."""
    con = _db()
    if con is None: return False
    k = url_key(url)
    with _LK:
        try:
            if k:
                con.execute("INSERT OR IGNORE INTO img(url, sha, story, dh, ph, src, ts) VALUES(?,?,?,?,?,?,?)",
                            (k, sha or "", story or "", _s64(dh), _s64(ph), src or "", int(time.time())))
                if dh is not None:      # a claim made before the bytes existed (claim_url) gets its hashes now
                    con.execute("UPDATE img SET sha=?, dh=?, ph=?, src=? WHERE url=? AND story=? AND dh IS NULL", (sha or "", _s64(dh), _s64(ph), src or "", k, story or ""))
            else:
                if sha and con.execute("SELECT 1 FROM img WHERE sha=? AND story=?", (sha, story or "")).fetchone(): return True
                con.execute("INSERT INTO img(url, sha, story, dh, ph, src, ts) VALUES('',?,?,?,?,?,?)",
                            (sha or "", story or "", _s64(dh), _s64(ph), src or "", int(time.time())))
            con.commit(); return True
        except sqlite3.Error:
            return False


def owner(url):
    con = _db()
    if con is None: return None
    with _LK:
        r = con.execute("SELECT story FROM img WHERE url=?", (url_key(url),)).fetchone()
    return r[0] if r else None


def claim_url(url, story):
    """Web share cards: True when this story may show this catalog URL (unused, or already this story's). Claims it on first use.
    When the ledger cannot be opened, True (the page must still render); the scanner checks again before anything posts."""
    k = url_key(url)
    if not k or not story: return True
    con = _db()
    if con is None: return True
    with _LK:
        try:
            r = con.execute("SELECT story FROM img WHERE url=?", (k,)).fetchone()
            if r: return r[0] == story
            con.execute("INSERT OR IGNORE INTO img(url, sha, story, dh, ph, src, ts) VALUES(?,?,?,?,?,?,?)", (k, "", story, None, None, "wire_share", int(time.time())))
            con.commit()
            r = con.execute("SELECT story FROM img WHERE url=?", (k,)).fetchone()
            return bool(r and r[0] == story)
        except sqlite3.Error:
            return True


def find_dup(url="", sha="", dh=None, ph=None, story=""):
    """The ledger row this candidate duplicates for ANOTHER story (url / sha / near hash), else None."""
    con = _db()
    if con is None: return None
    k = url_key(url)
    with _LK:
        if k:
            r = con.execute("SELECT url, sha, story, dh, ph, src, ts FROM img WHERE url=? AND story!=?", (k, story or "")).fetchone()
            if r: return _row(r, "url")
        if sha:
            r = con.execute("SELECT url, sha, story, dh, ph, src, ts FROM img WHERE sha=? AND story!=?", (sha, story or "")).fetchone()
            if r: return _row(r, "sha")
        if dh is not None:
            for r in con.execute("SELECT url, sha, story, dh, ph, src, ts FROM img WHERE dh IS NOT NULL AND story!=?", (story or "",)):
                if near(dh, ph, _u64(r[3]), _u64(r[4])): return _row(r, "near-duplicate")
    return None


def _row(r, why):
    return {"url": r[0], "sha": r[1], "story": r[2], "dh": _u64(r[3]), "ph": _u64(r[4]), "src": r[5], "ts": r[6], "why": why}


def count():
    con = _db()
    if con is None: return 0
    with _LK: return con.execute("SELECT COUNT(*) FROM img").fetchone()[0]


def handle(payload):
    """POST /internal/x7/ledger (scanner-signed). kinds: check {url, sha, dh, ph, story} -> {dup}; add {items: [...]} -> {added}; count."""
    p = payload or {}
    kind = p.get("kind")
    if kind == "check":
        return 200, {"dup": find_dup(p.get("url") or "", p.get("sha") or "", p.get("dh"), p.get("ph"), p.get("story") or ""), "n": count()}
    if kind == "add":
        items = p.get("items") if isinstance(p.get("items"), list) else []
        n = 0
        for it in items[:500]:
            if not isinstance(it, dict): continue
            if add(it.get("url") or "", it.get("sha") or "", it.get("story") or "", it.get("dh"), it.get("ph"), it.get("src") or ""): n += 1
        return 200, {"added": n, "n": count()}
    if kind == "count":
        return 200, {"n": count()}
    return 400, {"error": "unknown kind"}
