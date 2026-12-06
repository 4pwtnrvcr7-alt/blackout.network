"""Heat Map: Wire place label -> coordinates (Dec 1 2026, Matt t215u/t216u: "All of the stories between the wire and the heat map
should sync in real time with one another - unless there's no location data").

The cloud Wire hub writes a readable place label for every story ("Phoenix, AZ, USA", "Ekiti State, Nigeria", "Japan") but only
stores coordinates for some of them, so most located Wire stories never reached the map. This turns the label back into a point
with the offline gazetteer the hub already loads (geo.py / hub_place.py: GeoNames cities, admin1, countries, Census places, NWS
counties). No network, no paid API. Every answer is memoised per label, so a repeat label is one dict lookup.

resolve(label) -> (lat, lon, precision) or None. precision is "city" / "county" (exact pins) or "state" / "country" (hollow rings).
A label that is not a real place (Not listed, Global, a broad region) returns None and the story stays on The Wire only.
"""
import re, threading

_LK = threading.Lock()
_MEMO = {}
_MAX = 20000
_SKIP = re.compile(r"^(not listed|global|worldwide|international|world|multiple|various|unknown|n/?a|online|internet|space|at sea)$", re.I)
_US = {"usa", "us", "u s", "u s a", "united states", "united states of america", "america"}
_CN = {}

def _cc_of(name):
    import geo, hub_place as HP
    if not _CN:
        G = geo.gaz()
        for cc, c in G.countries.items():
            for n in [c.get("name")] + list(c.get("ne_names") or []):
                if n: _CN.setdefault(geo.key_of(n), cc)
        for cc, n in HP._CNAME.items(): _CN[geo.key_of(n)] = cc
        for n in ("uk", "great britain", "britain", "england", "scotland", "wales", "northern ireland"): _CN[n] = "GB"
        for n in _US: _CN[n] = "US"
        _CN.update({"uae": "AE", "drc": "CD", "dr congo": "CD", "ivory coast": "CI", "czech republic": "CZ", "the netherlands": "NL", "holland": "NL", "burma": "MM", "gaza": "PS", "west bank": "PS", "palestinian territories": "PS"})
    return _CN.get(geo.key_of(name or ""))

def _city(name, cc, a1=None):
    import hub_place as HP
    L = HP.cities(name, cc, a1)
    if not L: return None
    u = HP._unique(L)
    if u is None and a1: u = L[0]          # named with its state: the biggest town of that name in that state
    if u is None:
        a, b = int(L[0].get("pop") or 0), int((L[1] if len(L) > 1 else {}).get("pop") or 0)
        if a >= 100000 and a >= 2 * b: u = L[0]
    return (round(float(u["lat"]), 4), round(float(u["lon"]), 4), "city") if u else None

def _county(name, a1):
    import hub_place as HP
    nm = re.sub(r"\s+(county|parish|borough)$", "", name.strip(), flags=re.I)
    L = HP.counties(nm, a1)
    if len(L) == 1 and L[0].get("lat") is not None:
        return (round(float(L[0]["lat"]), 4), round(float(L[0]["lon"]), 4), "county")
    return None

def _admin(name, cc):
    import geo
    r = geo.admin_centroid(name=re.sub(r"\s+(state|province|region|oblast|governorate|prefecture)$", "", name.strip(), flags=re.I), cc=cc) or geo.admin_centroid(name=name, cc=cc)
    if r and r.get("precision") == "state": return (round(float(r["lat"]), 4), round(float(r["lon"]), 4), "state")
    return None

def _resolve(label):
    import geo, hub_place as HP
    parts = [p.strip() for p in label.split(",") if p.strip()]
    if not parts or any(_SKIP.match(p) for p in parts[:1]) or len(parts) > 4: return None
    if ";" in label or re.search(r"\d", parts[0]): return None
    cc = _cc_of(parts[-1])
    if cc is None: return None
    if len(parts) == 1:
        r = geo.admin_centroid(cc=cc)
        return (round(float(r["lat"]), 4), round(float(r["lon"]), 4), "country") if r else None
    head = parts[:-1]
    if cc == "US":
        st = HP._us_states()
        a1 = st.get(geo.key_of(head[-1])) or st.get(head[-1].lower())
        if len(head) == 1:
            if a1: return _admin_us(a1)
            return _city(head[0], "US")
        if not a1: return None
        for h in reversed(head[:-1]):          # "Rainier Ave S, Seattle, WA, USA": the town is the part next to the state
            if re.search(r"\b(county|parish|borough)$", h, re.I):
                r = _county(h, a1)
            else:
                r = _city(h, "US", a1)
            if r: return r
        return None
    if len(head) == 1:
        return _city(head[0], cc) or _admin(head[0], cc)
    r = None
    a = geo.admin_centroid(name=head[-1], cc=cc)
    a1 = a.get("a1") if a and a.get("precision") == "state" else None
    r = _city(head[0], cc, a1) if a1 else None
    return r or _city(head[0], cc) or (_admin(head[-1], cc) if a1 else None)

