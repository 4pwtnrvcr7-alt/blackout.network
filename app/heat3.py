"""Heat Map v3 (preview, Dec 1 2026, Matt t161u): a 3D globe + flat map of every Wire story that names a real place.

GET /map                    the page (kill switch BN_MAP3=0 serves the Nov 17 page, signal_map.page2, unchanged)
GET /api/signal/map3        located Wire stories, compact rows (cols below), plus mapped / excluded counts
GET /api/signal/map3?live=1&after=<iso>  the newest located Wire stories (shared read, at most every 5 s), for the map's live poll
GET /api/signal/map3?ids=   the same rows for just these story ids (the page asks when the realtime stream announces new stories)
GET /api/signal/map3/item?id=  one story's short summary and source links, for the tap card

Rows come from the heat map's own feed (signal_map.heat_payload: heat_all + map_pins, the same verified, read-only positions).
STRICT location rule: a story is sent only with finite coordinates that are not (0, 0), a tier of exact or approx (never "region"
or "global"), and a named place that is not a generic word ("Global", "Worldwide", "International", "Earth" ...). Everything else
stays on the Wire only and is counted as excluded. Never geocodes online, never writes a database, never touches scoring."""
import calendar, json, math, os, re, sqlite3, threading, time
import heat3_geo

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "blackout.db")
COLS = ["id", "lat", "lon", "r", "k", "g", "t", "h", "loc", "src", "u", "prec", "fs", "s"]
GENERIC = re.compile(r"^\s*(?:the\s+)?(global|worldwide|world|international|earth|planet|multiple|various|several|unknown|unspecified|n/?a|none|online|"
                     r"internet|cyberspace|space|orbit|nationwide|everywhere|globe|the world|multiple countries|multiple locations)"
                     r"(?:\s*[\(\[][^)\]]{0,24}[\)\]])?\s*$", re.I)
_LK = threading.Lock()
_C = {"src": None, "v": None, "hv": 0, "hr": 0, "older": None, "bt": 0.0}

def on():
    return os.environ.get("BN_MAP3", "1") != "0"

def santa_on():
    """NORAD Santa Tracker easter egg on /map. Default off (Matt t518u). Restore: BN_SANTA=1."""
    return (os.environ.get("BN_SANTA") or "0").strip().lower() in ("1", "true", "yes", "on")

def _ok(lat, lon):
    try: la, lo = float(lat), float(lon)
    except (TypeError, ValueError): return False
    if not (math.isfinite(la) and math.isfinite(lo)): return False
    if abs(la) > 90 or abs(lo) > 180: return False
    if abs(la) < 0.01 and abs(lo) < 0.01: return False      # (0, 0) "Null Island" fallback
    return True

_COMPASS = re.compile(r"\b(?:NE|NW|SE|SW)\s+[A-Z][a-z]")      # "NE Portland" is northeast Portland, not Nebraska

def located(lat, lon, tier, prec, place, title=""):
    if not _ok(lat, lon): return False
    if (tier or "") not in ("exact", "approx"): return False
    if (prec or "").lower() in ("region", "global", ""): return False
    p = (place or "").strip()
    if not p or GENERIC.match(p): return False
    if (prec or "").lower() == "country" and "," in p:
        return False        # a country-centre pin labeled with a county/parish/city it does not sit on ("Caddo Parish, United States")
    if (prec or "").lower() == "state" and title and _COMPASS.search(title):
        st = p.split(",")[0].strip().lower()
        if st and st not in title.lower(): return False        # a state read only from a compass abbreviation: not a verified place
    return True

def honest(lat, lon, tier, prec, place, title="", cc=""):
    """located() plus the location-guard contradiction check. A pin is only served when both pass."""
    if not located(lat, lon, tier, prec, place, title): return False
    try:
        import location_guard as LG
        if LG.pin_contradicts_headline(title or "", place or "", cc=cc or "", precision=prec or ""):
            return False
    except Exception:
        pass
    return True


def _wt():
    try:
        import wire_timeline as WT
        return WT
    except Exception:
        return None

def _briefs(ids):
    """Short source summary per live story id (the Wire's own 's' text), read-only."""
    out = {}
    ids = [i for i in ids if i][:3000]
    if not ids or not os.path.exists(DB): return out
    WT = _wt()
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
        try:
            for k in range(0, len(ids), 500):
                q = ids[k:k + 500]
                for cid, brief, cat in c.execute(f"SELECT cluster_id, brief, category FROM clusters WHERE cluster_id IN ({','.join('?' * len(q))})", q):
                    s = ""
                    if WT and brief:
                        try: s = WT._sent((WT._brief(brief).get("what") or ""), 240)
                        except Exception: s = ""
                    out[cid] = (s, cat or "")
        finally: c.close()
    except sqlite3.Error:
        pass
    return out

def _iso_ago(days):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))

_WATER = re.compile(r"\b(?:Lake|Gulf of|Bay of|Strait of|Sea of|Mount|Mt\.?)\s+[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+)?|\b[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+)?\s+(?:River|Lake|Bay|Sound|Gulf|Canal|Creek)\b")

def _pin_city_named(loc, title):
    """The Wire's own pin city is spoken in the headline ("... in Kansas City", "Houston teen ... arrest in Delaware")."""
    city = (loc or "").split(",")[0].strip()
    return bool(city) and len(city) > 2 and bool(re.search(r"(?<![A-Za-z])" + re.escape(city) + r"(?![A-Za-z])", title or "", re.I))

def wire_honest(lat, lon, prec, loc, title):
    """honest() for a pin the Wire itself placed. The headline-vs-pin guard reads "Kansas City" as Kansas, "Lake Michigan" as Michigan and
    "arrest in Delaware" as a different state than the Houston pin, so it dropped real located stories. A pin whose own city is named in
    the headline is the Wire's place; otherwise water-body names are removed from the headline before the guard runs."""
    tier = "approx" if prec in ("state", "country") else "exact"
    if not located(lat, lon, tier, prec, loc, title): return False
    if prec in ("city", "county", "point") and _pin_city_named(loc, title): return True
    return honest(lat, lon, tier, prec, loc, _WATER.sub(" ", title or ""), "")

_NWS_ST = re.compile(r",\s*[A-Z]{2}\s+(?:through|until|from|till)\b")

def _is_us(loc, title):
    """A "...USA" label, or an NWS zone label with no country ("Lander Foothills") whose headline ends ", WY through Dec 6"."""
    return bool(re.search(r"(?:^|,\s*)(?:USA|United States)$", (loc or "").strip(), re.I) or _NWS_ST.search(title or ""))

_ST_CODE = re.compile(r"(?:,|\()\s*([A-Z]{2})\b(?!\.)")

def title_state(title, loc):
    """A US story whose label is not a town (NWS zone "Salt River and Wyoming Ranges, USA", a pin that contradicts the headline's state):
    the one state the headline names, as (lat, lon, "state", label), else None."""
    try:
        import map_pins, hub_place as HP, geo
        codes = set(map_pins._title_admin_codes(title or "", "US"))
        for m in _ST_CODE.finditer(title or ""):
            c = HP._us_states().get(m.group(1).lower())
            if c: codes.add(c)
        codes = {c for c in codes if c.startswith("US.")}
        if len(codes) != 1: return None
        a1 = next(iter(codes)); r = heat3_geo._admin_us(a1)
        if not r: return None
        nm = (geo.gaz().admin1.get(a1) or {}).get("name") or ""
        return (r[0], r[1], "state", (nm + ", USA") if nm else "")
    except Exception:
        return None

_TP = {}
_TP_HOW_OK = ("city_state", "city", "county", "state", "country", "dateline", "cue", "admin", "word")
_TP_HOW_NO = ("source", "feed", "none", "global", "region")

_NWS_PROD = re.compile(r"^(?:[A-Z][A-Za-z]+\s){1,4}(?:Watch|Warning|Advisory|Statement)\s+for\s+(?:Waters|Lake|[\d]+\s+count)")     # NWS marine / multi-county products
_US_CODE_TOK = re.compile(r"(?<![A-Za-z])([A-Z]{2})(?![A-Za-z])")

def first_state(loc, title=""):
    """CD-109: a US label that names several states or a marine zone ("22 counties in Eastern and Northwest Arkansas and Missouri, USA",
    "Waters from Sandy Hook NJ to Manasquan Inlet NJ", "Washington State, USA"): the first state it names, as (lat, lon, "state", label).
    Full state names match on word boundaries; two-letter codes only as standalone capitals."""
    try:
        import hub_place as HP, geo
        st = HP._us_states()
        for text in (loc or "", title or ""):
            hits = []
            low = text.lower()
            for k, code in st.items():
                if len(k) <= 2 or not code.startswith("US."): continue
                m = re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", low)
                if m: hits.append((m.start(), code))
            for m in _US_CODE_TOK.finditer(text):
                code = st.get(m.group(1).lower())
                if code and code.startswith("US.") and m.group(1) not in ("US", "NM"): hits.append((m.start(), code))     # "NM" in marine zones is nautical miles
            if hits:
                a1 = sorted(hits)[0][1]
                r = heat3_geo._admin_us(a1)
                if not r: continue
                nm = (geo.gaz().admin1.get(a1) or {}).get("name") or ""
                return (r[0], r[1], "state", (nm + ", USA") if nm else "")
    except Exception:
        return None
    return None

_A1_TOP = {}
_A1_AMBIG = {}
_DIR_REGION = re.compile(r"^(?:Eastern|Western|Northern|Southern|Central|Upper|Lower|North|South|East|West)(?:\s+\w+)?\s+Region$", re.I)

def admin_of_label(loc):
    """CD-109: a state/province label the city gazetteer misses ("Oyo State, Nigeria", "Tuscany, Italy", "Ituri, DR Congo"): the admin-1
    centre, only when the label's own last part is the same country the admin belongs to. (lat, lon, "state") or None."""
    try:
        import hub_place as HP, geo
        parts = [p.strip() for p in (loc or "").split(",") if p.strip()]
        if len(parts) != 2: return None
        cc = heat3_geo._cc_of(parts[1])
        h = HP.from_text(loc) or {}
        if not cc or h.get("level") != "state" or h.get("cc") != cc or not h.get("a1"): return None
        # The label already names this country's admin ("Eastern Region, Uganda", "Savannah, Ghana"). Use that
        # admin's centroid (or its most populous town if the admin has no stored point). A same-named city in
        # another country is not a guess when the country is in the label.
        r = geo.admin_centroid(a1=h["a1"])
        if r and r.get("lat") is not None:
            return (round(float(r["lat"]), 4), round(float(r["lon"]), 4), "state")
        best = _A1_TOP.get(h["a1"], 0)
        if best == 0:          # no stored label point for this admin: its most populous gazetteer town (memoised)
            best = None
            for c in geo.gaz().cities:
                if c[5] == h["a1"] and (best is None or (c[6] or 0) > (best[6] or 0)): best = c
            _A1_TOP[h["a1"]] = best
        if not best: return None
        return (round(float(best[2]), 4), round(float(best[3]), 4), "state")
    except Exception:
        return None

def _headline_pin(it):
    tg = text_place(dict(it, loc=""))
    if not tg: return None
    lab, la, lo = tg
    title = it.get("h") or ""
    if la is not None and lo is not None: g = (la, lo, "city")
    else:
        try: g = heat3_geo.resolve(lab)
        except Exception: g = None
    if not g: return None
    la, lo, pr = g
    if not wire_honest(la, lo, pr, lab, title): return None
    return (la, lo, pr, lab)

def text_place(it):
    """CD-109 (Dec 5 2026, Matt t642u: "Every single story the wire puts out must go in the map. Only unless there is no location."):
    (label, lat, lon) for a Wire item with no place label whose headline or summary names a real place, else None. Uses the Wire's own
    strict word-boundary geotagger (hub_place.locate_headline_first): the outlet's home town, "Global" and bare regions never count.
    Memoised per (id, headline, summary)."""
    title = it.get("h") or ""
    summ = it.get("s") or ""
    src = it.get("src") or []
    src = src[0] if isinstance(src, list) and src else (src if isinstance(src, str) else "")
    key = (it.get("id") or "", title, summ[:300])
    if key in _TP: return _TP[key]
    out = None
    try:
        import hub_place as HP
        g = HP.locate_headline_first(title, summ, src) or {}
        lab = (g.get("label") or "").strip()
        if lab and g.get("how") not in _TP_HOW_NO and not GENERIC.match(lab) and lab.lower() != "not listed":
            out = (lab, g.get("lat"), g.get("lon"))
    except Exception:
        out = None
    if len(_TP) > 20000: _TP.clear()
    _TP[key] = out
    return out

def _wire_row(it, seen, cut):
    """One /wire item -> a map3 row, or None. The Wire's own lat/lon win; a hub story that only carries a place label
    ("Phoenix, AZ, USA", "Ekiti State, Nigeria", "Japan") is placed with the offline gazetteer (heat3_geo, memoised per label).
    Stories with no real place stay on The Wire only. Every row still passes the same honest() place checks (wire_honest)."""
    iid, t = it.get("id"), it.get("t") or ""
    if not iid or iid in seen or t < cut: return None
    lat, lon, loc, title = it.get("lat"), it.get("lon"), (it.get("loc") or ""), (it.get("h") or "")
    if heat3_geo.usable_point(lat, lon) and heat3_geo.headline_as_place(loc, title):
        loc = heat3_geo.point_label(lat, lon, loc, title) or loc
    if not loc or GENERIC.match(loc) or loc.strip().lower() == "not listed":
        if heat3_geo.usable_point(lat, lon):
            loc = heat3_geo.point_label(lat, lon, loc, title) or loc
        if not loc or GENERIC.match(loc) or loc.strip().lower() == "not listed":
            tg = text_place(it)          # CD-109 (Matt t642u): a Wire story whose place is only in its headline or summary still goes on the map
            if not tg: return None
            loc, lat, lon = tg
    parts = [x.strip() for x in loc.split(",") if x.strip()]
    first = (parts[0] if parts else "").lower()
    prec = ("county" if re.search(r"\b(county|parish|borough)\b", first) else "state" if len(parts) == 2 and parts[1].lower() in ("usa", "united states")
            else "city" if len(parts) >= 2 else "country")        # the Wire's "City, ST, USA" label says how exact the point is
    if lat is None or lon is None:
        try:
            g = heat3_geo.resolve(loc)
        except Exception:
            g = None
        if not g:
            g = heat3_geo.named_water(loc)
            if not g and (_is_us(loc, title) or _NWS_PROD.match(title)):
                ts = title_state(title, loc) or first_state(loc, title)
                if ts: g, loc = ts[:3], (ts[3] or loc)
            if not g: g = admin_of_label(loc)
        if not g: return None
        lat, lon, prec = g
    if not wire_honest(lat, lon, prec, loc, title):
        # the pin contradicts the state the headline names (NYC pin, "NJ shootings"): the story is still located, at the state the headline names
        ts = title_state(title, loc) if _is_us(loc, title) else None
        if not ts or not ts[3] or not located(ts[0], ts[1], "approx", "state", ts[3], title):
            # CD-109: the pin disagrees with the headline ("Perak shelters 338 evacuees" pinned at Kuala Lumpur): place it where the
            # headline/summary says (strict word-boundary geotagger), and only if that place passes the same checks
            hp = _headline_pin(it)
            if not hp: return None
            lat, lon, prec, loc = hp
        else:
            lat, lon, prec, loc = ts
    ls = it.get("l") or []
    src = it.get("src") or []
    try: rk = max(0, min(10, int(it.get("r") or 0)))
    except (TypeError, ValueError): rk = 0
    seen.add(iid)
    return [iid, round(float(lat), 4), round(float(lon), 4), rk, it.get("k") or "other", it.get("g") or "gl", t, title, loc[:120],
            (src[0] if src else "")[:60], ((ls[0] or {}).get("u") or "")[:500] if ls else "", prec, it.get("fs") or t, (it.get("s") or "")[:300]]

