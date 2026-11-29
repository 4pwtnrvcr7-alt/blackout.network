"""BLACKOUT.NETWORK scan speed-up v2 (ss2, Nov 29 2026). Same clustering result, far less CPU per scan.

ss1 (earlier today) cut ingest from 11-15 min to 3-5 min; most of what was left was assign_clusters comparing every new item with all
~61,000 pool rows (2.6 million comparisons) and re-tokenizing stored headlines on every comparison (scanner.toks caches only 50,000 titles).
ss2: (1) tokenizes and parses each pool row once and keeps it between scans (rebuilt only when the row changes), (2) a word index
finds only rows that can pass the scanner's own similarity rule (proof in _fast_assign), quake/NOAA/odd rows are always checked,
(3) loads the pool through the event_time index (same rows, same order), (4) one batched UPDATE. The final decision for every candidate
is still the exact copy of scanner.matches(), in the original order, first match wins. The pool itself is NOT shortened.
Safety: installs ONLY when the scanner's own functions (matches, assign_clusters, jacc, toks, dist_km, parse_t) have exactly the expected syntax
trees; otherwise it only adds timing log lines and changes nothing. Any error inside it falls back to the original function. Off switch:
BN_FAST_CLUSTER=0 or touch app/scan_speed_off. BN_SS_INDEXED_POOL=0 loads the pool with the scanner's own query instead.
It never touches scoring, rebuild_cluster, push.py, jets.py, config.json or the database schema. Log lines (logs/scanner.log): 'scan_speed: ...'."""
import bisect, collections, hashlib, inspect, io, os, sys, textwrap, threading, time, tokenize
from datetime import datetime, timedelta, timezone

VERSION = "ss2"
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
    """Exact copy of scanner.matches on parsed rows (jacc/toks on cached token sets: same numbers)."""
    A, B = n.tk, o.tk
    jacc = lambda a, b: (len(A & B) / len(A | B) if A and B else 0)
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
    shared = len(A & B)
    return j >= 0.5 or (shared >= 4 and j >= 0.2)

_TOKC = {}
def _tk(S, s):
    """scanner.toks(s) as a frozenset, cached for the whole process (toks is a pure function of the title; its own cache holds only 50,000
    titles, smaller than the pool, so it was re-tokenizing every stored headline on every comparison)."""
    t = _TOKC.get(s)
    if t is None:
        if len(_TOKC) > 400000: _TOKC.clear()
        t = _TOKC[s] = frozenset(S.toks(s))
    return t

_COLS = "id, cluster_id, category, title, event_time, lat, lon, family, extra"
# Same rows as the scanner's "WHERE COALESCE(event_time, first_seen) >= ?" in the same (rowid) order, but able to use ix_alerts_time instead of
# reading the whole table: COALESCE(e, f) >= lo  <=>  (e IS NOT NULL AND e >= lo) OR (e IS NULL AND f >= lo).
_POOL_SQL = ("SELECT rowid AS _rid, " + _COLS + " FROM alerts WHERE event_time >= ? UNION ALL "
             "SELECT rowid AS _rid, " + _COLS + " FROM alerts WHERE event_time IS NULL AND first_seen >= ?")   # sorted by rowid in Python
_POOL_SQL_OLD = "SELECT " + _COLS + " FROM alerts WHERE COALESCE(event_time, first_seen) >= ?"
USE_INDEXED_POOL = os.environ.get("BN_SS_INDEXED_POOL", "1") != "0"

_TMC = {}
def _tm(S, s):
    """_us(parse_t(s)) cached per event_time string (pure function of the string)."""
    try: return _TMC[s]
    except KeyError: pass
    if len(_TMC) > 400000: _TMC.clear()
    v = _TMC[s] = _us(S, s)
    return v

class _R2(_R):
    __slots__ = ("tk", "q", "e", "odd", "sig")
    def __init__(self, S, r):
        self.id, self.cid, self.cat, self.title, et, self.lat, self.lon, self.fam, self.raw = r[1:10]
        self.tm = _tm(S, et); self._ex = None
        self.tk = _tk(S, self.title)
        self.q = self.e = self.odd = False
        try: ex = self.ex
        except Exception: ex = None
        if not isinstance(ex, dict): self.odd = True       # bad or non-object extra: always compared, so it raises exactly where the original does
        else: self.q = bool(ex.get("mag")); self.e = bool(self.fam == "NOAA" and ex.get("event"))

_PC = {"key": None, "rows": {}, "inv": {}}      # pool rows + word index kept between scans (rebuilt only for rows that changed)

