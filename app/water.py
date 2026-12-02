"""/water: Water treatment status tracker (Matt, Nov 27 2026). Preview build.

Read-only, keyless, free public data only. Every item carries a link to its source record. Nothing is invented: a source that
fails is shown as unavailable (its last good copy is kept), never filled in.

Layers (each its own kind):
  advisory   active boil-water / do-not-drink notices published as official open data by a state or province:
             Alaska DEC (ArcGIS), Oregon Health Authority Drinking Water Services (ArcGIS), Florida Department of Health boil-water table,
             Manitoba Office of Drinking Water (two ArcGIS layers), Newfoundland and Labrador (ArcGIS).
             Points come from the agency's own coordinates.
  violation  U.S. community water systems serving more than 3,300 people that EPA's SDWIS (via ECHO) lists with a CURRENT
             health-based violation. EPA publishes no coordinates for these, so the dot sits at the centre of the county served
             (U.S. Census Gazetteer, public domain) and is labelled that way. A violation is a compliance finding, not a boil notice.
  wastewater U.S. major sewage treatment plants in significant noncompliance (EPA ICIS-NPDES via ECHO), with EPA's own plant coordinates.
  news       news reports of water-plant failures and boil notices (Google News RSS); listed, never pinned (no reliable place).
Cache: in memory per source, stale-while-revalidate. Refresh (?fresh=1) re-pulls every source older than 60 s, in parallel.
Never touches scanner.py, scoring, push.py, jets.py, aviation_watch.py, config.json, blackout.db, the newsletter or the QA gate.
Routes: /water (page), /water/<id> (item permalink + OG share card), /api/water/data, /api/water/app.js, /api/water/app.css."""
import os, re, json, time, html as _html, hashlib, threading, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
import email.utils
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "water_static")
FILES = {"app.js": "application/javascript", "app.css": "text/css"}
UA = "BlackoutNetwork-water/1.0 (+https://blackout.network/water; cached, polite)"
SITE = "https://blackout.network"
ITEM_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{3,40}$")
# Popular topic tags only. Never #News / #BlackoutNetwork, never source acronyms (SDWIS, NPDES, ICIS, ECHO, DEC).
LEVEL_TAGS = {
    "dnd": ["#DoNotDrink", "#DrinkingWater"],
    "boil": ["#BoilWater", "#DrinkingWater"],
    "viol": ["#DrinkingWater", "#WaterQuality"],
    "serious": ["#DrinkingWater", "#WaterQuality"],
    "snc": ["#Wastewater", "#Sewage"],
    "news": ["#DrinkingWater"],
    "dw": ["#DrinkingWater", "#WaterQuality"],
    "ww": ["#Wastewater", "#WaterQuality"],
}
PAGE_TAGS = ["#BoilWater", "#DoNotDrink", "#DrinkingWater", "#Wastewater", "#WaterQuality"]
PAGE_HEADLINE = "Water treatment status"
E = lambda s: _html.escape(str(s if s is not None else ""), quote=True)
ECHO = "https://echodata.epa.gov/echo"
NEWS_MAX_AGE_D = 5
MIN_POP = 3301            # EPA size bands: 3,301 and up (medium and large systems)
MIN_REFRESH_S = 60        # one real upstream pull per source per minute, however many taps

AK = "https://dec.alaska.gov/arcgis/rest/services/EH/BWN_DND/FeatureServer/0"
MB1 = "https://services.arcgis.com/mMUesHYPkXjaFGfS/arcgis/rest/services/Current_BWAPWS/FeatureServer/0"
MB2 = "https://services.arcgis.com/mMUesHYPkXjaFGfS/arcgis/rest/services/Current_BWA_SPWS/FeatureServer/0"
NL = "https://maps.gov.nl.ca/gsdw/rest/services/water/BoilAdvisories/FeatureServer/0"
OR_L = "https://services.arcgis.com/uUvqNMGPm7axC2dD/arcgis/rest/services/advisories/FeatureServer/0"
FL_PAGE = "https://www.floridahealth.gov/community-environmental-public-health/emergency-preparedness-response/boil-water-notices/"
FL_AJAX = "https://www.floridahealth.gov/wp-admin/admin-ajax.php?action=get_wdtable&table_id=11"

# id, label, kind, free/paid, publisher URL, TTL seconds
SOURCES = [
    ("ak", "Alaska DEC boil water and do-not-drink notices", "advisory", "https://dec.alaska.gov/eh/dw/", 600),
    ("or", "Oregon Health Authority drinking water advisories", "advisory", "https://yourwater.oregon.gov/advisories.php", 600),
    ("fl", "Florida Department of Health boil water notices", "advisory", FL_PAGE, 600),
    ("mb", "Manitoba Office of Drinking Water boil water advisories", "advisory", "https://geoportal.gov.mb.ca/datasets/manitoba::current-bwapws", 600),
    ("nl", "Newfoundland and Labrador boil water advisories", "advisory", "https://www.gov.nl.ca/ecc/waterres/cwq/drinking-water-advisories/", 600),
    ("sdw", "EPA ECHO: drinking water systems with a current health-based violation", "violation", "https://echo.epa.gov/", 21600),
    ("cwa", "EPA ECHO: major sewage plants in significant noncompliance", "wastewater", "https://echo.epa.gov/", 21600),
    ("news", "News reports (Google News RSS)", "news", "https://news.google.com/", 1200),
]
SRC = {s[0]: s for s in SOURCES}

def now(): return datetime.now(timezone.utc)
def iso(d): return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None
def _ms(v):
    try: return iso(datetime.fromtimestamp(int(v) / 1000, timezone.utc)) if v else None
    except Exception: return None

