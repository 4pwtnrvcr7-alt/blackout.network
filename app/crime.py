"""Crime tab (t392, Nov 1 2026): GET /crime (HTML), /api/crime/search?q=, /api/crime/heat?feed=, /api/crime/counties, /api/crime/global,
/api/crime/feeds, /api/crime/static/<file>, /api/crime/app.js|app.css.

Reads ONLY crime.db (built on the box by crime_collect.py and pushed by the normal data sync) and two static TopoJSON files.
This node never calls the crime sources itself, so a page view costs one small SQLite read and memory stays flat (Render free: 512 MB).
Privacy and tone: incidents are shown only as ~200 m grid cells and category + hour; no names, case numbers, addresses or victim/suspect
details exist in crime.db. Neutral, factual wording; no demographic data is collected or shown.
Never touches scanner.py, scoring, push.py, jets.py, aviation_watch.py or config.json."""
import os, re, json, html, time, math, sqlite3, threading, urllib.parse
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import sitenav

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("BN_CRIME_DB") or os.path.join(BASE, "crime.db")
STATIC = os.path.join(BASE, "crime_static")
SITE = "https://blackout.network"; BRAND = "BLACKOUT.NETWORK"
ET = ZoneInfo("America/New_York")
E = lambda s: html.escape(str(s if s is not None else ""), quote=True)
TITLE = "Crime map and statistics near you: ZIP, city, county, country | BLACKOUT.NETWORK"
DESC = ("Look up crime for any US ZIP code, city, county or state, or any country: official FBI rates per 100,000 with trends, "
        "near-real-time incident heat maps for 16 US cities, a US county map and a world homicide map. Free, sourced, no sign-up.")
VCOL, PCOL, OCOL = "#E5E5EA", "#8E8E93", "#48484A"   # Nov 17 2026 (Matt): greys only (was red / amber / grey); red is reserved for rank 7+

# ------------------------------------------------------------------------------------------------ data access
_C = {}
RATES_BUNDLE = os.path.join(STATIC, "crime_rates.sql.gz.b64")   # Dec 3 2026: FBI rates only (zips, counties, states, countries), shipped in the repo
_FALLBACK = {"path": None, "failed_at": 0.0}
_FB_LOCK = threading.Lock(); _HAS = {}
def _has_rates(path):
    try: mt = os.path.getmtime(path)
    except OSError: return False
    k = (path, mt)
    if k in _HAS: return _HAS[k]
    ok = False
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try: ok = (c.execute("SELECT count(*) FROM counties").fetchone()[0] or 0) > 0
        finally: c.close()
    except Exception: ok = False
    _HAS.clear(); _HAS[k] = ok; return ok
RATES_DB_BUNDLE = os.path.join(STATIC, "crime_rates.db.gz.b64")   # Dec 4 2026: the same rates as RATES_BUNDLE, already built (sqlite file, gzip, base64): installing it is one write, no SQL replay
def _rates_dir():
    """Dec 4 2026 (cold-start fix): the built rates DB lives on the Render persistent disk (/var/data/crime) when it is mounted, so a deploy does not rebuild it;
    otherwise (box, tests, no disk) the temp dir, as before. BN_CRIME_DIR overrides."""
    d = os.environ.get("BN_CRIME_DIR")
    if not d:
        try:
            import disk_persist
            if disk_persist.on(): d = os.path.join(disk_persist.DIR, "crime")
        except Exception: d = None
    if d:
        try:
            os.makedirs(d, exist_ok=True)
            if os.access(d, os.W_OK): return d
        except Exception: pass
    import tempfile
    return tempfile.gettempdir()
def _install_rates(out, raw_tag):
    """Write the rates DB to `out` atomically. Fast path: the prebuilt DB file; slow path (missing or unreadable): replay the SQL bundle. -> True when `out` has rates."""
    import base64, gzip, uuid
    tmp = out + f".{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        try:
            with open(tmp, "wb") as fh: fh.write(gzip.decompress(base64.b64decode(open(RATES_DB_BUNDLE, "rb").read())))
            ok = _has_rates(tmp)
        except Exception: ok = False
        if not ok:
            if os.path.exists(tmp): os.remove(tmp)
            db = sqlite3.connect(tmp)
            try: db.executescript(gzip.decompress(base64.b64decode(open(RATES_BUNDLE, "rb").read())).decode("utf-8")); db.commit()
            finally: db.close()
        os.replace(tmp, out); return True
    finally:
        if os.path.exists(tmp):
            try: os.remove(tmp)
            except OSError: pass
def _rates_fallback():
    """The public node loses crime.db on every deploy (free-tier disk) and the box sync does not always refill it, so /crime and the brief's
    'See the numbers' page had no numbers (Dec 3 2026). The bundled FBI rates are installed once (one builder at a time, atomic replace) into the
    persistent disk, so later boots just open the file; the synced crime.db wins whenever it has rates. Failure is retried at most every 60 s and never
    blocks a request."""
    p = _FALLBACK["path"]
    if p and os.path.exists(p): return p
    with _FB_LOCK:
        p = _FALLBACK["path"]
        if p and os.path.exists(p): return p
        if time.time() - _FALLBACK["failed_at"] < 60: return None
        try:
            import hashlib
            tag = hashlib.sha1(open(RATES_DB_BUNDLE, "rb").read() + open(RATES_BUNDLE, "rb").read()).hexdigest()[:12]
            d = _rates_dir(); out = os.path.join(d, f"bn_crime_rates_{tag}.db")
            if not (os.path.exists(out) and _has_rates(out)):
                _install_rates(out, tag)
                try:   # drop copies of older bundles on the disk (keep the dir small)
                    for f in os.listdir(d):
                        if f.startswith("bn_crime_rates_") and f.endswith(".db") and f != os.path.basename(out): os.remove(os.path.join(d, f))
                except OSError: pass
            _FALLBACK["path"] = out; return out
        except Exception as ex:
            _FALLBACK["failed_at"] = time.time()
            print(f"[crime] bundled rates unavailable: {type(ex).__name__}: {ex}"[:200], flush=True); return None
def warm_once():
    """Boot warm-up in a background thread; never raises. Dec 4 2026: the rates DB is installed from the persistent disk (or the prebuilt bundle), then the
    pages people land on (the newsletter's ZIP, the national page) are rendered once into the last-good store, then the heavy city index is built. Each step
    logs its own time, so a slow boot shows where it went."""
    t0 = time.time()
    def mk(q): return lambda: lookup_swr(q)
    for name, fn in (("rates", lambda: _rates_fallback() if not (os.path.exists(DB) and _has_rates(DB)) else None), ("zips", lambda: _zip_geo("32771")),
                     ("national", national), ("feeds", feeds), ("counties", counties_json), ("global", global_json),
                     ("zip-page", lambda: render_page("32771")), ("us-page", mk("United States")), ("state-page", mk("Florida")),
                     ("geo", _geo_ready), ("city-page", mk("Chicago, IL"))):
        t1 = time.time()
        try: fn()
        except Exception as ex: print(f"[crime] warm {name}: {type(ex).__name__}: {ex}"[:200], flush=True)
        print(f"[crime] warm {name} {time.time() - t1:.1f}s", flush=True)
    print(f"[crime] warm-up done in {time.time() - t0:.1f} s", flush=True)

def _dbpath():
    if os.path.exists(DB) and _has_rates(DB): return DB
    return _rates_fallback() or (DB if os.path.exists(DB) else None)
def _db():
    p = _dbpath()
    if not p: return None
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=10); c.row_factory = sqlite3.Row; return c
def _mt():
    try: return os.path.getmtime(_dbpath() or DB)
    except OSError: return 0
def cached(key, fn):
    mt = _mt(); v = _C.get(key)
    if v and v[0] == mt: return v[1]
    r = fn(); _C[key] = (mt, r); return r
def q1(sql, args=()):
    c = _db()
    if not c: return None
    try: return c.execute(sql, args).fetchone()
    finally: c.close()
def qa(sql, args=()):
    c = _db()
    if not c: return []
    try: return c.execute(sql, args).fetchall()
    finally: c.close()
def meta(k):
    r = q1("SELECT v FROM meta WHERE k=?", (k,))
    try: return json.loads(r[0]) if r else {}
    except Exception: return {}

def feeds():
    def f():
        out = []
        for r in qa("SELECT * FROM feeds WHERE newest IS NOT NULL ORDER BY city"):
            d = dict(r)
            for k in ("bbox", "cats", "daily"):
                try: d[k] = json.loads(d[k] or "null")
                except Exception: d[k] = None
            out.append(d)
        return out
    return cached("feeds", f)