def wire_fill(known, days=7, pages=4, sev=None, deadline=None):
    """Dec 1 2026 (Matt t204u, then t215u/t216u: "All of the stories between the wire and the heat map should sync in real time").
    Every located story the Wire shows (/wire: id, place, lat, lon or a place label) is added to the map, not only when the map's own
    table is behind. Read-only; ids already mapped are skipped."""
    WT = _wt()
    if WT is None: return []
    out, seen, before, cut = [], set(known), None, _iso_ago(days)
    for _ in range(pages):
        if deadline and time.time() > deadline: break
        try: pg = WT.page(before, None, 250, "", False, None, None, None, sev, None, None, None)
        except Exception as ex:
            print("heat3 wire_fill:", str(ex)[:160], flush=True); break
        items = (pg or {}).get("items") or []
        if not items: break
        for it in items:
            r = _wire_row(it, seen, cut)
            if r: out.append(r)
        last = items[-1]
        if (last.get("t") or "") < cut: break
        before = (pg or {}).get("next") or ((last.get("t") or "") + "|" + (last.get("id") or ""))
    return out

def wire_fill_hi(known, days=None, pages=6, deadline=None):
    """Dec 4 2026 (Matt 1:23 PM, "War & conflict 0 at 7+ across ALL"): wire_fill pages the newest 1,000 Wire items, which is only the last
    ~12 h, and a high-rank story (7+) older than that never reached the map even though the Wire shows it (Kyiv opera strike, Strait of Hormuz,
    Papua riots all rank 7 and were missing). Rank 7+ is rare and the point of the severity filter, so the Wire's own high-rank pages
    (sev=hi, same public gate) are read separately, as far back as the history horizon."""
    return wire_fill(known, days or HIST_DAYS, pages, sev="hi", deadline=deadline)

# ---- CD-109 (Dec 5 2026, Matt t642u: "The map is still not syncing with the wire. Every single story the wire puts out must go in the map.
# Only unless there is no location.") Measured on live at 5:45 PM ET: 284 of the 1,768 /wire stories of the last 24 h had a place and were not
# on the map; 243 of them sat past the 1,000th newest Wire item, the most wire_fill ever read (4 pages x 250). The map now keeps its own
# index of EVERY located Wire story in the last WX_DAYS days, read from the same wire_timeline.page() as /wire: a background thread re-reads
# the head of the Wire after every hub release (wire_released) and at least every WX_EVERY_S s, and back-fills the rest of the window in
# small slices (WX_SLICE pages, then yields), so a story is on the map within one cycle and no page-count cap exists any more.
WX_DAYS = int(os.environ.get("BN_M3_WX_DAYS", "7"))
WX_EVERY_S = float(os.environ.get("BN_M3_WX_EVERY", "30"))
WX_SLICE = int(os.environ.get("BN_M3_WX_SLICE", "3"))
WX_FILL_GAP_S = float(os.environ.get("BN_M3_WX_GAP", "2"))           # pause between back-fill slices (one web core)
WX_FULL_EVERY_S = float(os.environ.get("BN_M3_WX_FULL", "3600"))      # a full re-read of the window drops rows the Wire no longer shows
WX_PAGE = 250
_WX = {"rows": {}, "top": "", "cursor": None, "full": False, "pass_ids": set(), "pass_t": 0.0, "t": 0.0, "ver": 0, "pages": 0,
       "err": None, "ms": 0, "started": False, "missing": {}, "alert": None, "checks": 0}
_WX_LK = threading.Lock()
_WX_EV = threading.Event()
_WXS = {}                 # id -> (item signature, row) so an unchanged Wire item is not re-geocoded every pass
WX_MIN_GAP_S = float(os.environ.get("BN_M3_WX_MIN_GAP", "5"))      # release-triggered passes at most this often

def wire_released(ids=None):
    """wire_timeline._release() calls this when the hub publishes: the index re-reads the head of the Wire now, not on its next tick."""
    _WX_EV.set()

def _wx_page(before):
    WT = _wt()
    if WT is None: return None
    args = (before, None, WX_PAGE, "", False, None, None, None, None, None, None, None)
    pg = WT.page(*args)
    if before:
        # an older page is read once per pass: do not leave it on the Wire's warm list (it would be rebuilt every 8-20 s for 3 min)
        try: WT._PA.pop(WT._pkey(*args), None)
        except Exception: pass
    return pg

def _wx_take(items, cut, seen_ids):
    """Fold one Wire page into the index. Returns (oldest t on the page, changed)."""
    changed = False
    rows = _WX["rows"]
    for it in items:
        iid = it.get("id")
        if not iid: continue
        seen_ids.add(iid)
        sig = (it.get("t"), it.get("h"), it.get("loc"), it.get("lat"), it.get("lon"), it.get("r"), it.get("k"), (it.get("s") or "")[:80])
        prev = _WXS.get(iid)
        if prev is not None and prev[0] == sig and (prev[1] is None or (prev[1][6] or "") >= cut):
            r = prev[1]                       # unchanged Wire item: reuse its row (the head is re-read every release)
        else:
            r = _wire_row(it, set(), cut)
            if len(_WXS) > 60000: _WXS.clear()
            _WXS[iid] = (sig, r)
        if r is None:
            if rows.pop(iid, None) is not None: changed = True
            continue
        if rows.get(iid) != r:
            rows[iid] = r; changed = True
    return (items[-1].get("t") or "") if items else "", changed

def wire_index_step(deadline=None):
    """One pass: the head of the Wire down to the last pass's newest story (minus LIVE_SLACK_S), then up to WX_SLICE pages of back-fill."""
    if _wt() is None: return False
    t0 = time.time(); cut = _iso_ago(WX_DAYS); changed = False; pages = 0
    try:
        now = time.time()
        if _WX["full"] and now - _WX["pass_t"] > WX_FULL_EVERY_S:
            _WX["full"], _WX["cursor"], _WX["pass_ids"], _WX["pass_t"] = False, None, set(), now
        if not _WX["pass_t"]: _WX["pass_t"] = now
        # head
        stop = ""
        if _WX["top"]:
            try: stop = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(calendar.timegm(time.strptime(_WX["top"][:19] + "Z", "%Y-%m-%dT%H:%M:%SZ")) - LIVE_SLACK_S))
            except ValueError: stop = ""
        before, newtop = None, ""
        for _ in range(40):
            pg = _wx_page(before); pages += 1
            items = (pg or {}).get("items") or []
            if not items: break
            newtop = newtop or (items[0].get("t") or "")
            last_t, ch = _wx_take(items, cut, _WX["pass_ids"]); changed |= ch
            if not stop or last_t < stop or last_t < cut or (pg or {}).get("end"): break
            before = (pg or {}).get("next") or (last_t + "|" + (items[-1].get("id") or ""))
            if deadline and time.time() > deadline: break
        if newtop: _WX["top"] = max(_WX["top"], newtop)
        head_next = (before if before else ((pg or {}).get("next") if items else None)) if newtop else None
        if newtop and not head_next and (pg or {}).get("end"): _WX["full"] = True         # the whole window fit on the head pages
        # back-fill toward the end of the window
        if not _WX["full"]:
            before = _WX["cursor"] or head_next
            for _ in range(WX_SLICE if head_next or _WX["cursor"] else 0):      # the Wire answered nothing at the top: not ready, never "full"
                if deadline and time.time() > deadline: break
                pg = _wx_page(before); pages += 1
                items = (pg or {}).get("items") or []
                if not items:
                    _WX["full"] = True; break
                last_t, ch = _wx_take(items, cut, _WX["pass_ids"]); changed |= ch
                before = (pg or {}).get("next") or (last_t + "|" + (items[-1].get("id") or ""))
                if last_t < cut or (pg or {}).get("end"):
                    _WX["full"] = True; break
            _WX["cursor"] = None if _WX["full"] else before
            if _WX["full"]:
                # a finished full pass: drop rows the Wire no longer shows
                gone = [k for k in _WX["rows"] if k not in _WX["pass_ids"]]
                for k in gone: _WX["rows"].pop(k, None)
                changed |= bool(gone)
                _WX["pass_ids"], _WX["pass_t"] = set(), time.time()
        # drop rows that aged out of the window
        ti = COLS.index("t")
        old = [k for k, r in _WX["rows"].items() if (r[ti] or "") < cut]
        for k in old: _WX["rows"].pop(k, None)
        changed |= bool(old)
        _WX["err"] = None
    except Exception as ex:
        _WX["err"] = str(ex)[:160]
        print("heat3 wire index:", _WX["err"], flush=True)
    _WX["pages"] += pages; _WX["t"] = time.time(); _WX["ms"] = int((time.time() - t0) * 1000)
    if changed:
        with _WX_LK: _WX["ver"] += 1
    return changed

_WXR = {"ver": -1, "rows": []}

def wire_index_rows():
    """Every located Wire story in the index (map3 rows), newest first. Re-sorted only when the index changed."""
    ver = _WX["ver"]
    if _WXR["ver"] != ver or not _WXR["rows"] and _WX["rows"]:
        ti = COLS.index("t")
        _WXR["rows"] = sorted(list(_WX["rows"].values()), key=lambda r: r[ti] or "", reverse=True); _WXR["ver"] = ver
    return _WXR["rows"]

def _wx_run():
    # boot: let the disk copy be served and the gazetteer warm first (CD-92 / t620u), then index
    d = float(os.environ.get("BN_M3_WX_DELAY", "60")); end = time.time() + d + 240
    time.sleep(d)
    while time.time() < end:
        g = globals().get("_GEO")
        if g is None or g.is_set(): break
        time.sleep(2)
    while True:
        try:
            wire_index_step(deadline=time.time() + 20)
            sync_check()
        except Exception as ex:
            print("heat3 wire index loop:", str(ex)[:160], flush=True)
        # keep back-filling quickly until the whole window is indexed, then wait for a release or the next tick
        time.sleep(WX_MIN_GAP_S if _WX["full"] else 0)
        _WX_EV.wait(WX_FILL_GAP_S if not _WX["full"] else max(0.0, WX_EVERY_S - WX_MIN_GAP_S))
        _WX_EV.clear()

def wire_index_start():
    if _WX["started"] or os.environ.get("BN_M3_WX", "1") == "0": return False
    _WX["started"] = True
    threading.Thread(target=_wx_run, name="m3-wire-idx", daemon=True).start()
    return True

# ---- served-vs-Wire sync check: a located Wire story that is not in what /api/signal/map3 served for more than one cycle is an ALERT.
_SERVED = {}        # win -> (t, ids)
SYNC_GRACE_S = float(os.environ.get("BN_M3_SYNC_GRACE", "120"))

def _note_served(win, rows):
    try: _SERVED[win] = (time.time(), frozenset(r[0] for r in rows))
    except Exception: pass