def _get(url, timeout=20, cap=12_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read(cap + 1)
    if len(b) > cap: raise OSError("response too large")
    return b
def _json(url, timeout=20): return json.loads(_get(url, timeout))
def _arc(layer, where="1=1"):
    """All features of an ArcGIS layer as WGS84 points (paged; the layers here have under 1,000 rows)."""
    out, off = [], 0
    while True:
        q = urllib.parse.urlencode({"where": where, "outFields": "*", "outSR": "4326", "f": "json", "resultOffset": off, "resultRecordCount": 1000})
        d = _json(layer + "/query?" + q)
        if "error" in d: raise OSError("ArcGIS error")
        fs = d.get("features") or []; out += fs
        if not d.get("exceededTransferLimit") or not fs: break
        off += len(fs)
        if off > 5000: break
    return out
def _clean(s, n=300):
    s = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()
    return s[:n]
def _title(s):
    s = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", _clean(s, 120)))
    if not s.isupper(): return s
    t = re.sub(r"(^|[\s(/-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), s.lower())
    return re.sub(r"(?<=\s)(Of|The|And|At|In|On|For|To|A|An|By|Or)(?=\s)", lambda m: m.group(1).lower(), t)
def _id(*p): return hashlib.md5("|".join(str(x) for x in p).encode()).hexdigest()[:10]
def _pt(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except Exception: return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0): return None
    return round(lat, 4), round(lon, 4)

# ---------------------------------------------------------------- official advisories
def fetch_ak():
    out = []
    for f in _arc(AK):
        a = f.get("attributes") or {}; g = f.get("geometry") or {}
        if a.get("CLOSED_DATE"): continue                       # the layer is "open notices"; a closed one is never shown
        p = _pt(g.get("y"), g.get("x"))
        if not p: continue
        dnd = (a.get("TYPE_CODE_CV") or "").strip().upper() == "DNDU"
        oid = a.get("ESRI_OID")
        out.append(dict(id="ak" + _id(a.get("PWSID")), kind="advisory", level="dnd" if dnd else "boil", label="Do not drink or use" if dnd else "Boil water notice",
                        name=_title(a.get("TINWSYS_NAME")), place="Alaska", cc="US", st="AK", lat=p[0], lon=p[1], precision="point", pop=a.get("D_POPULATION_COUNT"),
                        since=_ms(a.get("BWN_Issue_Date")), note=_clean(a.get("Comments"), 320) or None,
                        by="Alaska Department of Environmental Conservation", src="Alaska DEC (open data)",
                        url=f"{AK}/{oid}?f=html" if oid else AK))
    return out

def fetch_mb():
    out = []
    for layer, kind in ((MB1, "public"), (MB2, "semi-public")):
        for f in _arc(layer):
            a = f.get("attributes") or {}; g = f.get("geometry") or {}
            p = _pt(a.get("Lat") or g.get("y"), a.get("Long") or g.get("x"))
            if not p: continue
            oid = a.get("ObjectId")
            pop = a.get("Population_Range")
            note = "Timeframe to resolve: " + a["Timeframe_to_Resolve"] if a.get("Timeframe_to_Resolve") else None
            cat = a.get("Advisory_Category") or ("Semi-public water system" if kind == "semi-public" else "Public water system")
            out.append(dict(id="mb" + _id(kind, a.get("System_Name"), oid), kind="advisory", level="boil", label="Boil water advisory",
                            name=_title(re.sub(r"\s*-\s*(PWS|SPWS)$", "", str(a.get("System_Name") or ""))), place=f"Manitoba, {a.get('Regional_Health_Authority') or ''}".strip(", "), cc="CA",
                            lat=p[0], lon=p[1], precision="point", pop=None, pop_text=(str(pop) + " people") if pop else None, since=_ms(a.get("Issue_Date")),
                            note=("; ".join(x for x in (cat, note) if x)) or None, by="Government of Manitoba, Office of Drinking Water",
                            src="Manitoba open data", url=f"{layer}/{oid}?f=html" if oid else layer))
    return out

def fetch_nl():
    out = []
    for f in _arc(NL):
        a = f.get("attributes") or {}; g = f.get("geometry") or {}
        p = _pt(g.get("y"), g.get("x"))
        if not p: continue
        oid = a.get("OBJECTID")
        out.append(dict(id="nl" + _id(a.get("WS_NUM"), a.get("SA_NUM"), oid), kind="advisory", level="boil", label="Boil water advisory",
                        name=_title(a.get("COMMUNITY_NAME") or a.get("SERVICED_AREA")), place="Newfoundland and Labrador", cc="CA", lat=p[0], lon=p[1], precision="point",
                        pop=a.get("POPULATION_SERVICED"), since=_ms(a.get("BOIL_ADVISORY_ISSUE_DATE")), note=_clean(a.get("BOIL_ADVISORY_REASON"), 320) or None,
                        by="Government of Newfoundland and Labrador, Water Resources Management", src="Newfoundland and Labrador open data",
                        url=f"{NL}/{oid}?f=html" if oid else NL))
    return out


def _parse_day(s):
    """Calendar day from a state notice (ISO, US, or 'Month DD, YYYY') to an ISO timestamp. None if unreadable."""
    s = _clean(s, 40)
    if not s: return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s[:40], fmt).replace(tzinfo=timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
        except Exception:
            continue
    return _ms(s) if s.isdigit() else None

def county_pt(st, name):
    """County centroid from the bundled Census Gazetteer. Never guesses a point if the name does not match."""
    if not st or not name: return None
    want = re.sub(r"\s+county$", "", _clean(name, 80), flags=re.I).lower()
    for fips, row in centroids().items():
        lat, lon, nm, stc = row[0], row[1], row[2], row[3]
        if stc != st: continue
        if re.sub(r"\s+County$", "", nm, flags=re.I).lower() == want:
            return (lat, lon)
    return None

def fetch_or():
    """Active system-wide (and significant partial) drinking-water advisories published by Oregon Health Authority."""
    out = []
    for f in _arc(OR_L):
        a = f.get("attributes") or {}; g = f.get("geometry") or {}
        p = _pt(a.get("Lat") or g.get("y"), a.get("Long") or g.get("x"))
        typ = " ".join(str(x or "") for x in (a.get("Advisory_Type"), a.get("Advisory_Label"))).lower()
        if re.search(r"do[- ]not[- ](drink|use)", typ):
            level, label = "dnd", "Do not drink or use"
        elif "boil" in typ:
            level, label = "boil", "Boil water advisory"
        else:
            continue   # conservation / other notices are not boil or do-not-drink
        url = (a.get("Link_to_Details_Page") or "").strip()
        if not url.startswith("https://"):
            url = "https://yourwater.oregon.gov/advisories.php"
        county = _title(a.get("County") or "")
        place = ", ".join(x for x in ((county + " County") if county and "county" not in county.lower() else county, "Oregon") if x)
        bits = [a.get("Advisory_Label"), a.get("Advisory_Reason"),
                ("Area affected: " + a["Area_Affected"]) if a.get("Area_Affected") else None]
        out.append(dict(id="or" + _id(a.get("PWS_Number") or a.get("ObjectId"), a.get("Begin_Date")),
                        kind="advisory", level=level, label=label, name=_title(a.get("PWS_Name") or "Oregon water system"),
                        place=place, cc="US", st="OR", lat=p[0] if p else None, lon=p[1] if p else None,
                        precision="point" if p else None, pop=_num(a.get("Population_Served")),
                        since=_ms(a.get("Begin_Date")), note=_clean(" ".join(x for x in bits if x), 320) or None,
                        by="Oregon Health Authority, Drinking Water Services", src="Oregon Health Authority (open data)", url=url))
    return out

def fetch_fl():
    """Current Florida DOH boil-water notices (official wpDataTable). Empty rows and already-rescinded notices are dropped."""
    import http.cookiejar
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    req = urllib.request.Request(FL_PAGE, headers={"User-Agent": UA, "Accept": "text/html"})
    with op.open(req, timeout=20) as r:
        page = r.read(2_000_000).decode("utf-8", "replace")
    m = re.search(r'id="wdtNonceFrontendServerSide_11"[^>]*value="([^"]+)"', page)
    if not m:
        raise OSError("Florida DOH table nonce missing")
    body = urllib.parse.urlencode({"draw": "1", "start": "0", "length": "500", "wdtNonce": m.group(1)}).encode()
    req = urllib.request.Request(FL_AJAX, data=body, headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded",
        "X-Requested-With": "XMLHttpRequest", "Referer": FL_PAGE, "Accept": "application/json"})
    with op.open(req, timeout=20) as r:
        d = json.loads(r.read(2_000_000))
    out = []
    for row in d.get("data") or []:
        row = list(row) + [""] * 7
        county, name, issued, rescinded, comments = row[2], row[3], row[4], row[5], row[6]
        def _cell(v):
            return _clean(re.sub(r"<[^>]+>", " ", str(v or "")), 200)
        county, name, issued, rescinded, comments = _cell(county), _title(_cell(name)), _cell(issued), _cell(rescinded), _cell(comments)
        if rescinded or (not name and not county):
            continue
        if not name:
            name = (county or "Florida") + " water system"
        pt = county_pt("FL", county) if county else None
        place = ", ".join(x for x in ((county if county and "county" in county.lower() else (county + " County" if county else "")), "Florida") if x)
        out.append(dict(id="fl" + _id(name, county, issued), kind="advisory", level="boil", label="Boil water notice",
                        name=name, place=place, cc="US", st="FL",
                        lat=pt[0] if pt else None, lon=pt[1] if pt else None, precision="county" if pt else None,
                        pop=None, since=_parse_day(issued), note=comments or None,
                        by="Florida Department of Health", src="Florida Department of Health (open data)", url=FL_PAGE))
    return out

# ---------------------------------------------------------------- EPA ECHO
_CENT = None
def centroids():
    global _CENT
    if _CENT is None:
        with open(os.path.join(STATIC, "county_centroids.json")) as fh: _CENT = json.load(fh)
    return _CENT

def _echo_rows(first_url, key, cols):
    """Run an ECHO search, then page its results (qid) until every row is read."""
    r = _json(first_url, 40)["Results"]
    if r.get("Message") not in ("Success", "Working"): raise OSError("ECHO: " + str(r.get("Message")))
    qid, total = r["QueryID"], int(r.get("QueryRows") or 0)
    rows, page = [], 1
    while len(rows) < total and page <= 6:
        d = _json(f"{ECHO}/{key}.get_qid?output=JSON&qid={qid}&pageno={page}&qcolumns={cols}", 40)["Results"]
        part = d.get("WaterSystems") or d.get("Facilities") or []
        if not part: break
        rows += part; page += 1
    if total and len(rows) < total * 0.9: raise OSError("ECHO returned a partial result")
    return rows

def _num(v):
    try: return int(float(str(v).replace(",", "")))
    except Exception: return None

def fetch_sdw():
    cent = centroids(); out = []
    u = (f"{ECHO}/sdw_rest_services.get_systems?output=JSON&p_act=Y&p_systyp=CWS&p_cs=H&p_popsv=IN3K_10K,IN10K_100K,IN100K_1M,GT1M&responseset=1000")
    for w in _echo_rows(u, "sdw_rest_services", "1,2,3,4,6,14,18,19,21,22,43,47,48,62"):
        pop = _num(w.get("PopulationServedCount"))
        if not pop or pop < MIN_POP: continue
        fips = str(w.get("FIPSCodes") or "").split(",")[0].strip()
        c = cent.get(fips)
        if not c: continue                                   # no county to place it in: not drawn, never guessed
        cont = [re.sub(r"^\d+=", "", x.strip()).strip() for x in re.split(r";|,(?=\s*\d{3,4}=)", str(w.get("SDWAContaminantsInCurViol") or ""))]
        cont = [x for x in cont if x and not re.match(r"(?i)public notice|other|consumer confidence", x)]
        serious = str(w.get("SeriousViolator") or "").lower() == "yes"
        q = _num(w.get("QtrsWithVio"))
        bits = []
        if cont: bits.append("Rules or contaminants in current violation: " + ", ".join(cont[:5]) + ".")
        if q: bits.append(f"Violations in {q} of the last 12 quarters.")
        if serious: bits.append("Flagged by EPA as a serious violator.")
        place = ", ".join(x for x in (_title(re.sub(r"\s*\([A-Z]{1,3}\)", "", str(w.get("CitiesServed") or "").split(",")[0])), c[2], w.get("StateCode")) if x)
        out.append(dict(id="sd" + str(w.get("PWSId")), kind="violation", level="serious" if serious else "viol", label="Serious violator" if serious else "Health-based violation",
                        name=_title(w.get("PWSName")), place=place, cc="US", st=str(w.get("StateCode") or "").upper()[:2], lat=c[0], lon=c[1], precision="county", pop=pop, since=None, note=" ".join(bits),
                        rules=cont[:5], quarters=q, serious=serious,
                        by="U.S. EPA, Safe Drinking Water Information System (SDWIS)", src="EPA ECHO, SDWIS", url=w.get("DfrUrl") or "https://echo.epa.gov/"))
    out.sort(key=lambda x: (-(x["level"] == "serious"), -(x["pop"] or 0)))
    return out

def fetch_cwa():
    out = []
    u = (f"{ECHO}/cwa_rest_services.get_facilities?output=JSON&p_sic2=4952&p_maj=Y&p_act=Y&p_ptype=NPD&p_psncq=GE8&responseset=1000")
    for w in _echo_rows(u, "cwa_rest_services", "1,4,5,26,27,28,100,102,105"):
        p = _pt(w.get("FacLat"), w.get("FacLong"))
        if not p or not w.get("CWPSNCStatus"): continue
        q = _num(w.get("CWPQtrsWithSNC")); flow = w.get("CWPTotalDesignFlowNmbr")
        rid = w.get("RegistryID")
        bits = [f"Major sewage treatment plant in significant noncompliance for {q} of the last 12 quarters." if q else "Major sewage treatment plant in significant noncompliance.",
                f"Latest status: {_clean(w.get('CWPSNCStatus'), 80)}."]
        try:
            if flow and float(flow) > 0: bits.append(f"Design flow {float(flow):g} million gallons per day.")
        except Exception: pass
        m = re.match(r"(\d\d)/(\d\d)/(\d{4})", str(w.get("CWPSNCStatusDate") or ""))
        out.append(dict(id="cw" + _id(w.get("SourceID")), kind="wastewater", level="snc", label="Significant noncompliance", name=_title(w.get("CWPName")),
                        place=", ".join(x for x in (_title(w.get("CWPCity")), w.get("CWPState")) if x), cc="US", st=str(w.get("CWPState") or "").upper()[:2], lat=p[0], lon=p[1], precision="point", pop=None,
                        since=f"{m.group(3)}-{m.group(1)}-{m.group(2)}T00:00:00Z" if m else None, note=" ".join(bits), by="U.S. EPA, ICIS-NPDES", src="EPA ECHO, ICIS-NPDES",
                        url=f"https://echo.epa.gov/detailed-facility-report?fid={rid}&sys=ICIS" if rid else "https://echo.epa.gov/", q=q or 0))
    out.sort(key=lambda x: -x.get("q", 0))
    for x in out: x.pop("q", None)
    return out

# ---------------------------------------------------------------- news
NEWS_Q = ['("boil water" OR "boil advisory" OR "do not drink") (notice OR advisory OR order OR lifted OR issued)',
          '("water treatment plant" OR "water plant" OR "wastewater treatment plant" OR "sewage treatment plant") (failure OR outage OR contamination OR shutdown OR flooded OR offline OR "boil water")']
NEWS_OK = re.compile(r"\b(boil(?:ing)? (?:water )?(?:notice|advisory|order|alert)|boil[- ]water|do[- ]not[- ](?:drink|use)|(?:water|wastewater|sewage) (?:treatment )?plant|water treatment|water system|water main)\b", re.I)
NEWS_BAD = re.compile(r"\b(recipe|how to|stock|shares|earnings|price target|podcast|opinion|editorial|obituary|horoscope|webinar|conference|grant|ribbon|groundbreaking|hiring|job)\b", re.I)

def fetch_news():
    seen, out, ok = set(), [], 0
    for q in NEWS_Q:
        u = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": f"{q} when:{NEWS_MAX_AGE_D}d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
        try: root = ET.fromstring(_get(u, 15)); ok += 1
        except Exception: continue
        for it in root.iter("item"):
            t = _clean(it.findtext("title"), 220); src = _clean(it.findtext("source"), 60)
            if src and t.endswith(" - " + src): t = t[: -len(src) - 3]
            link = (it.findtext("link") or "").strip()
            try: pd = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "")
            except Exception: pd = None
            if pd and pd.tzinfo is None: pd = pd.replace(tzinfo=timezone.utc)
            if not t or not link.startswith("https://") or not pd: continue
            if (now() - pd).days >= NEWS_MAX_AGE_D or pd > now(): continue
            if not NEWS_OK.search(t) or NEWS_BAD.search(t): continue
            k = re.sub(r"\W+", " ", t.lower())[:70]
            if k in seen: continue
            seen.add(k)
            out.append(dict(id="nw" + _id(link), kind="news", level="news", label="News report", name=t, place=src or "News", cc=None, lat=None, lon=None, precision=None,
                            pop=None, since=iso(pd), note=None, by=src or "News outlet", src=src or "News", url=link))
    if not ok: raise OSError("news feed unavailable")
    out.sort(key=lambda x: x["since"], reverse=True)
    return out[:40]