def _state_rates(st):
    r = q1("SELECT * FROM states WHERE st=?", (st,))
    if not r: return None
    s = json.loads(r["series"] or "{}"); y = r["latest"]
    if not y: return {"st": st, "name": r["name"], "year": None}
    v = s.get(str(y), {}); cp = v.get("cov_pop") or 0
    rate = lambda n: round(n / cp * 1e5, 1) if (cp and n is not None) else None
    trend = []
    for yy in sorted(s, key=int):
        x = s[yy]
        if x.get("months", 0) >= 12 and x.get("cov_pop"):
            trend.append({"year": int(yy), "v": rate_of(x.get("violent-crime"), x["cov_pop"]), "p": rate_of(x.get("property-crime"), x["cov_pop"])})
    cats = {k: rate(v.get(k)) for k in ("homicide", "rape", "robbery", "aggravated-assault", "burglary", "larceny", "motor-vehicle-theft", "arson")}
    full = []
    for yy in sorted(s, key=int):
        x = s[yy]
        if x.get("months", 0) >= 12 and x.get("cov_pop"):
            full.append({"year": int(yy), "v": rate_of(x.get("violent-crime"), x["cov_pop"]), "p": rate_of(x.get("property-crime"), x["cov_pop"]),
                         "cov": round(x["cov_pop"] / x["pop"], 2) if x.get("pop") else None})
    cov_now = round(cp / v["pop"], 3) if v.get("pop") else None
    pv = s.get(str(int(y) - 1)) or {}; pcp = pv.get("cov_pop") or 0
    pcov = (pcp / pv["pop"]) if (pcp and pv.get("pop")) else None
    comparable = bool(pcp and pv.get("months", 0) >= 12 and (pcov is None or pcov >= 0.6) and (cov_now is None or cov_now >= 0.6))
    offense = []
    for k, lab in OFF_LAB.items():
        cnt = v.get(k)
        if not cnt: continue
        pr_ = rate_of(pv.get(k), pcp) if comparable else None
        offense.append({"id": k, "label": lab, "grp": OFF_GRP[k], "count": cnt, "rate": rate(cnt), "prev": pr_, "chg": chg(rate(cnt), pr_) if pr_ else None})
    offense.sort(key=lambda o: -(o["rate"] or 0))
    return {"st": st, "name": r["name"], "year": y, "v_rate": rate(v.get("violent-crime")), "p_rate": rate(v.get("property-crime")),
            "violent": v.get("violent-crime"), "property": v.get("property-crime"), "coverage": cov_now,
            "cats": cats, "trend": trend[-6:], "full": full, "offense": offense, "prev_year": (int(y) - 1) if comparable else None}
def rate_of(n, p): return round(n / p * 1e5, 1) if (n is not None and p) else None
def state(st): return cached("st:" + st, lambda: _state_rates(st))
def national(): return state("US")

def county(fips):
    r = q1("SELECT * FROM counties WHERE fips=?", (fips,))
    if not r: return None
    d = dict(r)
    for k in ("series", "ytd"):
        try: d[k] = json.loads(d[k] or "null")
        except Exception: d[k] = None
    tr = []
    for y, v in sorted((d.get("series") or {}).items(), key=lambda kv: int(kv[0])):
        if v.get("cov_pop"): tr.append({"year": int(y), "v": rate_of(v["v"], v["cov_pop"]), "p": rate_of(v["p"], v["cov_pop"]), "cov": round(v["cov_pop"] / d["pop"], 2) if d.get("pop") else None})
    d["trend"] = tr[-6:]; d["full"] = [{"year": t["year"], "v": t["v"], "p": t["p"], "cov": t["cov"]} for t in tr]
    return d

def agency_for_city(city, st):
    c = (city or "").strip()
    if not c or not st: return None
    pats = [f"{c} Police Department", f"{c} Police Dept%", f"{c} Police%", f"City of {c}%", f"{c} Metropolitan Police%", f"{c} Department of Public Safety%"]
    for p in pats:
        r = q1("SELECT * FROM agencies WHERE st=? AND type='City' AND name LIKE ? AND status='ok' ORDER BY pop DESC LIMIT 1", (st, p))
        if r: return _agency(r)
    return None
def _agency(r):
    d = dict(r)
    for k in ("series", "ytd"):
        try: d[k] = json.loads(d[k] or "null")
        except Exception: d[k] = None
    d["trend"] = [{"year": int(y), "v": rate_of(v["v"] * 12 / v["m"], v["pop"]) if v["m"] else None, "p": rate_of(v["p"] * 12 / v["m"], v["pop"]) if v["m"] else None}
                  for y, v in sorted((d.get("series") or {}).items(), key=lambda kv: int(kv[0])) if v.get("m", 0) >= 10 and v.get("pop")][-6:]
    d["full"] = [{"year": int(y), "v": rate_of(v["v"] * 12 / v["m"], v["pop"]), "p": rate_of(v["p"] * 12 / v["m"], v["pop"]), "cov": None}
                 for y, v in sorted((d.get("series") or {}).items(), key=lambda kv: int(kv[0])) if v.get("m", 0) >= 10 and v.get("pop")]
    return d

def country(iso2=None, iso3=None):
    r = q1("SELECT * FROM countries WHERE " + ("iso2=?" if iso2 else "iso3=?"), (iso2 or iso3,))
    if not r: return None
    d = dict(r); d["series"] = json.loads(d["series"] or "{}")
    allr = sorted(x[0] for x in qa("SELECT rate FROM countries WHERE year>=2015"))
    d["median"] = allr[len(allr) // 2] if allr else None
    d["rank"] = 1 + sum(1 for x in qa("SELECT rate FROM countries WHERE year>=2015 AND rate>?", (d["rate"],))); d["n_ranked"] = len(allr)
    return d

# ------------------------------------------------------------------------------------------------ geocoding (offline, reuses the newsletter geocoder)
def _nl():
    import newsletter; return newsletter
_GEO_LOCK = threading.Lock(); _ZIP_LOCK = threading.Lock(); _ZIPT = {}
def _geo_ready():
    """The newsletter geocoder tables (4 MB of cities folded into an index, about 0.7 s on a fast CPU, ~15 s on the 0.1 vCPU node). One builder at a time:
    newsletter._geo_data() fills its dict in pieces, so a second thread arriving mid-build would see a half-filled table."""
    with _GEO_LOCK: return _nl()._geo_data()
def _zip_geo(z):
    """Same answer as newsletter.geocode_place(<ZIP>) from the 1.5 MB ZIP table alone, so a ZIP page never needs the 4 MB city index (Dec 4 2026)."""
    if not _ZIPT:
        with _ZIP_LOCK:   # not _GEO_LOCK: a ZIP page must not wait behind the city-index build
            if not _ZIPT:
                try: _ZIPT["z"] = json.load(open(os.path.join(BASE, "newsletter_zip.json")))
                except Exception: _ZIPT["z"] = {}
    v = _ZIPT["z"].get(z)
    if not v: return None
    return {"label": f"{v[2]} {z}", "lat": round(float(v[0]), 1), "lon": round(float(v[1]), 1), "cc": "US", "kind": "zip", "admin": v[3]}
def zip_county(z): r = q1("SELECT fips FROM zips WHERE zip=?", (z,)); return r[0] if r else None
def nearest_zip(lat, lon):
    G = _geo_ready()["zip"]; best = None
    for z, v in G.items():
        d = (v[0] - lat) ** 2 + ((v[1] - lon) * math.cos(math.radians(lat))) ** 2
        if best is None or d < best[0]: best = (d, z)
    return best[1] if best and best[0] < 0.25 else None
def nearest_county(lat, lon, max_km=60):
    best = None
    for r in qa("SELECT fips, lat, lon FROM counties WHERE lat IS NOT NULL"):
        d = _km(lat, lon, r["lat"], r["lon"])
        if best is None or d < best[0]: best = (d, r["fips"])
    return best[1] if best and best[0] <= max_km else None
def _km(a, b, c, d):
    p = math.pi / 180; x = 0.5 - math.cos((c - a) * p) / 2 + math.cos(a * p) * math.cos(c * p) * (1 - math.cos((d - b) * p)) / 2
    return 12742 * math.asin(math.sqrt(max(0, x)))
def feed_for(lat, lon):
    """Nearest crime feed whose bbox covers (lat, lon), within 45 km. Coerces lat/lon and bbox
    numbers so a TEXT-typed sqlite value cannot TypeError against a float (Dec 5 2026)."""
    if lat is None or lon is None: return None
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    best = None
    for f in feeds():
        bb = f.get("bbox")
        if not bb or len(bb) < 4: continue
        try:
            west, south, east, north = float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])
            flat, flon = float(f["lat"]), float(f["lon"])
        except (TypeError, ValueError, KeyError, IndexError):
            continue
        pad = 0.01
        if west - pad <= lon <= east + pad and south - pad <= lat <= north + pad:
            d = _km(lat, lon, flat, flon)
            if d <= 45 and (best is None or d < best[0]): best = (d, f)
    return best[1] if best else None

ST_ABBR = {}
def state_lookup(q):
    if not ST_ABBR:
        for r in qa("SELECT st, name FROM states"): ST_ABBR[r["st"]] = r["name"]
    u = q.strip().upper().replace(".", "")
    if u in ST_ABBR and u != "US": return u
    for st, nm in ST_ABBR.items():
        if nm and nm.upper() == u and st != "US": return st
    return None