def sync_check(now=None):
    """Compare the index (every located Wire story) with the ids the last 24 h map3 answer carried. A story first seen by the index more than
    SYNC_GRACE_S ago and still not served on two checks in a row logs 'ALERT map-sync' with the count and up to 10 ids."""
    now = now or time.time()
    sv = _SERVED.get("24h")
    if not sv or now - sv[0] > 600 or not _WX["full"]: return None
    ti = COLS.index("t"); day = _iso_ago(1)
    miss = _WX["missing"]; cur = {}
    for iid, r in _WX["rows"].items():
        if (r[ti] or "") < day or iid in sv[1]: continue
        cur[iid] = miss.get(iid) or now
    _WX["missing"] = cur; _WX["checks"] += 1
    late = sorted(k for k, t in cur.items() if now - t > SYNC_GRACE_S)
    _WX["alert"] = {"n": len(late), "ids": late[:10], "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))} if late else None
    if late: print("ALERT map-sync: %d located Wire stories missing from the map for more than %d s: %s" % (len(late), SYNC_GRACE_S, ",".join(late[:10])), flush=True)
    return _WX["alert"]

def sync_status():
    return {"indexed": len(_WX["rows"]), "full": _WX["full"], "pages_read": _WX["pages"], "last_ms": _WX["ms"], "err": _WX["err"],
            "index_t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_WX["t"])) if _WX["t"] else None,
            "missing_now": len(_WX["missing"]), "alert": _WX["alert"], "checks": _WX["checks"]}

def _merge_index(rows, win):
    """Add every indexed Wire story inside the window that the map's own rows do not already carry (same id = same story)."""
    if not _WX["rows"]: return rows
    key = (id(rows), len(rows), win, _WX["ver"], int(time.time() // 60))
    hit = _MIX.get(win)
    if hit and hit[0] == key: return hit[1]
    since = _since(win); ti = COLS.index("t")
    have = {r[0] for r in rows}
    add = [r for r in wire_index_rows() if r[0] not in have and (not since or (r[ti] or "") >= since)]
    out = (add + list(rows)) if add else rows
    _MIX[win] = (key, out)
    return out

_MIX = {}

# The newest Wire stories for the map's live poll (?live=1&after=<iso>): one shared read of the top of the Wire at most every
# LIVE_S seconds, whatever the number of open maps, so a story the hub just released is on every map within seconds.
_LIVE = {"t": 0.0, "rows": [], "n": 0, "located": 0}
_LIVE_LK = threading.Lock()
LIVE_S = float(os.environ.get("BN_M3_LIVE_S", "5"))
LIVE_N = int(os.environ.get("BN_M3_LIVE_N", "60"))       # newest Wire items per snapshot. MUST stay 60: wire_timeline.page() caches this limit; an odd limit (120) builds on the request path under the live lock and hangs /api/signal/map3?live=1
LIVE_SLACK_S = 1800                                        # the client re-sends a 30 min older "after": a story released with an older timestamp than the newest one seen is never skipped

_LIVE_BUSY = [False]
LIVE_COLD_WAIT = float(os.environ.get("BN_M3_LIVE_WAIT", "6"))   # a cold start waits this long for the first snapshot, then answers empty (the client polls again in 15 s)

def _live_refresh():
    """One snapshot of the newest Wire stories. Runs in its own thread so a slow Wire read can never hold a request open."""
    try:
        WT = _wt()
        rows, n, loc = [], 0, 0
        if WT is not None:
            try:
                pg = WT.page(None, None, LIVE_N, "", False, None, None, None, None, None, None, None)
                seen = set()
                for it in (pg or {}).get("items") or []:
                    n += 1
                    l = (it.get("loc") or "").strip()
                    if l and l not in ("Not listed", "Global"): loc += 1
                    r = _wire_row(it, seen, _iso_ago(2))
                    if r: rows.append(r)
            except Exception as ex:
                print("heat3 live:", str(ex)[:160], flush=True)
        with _LIVE_LK:
            _LIVE["rows"], _LIVE["n"], _LIVE["located"], _LIVE["t"] = rows, n, loc, time.time()
    finally:
        _LIVE_BUSY[0] = False

def live(qs):
    """Dec 4 2026 (Matt t566u, "Auto follow isn't working"): this read used to run on the request, under one lock. When the Wire read was slow (28 s to
    127 s on the live site, a 524 at the edge) every map's 8 s live poll was aborted, no new pin ever reached the client and Auto-Follow had nothing to
    follow. Now the snapshot is refreshed in a background thread (single flight) and every request answers at once with the latest one; only the very
    first request after a restart waits (up to LIVE_COLD_WAIT s)."""
    after = (_first(qs, "after") or "")[:20]
    now = time.time()
    with _LIVE_LK:
        cold = not _LIVE["t"]
        if now - _LIVE["t"] >= LIVE_S and not _LIVE_BUSY[0]:
            _LIVE_BUSY[0] = True
            threading.Thread(target=_live_refresh, name="m3-live", daemon=True).start()
    if cold:
        end = time.time() + LIVE_COLD_WAIT
        while time.time() < end and not _LIVE["t"] and _LIVE_BUSY[0]:
            time.sleep(0.05)
    with _LIVE_LK:
        rows, n, loc = _LIVE["rows"], _LIVE["n"], _LIVE["located"]
    fi = COLS.index("fs"); ti = COLS.index("t")
    if after:        # the client dedupes by id, so re-sending the last 30 min costs a few KB and can never lose a late-stamped story
        try: after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(calendar.timegm(time.strptime(after[:19] + "Z", "%Y-%m-%dT%H:%M:%SZ")) - LIVE_SLACK_S))
        except ValueError: after = ""
    out = [r for r in rows if not after or max(r[ti] or "", r[fi] or "") > after]
    return {"cols": COLS, "rows": out, "live": {"wire": n, "located": loc, "mapped": len(rows), "every_s": LIVE_S},
            "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))}

def convert(body):
    """heat rows (heat_all.COLS) -> map3 rows (COLS) + counts. Pure function of the heat body."""
    cols = (body or {}).get("cols") or []
    ix = {c: i for i, c in enumerate(cols)}
    def gv(r, k, d=None):
        i = ix.get(k)
        return r[i] if i is not None and i < len(r) else d
    WT = _wt()
    src_rows = (body or {}).get("rows") or []
    keep, excl = [], 0
    for r in src_rows:
        if honest(gv(r, "lat"), gv(r, "lon"), gv(r, "tier", "exact"), gv(r, "prec"), gv(r, "place"), gv(r, "title") or "", gv(r, "cc") or ""): keep.append(r)
        else: excl += 1
    br = _briefs([gv(r, "id") for r in keep if not gv(r, "arch")])
    rows = []
    for r in keep:
        rid, title, place = gv(r, "id"), gv(r, "title") or "", gv(r, "place") or ""
        lat, lon = round(float(gv(r, "lat")), 4), round(float(gv(r, "lon")), 4)
        if heat3_geo.headline_as_place(place, title):
            lab = heat3_geo.point_label(lat, lon, place, title)
            if lab:
                place = lab
        s, raw_cat = br.get(rid, ("", ""))
        arch = bool(gv(r, "arch"))
        k = "other"; g = "gl"
        if WT:
            try: k = WT.cat_key(raw_cat or gv(r, "cat") or "", title, arch)
            except Exception: pass
            try: g = WT.region_key(place, title, lat, lon)
            except Exception: pass
            if g == "gl":
                try: g = WT._reg_ll(lat, lon) or "gl"
                except Exception: pass
        try: rk = max(0, min(10, int(gv(r, "rank") or 0)))
        except (TypeError, ValueError): rk = 0
        rows.append([rid, lat, lon, rk, k, g, gv(r, "t") or "", title, place[:120], (gv(r, "src") or "")[:60],
                     (gv(r, "url") or "")[:500], gv(r, "prec") or "", gv(r, "fs") or gv(r, "t") or "", s])
    cov = (body or {}).get("coverage") or {}
    total = cov.get("total")
    if not isinstance(total, int): total = len(src_rows)
    return {"generated": (body or {}).get("generated"), "window_days": (body or {}).get("window_days") or 7, "cols": COLS, "rows": rows,
            "counts": {"wire_total": total, "mapped": len(rows), "excluded_no_location": max(0, total - len(rows))},
            "rule": "Only stories with a specific named place (city, county, state or country) are mapped. "
                    "No-location, region-only, generic (Global / Worldwide / International) and (0, 0) items are excluded."}

def _hist():
    try:
        import heat3_hist as H
        if not H.on() or H.self_src(): return None   # live site: never HTTP-backfill from itself
        return H
    except Exception:
        return None

def _first(qs, k): return ((qs or {}).get(k) or [""])[0]


WINS = {"1h": 1, "6h": 6, "24h": 24, "7d": 168, "30d": 720, "all": None}

def _win(qs):
    w = (_first(qs, "win") or "24h").lower()
    return w if w in WINS else "24h"

def _since(win):
    hours = WINS.get(win, 24)
    if hours is None: return ""
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

def _rows_since(rows, cols, since):
    if not since: return list(rows)
    ix = {c: i for i, c in enumerate(cols)}.get("t", 6)
    return [r for r in rows if (r[ix] or "") >= since]

def hist_window_days(win):
    """How far back a map window should reach. All uses the stored-history horizon (HIST_DAYS)."""
    return {"7d": 7, "30d": 30, "all": HIST_DAYS}.get(win)

def hist_covers(rows, days, cols=None):
    """True when `rows` reach about `days` days back. Two-day slack for a still-filling store.
    A 36-hour pool must not be treated as a complete 7 d / 30 d / All answer."""
    if not rows or not days:
        return False
    ix = {c: i for i, c in enumerate(cols or COLS)}.get("t", 6)
    times = [r[ix] for r in rows if r[ix]]
    if not times:
        return False
    return min(times) <= _iso_ago(max(0, int(days) - 2))

def hist_partial(hx, win, rows=None, cols=None):
    """Client keeps retrying while history is unready, still building, or shallower than the window."""
    if win in ("1h", "6h", "24h"):
        return False
    if not hx or not hx.get("ready") or (hx.get("building") and not hx.get("disk")):
        return True
    days = hist_window_days(win)
    if not days:
        return False
    if rows is not None:
        return not hist_covers(rows, days, cols)
    oldest = hx.get("oldest") or ""
    if not oldest:
        return True
    return oldest > _iso_ago(max(0, int(days) - 2))


# ---------------------------------------------------------------------------------------------------------------------------------
# 7 days / 30 days / All (Matt t446u: "the time filter on the Maps does not work past one day").
# Why it added nothing: the map's own feed (heat_all.build) reads blackout.db, and the scanner keeps only HISTORY_D = 7 days of clusters;
# the cloud hub's stories (wire_hub.db, the bulk of the Wire) were only read by wire_fill, which pages the newest 4 x 250 Wire items, i.e. a
# few hours. And "older" (the 30 days / All rows) only ever came from the preview-only HTTP backfill, which is a no-op on the live site.
# Fix: one background read of the Wire's own stored rows for the last HIST_DAYS days: the depth store first (wire_depth.db holds the
# live mirror, the trends archive and 60/150 days of free feeds — the only set on the public node that actually reaches 7 d / 30 d),
# then blackout.db + wire_hub.db + the trends archive for anything not yet mirrored. Same public gate / place rules as every other pin,
# cached HX_TTL seconds and rebuilt in the background (stale-while-revalidate), so a window switch is one cached read and never waits
# on SQLite.
HIST_DAYS = int(os.environ.get("BN_M3_HIST_DAYS", "30"))
HX_TTL = float(os.environ.get("BN_M3_HIST_TTL", "900"))
HX_IDLE_S = 1800                # a stale history is only rebuilt while someone has asked for 7 d / 30 d / All in the last 30 min
HX_BUDGET_S = float(os.environ.get("BN_M3_HIST_BUDGET", "100"))        # wall-clock cap for one build (newest rows first)
HX_SCAN = int(os.environ.get("BN_M3_HIST_SCAN", "40000"))               # stored rows read per build, newest first
# CD-109: caps sit above the Wire's own volume (7,137 live stories on Dec 5), so a located Wire story is never capped off the map
CAPS = {"24h": int(os.environ.get("BN_M3_CAP_24H", "20000")), "7d": int(os.environ.get("BN_M3_CAP_7D", "20000")),
        "30d": int(os.environ.get("BN_M3_CAP_30D", "20000")), "all": int(os.environ.get("BN_M3_CAP_ALL", "20000"))}
HX_GEO = int(os.environ.get("BN_M3_HIST_GEO", "400"))      # label-only depth rows geocoded per history pass (1-core budget)
_HX = {"rows": [], "t": 0.0, "used": 0.0, "ver": 0, "building": False, "ok": False, "err": None, "ms": 0, "scanned": 0, "oldest": "", "newest": ""}
_HX_LK = threading.Lock()
_BLD = threading.Lock()

def _wire_hist_items(days, limit=None, deadline=None):
    """Public Wire items (same gate and item builder as /wire) with a place label, newest first, for the last `days` days. A generator: the
    stored rows are streamed (never fetched all at once; a 512 MB node cannot hold 30 days of briefs) and each one is built, yielded and dropped.
    Reads blackout.db + wire_hub.db (the Wire's temp view), then the trends archive, read-only."""
    WT = _wt()
    if WT is None: return
    limit = limit or HX_SCAN
    cut = _iso_ago(days); n = 0; seen = set()
    try: WT._TL.fast_xu = True        # this thread only (thread-local): the Post-on-X link and its five tags are not needed to place a pin
    except Exception: pass
    srcs = [(False, f"SELECT {WT._LIVE_COLS} FROM clusters WHERE {WT._TCOL} >= ? AND {WT._wl_sql()} AND COALESCE(location,'') <> '' ORDER BY {WT._TCOL} DESC LIMIT ?", lambda: WT._ro(WT.DB)),
            (True, f"SELECT {WT._ARCH_COLS} FROM stories WHERE {WT._ATCOL} >= ? AND watchlist IN (0,1) AND COALESCE(location,'') <> '' ORDER BY {WT._ATCOL} DESC LIMIT ?", lambda: WT._hdb())]
    for arch, sql, opener in srcs:
        c = None
        try:
            c = opener()
            if c is None: continue
            cur = c.execute(sql, (cut, limit))
            while True:
                batch = cur.fetchmany(200)
                if not batch: break
                for r in batch:
                    n += 1
                    try:
                        if not WT._public_row(r, arch): continue
                        it = WT._item(r, arch, warm_budget=[0])
                        import wire_translate as _WTR
                        if _WTR.is_held(it): continue        # Dec 4 2026 (pt481u): English not ready, no pin text in the source language
                    except Exception:
                        continue
                    if it and WT._hq_hide(it):
                        continue
                    if it and it.get("id") not in seen:
                        seen.add(it["id"]); yield it
                time.sleep(0.02)                  # the public node has one core: never hog it
                if (deadline and time.time() > deadline) or n >= limit: break
        except Exception as ex:
            print("heat3 hist read:", str(ex)[:160], flush=True)
        finally:
            if c is not None:
                try: c.close()
                except Exception: pass
    try: WT._TL.fast_xu = False
    except Exception: pass

def _depth_hist_items(days, limit=None, deadline=None, require_lat=True):
    """Located Wire items from the depth store (wire_depth.db: live + trends-archive mirror + 60/150 days of free feeds).
    This is the store that actually holds 7 d / 30 d history on the public node; blackout.db is pruned to 7 days and
    wire_fill only pages a few hours of hub stories. A generator: one JSON item at a time (never fetchall) and read-only.
    Missing, disabled (BN_WIRE_DEPTH=0) or not-yet-built store is a no-op.
    require_lat=True (default) yields rows that already have lat/lon. require_lat=False yields labelled rows that still
    need a gazetteer fix, so a later pass can deepen a shallow located-only first read."""
    if os.environ.get("BN_WIRE_DEPTH", "") == "0":
        return
    try:
        import wire_depth as WD
        path = WD.DB
    except Exception:
        return
    if not path or not os.path.exists(path):
        return
    limit = limit or HX_SCAN
    cut = _iso_ago(days)
    c = None
    try:
        c = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=0.5)
        try:
            c.execute("PRAGMA busy_timeout=500")
        except sqlite3.Error:
            pass
        # Already-placed rows first (lat/lon present): heat3_geo.resolve of a label is too expensive
        # on this 1-core node and was starving the scan (the first pass spent its 100 s budget on the
        # newest ~2,000 live rows and never reached the 27,000-row archive mirror). When require_lat is
        # False, labelled-but-unplaced rows are yielded so a later bounded geocode pass can fill 7 d / 30 d.
        py_loc = False
        try:
            if require_lat:
                loc_sql = ("AND COALESCE(json_extract(j, '$.loc'), '') <> '' "
                           "AND json_extract(j, '$.lat') IS NOT NULL "
                           "AND json_extract(j, '$.lon') IS NOT NULL ")
            else:
                loc_sql = ("AND COALESCE(json_extract(j, '$.loc'), '') <> '' "
                           "AND (json_extract(j, '$.lat') IS NULL OR json_extract(j, '$.lon') IS NULL) ")
            cur = c.execute(
                "SELECT j FROM items WHERE t >= ? AND j IS NOT NULL "
                + loc_sql +
                "ORDER BY t DESC LIMIT ?",
                (cut, limit),
            )
        except sqlite3.Error:
            cur = c.execute(
                "SELECT j FROM items WHERE t >= ? AND j IS NOT NULL ORDER BY t DESC LIMIT ?",
                (cut, limit),
            )
            py_loc = True
        n = 0
        while True:
            batch = cur.fetchmany(200)
            if not batch:
                break
            for (j,) in batch:
                n += 1
                try:
                    it = json.loads(j) if not isinstance(j, dict) else j
                except Exception:
                    continue
                if not it or not it.get("id"):
                    continue
                if py_loc:
                    if not (it.get("loc") or "").strip():
                        continue
                    placed = it.get("lat") is not None and it.get("lon") is not None
                    if require_lat and not placed:
                        continue
                    if (not require_lat) and placed:
                        continue
                try:     # Dec 5 2026 (Matt t602u): an outlet-home place is re-checked against the headline (map pin follows)
                    import wire_timeline as _WTH
                    _WTH._fix_home_loc(it)
                except Exception:
                    pass
                yield it
            time.sleep(0.02)                  # the public node has one core: never hog it
            if (deadline and time.time() > deadline) or n >= limit:
                break
    except Exception as ex:
        print("heat3 hist depth:", str(ex)[:160], flush=True)
    finally:
        if c is not None:
            try:
                c.close()
            except Exception:
                pass


def _depth_rowcount():
    """How many rows the depth store currently holds (0 if it is missing or unreadable). Cheap, read-only."""
    try:
        import wire_depth as WD
        if not WD.DB or not os.path.exists(WD.DB):
            return 0
        c = sqlite3.connect("file:%s?mode=ro" % WD.DB, uri=True, timeout=0.5)
        try:
            return int(c.execute("SELECT COUNT(*) FROM items").fetchone()[0] or 0)
        finally:
            c.close()
    except Exception:
        return 0


def hist_build(days=None, now=None):
    """Build (synchronously) the located-row history for the last `days` days. Returns (rows newest first, stories scanned, ms); never raises.
    Reads the depth store first (the real 7 d / 30 d history), then blackout.db + wire_hub.db + the trends archive to catch
    anything the depth store has not yet mirrored. Bounded by HX_SCAN and HX_BUDGET_S."""
    days = days or HIST_DAYS
    t0 = time.time(); dl = t0 + HX_BUDGET_S
    cut = _iso_ago(days); seen, rows, n = set(), [], 0
    n_depth = 0
    stop = False
    # depth first so a full 30-day store is not starved by the live cap. A located-only depth pass can
    # return just the last day or two (archive rows often store a place label without lat/lon). In that
    # case keep going: a bounded geocode of labelled depth rows, then the live/archive path, so 7 d / 30 d / All
    # actually deepen. Skip those slower paths only when the located depth set already covers `days`.
    def _take(it, name):
        nonlocal n, n_depth, stop
        n += 1
        if name == "depth":
            n_depth += 1
        r = _wire_row(it, seen, cut)
        if r:
            rows.append(r)
        if n >= HX_SCAN or time.time() > dl:
            stop = True
            return True
        return False
    for it in _depth_hist_items(days, HX_SCAN, dl, True):
        if _take(it, "depth"):
            break
    if (not hist_covers(rows, days)) and (not stop) and time.time() <= dl:
        geo_n = 0
        for it in _depth_hist_items(days, HX_SCAN, dl, False):
            n += 1
            r = _wire_row(it, seen, cut)
            if r:
                rows.append(r)
                geo_n += 1
            if geo_n >= HX_GEO or n >= HX_SCAN or time.time() > dl:
                stop = True
                break
    if (not hist_covers(rows, days)) and (not stop) and time.time() <= dl:
        for it in _wire_hist_items(days, HX_SCAN, dl):
            if _take(it, "live"):
                break
    try:        # every rank 7+ story inside the horizon, however the pass above ended (the severity filter must never come up empty because the pool was shallow)
        have = {r[0] for r in rows}
        for r in wire_fill_hi(have, days, 8, deadline=time.time() + 15):
            if r[0] not in have: rows.append(r); have.add(r[0])
    except Exception as ex:
        print("heat3 hist hi pass:", str(ex)[:160], flush=True)
    ti = COLS.index("t")
    rows.sort(key=lambda r: r[ti] or "", reverse=True)
    # Retry shortly when the depth store was empty, still filling (rowcount grew past what we scanned),
    # or we ran out of budget before the scan finished (stale-while-revalidate).
    dc = _depth_rowcount()
    hist_build._n_depth = n_depth
    hist_build._depth_miss = bool(dc > max(n_depth, 0) + 500 or (stop and time.time() > dl and dc > n_depth))
    return rows, n, int((time.time() - t0) * 1000)

def _hx_run():
    try:
        rows, scanned, ms = hist_build()
        ti = COLS.index("t")
        if _GEO.is_set(): hq_warm_rows(rows)      # place fixes memoised here, off the request path, before the new history is swapped in
        ready_t = time.time()
        if getattr(hist_build, "_depth_miss", False) or (not hist_covers(rows, HIST_DAYS)):
            ready_t = ready_t - HX_TTL + 45          # depth was not ready or the pass is still shallower than HIST_DAYS; retry soon
        n_depth = int(getattr(hist_build, "_n_depth", 0) or 0)
        with _HX_LK:
            have = len(_HX["rows"] or [])
            shallow = _HX["ok"] and have >= 200 and len(rows) < 0.6 * have
        if shallow:
            # Dec 4 2026 (Matt t513u, "All is broken"): right after a deploy the depth store is still empty and this pass reads only the newest
            # few dozen live stories. Never let it replace the 30-day history we already serve (from the persistent disk or an earlier pass):
            # keep the deeper rows, merge in anything new, and try again in 45 s.
            with _HX_LK:
                seen = {r[0] for r in _HX["rows"]}
                merged = [r for r in rows if r[0] not in seen] + list(_HX["rows"])
                cut = _iso_ago(HIST_DAYS)
                merged = [r for r in merged if (r[ti] or "") >= cut]
                merged.sort(key=lambda r: r[ti] or "", reverse=True)
                _HXD["shallow"] = _HXD.get("shallow", 0) + 1
                soon = _HXD["shallow"] <= 4          # a few quick retries while the depth store refills, then the normal TTL (never a CPU loop)
                _HX.update(rows=merged, t=(time.time() - HX_TTL + 45) if soon else time.time(), ver=_HX["ver"] + 1, ok=True, err=None, ms=ms, scanned=scanned,
                           oldest=(merged[-1][ti] if merged else ""), newest=(merged[0][ti] if merged else ""))
            print("heat3 hist: shallow pass (%d rows, depth %d) kept the %d-row history; retry in %s" % (len(rows), n_depth, have, "45 s" if soon else "%d s" % HX_TTL), flush=True)
            return
        with _HX_LK:
            _HX.update(rows=rows, t=ready_t, ver=_HX["ver"] + 1, ok=True, err=None, ms=ms, scanned=scanned,
                       oldest=(rows[-1][ti] if rows else ""), newest=(rows[0][ti] if rows else ""),
                       depth=n_depth, depth_db=_depth_rowcount(), disk=False)
            _HXD["shallow"] = 0
        if n_depth > 0: _hx_disk_save(rows)
        print("heat3 hist: %d located rows from %d stored stories in %d ms (oldest %s, depth %d)" % (
            len(rows), scanned, ms, _HX["oldest"], int(getattr(hist_build, "_n_depth", 0) or 0)), flush=True)
    except Exception as ex:
        with _HX_LK: _HX["err"] = str(ex)[:160]; _HX["t"] = time.time() - HX_TTL + 30      # retry in 30 s
        print("heat3 hist build failed:", str(ex)[:160], flush=True)
    finally:
        with _HX_LK: _HX["building"] = False

HX_DISK_EVERY = 600.0        # seconds between history writes to the persistent disk
HX_DISK_MAX_AGE = float(os.environ.get("BN_M3_HIST_DISK_AGE", "43200"))   # a saved history older than 12 h is not used
_HXD = {"saved": 0.0, "tried": False, "lk": threading.Lock()}

def _hx_disk_path():
    p = disk_path()
    return os.path.join(os.path.dirname(p), "hist.json") if p else None

def _hx_disk_save(rows):
    """Dec 4 2026 (Matt t513u): the 7 d / 30 d / All history is kept on the persistent disk too, so a deploy restart serves it at once
    instead of a 24 h map for the 3-6 minutes the depth store needs to come back. Atomic write, at most every HX_DISK_EVERY s; never raises."""
    try:
        p = _hx_disk_path()
        if not disk_on() or not p or len(rows or []) < 200: return
        now = time.time()
        if now - _HXD["saved"] < HX_DISK_EVERY: return
        _HXD["saved"] = now
        def _w():
            with _HXD["lk"]:
                tmp = None
                try:
                    d = os.path.dirname(p) or "."
                    os.makedirs(d, exist_ok=True)
                    import tempfile
                    fd, tmp = tempfile.mkstemp(prefix=".m3h_", suffix=".tmp", dir=d)
                    with os.fdopen(fd, "w") as f:
                        json.dump({"saved": now, "cols": COLS, "rows": rows}, f, separators=(",", ":")); f.flush(); os.fsync(f.fileno())
                    os.replace(tmp, p); tmp = None
                    print("heat3 hist disk: saved %d rows to %s" % (len(rows), p), flush=True)
                except Exception as ex: print("heat3 hist disk save:", str(ex)[:160], flush=True)
                finally:
                    if tmp:
                        try: os.unlink(tmp)
                        except OSError: pass
        threading.Thread(target=_w, name="heat3-hist-disk", daemon=True).start()
    except Exception as ex: print("heat3 hist disk save:", str(ex)[:160], flush=True)

def _hx_disk_prime():
    """Install the saved history (once per process) when this process has none yet. Its age is kept as the build time, so the normal
    TTL rebuild still runs in the background; the shallow-pass guard in _hx_run keeps these rows until a real pass is as deep."""
    if _HXD["tried"]: return False
    _HXD["tried"] = True
    try:
        p = _hx_disk_path()
        if not disk_on() or not p or not os.path.exists(p): return False
        with open(p) as f: j = json.load(f)
        rows, at = j.get("rows") or [], float(j.get("saved") or 0)
        if list(j.get("cols") or []) != list(COLS) or len(rows) < 200 or time.time() - at >= HX_DISK_MAX_AGE: return False
        cut = _iso_ago(HIST_DAYS); ti = COLS.index("t")
        rows = [r for r in rows if (r[ti] or "") >= cut]
        with _HX_LK:
            if _HX["ok"]: return False
            _HX.update(rows=rows, t=at, ver=_HX["ver"] + 1, ok=True, err=None, oldest=(rows[-1][ti] if rows else ""), newest=(rows[0][ti] if rows else ""), disk=True)
        print("heat3 hist disk: serving %d saved rows (%d s old) until the first full pass" % (len(rows), int(time.time() - at)), flush=True)
        return True
    except Exception as ex:
        print("heat3 hist disk load:", str(ex)[:160], flush=True)
        return False

def hist_kick(force=False, use=False):
    """Start a background rebuild when the cached history is missing or older than HX_TTL. Never blocks. use=True marks that a visitor asked for
    7 d / 30 d / All: a stale history is rebuilt only while that happened in the last HX_IDLE_S (the boot call builds it once, so the first tap is instant)."""
    if not _HXD["tried"]: _hx_disk_prime()
    now = time.time()
    grown = False
    try:
        # the depth store is rebuilt on each instance; a first pass that ran mid-mirror must not be cached for 15 min
        grown = _depth_rowcount() > int(_HX.get("depth_db") or 0) + 500
    except Exception:
        grown = False
    with _HX_LK:
        if use: _HX["used"] = now
        if _HX["building"]: return
        if not force and _HX["ok"]:
            if now - _HX["t"] < HX_TTL and not grown:
                return
            if not grown and now - _HX["used"] > HX_IDLE_S:
                return
        _HX["building"] = True
    threading.Thread(target=_hx_run, name="heat3-hist", daemon=True).start()

def hist_state():
    with _HX_LK:
        return {"rows": _HX["rows"], "ver": _HX["ver"], "ok": _HX["ok"], "building": _HX["building"], "err": _HX["err"],
                "oldest": _HX["oldest"], "newest": _HX["newest"], "ms": _HX["ms"], "scanned": _HX["scanned"], "t": _HX["t"], "disk": bool(_HX.get("disk"))}

def _cap_rows(rows, ti, ri, cap, win=None):
    """At most `cap` pins: everything from the last 24 h first (the live view never loses a pin), then the older ones by rank, newest first.
    For 30 d / All, a share of the leftover slots is reserved for stories older than 7 days so a full 7 d pool cannot make 30 d and All look identical."""
    if len(rows) <= cap: return rows
    day = _iso_ago(1)
    new = [r for r in rows if (r[ti] or "") >= day]
    old = [r for r in rows if (r[ti] or "") < day]
    rest = max(0, cap - len(new))
    if win in ("30d", "all") and rest:
        week = _iso_ago(7)
        mid = [r for r in old if (r[ti] or "") >= week]
        older = [r for r in old if (r[ti] or "") < week]
        reserve = min(len(older), rest // 3)
        mid_s = sorted(mid, key=lambda r: (r[ri], r[ti] or ""), reverse=True)[:rest - reserve]
        old_s = sorted(older, key=lambda r: (r[ri], r[ti] or ""), reverse=True)[:reserve]
        return new + mid_s + old_s
    old_s = sorted(old, key=lambda r: (r[ri], r[ti] or ""), reverse=True)
    return new + old_s[:rest]

_WC = {}
_WLAST = {}                 # win -> (key, rows, info): the last good window answer, served while a fresh one is built in the background
_WLK = threading.Lock()
_WBUSY = set()              # windows being rebuilt right now (one build per window)

def swr_on():
    """Dec 3 2026 (Matt t452u): the cached map rows are always served at once and refreshed in a background thread. BN_M3_SWR=0 restores the old
    behaviour (a visitor's request rebuilds an expired copy inline, which could take 19-25 s on a busy core)."""
    return os.environ.get("BN_M3_SWR", "1") != "0"

FRESH_WAIT_S = float(os.environ.get("BN_M3_FRESH_WAIT", "6"))      # Refresh (?fresh=1) waits this long for the background rebuild
SWR_MAX_AGE = float(os.environ.get("BN_M3_SWR_MAX_AGE", "21600"))     # a stale copy older than this (6 h) is never served: the request waits for a real build

def _window_build(base_rows, cols, win, older, key, hx):
    since = _since(win)
    ix = {c: i for i, c in enumerate(cols)}; ti, ri = ix.get("t", 6), ix.get("r", 3)
    rows = _rows_since(base_rows, cols, since)
    info = {"history": {"ready": hx["ok"], "building": hx["building"], "rows": len(hx["rows"]), "oldest": hx["oldest"], "ver": hx["ver"], "err": hx["err"], "disk": hx.get("disk", False)}}
    if hx["ok"]:
        seen = {r[0] for r in rows}
        for r in _rows_since(hx["rows"], cols, since):
            if r[0] not in seen: rows.append(r); seen.add(r[0])
    if older and win in ("30d", "all"):          # the preview's HTTP backfill (heat3_hist); empty on the live site
        seen = {r[0] for r in rows}
        for r in _rows_since(older, cols, since):
            if r[0] not in seen: rows.append(list(r)); seen.add(r[0])
    rows.sort(key=lambda r: r[ti] or "", reverse=True)
    rows = _cap_rows(rows, ti, ri, CAPS.get(win, 5000), win)
    with _WLK:
        if len(_WC) > 8: _WC.clear()
        _WC[key] = (rows, info)
        _WLAST[win] = (key, rows, info, time.time())
    return rows, info

def window_rows(base_rows, cols, win, older=None):
    """base_rows (the map's own feed + wire_fill) plus the stored history, for one window, deduplicated, capped, newest first.
    Returns (rows, info). For 24 h and shorter the history is not needed (the base feed already holds the last day).
    7d / 30d / All: stale-while-revalidate. When only the base feed moved on (same history version), the previous answer for this window is
    served at once and the new one is built in a background thread, one build per window."""
    since = _since(win)
    ix = {c: i for i, c in enumerate(cols)}
    rows = _rows_since(base_rows, cols, since)
    info = {"history": None}
    if win in ("1h", "6h"): return rows, info
    hx = hist_state()
    # Dec 4 2026 (t513u): the map's own feed holds only the newest ~12 h of located stories, so 24 h also takes the stored history (when it is
    # ready; never a wait, never "partial") - otherwise 24 h drew half a day and the client's own 24 h count disagreed with the API.
    if win == "24h" and (not hx["ok"] or not base_rows): return rows, info      # an empty base feed stays "warming" (the client retries)
    key = (id(base_rows), len(base_rows), win, hx["ver"], hx["ok"], len(older or ()))
    with _WLK: hit = _WC.get(key); last = _WLAST.get(win)
    if hit is not None: return hit
    if swr_on() and last is not None and last[0][3:] == key[3:] and hx["ok"] and time.time() - last[3] < SWR_MAX_AGE:
        with _WLK:
            go = win not in _WBUSY
            if go: _WBUSY.add(win)
        if go:
            def run():
                try: _window_build(base_rows, cols, win, older, key, hx)
                except Exception as ex: print("heat3 window rebuild failed:", win, str(ex)[:160], flush=True)
                finally:
                    with _WLK: _WBUSY.discard(win)
            try: threading.Thread(target=run, name="heat3-win-" + win, daemon=True).start()
            except Exception:
                with _WLK: _WBUSY.discard(win)
        return last[1], last[2]
    return _window_build(base_rows, cols, win, older, key, hx)


# ---------------------------------------------------------------------------------------------------------------------------------
# Dec 4 2026 (Matt): "no visitor ever sees an empty map after a deploy". Every deploy restarts the one instance, and the first 24 h map3 request
# then built the rows inside the request (14.6 s after #546, 100 s+ after #549, ~8 min after #551: the Wire is still coming back and the core is
# shared with the boot warm-ups). Now the last good base rows (what _build_base produced) are also kept on the Render persistent disk
# (BN_MAP3_DISK, default <BN_PERSIST_DIR or /var/data>/map3/last_good.json, only when that disk is a real mount). A new instance installs that
# copy into _C at boot (disk_prime, called from the boot prewarm) or on the first request, serves it at once, and builds the real rows in one
# background thread; the first finished build replaces it. A copy older than SWR_MAX_AGE is never served. Kill switch: BN_M3_DISK=0.
DISK_MIN = 150              # a copy needs at least this many rows (same bar as heat3_cache.MIN_ROWS)
DISK_EVERY = 120.0          # seconds between disk writes
KICK_EVERY = 60.0           # a failed/degraded background build is retried at most this often
_DK = {"tried": False, "saved": 0.0, "kick": 0.0, "n": 0, "wlk": threading.Lock(), "info": {}}

def disk_on():
    return os.environ.get("BN_M3_DISK", "1") != "0"

def disk_path():
    p = os.environ.get("BN_MAP3_DISK")
    if p: return p
    try:
        import disk_persist
        if disk_persist.on(): return os.path.join(disk_persist.DIR, "map3", "last_good.json")
    except Exception: pass
    return None

def _disk_save(v):
    """Write the base rows atomically (temp file + os.replace) off the build thread. Never raises; at most one write per DISK_EVERY seconds."""
    try:
        p = disk_path()
        rows = v.get("rows") or []
        if not disk_on() or not p or v.get("warming") or len(rows) < DISK_MIN: return
        now = time.time()
        if now - _DK["saved"] < DISK_EVERY or _DK["n"] and len(rows) < 0.5 * _DK["n"]: return
        _DK["saved"] = now
        def _w():
            with _DK["wlk"]:
                tmp = None
                try:
                    d = os.path.dirname(p) or "."
                    os.makedirs(d, exist_ok=True)
                    import tempfile
                    fd, tmp = tempfile.mkstemp(prefix=".m3_", suffix=".tmp", dir=d)
                    with os.fdopen(fd, "w") as f:
                        json.dump({"saved": now, "cols": COLS, "v": v}, f, separators=(",", ":")); f.flush(); os.fsync(f.fileno())
                    os.replace(tmp, p); tmp = None
                    _DK["n"] = len(rows)
                    print("heat3 disk: saved %d rows to %s" % (len(rows), p), flush=True)
                except Exception as ex: print("heat3 disk save:", str(ex)[:160], flush=True)
                finally:
                    if tmp:
                        try: os.unlink(tmp)
                        except OSError: pass
        threading.Thread(target=_w, name="heat3-disk", daemon=True).start()
    except Exception as ex: print("heat3 disk save:", str(ex)[:160], flush=True)

def _disk_load():
    """(v, saved_at) from the persistent disk, or None (no disk, no file, wrong columns, too few rows, older than SWR_MAX_AGE)."""
    try:
        p = disk_path()
        if not disk_on() or not p or not os.path.exists(p): return None
        with open(p) as f: j = json.load(f)
        v, at = j.get("v"), float(j.get("saved") or 0)
        if not isinstance(v, dict) or list(j.get("cols") or []) != list(COLS) or len(v.get("rows") or []) < DISK_MIN: return None
        if time.time() - at >= SWR_MAX_AGE: return None
        return v, at
    except Exception as ex:
        print("heat3 disk load:", str(ex)[:160], flush=True)
        return None

def disk_prime():
    """Install the persistent-disk copy as the served rows if this process has nothing yet. True when installed. Cheap (one file read); never raises."""
    if not swr_on() or not disk_on(): return False
    with _LK:
        if _C["v"] is not None: return False
    got = _disk_load()
    if got is None: return False
    v, at = got
    v = dict(v); v["disk"] = True
    with _LK:
        if _C["v"] is not None: return False
        _C["src"], _C["v"], _C["hv"], _C["hr"], _C["older"], _C["bt"] = None, v, -1, -1, None, at
    _DK["n"] = len(v["rows"])
    print("heat3 disk: serving %d rows saved %d s ago until the first build finishes" % (len(v["rows"]), int(time.time() - at)), flush=True)
    return True

def _kick_build(force=False):
    """One background build of the real rows (single flight with every other build). A retry of a failed/degraded one waits KICK_EVERY seconds."""
    now = time.time()
    if not force and now - _DK["kick"] < KICK_EVERY: return
    if not _BLD.acquire(blocking=False): return
    _DK["kick"] = now
    def _run():
        try:
            body, H, hv, hour, hc = _keys()
            with _LK:
                ok = _C["src"] is body and _C["v"] is not None and _C.get("hv") == hv and _C.get("hr") == hour
            if not ok: _build_base(body, H, hv, hour, hc)
        except Exception as ex: print("heat3 base build failed:", str(ex)[:160], flush=True)
        finally: _BLD.release()
    try: threading.Thread(target=_run, name="heat3-base", daemon=True).start()
    except Exception: _BLD.release()

def _cold_serve(qs):
    """(v, older) from the persistent-disk copy while this process has not finished its own first build; None otherwise (normal path)."""
    if not swr_on() or not disk_on() or _first(qs, "seed"): return None
    with _LK:
        have, src = _C["v"] is not None, _C["src"]
    if not have and not _DK["tried"]:
        _DK["tried"] = True; disk_prime()
        with _LK: have, src = _C["v"] is not None, _C["src"]
    if not have or src is not None: return None
    with _LK:
        v, older, bt = _C["v"], _C.get("older"), _C.get("bt") or 0
    if time.time() - bt >= SWR_MAX_AGE: return None
    _kick_build()
    return v, older

def _build_base(body, H, hv, hour, heat3_cache):
    """The map's own rows for one 10-minute slot: convert + wire_fill + history merge + seed. The slow step (Wire timeline pages, up to 19-25 s on a
    busy core). Stores the result in _C and returns (v, older)."""
    v = convert(body); older = None
    v["warming"] = body.get("source") != "wire" or len(body.get("rows") or []) < 400      # t180u/t181u: the fallback feed, or a Wire still filling after a deploy, is "warming up", not "0 signals"
    try:
        cut24 = _iso_ago(1); ti = COLS.index("t")
        wire_index_start()
        if _WX["full"] and _WX["rows"]:       # CD-109: the index already holds every located Wire story of the window (no 1,000-item cap)
            known = {r[0] for r in v["rows"]}
            extra = [r for r in wire_index_rows() if r[0] not in known]
        else:
            extra = wire_fill({r[0] for r in v["rows"]})          # t215u/t216u: every located Wire story, always (was: only below 300 in 24 h)
        try: extra = extra + wire_fill_hi({r[0] for r in v["rows"]} | {r[0] for r in extra}, deadline=time.time() + 12)      # every rank 7+ story the Wire shows, not only the newest ~12 h
        except Exception as ex: print("heat3 wire_fill_hi failed:", str(ex)[:160], flush=True)
        if extra:
            v["rows"] = v["rows"] + extra; v["filled"] = len(extra)
            v["counts"] = dict(v.get("counts") or {}, mapped=len(v["rows"]))
    except Exception as ex: print("heat3 wire_fill failed:", str(ex)[:160], flush=True)
    if not v["rows"]: v["warming"] = True       # nothing mapped at all is a feed that is not ready, never "0 mapped"
    if v.get("filled") and len(v["rows"]) >= 20 and not (body.get("source") != "wire"): v["warming"] = False      # pins in hand: say so, never "warming" over a drawn globe
    if H:
        try: v, older = H.merge(v)
        except Exception as ex: print("heat3 hist merge failed:", str(ex)[:160], flush=True); older = None
    v["window_days"] = 7
    if heat3_cache is not None:
        try: v = heat3_cache.merge_seed(v, COLS)      # a freshly deployed instance serves the previous instance's finished rows until its own Wire is back
        except Exception as ex: print("heat3 seed merge:", str(ex)[:160], flush=True)
    if v.get("seeded"): v["warming"] = False
    if H: v["hist"] = {k: x for k, x in H.status().items() if k in ("recent", "older", "seed", "t", "err")}
    if _GEO.is_set(): hq_warm_rows(v["rows"], v.get("cols"))      # same: new rows' place fixes are computed in this background build
    tok = "%x-%x-%d" % (id(body) & 0xffffff, hv, hour)
    v["v"] = tok
    with _LK:
        cur = _C["v"] if _C["src"] is None else None      # the persistent-disk copy is still being served: a build over a half-filled Wire must not replace it
        if cur is not None and (v.get("warming") or len(v["rows"]) < 0.5 * len(cur["rows"])):
            print("heat3 base build is degraded (%d rows vs %d on disk); still serving the disk copy" % (len(v["rows"]), len(cur["rows"])), flush=True)
            return cur, None
        _C["src"], _C["v"], _C["hv"], _C["hr"], _C["older"], _C["bt"] = body, v, hv, hour, older, time.time()
    _disk_save(v)
    return v, older

def _keys():
    """The cache key parts for the map's own rows right now. On a cold process the first signal_map.heat_payload() is the slow build (Wire read, 10 s to minutes)."""
    import signal_map
    body = signal_map.heat_payload()
    H = _hist()
    if H:
        try: H.start()          # a Gunicorn worker may have inherited a dead thread from the master; restart it
        except Exception as ex: print("heat3 hist start:", str(ex)[:160], flush=True)
    hv = H.version() if H else 0
    hour = int(time.time() // 600)
    try:
        import heat3_cache
        sv = heat3_cache.seed_version()
    except Exception:
        heat3_cache, sv = None, 0
    hour = hour * 1000 + sv      # a new deploy seed changes the cache key
    return body, H, hv, hour, heat3_cache


def _current(qs):
    """(rows body, older) for this request: the cached one, a stale one while a background build runs, or (cold node, nothing to serve) a build in the request."""
    body, H, hv, hour, heat3_cache = _keys()
    with _LK:
        if _C["src"] is body and _C["v"] is not None and _C.get("hv") == hv and _C.get("hr") == hour: v, older = _C["v"], _C.get("older")
        else: v = None
    if v is None:
        t_req = time.time(); stale = None
        with _LK:
            if _C["v"] is not None and swr_on() and time.time() - (_C.get("bt") or 0) < SWR_MAX_AGE: stale = (_C["v"], _C.get("older"))
        if stale is not None:
            # stale-while-revalidate: serve the last good rows now, refresh them in a background thread (one build at a time)
            v, older = stale
            if _BLD.acquire(blocking=False):
                def _run(body=body, H=H, hv=hv, hour=hour, hc=heat3_cache):
                    try:
                        with _LK:
                            ok = _C["src"] is body and _C["v"] is not None and _C.get("hv") == hv and _C.get("hr") == hour
                        if not ok: _build_base(body, H, hv, hour, hc)
                    except Exception as ex: print("heat3 base rebuild failed:", str(ex)[:160], flush=True)
                    finally: _BLD.release()
                try: threading.Thread(target=_run, name="heat3-base", daemon=True).start()
                except Exception: _BLD.release()
            if _first(qs, "fresh"):
                # the Refresh button asked for the newest rows: wait (at most FRESH_WAIT_S) for the background build instead of serving the old copy
                t_end = time.time() + FRESH_WAIT_S
                while time.time() < t_end:
                    with _LK:
                        if (_C.get("bt") or 0) >= t_req and _C["v"] is not None: v, older = _C["v"], _C.get("older"); break
                    time.sleep(0.1)
        else:
            with _BLD:        # single flight: a cold node used to build this once per waiting request thread (a 15 s poll from every open map), starving the one core
                with _LK:
                    if _C["src"] is body and _C["v"] is not None and _C.get("hv") == hv and _C.get("hr") == hour: v, older = _C["v"], _C.get("older")
                if v is None: v, older = _build_base(body, H, hv, hour, heat3_cache)
    return v, older


_H_USA_ST = re.compile(r"\s*,\s*(?:USA|U\.S\.A?\.?|United States)\s*,\s*[A-Z]{2}\b")
_H_USA = re.compile(r"\s*,\s*(?:USA|United States)\b(?=\s+(?:until|through|for|by|in|at)\b|\s*[.;:]?\s*$)")


def display_headline(h):
    """Dec 4 2026 (Matt): headlines are shown in full, everywhere. (#574 used to cut ", USA, LA" / ", USA" off NWS-style headlines on the map; that
    trimming is reverted. The place is on the card's location line AND the headline keeps it.) Kept as a no-op so callers need no change."""
    return h


# Dec 5 2026 (t620u, map3 empty ~10 min after the 4:44 PM deploy): _hq_scrub runs hub_place.fix_row_place over every row of every map3 answer,
# and a cold process pays the offline gazetteer load + the small-places database build inside the FIRST request (6 s on an idle 8-core box,
# 200-440 s on the shared Render core while ~15 background threads run), so the disk copy installed at boot was not answered until it finished.
# Until the gazetteer is warm, the request path only APPLIES fixes already memoised (never computes one); bn-geo-warm (render_app) loads
# the gazetteer, fills the memo for the disk copy and the stored history, then marks it ready. BN_M3_HQ_COLD=1 restores the old behaviour.
_GEO = threading.Event()
def geo_ready():
    return _GEO.is_set() or os.environ.get("BN_M3_HQ_COLD", "0") == "1"

def hq_warm_rows(rows, cols=None):
    """Fill the place-fix memo for these rows (full compute, never on a request thread). Never raises; returns the row count looked at."""
    try:
        _strict_scrub({"cols": cols or COLS, "rows": rows})      # fill the strict-gate memo here, off the request thread
        once = _hq_scrub({"cols": cols or COLS, "rows": rows}, cold=True)
        _hq_scrub(once, cold=True)      # payload() scrubs twice (the answer, then the window rows): the second pass sees the already-fixed place
        return len(rows or [])
    except Exception as ex:
        print("heat3 hq warm:", str(ex)[:120], flush=True); return 0

def hq_warm_all():
    """The disk copy (or the built rows) and the stored history, then ready. Called once by bn-geo-warm after the gazetteer is loaded."""
    t0 = time.time(); n = 0
    try:
        with _LK: cur = _C.get("v")
        if cur and cur.get("rows"): n += hq_warm_rows(cur["rows"], cur.get("cols"))
        if not _HXD["tried"]: _hx_disk_prime()
        hx = hist_state()
        if hx.get("rows"): n += hq_warm_rows(hx["rows"])
    except Exception as ex: print("heat3 hq warm all:", str(ex)[:120], flush=True)
    _GEO.set()
    print("heat3 hq warm: %d rows in %.1f s; place fixes are live" % (n, time.time() - t0), flush=True)

def _hq_scrub(v, cold=None):
    """Dec 4 2026 (Matt): nothing is held, dropped or trimmed. The headline gate (headline_gate.py) runs over every row of a map3 body, including
    last-good disk copies, history rows and ?live=1 rows: a headline that is only a place, a source, a bare alert label ("Yellow Advisory") or a
    thin fragment is rebuilt into a full one from the row's kind, location, source and summary. Count in == count out."""
    if not v or not v.get("rows"):
        return v
    cold_ok = geo_ready() if cold is None else bool(cold)
    try:
        import headline_gate as _HG
        cols = v.get("cols") or COLS
        ix = {c: i for i, c in enumerate(cols)}
        hi = ix.get("h", 7); li = ix.get("loc", 8); ki = ix.get("k", 4); ci = ix.get("src", 9); si = ix.get("s", None)
        la_i = ix.get("lat", 1); lo_i = ix.get("lon", 2); pr_i = ix.get("prec", None); gr_i = ix.get("g", None)
        try:
            import hub_place as _HPX
        except Exception:
            _HPX = None
        rows, changed = [], 0
        for row in v["rows"]:
            try:
                h = row[hi] if len(row) > hi else ""
                if isinstance(h, str) and len(row) > hi:
                    g = lambda i: (row[i] if i is not None and len(row) > i else "") or ""
                    h2 = _HG.full_memo(h, g(ki), g(li), g(ci), g(si))
                    if h2 and h2 != h:
                        row = list(row); row[hi] = h2; changed += 1
                    if _HPX is not None and len(row) > max(li, la_i, lo_i):     # Dec 5 2026: the pin follows the headline (IODA place, outlet-home country)
                        fx = _HPX.fix_row_place(row[hi], g(li), g(ci), memo_only=not cold_ok)
                        if fx:
                            row = list(row); row[li] = fx[0]; row[la_i] = fx[1]; row[lo_i] = fx[2]
                            if pr_i is not None and len(row) > pr_i: row[pr_i] = "country"
                            changed += 1
            except Exception:
                pass
            rows.append(row)
        if not changed:
            return v
        out = dict(v)
        out["rows"] = rows
        return out
    except Exception:
        return v


_SS = {}      # story id -> ((headline, key, rank, source), hide)   memo of the strict-gate verdict per map row


def _strict_scrub(v):
    """Dec 5 2026 (CD-111 v2, Matt: 0 off-topic on the map). The Wire hides off-topic stories at read time (wire_timeline._strict_hide), but the map's
    producers (heat_all rows, last_good disk copy, stored history, map-only pins, the merged index) never went through that hook, so sports, opinion
    and feature items stayed on the map. Every map3 answer now drops the rows the strict gate (wire_strict) rejects: a row that is a Wire story gets
    the exact Wire verdict (same function, same cache); a map-only row is judged on its own headline, key, rank, source and link host. Anything the
    gate cannot judge (no English headline yet) is kept, like the Wire. BN_MAP_STRICT=0 turns it off."""
    if not v or not v.get("rows") or os.environ.get("BN_MAP_STRICT", "1") == "0":
        return v
    try:
        import wire_strict as WSX
        if not WSX.on():
            return v
        cols = v.get("cols") or COLS
        ix = {c: i for i, c in enumerate(cols)}
        ii, hi, ki, ri, ci, ui = ix.get("id", 0), ix.get("h", 7), ix.get("k", 4), ix.get("r", 3), ix.get("src", 9), ix.get("u", 10)
        rows = v["rows"]
        todo = []
        for row in rows:
            try:
                cid = row[ii]; sig = (row[hi], row[ki], row[ri], row[ci])
                e = _SS.get(cid)
                if e is None or e[0] != sig:
                    todo.append(row)
            except Exception:
                pass
        if todo:
            WT = _wt()
            dbrows = {}
            if WT is not None:
                try:
                    c = WT._ro(WT.DB)
                    try:
                        ids = [r[ii] for r in todo]
                        for k in range(0, len(ids), 400):
                            q = ids[k:k + 400]
                            for r in c.execute(f"SELECT {WT._LIVE_COLS} FROM clusters WHERE cluster_id IN ({','.join('?' * len(q))})", q):
                                dbrows[r["id"]] = r
                    finally:
                        c.close()
                except Exception:
                    dbrows = {}
            if len(_SS) > 60000:
                _SS.clear()
            for row in todo:
                try:
                    cid = row[ii]; sig = (row[hi], row[ki], row[ri], row[ci])
                    db = dbrows.get(cid)
                    newk = ""
                    if db is not None and WT is not None:
                        hide = bool(WT._strict_hide(db))
                        if not hide:     # v3: the stored cluster category can be looser than the map's final key; judge the map's own headline and key too (dedicated beat feeds stay exempt)
                            try:
                                dk = db.keys()
                                dcat = ((db["category"] if "category" in dk else "") or "").lower()
                                if dcat not in WT._SXH_DEDICATED and WSX.is_english(row[hi] or ""):
                                    m0 = re.match(r"^https?://([^/]+)", row[ui] or "") if len(row) > ui else None
                                    ok0, _k0, _w0 = WSX.verdict(row[hi] or "", "", row[ki] or "", int(row[ri] or 0), [row[ci]] if row[ci] else [], [m0.group(1).lower()] if m0 else [])
                                    hide = not ok0
                            except Exception:
                                pass
                    else:
                        title = row[hi] or ""
                        hide = False
                        okj = True
                        try:
                            if not WSX.is_english(title):
                                import wire_translate as _TR
                                tr = _TR.cached("en", title)
                                if not tr or not tr[0] or not WSX.is_english(tr[0]):
                                    okj = False
                                else:
                                    title = tr[0]
                        except Exception:
                            pass
                        if okj:
                            m = re.match(r"^https?://([^/]+)", row[ui] or "") if len(row) > ui else None
                            ok, _k, _why = WSX.verdict(title, "", WT._cat_key_base(row[ki], title, False) if WT is not None else row[ki],
                                                       int(row[ri] or 0), [row[ci]] if row[ci] else [], [m.group(1).lower()] if m else [])
                            hide = not ok
                    if not hide and WT is not None and WSX.is_english(row[hi] or ""):
                        try:      # the category the headline supports (the map's own k can still carry the pre-gate tag)
                            nk = WSX.fix_key(row[hi] or "", row[ki] or "")
                            if nk and nk != row[ki]:
                                newk = nk
                        except Exception:
                            pass
                    _SS[cid] = (sig, hide, newk)
                except Exception:
                    pass
        keep = []; changed = False
        for row in rows:
            try:
                e = _SS.get(row[ii])
                if e is not None and e[1]:
                    changed = True
                    continue
                if e is not None and e[2] and e[2] != row[ki]:
                    row = list(row); row[ki] = e[2]; changed = True
            except Exception:
                pass
            keep.append(row)
        if not changed:
            return v
        out = dict(v)
        out["rows"] = keep
        return out
    except Exception:
        return v


def _scrub(v, cold=None):
    """strict gate first (drops off-topic rows), then the headline gate (count in == count out)."""
    return _strict_scrub(_hq_scrub(_strict_scrub(v), cold))      # again after the headline gate: a rebuilt headline is judged too


def payload(qs=None):
    """GET /api/signal/map3
         (none)     located rows now: the local Wire plus, on the preview, the last 7 days backfilled from the live site (heat3_hist)
         ?hist=1    older rows (backfilled, older than 7 days), no summaries, sent once; "done" is true once the backfill has loaded
         ?v=<token> the same body, or {"same": true, "v": token} when nothing changed (the 15 s re-read costs a few bytes)
         ?ids=a,b   rows for just these story ids (the realtime stream announced them)"""
    qs = qs or {}
    wire_index_start()
    if _first(qs, "sync"): return sync_status()
    if _first(qs, "live"): return _scrub(live(qs))
    ids = [i for i in re.split(r"[,\s]+", (qs.get("ids") or [""])[0])[:60] if re.fullmatch(r"[A-Za-z0-9_\-:.]{1,64}", i or "")]
    if ids:
        try:
            import heat_all, map_pins
            rows, _ = map_pins.filter_heat_rows(heat_all.rows_for(ids), heat_all.COLS)
            out = convert({"cols": heat_all.COLS, "rows": rows, "generated": heat_all._iso(heat_all._now())})
            out.pop("counts", None); out.pop("rule", None)
            return _scrub(out)      # the card's own read (ids=) gets the same headline clean-up as the bulk feed
        except Exception as ex:
            return {"cols": COLS, "rows": [], "error": str(ex)[:160]}
    v, older = _cold_serve(qs) or _current(qs)
    v = _scrub(v)
    try:
        import heat3_cache
    except Exception:
        heat3_cache = None
    if _first(qs, "seed"):      # asked by a newly deployed instance: answer only when this one is fully built (never seed from a half-empty Wire)
        n = len(v["rows"]) if not v.get("seeded") and not v.get("warming") else 0
        if heat3_cache is None or n < heat3_cache.SEED_MIN: return {"seed": 0, "rows_n": n}
        return {"seed": 1, "cols": v["cols"], "rows": v["rows"]}
    if _first(qs, "hist"):
        st = H.status() if H else {}
        ix = {c: i for i, c in enumerate(COLS)}
        rows = []
        for r in (_strict_scrub({"cols": COLS, "rows": older or []})["rows"]):
            r = list(r); r[ix["s"]] = ""; r[ix["fs"]] = ""
            rows.append(r)
        done = (not H) or st.get("recent", 0) > 0 or st.get("err") is not None
        if _first(qs, "v") == "h%x-%d" % (hv, len(rows)): return {"same": True, "v": "h%x-%d" % (hv, len(rows)), "done": done}
        return {"generated": v.get("generated"), "cols": COLS, "rows": rows, "v": "h%x-%d" % (hv, len(rows)), "done": done,
                "counts": {"older_mapped": len(rows)}}
    win = _win(qs)
    # 24h / 1h / 6h: the map's own feed (fast first paint, the default). 7d / 30d / All: plus the stored Wire history (hist_kick builds it
    # in the background; cached HX_TTL s), deduplicated and capped (CAPS) so a window switch is one cached read and never waits on SQLite.
    if win not in ("1h", "6h", "24h"): hist_kick(use=True)
    elif win == "24h": hist_kick()
    rows, info = window_rows(v["rows"], v["cols"], win, (_C.get("older") or []) if win in ("30d", "all") else None)
    rows = _merge_index(rows, win)        # CD-109: every located Wire story indexed since the last base build is on the map now, not in 10 min
    rows = _scrub({"cols": v["cols"], "rows": rows})["rows"]     # CD-111 v2: history, merged-index and last_good rows pass the strict gate too
    _note_served(win, rows)       # history rows merged in by window_rows get the same headline gate
    hx = info.get("history")
    # still reading, refreshing, or shallower than the window (a 36 h pool must not be remembered as a finished 7 d / 30 d / All)
    partial = hist_partial(hx, win, rows, COLS)
    tok = (v.get("v") or "") + ":" + win + ":" + str(len(rows)) + ":" + str((hx or {}).get("ver", 0)) + ("p" if partial else "")
    if _first(qs, "v") and _first(qs, "v") == tok:
        return {"same": True, "v": tok, "win": win, "partial": partial, "counts": dict(v.get("counts") or {}, mapped=len(rows), warming=bool(v.get("warming")))}
    out = dict(v); out["rows"] = rows; out["v"] = tok; out["win"] = win; out["partial"] = partial
    cap = CAPS.get(win)
    out["counts"] = dict(v.get("counts") or {}, mapped=len(rows), window=win, warming=bool(v.get("warming")))
    if cap:
        out["counts"]["cap"] = cap
        if len(rows) >= cap:
            out["counts"]["capped"] = True
    if hx: out["history"] = {k: hx[k] for k in ("ready", "building", "rows", "oldest", "err") if k in hx}; out["history"]["disk"] = bool(hx.get("disk"))
    if win not in ("1h", "6h", "24h"):
        # the tap card reads a story's summary from /api/signal/map3/item, so rows older than a day travel without it (a 5,000-pin read stays small)
        day = _iso_ago(1); ti, si = COLS.index("t"), COLS.index("s")
        out["rows"] = [(list(r[:si]) + [""] + list(r[si + 1:])) if (r[ti] or "") < day else r for r in rows]
    return out

def item(qs):
    cid = ((qs or {}).get("id") or [""])[0][:64]
    if not re.fullmatch(r"[A-Za-z0-9_\-:.]{1,64}", cid or ""): return 400, {"error": "bad id"}
    WT = _wt()
    try:
        it = (WT.items_for([cid]) if WT else []) or []
    except Exception as ex:
        return 503, {"error": str(ex)[:160]}
    if not it:
        H = _hist(); r = H.lookup(cid) if H else None
        if r:
            ix = {c: i for i, c in enumerate(COLS)}
            return 200, {"id": cid, "s": r[ix["s"]] or "", "d": "", "k": r[ix["k"]], "src": [r[ix["src"]]] if r[ix["src"]] else [],
                         "l": [{"s": r[ix["src"]], "u": r[ix["u"]]}] if r[ix["u"]] else []}
        return 404, {"error": "not found"}
    x = it[0]
    xu = x.get("xu") or ""
    if not xu:
        try: xu = WT.xu_for_id(cid) or ""       # the same 5-tag Post on X link /wire builds (wire_timeline._xu_build)
        except Exception as ex: print("heat3 xu:", str(ex)[:120], flush=True)
    return 200, {"id": x.get("id"), "s": x.get("s") or "", "d": x.get("d") or "", "k": x.get("k"), "src": x.get("src") or [], "l": (x.get("l") or [])[:6], "xu": xu}

def _types():
    WT = _wt()
    try: return [(k, lab, col) for k, lab, col in WT.CATS]
    except Exception: return [("other", "Other", "#73787F")]

def _regions():
    WT = _wt()
    try: return list(WT.REGIONS)
    except Exception: return [("gl", "Global")]

def _page_counts():
    """(type counts, region counts, total) of the last 24 h from the converted payload this process already holds (or the shared last-good copy,
    converted in the background); (None, None, None) while there is nothing yet - the chips then say "…" and the first read fills them."""
    with _LK: v = _C.get("v")
    if v is None:
        def prime():
            try: payload({})
            except Exception as ex: print("heat3 prime:", str(ex)[:160], flush=True)
        threading.Thread(target=prime, name="heat3_prime", daemon=True).start()
        return None, None, None
    if v.get("warming"): return None, None, None      # the Wire is still filling after a deploy: "…", never a false 0
    try:
        ix = {c: i for i, c in enumerate(v["cols"])}
        cut = _since("24h")
        tc, gc, n = {}, {}, 0
        for r in _rows_since(v["rows"], v["cols"], cut):
            tc[r[ix["k"]]] = tc.get(r[ix["k"]], 0) + 1; gc[r[ix["g"]]] = gc.get(r[ix["g"]], 0) + 1; n += 1
        return tc, None, n      # region counts are re-derived in the browser (regLL for "gl"), so they stay "…" until the first read
    except Exception:
        return None, None, None

def page(qs):
    import html as _h
    E = lambda s: _h.escape(str(s if s is not None else ""), quote=True)
    try:
        import sitenav, sitenav_ui
        top = sitenav.header_html("")
        theme = sitenav_ui.THEME_SCRIPT
        ref_btn = sitenav_ui.refresh_fill_btn("bnm_ref")
    except Exception:
        ref_btn = ""
        top = '<header class="bn-top"><div class="bn-tbar"><a class="bn-logo" href="/"><span class="bnt-wm">blackout.network</span></a></div></header>'
        theme = ""
    import signal_map as SM
    def _crit_v():
        try:
            import wire_timeline as _WTc
            return _WTc._ver("crit.js")
        except Exception:
            return "0"
    v = SM._v
    title = "Heat Map | BLACKOUT.NETWORK"
    desc = "Live 3D globe of Wire stories that name a real place: every new story drops a pin where it happened. Filter by type, region, location, time and severity."
    types = _types(); regs = _regions()
    tc, gc, n24 = _page_counts()      # Dec 1 2026 (t180u): the Type and Region chips are painted with the live 24 h counts in the HTML itself
    num = lambda n: "…" if n is None else f"{n:,}"
    tbtn = "".join(f'<button type="button" class="m3-c{" m3-zero" if tc is not None and not tc.get(k) else ""}" data-k="{E(k)}" aria-pressed="false"><i style="background:{E(col)}"></i>{E(lab)}<em data-n="{E(k)}">{num(None if tc is None else tc.get(k, 0))}</em></button>' for k, lab, col in types)
    rbtn = "".join(f'<button type="button" class="m3-c{" m3-zero" if gc is not None and not gc.get(k) else ""}" data-g="{E(k)}" aria-pressed="false">{E(lab)}<em data-n="{E(k)}">{num(None if gc is None else gc.get(k, 0))}</em></button>' for k, lab in regs)
    santa = santa_on()
    cfg = json.dumps({"types": [{"k": k, "l": lab, "c": col} for k, lab, col in types], "regions": [{"k": k, "l": lab} for k, lab in regs], "n24": n24, "santa": santa}).replace("<", "\\u003c")
    ico = lambda p: f'<svg viewBox="0 0 24 24" aria-hidden="true">{p}</svg>'
    import rank_filter as RF   # Dec 2 2026 (Matt pt328u): one colour-coded 0-10 rank filter, shared with /wire
    rkf_head, rkf_html = RF.head(), RF.html("m3_rkf", "Rank, 0 to 10. Pick any mix")
    santa_btn = (('<button type="button" class="m3-santa" aria-pressed="false" aria-label="NORAD Santa Tracker (Easter egg)" title="NORAD Santa Tracker">'
                 + ico('<path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.5 4.5L12 6.5l2.5-2M9.5 19.5L12 17.5l2.5 2"/>') + '</button>') if santa else "")
    santa_bar = ('<div class="m3-santab" id="m3_santab" hidden role="status"><span class="m3-sbx"><b>NORAD Santa Tracker · Easter Egg</b><em id="m3_santan">Next stop</em></span><button type="button" class="m3-x" id="m3_santax" aria-label="Turn off the Santa tracker">' + ico('<path d="M6 6l12 12M18 6L6 18"/>') + '</button></div>') if santa else ""
    ktypes = "".join(f'<li><i style="background:{E(col)}"></i>{E(lab)}</li>' for k, lab, col in types)
    return f'''<!doctype html><html lang="en" class="m3-root"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">{theme}
<title>{E(title)}</title><meta name="description" content="{E(desc)}">
<link rel="canonical" href="https://blackout.network/map">
<meta property="og:title" content="{E(title)}"><meta property="og:description" content="{E(desc)}"><meta property="og:url" content="https://blackout.network/map"><meta property="og:type" content="website">
<meta property="og:image" content="https://blackout.network/static/og/map-01.jpg?v=20261202"><meta property="og:image:secure_url" content="https://blackout.network/static/og/map-01.jpg?v=20261202"><meta property="og:image:type" content="image/jpeg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="https://blackout.network/static/og/map-01.jpg?v=20261202">
<meta name="theme-color" content="#05060a">
<link rel="preconnect" href="https://tiles.openfreemap.org" crossorigin>
<link rel="preload" as="fetch" href="/api/signal/map3?win=24h" crossorigin="anonymous">
<link rel="stylesheet" href="/sitenav.css"><link rel="stylesheet" href="/bn-refresh.css"><link rel="stylesheet" href="/theme.css">
<link rel="stylesheet" href="/api/signal/maplibre-gl.css?v={v("maplibre-gl.css")}" data-bnrt="1" onerror="window.bnCssRetry&&bnCssRetry(this)"><link rel="stylesheet" href="/api/signal/map3.css?v={v("map3.css")}&b=t599" data-bnrt="1" onerror="window.bnCssRetry&&bnCssRetry(this)"><link rel="stylesheet" href="/api/signal/map3_tools.css?v={v("map3_tools.css")}&b=t599" data-bnrt="1" onerror="window.bnCssRetry&&bnCssRetry(this)"><script>window.bnTools=window.bnTools||{{q:[],add:function(o){{this.q.push(o);return null}}}};</script><style id="m3_veil_crit">html.m3-root,html.m3-root body{{height:100%;margin:0;overflow:hidden;background:#050507}}.m3-vh{{position:absolute!important;width:1px!important;height:1px!important;overflow:hidden!important;clip:rect(0 0 0 0)!important;font-size:1px!important;margin:0!important}}.m3-veil{{position:fixed!important;inset:0!important;width:100%!important;height:100vh!important;height:100dvh!important;overflow:hidden!important;z-index:4000!important;display:block!important;pointer-events:none;margin:0!important;background:#050507!important;transform:none!important}}.m3-veil.off{{opacity:0!important;visibility:hidden!important}}.m3-veil .m3-tc,canvas.m3-tc{{position:absolute!important;inset:0!important;width:100%!important;height:100%!important;z-index:1!important;display:block!important}}.m3-veil .m3-ld{{position:absolute!important;inset:0!important;z-index:2!important;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;text-align:center!important;padding:24px 24px calc(env(safe-area-inset-bottom,0px) + 72px)!important;width:auto!important;max-width:none!important;box-sizing:border-box!important;margin:0!important;gap:10px!important;background:radial-gradient(closest-side at 50% 46%,rgba(5,5,7,.7) 0,rgba(5,5,7,.48) 36%,rgba(5,5,7,.12) 62%,rgba(5,5,7,0) 100%)!important}}</style><script>(function(){{var w=window,tries=0;w.bnCssRetry=function(l){{try{{if(!l||l.getAttribute("data-r")==="2"||!/map3\.css|maplibre-gl\.css/.test(l.getAttribute("href")||""))return;var n=+(l.getAttribute("data-r")||0)+1,u=(l.getAttribute("href")||"").replace(/[&?]r=\d+/,"");var k=document.createElement("link");k.rel="stylesheet";k.setAttribute("data-bnrt","1");k.setAttribute("data-r",String(n));k.href=u+(u.indexOf("?")<0?"?":"&")+"r="+n+Date.now()%1000;k.onerror=function(){{setTimeout(function(){{w.bnCssRetry(k)}},800*n)}};(l.parentNode||document.head).appendChild(k)}}catch(e){{}}}};function ok(){{var s=document.styleSheets,have={{}};for(var i=0;i<s.length;i++){{var h=s[i].href||"";if(h.indexOf("map3.css")>-1||h.indexOf("maplibre-gl.css")>-1){{try{{if(s[i].cssRules&&s[i].cssRules.length>5)have[h.indexOf("map3")>-1?"m":"l"]=1}}catch(e){{have[h.indexOf("map3")>-1?"m":"l"]=1}}}}}}return have.m&&have.l}}function chk(){{if(ok()||tries>=4)return;tries++;var ls=document.querySelectorAll("link[data-bnrt]");for(var j=0;j<ls.length;j++){{var h=ls[j].href,need=true;for(var i=0;i<document.styleSheets.length;i++){{var sh=document.styleSheets[i];if(sh.ownerNode===ls[j]){{try{{need=!(sh.cssRules&&sh.cssRules.length>5)}}catch(e){{need=false}}}}}}if(need&&ls[j].getAttribute("data-r")!=="2")w.bnCssRetry(ls[j])}}setTimeout(chk,1500*tries)}}document.addEventListener("DOMContentLoaded",function(){{setTimeout(chk,700)}});w.addEventListener("load",function(){{setTimeout(chk,1200)}});setTimeout(chk,3000)}})()</script>{rkf_head}
<script src="/sitenav.js" defer></script><script src="/bn-refresh.js" defer></script>
<script>(function(){{try{{if(localStorage.getItem("bn_map_hide_all")==="1")document.documentElement.classList.add("m3-ui-off")}}catch(e){{}}}})()</script>
</head><body class="m3 bn-has-ref">
<a class="skip" href="#m3_map">Skip to the map</a>
<div class="m3-head" id="m3_head">{top}</div>
<script>(function(){{var m=document.getElementById("bn-menu");if(m&&m.parentNode!==document.body)document.body.appendChild(m)}})()</script>
<div class="m3-veil" id="m3_veil" role="status" aria-live="polite" style="position:fixed;inset:0;width:100%;height:100dvh;overflow:hidden;z-index:4000;background:#050507"><canvas class="m3-tc" id="m3_tc" aria-hidden="true" style="position:absolute;inset:0;width:100%;height:100%;z-index:1;display:block"></canvas><div class="m3-ld" style="position:absolute;inset:0;z-index:2;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px 24px calc(env(safe-area-inset-bottom, 0px) + 72px);box-sizing:border-box"><div class="m3-pc" aria-hidden="true"><b id="m3_vp">0</b><em>%</em></div><p id="m3_vl">Loading map</p><div class="m3-lb" id="m3_vbar" role="progressbar" aria-label="Loading the live map" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><i id="m3_vb"></i></div></div></div>
<main id="m3_main">
<h1 class="m3-vh">Heat Map</h1>
<div id="m3_map" class="m3-map" role="region" aria-label="3D globe of located Wire stories. Drag to spin, pinch or scroll to zoom, tap a pin for the story."></div>

<div class="m3-hbw" id="m3_hbw"><div class="m3-hb" id="m3_hb" role="status" aria-live="polite" aria-label="Wire scanner" data-stage="" style="--p:10%"><i class="m3-hb-fill" aria-hidden="true"></i><span class="m3-hb-a" id="m3_hb_a"><span class="m3-hb-t"><i class="m3-hb-live" aria-hidden="true"></i>Connecting to the Wire</span><b class="m3-hb-pc">10%</b></span><span class="m3-hb-b" id="m3_hb_b" aria-hidden="true"><span class="m3-hb-t"><i class="m3-hb-live" aria-hidden="true"></i>Connecting to the Wire</span><b class="m3-hb-pc">10%</b></span></div></div>
<button type="button" class="m3-pill m3-showall" id="m3_showall" aria-pressed="false" aria-hidden="true" tabindex="-1" aria-label="Show map menus and panels">{ico('<path d="M2.8 12s3.5-6.5 9.2-6.5S21.2 12 21.2 12 17.7 18.5 12 18.5 2.8 12 2.8 12z"/><circle cx="12" cy="12" r="2.8"/>')}<span>Show all</span></button>
<div class="m3-rcol" id="m3_col" role="group" aria-label="Map controls">
 <div class="m3-ctl m3-cap" id="m3_ctl" role="group" aria-label="View">
  <button type="button" class="m3-b m3-mapb" id="m3_mapb" aria-expanded="false" aria-controls="m3_mapsheet" aria-label="Map style and layers" title="Map">{ico('<path d="M9 4.5L3.5 6.6v12.9L9 17.4l6 2.1 5.5-2.1V4.5L15 6.6z"/><path d="M9 4.5v12.9M15 6.6v12.9"/>')}<span class="m3-bl" aria-hidden="true">Map</span></button>
  <button type="button" class="m3-b m3-here" id="m3_reset" aria-label="Show my location" title="My location">{ico('<path d="M20 4L4 11.2l6.9 1.9L12.8 20z"/>')}<span class="m3-bl" aria-hidden="true">My Location</span></button>
  <button type="button" class="m3-b m3-north" id="m3_north" aria-pressed="false" aria-label="North: Off. The map turns freely. Tap for Auto north" title="North: Off"><svg class="m3-needle" viewBox="0 0 24 24" aria-hidden="true"><path class="m3-nn" d="M12 3.2l3.3 8.8H8.7z"/><path class="m3-ns" d="M12 20.8l-3.3-8.8h6.6z"/></svg><em class="m3-nlab" aria-hidden="true">N</em><span class="m3-bl" aria-hidden="true">North</span></button>
 </div>
 <div class="m3-cap" id="m3_cap2" role="group" aria-label="Filters, time, place and follow">
  <button type="button" class="m3-b m3-cb m3-fbtn" id="m3_fbtn" aria-expanded="false" aria-controls="m3_panel" aria-label="Filters" title="Filters">{ico('<path d="M4 7h16M7 12h10M10 17h4"/>')}<b id="m3_fn" hidden>0</b><em class="m3-pn" id="m3_pn" hidden></em><span class="m3-bl" aria-hidden="true">Filters</span></button>
  <button type="button" class="m3-b m3-cb m3-tbtn" id="m3_tbtn" aria-expanded="false" aria-controls="m3_tpop" aria-label="Time window: 24 hours" title="Time"><span class="m3-tlab" id="m3_tlab">24H</span><span class="m3-bl" aria-hidden="true">Time</span></button>
  <button type="button" class="m3-b m3-cb m3-placeb" id="m3_placeb" aria-expanded="false" aria-controls="m3_placesheet" aria-label="Place" title="Place">{ico('<path d="M12 21s6.5-5.8 6.5-11a6.5 6.5 0 10-13 0c0 5.2 6.5 11 6.5 11z"/><circle cx="12" cy="10" r="2.2"/>')}<b id="m3_pln" hidden>0</b><span class="m3-bl" aria-hidden="true">Place</span></button>
  <button type="button" class="m3-b m3-cb m3-flw" id="m3_followb" role="switch" aria-checked="true" aria-label="Live Follow is on. Tap to turn it off" title="Live Follow">{ico('<path d="M12 4.2L19 19.2 12 15.6 5 19.2z"/>')}<i class="m3-flw-dot" aria-hidden="true"></i><span class="m3-bl" aria-hidden="true">Live Follow</span></button>
 </div>
 <div class="m3-cap" id="m3_cap3" role="group" aria-label="Zoom">
  <button type="button" class="m3-b" id="m3_zin" aria-label="Zoom in">{ico('<path d="M12 6v12M6 12h12"/>')}<span class="m3-bl" aria-hidden="true">Zoom In</span></button>
  <button type="button" class="m3-b" id="m3_zout" aria-label="Zoom out">{ico('<path d="M6 12h12"/>')}<span class="m3-bl" aria-hidden="true">Zoom Out</span></button>
 </div>
 <button type="button" class="m3-b m3-toolsb" id="m3_toolsb" aria-expanded="false" aria-controls="m3_tools" aria-haspopup="true" aria-label="More" title="More">{ico('<circle cx="6" cy="12" r="1.5" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none"/><circle cx="18" cy="12" r="1.5" fill="currentColor" stroke="none"/>')}<span class="m3-bl" aria-hidden="true">More</span></button>
</div>
<div class="m3-pop m3-sheet" id="m3_tools" role="group" aria-label="More" inert>
 <p class="m3-sh">More</p>
 <div class="m3-tgrid" id="m3_tgrid">
  <div class="m3-cell" data-tool="signals"><button type="button" class="m3-stat-b" id="m3_stat" aria-expanded="false" aria-controls="m3_spop" aria-label="Mapped signals"><i class="m3-live" id="m3_dot"></i><b id="m3_dbadge">…</b></button><span class="m3-sl">Signals</span></div>
  <div class="m3-cell" data-tool="refresh">{ref_btn}<span class="m3-sl">Refresh</span></div>
  <div class="m3-cell" data-tool="sound"><button type="button" class="m3-b m3-cb m3-snd" id="m3_soundb" aria-pressed="true" aria-label="Sound is on. Tap to mute" title="Sound"><svg class="m3-snd-on" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9v6h3.2L12 19V5L7.2 9H4z"/><path d="M16 9.4a3.6 3.6 0 010 5.2"/><path d="M18.3 7a7 7 0 010 10"/></svg><svg class="m3-snd-off" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9v6h3.2L12 19V5L7.2 9H4z"/><path d="M16.5 9.5l5 5M21.5 9.5l-5 5"/></svg></button><span class="m3-sl">Sound</span></div>
  <div class="m3-cell" data-tool="spin"><button type="button" class="m3-b" id="m3_spin" aria-label="Pause the globe spin" aria-pressed="true" title="Auto-spin">{ico('<path d="M3 8.5C7 16 14 16.5 21 11.5"/><path d="M15.8 11.1L21 11.5L19.7 16.5"/>')}</button><span class="m3-sl">Spin</span></div>
  <div class="m3-cell" data-tool="hideall"><button type="button" class="m3-b m3-cb m3-hideall" id="m3_hideall" aria-pressed="false" aria-controls="m3_col m3_ctl m3_key" aria-label="Hide map menus and panels" title="Hide controls">{ico('<path d="M3 3l18 18"/><path d="M9.9 9.9a3 3 0 004.2 4.2"/><path d="M6.5 6.6C4.5 8 3.2 10 3 12c0 0 3.5 6.5 9 6.5 1.6 0 3-.4 4.3-1.2"/><path d="M17.4 15.4C19.2 14 20.6 12.6 21 12c0 0-3.5-6.5-9-6.5-1.1 0-2.2.2-3.2.7"/>')}</button><span class="m3-sl">Hide</span></div>
  <div class="m3-cell" data-tool="help"><button type="button" class="m3-b m3-cb m3-keybtn" id="m3_keybtn" aria-expanded="false" aria-controls="m3_key" aria-label="Help" title="Help"><span class="m3-q" aria-hidden="true">?</span></button><span class="m3-sl">Help</span></div>
  {("<div class=\"m3-cell m3-santacell\" data-tool=\"santa\">" + santa_btn + "<span class=\"m3-sl\">Santa</span></div>") if santa else ""}
 </div>
</div>
<div class="m3-pop m3-spop" id="m3_spop" hidden role="status" aria-live="polite"><span id="m3_count" aria-live="polite">Loading signals…</span></div>
<div class="m3-pop m3-panel m3-tsec m3-tpop" id="m3_tpop" hidden role="group" aria-label="Time window">
 <p class="m3-l m3-dl">Time</p>
 <div class="m3-seg m3-time" id="m3_time" role="group" aria-label="Time">{RF.time_btns("data-v", default="24h")}</div>
</div>
<section class="m3-pop m3-msheet" id="m3_mapsheet" hidden role="dialog" aria-label="Map">
 <div class="m3-sh2"><b>Map</b><button type="button" class="m3-x" id="m3_mapx" aria-label="Close">{ico('<path d="M6 6l12 12M18 6L6 18"/>')}</button></div>
 <div class="m3-sty" id="m3_style" role="radiogroup" aria-label="Map style">
  <button type="button" class="m3-styb" data-style="satellite" role="radio" aria-checked="true"><i class="m3-pv m3-pv-sat" aria-hidden="true"></i><span>Satellite</span></button>
  <button type="button" class="m3-styb" data-style="dark" role="radio" aria-checked="false"><i class="m3-pv m3-pv-dark" aria-hidden="true"></i><span>Dark</span></button>
  <button type="button" class="m3-styb" data-style="light" role="radio" aria-checked="false"><i class="m3-pv m3-pv-light" aria-hidden="true"></i><span>Standard</span></button>
 </div>
 <p class="m3-l">View</p>
 <div class="m3-seg" id="m3_view" role="group" aria-label="Globe or flat map"><button type="button" data-view="globe" aria-pressed="true">Globe</button><button type="button" data-view="flat" aria-pressed="false">Flat</button></div>
 <button type="button" class="m3-b m3-proj" id="m3_proj" hidden aria-label="Switch to flat map"><span id="m3_projl">2D</span></button>
 <p class="m3-l">Layers</p>
 <div class="m3-lyr2" id="m3_lyr" role="group" aria-label="Layers"><button type="button" data-v="pins" aria-pressed="true">Pins</button><button type="button" data-v="heat" aria-pressed="true">Heat glow</button><button type="button" data-v="sun" aria-pressed="false">Day/Night</button><button type="button" data-v="lights" aria-pressed="false">City lights</button></div>
 <p class="m3-l">Go to</p>
 <nav class="m3-jump" id="m3_jump" aria-label="Jump to a region">
 <button type="button" data-j="world">Whole globe</button><button type="button" data-j="na">N. America</button><button type="button" data-j="la">Latin America</button><button type="button" data-j="eu">Europe</button><button type="button" data-j="me">Middle East</button><button type="button" data-j="af">Africa</button><button type="button" data-j="as">Asia</button><button type="button" data-j="oc">Oceania</button>
 </nav>
 <div class="m3-seg" id="m3_theme" hidden aria-hidden="true"><button type="button" data-t="dark" aria-pressed="true">Dark</button><button type="button" data-t="light" aria-pressed="false">Light</button></div>
</section>
<section class="m3-pop m3-msheet" id="m3_placesheet" hidden role="dialog" aria-label="Place">
 <div class="m3-sh2"><b>Place</b><button type="button" class="m3-x" id="m3_placex" aria-label="Close place">{ico('<path d="M6 6l12 12M18 6L6 18"/>')}</button></div>
 <p class="m3-l">Region <button type="button" class="m3-mini" data-clear="g" id="m3_allregs">All</button></p>
 <div class="m3-chips m3-allon" id="m3_regs">{rbtn}</div>
 <p class="m3-l">Search</p>
 <div class="m3-search">{ico('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>')}<input id="m3_q" type="search" placeholder="Search headlines and places" autocomplete="off" enterkeyhint="search" aria-label="Search headlines and places"></div>
 <form class="m3-loc" id="m3_locf"><input id="m3_loc" type="text" placeholder="Near a ZIP or city" autocomplete="off" enterkeyhint="go" aria-label="ZIP code or place"><button type="submit" class="m3-set">Set</button></form>
 <div class="m3-seg" id="m3_rad" role="group" aria-label="Radius">{RF.radius_btns("data-v")}</div>
 <p class="m3-msg" id="m3_locmsg" hidden></p>
 <div class="m3-pf"><button type="button" class="m3-clear" id="m3_placeclear">Clear place</button></div>
</section>
<section class="m3-pop m3-key m3-help" id="m3_key" hidden role="dialog" aria-label="Help">
 <div class="m3-kh"><b>Help</b><button type="button" class="m3-x" id="m3_keyx" aria-label="Close help">{ico('<path d="M6 6l12 12M18 6L6 18"/>')}</button></div>
 <p class="m3-hl">Controls</p>
 <ul class="m3-hrows">
  <li><i class="m3-hi">{ico('<path d="M9 4.5L3.5 6.6v12.9L9 17.4l6 2.1 5.5-2.1V4.5L15 6.6z"/><path d="M9 4.5v12.9M15 6.6v12.9"/>')}</i><span><b>Map</b>Style, globe or flat, and layers</span></li>
  <li><i class="m3-hi">{ico('<path d="M12 3.2l3.3 8.8H8.7z"/><path d="M12 20.8l-3.3-8.8h6.6z"/>')}</i><span><b>North</b>Auto turns the map back to north when you let go. Off spins freely</span></li>
  <li><i class="m3-hi">{ico('<path d="M4 7h16M7 12h10M10 17h4"/>')}</i><span><b>Filters</b>Time, severity and type</span></li>
  <li><i class="m3-hi">{ico('<path d="M12 21s6.5-5.8 6.5-11a6.5 6.5 0 10-13 0c0 5.2 6.5 11 6.5 11z"/><circle cx="12" cy="10" r="2.2"/>')}</i><span><b>Place</b>Region, search, and a distance from a ZIP or city</span></li>
  <li><i class="m3-hi">{ico('<path d="M12 4.2L19 19.2 12 15.6 5 19.2z"/>')}</i><span><b>Live Follow</b>Glides to each new story as it lands</span></li>
  <li><i class="m3-hi">{ico('<circle cx="6" cy="12" r="1.5" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none"/><circle cx="18" cy="12" r="1.5" fill="currentColor" stroke="none"/>')}</i><span><b>More</b>Sound, refresh, spin and hide controls</span></li>
 </ul>
 <p class="m3-hl">Pins</p>
 <ul class="m3-hrows">
  <li><i class="m3-hi m3-hsev" aria-hidden="true"><s class="s0"></s><s class="s1"></s><s class="s2"></s><s class="s3"></s></i><span><b>Severity</b>Blue 0–3, amber 4–6, orange 7–8, crimson 9–10</span></li>
  <li><i class="m3-hi" aria-hidden="true"><s class="m3-hdot"></s></i><span><b>Dot</b>An exact place. A ring is a country or state</span></li>
  <li><i class="m3-hi" aria-hidden="true"><s class="m3-hbub">12</s></i><span><b>Bubble</b>Stories close together. Tap to zoom in</span></li>
  <li><i class="m3-hi" aria-hidden="true"><s class="m3-hglow"></s></i><span><b>Glow</b>Where stories are piling up</span></li>
 </ul>
 <p class="m3-hn">Only stories that name a real place are mapped. The rest are on <a href="/wire">The Wire</a>.</p>
</section>
<section class="m3-panel" id="m3_panel" hidden aria-label="Map filters">
 <div class="m3-ph2"><b>Filters</b><button type="button" class="m3-x" id="m3_fx" aria-label="Close filters">{ico('<path d="M6 6l12 12M18 6L6 18"/>')}</button></div>
 <div class="m3-scroll">
 <button type="button" class="m3-sw" id="m3_follow" role="switch" aria-checked="false" hidden><span class="m3-swt"><b>Follow new pins</b><em id="m3_follow_s">Off</em></span><i class="m3-knob" aria-hidden="true"></i></button>
 <p class="m3-l">Time</p>
 <div class="m3-seg m3-time m3-ftime" id="m3_ftime" role="group" aria-label="Time">{RF.time_btns("data-ft", default="24h")}</div>
 <p class="m3-l">Severity</p>
 {rkf_html}
 <p class="m3-l">Type <button type="button" class="m3-mini" data-clear="k" id="m3_alltypes">All</button></p><div class="m3-chips m3-allon" id="m3_types">{tbtn}</div>
 </div>
 <p class="m3-fhint" id="m3_fhint" hidden></p>
 <div class="m3-pf"><button type="button" class="m3-clear" id="m3_clear">Clear all</button><button type="button" class="m3-done" id="m3_done">Show <b id="m3_dn">0</b> signals</button></div>
</section>
{santa_bar}
<div class="m3-toast" id="m3_toast" role="status" aria-live="polite" hidden></div>
<div class="m3-empty" id="m3_empty" role="status" aria-live="polite" hidden><b id="m3_empty_msg"></b><span id="m3_empty_hint"></span><button type="button" id="m3_empty_reset">Show all types and severities</button></div>
<div class="m3-tip" id="m3_tip" hidden></div>
<aside class="m3-card" id="m3_card" hidden aria-live="polite"></aside>
<noscript><p class="m3-nojs">The map needs JavaScript. <a href="/wire">The Wire</a> lists the same stories.</p></noscript>
</main>
<script>window.BNM3={cfg};</script>
<script src="/api/signal/maplibre-gl.js?v={v("maplibre-gl.js")}" defer></script><script src="/api/rt/client.js?v={SM._rt_v()}" defer></script><script src="/api/wire_tl/crit.js?v={_crit_v()}" defer></script><script src="/api/signal/map3.js?v={v("map3.js")}&b=t599" defer></script><script src="/api/signal/map3_tools.js?v={v("map3_tools.js")}&b=t599" defer></script><script src="/api/signal/globe3.js?v={v("globe3.js")}&b=t603" defer></script>
</body></html>'''