FETCH = {"ak": fetch_ak, "or": fetch_or, "fl": fetch_fl, "mb": fetch_mb, "nl": fetch_nl, "sdw": fetch_sdw, "cwa": fetch_cwa, "news": fetch_news}

# ---------------------------------------------------------------- cache (stale-while-revalidate, one refresh per source at a time)
_C = {}            # source id -> {"t": last attempt, "ok_t": last success, "items": [...], "err": str|None, "busy": bool}
_L = threading.Lock()
def _run(sid):
    t0 = time.time()
    try:
        items = FETCH[sid]()
        with _L: _C[sid] = {"t": time.time(), "ok_t": time.time(), "items": items, "err": None, "busy": False, "ms": int((time.time() - t0) * 1000)}
    except Exception as ex:
        with _L:
            old = _C.get(sid) or {}
            _C[sid] = {"t": time.time(), "ok_t": old.get("ok_t"), "items": old.get("items") or [], "err": type(ex).__name__, "busy": False, "ms": int((time.time() - t0) * 1000)}
    _rebuild()
    _persist()

def _kick(ids):
    """Start a background pull for each source that is not already being pulled. Returns the started thread list."""
    th = []
    for sid in ids:
        with _L:
            e = _C.setdefault(sid, {"t": 0, "ok_t": None, "items": [], "err": None, "busy": False})
            if e["busy"]: continue
            e["busy"] = True
        t = threading.Thread(target=_run, args=(sid,), daemon=True, name="water-" + sid); t.start(); th.append(t)
    return th