def resolve(q):
    """-> place dict {label, kind, lat, lon, st, fips, cc, city} or None."""
    q = re.sub(r"\s+", " ", str(q or "")).strip()[:80]
    if not q: return None
    if q.upper() in ("US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA", "AMERICA"): return {"label": "United States", "kind": "national", "cc": "US"}
    m = re.fullmatch(r"(\d{5})(?:-\d{4})?", q) or re.fullmatch(r"[A-Za-z .'-]+,\s*[A-Za-z]{2}\s+(\d{5})(?:-\d{4})?", q)   # also the display label "Sanford, FL 32771"
    if m:
        z = m.group(1); fp = zip_county(z); g = _zip_geo(z)
        if not fp and not g: return None
        if not fp and g and g.get("lat") is not None: fp = nearest_county(g["lat"], g["lon"])   # ZIP missing from the crosswalk copy
        st = None; cn = county(fp) if fp else None
        if cn: st = cn["st"]
        return {"label": (g or {}).get("label") or f"ZIP {z}", "kind": "zip", "zip": z, "lat": (g or {}).get("lat"), "lon": (g or {}).get("lon"), "fips": fp, "st": st, "cc": "US"}
    st = state_lookup(q)
    if st: return {"label": ST_ABBR.get(st, st), "kind": "state", "st": st, "cc": "US"}
    m = re.fullmatch(r"(.+?)\s+(county|parish|borough)\s*(?:,\s*([A-Za-z .]+))?", q, re.I)
    if m:
        nm, st2 = m.group(1).strip(), state_lookup(m.group(3) or "") if m.group(3) else None
        rows = qa("SELECT fips, name, st, lat, lon FROM counties WHERE lower(name) IN (?, ?)" + (" AND st=?" if st2 else "") + " ORDER BY pop DESC",
                  ((nm + " " + m.group(2)).lower(), nm.lower()) + ((st2,) if st2 else ()))
        if rows:
            r = rows[0]; return {"label": f"{r['name']}, {r['st']}", "kind": "county", "fips": r["fips"], "st": r["st"], "lat": r["lat"], "lon": r["lon"], "cc": "US"}
    _geo_ready(); g = _nl().geocode_place(q)
    if not g: return None
    if g["kind"] == "country":
        if g["cc"] == "US": return {"label": "United States", "kind": "national", "cc": "US"}
        return {"label": g["label"], "kind": "country", "cc": g["cc"], "lat": g["lat"], "lon": g["lon"]}
    if g["cc"] != "US": return {"label": g["label"], "kind": "intl_city", "cc": g["cc"], "lat": g["lat"], "lon": g["lon"]}
    z = nearest_zip(g["lat"], g["lon"]); fp = zip_county(z) if z else None; cn = county(fp) if fp else None
    st = (g["label"].split(", ")[-1] if ", " in g["label"] else None) or (cn or {}).get("st")
    return {"label": g["label"], "kind": "city", "city": g["label"].split(",")[0].strip(), "lat": g["lat"], "lon": g["lon"], "fips": fp, "st": st, "cc": "US"}

# ------------------------------------------------------------------------------------------------ lookup
def _feed_summary(f, days=30):
    d = dict(f); daily = d.get("daily") or []
    tot = [sum(x[1]) for x in daily]; viol = sum(x[1][0] for x in daily); prop = sum(x[1][1] for x in daily)
    tz = ZoneInfo(f["tz"]); d["violent"] = viol; d["property"] = prop; d["total"] = sum(tot)
    d["change"] = round((d["n_window"] - d["n_prev"]) / d["n_prev"] * 100) if d.get("n_prev") else None
    def _ab(loc):
        try: return datetime.fromisoformat(loc).replace(tzinfo=tz).strftime("%Z")
        except Exception: return datetime.now(tz).strftime("%Z")
    d["tzabbr"] = _ab(d.get("window_end") or "")
    d["recent_serious"] = [dict(r) for r in qa("SELECT local, glat, glon, cat FROM serious WHERE feed=? ORDER BY ts_utc DESC LIMIT 12", (f["id"],))]
    for r in d["recent_serious"]: r["tz"] = _ab(r.get("local") or "")
    d.pop("api", None)
    return d

def lookup(q):
    p = resolve(q)
    if not p: return {"ok": False, "q": q, "message": "We couldn't find that place. Try a US ZIP code (60614), a city (Chicago, IL), a county (Cook County, IL), a state or a country."}
    out = {"ok": True, "q": q, "place": p, "national": national()}
    if p["kind"] in ("country", "intl_city"):
        out["country"] = country(iso2=p["cc"])
    else:
        if p.get("st"): out["state"] = state(p["st"])
        if p.get("fips"): out["county"] = county(p["fips"])
        if p["kind"] == "city": out["agency"] = agency_for_city(p.get("city"), p.get("st"))
        if p["kind"] == "county" and out.get("county") and out["county"].get("lat"):
            p.setdefault("lat", out["county"]["lat"]); p.setdefault("lon", out["county"]["lon"])
        f = feed_for(p.get("lat"), p.get("lon")) if p["kind"] in ("zip", "city", "county") else None
        if f: out["feed"] = _feed_summary(f)
    out["html"] = render_result(out)
    try:
        sec = news_section(q, p)
    except Exception:
        sec = ""
    out["html"] = out["html"].replace("<!--cr-news-->", sec or "", 1)   # Dec 3 2026: the reports sit after the charts, as their own stop on the page
    return out

# ------------------------------------------------------------------------------------------------ last-good results (Dec 4 2026, cold-start fix)
# A place page is served from the last good result the moment one exists (memory, else the persistent disk), and refreshed in the background once it is
# older than SWR_FRESH_S. Results are keyed by the code and data they were made from, so a deploy that changes crime.py / its assets or a new crime.db
# never serves markup from an older build; a deploy that does not touch them keeps the disk copies, so the first visit after it is instant.
SWR_FRESH_S, SWR_STALE_S, SWR_KEEP = 600, 6 * 3600, 240
_LK = {}; _LK_LOCK = threading.Lock(); _LK_BUSY = set(); _TAGS = {}
def _swr_on(): return os.environ.get("BN_CRIME_SWR", "").strip() != "0"
def _code_tag():
    if "code" not in _TAGS:
        import hashlib; h = hashlib.sha1()
        for f in (os.path.join(BASE, "crime.py"), os.path.join(BASE, "crime_news.py")) + tuple(os.path.join(STATIC, x) for x in ("app.js", "app.css", "charts.js", "charts.css")):
            try: h.update(open(f, "rb").read())
            except OSError: h.update(b"-")
        _TAGS["code"] = h.hexdigest()[:10]
    return _TAGS["code"]
def _data_tag():
    p = _dbpath()
    if not p: return "none"
    if p == DB:
        try: st = os.stat(p); return f"db{st.st_size}-{int(st.st_mtime)}"
        except OSError: return "db"
    return os.path.basename(p)
def _swr_key(q):
    import hashlib
    return hashlib.sha1(f"{_code_tag()}|{_data_tag()}|{str(q).strip().lower()}".encode("utf-8")).hexdigest()[:24]
def _swr_dir():
    d = os.path.join(_rates_dir(), "lookups")
    try: os.makedirs(d, exist_ok=True); return d
    except OSError: return None
def _swr_load(key):
    e = _LK.get(key)
    if e: return e
    d = _swr_dir()
    if d:
        try:
            with open(os.path.join(d, key + ".json")) as fh: j = json.load(fh)
            e = (float(j["t"]), j["out"]); _LK[key] = e; return e
        except Exception: return None
    return None
def _swr_store(key, out):
    e = (time.time(), out)
    with _LK_LOCK:
        _LK[key] = e
        if len(_LK) > SWR_KEEP: _LK.pop(min(_LK, key=lambda k: _LK[k][0]), None)
    d = _swr_dir()
    if not d: return
    try:
        import uuid
        tmp = os.path.join(d, key + f".{uuid.uuid4().hex[:6]}.tmp")
        with open(tmp, "w") as fh: json.dump({"t": e[0], "out": out}, fh)
        os.replace(tmp, os.path.join(d, key + ".json"))
        fs = [f for f in os.listdir(d) if f.endswith(".json")]
        if len(fs) > SWR_KEEP:
            fs.sort(key=lambda f: os.path.getmtime(os.path.join(d, f)))
            for f in fs[:len(fs) - SWR_KEEP]: os.remove(os.path.join(d, f))
    except Exception: pass
def _swr_refresh(key, q):
    with _LK_LOCK:
        if key in _LK_BUSY: return
        _LK_BUSY.add(key)
    def run():
        try:
            out = lookup(q)
            if out and out.get("ok"): _swr_store(key, out)
        except Exception as ex: print(f"[crime] refresh {q!r}: {type(ex).__name__}: {ex}"[:200], flush=True)
        finally:
            with _LK_LOCK: _LK_BUSY.discard(key)
    threading.Thread(target=run, name="crime-refresh", daemon=True).start()
def lookup_swr(q):
    """lookup(q), but a last good result is returned at once (stale-while-revalidate). Only successful lookups are kept."""
    if not _swr_on() or not q: return lookup(q)
    try:
        key = _swr_key(q); e = _swr_load(key)
    except Exception: return lookup(q)
    if e:
        age = time.time() - e[0]
        if age < SWR_FRESH_S: return e[1]
        if age < SWR_STALE_S: _swr_refresh(key, q); return e[1]
    out = lookup(q)
    if out and out.get("ok"):
        try: _swr_store(key, out)
        except Exception: pass
    return out

