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
