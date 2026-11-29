"""BLACKOUT.NETWORK scan speed-up (Nov 29 2026). Same clustering result, much less CPU per scan.

Why: a full scan spends ~1 minute fetching and then 10-14 minutes inside ingest_items(), before its single commit. assign_clusters() compares
every NEW item against every alert of the last 48 h (about 50,000), and each comparison (scanner.matches) parses two JSON blobs and two
timestamps. Items only match within WINDOW_H hours, so three quarters of those comparisons are wasted, and the JSON/time parsing repeats.
What this does: replaces scanner.assign_clusters with an equivalent that (1) parses every pool row's time and extra JSON once, (2) skips rows
outside the WINDOW_H window (matches() returns False for them anyway), (3) runs an exact copy of matches() on what is left.
Safety: it installs ONLY when the scanner's own functions (matches, assign_clusters, jacc, toks, dist_km, parse_t) have exactly the expected syntax
trees; otherwise it only adds timing log lines and changes nothing. Any error inside it falls back to the original function. Off switch:
BN_FAST_CLUSTER=0 or touch app/scan_speed_off. It never touches scoring, rebuild_cluster, push.py, jets.py, config.json or the database schema.
Log lines (logs/scanner.log): 'scan_speed: ...'."""
import collections, hashlib, inspect, io, os, sys, textwrap, threading, time, tokenize
from datetime import datetime, timedelta, timezone

VERSION = "ss1"
_EXPECT_SHA = {
    "matches": "c98907ec0d31d0a92c4893ffbd8bbb965f22b013743c92daaf9a56340fa11563",
    "assign_clusters": "c2f1348c53f93a9bb37a9f7f1e6b54fea82349b3502ee86fbf498c7df4c876a7",
    "jacc": "068bd5476e3626188f7f09aa3ea85e413a3ac18fab003627d1c99051349c2d57",
    "toks": "666dd3cf46d67813c009c7330b146bd0bf54ee135ddeb2f20d154b17327f84f5",
    "dist_km": "f6780399d9b6ba1ef0eb2da9aec0c0f2c1400b4019d83b38bd03c7e776c1fa2d",
    "parse_t": "2cbf3cfcf534f1936f91419e6d76fb9da9c5702e665154abe71aa6be2b18784c"
}
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_US = timedelta(microseconds=1)

def log(msg): print(f"scan_speed: {msg}", flush=True)

def _tok_sha(fn):
    """sha256 of the function's code tokens (comments and blank lines ignored; same on every Python 3 version)."""
    src = textwrap.dedent(inspect.getsource(fn))
    toks = [t.string for t in tokenize.generate_tokens(io.StringIO(src).readline) if t.type in (tokenize.NAME, tokenize.OP, tokenize.NUMBER, tokenize.STRING)]
    return hashlib.sha256("\x00".join(toks).encode()).hexdigest()

def _us(S, t):
    d = S.parse_t(t)
    return None if d is None else (d - _EPOCH) // _US

class _R:
    """One alert row with its time and extra parsed once."""
    __slots__ = ("id", "cid", "cat", "title", "tm", "lat", "lon", "fam", "raw", "_ex")
    def __init__(self, S, r):
        self.id = r["id"]; self.cid = r.get("cluster_id"); self.cat = r["category"]; self.title = r["title"]
        self.tm = _us(S, r["event_time"]); self.lat = r["lat"]; self.lon = r["lon"]; self.fam = r["family"]; self.raw = r["extra"]; self._ex = None
    @property
    def ex(self):
        if self._ex is None:
            import json
            self._ex = json.loads(self.raw or "{}")
        return self._ex

def _matches(S, n, o, WH_US):
    """Exact copy of scanner.matches on parsed rows."""
    jacc = S.jacc
    if n.cat != o.cat and jacc(n.title, o.title) < 0.6: return False
    tn, to = n.tm, o.tm
    if tn is not None and to is not None and abs(tn - to) > WH_US: return False
    en, eo = n.ex, o.ex
    hasgeo = None not in (n.lat, n.lon, o.lat, o.lon)
    mn, mo = en.get("mag"), eo.get("mag")
    if mn and mo:
        if not (tn is not None and to is not None and abs(tn - to) <= 3600 * 1000000): return False
        if hasgeo and S.dist_km(n.lat, n.lon, o.lat, o.lon) > 200: return False
        return abs(mn - mo) <= 0.7 and (hasgeo or jacc(n.title, o.title) >= 0.2)
    if mn or mo:
        if not hasgeo: return False
        return bool((tn is not None and to is not None and abs(tn - to) <= 3 * 3600 * 1000000) and S.dist_km(n.lat, n.lon, o.lat, o.lon) < 150 and "earthquake" in (n.title + o.title).lower())
    if n.fam == o.fam == "NOAA" and en.get("event") and eo.get("event"):
        if en["event"] != eo["event"]: return False
        if en.get("sender") and en.get("sender") == eo.get("sender"): return True
        return bool(hasgeo and S.dist_km(n.lat, n.lon, o.lat, o.lon) < 60)
    j = jacc(n.title, o.title)
    if hasgeo:
        return S.dist_km(n.lat, n.lon, o.lat, o.lon) < 400 and j >= 0.25
    shared = len(S.toks(n.title) & S.toks(o.title))
    return j >= 0.5 or (shared >= 4 and j >= 0.2)