# ------------------------------------------------------------------------------------------------ formatting
def n(v):
    if v is None: return "—"
    return f"{int(round(v)):,}"
def r1(v): return "—" if v is None else (f"{v:,.1f}" if v < 100 else f"{v:,.0f}")
def pct(v): return "—" if v is None else f"{v * 100:.0f}%"
def dfmt(s, f="%b %-d, %Y"):
    try: return datetime.fromisoformat(s).strftime(f)
    except Exception: return s or "—"
def chg(cur, prev):
    if not prev or cur is None: return None
    return round((cur - prev) / prev * 100)
def chg_html(c, noun="vs. same months last year"):
    if c is None: return ""
    cls = "up" if c > 0 else ("dn" if c < 0 else "eq")
    arrow = "▲" if c > 0 else ("▼" if c < 0 else "■")
    return f'<span class="cr-chg {cls}">{arrow} {abs(c)}% {E(noun)}</span>'

def _src(text, url): return f'<a href="{E(url)}" target="_blank" rel="noopener">{E(text)}</a>'
FBI_URL = "https://cde.ucr.cjis.gov/LATEST/webapp/#/pages/explorer/crime/crime-trend"
WB_URL = "https://data.worldbank.org/indicator/VC.IHR.PSRC.P5"

# ------------------------------------------------------------------------------------------------ native charts (Dec 3 2026, Matt t468u)
# Every chart on the page is drawn by crime_static/charts.js straight onto the page background (inline SVG, no chart library, no boxes).
# The server only emits section headings plus one JSON block of REAL figures from crime.db / the bundled FBI rates; a module without data is not emitted.
OFF_LAB = {"homicide": "Homicide", "rape": "Rape", "robbery": "Robbery", "aggravated-assault": "Aggravated assault", "burglary": "Burglary",
           "larceny": "Larceny-theft", "motor-vehicle-theft": "Vehicle theft", "arson": "Arson"}
OFF_GRP = {"homicide": "v", "rape": "v", "robbery": "v", "aggravated-assault": "v", "burglary": "p", "larceny": "p", "motor-vehicle-theft": "p", "arson": "p"}
COV_MIN = 0.6   # below this share of residents covered by reporting agencies a year is marked partial and never used for a change figure

def _cov_ok(c): return c is None or c >= COV_MIN
def _pts(rows):
    return [[r["year"], r["v"], r["p"], r.get("cov")] for r in (rows or []) if r.get("year") and r.get("v") is not None and r.get("p") is not None]
def _delta(rows):
    """Change in the latest full-year rates vs the year before, only when both years have usable coverage. -> {"year","prev","v","p"} or None."""
    rows = [r for r in (rows or []) if r.get("v") is not None and r.get("p") is not None]
    if len(rows) < 2: return None
    a, b = rows[-2], rows[-1]
    if b["year"] - a["year"] != 1 or not (_cov_ok(a.get("cov")) and _cov_ok(b.get("cov"))): return None
    return {"year": b["year"], "prev": a["year"], "v": chg(b["v"], a["v"]), "p": chg(b["p"], a["p"])}

def _trend_json(lvl, lname, ag, cn, st, nat):
    prim = {"agency": ag, "county": cn, "state": st, "national": nat}.get(lvl) or {}
    pts = _pts(prim.get("full"))
    if len(pts) < 2: return None
    years = {x[0] for x in pts}
    lines = [{"id": "place", "name": lname, "pts": pts}]
    def add(id_, name, row):
        q = [x for x in _pts((row or {}).get("full")) if x[0] in years]
        if len(q) >= 2: lines.append({"id": id_, "name": name, "pts": q})
    if lvl == "agency" and cn: add("county", f'{cn["name"]}, {cn["st"]}', cn)
    if lvl in ("agency", "county") and st: add("state", st["name"], st)
    if lvl != "national": add("us", "United States", nat)
    return {"lines": lines}

def _compare_json(lvl, lname, vr, pr, ag, cn, st, nat):
    rows = []
    if lvl == "agency" and cn and cn.get("v_rate") is not None: rows.append({"name": f'{cn["name"]}', "v": cn["v_rate"], "p": cn["p_rate"], "hi": False})
    if lvl in ("agency", "county", "state", "national") and vr is not None:
        rows.insert(0, {"name": lname, "v": vr, "p": pr, "hi": True})
    if lvl in ("agency", "county") and st and st.get("v_rate") is not None: rows.append({"name": st["name"], "v": st["v_rate"], "p": st["p_rate"], "hi": False})
    if lvl != "national" and nat.get("v_rate") is not None: rows.append({"name": "United States", "v": nat["v_rate"], "p": nat["p_rate"], "hi": False})
    return {"rows": rows} if len(rows) >= 2 else None

def _num_span(v, label, sub, delta=None, dnote=""):
    """One big hero figure. The delta is drawn in the page by charts.js from data-d (a percentage), or omitted."""
    d = ""
    if delta is not None: d = f'<em class="cv-d {"up" if delta > 0 else ("dn" if delta < 0 else "eq")}" data-d="{delta}" data-t="{E(dnote)}"></em>'
    return (f'<div class="cv-n"><small>{E(label)}</small><b class="cv-count" data-to="{v}" data-dec="{0 if v >= 100 else 1}">{r1(v)}</b>'
            f'<span>{E(sub)}</span>{d}</div>')

def _sec(kick, title, inner, cls="", sid=""):
    return (f'<section class="cv-sec {cls}"' + (f' id="{sid}"' if sid else "") + f'><span class="cv-k">{E(kick)}</span><h3 class="cv-h">{E(title)}</h3>{inner}</section>')
def _viz_slot(name): return f'<div class="cv-viz" data-v="{name}"></div>'

