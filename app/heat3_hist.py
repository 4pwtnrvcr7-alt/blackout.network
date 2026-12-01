"""Heat Map v3 historical backfill (preview only, Dec 1 2026, Matt t168u: "Should have historical data. Only 7 pins so far.").

Why: the Render preview has an ephemeral disk, so every deploy starts the Wire store (blackout.db) nearly empty and /map showed a handful
of pins until the cloud hub refilled it. This module gives /map a rich, honest pin field from the first request after a deploy:

  recent   the live site's own heat feed (https://blackout.network/api/signal/heat, positions it already resolved) for the last 7 days,
           enriched with each story's summary / type / region from the live Wire timeline (/api/wire_tl pages). Refreshed every
           10 minutes by one background thread.
  older    stories older than 7 days that carry real source coordinates (USGS / GDACS / EONET archive items and the few older live
           stories). A bundled seed (heat3_hist_seed.json.gz.b64, built by tools/build_heat3_hist_seed.py from the live Wire timeline)
           is loaded at once; the thread tops it up with the live site's rank 7+ stories.

Every backfilled row passes the SAME rules as local rows (heat3.located: finite, not (0,0), exact/approx, named non-generic place,
no country-centre pin labeled with a county or city) plus a country-centre proximity check for rows that only carry raw coordinates.
Local rows always win a duplicate (same id or same headline). Never writes a Wire database, never geocodes, never scores.
Only active on the preview (BN_PREVIEW_TOKEN set) or with BN_MAP3_HIST=1; BN_MAP3_HIST=0 turns it off. The live site never runs it."""
import base64, gzip, json, math, os, re, threading, time, urllib.request, urllib.parse
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
SEED = os.path.join(BASE, "heat3_hist_seed.json.gz.b64")
CACHE = os.environ.get("BN_MAP3_HIST_CACHE") or os.path.join(BASE, "heat3_hist_cache.json.gz")
SRC = (os.environ.get("BN_MAP3_HIST_SRC") or "https://blackout.network").rstrip("/")
UA = "BLACKOUT.NETWORK preview heat map backfill (+https://blackout.network)"
RECENT_DAYS = 7
REFRESH_S = 600
_LK = threading.Lock()
_S = {"recent": {}, "old": {}, "total": 0, "ver": 0, "t": None, "err": None, "started": False, "seed": 0, "loaded_cache": False}
_CC = {}

def on():
    v = os.environ.get("BN_MAP3_HIST")
    if v is not None and v != "": return v != "0"
    return bool(os.environ.get("BN_PREVIEW_TOKEN"))

def _host(url):
    try: return (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception: return ""

def self_src(src=None):
    """True when an HTTP backfill would request this same process (a self-loop).
    On live https://blackout.network the default SRC *is* this site, so backfill is always refused.
    Preview may still read the live site: that host is different, and BN_PREVIEW_TOKEN is set."""
    host = _host(src or SRC)
    if not host: return True
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"): return True
    if not os.environ.get("BN_PREVIEW_TOKEN") and host in ("blackout.network", "www.blackout.network"):
        return True
    me = []
    for ev in ("RENDER_EXTERNAL_HOSTNAME", "BN_PUBLIC_HOST", "BN_SITE_HOST"):
        h = (os.environ.get(ev) or "").lower().split(":")[0].strip()
        if h: me.append(h)
    return host in me

def _iso(d): return d.strftime("%Y-%m-%dT%H:%M:%SZ")
def _now(): return datetime.now(timezone.utc)
def _tkey(title):
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())[:90]

# ---------------------------------------------------------------- rules shared with heat3
def _centres():
    if "c" not in _CC:
        out = []
        try:
            d = json.load(open(os.path.join(BASE, "heatmap_data", "countries.json")))
            for iso2, c in d.items():
                lab = c.get("label")
                if lab: out.append((float(lab[0]), float(lab[1]), {(c.get("name") or "").lower(), *[(n or "").lower() for n in (c.get("ne_names") or [])]}))
        except Exception:
            pass
        _CC["c"] = out
    return _CC["c"]

def centre_mismatch(lat, lon, place):
    """True when the point sits on a country's centre label but the place names something smaller (a county, parish, city)."""
    p = (place or "").strip().lower()
    for clat, clon, names in _centres():
        if abs(lat - clat) <= 0.02 and abs(lon - clon) <= 0.02:
            return p not in names
    return False