def data(force=False, budget=18.0, deco=True):
    due = []
    for sid, _l, _k, _u, ttl in SOURCES:
        e = _C.get(sid); age = time.time() - (e["t"] if e else 0)
        if not e or not e["t"] or age > ttl or (force and age > MIN_REFRESH_S): due.append(sid)
    threads = _kick(due)
    cold = [sid for sid in due if not (_C.get(sid) or {}).get("ok_t")]
    warm = any((_C.get(sid) or {}).get("ok_t") for sid, *_ in SOURCES)
    if threads and (force or (cold and not warm)):                      # first load or a Refresh tap waits for the pull; a routine expiry serves the stale copy
        end = time.time() + budget
        for t in threads:
            t.join(max(0.1, end - time.time()))
    if force or threads: _SNAP[1] = None
    r = dict(snapshot() if deco else _snapshot(False)); r["pulled"] = [t.name[6:] for t in threads]
    return r

def _kick_refresh():
    """Start any due source refresh in the background and return at once (stale-while-revalidate)."""
    due = [sid for sid, _l, _k, _u, ttl in SOURCES if (time.time() - ((_C.get(sid) or {}).get("t") or 0)) > ttl]
    _kick(due)
    return {"counts": {}, "sources": []}

def raw_items():
    """Undecorated cached items (cheap). Decoration builds hashtags per item, so only decorate what a response actually returns."""
    out = []
    for sid, *_ in SOURCES:
        for it in (_C.get(sid) or {}).get("items") or []:
            out.append({k: v for k, v in it.items() if v is not None and k != "by"})
    return out

_SNAP = [0.0, None]

LEVEL_RANK = {"dnd": 0, "boil": 1, "serious": 2, "viol": 3, "snc": 4, "news": 5}

def _since_ts(it):
    s = it.get("since") or ""
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0

def sort_items(items):
    """Severity first, then US first, then recency, then population served."""
    return sorted(items, key=lambda it: (
        LEVEL_RANK.get(it.get("level"), 9),
        0 if it.get("cc") == "US" else 1,
        -_since_ts(it),
        -(it.get("pop") or 0),
        (it.get("name") or ""),
    ))

def us_advisory_counts(items):
    """Official US boil / do-not-drink notices (kind=advisory) by state. Findings are not included."""
    out = {}
    for it in items:
        if it.get("cc") != "US" or it.get("kind") != "advisory":
            continue
        st = (it.get("st") or "").upper()
        if len(st) == 2:
            out[st] = out.get(st, 0) + 1
    return dict(sorted(out.items()))

def snapshot():
    if _SNAP[1] is not None and time.time() - _SNAP[0] < 20:
        return _SNAP[1]
    r = _snapshot()
    _SNAP[0], _SNAP[1] = time.time(), r
    return r

def _snapshot(deco=True):
    items, srcs = [], []
    for sid, label, kind, url, ttl in SOURCES:
        e = _C.get(sid) or {"items": [], "ok_t": None, "err": None, "busy": False}
        items += e["items"]
        srcs.append(dict(id=sid, label=label, kind=kind, url=url, count=len(e["items"]), updated=iso(datetime.fromtimestamp(e["ok_t"], timezone.utc)) if e.get("ok_t") else None,
                         ok=bool(e.get("ok_t")) and not e.get("err"), loading=bool(e.get("busy")) and not e.get("ok_t"), error=e.get("err")))
    counts, pubs, slim = {}, {}, []
    for it in items:
        counts[it["kind"]] = counts.get(it["kind"], 0) + 1
        pubs[it["src"]] = it.get("by")
        clean = {k: v for k, v in it.items() if v is not None and k != "by"}
        slim.append(decorate(clean) if deco else clean)
    return dict(generated=iso(now()), counts=counts, sources=srcs, pubs=pubs, items=slim)


# ---------------------------------------------------------------- fast advisory payload (never block the map)
# In-memory snapshot of the last good list + map rows, plus a /tmp copy so a new boot can answer in under 2 s.
_DISK = os.environ.get("BN_WATER_CACHE") or "/tmp/bn_water_advisories.json"
_PAY = {"t": 0, "items": None, "map": None, "list_meta": None}

def _loading():
    return any(bool((_C.get(sid) or {}).get("busy")) and not (_C.get(sid) or {}).get("ok_t") for sid, *_ in SOURCES)