def render_result(d):
    p = d["place"]; nat = d.get("national") or {}; st = d.get("state"); cn = d.get("county"); ag = d.get("agency"); f = d.get("feed"); co = d.get("country")
    h = []; viz = {}
    kind_lbl = {"zip": "ZIP code", "city": "City", "county": "County", "state": "State", "national": "Country", "country": "Country", "intl_city": "City"}.get(p["kind"], "")
    h.append(f'<header class="cv-head"><span class="cv-k">{E(kind_lbl)}</span><h2 class="cv-place">{E(p["label"])}</h2>')
    if p["kind"] in ("zip", "city") and cn: h.append(f'<p class="cv-sub">In {E(cn["name"])}, {E(cn["st"])}.</p>')
    h.append('</header>')
    if co is not None or p["kind"] in ("country", "intl_city"):
        if not co:
            h.append('<div class="cr-empty">No recent official homicide figure is published for this country in the UNODC / World Bank series.</div>')
        else:
            yrs = sorted(((int(y), v) for y, v in co["series"].items() if v is not None), key=lambda kv: kv[0])[-12:]
            h.append('<div class="cv-nums">' + _num_span(co["rate"], "Homicides per 100k", f'{co["year"]} · latest official year')
                     + _num_span(co["median"], "World median", f'{co["n_ranked"]} countries since 2015')
                     + f'<div class="cv-n"><small>Rank, highest = 1</small><b class="cv-count" data-to="{co["rank"]}" data-dec="0">{co["rank"]}</b><span>of {co["n_ranked"]} countries</span></div></div>')
            if len(yrs) >= 2:
                viz["country"] = {"name": co["name"], "pts": [[y, v] for y, v in yrs]}
                h.append(_sec("The trend", "Year by year", _viz_slot("ctrend"), "cv-s1"))
            us = (country(iso2="US") or {}).get("rate")
            rows = [{"name": co["name"], "v": co["rate"], "hi": True}, {"name": "World median", "v": co["median"], "hi": False}] + ([{"name": "United States", "v": us, "hi": False}] if us is not None else [])
            if len(rows) >= 2 and all(r["v"] is not None for r in rows):
                viz["ccompare"] = {"rows": rows}
                h.append(_sec("How it compares", "Against the world", _viz_slot("ccompare") +
                              '<p class="cv-fine">Intentional homicide is the most comparable crime measure between countries; theft and assault are recorded too differently to rank fairly.</p>', "cv-s2"))
        h.append(f'<p class="cv-fine">No near-real-time feed here: live incident maps exist only for US cities whose police publish open data. '
                 f'Source: UNODC via {_src("World Bank WDI (VC.IHR.PSRC.P5)", WB_URL)}, CC BY 4.0.</p>')
        h.append(_viz_json(viz))
        return "".join(h)
    # ---- US: pick the most local official level with data
    lvl, lname, vr, pr, yr, cov, ytd, prim = None, None, None, None, None, None, None, None
    if ag and ag.get("latest"):
        lvl, lname, vr, pr, yr, ytd, prim = "agency", ag["name"], ag["v_rate"], ag["p_rate"], ag["latest"], ag.get("ytd"), ag
    elif cn and cn.get("year"):
        lvl, lname, vr, pr, yr, cov, ytd, prim = "county", f'{cn["name"]}, {cn["st"]}', cn["v_rate"], cn["p_rate"], cn["year"], cn.get("coverage"), cn.get("ytd"), cn
    elif st and st.get("year"):
        lvl, lname, vr, pr, yr, prim = "state", st["name"], st["v_rate"], st["p_rate"], st["year"], st
    elif p["kind"] == "national" and nat.get("year"):
        lvl, lname, vr, pr, yr, prim = "national", "United States", nat["v_rate"], nat["p_rate"], nat["year"], nat
    if lvl:
        dl = _delta(prim.get("full")); yv = chg(ytd["v"], ytd["v_prev"]) if ytd else None
        where = {"agency": lname, "county": "all reporting agencies", "state": "statewide", "national": "nationwide"}[lvl]
        nums = [_num_span(vr, "Violent crime", f"per 100,000 people · {yr} · {where}", dl["v"] if dl else None, f'vs {dl["prev"]}' if dl else ""),
                _num_span(pr, "Property crime", f"per 100,000 people · {yr} · {where}", dl["p"] if dl else None, f'vs {dl["prev"]}' if dl else "")]
        h.append('<section class="cv-sec cv-top"><div class="cv-nums">' + "".join(nums) + '</div>')
        if dl: h.append(f'<p class="cv-fine">Arrows compare {dl["year"]} with {dl["prev"]}, both full years.</p>')
        if ytd and yv is not None:
            mname = datetime(2000, ytd["months"], 1).strftime("%b")
            h.append(f'<p class="cv-fine">{datetime.now().year} so far (Jan to {mname}): violent crime {"up" if yv > 0 else ("down" if yv < 0 else "flat")}'
                     f'{"" if yv == 0 else f" {abs(yv)}%"} against the same months of {datetime.now().year - 1}.</p>')
        if lvl == "county" and cov is not None and cov < COV_MIN:
            h.append(f'<p class="cv-fine warn">Partial data: agencies that reported to the FBI cover about {pct(cov)} of {E(lname)}\'s population, so treat these rates as an estimate.</p>')
        h.append('<a class="cv-cue" href="#cv-s1" aria-label="Scroll to the trend"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="1.6"/></svg></a></section>')
        tj = _trend_json(lvl, lname, ag, cn, st, nat)
        if tj:
            viz["trend"] = tj; h.append(_sec("The trend", "Year by year", _viz_slot("trend"), "cv-s1", "cv-s1"))
        cj = _compare_json(lvl, lname, vr, pr, ag, cn, st, nat)
        if cj:
            viz["compare"] = cj; h.append(_sec("How it compares", "Against everyone else", _viz_slot("compare"), "cv-s2"))
        src = nat if lvl == "national" else st
        if src and src.get("offense"):
            viz["offense"] = {"name": src["name"], "year": src["year"], "items": src["offense"]}
            h.append(_sec("What's behind it", "Offenses nationwide" if lvl == "national" else f'Offenses in {src["name"]}', _viz_slot("offense") +
                          ('' if lvl in ("national", "state") else '<p class="cv-fine">Shown statewide: the FBI figures we hold are not split by offense below state level.</p>'), "cv-s3"))
    else:
        h.append('<div class="cr-empty">The FBI has no complete recent year for this area yet (for example, agencies still moving to the new NIBRS system). '
                 'State and national figures are shown below when available.</div>')
    h.append('<!--cr-news-->')
    # ---- near-real-time
    if f:
        tzab = f["tzabbr"]; daily = [x for x in (f.get("daily") or []) if x and len(x) == 2 and len(x[1]) >= 2][-30:]
        tot = f["total"] or 0
        nums = ('<div class="cv-nums">' + _num_span(f["n_window"], "Reports, last 30 days", "", f.get("change"), "vs the 30 days before") +
                f'<div class="cv-n"><small>Violent</small><b class="cv-count" data-to="{f["violent"]}" data-dec="0">{n(f["violent"])}</b><span>{(f["violent"] / tot * 100 if tot else 0):.0f}% of reports</span></div>'
                f'<div class="cv-n"><small>Property</small><b class="cv-count" data-to="{f["property"]}" data-dec="0">{n(f["property"])}</b><span>{(f["property"] / tot * 100 if tot else 0):.0f}% of reports</span></div></div>')
        inner = nums + f'<p class="cv-fine">{E(dfmt(f["window_start"], "%b %-d"))} to {E(dfmt(f["window_end"], "%b %-d, %Y"))} ({E(tzab)}). Police publishing lag: {E(f["lag"])}.</p>'
        chart_days = daily[:-1] if len(daily) >= 8 else daily   # the newest day is usually only partly published (same rule as the brief); drawing it would show a false cliff
        if len(chart_days) >= 3:
            viz["daily"] = {"city": f["city"], "days": [[x[0], x[1][0], x[1][1], (x[1][2] if len(x[1]) > 2 else 0)] for x in chart_days]}
            inner += _viz_slot("daily") + ('<p class="cv-fine">The newest day is left off the chart: police usually publish it only in part.</p>' if chart_days is not daily else "")
        h.append(_sec("Right now", f'{f["city"]}, last 30 days', inner, "cv-s4"))
        fc = [c for c in (f.get("cats") or []) if c.get("n")]
        if fc:
            viz["fcats"] = {"city": f["city"], "items": [{"id": c["cat"], "label": c["cat"], "count": c["n"], "prev": c.get("prev"), "grp": ("v" if c["cat"] in ("Homicide", "Shooting", "Robbery", "Sexual offense", "Aggravated assault", "Kidnapping", "Assault") else "p" if c["cat"] in ("Burglary", "Vehicle theft", "Arson", "Theft", "Vandalism", "Fraud") else "o")} for c in fc[:10]]}
            h.append(_sec("What was reported", "By type", _viz_slot("fcats"), "cv-s5"))
        h.append(_sec("The map", "Where it happened",
                      f'<div class="cr-mapwrap"><div class="cr-maptools" role="group" aria-label="Map filter"><button type="button" class="on" data-g="all">All</button>'
                      f'<button type="button" data-g="v">Violent</button><button type="button" data-g="p">Property</button></div>'
                      f'<div class="cr-map" id="cr-heat" data-feed="{E(f["id"])}" data-lat="{p.get("lat") or f["lat"]}" data-lon="{p.get("lon") or f["lon"]}" role="img" aria-label="Heat map of reported crime in {E(f["city"])}, last 30 days"></div></div>'
                      '<p class="cv-fine">Each glow is a block of about 200 m. Red dots are serious violent reports from the last 14 days of data.</p>', "cv-s6"))
        rs = f.get("recent_serious") or []
        if rs:
            li = "".join(f'<li><b>{E(r["cat"])}</b><span>{E(dfmt(r["local"], "%a %b %-d, %-I %p"))} {E(r.get("tz") or tzab)}</span></li>' for r in rs[:6])
            h.append(_sec("Latest", "Serious violent reports", f'<ul class="cv-list">{li}</ul><p class="cv-fine">Shown by category and hour only, never by address or person.</p>', "cv-s7"))
        h.append(f'<p class="cv-fine">Source: {_src(f["source"], f["url"])} ({E(f["license"])}). Reports are initial police reports and can be reclassified later. '
                 f'Counts follow BLACKOUT.NETWORK\'s category grouping, not legal charges. Last checked {E(_ago(f.get("last_ok")))}.</p>')
    elif p["kind"] != "national" and feeds():
        names = ", ".join(x["city"] for x in feeds())
        h.append(f'<p class="cv-fine"><b>No near-real-time public feed covers {E(p["label"])} yet.</b> Showing the latest official FBI statistics. '
                 f'Live maps exist for: {E(names)}.</p>')
    h.append(f'<p class="cv-fine">Official statistics: {_src("FBI Crime Data Explorer (UCR/NIBRS)", FBI_URL)}, public domain. Rates are offenses per 100,000 residents covered by reporting agencies.</p>')
    h.append(_viz_json(viz))
    return "".join(h)

def _viz_json(viz):
    return '<script type="application/json" class="cv-json">' + json.dumps(viz, separators=(",", ":")).replace("</", "<\\/") + '</script>'


def _ago(iso):
    try: t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except Exception: return "recently"
    s = (datetime.now(timezone.utc) - t).total_seconds()
    if s < 3600: return f"{max(1, int(s // 60))} min ago"
    if s < 86400: return f"{int(s // 3600)} h ago"
    return t.astimezone(ET).strftime("%b %-d, %-I:%M %p ET")

# ------------------------------------------------------------------------------------------------ local crime reports (Nov 17 2026)
def news_area(p):
    """crime_news area for a resolved place: city/county names from the FBI agency list of the same county."""
    try:
        import crime_news as CN
        if not p or p.get("kind") not in ("zip", "city", "county") or p.get("cc") != "US": return None
        # Recover FIPS/state when a short ZIP geocode left them blank (missing crosswalk row, or a label that already contains a 5-digit ZIP).
        if not p.get("fips"):
            z = p.get("zip") or ((re.search(r"\b(\d{5})\b", p.get("label") or "") or [None, None])[1])
            fp = zip_county(z) if z else None
            if not fp and p.get("lat") is not None: fp = nearest_county(p["lat"], p["lon"])
            if fp:
                p = dict(p, fips=fp, st=p.get("st") or (county(fp) or {}).get("st"))
        if not p.get("st") and p.get("label"):
            m = re.search(r",\s*([A-Z]{2})(?:\s+\d{5})?$", p["label"])
            if m: p = dict(p, st=m.group(1))
        cn = county(p["fips"]) if p.get("fips") else None; cities = []
        if p.get("fips"):
            for r in qa("SELECT name FROM agencies WHERE fips=? AND type='City' ORDER BY pop DESC LIMIT 12", (p["fips"],)):
                m = re.match(r"(.+?)\s+(Police|Department of Public Safety|Public Safety)\b", r["name"] or "")
                if m: cities.append(m.group(1).strip())
        return CN.area_for(p, county_name=(cn or {}).get("name"), agency_cities=cities)
    except Exception:
        return None