def _admin_us(a1):
    import geo
    r = geo.admin_centroid(a1=a1)
    return (round(float(r["lat"]), 4), round(float(r["lon"]), 4), "state") if r else None

def resolve(label):
    k = (label or "").strip()
    if not k: return None
    v = _MEMO.get(k, 0)
    if v != 0: return v
    try: v = _resolve(k)
    except Exception as ex:
        print("heat3_geo:", str(ex)[:120], flush=True); v = None
    with _LK:
        if len(_MEMO) >= _MAX: _MEMO.clear()
        _MEMO[k] = v
    return v


# Named straits, seas and canals the Wire uses as a place ("Strait of Hormuz"). Fixed points, offline, exact name match only.
_WATERS = {"strait of hormuz": (26.5667, 56.25), "bab el-mandeb": (12.5833, 43.3333), "bab al-mandab": (12.5833, 43.3333), "suez canal": (30.5852, 32.2654),
           "taiwan strait": (24.5, 119.5), "strait of malacca": (2.5, 101.5), "black sea": (43.4, 34.2), "red sea": (20.0, 38.5), "gulf of aden": (12.0, 48.0),
           "gaza strip": (31.4167, 34.3333), "persian gulf": (26.5, 52.0), "gulf of oman": (24.5, 58.5), "english channel": (50.2, -0.5), "panama canal": (9.08, -79.68),
           "south china sea": (12.0, 114.0), "sea of japan": (40.0, 135.0), "baltic sea": (58.0, 20.0), "strait of gibraltar": (35.97, -5.5), "bosphorus": (41.12, 29.07)}

def named_water(label):
    """-> (lat, lon, "point") for an exact named strait / sea / canal label, else None."""
    k = re.sub(r"\s+", " ", (label or "").strip().lower())
    v = _WATERS.get(k)
    return (v[0], v[1], "point") if v else None


def usable_point(lat, lon):
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    return abs(la) <= 90 and abs(lo) <= 180 and not (abs(la) < 0.01 and abs(lo) < 0.01)


def headline_as_place(loc, title=""):
    """True when the place field is empty, generic, or just a pasted headline (GDACS cyclone alerts)."""
    loc = (loc or "").strip()
    title = (title or "").strip()
    if not loc:
        return True
    import heat3
    if heat3.GENERIC.match(loc) or loc.lower() == "not listed":
        return True
    if title and (loc == title or (len(loc) >= 80 and loc[:50] in title)):
        return True
    if re.match(r"^(?:Green|Orange|Red)\s+(?:notification|alert|warning)\s+for\b", loc, re.I):
        return True
    return False


def ocean_basin(lat, lon):
    """A short ocean or basin name for an open-water point, else None. Coarse boxes, offline."""
    if not usable_point(lat, lon):
        return None
    la, lo = float(lat), float(lon)
    if la >= 66.0:
        return "Arctic Ocean"
    if la <= -60.0:
        return "Southern Ocean"
    # Indian Ocean (Africa to Western Australia), including the equatorial BERTRAND-27 point at 85.6 E
    if 20.0 <= lo <= 146.5 and la < 30.0:
        if lo >= 130.0 and la <= -8.0:
            return "South Pacific Ocean"
        return "Indian Ocean" if la >= 0 else "South Indian Ocean"
    if -80.0 <= lo <= 20.0:
        return "North Atlantic Ocean" if la >= 0 else "South Atlantic Ocean"
    return "North Pacific Ocean" if la >= 0 else "South Pacific Ocean"


def point_label(lat, lon, loc="", title=""):
    """A short label for a source point: keep a real loc, else the land country, else the ocean or basin, else a short headline."""
    loc = (loc or "").strip()
    title = (title or "").strip()
    if loc and not headline_as_place(loc, title):
        return loc
    if not usable_point(lat, lon):
        return ""
    try:
        import geo
        cc, _a1 = geo.gaz().pip(float(lat), float(lon))
        if cc:
            rec = geo.admin_centroid(cc=cc)
            if rec and rec.get("name"):
                return rec["name"]
    except Exception:
        pass
    water = ocean_basin(lat, lon)
    if water:
        return water
    if title and len(title) <= 60:
        import heat3
        if not heat3.GENERIC.match(title):
            return title
    return ""
