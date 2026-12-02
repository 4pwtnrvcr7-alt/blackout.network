"""Heat Map v3: the last good heat body, kept in memory and in one shared file (Dec 1 2026, Matt t180u).

Why: right after a deploy (or whenever heat_all.build() fails) signal_map._heat_build() used to fall back to the located-only
feed (a couple of hundred rows, none from the last 24 h) and cache THAT for 60 s, so /api/signal/map3?win=24h answered with 0 pins
and every Type chip read 0. Now:
  * settle() never lets a degraded body replace a good one: the last good body keeps being served (and the slot retries within ~20 s);
  * every good body is written, atomically (temp file + os.replace), to one shared JSON file so a restarted process, or another
    Gunicorn worker on the preview box, starts from the same full set instead of an empty one (cold start -> cached copy at once);
  * a degraded body with nothing good to fall back to is marked warming so the page says so instead of showing zeros.
Never writes anything but that one cache file. Kill switch: BN_MAP3_CACHE=0."""
import os, json, time, tempfile, threading

PATH = os.environ.get("BN_MAP3_CACHE_FILE") or os.path.join(tempfile.gettempdir(), "bn_map3_cache.json")
MIN_ROWS = 150            # a "good" body has at least this many rows (every Wire item of 7 days is thousands)
KEEP_RATIO = 0.5          # a new body with under half the rows of the last good one is treated as degraded (DB still hydrating)
MAX_AGE = 6 * 3600        # a cached good body older than this is not served in place of a failed build
WRITE_EVERY = 120         # seconds between file writes
_L = threading.Lock()
_G = {"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0}

def on():
    return os.environ.get("BN_MAP3_CACHE", "1") != "0"

def _rows(b):
    try: return len(b.get("rows") or [])
    except Exception: return 0

def is_good(b):
    return bool(b) and b.get("source") == "wire" and _rows(b) >= MIN_ROWS

def save(body, force=False):
    """Atomic write of one good body. Returns True when written."""
    now = time.time()
    with _L:
        _G["body"], _G["at"] = body, now
        if not force and now - _G["wrote"] < WRITE_EVERY: return False
        _G["wrote"] = now
    tmp = None
    try:
        d = os.path.dirname(PATH) or "."
        fd, tmp = tempfile.mkstemp(prefix=".bn_map3_", suffix=".tmp", dir=d)
        with os.fdopen(fd, "w") as f:
            json.dump({"saved": now, "body": body}, f, separators=(",", ":"))
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp, PATH); tmp = None
        try: _G["file_mtime"] = os.path.getmtime(PATH)
        except OSError: pass
        return True
    except Exception as ex:
        print("heat3_cache save:", str(ex)[:160], flush=True)
        return False
    finally:
        if tmp:
            try: os.unlink(tmp)
            except OSError: pass

def load():
    """The newest good body: this process's copy, or the shared file's when that is newer (another worker wrote it)."""
    with _L:
        mem, at, fm = _G["body"], _G["at"], _G["file_mtime"]
    try: mt = os.path.getmtime(PATH)
    except OSError: mt = 0.0
    if mt and mt > max(at, fm) + 0.5:
        try:
            with open(PATH) as f: j = json.load(f)
            b = j.get("body")
            if is_good(b) and time.time() - float(j.get("saved") or mt) < MAX_AGE:
                with _L: _G["body"], _G["at"], _G["file_mtime"] = b, float(j.get("saved") or mt), mt
                return b
        except Exception as ex:
            print("heat3_cache load:", str(ex)[:160], flush=True)
    if mem is not None and time.time() - at < MAX_AGE: return mem
    return None

def settle(body):
    """body just built by signal_map._heat_build -> (body_to_cache, degraded).
    degraded=True means the slot should retry soon (the body is a fallback or a half-hydrated DB)."""
    if not on(): return body, False
    good = load()
    if is_good(body) and (good is None or _rows(body) >= KEEP_RATIO * _rows(good)):
        save(body); return body, False
    if good is not None:
        return good, True
    return body, True       # nothing good yet: serve what we have, marked degraded (heat3 says "warming")