def news_json(q):
    import crime_news as CN
    p = resolve(q); a = news_area(p)
    if not a: return {"ok": False, "items": [], "html": news_html(None, None)}
    d = CN.reports(a)
    return {"ok": True, "area": a["label"], "items": d["items"], "fetched": d.get("fetched"), "stale": d.get("stale"), "html": news_html(a, d)}

def news_html(a, d):
    """Recent local crime reports: headline, date, place, source link. Monochrome; no images. First 4 show, the rest sit behind a pill."""
    import crime_news as CN
    items = (d or {}).get("items") or []
    if not a or not items:
        return ('<p class="cr-nw-empty">No recent local crime reports found from police or local news sources for this area in the last 7 days. '
                'The statistics above are still current.</p>')
    row = lambda x, hid: (f'<li{" class=cv-hid hidden" if hid else ""}><a href="{E(x["url"])}" target="_blank" rel="noopener nofollow">{E(x["title"])}</a>'
                          f'<span>{E(CN.fmt_date(x["date"]))} &middot; {E(x["place"])} &middot; {E(x["source"])}{" &middot; official release" if x.get("official") else ""}</span></li>')
    rec = [x for x in items if not x.get("earlier")][:10]; old = [x for x in items if x.get("earlier")][:6]
    allr = rec + old
    li = "".join(row(x, i >= 4) for i, x in enumerate(allr))
    more = f'<button type="button" class="cv-pill cv-more" data-n="{len(allr) - 4}">Show {len(allr) - 4} more</button>' if len(allr) > 4 else ""
    quiet = '' if rec else '<p class="cv-fine">Nothing new in the last 7 days. These are the latest from the past month.</p>'
    return (f'{quiet}<ul class="cr-nw-list">{li}</ul>{more}<p class="cv-fine">Headlines as published by each police agency or news outlet. Open one to read the original report. '
            f'Updated {E(CN.fmt_date((d or {}).get("fetched") or ""))}{", showing the last good list" if (d or {}).get("stale") else ""}.</p>')

def news_section(q, p):
    """Server-side shell for the reports block; app.js fills it from /api/crime/news (cached lists render immediately)."""
    a = news_area(p)
    if not a: return ""
    try:
        import crime_news as CN
        d = CN.reports(a, allow_fetch=False)
    except Exception:
        d = None
    inner = news_html(a, d) if d and d.get("items") else '<p class="cr-nw-empty">Loading recent reports from local police and news sources&hellip;</p>'
    return (f'<section class="cv-sec cr-nw" data-nwq="{E(q)}" aria-labelledby="cr-nw-h"><span class="cv-k">In the news</span>'
            f'<h3 class="cv-h" id="cr-nw-h">Latest reports</h3><p class="cv-sub">Near {E(a["label"])}</p><div class="cr-nw-body"{"" if d and d.get("items") else " data-load=1"}>{inner}</div></section>')

# ------------------------------------------------------------------------------------------------ newsletter hooks
def brief_for(sub):
    """Local crime section for one subscriber's brief, or None. sub: dict with loc_label, loc_lat, loc_lon, loc_cc, loc_kind."""
    try:
        if not sub or not sub.get("loc_label"): return None
        lab = sub["loc_label"]; url = f"{SITE}/crime?place={urllib.parse.quote(lab)}"
        if sub.get("loc_cc") and sub["loc_cc"] != "US":
            co = country(iso2=sub["loc_cc"])
            if not co: return None
            url = f"{SITE}/crime?place={urllib.parse.quote(co['name'])}"   # the country name the lookup accepts, not a "City, Country" display label
            return {"label": co["name"], "url": url, "lines": [f"Intentional homicide rate: {r1(co['rate'])} per 100,000 people ({co['year']}), against a world median of {r1(co['median'])}."],
                    "source": "UNODC via World Bank"}
        q = lab.split(" ")[-1] if sub.get("loc_kind") == "zip" else lab
        d = lookup(q) if q else None
        if not d or not d.get("ok"): return None
        url = f"{SITE}/crime?place={urllib.parse.quote(q)}"   # the string the lookup accepted ("32771"), not the display label ("Sanford, FL 32771"), which the page cannot resolve
        lines = []; f = d.get("feed")
        if f and f.get("daily"):
            last7 = f["daily"][-8:-1]; prev7 = f["daily"][-15:-8]   # skip the newest day: it is usually only partly published
            t7 = sum(sum(x[1]) for x in last7); v7 = sum(x[1][0] for x in last7); tp = sum(sum(x[1]) for x in prev7)
            c = chg(t7, tp)
            lines.append(f"{f['city']}, latest 7 days of police data (through {dfmt(last7[-1][0] if last7 else f['window_end'], '%b %-d')}): {t7:,} reports, {v7:,} of them violent"
                         + (f" ({'+' if c > 0 else ''}{c}% vs. the week before)." if c is not None else "."))
            top = ", ".join(f"{x['cat'].lower()} {x['n']:,}" for x in (f.get("cats") or [])[:3])
            if top: lines.append(f"Most reported in the last 30 days: {top}.")
        cn = d.get("county"); st = d.get("state"); nat = d.get("national") or {}
        if cn and cn.get("year") and cn.get("v_rate") is not None:
            lines.append(f"{cn['name']}, {cn['st']} ({cn['year']}, FBI): violent crime {r1(cn['v_rate'])} and property crime {r1(cn['p_rate'])} per 100,000"
                         + (f"; {st['name']} {r1(st['v_rate'])} and {r1(st['p_rate'])}" if st and st.get("v_rate") else "") + (f"; US {r1(nat['v_rate'])} and {r1(nat['p_rate'])}." if nat.get("v_rate") else "."))
        elif st and st.get("v_rate") is not None:
            lines.append(f"{st['name']} ({st['year']}, FBI): violent crime {r1(st['v_rate'])} and property crime {r1(st['p_rate'])} per 100,000" + (f" (US {r1(nat['v_rate'])} and {r1(nat['p_rate'])})." if nat.get("v_rate") else "."))
        items = []
        try:
            import crime_news as CN
            a = news_area(d["place"])
            if a:
                al = CN.reports(a).get("items") or []
                rec = [x for x in al if not x.get("earlier")]
                old = [x for x in al if x.get("earlier")]
                items = (rec + old)[:5]   # last 7 days first, then earlier (up to 30 days) so a quiet week still has facts
        except Exception:
            items = []
        if not lines and not items: return None
        rates = []   # structured copy of the FBI figures above (newsletter v5 draws them as bars); empty when the FBI rows are absent
        try:
            for nm, row in ((cn and cn.get("name"), cn), (st and st.get("name"), st), ("United States", nat)):
                if nm and row and row.get("v_rate") is not None and row.get("p_rate") is not None:
                    rates.append({"name": nm, "v": row["v_rate"], "p": row["p_rate"], "year": row.get("year")})
        except Exception:
            rates = []
        return {"label": d["place"]["label"], "url": url, "lines": lines, "items": items, "rates": rates if len(rates) >= 2 else [],
                "source": "Local police and news reports, police open data and FBI Crime Data Explorer"}
    except Exception:
        return None

ALERT_KM = 5.0          # within 5 km of the subscriber's area centre (their stored location is itself rounded to ~10 km)
ALERT_KM_CITY = 8       # city-level locations are geocoded to the city centre, so allow a slightly wider radius
ALERT_MAX_AGE_H = 24    # the incident must have occurred within the last 24 hours (most feeds lag more than that, so alerts are rare)
def alert_candidates(sub, now_ts=None, exclude=()):
    """Serious violent reports (homicide, shooting, robbery, aggravated assault, kidnapping) near a ZIP/city subscriber, newest first."""
    if not sub or sub.get("loc_lat") is None or sub.get("loc_kind") not in ("zip", "city") or sub.get("loc_cc") != "US": return []
    now_ts = now_ts or time.time(); la, lo = sub["loc_lat"], sub["loc_lon"]
    f = feed_for(la, lo)
    if not f: return []
    out = []
    for r in qa("SELECT id, feed, ts_utc, local, glat, glon, cat FROM serious WHERE feed=? AND ts_utc>=? ORDER BY ts_utc DESC LIMIT 200", (f["id"], int(now_ts - ALERT_MAX_AGE_H * 3600))):
        if r["id"] in exclude: continue
        d = _km(la, lo, r["glat"], r["glon"])
        if d <= (ALERT_KM if sub.get("loc_kind") == "zip" else ALERT_KM_CITY): out.append({**dict(r), "km": round(d, 1), "city": f["city"], "tz": f["tz"], "source": f["source"], "src_url": f["url"]})
    return out[:5]