def _fast_assign(S, c, new_items):
    """Same result as scanner.assign_clusters. Why the shortcut is exact: scanner.matches() returns True only if
    (a) one side has a truthy extra.mag: then both event times exist and are within 3 h (quake rules), or
    (b) both sides are NOAA rows with a truthy extra.event, or otherwise
    (c) jacc(titles) >= 0.2 (every remaining branch needs j >= 0.2, 0.25, 0.5 or 0.6), and always |time difference| <= WINDOW_H when both exist.
    For (c): j = s / (|A| + |B| - s) with s shared words; s <= |B| gives s >= |A| / 5, so with k = ceil(|A| / 5) any such row shares a word
    with the |A| - k + 1 rarest words of A (prefix filter). Those rows get the exact j (same float as jacc()). Odd rows (extra not a JSON
    object) and rows outside the pool query are always compared. Candidates are checked in the original pool order (rowid order, which is
    the order of the scanner's full-table scan) with the exact matches() copy; first match wins."""
    T0 = time.time()
    WH_US = int(S.WINDOW_H * 3600 * 1000000); W3 = 3 * 3600 * 1000000
    lo = S.iso(S.now() - timedelta(hours=S.WINDOW_H * 2 + 24))
    cur = c.cursor(); cur.row_factory = None
    if USE_INDEXED_POOL: cur.execute(_POOL_SQL, (lo, lo))
    else: cur.execute("SELECT rowid, " + _COLS + " FROM alerts WHERE COALESCE(event_time, first_seen) >= ?", (lo,))
    rows = cur.fetchall()
    if USE_INDEXED_POOL: rows.sort(key=lambda r: r[0])
    last = -1
    for r in rows:
        if r[0] <= last: raise ValueError("pool rows not in rowid order")
        last = r[0]
    key = (os.path.abspath(str(S.DB)), id(S))
    if _PC["key"] != key: _PC.update(key=key, rows={}, inv={})
    cache = _PC["rows"]; inv = _PC["inv"]
    pool = {}; idx = {}; qk = []; noaa = []; odd = []; tms = []; built = 0
    for r in rows:
        rid = r[0]; o = cache.get(rid); sig = r[1:2] + r[3:10]
        if o is None or o.sig != sig:
            if o is not None:
                for w in o.tk: inv[w].discard(rid)
            o = _R2(S, r); o.sig = sig; cache[rid] = o; built += 1
            for w in o.tk:
                st = inv.get(w)
                if st is None: inv[w] = {rid}
                else: st.add(rid)
        o.cid = r[2]; pool[rid] = o; idx[o.id] = rid
        if o.q and o.tm is not None: qk.append((o.tm, rid))
        if o.e: noaa.append(rid)
        if o.odd: odd.append(rid)
    if len(cache) != len(pool):
        for rid in [k for k in cache if k not in pool]:
            for w in cache.pop(rid).tk:
                st = inv.get(w)
                if st is not None:
                    st.discard(rid)
                    if not st: del inv[w]
    qk.sort(); qk_t = [t for t, _ in qk]; qk_r = [q for _, q in qk]
    tm_t = tm_r = None
    ext = []; nxt = last + 1                          # rows not in the pool query, appended after it like the original
    T1 = time.time()
    touched = set(); pairs = 0; ups = []; full = 0
    for n0 in new_items:
        p = idx.get(n0["id"])
        if p is not None: n = pool[p]
        else:
            cur.execute("SELECT 0, " + _COLS + " FROM alerts WHERE id=?", (n0["id"],)); r = cur.fetchone()
            if r is None: raise ValueError("new row missing")
            n = _R2(S, r)
        cid = None; tn = n.tm
        if n.odd:
            cand = list(pool); full += 1
        elif n.q:                                    # quake-typed new row: only rows with a time within 3 h can match
            cs = list(odd) + ext
            if tn is not None:
                if tm_t is None:
                    tl = sorted((o.tm, q) for q, o in pool.items() if o.tm is not None and q <= last)
                    tm_t = [t for t, _ in tl]; tm_r = [q for _, q in tl]
                cs.extend(tm_r[bisect.bisect_left(tm_t, tn - W3):bisect.bisect_right(tm_t, tn + W3)])
            cand = sorted(set(cs)); full += 1
        else:
            A = n.tk; la = len(A); cs = []
            if la:
                k = -(-la // 5); cu = set()
                for w in sorted(A, key=lambda w: len(inv.get(w, ())))[:la - k + 1]:
                    st = inv.get(w)
                    if st: cu |= st
                for q in cu:
                    o = pool[q]; to = o.tm
                    if tn is not None and to is not None and abs(tn - to) > WH_US: continue
                    B = o.tk; s = len(A & B)
                    if s and s / (la + len(B) - s) >= 0.2: cs.append(q)
            if tn is not None and n.lat is not None and n.lon is not None:   # rule (a) with o as the quake row needs n's time and place
                cs.extend(qk_r[bisect.bisect_left(qk_t, tn - W3):bisect.bisect_right(qk_t, tn + W3)])
            if n.e: cs.extend(noaa)
            cs.extend(odd); cs.extend(ext)
            cand = sorted(set(cs))
        for q in cand:
            o = pool[q]
            if o.id == n.id or not o.cid: continue
            to = o.tm
            if tn is not None and to is not None and abs(tn - to) > WH_US: continue
            pairs += 1
            if _matches(S, n, o, WH_US): cid = o.cid; break
        cid = cid or n.id
        ups.append((cid, n.id))
        n.cid = cid
        if p is None:
            have = idx.get(n.id)
            if have is not None: pool[have].cid = cid
            else: pool[nxt] = n; idx[n.id] = nxt; ext.append(nxt); nxt += 1
        touched.add(cid)
    T2 = time.time()
    c.executemany("UPDATE alerts SET cluster_id=? WHERE id=?", ups)
    T3 = time.time()
    return touched, len(pool), pairs, (T1 - T0, T2 - T1, T3 - T2, full, built)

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
                touched, npool, pairs, tm = _fast_assign(S, c, new_items)
                log(f"assign_clusters fast: {len(new_items)} new x {npool} pool, {pairs} comparisons, {time.time() - t0:.1f} s "
                    f"(load {tm[0]:.1f} s, {tm[4]} rows tokenized, match {tm[1]:.1f} s, save {tm[2]:.1f} s, {tm[3]} new quake/odd rows) [{VERSION}]")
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