def cold():
    """A body to serve at once when this process has none (cold start / new worker), or None."""
    return load() if on() else None

# ---------------------------------------------------------------------------------------------------------------------------------
# Deploy seed (Dec 1 2026, Matt t181u "Nothing is loading"). A fresh Render instance starts with an empty Wire (the box pushes the Wire DB in over
# the first ~5 minutes), so for that long /map answered 40 s late with 200 pins instead of 1,300. The new instance asks the instance that is still
# serving (the public URL points at the old one until the switch-over) for its finished payload and serves it, merged with whatever it has built
# itself, until its own Wire is back. The asked side only answers when it is itself healthy (>= SEED_MIN rows), so an instance never seeds from itself.
SEED_MIN = 1000
SEED = {"cols": None, "rows": None, "at": 0.0, "ver": 0}
_SL = threading.Lock()

def seed_get():
    with _SL:
        if SEED["rows"] and time.time() - SEED["at"] < MAX_AGE: return SEED["cols"], SEED["rows"], SEED["ver"]
    return None

def seed_set(cols, rows):
    with _SL:
        SEED["cols"], SEED["rows"], SEED["at"], SEED["ver"] = cols, rows, time.time(), SEED["ver"] + 1

def seed_version():
    with _SL: return SEED["ver"] if SEED["rows"] else 0

def merge_seed(v, cols):
    """v = converted payload dict (rows in `cols`). When it holds far fewer rows than the seed, return a copy of v whose rows are the seed's
    plus any of v's own rows the seed lacks (newer stories). Otherwise v unchanged."""
    s = seed_get()
    if not s or not on(): return v
    scols, srows, _ = s
    if scols != cols or len(v.get("rows") or []) >= KEEP_RATIO * len(srows): return v
    seen = {r[0] for r in srows}
    extra = [r for r in v["rows"] if r[0] not in seen]
    out = dict(v); out["rows"] = list(srows) + extra; out["seeded"] = True
    return out

def _local_rows():
    try:
        import signal_map
        b = signal_map._HEAT.get("v")
        return len((b or {}).get("rows") or [])
    except Exception: return 0

def _seed_run():
    import urllib.request
    base = (os.environ.get("BN_MAP3_SEED_URL") or os.environ.get("BN_HANDOFF_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "https://blackout.network").rstrip("/")
    try:       # warm this process's own cache first (the first cold build is the slow one), so the first visitor never pays for it
        import signal_map, heat3
        signal_map.heat_payload(); heat3.payload({})
    except Exception as ex: print("heat3 seed prime:", str(ex)[:160], flush=True)
    t0 = time.time()
    while time.time() - t0 < 1800:
        if _local_rows() >= SEED_MIN * 2: return
        try:
            req = urllib.request.Request(base + "/api/signal/map3?win=all&seed=1", headers={"User-Agent": "bn-map3-seed/1.0", "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=150) as r: j = json.loads(r.read())
            # a newer instance answers {"seed": 1, ...} (or {"seed": 0} when it is itself empty); an older one ignores "seed" and sends the plain all-window payload
            if (j.get("seed") or "seed" not in j) and not (j.get("counts") or {}).get("warming") and len(j.get("rows") or []) >= SEED_MIN:
                seed_set(j["cols"], j["rows"]); print("heat3 seed: %d rows from %s" % (len(j["rows"]), base), flush=True); return
        except Exception as ex:
            print("heat3 seed try:", str(ex)[:120], flush=True)
        time.sleep(8)

def start_seed():
    """Called once from signal_map at import. Only on Render (or when BN_MAP3_SEED_URL is set); never in tests."""
    if not on() or not (os.environ.get("RENDER") or os.environ.get("BN_MAP3_SEED_URL")): return False
    threading.Thread(target=_seed_run, name="heat3_seed", daemon=True).start()
    return True