# ------------------------------------------------------------------------------------------------ JSON APIs
def heat(feed):
    def f():
        cells = [[r[0], r[1], r[2], r[3], r[4]] for r in qa("SELECT glat, glon, v, p, o FROM grid WHERE feed=?", (feed,))]
        ser = [[r[0], r[1], r[2], r[3]] for r in qa("SELECT glat, glon, cat, local FROM serious WHERE feed=? ORDER BY ts_utc DESC LIMIT 400", (feed,))]
        fd = next((x for x in feeds() if x["id"] == feed), None)
        return {"feed": feed, "cells": cells, "serious": ser, "bbox": (fd or {}).get("bbox"), "city": (fd or {}).get("city")}
    return cached("heat:" + feed, f)
def counties_json():
    return cached("counties", lambda: {r["fips"]: [r["v_rate"], r["p_rate"], r["year"], r["coverage"], r["name"], r["st"]]
                                       for r in qa("SELECT fips, v_rate, p_rate, year, coverage, name, st FROM counties WHERE v_rate IS NOT NULL")})
def global_json():
    return cached("global", lambda: [[r["num"], r["iso3"], r["name"], r["rate"], r["year"]] for r in qa("SELECT num, iso3, name, rate, year FROM countries ORDER BY rate DESC")])
def feeds_json():
    return [{k: f.get(k) for k in ("id", "city", "st", "newest", "window_start", "window_end", "n_window", "n_prev", "lag", "source", "url", "license", "last_ok")} for f in feeds()]

# ------------------------------------------------------------------------------------------------ page
TILE = ''   # Nov 17 2026 (Matt): no logo mark on the site; the top bar carries the plain-text blackout.network wordmark

def _file(name):
    p = os.path.join(STATIC, os.path.basename(name))
    if not os.path.isfile(p): return 404, {"error": "not found"}
    ct = {"js": "application/javascript", "css": "text/css", "json": "application/json"}.get(name.rsplit(".", 1)[-1], "application/octet-stream")
    with open(p, "rb") as fh: return 200, fh.read(), ct

# ------------------------------------------------------------------------------------------------ full-screen media (Nov 17 2026, Matt)
# Same treatment as the Wire and the Latest tab heroes: a full-screen looping, silent, graded video hero (still image on phones,
# reduced motion and Save-Data) reusing tabhero.css (.bn-th*), then full-bleed sticky image panels behind the data sections.
# Media: theme_static/media/cr*.b64 served by /bnt/media; credits on /credits#crime, never on the images.
MEDIA_V = "1"
def media_hero():
    import theme as T
    v = MEDIA_V
    return (f'<link rel="stylesheet" href="{T.url("tabhero.css")}">'
            '<section id="bn_th" class="bn-th cr-th" aria-label="Crime near you">'
            '<div class="bn-th-s"><div class="bn-th-bg" aria-hidden="true">'
            f'<picture><source media="(max-width:700px)" srcset="/bnt/media/crhero-m.jpg?v={v}">'
            f'<img src="/bnt/media/crvid-d.jpg?v={v}" alt="" decoding="async" fetchpriority="high"></picture>'
            f'<video class="bn-th-v" muted loop playsinline preload="none" disablepictureinpicture tabindex="-1" '
            f'data-webm="/bnt/media/crvid-d.webm?v={v}" data-mp4="/bnt/media/crvid-d.mp4?v={v}"></video></div>'
            '<div class="bn-th-c"><p class="bn-th-k">Crime data</p><h1 class="cr-th-t">Crime near you</h1>'
            '<p class="cr-th-l">Real reports from local police and news, official rates and live heat maps for any US ZIP, city, county or state, or any country.</p></div>'
            '<a class="bn-th-cue" href="#cr-look" aria-label="Scroll to the lookup"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="1.6"/></svg></a>'
            '</div></section><div id="cr-look"></div>'
            '<script>(function(){var v=document.querySelector("#bn_th .bn-th-v"),n=navigator.connection||{},'
            'mm=function(q){return window.matchMedia&&matchMedia(q).matches};'
            'if(!v||innerWidth<=700||mm("(prefers-reduced-motion: reduce)")||n.saveData)return;'
            '[["webm","video/webm"],["mp4","video/mp4"]].forEach(function(a){var s=document.createElement("source");s.src=v.getAttribute("data-"+a[0]);s.type=a[1];v.appendChild(s)});'
            'v.muted=true;v.autoplay=true;v.preload="auto";v.addEventListener("playing",function(){v.classList.add("on")},{once:true});'
            'v.load();var p=v.play();if(p&&p.catch)p.catch(function(){})})()</script>')

def panel(key, inner, label):
    """Full-bleed panel: the image stays pinned full-screen behind the section while its data scrolls over it."""
    v = MEDIA_V
    return (f'<section class="cr-pan cr-pan-{key}" aria-label="{E(label)}"><div class="cr-pan-bg" aria-hidden="true"><picture>'
            f'<source media="(max-width:700px)" srcset="/bnt/media/crp{key}-m.jpg?v={v}">'
            f'<img src="/bnt/media/crp{key}-d.jpg?v={v}" alt="" loading="lazy" decoding="async"></picture></div>'
            f'<div class="cr-pan-in">{inner}</div></section>')