def _sources_meta():
    srcs = []
    for sid, label, kind, url, ttl in SOURCES:
        e = _C.get(sid) or {"items": [], "ok_t": None, "err": None, "busy": False}
        srcs.append(dict(id=sid, label=label, kind=kind, url=url, count=len(e.get("items") or []),
                         updated=iso(datetime.fromtimestamp(e["ok_t"], timezone.utc)) if e.get("ok_t") else None,
                         ok=bool(e.get("ok_t")) and not e.get("err"), loading=bool(e.get("busy")) and not e.get("ok_t"), error=e.get("err")))
    return srcs

def _rebuild():
    items = sort_items(raw_items())
    counts, rows = {}, []
    for it in items:
        counts[it["kind"]] = counts.get(it["kind"], 0) + 1
        if it.get("lat") is not None and it.get("lon") is not None:
            rows.append([it["id"], round(it["lon"], 4), round(it["lat"], 4), it.get("level") or "", (it.get("name") or "")[:60]])
    _PAY["items"] = items
    _PAY["list_meta"] = dict(generated=iso(now()), counts=counts, sources=_sources_meta(),
                             by_state=us_advisory_counts(items), total=len(items), loading=_loading())
    _PAY["map"] = dict(generated=iso(now()), counts=counts, r=rows, loading=_loading())
    _PAY["t"] = time.time()

def _persist():
    try:
        blob = {"v": 1, "t": time.time(), "src": {}}
        for sid, *_ in SOURCES:
            e = _C.get(sid) or {}
            if e.get("items"):
                blob["src"][sid] = {"ok_t": e.get("ok_t") or time.time(), "items": e["items"]}
        if not blob["src"]:
            return
        tmp = _DISK + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(blob, fh, separators=(",", ":"), default=str)
        os.replace(tmp, _DISK)
    except Exception:
        pass

def _load_disk():
    try:
        with open(_DISK) as fh:
            blob = json.load(fh)
        if not isinstance(blob, dict) or blob.get("v") != 1:
            return
        for sid, rec in (blob.get("src") or {}).items():
            if sid not in SRC or not isinstance(rec, dict) or not rec.get("items"):
                continue
            if (_C.get(sid) or {}).get("items"):
                continue
            with _L:
                _C[sid] = {"t": rec.get("ok_t") or time.time(), "ok_t": rec.get("ok_t") or time.time(),
                           "items": rec["items"], "err": None, "busy": False}
        if raw_items():
            _rebuild()
    except Exception:
        pass

def _wait_items(budget=2.0):
    """First request after a cold start may wait up to 2 s for the first source. Never the old 12 s."""
    if raw_items():
        return
    end = time.time() + budget
    while time.time() < end and not raw_items():
        time.sleep(0.05)

def warm_once():
    """Boot hook: restore the last good snapshot, then refresh every source in the background."""
    _load_disk()
    _kick([sid for sid, *_ in SOURCES])

def _list_payload(lim, off):
    if _PAY.get("items") is None:
        _rebuild()
    items = _PAY["items"] or []
    meta = dict(_PAY.get("list_meta") or {})
    # The Grid no longer renders a list panel. Return slim rows with a permalink; full tags and
    # Post-on-X intent stay on /api/water/item (one decorate, used by the shared map card).
    slim = []
    for it in items[off:off + lim]:
        row = dict(it)
        row["permalink"] = permalink(row)
        slim.append(row)
    meta.update(items=slim, offset=off, total=len(items), loading=_loading())
    return meta

def _map_payload():
    if _PAY.get("map") is None:
        _rebuild()
    d = dict(_PAY["map"] or {"generated": iso(now()), "counts": {}, "r": [], "loading": _loading()})
    d["loading"] = _loading()
    return d

# ---------------------------------------------------------------- page
CREDITS = ('<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">© OpenMapTiles</a> '
           '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a> · U.S. EPA ECHO · U.S. Census Bureau Gazetteer · '
           'Alaska DEC · Oregon Health Authority · Florida Department of Health · Government of Manitoba (OpenMB licence) · Government of Newfoundland and Labrador')

_V = {}
def _v(name):
    p = os.path.join(STATIC, name)
    try:
        st = os.stat(p); k = (st.st_mtime_ns, st.st_size); h = _V.get(name)
        if h and h[0] == k: return h[1]
        with open(p, "rb") as f: v = hashlib.md5(f.read()).hexdigest()[:12]
        _V[name] = (k, v); return v
    except OSError: return "0"



# ---------------------------------------------------------------- share / permalinks (reuse Wire x_share + growth share row)
def permalink(it, for_x=False):
    """Share-ready item URL. ?s=x busts X's card cache the same way /wire/<id>?s=x does."""
    cid = str((it or {}).get("id") or "")
    if not cid or not ITEM_ID_RE.match(cid):
        u = SITE + "/water"
        return u + ("?s=x" if for_x else "")
    u = f"{SITE}/water/{cid}"
    return u + ("?s=x" if for_x else "")