def row_from_tl(it):
    """One live-Wire-timeline item (/api/wire_tl shape) that carries source coordinates -> a map3 row, or None."""
    import heat3
    try:
        lat, lon = it.get("lat"), it.get("lon")
        place = (it.get("loc") or "").strip()
        if lat is None or lon is None or not place or re.fullmatch(r"[A-Z]{2}", place): return None
        if not heat3.honest(lat, lon, "exact", "point", place, it.get("h") or ""): return None
        lat, lon = round(float(lat), 4), round(float(lon), 4)
        if centre_mismatch(lat, lon, place): return None
        links = it.get("l") or []
        ln = links[0] if links and isinstance(links[0], dict) else {}
        src = (it.get("src") or [ln.get("s") or ""])
        g = ""
        try:
            import wire_timeline as WT
            g = WT._reg_ll(lat, lon) or ""          # by coordinates: the place name alone misleads ("New Ireland" is not Europe)
        except Exception:
            g = ""
        return [it["id"], lat, lon, max(0, min(10, int(it.get("r") or 0))), it.get("k") or "other", g if g and g != "gl" else (it.get("g") or ""), it.get("t") or "",
                (it.get("h") or "")[:220], place[:120], (src[0] if src else "")[:60], (ln.get("u") or "")[:500], "point", it.get("fs") or it.get("t") or "",
                (it.get("s") or "")[:240]]
    except Exception:
        return None