def render_page(q=""):
    fs = feeds(); nat = national() or {}; d = None
    if q: d = lookup_swr(q)
    fm = meta("fbi_meta"); cm = meta("countries_meta")
    newest = max((x["newest"] for x in fs), default=None)
    n_cty = (q1("SELECT COUNT(*) FROM counties WHERE year IS NOT NULL") or [0])[0] if _db() else 0
    n_cn = (q1("SELECT COUNT(*) FROM countries") or [0])[0] if _db() else 0
    stats = "".join(x for x in (
        f'<span><b>{len(fs)}</b> cities with live maps</span>' if fs else "",
        f'<span><b>{n(n_cty)}</b> US counties</span>' if n_cty else "",
        f'<span><b>{n(n_cn)}</b> countries</span>' if n_cn else "",
        f'<span>Newest police report <b>{E(dfmt(newest, "%b %-d"))}</b></span>' if newest else "") if x)
    hero = ('<section class="cr-hero"><div class="cr-ht"><h2 class="cr-h2">Look up a place</h2>'
            '<p>A US ZIP, city, county or state, or any country.</p></div>'
            f'<form class="cr-search" action="/crime" method="get" role="search"><label for="cr-q" class="cr-vh">Place</label>'
            f'<input id="cr-q" name="place" type="search" value="{E(q)}" maxlength="80" autocomplete="off" placeholder="ZIP, city, county, state or country" enterkeyhint="search">'
            '<button type="submit">Look up</button></form>'
            '<div class="cr-chips">' + "".join(f'<a class="cr-chip" href="/crime?place={urllib.parse.quote(x)}" data-q="{E(x)}">{E(x)}</a>' for x in
                                                ("60614", "Chicago, IL", "Cook County, IL", "Philadelphia", "Florida", "Canada")) + '</div>'
            + (f'<div class="cr-stats">{stats}</div>' if stats else "") + '</section>')
    if d and d.get("ok"): res = d["html"]
    elif d: res = f'<div class="cr-empty">{E(d["message"])}</div>'
    else: res = (lookup_swr("United States") or {}).get("html", "") if _db() else '<div class="cr-empty">Crime data is syncing. Please check back in a few minutes.</div>'
    result = f'<section class="cr-result" id="cr-result" aria-live="polite">{res}</section>'
    cities = ""
    if fs:
        cards = "".join(f'<a class="cr-city" href="/crime?place={urllib.parse.quote(x["city"] + ", " + x["st"])}" data-q="{E(x["city"] + ", " + x["st"])}">'
                        f'<b>{E(x["city"])}, {E(x["st"])}</b><span>{n(x["n_window"])} reports · 30 days</span>'
                        f'<small>Through {E(dfmt(x["window_end"], "%b %-d"))} · lag {E(x["lag"].split(" (")[0])}</small>{chg_html(chg(x["n_window"], x["n_prev"]), "vs. prior 30 days")}</a>' for x in fs)
        cities = _sec("Live data", "Cities with police feeds", '<p class="cv-sub">Updated every 30 minutes from each city\'s open-data portal.</p>' f'<div class="cr-cities">{cards}</div>', "cv-s8")
    usmap = _sec("The country", "Every US county",
                 '<p class="cv-sub">Violent crime per 100,000 residents, latest full FBI year. Grey means no recent complete data. Tap a county.</p>'
                 '<div class="cr-mapwrap"><div class="cr-map tall" id="cr-us" role="img" aria-label="Map of US counties shaded by violent crime rate"></div>'
                 '<div class="cr-scale"><span>Lower</span><i class="cr-grad"></i><span>Higher</span></div></div>', "cv-s9") if n_cty else ""
    top = qa("SELECT name, rate, year FROM countries WHERE year>=2018 ORDER BY rate DESC LIMIT 10") if _db() else []
    low = qa("SELECT name, rate, year FROM countries WHERE year>=2018 ORDER BY rate ASC LIMIT 10") if _db() else []
    rk = lambda rows: [{"name": r["name"], "v": r["rate"], "year": r["year"]} for r in rows]
    world = ""
    if n_cn:
        wviz = {"top": rk(top), "low": rk(low)}
        world = _sec("The world", "Homicide, country by country",
                     '<p class="cv-sub">Intentional homicides per 100,000 people, latest official year (UNODC via World Bank). Tap a country on the map or a bar.</p>'
                     '<div class="cr-mapwrap"><div class="cr-map tall" id="cr-world" role="img" aria-label="World map of countries shaded by homicide rate"></div>'
                     '<div class="cr-scale"><span>0</span><i class="cr-grad"></i><span>30+</span></div></div>'
                     '<div class="cv-twin"><div><h4 class="cv-h4">Highest</h4><div class="cv-viz" data-v="rank-top"></div></div>'
                     '<div><h4 class="cv-h4">Lowest</h4><div class="cv-viz" data-v="rank-low"></div></div></div>'
                     '<script type="application/json" class="cv-json">' + json.dumps({"rank": wviz}, separators=(",", ":")).replace("</", "<\\/") + '</script>', "cv-s10")
    go_ = ('<section class="cv-sec cv-go" id="cv-go"><span class="cv-k">Keep going</span><h3 class="cv-h">Don\'t stop here.</h3>'
           '<p class="cv-sub">Four more ways to see what is going on near you.</p>'
           '<div class="cv-gobtns">'
           '<a class="cv-btn" href="/map"><b>See it on the map</b><span>Live signals, pinned</span></a>'
           '<a class="cv-btn" href="/wire"><b>Latest crime stories</b><span>The Wire, newest first</span></a>'
           '<a class="cv-btn" href="#cr-look" data-focus="cr-q"><b>Compare another place</b><span>Any ZIP, city or country</span></a>'
           '<a class="cv-btn" href="/newsletter?utm_source=crime&amp;utm_medium=cta&amp;utm_campaign=crime"><b>Get crime alerts</b><span>Free brief, 7 AM &amp; 7 PM ET</span></a>'
           '</div></section>')
    how = ('<details class="cv-how"><summary class="cv-pill">How we get these numbers</summary><ul>'
           '<li><b>Official rates</b> come from the FBI Crime Data Explorer (UCR/NIBRS): offenses reported by city police and sheriffs, divided by the population those agencies cover. '
           'County figures add up every reporting agency in the county; when they cover less than 60% of residents we say so. The FBI publishes monthly data about 1 to 3 months behind.</li>'
           '<li><b>Near-real-time maps</b> use each city\'s own open-data incident feed, checked every 30 minutes. Most cities publish with a lag of 1 to 7 days, New York quarterly; '
           'every map shows its exact data window.</li>'
           '<li><b>Privacy:</b> we keep only the category, the hour and a location rounded to a block-sized (~200 m) grid. No names, case numbers, addresses, or victim or suspect details are collected or shown, '
           'and we never show demographic breakdowns.</li>'
           '<li><b>Context:</b> reports are not convictions, cities define offenses differently, and a busy downtown or tourist area shows more reports because more people are there. '
           'Use these numbers to stay informed, not to judge a neighborhood or its residents.</li>'
           f'<li><b>Sources:</b> {_src("FBI Crime Data Explorer", FBI_URL)} (public domain) · {_src("UNODC homicide data via World Bank", WB_URL)} (CC BY 4.0) · '
           'US Census ZIP-to-county and population files (public domain) · city portals listed on each map. Map tiles: '
           f'{_src("OpenFreeMap", "https://openfreemap.org/")} © {_src("OpenMapTiles", "https://www.openmaptiles.org/")} data © {_src("OpenStreetMap contributors", "https://www.openstreetmap.org/copyright")}. '
           f'FBI data last refreshed {E(_ago(fm.get("fetched")))}; homicide data updated by the World Bank {E(cm.get("lastupdated") or "")}.</li>'
           '<li>Research only: BLACKOUT.NETWORK is not a police or emergency service. In an emergency call 911 (or your local number).</li></ul></details>')
    body = (f'<main class="cr cr-full" id="main">{media_hero()}'
            f'<div class="cr-in">{hero}</div>'
            + panel("a", f'<div class="cr-in">{result}</div>', "Reports, statistics and the local heat map")
            + (panel("b", f'<div class="cr-in">{cities}{usmap}</div>', "Cities and US counties") if (cities or usmap) else "")
            + (panel("c", f'<div class="cr-in">{world}</div>', "World") if world else "")
            + f'<div class="cr-in">{go_}{how}</div></main>')
    foot = ('<footer class="cr-foot">BLACKOUT.NETWORK · <a href="/">The Wire</a> · <a href="/weather">Weather</a> · <a href="/#preppers">Preppers</a> · '
            '<a href="/newsletter">Newsletter</a> · <a href="/sources">Sources</a> · <a href="/privacy">Privacy</a> · <a href="/tos">Terms</a> · <a href="/credits#crime">Image credits</a></footer>')
    path = "/crime" + (f"?place={urllib.parse.quote(q)}" if q else "")
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "@id": f"{SITE}/crime#page", "url": f"{SITE}/crime", "name": TITLE, "description": DESC, "inLanguage": "en-US",
         "isPartOf": {"@type": "WebSite", "@id": f"{SITE}/#website", "url": SITE, "name": BRAND}, "about": [{"@type": "Thing", "name": "Crime statistics"}, {"@type": "Thing", "name": "Public safety"}],
         "breadcrumb": {"@id": f"{SITE}/crime#crumbs"}, "publisher": {"@id": f"{SITE}/#org"}},
        {"@type": "Organization", "@id": f"{SITE}/#org", "name": BRAND, "url": SITE, "logo": f"{SITE}/icons/icon-512.png", "email": "hello@blackout.network",
         "sameAs": ["https://x.com/BlkoutNtw", "https://www.youtube.com/@blkoutntw"]},
        {"@type": "BreadcrumbList", "@id": f"{SITE}/crime#crumbs", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": BRAND, "item": SITE + "/"}, {"@type": "ListItem", "position": 2, "name": "Crime", "item": f"{SITE}/crime"}]},
        {"@type": "Dataset", "name": "BLACKOUT.NETWORK crime statistics by US ZIP, city, county, state and country", "description": DESC, "url": f"{SITE}/crime",
         "creator": {"@id": f"{SITE}/#org"}, "isAccessibleForFree": True, "spatialCoverage": "United States; worldwide (homicide)",
         "isBasedOn": [FBI_URL, WB_URL] + [x["url"] for x in fs], "variableMeasured": ["Violent crime rate per 100,000", "Property crime rate per 100,000", "Intentional homicide rate per 100,000", "Reported incidents (30 days)"],
         "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": f"{SITE}/api/crime/global"},
                          {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": f"{SITE}/api/crime/counties"}]}]}
    title = TITLE if not (d and d.get("ok")) else f"Crime in {d['place']['label']}: rates, trends and map | {BRAND}"
    head = (sitenav.head_html("crime", path) + '<meta name="robots" content="index,follow,max-image-preview:large">'
            '<meta name="keywords" content="crime map, crime rate by ZIP code, crime statistics, county crime rate, violent crime rate, property crime, crime near me, homicide rate by country, FBI crime data">'
            '<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("</", "<\\/") + '</script>'
            '<link rel="stylesheet" href="/api/crime/app.css?v=6"><link rel="stylesheet" href="/api/crime/static/charts.css?v=6">')
    if title != TITLE: head = head.replace(f"<title>{E(TITLE)}</title>", f"<title>{E(title)}</title>", 1)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' + head +
            '<link rel="stylesheet" href="/theme.css"><link rel="icon" href="/favicon.ico?v=b2" sizes="any">'
            '<style>body{margin:0;background:var(--bn-bg,#0B0D10);overflow-x:hidden;overflow-x:clip}</style></head><body><a class="skip bn-skip" href="#main" style="position:absolute;left:-999px">Skip to content</a>'
            + sitenav.header_html("@crime") + body + foot + '<script src="/api/crime/static/charts.js?v=6" defer></script><script src="/api/crime/app.js?v=6" defer></script></body></html>').encode("utf-8")

def handle_get(path, qs):
    qs = qs or {}
    g = lambda k: ((qs.get(k) or [""])[0] if isinstance(qs.get(k), list) else (qs.get(k) or ""))
    if path in ("/crime", "/crime/"): return 200, render_page((g("place") or g("q")).strip()[:80]), "text/html"
    if path == "/api/crime/search":
        d = lookup_swr(g("q"))
        return (200 if d.get("ok") else 404), d
    if path == "/api/crime/news":
        return 200, news_json(g("q").strip()[:80])
    if path == "/api/crime/heat":
        fid = re.sub(r"[^a-z]", "", g("feed"))[:8]
        return 200, heat(fid)
    if path == "/api/crime/counties": return 200, counties_json()
    if path == "/api/crime/global": return 200, global_json()
    if path == "/api/crime/feeds": return 200, feeds_json()
    if path == "/api/crime/app.js": return _file("app.js")
    if path == "/api/crime/app.css": return _file("app.css")
    if path.startswith("/api/crime/static/"): return _file(path.rsplit("/", 1)[-1])
    return 404, {"error": "not found"}