def clip_words(s, n):
    """Cut at a word boundary so share/OG text never ends mid-word (e.g. 'serious viol')."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0] if " " in s[:n] else s[:n]
    return cut.rstrip(" ,;:.-—–")


SHARE_RANK = {
    "dnd": 8, "serious": 8,
    "boil": 5, "viol": 5, "snc": 5,
    "news": 2, "dw": 2, "ww": 2,
}


def share_rank(it):
    """Map a water level to the site severity bands used by the B share logo."""
    return SHARE_RANK.get(((it or {}).get("level") or "").lower())


def _rules(it):
    raw = (it or {}).get("rules")
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    note = (it or {}).get("note") or ""
    m = re.search(r"Rules or contaminants in current violation:\s*([^.]+)", note, re.I)
    if not m:
        return []
    return [x.strip() for x in m.group(1).split(",") if x.strip()]


def _quarters(it):
    q = (it or {}).get("quarters")
    if q is not None:
        try:
            return int(q)
        except (TypeError, ValueError):
            pass
    m = re.search(r"Violations in (\d+) of the last 12 quarters", (it or {}).get("note") or "", re.I)
    return int(m.group(1)) if m else None


def _is_serious(it):
    if (it or {}).get("level") == "serious" or (it or {}).get("serious") is True:
        return True
    return "serious violator" in ((it or {}).get("note") or "").lower()


def _place_short(it):
    """Compact 'City, ST' when we have a US state; otherwise the recorded place."""
    place = ((it or {}).get("place") or "").strip()
    st = str((it or {}).get("st") or "").upper()[:2]
    if not place:
        return st
    if st and re.search(r",\s*" + re.escape(st) + r"\s*$", place, re.I):
        city = re.sub(r",\s*[^,]+,\s*" + re.escape(st) + r"\s*$", "", place, flags=re.I).strip()
        if city and city.lower() != place.lower():
            return f"{city}, {st}"
        return re.sub(r",\s*" + re.escape(st) + r"\s*$", f", {st}", place, flags=re.I)
    return place


def _item_loc(it, name):
    """Name plus a compact place, without repeating the city (City of Jackson + Jackson, MS)."""
    loc = (name or "").strip()
    place = _place_short(it)
    if not place:
        return loc
    city = place.split(",")[0].strip()
    st = str((it or {}).get("st") or "").upper()[:2]
    if city and loc and city.lower() in loc.lower():
        if st and st not in loc.upper():
            return f"{loc}, {st}"
        return loc
    if place.lower() in loc.lower():
        return loc
    return f"{loc}, {place}" if loc else place


def _advice(it):
    """One short why-it-matters / what-to-do line from known fields only. Never invent a fact about this system."""
    level = ((it or {}).get("level") or "").lower()
    hay = " ".join(_rules(it) + [(it or {}).get("note") or "", (it or {}).get("label") or ""]).lower()
    if level == "dnd" or "do not drink" in hay or "do not use" in hay:
        return "Do not drink or use this water until the utility says it is safe."
    if level == "boil" or "boil water" in hay or "boil advisory" in hay:
        return "Boil water as the utility directs before drinking or cooking."
    if re.search(r"\blead\b", hay):
        return "Lead is a health risk — use a certified filter and check the utility notice."
    if re.search(r"\barsenic\b", hay):
        return "Arsenic in drinking water is a health risk. Check the utility notice."
    if level == "snc" or (it or {}).get("kind") == "wastewater":
        return "See the EPA facility report and check local notices."
    if (it or {}).get("kind") == "violation" or level in ("viol", "serious"):
        return "Check the utility notice for what to do."
    return ""


def _pop_phrase(it):
    pop = (it or {}).get("pop")
    try:
        pop = int(pop)
    except (TypeError, ValueError):
        return ""
    if pop <= 0:
        return ""
    return f"Serves {pop:,} people."


def share_facts(it, limit=None):
    """Concrete, source-backed share/OG sentences. Drops later clauses if a character budget is set."""
    it = it or {}
    kind = it.get("kind") or ""
    level = (it.get("level") or "").lower()
    name = (it.get("name") or "").strip()
    place = _place_short(it)
    rules = _rules(it)
    rule = ", ".join(rules) if rules else ""
    q = _quarters(it)
    bits = []
    if kind == "news":
        bits.append((name or it.get("label") or "Water treatment report").rstrip("."))
        if place and place.lower() not in (name or "").lower():
            bits[-1] += f", {place}"
        bits[-1] += "."
    elif kind == "wastewater" or level == "snc":
        head = name or "Sewage treatment plant"
        if place:
            head += f", {place}"
        if q:
            bits.append(f"{head} is a major sewage treatment plant in significant noncompliance for {q} of the last 12 quarters.")
        else:
            bits.append(f"{head} is a major sewage treatment plant in significant noncompliance.")
    elif kind == "violation" or level in ("viol", "serious"):
        what = f"{rule} violation" if rule else "Health-based drinking-water violation"
        if rule and "violation" in rule.lower():
            what = rule
        loc = _item_loc(it, name or "A drinking-water system")
        if q:
            bits.append(f"{what} at {loc}, in {q} of the last 12 quarters.")
        else:
            bits.append(f"{what} at {loc}.")
        pop_n = None
        try:
            pop_n = int(it.get("pop"))
            if pop_n <= 0:
                pop_n = None
        except (TypeError, ValueError):
            pop_n = None
        if _is_serious(it) and pop_n:
            bits.append(f"EPA serious violator serving {pop_n:,} people.")
        elif _is_serious(it):
            bits.append("EPA serious violator.")
        elif pop_n:
            bits.append(f"Serves {pop_n:,} people.")
    else:
        label = (it.get("label") or "Water treatment status").strip()
        loc = f" at {name}" if name else ""
        raw_place = (it.get("place") or "").strip()
        if raw_place and raw_place.lower() not in (name or "").lower():
            loc = (loc + f", {raw_place}") if loc else f" in {raw_place}"
        bits.append(f"{label}{loc}.".replace("..", "."))
        note = (it.get("note") or "").strip()
        if note and note.lower() not in bits[0].lower():
            bits.append(note if note.endswith(".") else note + ".")
    pop = _pop_phrase(it)
    if pop and "people" not in " ".join(bits).lower() and "served" not in " ".join(bits).lower():
        bits.append(pop)
    tip = _advice(it)
    if tip:
        bits.append(tip)
    text = " ".join(b.strip() for b in bits if b and b.strip())
    if limit:
        kept, acc = [], ""
        for b in bits:
            b = b.strip()
            if not b:
                continue
            nxt = (acc + " " + b).strip()
            if len(nxt) <= limit:
                kept.append(b)
                acc = nxt
            else:
                # Never start a clause we cannot finish. Mid-word cuts like "serious viol" are banned.
                break
        text = " ".join(kept)
    return re.sub(r"\s+", " ", text).strip()


def share_headline(it):
    """Tweet body: facts first (contaminant/rule, duration, population, place, what to do)."""
    return share_facts(it, limit=210) or ((it or {}).get("name") or (it or {}).get("label") or PAGE_HEADLINE)


def og_title(it):
    name = ((it or {}).get("name") or "").strip()
    place = _place_short(it)
    rules = _rules(it)
    rule = rules[0] if rules else ""
    if rule:
        head = f"{rule} violation"
        loc = _item_loc(it, name)
        if loc:
            head += f" at {loc}"
    else:
        label = ((it or {}).get("label") or PAGE_HEADLINE).strip()
        head = _item_loc(it, name) if name else label
        if label and name and label.lower() not in (head or "").lower():
            head = f"{label} at {head}" if head else label
    head = clip_words(head, 70)
    return f"{head} | BLACKOUT.NETWORK"


def og_desc(it):
    return clip_words(share_facts(it, limit=300), 300)


def share_item(it):
    """Shape a water row for x_share so Post on X uses the same tag rules as The Wire."""
    h = share_headline(it)
    return {
        "id": (it or {}).get("id"),
        "cluster_id": (it or {}).get("id"),
        "title": h,
        "headline": h,
        "location": (it or {}).get("place") or "",
        "brief": (it or {}).get("note") or "",
        "category": "infrastructure",
    }


# Obscure source-agency acronyms that x_share may lift from a note or publisher name.
TAG_BAN = {t.lower() for t in (
    "#DEC", "#SDWIS", "#NPDES", "#ICIS", "#ECHO", "#CWA", "#PWS", "#PWSID", "#GSDW",
    "#AWW", "#NL", "#MB", "#AKDEC", "#DND", "#PWS", "#WSER", "#WWTP", "#STP", "#USGS", "#INGV", "#JMA", "#GDACS",
)}
# #EPA is allowed on EPA violation / wastewater shares (Matt, Nov 28 2026). Still banned: #News, #BlackoutNetwork.


def _clean_tags(seed, generated):
    """Keep intentional topic seeds (e.g. #DoNotDrink) even if the Wire filler heuristic flags the camel-case phrase.
    Drop banned fluff, official FILLER, source-feed acronyms, and obscure agency acronyms."""
    import x_share
    out, seen = [], set()
    for t in list(seed or []) + list(generated or []):
        if not t:
            continue
        if not str(t).startswith("#"):
            t = "#" + str(t).lstrip("#")
        key = t.lower()
        if key in seen or key in TAG_BAN:
            continue
        name = t.lstrip("#").lower()
        if name in x_share.FILLER or name in x_share.SOURCE_FEEDS:
            continue
        out.append(t)
        seen.add(key)
        if len(out) >= 5:
            break
    if len(out) < 3:
        for t in ("#DrinkingWater", "#WaterQuality", "#BoilWater"):
            if t.lower() not in seen:
                out.append(t)
                seen.add(t.lower())
            if len(out) >= 3:
                break
    return out[:5]


def _contaminant_tags(it):
    hay = " ".join(_rules(it) + [(it or {}).get("note") or "", (it or {}).get("label") or ""])
    if re.search(r"\blead\b", hay, re.I):
        return ["#Lead"]
    for rx, tag in (
        (r"\barsenic\b", "#Arsenic"),
        (r"\bnitrate", "#Nitrate"),
        (r"\bcoliform\b|e\.\s*coli", "#Coliform"),
        (r"\bradium\b", "#Radium"),
        (r"\bfluoride\b", "#Fluoride"),
        (r"haloacetic|\bhaa5\b", "#HAA5"),
        (r"\btthm\b|trihalomethane", "#TTHM"),
    ):
        if re.search(rx, hay, re.I):
            return [tag]
    return []


def _epa_share(it):
    src = " ".join(str((it or {}).get(k) or "") for k in ("src", "by", "url"))
    return (it or {}).get("kind") in ("violation", "wastewater") or "epa" in src.lower()


def _city_tags(it):
    """City from 'City of X' or the first clause of place (e.g. Jackson, Hinds County, MS)."""
    import x_share
    out, seen = [], set()
    name = ((it or {}).get("name") or "").strip()
    m = re.match(r"(?i)(?:city|town|village|borough|township)\s+of\s+([A-Za-z][A-Za-z .'-]+)$", name)
    city = m.group(1).strip() if m else ""
    if not city:
        city = ((it or {}).get("place") or "").split(",")[0].strip()
    if city and 2 <= len(city) <= 40 and len(city.split()) <= 3:
        tag = x_share.to_tag(city)
        if tag and tag.lower() not in seen:
            out.append(tag)
            seen.add(tag.lower())
    return out


def item_tags(it):
    """3-5 short popular tags plus place/entity names. Rule-based only (no LLM).
    Violation example: #Lead #Water #Jackson #Mississippi #EPA. Never #News or #BlackoutNetwork."""
    import x_share
    si = share_item(it)
    h = share_headline(it)
    # Order: contaminant, #Water, city, state, #EPA. Level tags only fill if under 5.
    seed = _contaminant_tags(it) + ["#Water"] + _city_tags(it)
    places = x_share.location_tags(si, headline=h)
    if _epa_share(it):
        seed = seed + places + ["#EPA"]
        places = []
    entities = x_share.entity_tags(si, headline=h)
    fill = list(LEVEL_TAGS.get((it or {}).get("level") or "", ["#DrinkingWater"]))
    return _clean_tags(seed + places + fill, x_share.finalize_tags(seed + places + fill + entities, si, h))


def item_intent(it, tags=None):
    import x_share
    return x_share.intent_url(share_item(it), url=permalink(it, for_x=True), tags=tags if tags is not None else item_tags(it))


def page_intent():
    import x_share
    dummy = {"id": "page", "title": PAGE_HEADLINE, "headline": PAGE_HEADLINE, "location": "United States", "brief": "", "category": "infrastructure"}
    return x_share.intent_url(dummy, url=SITE + "/water?s=x", tags=_clean_tags(list(PAGE_TAGS), x_share.finalize_tags(list(PAGE_TAGS), dummy, PAGE_HEADLINE)))


def decorate(it):
    """Add permalink, Post on X intent, and tags to a slim item. Never raises."""
    out = dict(it or {})
    try:
        out["permalink"] = permalink(out)
        out["tags"] = item_tags(out)
        out["xu"] = item_intent(out, tags=out["tags"])
    except Exception:
        out.setdefault("permalink", permalink(out))
        out.setdefault("tags", list(LEVEL_TAGS.get(out.get("level") or "", ["#DrinkingWater"])))
        out.setdefault("xu", "")
    return out


def plant_item(cid):
    """A treatment plant from the cited inventory (waterdb), shaped like an advisory item so share / permalink / card code is shared."""
    try:
        import waterdb
        c, d = waterdb.detail({"id": cid})[:2]
    except Exception:
        return None
    if c != 200 or not isinstance(d, dict):
        return None
    ww = d.get("kind") == "ww"
    place = d.get("st") if d.get("cc") == "US" and d.get("st") else (d.get("cc") or "")
    it = dict(id=d["id"], kind="wastewater" if ww else "plant", level="ww" if ww else "dw",
              label="Wastewater treatment plant" if ww else "Drinking-water treatment plant",
              name=d["name"], place=place, lat=d["lat"], lon=d["lon"], precision="point",
              note=d.get("note") or "", src=d["src"], url=d.get("url") or "")
    return decorate(it)


def item_by_id(cid):
    if not cid or not ITEM_ID_RE.match(str(cid)):
        return None
    for it in raw_items():
        if it.get("id") == cid:
            return decorate(it)
    return plant_item(cid)


def card_spec(it):
    """Typographic share-card item for share_card.render. Never a map or photo."""
    level = (it or {}).get("level") or ""
    colors = {
        "dnd": (255, 77, 79),
        "boil": (240, 240, 250),
        "viol": (110, 168, 254),
        "serious": (110, 168, 254),
        "snc": (183, 156, 255),
        "news": (142, 151, 166),
        "dw": (110, 168, 254),
        "ww": (183, 156, 255),
    }
    place = ((it or {}).get("place") or "").strip()
    fact = share_facts(it, limit=180) or place
    title = (it or {}).get("name") or (it or {}).get("label") or PAGE_HEADLINE
    kicker = ((it or {}).get("label") or "WATER TREATMENT").upper()
    return dict(
        kind="water", id=(it or {}).get("id") or "page", title=title, kicker=kicker,
        color=colors.get(level, (240, 240, 250)), stats=[],
        fact=fact, lines=[], tags=(it or {}).get("tags") or [], loc=(it or {}).get("place") or "",
        deep=permalink(it).replace(SITE, "") or "/water", art=("type",), credit="",
        desc=fact, status=kicker,
    )


def page_card_spec():
    return dict(
        kind="water", id="page", title=PAGE_HEADLINE, kicker="BLACKOUT.NETWORK",
        color=(240, 240, 250), stats=[],
        fact="Active boil-water and do-not-drink notices, EPA drinking-water violations, and sewage-plant noncompliance. Every item links to its source.",
        lines=[], tags=list(PAGE_TAGS), loc="United States", deep="/water", art=("type",), credit="", desc="",
        status="WATER TREATMENT STATUS",
    )


def page(item=None):
    import sitenav, sitenav_ui, og, growth
    try:
        import signal_map
        mlv, mlc = signal_map._v("maplibre-gl.js"), signal_map._v("maplibre-gl.css")
    except Exception:
        mlv = mlc = "0"
    desc = ("Active boil-water and do-not-drink notices from state and provincial agencies, U.S. drinking water systems with current EPA health-based violations, "
            "sewage plants in significant noncompliance, and news reports. Every item links to its source.")
    if item:
        title = og_title(item)
        idesc = og_desc(item)
        url = permalink(item)
        canon = url
        boot = f'<script>window.WT_OPEN={json.dumps(item["id"])};</script>'
        og_rank = share_rank(item)
    else:
        title = "Water treatment status | BLACKOUT.NETWORK"
        idesc = desc
        url = SITE + "/water"
        canon = url
        boot = ""
        og_rank = None
    # og:title must contain BLACKOUT.NETWORK or server.pwa_head rewrites it.
    # og:image is the approved default-02 (or topic) card from og.tags; never a unique per-item card or the b logo.
    og_tags = og.tags(title=title, desc=idesc, url=url + "?s=x", rank=og_rank)
    chips = [("advisory", "Boil and do-not-drink notices"), ("violation", "EPA health violations"), ("wastewater", "Sewage plant noncompliance"), ("news", "In the news")]
    chip_html = "".join(f'<button type="button" class="wt-chip" data-k="{k}" aria-pressed="true"><i class="wt-dot wt-{k}"></i><span>{E(t)}</span><b data-n="{k}">0</b></button>' for k, t in chips)
    try:
        page_share = growth.share_html(SITE + "/water", PAGE_HEADLINE, campaign="water", intent=page_intent())
    except Exception:
        page_share = ""
    try:
        follow = growth.follow_html()
    except Exception:
        follow = ""
    disc = ("Research only. BLACKOUT.NETWORK is not an official warning service. Follow your local water utility and health department. "
            "Notices come from the agencies named on each item and can change faster than this page updates. "
            '"EPA violation" means a compliance finding in EPA\'s records, not that the water is unsafe to drink today.')
    return (
        '<!doctype html><html lang="en" class="wt-root"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">{sitenav_ui.THEME_SCRIPT}'
        f'<title>{E(title)}</title><meta name="description" content="{E(idesc)}"><link rel="canonical" href="{E(canon)}">'
        f'<meta name="robots" content="noindex,nofollow"><meta name="theme-color" content="#05060a">'
        f'{og_tags}'
        f'<link rel="preconnect" href="https://tiles.openfreemap.org" crossorigin><link rel="preload" href="/api/water/data" as="fetch" crossorigin>'
        f'<link rel="stylesheet" href="/sitenav.css"><link rel="stylesheet" href="/bn-refresh.css"><link rel="stylesheet" href="/theme.css">'
        f'<link rel="stylesheet" href="/api/signal/maplibre-gl.css?v={mlc}"><link rel="stylesheet" href="/api/water/app.css?v={_v("app.css")}">'
        f'<script src="/sitenav.js" defer></script><script src="/bn-refresh.js" defer></script>'
        f'<link rel="icon" href="/favicon.ico?v=b2" sizes="any"></head>'
        f'<body class="wt bn-has-ref"><a class="skip" href="#wt_list">Skip to the list</a>'
        f'{sitenav.header_html("")}'
        f'<div id="wt_main" role="main">'
        f'<section class="wt-map-wrap" aria-label="Map of water treatment status"><div id="wt_map" class="wt-map" role="region" aria-label="Map of boil notices, violations and plant noncompliance. Drag to pan, pinch or scroll to zoom, tap a point for details."></div>'
        f'<div class="wt-leg" aria-hidden="true"><span><i class="wt-dot wt-dnd"></i>Do not drink</span><span><i class="wt-dot wt-boil"></i>Boil notice</span><span><i class="wt-dot wt-viol"></i>EPA violation, county</span><span><i class="wt-dot wt-snc"></i>Sewage plant</span></div></section>'
        f'<section class="wt-panel" aria-label="Status list">'
        f'<div class="wt-head"><div><h1>Water treatment status</h1><p class="wt-sub" id="wt_sub">Loading live data</p></div>{sitenav_ui.refresh_fill_btn("wt_ref")}</div>'
        f'<div class="wt-page-share" aria-label="Share this page">{page_share}</div>'
        f'<div class="wt-chips" id="wt_chips" role="group" aria-label="Show">{chip_html}</div>'
        f'<label class="wt-search"><span class="wt-vh">Search by system, place or state</span><input id="wt_q" type="search" placeholder="Search system, place or state" autocomplete="off" enterkeyhint="search"></label>'
        f'<div id="wt_list" class="wt-list" aria-live="polite"><p class="wt-empty">Loading</p></div>'
        f'<button type="button" class="wt-more" id="wt_more" hidden>Show more</button>'
        f'<div class="wt-src" id="wt_src"></div>'
        f'<p class="wt-foot">{E(disc)}</p>'
        f'<p class="wt-foot wt-credit">{CREDITS}</p>'
        f'{follow}'
        f'</section></div>'
        f'{boot}'
        f'<script src="/api/signal/maplibre-gl.js?v={mlv}" defer></script><script src="/api/water/app.js?v={_v("app.js")}" defer></script>'
        f'</body></html>'
    )


def handle_get(path, qs=None, headers=None):
    p = (path or "").rstrip("/") or "/"
    if p == "/water":
        return 301, b"", "text/html", {"Location": "/grid/water"}
    m = ITEM_ID_RE.fullmatch((p[7:] if p.startswith("/water/") else ""))
    if p.startswith("/water/") and m:
        return 301, b"", "text/html", {"Location": "/grid/water/" + m.group(0)}
    if p == "/api/water/data":
        try:
            def q1(k):
                v = (qs or {}).get(k)
                return str((v[0] if isinstance(v, list) and v else v) or "")
            f = q1("fresh").lower() in ("1", "true", "yes")
            if q1("limit").isdigit():
                if f or not raw_items():
                    due = [sid for sid, _l, _k, _u, ttl in SOURCES]
                    if not f:
                        due = [sid for sid, _l, _k, _u, ttl in SOURCES if not (_C.get(sid) or {}).get("ok_t")]
                    _kick(due)
                    if not raw_items():
                        _wait_items(2.0)
                else:
                    _kick_refresh()
                lim = max(1, min(100, int(q1("limit")))); off = int(q1("offset")) if q1("offset").isdigit() else 0
                return 200, _list_payload(lim, off), "application/json"
            # Unpaged snapshot: never wait more than 2 s on the request path.
            if f or not raw_items():
                _kick([sid for sid, *_ in SOURCES])
                _wait_items(2.0)
            else:
                _kick_refresh()
            if _PAY.get("items") is None:
                _rebuild()
            return 200, (snapshot() if raw_items() else dict(generated=iso(now()), counts={}, sources=_sources_meta(), pubs={}, items=[], loading=_loading())), "application/json"
        except Exception as ex:
            return 503, {"error": "water data unavailable", "detail": type(ex).__name__}
    if p == "/api/water/item":   # one decorated item (advisory or plant): permalink, Post on X intent, tags
        v = (qs or {}).get("id"); cid = str((v[0] if isinstance(v, list) and v else v) or "")
        it = item_by_id(cid)
        return (200, it, "application/json") if it else (404, {"error": "not found"})
    if p == "/api/water/map":   # slim status dots for the Grid layer: [id, lon, lat, level, name]
        try:
            if not raw_items():
                _kick([sid for sid, *_ in SOURCES])
            else:
                _kick_refresh()
            # The map must never wait on upstream feeds. Serve the cache, even if it is still empty.
            return 200, _map_payload(), "application/json"
        except Exception as ex:
            return 503, {"error": "water data unavailable", "detail": type(ex).__name__}
    if p.startswith("/api/water/"):
        n = p[len("/api/water/"):]
        if n in FILES:
            with open(os.path.join(STATIC, n), "rb") as fh:
                return 200, fh.read(), FILES[n]
    return 404, {"error": "not found"}