def _fast_assign(S, c, new_items):
    WH_US = int(S.WINDOW_H * 3600 * 1000000)
    lo = S.iso(S.now() - timedelta(hours=S.WINDOW_H * 2 + 24))
    pool = [_R(S, dict(r)) for r in c.execute("SELECT * FROM alerts WHERE COALESCE(event_time, first_seen) >= ?", (lo,))]
    idx = {r.id: r for r in pool}
    touched = set(); pairs = 0
    for n0 in new_items:
        row = dict(c.execute("SELECT * FROM alerts WHERE id=?", (n0["id"],)).fetchone())
        n = _R(S, row)
        cid = None; tn = n.tm
        for o in pool:
            if o.id == n.id or not o.cid: continue
            to = o.tm
            if tn is not None and to is not None and abs(tn - to) > WH_US: continue
            pairs += 1
            if _matches(S, n, o, WH_US): cid = o.cid; break
        cid = cid or n.id
        c.execute("UPDATE alerts SET cluster_id=? WHERE id=?", (cid, n.id))
        n.cid = cid
        have = idx.get(n.id)
        if have is not None: have.cid = cid
        else: pool.append(n); idx[n.id] = n
        touched.add(cid)
    return touched, len(pool), pairs

_PROF = {"ident": None, "hist": collections.Counter(), "n": 0, "thread": None}
def _sampler():
    """Poor-man's profiler: twice a second, note which line the scan thread is on while it is inside ingest_items()."""
    while True:
        time.sleep(0.5)
        ident = _PROF["ident"]
        if ident is None: continue
        try:
            f = sys._current_frames().get(ident); parts = []
            while f is not None and len(parts) < 2:
                co = f.f_code; parts.append(f"{os.path.basename(co.co_filename)}:{co.co_name}:{f.f_lineno}"); f = f.f_back
            if parts:
                _PROF["hist"][" <- ".join(parts)] += 1; _PROF["n"] += 1
        except Exception: pass

def _profile_line():
    n = _PROF["n"]; h = _PROF["hist"].most_common(6); _PROF["hist"] = collections.Counter(); _PROF["n"] = 0
    if not n: return "no profile samples (ingest shorter than 0.5 s)"
    return f"ingest time went to ({n} samples): " + " | ".join(f"{100 * v // n}% {k}" for k, v in h)

def install(S):
    """Called from sources_registry.apply(). Returns 'fast', 'timing-only' or 'off'."""
    here = os.path.dirname(os.path.abspath(__file__))
    if os.environ.get("BN_FAST_CLUSTER", "1") == "0" or os.path.exists(os.path.join(here, "scan_speed_off")):
        log("off (BN_FAST_CLUSTER=0 or app/scan_speed_off)"); return "off"
    orig_assign, orig_ingest = S.assign_clusters, S.ingest_items
    ok = True; why = ""
    try:
        for name, want in _EXPECT_SHA.items():
            got = _tok_sha(getattr(S, name))
            if got != want: ok = False; why += f" {name}"
    except Exception as ex:
        ok = False; why = f" check failed ({type(ex).__name__}: {str(ex)[:80]})"
    if ok:
        def assign(c, new_items):
            t0 = time.time()
            try:
                touched, npool, pairs = _fast_assign(S, c, new_items)
                log(f"assign_clusters fast: {len(new_items)} new x {npool} pool, {pairs} comparisons, {time.time() - t0:.1f} s")
                return touched
            except Exception as ex:
                log(f"fast assign failed ({type(ex).__name__}: {str(ex)[:120]}); using the original"); return orig_assign(c, new_items)
    else:
        log("scanner functions differ from the reviewed version (" + why.strip() + "); NOT replacing assign_clusters, timing only")
        def assign(c, new_items):
            t0 = time.time(); r = orig_assign(c, new_items)
            log(f"assign_clusters original: {len(new_items)} new, {time.time() - t0:.1f} s"); return r
    def ingest(c, allitems):
        t0 = time.time(); _PROF["ident"] = threading.get_ident()
        try: r = orig_ingest(c, allitems)
        finally: _PROF["ident"] = None
        log(f"ingest_items: {len(allitems)} items ({len(r)} new) in {time.time() - t0:.1f} s")
        log(_profile_line())
        return r
    if _PROF["thread"] is None or not _PROF["thread"].is_alive():
        _PROF["thread"] = threading.Thread(target=_sampler, name="scan_speed_prof", daemon=True); _PROF["thread"].start()
    S.assign_clusters = assign; S.ingest_items = ingest
    log(f"{VERSION} installed: {'fast clustering ON' if ok else 'timing only'}")
    return "fast" if ok else "timing-only"