# ---------------------------------------------------------------- fetching
def _get(path, timeout=20):
    if self_src():
        raise RuntimeError("heat3_hist refused a self-HTTP request to " + SRC)
    req = urllib.request.Request(SRC + path, headers={"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout or 20) as r:
        b = r.read()
        if r.headers.get("Content-Encoding") == "gzip": b = gzip.decompress(b)
    return json.loads(b.decode("utf-8", "replace"))

def _tl_pages(extra, before, stop_t="", max_pages=80, pause=0.12):
    cur = before
    for _ in range(max_pages):
        d = _get("/api/wire_tl?limit=200" + (("&before=" + urllib.parse.quote(cur)) if cur else "") + extra, timeout=90)
        its = d.get("items") or []
        yield its
        if d.get("end") or not d.get("next") or not its: return
        cur = d["next"]
        if stop_t and its[-1].get("t", "") < stop_t: return
        time.sleep(pause)

_SUMM = {}
def _summaries(cut):
    """id -> (summary, type key, region key) for every live-Wire story newer than cut. The first call reads the 7 days once (about 55 small
    pages, 0.3 s apart); later calls stop at the first page that is mostly known, so the live site sees a page or two every 10 minutes."""
    for pg, its in enumerate(_tl_pages("", None, stop_t=cut, max_pages=90, pause=0.3)):
        known = 0
        for it in its:
            if (it.get("t") or "") >= cut:
                if it["id"] in _SUMM: known += 1
                _SUMM[it["id"]] = (it.get("s") or "", it.get("k") or "", it.get("g") or "")
        if _SUMM and known >= 0.9 * max(1, len(its)) and pg >= 0 and len(_SUMM) > 200: break
    for i in [i for i, v in list(_SUMM.items()) if len(_SUMM) > 20000][:5000]: _SUMM.pop(i, None)
    return dict(_SUMM)

def refresh_recent():
    import heat3
    now = _now(); cut = _iso(now - timedelta(days=RECENT_DAYS))
    body = _get("/api/signal/heat", timeout=20)
    conv = heat3.convert(body)                     # same strict location rules as local rows
    ix = {c: i for i, c in enumerate(conv["cols"])}
    cov = body.get("coverage") or {}
    total = cov.get("total") if isinstance(cov.get("total"), int) else len(body.get("rows") or [])
    def build(summ):
        rows = {}
        for r in conv["rows"]:
            if centre_mismatch(r[ix["lat"]], r[ix["lon"]], r[ix["loc"]]) and (r[ix["prec"]] or "").lower() not in ("country",): continue
            r = list(r); sm = summ.get(r[0])
            if sm:
                if sm[0]: r[ix["s"]] = sm[0][:240]
                if sm[1]: r[ix["k"]] = sm[1]
                if sm[2] and sm[2] != "gl": r[ix["g"]] = sm[2]
            rows[r[0]] = r
        return rows
    def publish(rows):
        with _LK:
            _S["recent"] = rows; _S["total"] = total; _S["t"] = _iso(now); _S["ver"] += 1
    publish(build(dict(_SUMM)))                    # positions first: /map is rich within seconds, summaries follow
    try:
        publish(build(_summaries(cut))); _S["err"] = None
    except Exception as ex:
        _S["err"] = "summaries: " + str(ex)[:120]
    _save()
    return len(_S["recent"])

def top_up_older():
    """Rank 7+ stories of any age (a few hundred, 2 small pages), from the live Wire timeline."""
    import heat3
    got = {}
    for its in _tl_pages("&sev=hi", None, max_pages=4, pause=0.5):
        for it in its:
            r = row_from_tl(it)
            if r: got[r[0]] = r
    with _LK:
        for i, r in got.items(): _S["old"].setdefault(i, r)
        _S["ver"] += 1
    return len(got)

# ---------------------------------------------------------------- seed + cache
def load_seed():
    try:
        raw = open(SEED, "rb").read()
        d = json.loads(gzip.decompress(base64.b64decode(raw)).decode("utf-8"))
        import heat3
        ix = {c: i for i, c in enumerate(d["cols"])}
        out = {}
        for r in d["rows"]:
            if len(r) == len(heat3.COLS) and heat3.honest(r[1], r[2], "exact", r[ix["prec"]] or "point", r[ix["loc"]], r[ix["h"]]) and not centre_mismatch(r[1], r[2], r[ix["loc"]]):
                out[r[0]] = r
        with _LK:
            for i, r in out.items(): _S["old"].setdefault(i, r)
            _S["seed"] = len(out); _S["ver"] += 1
    except Exception as ex:
        with _LK: _S["err"] = "seed: " + str(ex)[:120]

def _save():
    try:
        with _LK: blob = {"recent": list(_S["recent"].values()), "total": _S["total"], "t": _S["t"]}
        tmp = CACHE + ".tmp"
        with gzip.open(tmp, "wt", encoding="utf-8") as f: json.dump(blob, f, separators=(",", ":"))
        os.replace(tmp, CACHE)
    except Exception:
        pass

def _load_cache():
    try:
        with gzip.open(CACHE, "rt", encoding="utf-8") as f: b = json.load(f)
        with _LK:
            if not _S["recent"]:
                _S["recent"] = {r[0]: r for r in b.get("recent") or []}; _S["total"] = b.get("total") or 0; _S["t"] = b.get("t"); _S["loaded_cache"] = True; _S["ver"] += 1
    except Exception:
        pass

def _loop():
    last_old, bad = 0, 0
    while True:
        with _LK: _S["beat"] = time.time(); _S["pid"] = os.getpid()
        try:
            refresh_recent(); bad = 0
        except Exception as ex:
            bad += 1
            with _LK: _S["err"] = "recent: " + str(ex)[:160]
        if bad == 0 and time.time() - last_old > 6 * 3600:
            try: top_up_older(); last_old = time.time()
            except Exception as ex:
                with _LK: _S["err"] = "older: " + str(ex)[:160]
        time.sleep(REFRESH_S if bad == 0 else min(600, 30 * 2 ** min(bad, 5)))      # the live site answers badly: back off, never hammer it

def start():
    """Idempotent. Loads the bundled seed and last cache synchronously (fast, local), then refreshes from the live site in one daemon thread.
    Safe after a prefork: Gunicorn may load the module (and this function) in the master, then fork; the copied thread is dead, so a worker
    calls start() again and gets a live thread of its own. The seed is already in memory and is not re-read.
    On the live site, SRC would be this same host: refuse the HTTP thread (no self-request loop)."""
    if not on(): return False
    if self_src():
        with _LK: _S["err"] = "self-src: HTTP backfill disabled on the live site"
        return False
    pid = os.getpid()
    with _LK:
        th = _S.get("thread")
        if th is not None and th.is_alive() and _S.get("pid") == pid: return True
        first = not _S["started"]
        _S["started"] = True
        _S["pid"] = pid
    if first:
        load_seed(); _load_cache()
    th = threading.Thread(target=_loop, name="heat3_hist", daemon=True)
    with _LK: _S["thread"] = th; _S["pid"] = pid
    th.start()
    return True

# ---------------------------------------------------------------- read side
def version():
    with _LK: return _S["ver"]

def status():
    with _LK:
        th=_S.get("thread"); return {"on": on(), "recent": len(_S["recent"]), "older": len(_S["old"]), "seed": _S["seed"], "total": _S["total"], "t": _S["t"], "err": _S["err"], "cache": _S["loaded_cache"], "thread": bool(th and th.is_alive())}

def lookup(cid):
    with _LK: return _S["recent"].get(cid) or _S["old"].get(cid)

def merge(local, now=None):
    """local: heat3.convert() output. -> (main, older). main = local rows + backfilled rows from the last 7 days that local lacks;
    older = every other backfilled row (older than 7 days), sent separately and once, without summaries (the card asks for them)."""
    now = now or _now(); cut = _iso(now - timedelta(days=RECENT_DAYS))
    ix = {c: i for i, c in enumerate(local["cols"])}
    with _LK:
        recent, old = dict(_S["recent"]), dict(_S["old"]); total = _S["total"]
    ids = {r[0] for r in local["rows"]}
    tk = {_tkey(r[ix["h"]]) for r in local["rows"]}
    rows = list(local["rows"]); dup = 0; extra = 0
    older = []
    for r in list(recent.values()) + list(old.values()):
        if r[0] in ids: dup += 1; continue
        k = _tkey(r[ix["h"]])
        if k and k in tk: dup += 1; continue
        if (r[ix["t"]] or "") >= cut:
            rows.append(r); ids.add(r[0]); tk.add(k); extra += 1
        else:
            older.append(r); ids.add(r[0]); tk.add(k)
    c = dict(local.get("counts") or {})
    lt = c.get("wire_total", len(local["rows"]))
    wt = lt + max(0, total - dup) if recent else lt
    c["mapped"] = len(rows); c["wire_total"] = max(wt, len(rows)); c["excluded_no_location"] = max(0, c["wire_total"] - len(rows))
    c["older_mapped"] = len(older); c["backfilled_recent"] = extra
    main = dict(local); main["rows"] = rows; main["counts"] = c
    return main, older
