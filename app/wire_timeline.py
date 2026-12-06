"""Wire timeline (preview, Nov 18 2026, Matt 1:23 AM ET): one chronological research timeline of everything collected.

GET /wire                      the live Wire timeline (indexable). The newest rows are in the HTML itself (see "server-rendered first page"). BN_WIRE_TIMELINE=0 lets story.py restore the previous listing.
GET /wire-next                 301 to /wire (old preview URL). Redirects even when the flag is off.
GET /api/wire_tl               items, newest first by last activity (COALESCE(updated, first_seen)). before=<cursor>
                               (older) or after=<cursor> (newer), limit 1..200, q=<keywords> (all words, title/place),
                               bg=1 adds background signals, lat/lon/r=miles limits to a radius,
                               sev=lo|mid|hi (ranks 0-3 / 4-6 / 7-10), ranks=0,5,10 (any set of exact ranks 0-10,
                               ranges like 4-6 and floors like 5+ too), min_rank=N (N..10); ranks wins over min_rank
                               wins over sev. cats= and regs= (comma keys),
                               time=today|1h|6h|24h|7d|30d|all|<days> (event_time or first_seen, America/New_York for today).
                               The server keeps reading until it fills `limit` matches or the true end;
                               end is true only when no older/newer matching row remains.
GET /api/wire_tl/xu?id=         Post-on-X URL (5 entity tags) for one live row the warm thread has not reached yet.
GET /api/wire_tl/xwarm?id=      pre-builds the crawler page + topic card for a story the visitor is about to share on X (fire and forget).
GET /api/wire_tl/meta          totals, earliest/latest, per-category and per-region counts, per-month histogram.
GET /api/wire_tl/geo?q=        keyless ZIP/place geocode (US Census ZCTA table + offline gazetteer).
GET /api/wire_tl/crime?q=      local crime headlines for a US place when BN_CRIME_NEWS is on (cached).
GET /api/wire_tl/app.js|app.css
GET /api/wire_tl/scan         last finished scan plus the live pipeline snapshot (in review, writing, passed, posted, headlines). Cheap and cached ~8 s. Also used by the cold-boot status.

Data: blackout.db clusters (live scanner) + trends_history.db stories (archive backfill), both opened read-only
(file:...?mode=ro), the same sources /api/wire_history merges. Display-only grouping (category colours, regions) is
computed here and never written back. Never touches scanner.py, scoring, push.py, jets.py, aviation_watch.py or config.json.
"""
import html, json, os, re, sqlite3, sys, threading, time, urllib.parse
from datetime import datetime, timedelta, timezone
_NWS_WATCH_RX = re.compile(r"^(?:Tornado|Severe Thunderstorm|Flash Flood|Flood|Hurricane|Tropical Storm|Storm Surge|Winter Storm|Blizzard|Fire Weather|Extreme Wind|Tsunami|Typhoon|Excessive Heat|Extreme Heat|Extreme Cold|High Wind|Ice Storm)\s+Watch\b", re.I)

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "blackout.db"); HDB = os.path.join(BASE, "trends_history.db")
STATIC = os.path.join(BASE, "wire_timeline_static"); FILES = {"app.js": "application/javascript", "app.css": "text/css", "crit.js": "application/javascript"}
MAXL = 250
_CUR = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z(\|[A-Za-z0-9_.:\-]{1,80})?$")
E = lambda s: html.escape(str(s if s is not None else ""), quote=True)

def on(): return os.environ.get("BN_WIRE_TIMELINE", "1") != "0"

# Nov 30 2026 (Matt): the cloud wire hub (wire_hub.py) keeps its own database. Every Wire read of blackout.db also sees the hub's
# rows (cluster ids "h-...") through a TEMP view named clusters = blackout.db clusters UNION ALL wire_hub.db clusters. blackout.db is
# never written here; Mac pushes keep replacing it as before and never touch hub rows. BN_WIRE_HUB_MERGE=0 turns the merge off.
HUB_DB = os.environ.get("BN_WIRE_HUB_DB") or os.path.join(BASE, "wire_hub.db")
def _hub_merge_on():
    return os.environ.get("BN_WIRE_HUB_MERGE", "1") != "0" and os.path.exists(HUB_DB) and os.path.abspath(HUB_DB) != os.path.abspath(DB)
def _attach_hub(c):
    try:
        c.execute("ATTACH DATABASE ? AS hub", (f"file:{HUB_DB}?mode=ro",))
    except sqlite3.Error:
        return
    try:
        mc = [r[1] for r in c.execute("PRAGMA main.table_info(clusters)")]
        hc = {r[1] for r in c.execute("PRAGMA hub.table_info(clusters)")}
        if mc and hc:
            sel = ", ".join(('"%s"' % x) if x in hc else ('NULL AS "%s"' % x) for x in mc)
            c.execute("CREATE TEMP VIEW clusters AS SELECT * FROM main.clusters UNION ALL SELECT " + sel + " FROM hub.clusters")
    except sqlite3.Error:
        try: c.execute("DETACH DATABASE hub")
        except sqlite3.Error: pass

def _ro(p):
    # Request path uses a short busy timeout (see page()) so a locked hub write cannot hold /api/wire_tl for 10 s.
    try:
        timeout = float(getattr(_TL, "db_timeout", None) or 10)
    except NameError:
        timeout = 10.0
    if timeout < 0.15:
        timeout = 0.15
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=timeout); c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA busy_timeout=%d" % int(timeout * 1000))
    except sqlite3.Error:
        pass
    if p == DB and _hub_merge_on():
        _attach_hub(c)
    return c

def _hub_row(r):
    """A cloud-hub story (own source summary + link): no paid write-up, tag, photo-card or validator gate; relevance/junk gates still apply."""
    try:
        cid = r["id"] if "id" in r.keys() else r["cluster_id"]
        return str(cid).startswith("h-")
    except Exception:
        return False
def _hdb():
    if not os.path.exists(HDB): return None
    try:
        h = _ro(HDB); h.execute("SELECT 1 FROM stories LIMIT 1"); return h
    except sqlite3.Error: return None
ADB_PATH = None
def _adb():
    """The read-only 2000-2024 archive (archive_wire.py: built into the image from committed shards); None when absent."""
    try:
        import archive_wire as AW
        p = ADB_PATH or AW.path()      # ADB_PATH: tests point it at a missing file to turn the archive off
        if not p or not os.path.exists(p): return None
        h = _ro(p); h.execute("SELECT 1 FROM stories LIMIT 1"); return h
    except Exception:
        return None
def _j(s, d):
    try: return json.loads(s or "") if s else d
    except Exception: return d

# ------------------------------------------------------------------ display categories (colour keys)
CATS = [  # key, label, colour (muted; red is reserved for rank 7+, no yellow)
    ("conflict", "War & conflict", "#B98466"),
    ("politics", "Political", "#8D93DA"),
    ("scandal", "Scandals", "#A8907A"),
    ("unrest", "Civil unrest", "#9A7A8C"),
    ("crime", "Crime", "#8A8E9A"),
    ("deaths", "Obituaries", "#7A8490"),
    ("people", "People", "#8B8FA3"),
    ("patents", "Patents", "#7F9CB0"),
    ("disease", "Health alerts", "#6FA88C"),
    ("quake", "Quakes & volcanoes", "#9A86C4"),
    ("weather", "Weather & fire", "#5E95C8"),
    ("wreck", "Wrecks & crashes", "#7E8A96"),
    ("infra", "Infrastructure", "#6E8B8A"),
    ("hazard", "Other hazards", "#8C99A6"),
    ("space", "Space weather", "#C58FB6"),
    ("cyber", "Cyber", "#4EAAA6"),
    ("markets", "Finance", "#86A96A"),
    ("uap", "UFO / UAP", "#A7B4C4"),
    ("faith", "Religion", "#AC94A4"),
    ("other", "Other", "#73787F"),
]
_QK = re.compile(r"\b(earthquakes?|quakes?|tsunami|seismic|aftershock|volcan\w*|eruption|ash (?:plume|advisory)|magnitude)\b|^M\s?\d(?:\.\d)?\b", re.I)
_AG = re.compile(r"\b(USGS|GEOFON|EMSC|INGV|CSN|PTWC|JMA|BMKG)\b:\s*M\s?\d", re.I)
_WX = re.compile(r"\b(cyclone|hurricane|typhoon|tropical (?:storm|depression)|storm|floods?|flooding|flash flood|rain\w*|tornado\w*|wild ?fires?|forest ?fires?|bush ?fires?|fire weather|red flag|drought|heat ?wave|excessive heat|heat (?:advisory|warning)|snow\w*|blizzard|ice storm|winter (?:storm|weather)|freez\w+|frost|wind|gale|monsoon|landslides?|mudslides?|avalanche|dust storm|fog|weather|cold wave)\b", re.I)
_DZ = re.compile(r"\b(outbreak|cholera|ebola|marburg|mpox|measles|dengue|malaria|influenza|avian flu|h5n1|bird flu|covid|virus|polio|yellow fever|epidemic|pandemic|meningitis|anthrax|plague|diphtheria|nipah|mers|lassa|hepatitis)\b", re.I)
_WRECK = re.compile(r"\b(plane crash|air crash|airliner crash|crashed|mid-air|derail\w*|train crash|shipwreck|capsized|sank|sinking|multi-vehicle|pile-?up|traffic fatality|fatal crash|helicopter crash|vessel sunk|maritime accident|ferry (?:sink|capsiz)|road crash|car crash|bus crash|truck crash)\b", re.I)
_INFRA = re.compile(r"\b(power outage|blackout|grid (?:fail|collapse|down)|substation|water main|boil[- ]water|pipeline (?:rupture|leak|explosion)|bridge collapse|dam (?:fail|breach|burst)|internet outage|fiber cut|gas leak|sewage (?:spill|overflow)|runway closed|port closed|rail (?:outage|suspended)|transformer fire)\b", re.I)
_OBIT = re.compile(r"\b(obituar\w*|dies at \d+|has died|dead at \d+|passed away)\b", re.I)
# Nov 28 2026 (Matt 6:39 PM ET: "two obituaries that aren't really obituaries, they're stories where somebody died"): a death caused by an
# attack, crash, explosion, fire or other incident is that incident's category, never Obituaries. Only a plain death notice stays.
_OBIT_INC = re.compile(r"\b(attack\w*|assault\w*|victim\w*|injur\w*|wound\w*|explosion|explod\w*|blast|bomb\w*|crash\w*|collision|collided|fire|blaze|"
                       r"shot|shooting|gunm[ae]n|stabb\w*|murder\w*|kill\w*|slain|beaten|drown\w*|hit[- ]and[- ]run|accident|clash\w*|strike[sd]?|"
                       r"overdose|poison\w*|collaps\w*|riot\w*|protest\w*|storm|flood\w*|quake|cyclone|hurricane|tornado|massacre|hostage\w*|"
                       r"following|after being|died after|dies after|police|custody|suspect\w*|charged|arrest\w*)\b", re.I)
_CRIME_V = re.compile(r"\b(attack\w*|assault\w*|victimi[sz]ed|beaten|slain|murder\w*|stabb\w*|shot|shooting|gunm[ae]n|killed by|custody|suspect\w*|charged|arrest\w*)\b", re.I)

def _is_obit(t):
    return bool(_OBIT.search(t)) and not _OBIT_INC.search(t)
_CRIME = re.compile(r"\b(homicide|murder(?:ed)?|manslaughter|mass shooting|shooting|shot dead|stabbed|stabbing|robbery|burglary|carjack\w*|kidnapp\w*|arrested|serial (?:killer|rapist)|gang (?:violence|shooting)|sexual assault)\b", re.I)
_SCANDAL = re.compile(r"\b(scandal|corruption|embezzl\w*|bribery|kickback|impeach\w*|ethics (?:probe|investigation)|cover-?up|campaign finance|resigned amid)\b", re.I)
# Dec 3 2026 (Matt t442u, Lady Bird Lake): local death stories with no crime verb ("Another body recovered from Lady Bird Lake as October death remains unresolved")
_BODY_FOUND = re.compile(r"\b(?:bod(?:y|ies)\s+(?:was\s+|were\s+|has\s+been\s+|have\s+been\s+)?(?:recovered|found|discovered|pulled|located|identified)|"
                         r"(?:another|second|third|unidentified|decomposed|partially\s+\w+)\s+bod(?:y|ies)|"
                         r"(?:human\s+)?remains\s+(?:were\s+|was\s+)?(?:found|discovered|recovered|identified)|"
                         r"found\s+dead|death\s+(?:remains\s+)?(?:unresolved|unsolved|unexplained)|(?:suspicious|unexplained)\s+death|"
                         r"(?:bod(?:y|ies)|remains)\s+(?:recovered\s+)?(?:from|in)\s+(?:the\s+)?(?:lake|river|creek|pond|bayou|canal|woods|field))\b", re.I)
_UNREST = re.compile(r"\b(civil unrest|riot\w*|protest\w*|demonstrat\w*|looting|curfew|martial law|clashes with police|tear gas|anti-government)\b", re.I)
_PEOPLE = re.compile(r"\b(assassina\w*|assassination attempt)\b", re.I)
_RW = re.compile(r"^[^:]{2,60}:\s*(.+?)\s+-\s+[A-Z][a-z]{2} \d{4}$")   # ReliefWeb "Country: Floods - Aug 2026"
_STORED = {"war/conflict": "conflict", "disease": "disease", "space weather": "space", "cyber": "cyber",
           "financial": "markets", "political": "politics", "ufo/uap": "uap", "spiritual/religious": "faith",
           "crime": "crime", "people": "people", "patent": "patents", "patents": "patents", "obituary": "deaths",
           # Dec 1 2026: stored aliases for the depth store's beats
           "infrastructure": "infra", "finance": "markets", "religion": "faith", "ufo": "uap", "uap": "uap", "wreck": "wreck",
           "obituaries": "deaths",
           # Dec 2 2026 (CD-27): figures / gov filter aliases used by Wire 2.0 and the Heat Map
           "figures": "people", "gov": "politics", "government": "politics", "politics": "politics"}


# Dec 1 2026 (Matt): "Open drought" in golf/tennis/NBA/NFL is not Weather & fire.
_SPORT_WX = re.compile(
    r"\b(Australian Open|U\.?S\.? Open|French Open|Wimbledon|PGA|LPGA|"
    r"title drought|winless drought|scoring drought|championship drought|playoff drought|"
    r"goal drought|batting drought|Open drought|"
    r"\bNBA\b|\bNFL\b|\bMLB\b|\bNHL\b|\bMLS\b|Premier League|Champions League|"
    r"\bgolf\b|\btennis\b|\bplayoffs?\b)\b", re.I)

def _sports_drought(t):
    if not t or not re.search(r"\bdrought\b", t, re.I):
        return False
    if re.search(r"\b(farm|crop|farmers?|reservoir|rainfall|water shortage|wildfire|"
                 r"California drought|hydrolog|aquifer|irrigation|famine)\b", t, re.I):
        return False
    return bool(_SPORT_WX.search(t) or re.search(r"\bOpen drought\b", t, re.I))

def _wx_hay(t):
    if _sports_drought(t):
        return re.sub(r"\bdrought\b", " ", t or "", flags=re.I)
    return t or ""

import war_cue as _WAR

def cat_key(category, title, archive):
    """Display category, then the CD-111 tag check: a stored tag the headline does not support is replaced by the one it does (never for archive rows)."""
    k = _cat_key_base(category, title, archive)
    if archive or not title:
        return k
    try:
        import wire_strict as _WSX
        return _WSX.fix_key(title, k)
    except Exception:
        return k


def _cat_key_base(category, title, archive):
    """Display category. Title rules run first so a stored war/conflict tag on a quake (or similar mislabel) is corrected."""
    c = (category or "").lower(); t = title or ""
    try:   # Dec 3 2026 (Matt t442u): "Epidemic Sound", "Attack on Titan", "kill ... World of Warcraft character" are names, not disease / war / crime
        import wire_qa_gate as _QG
        t = _QG.neutralize(t)
    except Exception:
        pass
    if c == "cyber" and re.search(r"\bcyber\s?(?:monday|week)\b", t, re.I) and not re.search(r"\b(?:breach\w*|hack\w*|ransom\w*|malware|attack\w*|phishing|vulnerab\w*|scam\w*|fraud\w*|exploit\w*|leak\w*)\b", t, re.I):
        c = "other"       # Nov 29 2026: "Cyber Monday" is a shopping day, not the Cyber category
    tw = t
    if not archive:
        try:   # Nov 25 2026 9:27 PM: "forces storm a building" is a raid, not weather
            import storm_verb as _SVB
            if _SVB.is_raid(t):
                tw = _SVB.strip(t); c = _SVB.fix_category(c, t).lower()
        except Exception:
            pass
    m = _RW.match(t) if archive else None
    if m:   # archive ReliefWeb items carry a coarse stored category; their own type label is better for display
        ty = m.group(1)
        if _QK.search(ty): return "quake"
        if _DZ.search(ty) or re.search(r"epidemic|outbreak", ty, re.I): return "disease"
        if _WX.search(_wx_hay(ty)): return "weather"
        if re.search(r"conflict|violence|displacement|refugee|unrest|crisis", ty, re.I): return "conflict"
        return "hazard"
    # Nov 25 2026 (pt1917u): these stored tags are specific, so they win over title words
    # ("Geomagnetic Storm Watch" is space weather, not Weather & fire).
    if c in ("space weather", "space"): return "space"
    if archive and c == "cyber": return "cyber"   # archive CISA KEV rows: "Memory Corruption Vulnerability" is not a scandal
    if c in ("obituary", "obituaries", "death", "deaths"):
        if not _OBIT_INC.search(t): return "deaths"
        c = ""        # a stored death notice that describes an incident: classify by its text below
    if c in ("patent", "patents"): return "patents"   # Nov 27 2026 (pt1961u): its own Wire category
    if c in ("wreck", "wrecks", "crash", "crashes", "accident", "transport accident"): return "wreck"
    if c == "people":   # scanner [people] layer (sources_layers.py): keep it under People; its death notices go to Obituaries
        return "deaths" if (_is_obit(t) or t.startswith("Death: ")) else "people"
    # Title-first: fix known quake-as-conflict (and similar) mislabels regardless of stored category.
    if _QK.search(t) or _AG.search(t): return "quake"
    if _DZ.search(t): return "disease"
    if _WRECK.search(t): return "wreck"
    if _INFRA.search(t): return "infra"
    # Matt t127u: War & conflict always outranks a stored Crime tag when the title is military.
    if _WAR.is_war(t): return "conflict"
    if c == "natural disaster":
        if _WX.search(_wx_hay(tw)): return "weather"
        return "hazard"
    if _is_obit(t): return "deaths"
    if _OBIT.search(t) and c != "war/conflict" and _CRIME_V.search(t): return "crime"   # someone died in an attack: Crime, not Obituaries
    if c != "war/conflict":
        if _UNREST.search(t): return "unrest"
        if _CRIME.search(t): return "crime"
        if _PEOPLE.search(t): return "people"
    if _SCANDAL.search(t): return "scandal"
    if _WX.search(_wx_hay(tw)) and c not in ("war/conflict", "political"): return "weather"
    if c != "war/conflict" and _BODY_FOUND.search(t): return "crime"   # Dec 3 2026 (Matt t442u): a body recovered / remains found is a Crime story, not #WorldAffairs
    if c in ("figures",):
        return "people"
    if c in ("gov", "government"):
        return "politics"
    if re.search(r"executive order|presidential (?:memorandum|action|proclamation)|white house|"
                 r"prime minister|secretary of (?:state|defense|defence|the treasury|homeland)|"
                 r"attorney general|first lady|signed into law|state department", t, re.I):
        return "politics"
    return _STORED.get(c, "other")

# ------------------------------------------------------------------ regions (display only)
REGIONS = [("na", "North America"), ("la", "Latin America"), ("eu", "Europe"), ("me", "Middle East"), ("af", "Africa"),
           ("as", "Asia"), ("oc", "Oceania"), ("sea", "Oceans & poles"), ("gl", "Global")]
_RC = {
 "na": "united states|u\\.s\\.|usa|america|canada|alaska|hawaii|mexico|greenland|bermuda|puerto rico|guam|" +
       "alabama|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|" +
       "massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|" +
       "ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming|" +
       "british columbia|alberta|ontario|quebec|manitoba|saskatchewan|nova scotia|yukon|nunavut|washington, d\\.?c|pentagon|white house|congress|fema|nws",
 "la": "guatemala|honduras|el salvador|nicaragua|costa rica|panama|cuba|haiti|dominican|jamaica|bahamas|barbados|trinidad|caribbean|antilles|martinique|guadeloupe|" +
       "colombia|venezuela|ecuador|peru|bolivia|chile|argentina|brazil|paraguay|uruguay|guyana|suriname|french guiana|latin america|south america|central america",
 "eu": "europe|european|united kingdom|\\buk\\b|britain|england|scotland|wales|ireland|france|germany|spain|portugal|italy|greece|netherlands|belgium|luxembourg|" +
       "switzerland|austria|denmark|norway|sweden|finland|iceland|poland|czech|slovakia|hungary|romania|bulgaria|serbia|croatia|bosnia|slovenia|albania|kosovo|" +
       "montenegro|macedonia|moldova|ukraine|belarus|russia|russian|lithuania|latvia|estonia|cyprus|malta|balkan|kyiv|moscow|crimea|nato",
 "me": "israel|gaza|west bank|palestin|lebanon|syria|iraq|iran|jordan|saudi|yemen|oman|qatar|bahrain|kuwait|emirates|uae|dubai|turkey|t\\u00fcrkiye|turkiye|" +
       "hormuz|red sea|houthi|hezbollah|hamas|tehran|middle east|persian gulf",
 "af": "africa|nigeria|niger|chad|sudan|south sudan|ethiopia|eritrea|somalia|kenya|uganda|tanzania|rwanda|burundi|congo|drc|angola|zambia|zimbabwe|malawi|mozambique|" +
       "madagascar|botswana|namibia|lesotho|eswatini|swaziland|egypt|libya|tunisia|algeria|morocco|mauritania|mali|burkina|senegal|gambia|guinea|sierra leone|liberia|" +
       "ivory coast|c\\u00f4te d|cote d|ghana|togo|benin|cameroon|gabon|central african|djibouti|sahel|comoros|mauritius|reunion|cabo verde|cape verde",
 "as": "china|chinese|japan|korea|taiwan|hong kong|mongolia|india|pakistan|afghanistan|bangladesh|nepal|bhutan|sri lanka|maldives|myanmar|burma|thailand|laos|" +
       "cambodia|vietnam|malaysia|singapore|indonesia|philippines|brunei|timor|kazakhstan|kyrgyzstan|tajikistan|turkmenistan|uzbekistan|azerbaijan|armenia|" +
       "georgia \\(country\\)|kuril|ryukyu|izu islands|honshu|hokkaido|kyushu|sumatra|java|sulawesi|mindanao|luzon|borneo|beijing|asia",
 "oc": "papua new guinea|australia|new zealand|papua|fiji|tonga|samoa|vanuatu|solomon|kermadec|new caledonia|micronesia|marshall islands|kiribati|tuvalu|nauru|palau|" +
       "tasmania|queensland|victoria|new south wales|oceania|pacific islands",
 "sea": "ridge|rise|ocean|sea\\b|atlantic|pacific|indian ocean|arctic|antarctic|south sandwich|south georgia|drake passage|scotia|offshore|tristan da cunha|bouvet|" +
        "macquarie|easter island|galapagos",
 "gl": "global|worldwide|earth\\)|software|internet|international",
}
_RCX = [(k, re.compile(r"(?:%s)" % v, re.I)) for k, v in _RC.items()]

def _reg_ll(lat, lon):
    try: la = float(lat); lo = float(lon)
    except (TypeError, ValueError): return None
    if la < -60 or la > 75: return "sea" if la < -60 else ("na" if -170 < lo < -10 else "eu")
    if -170 <= lo <= -50 and la >= 15: return "na"
    if -120 <= lo <= -30 and la < 15: return "la"
    if -25 <= lo <= 45 and 35 <= la <= 72: return "eu"
    if 25 <= lo <= 63 and 12 <= la < 42: return "me"
    if -20 <= lo <= 52 and -36 <= la < 37: return "af"
    if 60 <= lo <= 150 and -11 <= la <= 75: return "as"
    if 110 <= lo <= 180 and -50 <= la < -11 or lo >= 150 and la < 0: return "oc"
    return "sea"

def _best(txt, skip=()):
    """Region whose pattern matches the longest stretch of txt (so "Papua New Guinea" beats "Guinea").
    Dec 2 2026 (CD-26): pure in (txt, skip); the same headlines/places are re-scanned on every warm page build."""
    try:
        return _best_c(txt, tuple(skip))
    except TypeError:
        return _best_raw(txt, skip)
def _best_raw(txt, skip=()):
    best, bl = None, 0
    for k, rx in _RCX:
        if k in skip: continue
        for m in rx.finditer(txt):
            if len(m.group(0)) > bl: best, bl = k, len(m.group(0))
    return best

import functools as _ft
_best_c = _ft.lru_cache(maxsize=8192)(lambda txt, skip: _best_raw(txt, skip))

def region_key(loc, title, lat=None, lon=None):
    txt = f"{loc or ''}"
    k = _best(txt, ("sea",)) if txt else None   # the stored place text first: it names the country/area the scanner resolved
    if k: return k
    r = _reg_ll(lat, lon)
    if r: return r
    k = _best(txt) if txt else None
    if k: return k
    t = _PERSON_NAME.sub(" ", title or "")          # "Jordan Collins sentenced" is a person, not the Middle East
    return _best(t, ("sea", "gl")) or "gl"

_PERSON_NAME = re.compile(r"\bJordan\s+(?!Valley\b|River\b|Rift\b|Armed\b|Army\b|Hashemite\b|Times\b|Media\b|Border\b|Crisis\b)[A-Z][a-z]{2,}\b|\b(?<!Republic of )(?<!the )[A-Z][a-z]{2,}\s+Jordan\b(?!\s*(?:Valley|River))|\bChad\s+[A-Z][a-z]{2,}\b")

# ------------------------------------------------------------------ text
_EMO = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")
def _clean(s): return re.sub(r"\s{2,}", " ", _EMO.sub("", str(s or ""))).strip()

def headline(t):
    """Complete display headline for a Wire row. Does not cut with an ellipsis."""
    try:
        import theme; h = theme._headline(t or "", limit=0)
    except Exception: h = _clean(t)
    return (h or _clean(t)).strip()

def _brief(b):
    b = b or ""; out = {}
    try:
        import wire_qa_gate as _QG
        b = _QG.strip_boilerplate(b)
    except Exception:
        pass
    for k in ("WHAT", "WHERE", "WHEN", "CONFIDENCE", "VERIFY"):
        m = re.search(k + r":\s*(.+?)(?=\s+(?:WHAT|WHERE|WHEN|CONFIDENCE|VERIFY):|$)", b, re.S)
        if m: out[k.lower()] = m.group(1).strip()
    if not out and b.strip(): out["what"] = b.strip()
    return out

def _sent(s, n):
    try:
        import wire_qa_gate as _QG
        s = _QG.strip_boilerplate(s)     # Dec 3 2026: "(Picture: AFP/Getty Images)", "... Continued Source"
    except Exception:
        pass
    s = re.sub(r"\[[^\]]*\]", "", _clean(s)).strip()
    try:   # Dec 4 2026 (Matt t527u/t528u): no "ROCHESTER, N.Y., Dec. 4, 2026 /PRNewswire/ --" in display text, and never a cut-off sentence
        import press_release as _PR
        s = _PR.strip_dateline(s)
        if _PR.is_cut(s):
            s = _PR.complete(s) or s
        if len(s) > n:
            ss = _PR.sentences(s)
            if ss and len(ss[0]) >= 40 and len(ss[0]) <= int(n * 2.2) and len(ss[0]) > n:
                return ss[0]
            if ss and len(ss[0]) >= 40 and len(ss[0]) <= n:
                out = ""
                for x in ss:
                    if len(out) + len(x) + 1 > n and out: break
                    out = (out + " " + x).strip()
                return out
    except Exception:
        pass
    if len(s) <= n: return s
    m = re.match(r"^(.{40,%d}?[.!?])(\s|$)" % n, s)
    return m.group(1) if m else s[:n].rsplit(" ", 1)[0].rstrip(",;:-— ") + "…"

_N = lambda x: set(re.sub(r"[^a-z0-9]+", " ", (x or "").lower()).split())

def _links(js):
    out = []
    for x in _j(js, []):
        u = (x or {}).get("url") or ""
        if re.match(r"^https?://", u): out.append({"s": _clean(x.get("source"))[:60], "u": u[:500]})
        if len(out) >= 5: break
    return out

# ------------------------------------------------------------------ speed layer (Nov 25 2026, Matt: Wire list under 1 s)
# The request path never opens a story_writer connection, takes SW._LK, or computes hashtags. One daemon thread
# ("bn-wire-warm") reads story_writer's tables with ONE read-only connection every few seconds (briefs, needs_paid,
# ready.tags), keeps the public gate and the per-row Post-on-X URL in memory, and rebuilds the pages people ask for.
# #243 did that work per row under the global lock and the list hung on "database is locked".
_TL = threading.local()
_SNAP = {}; _SNAP_LK = threading.Lock(); _SNAP_TTL = 4.0
_XC = {}; _XC_MAX = 4000; _XC_TTL = 900.0      # cid -> (sig, xu, built_at); rows with fewer than 5 tags are cached too
_PC = {"t": {}, "v": {}}; _PC_TTL = 3.0; _PC_LK = threading.Lock()
_PA = {}                                         # page key -> (args, last_requested)
_FRESH = {"t": 0.0}
_PC_HARD = 90.0                                  # never block a visitor on a rebuild when a copy this young exists and the warmer is alive
_PC_STALE = 20.0                                 # a cached page may be served this long while the warmer rebuilds it
_WARM = {"thread": None, "rows_at": 0.0, "cursor": 0, "baked": {}, "err": ""}
_WARM_LK = threading.Lock()

def _sw():
    try:
        import story_writer as SW
        return SW
    except Exception:
        return None

def _warm_alive():
    t = _WARM["thread"]
    return bool(t and t.is_alive())

_BRIEF_SQL = ("SELECT cid, alias_of, "
              "CASE WHEN json_valid(note) AND json_type(note)='object' THEN 1 ELSE 0 END, "
              "CASE WHEN json_valid(note) AND json_type(note)='object' THEN json_extract(note,'$.file') END, "
              "CASE WHEN json_valid(note) AND json_type(note)='object' THEN json_extract(note,'$.writer.model') END, "
              "CASE WHEN json_valid(note) AND json_type(note)='object' THEN json_extract(note,'$.headline') END FROM briefs")

def _snap_load():
    """One read-only connection, three SELECTs. Raises on a busy database; the caller keeps the previous snapshot."""
    SW = _sw()
    if SW is None:
        return None
    p = SW.cfg()["db"]
    brief, np, ready, headlines = {}, set(), {}, {}
    if os.path.exists(p):
        k = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=4)
        try:
            for cid, alias, isd, f, m, hl in k.execute(_BRIEF_SQL):
                brief[cid] = (alias, isd, f, m)
                if hl:
                    headlines[cid] = str(hl)
            for q, sink in (("SELECT cid FROM needs_paid", "np"), ("SELECT cid, tags FROM ready", "ready")):
                try:
                    rows = k.execute(q).fetchall()
                except sqlite3.OperationalError as ex:
                    if "no such table" in str(ex):
                        continue
                    raise
                if sink == "np":
                    np = {r[0] for r in rows}
                else:
                    ready = {r[0]: r[1] for r in rows}
        finally:
            k.close()
    return {"t": time.time(), "gate_on": bool(SW.gate_on()), "np": np, "brief": brief, "ready": ready, "headlines": headlines, "maps": SW._desk_maps()}

def _snap_refresh(block):
    if not _SNAP_LK.acquire(blocking=block):
        return _SNAP.get("s")
    try:
        try:
            s = _snap_load()
        except Exception as ex:
            s = None
            _SNAP["err"] = str(ex)[:120]
        if s is not None:
            _SNAP["s"] = s
        return _SNAP.get("s")
    finally:
        _SNAP_LK.release()

def _snap():
    s = _SNAP.get("s")
    if s is not None:
        age = time.time() - s["t"]
        if age < _SNAP_TTL or (_warm_alive() and age < 20):
            return s
    return _snap_refresh(block=s is None)

def _is_template(f, m):
    return f == "story_writer_template" or m == "template"

def _gate_ok(cid):
    """story_writer.allow(cid, archive=False) evaluated against the in-memory snapshot (tests compare the two)."""
    s = _snap()
    if s is None:
        SW = _sw()
        try:
            return bool(SW.allow(cid, archive=False)) if SW else True
        except Exception:
            return True
    if not s["gate_on"]:
        return True
    notes_, alias, v3 = s["maps"]
    desk = bool(cid in v3 or cid in notes_ or (alias.get(cid) and alias.get(cid) in notes_))
    b = s["brief"].get(cid)
    note = None                                   # (is_template,) of the note story_writer.note_for would return
    if b is not None:
        a, isd, f, m = b
        if a:
            d = v3.get(a) or notes_.get(a) or notes_.get(alias.get(a) or "")
            if isinstance(d, dict):
                note = (_is_template(d.get("file"), (d.get("writer") or {}).get("model")),)
            else:
                b2 = s["brief"].get(a)
                if b2 and not b2[0] and b2[1]:
                    note = (_is_template(b2[2], b2[3]),)
        elif isd:
            note = (_is_template(f, m),)
    paid = desk or (note is not None and not note[0])
    if cid in s["np"] and not paid:
        return False
    return bool(desk or note is not None)

_SOCJ = {}      # cid -> (signature, junk?) so the regex gate runs once per row version

def _social_junk(r):
    """True when a row whose sources are all Bluesky/Mastodon fails the strict social gate (wire_social). Soft hide only: the
    row stays in the database, and it shows again if a non-social source corroborates it (then it is no longer social-only)."""
    try:
        import wire_social as WS
        keys = r.keys()
        lk = r["links"] if "links" in keys else None
        if not lk or ("luesky" not in str(lk) and "astodon" not in str(lk)):
            return False
        cid = r["id"] if "id" in keys else r["cluster_id"]
        title = r["title"] if "title" in keys else ""
        sig = (title, lk, r["category"] if "category" in keys else "", WS._mode())
        e = _SOCJ.get(cid)
        if e is not None and e[0] == sig:
            return e[1]
        raw_cat = r["category"] if "category" in keys else ""
        try:
            cat = cat_key(raw_cat, title, False)      # the category the Wire would show: OTHER is dropped for social rows
        except Exception:
            cat = raw_cat
        junk = bool(WS.junk_row(title, cat if cat == "other" else raw_cat, lk))
        if len(_SOCJ) > 20000:
            _SOCJ.clear()
        _SOCJ[cid] = (sig, junk)
        return junk
    except Exception:
        try:
            return "luesky" in str(r["links"]) or "astodon" in str(r["links"])     # fail closed for social rows
        except Exception:
            return False

# ---- page-title and boilerplate junk (Nov 28 2026 6:35 PM ET, Matt: "TechSpot - Article", the Africa CDC whistleblowing policy page and
# rank-1 hotspot counts on the Wire). Display-side only: the scanner's score and rank are not touched and nothing is deleted; a live row
# that matches is simply not listed. Rows with real corroboration (3+ sources) or rank 5+ are never hidden by these rules.
_PJ_ARTICLE = re.compile(r"^[A-Za-z0-9][\w .&'+-]{1,40}\s[-\u2013\u2014|]\s(?:Article|Page|Home|Homepage|News|Press Release|Untitled)\b", re.I)
_PJ_POLICY = re.compile(r"(?:^|\b)(?:[\w'&-]+\s+){0,5}(?:policy|policies|terms (?:of use|and conditions|of service)|privacy (?:notice|statement)|cookie (?:notice|policy)|code of conduct|disclaimer|accessibility statement|about us|contact us|site map|careers?|vacanc(?:y|ies)|tenders?|call for (?:proposals|applications|expressions of interest))\.?\s*$", re.I)
_PJ_HOTSPOT = re.compile(r"^Satellite fire hotspots:\s*\d+\s+detections", re.I)
# Nov 29 2026 2:32 PM ET (Matt): the ticker led with "2026 Deaths Photo Gallery: Hollywood & Media Obituaries". Photo galleries, slideshows and
# year-in-review lists are not stories or death notices. Same rule for Wire rows and the pipeline ticker (both call _page_junk).
_PJ_GALLERY = re.compile(r"\b(?:photo|picture|image|video)s?\s+(?:gallery|galleries|slideshow|essay|roundup)\b|\bslide\s?shows?\b|"
                         r"^\W*(?:photos?|pictures?|gallery|slideshow)\s*[:|\-\u2013\u2014]|\bin\s+(?:pictures|photos)\b|"
                         r"\bdeaths?\s+(?:photo\s+)?gallery\b|\b20\d\d\s+(?:deaths|obituaries)\b.{0,40}\b(?:gallery|photos?|list|so far|remembered)\b|"
                         r"\bwho\s+(?:we|the world)\s+lost\s+in\s+20\d\d\b", re.I)

# Nov 29 2026 3:40 PM ET (Matt): "This Pocket Battery Recharges Your Phone 4 Times, and it's Only $38 for Cyber Monday" (CNET) sat on the Wire as CYBER.
# Shopping deals and product promos are not news. Signals: a consumer-sized price next to deal words, a sale event (Cyber Monday, Black Friday,
# Prime Day, gift guide, best buys, where to buy), or a deals/shopping path in the link. Markets and money-news words and news-about-the-sale words
# (record spending, Adobe, a scam warning) are never deals. Same rule for Wire rows and the ticker (both call _page_junk).
_DEAL_EVENT = re.compile(r"\b(?:cyber\s?monday|black\s?friday|prime\s?day|cyber\s?week|holiday deals?|gift guides?|best buys?|where to buy|early access sale)\b", re.I)
_DEAL_PRICE = re.compile(r"\$\s?\d{1,3}(?:,\d{3})?(?:\.\d{2})?(?![\d,]*\d)(?!\s*(?:million|billion|trillion|mn|bn|[mbk]\b))", re.I)
_DEAL_WORD = re.compile(r"\b(?:deals?|discount\w*|coupons?|promo(?:tion)? codes?|on sale|for sale|sale price|price cuts?|price drops?|slashed|lowest price|all-time low|bargains?|steals?|markdowns?|"
                        r"only \$|save \$?\d|saves? (?:up to )?\$?\d|\d+% off|\$\s?\d[\d,.]* off|(?:so|this|that|too) cheap|ends? (?:today|tonight|soon))", re.I)
_DEAL_NEWS = re.compile(r"\b(?:record|spend(?:ing)?|spent|billions?|millions?|adobe|nrf|forecast\w*|survey|analysts?|retail sales|online sales|scam\w*|fraud\w*|phishing|warn\w*|breach\w*|hack\w*|ransomware|"
                        r"injur\w*|killed|kills?|shot|shooting|stamped\w*|crush\w*|arrest\w*|stabb\w*|dead\b|police|strikes?|striking|walkouts?|oil|crude|brent|wti|gold|silver|bitcoin|crypto|stocks?|shares|barrels?|futures|treasur\w*|yields?|gas prices?|gasoline|mortgage|inflation|tariffs?|fed\b|rates?)\b", re.I)
_DEAL_URL = re.compile(r"/(?:deals?|shopping|coupons?|gift-guides?|buying-guides?|product-reviews?)/|[-/](?:cyber-monday|black-friday|prime-day)[-/]|/best-[\w-]*(?:deals?|buys)[-/]?", re.I)
_DEAL_URL_NEWS = re.compile(r"reuters\.com|ft\.com|bloomberg\.com|wsj\.com|cnbc\.com|marketwatch\.com|apnews\.com|/markets?/|/business/deals", re.I)

def _deal_junk(title, links):
    """True for a shopping deal or product promo (see above). links is the raw links JSON text (may be empty)."""
    t = title or ""
    if _DEAL_NEWS.search(t) and not _DEAL_EVENT.search(t) and not _DEAL_PRICE.search(t):
        return False
    if _DEAL_EVENT.search(t):
        return not _DEAL_NEWS.search(t)
    if _DEAL_PRICE.search(t) and _DEAL_WORD.search(t):
        return not _DEAL_NEWS.search(t)
    if links:
        ls = str(links)
        if _DEAL_URL.search(ls) and not _DEAL_URL_NEWS.search(ls) and (_DEAL_PRICE.search(t) or _DEAL_WORD.search(t) or _DEAL_EVENT.search(t) or "/shopping/" in ls):
            return not _DEAL_NEWS.search(t)
    return False

# ---- Nov 29 2026 3:45 PM ET rework (Matt: "rework the whole thing"): more non-news, routine alerts demoted, readable alert titles.
# Display only (rank < 5 and fewer than 3 sources unless noted): sports metaphors ("coup", "sanctions"), how-tos, listicles, reviews, first-person
# columns, software release notes, picture-of-the-day, place-only titles, live-stream clickbait, raw social artefacts, routine NEO passes,
# science/health features filed under Other. Real incidents (killed, crash, arrested ...) are never matched by the sports rule.
_PJ_LITERAL = re.compile(r"\b(killed|kills|dead|dies|died|death|deaths|injur\w*|shot|shooting|stabb\w*|arrest\w*|crash\w*|collapse[sd]?|stampede|hospitali[sz]ed)\b", re.I)
_PJ_SPORT = re.compile(r"\b(NFL|NBA|MLB|NHL|MLS|Premier League|Champions League|La Liga|FIFA|UEFA|quarterback|touchdown|playoffs?|Steelers|Packers|Cowboys|Patriots|Lakers|Arsenal|Chelsea|Liverpool|"
                       r"Man(?:chester)? (?:City|United|Utd)|Arteta|Guardiola|Klopp|Mourinho|Aaron Rodgers|Mike McCarthy|head coach|transfer window)\b")
_PJ_NONNEWS = re.compile("|".join([
    r"^\W*(?:how to|why you should|what to know|here'?s (?:why|how|what)|everything you need to know|opinion|editorial|explainer|explained)\b\s*[:\-\u2013\u2014,]?\s",
    r"^\W*(?:the\s+)?\d{1,2}\s+(?:best|ways|things|tips|reasons|signs|mistakes|facts|must)\b",
    r"^\W*review\s*[:\-\u2013\u2014]|[\-\u2013\u2014|]\s*(?:review|hands-on|unboxing)\s*$|\b(?:buying guide|hands-on review|unboxing)\b",
    r"^\W*(?:my|why i|how i)\s",
    r"^\W*(?:the\s+)?best\s+[\w &'-]{2,40}\s+(?:of|for|in|to buy)\s+(?:20\d\d|the year|now|\w+ 20\d\d)\b|,\s*reviewed\s*$|\btested and reviewed\b",
    r"\b[A-Z][\w.-]+\s+v?\d+(?:\.\d+){1,3}\s+(?:&\s+[\w.-]+\s+v?\d+(?:\.\d+){1,3}\s+)?releas(?:e|ed)\b|\bHoliday Hack Challenge\b",
    r"^\W*APOD\b",
    r"^\d+\s+(?:miles|km)\s+[NSEW]{1,3}\s+of\s+[\w ,.'-]+$",
    r"^\W*\[LIVE\]|\bBREAKING News LIVE\b",
    r"^RE:\s+https?:|^\W*https?://",
    r"\bninjasignal\b|#(?:videogames|gaming)\b",
    r"^Asteroid\s+[\w ]+\s+passes within [\d.]+ lunar distances",
    r"\bcyber(?:punk|board)\b",
]), re.I)
_PJ_FEATURE = re.compile(r"\b(scientists?|researchers?|new study|study (?:finds|shows|suggests)|may (?:not )?have|new research)\b", re.I)

_MINOR_NWS = re.compile(r"^(?:Small Craft Advisory|Special Marine Warning|Marine Weather Statement|Wind Advisory|Lake Wind Advisory|Brisk Wind Advisory|Dense Fog Advisory|Fog Advisory|Freezing Fog Advisory|"
                        r"Frost Advisory|Freeze Warning|Freeze Watch|Beach Hazards Statement|Rip Current Statement|High Surf Advisory|Coastal Flood Advisory|Flood Advisory|Winter Weather Advisory|"
                        r"Heat Advisory|Hydrologic Outlook|Special Weather Statement|Air Quality Alert|Dust Advisory|Gale Warning|Lake Effect Snow Advisory|Wind Chill Advisory|Low Water Advisory|Ashfall Advisory)\b(?:.* issued\b| for )", re.I)
_MINOR_FAA = re.compile(r"^FAA (?:Ground stop|Ground delay(?: program)?|Arrival delay|Departure delay|Delay)\b", re.I)
_MINOR_YELLOW = re.compile(r"\byellow\b[\w ,-]{0,40}\b(?:warning|level)\b|,\s*yellow level\b|\bTropical Weather Outlook\b", re.I)

def _alert_minor(title):
    """Routine alerts that should not crowd the Wire: marine/small-craft/wind advisories, single-airport FAA volume stops, yellow-level warnings."""
    t = title or ""
    return bool(_MINOR_NWS.search(t) or _MINOR_FAA.search(t) or _MINOR_YELLOW.search(t))

_MON = {"January": "Jan", "February": "Feb", "March": "Mar", "April": "Apr", "May": "May", "June": "Jun", "July": "Jul", "August": "Aug",
        "September": "Sep", "October": "Oct", "November": "Nov", "December": "Dec"}
_NWS_T = re.compile(r"^(?P<ev>[A-Z][A-Za-z' /&-]{3,60}?) issued (?P<d0>[A-Z][a-z]+ \d{1,2}) at (?P<t0>\d{1,2}:\d{2}\s?[AP]M) (?P<z0>[A-Z]{2,4})"
                    r"(?: until (?P<d1>[A-Z][a-z]+ \d{1,2}) at (?P<t1>\d{1,2}:\d{2}\s?[AP]M) (?P<z1>[A-Z]{2,4}))? by NWS (?P<off>.+?)\s*$")
_FAA_T = re.compile(r"^FAA (?P<kind>Ground stop|Ground delay program|Ground delay|Arrival delay|Departure delay|Delay|Closure|Airport closure)\s*:?\s*(?P<code>[A-Z0-9]{3,4})\s*(?:\((?P<why>[^)]*)\))?\s*$", re.I)
_MA_T = re.compile(r"^(?P<cty>[^:]{2,40}): (?P<lvl>Yellow|Orange|Red) (?P<ev>[\w /-]+?) warning, (?P<n>\d+) areas? \((?P<areas>.+?)\)(?: - MeteoAlarm)?\s*$", re.I)
_NAT_T = re.compile(r"^(?P<lvl>Yellow|Orange|Red) (?P<ev>[\w /-]+?) Warning issued for (?P<cty>[^-]+?) - (?P<a>.+)$", re.I)
_NO_T = re.compile(r"^(?P<ev>[A-Za-z ]{3,30}), (?P<lvl>yellow|orange|red) level, (?P<a>.+?), (?P<t0>\d{4}-\d\d-\d\dT[\d:]+\+00:00), (?P<t1>\d{4}-\d\d-\d\dT[\d:]+\+00:00)$")
_MS_T = re.compile(r"^(?P<ev>[A-Za-z ]{3,40}) Warning - (?P<lvl>Orange|Red)\s*$", re.I)
_AIRPORTS = {"JFK": "New York JFK", "LGA": "New York LaGuardia", "EWR": "Newark", "BOS": "Boston Logan", "ORD": "Chicago O'Hare", "MDW": "Chicago Midway", "ATL": "Atlanta",
             "DFW": "Dallas/Fort Worth", "DAL": "Dallas Love Field", "IAH": "Houston Bush", "HOU": "Houston Hobby", "AUS": "Austin", "DEN": "Denver", "LAX": "Los Angeles",
             "SFO": "San Francisco", "SJC": "San Jose", "SEA": "Seattle-Tacoma", "PDX": "Portland", "PHX": "Phoenix", "LAS": "Las Vegas", "MIA": "Miami", "FLL": "Fort Lauderdale",
             "MCO": "Orlando", "TPA": "Tampa", "PBI": "Palm Beach", "DJT": "Palm Beach (Trump International)", "CLT": "Charlotte", "DCA": "Washington Reagan", "IAD": "Washington Dulles",
             "BWI": "Baltimore/Washington", "PHL": "Philadelphia", "DTW": "Detroit", "MSP": "Minneapolis-St. Paul", "SLC": "Salt Lake City", "SAN": "San Diego", "STL": "St. Louis",
             "MSY": "New Orleans", "BNA": "Nashville", "RDU": "Raleigh-Durham", "HNL": "Honolulu", "ANC": "Anchorage", "SAT": "San Antonio", "PIT": "Pittsburgh", "CLE": "Cleveland",
             "CVG": "Cincinnati", "MCI": "Kansas City", "IND": "Indianapolis", "CMH": "Columbus", "OAK": "Oakland", "SMF": "Sacramento", "SNA": "Orange County", "BUR": "Burbank"}
_FAA_WHY = {"airport volume": "heavy traffic volume", "volume": "heavy traffic volume", "wind": "high winds", "weather": "weather", "thunderstorms": "thunderstorms", "low ceilings": "low cloud ceilings",
            "equipment": "an equipment outage", "runway": "a runway issue", "staffing": "staffing", "fog": "fog", "snow": "snow", "ice": "ice"}

def _mon_d(s):
    m = re.match(r"([A-Z][a-z]+) (\d{1,2})$", s or "")
    return f"{_MON.get(m.group(1), m.group(1)[:3])} {m.group(2)}" if m else (s or "")

def _iso_mon_d(s):
    try:
        return datetime.fromisoformat(s).strftime("%b %-d")
    except Exception:
        return ""

def _areas_phrase(location):
    loc = (location or "").strip()
    parts = [p.strip() for p in re.split(r";\s*", loc) if p.strip()]
    truncated = len(loc) >= 198
    if truncated and len(parts) > 1:
        parts = parts[:-1]
    if not parts:
        return ""
    shown = parts[:3]
    more = len(parts) - len(shown)
    if more > 0:
        return ", ".join(shown) + f" and {more} more area" + ("s" if more != 1 else "")
    txt = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]
    if truncated:
        txt += " and nearby areas"
    return txt

def _alert_rewrite(title, location=""):
    """(headline, sub line, long text) for an NWS/FAA/MeteoAlarm-style alert title, else None. Complete sentences, no ellipsis, nothing invented."""
    t = " ".join((title or "").split())
    m = _NWS_T.match(t)
    if m:
        off = m.group("off"); st = off.split()[-1] if re.match(r".* [A-Z]{2}$", off) else ""
        city = off[:-3].strip() if st else off
        areas = _areas_phrase(location)
        if areas and st and not re.search(r"\b[A-Z]{2}\b", areas):
            areas += ", " + st
        where = areas or (f"the {city}, {st} area" if st else f"the {city} area")
        tail = ""
        if m.group("d1"):
            tail = (f" until {m.group('t1').replace(' ', '')} {m.group('z1')}" if m.group("d1") == m.group("d0") else f" through {_mon_d(m.group('d1'))}")
        ev = m.group("ev")
        head = f"{ev} for {where}{tail}"
        sub = f"National Weather Service {city}" + (f", {st}" if st else "")
        long = (f"Issued {_mon_d(m.group('d0'))} at {m.group('t0').replace(' ', '')} {m.group('z0')} by the National Weather Service in {city}" + (f", {st}" if st else "") + "."
                + (f" In effect until {_mon_d(m.group('d1'))} at {m.group('t1').replace(' ', '')} {m.group('z1')}." if m.group("d1") else ""))
        return head, sub, long
    m = _FAA_T.match(t)
    if m:
        code = m.group("code").upper(); name = _AIRPORTS.get(code)
        kind = m.group("kind").lower().replace("ground delay program", "ground delay program")
        why = (m.group("why") or "").strip().lower(); why = _FAA_WHY.get(why, why)
        place = f"{name} ({code})" if name and name != code else code
        head = f"FAA {kind} at {place} airport" + (f" due to {why}" if why else "")
        return head, "Federal Aviation Administration airport status", "Reported by the FAA national airspace system status feed."
    m = _MA_T.match(t)
    if m:
        a = m.group("areas"); a = re.sub(r"\s*\+(\d+) more$", lambda x: f", and {x.group(1)} more areas", a)
        parts = [p.strip() for p in a.split(", ") if p.strip()]
        if len(parts) > 1 and not re.search(r"more area", parts[-1]):
            a = ", ".join(parts[:-1]) + " and " + parts[-1]
        elif len(parts) > 1:
            a = ", ".join(parts[:-1]) + " " + parts[-1].replace("and ", "and ", 1) if parts[-1].startswith("and ") else a
        a = re.sub(r",\s+and (\d+ more areas?)$", r" and \1", a)
        cty = m.group("cty").strip()
        where = cty if a.strip().lower() == cty.lower() else f"{a}, {cty}"
        head = f"{m.group('lvl').capitalize()} {m.group('ev').lower()} warning for {where}"
        return head, f"MeteoAlarm \u00b7 {cty}", f"{m.group('lvl').capitalize()}-level {m.group('ev').lower()} warning from MeteoAlarm for {m.group('n')} area" + ("s" if m.group("n") != "1" else "") + f" in {cty}."
    m = _NAT_T.match(t)
    if m:
        a = m.group("a").strip(); cty = m.group("cty").strip()
        where = a if cty.lower() in a.lower() else f"{a}, {cty}"
        head = f"{m.group('lvl').capitalize()} {m.group('ev').lower()} warning for {where}"
        return head, f"National weather service \u00b7 {cty}", head + "."
    m = _NO_T.match(t)
    if m:
        end = _iso_mon_d(m.group("t1"))
        head = f"{m.group('lvl').capitalize()} {m.group('ev').lower()} warning for {m.group('a').strip()}, Norway" + (f" through {end}" if end else "")
        return head, "Norwegian Meteorological Institute", head + "."
    m = _MS_T.match(t)
    if m:
        loc = (location or "").strip() or "New Zealand"
        head = f"{m.group('lvl').capitalize()} {m.group('ev').lower()} warning for {loc}"
        return head, "MetService New Zealand", head + "."
    return None

# Dec 1 2026 (Matt t140u): GovInfo bill RSS and routine Federal Register clerical notices
# were flooding the top of /wire with metadata boilerplate, not news.
_GOVINFO_META = re.compile(
    r"Content Files\s+PDF\s+XML\s+TEXT|Descriptive Metadata\s+\(MODS\)|Preservation Metadata\s+\(PREMIS\)",
    re.I)
_FR_CLERICAL = re.compile(
    r"\bNotice of Meeting\b|\bNotice of Request Under Blanket Authorization\b",
    re.I)

def clerical_junk(title, body=""):
    """True for GovInfo metadata dumps and routine non-emergency FR meeting/blanket-authorization notices."""
    title = title or ""
    body = body or ""
    if _GOVINFO_META.search(title) or _GOVINFO_META.search(body):
        return True
    if _FR_CLERICAL.search(title):
        return True
    return False

def _row_brief(r):
    try:
        if hasattr(r, "keys") and "brief" in r.keys():
            return r["brief"] or ""
    except Exception:
        pass
    try:
        return r.get("brief") or r.get("s") or r.get("d") or ""
    except Exception:
        return ""

def _page_junk(r):
    try:
        title = (r["title"] or "").strip()
        rank = r["rank"]; rank = 0 if rank is None else int(rank)
        n = int(r["n_items"] or 1) if "n_items" in r.keys() else 1
    except Exception:
        return False
    if clerical_junk(title, _row_brief(r)):
        return True
    if rank < 5 and title and _alert_minor(title):
        return True                      # routine alerts are demoted off the Wire at any source count (still stored, still on their story page)
    if rank < 5 and (title.startswith("RE: http") or re.match(r"^\s*#\w+\s+#\w+", title)):
        return True                      # a mastodon reply stub / a bare hashtag run is not a headline, whatever the source count
    if rank >= 5 or n >= 3 or not title:
        return False
    try:
        if _PJ_NONNEWS.search(title):
            return True
        if _PJ_SPORT.search(title) and not _PJ_LITERAL.search(title):
            return True
        cat = (r["category"] if "category" in r.keys() else "") or ""
        if rank <= 2 and cat.lower() in ("", "other") and _PJ_FEATURE.search(title) and not _PJ_LITERAL.search(title):
            return True
    except Exception:
        pass
    if _PJ_ARTICLE.search(title):
        return True
    if _PJ_GALLERY.search(title):
        return True
    try:
        if _deal_junk(title, r["links"] if "links" in r.keys() else None):
            return True
    except Exception:
        pass
    if rank <= 2 and _PJ_POLICY.search(title) and len(title) <= 90:
        return True
    if rank <= 2 and _PJ_HOTSPOT.search(title):
        return True
    return False

_SXH = {}
# Dec 5 2026 (CD-111 v2): "political" and "ufo/uap" are no longer exempt - the Dec 5 audit found letters, opinion, questions and ceremony items leaking through those two beats.
_SXH_DEDICATED = ("obituary", "patent", "patents", "financial", "space weather", "spiritual/religious", "people")

def _strict_hide(r):
    """True when wire_strict says the row is off-topic for its category (read-time twin of the ingest gate, so scanner rows
    and older hub rows are covered on /wire, the map and X). Official agency feeds and dedicated beat feeds are exempt. Cached per row."""
    try:
        import wire_strict as WSX
        if not WSX.on():
            return False
        keys = r.keys()
        title = (r["title"] if "title" in keys else "") or ""
        raw_cat = ((r["category"] if "category" in keys else "") or "")
        if raw_cat.lower() in _SXH_DEDICATED:
            return False
        lk = r["links"] if "links" in keys else None
        rank = r["rank"] if "rank" in keys else 0
        cid = r["id"] if "id" in keys else r["cluster_id"]
        try:   # a non-English headline is judged on its English translation (the Wire holds it until that exists); no translation yet -> not judged here
            import wire_translate as _WTRX
            if not WSX.is_english(title):
                tr = _WTRX.cached("en", title)
                if not tr or not tr[0] or not WSX.is_english(tr[0]):
                    return False
                title = tr[0]
        except Exception:
            pass
        sig = (title, raw_cat, str(lk)[:600], rank)
        e = _SXH.get(cid)
        if e is not None and e[0] == sig:
            return e[1]
        ls = _links(lk)
        srcs = [l["s"] for l in ls if l["s"]]
        hosts = []
        for l in ls:
            m = re.match(r"^https?://([^/]+)", l["u"])
            if m:
                hosts.append(m.group(1).lower())
        k = _cat_key_base(raw_cat, title, False)
        ok, _nk, _why = WSX.verdict(title, "", k, int(rank or 0), srcs, hosts)
        if ok:   # the headline gate may rebuild a thin headline at serve time ("<source> publishes <label>, <place>"): judge the text that is actually served
            try:
                h2 = _gate_h(title, k, (r["location"] if "location" in keys else "") or "", srcs[0] if srcs else "", "")
                if h2 and h2 != title:
                    ok, _nk, _why = WSX.verdict(h2, "", k, int(rank or 0), srcs, hosts)
            except Exception:
                pass
        hide = not ok
        if len(_SXH) > 30000:
            _SXH.clear()
        _SXH[cid] = (sig, hide)
        return hide
    except Exception:
        return False


def _public_row(r, archive, strict=True):
    """Live clusters are held until story_writer has a write-up, tags and card. Archive items stay visible.
    strict (every public path): the item must also have passed the pre-publish validator (wire_check) with its photo card built.
    strict=False is only for the warm thread, which prepares held rows (tags, card, verdict)."""
    if archive:
        return True
    try:
        import wire_block as WB
        if WB.row_blocked(r):
            return False
    except Exception:
        pass
    if _social_junk(r):       # Nov 27 2026 (Matt): Bluesky-only rows reach the Wire only when they clearly report a concrete event
        return False
    if _page_junk(r):         # Nov 28 2026 (COS-75): generic page titles, policy pages, rank-1 hotspot counts
        return False
    if _strict_hide(r):       # Dec 5 2026 (CD-111, Matt): off-topic stories and false category tags never reach /wire, the map or X
        return False
    if strict and _QAH:
        cid0 = r["id"] if "id" in r.keys() else r["cluster_id"]
        if cid0 in _QAH:          # held by the box's post-publish QA sweep (wire_qa.py)
            return False
    if strict and _v_on() and not _V_STATS.get("degraded") and not _hub_row(r):
        cid = r["id"] if "id" in r.keys() else r["cluster_id"]
        e = _VR.get(cid)
        if e is None:
            # rows first seen before the validator window keep the previous gate (with the stateless category fix), so
            # category history still pages back; every newer row must have a passing verdict
            fs = r["fs"] if "fs" in r.keys() else None
            if not fs or fs >= _v_cutoff():
                return False
        elif not e["ok"]:
            return False
    try:
        import story_display as _SD
        if _SD.is_roundup(r["title"] if "title" in r.keys() else ""):
            return False
    except Exception:
        pass
    if _hub_row(r):
        return True       # Nov 30 2026: cloud hub stories carry their own source summary and link; no paid write-up/photo gate
    try:
        return _gate_ok(r["id"] if "id" in r.keys() else r["cluster_id"])
    except Exception:
        return True

# ---- post-publish QA holds (Matt 11:18 PM ET): the box's independent QA sweep sends holds through the signed
# /internal/wire/qa endpoint (render_app). The box re-sends its whole hold list every run, so a restart loses them for at
# most one sweep; they are also kept in the state dir for restarts of the same instance.
_QAH = {}
_QAH_FILE = os.path.join(os.environ.get("BN_STATE_DIR", "/tmp/bn_state"), "wire_qa_holds.json")
try:
    _QAH.update(json.load(open(_QAH_FILE)))
except Exception:
    pass

def qa_endpoint(d):
    """{"holds": {cid: reason}, "replace": bool, "info": [cid, ...]} -> held count + read-only photo/card facts per cid."""
    out = {}
    holds = d.get("holds")
    if isinstance(holds, dict):
        clean = {str(k)[:40]: str(v)[:200] for k, v in list(holds.items())[:5000] if re.match(r"^[A-Za-z0-9_.:\-]{1,40}$", str(k))}
        if d.get("replace"):
            _QAH.clear()
        _QAH.update(clean)
        for k in d.get("release") or []:
            _QAH.pop(str(k), None)
        try:
            tmp = _QAH_FILE + ".tmp"
            with open(tmp, "w") as f:
                json.dump(_QAH, f)
            os.replace(tmp, _QAH_FILE)
        except Exception:
            pass
        with _PC_LK:
            for k in list(_PC["t"]):
                _PC["t"][k] = 0.0
    if d.get("validator_holds") or d.get("holds_list"):
        want = str(d.get("reason") or "").strip()
        rows = []
        for cid, e in list(_VR.items()):
            if e.get("ok"):
                continue
            why = list(e.get("why") or [])
            if want and not any(str(w) == want or str(w).startswith(want) for w in why):
                continue
            rows.append({"id": cid, "why": why, "h": (e.get("h") or "")[:300],
                         "k": e.get("k") or "", "loc": (e.get("loc") or "")[:120]})
        out["validator_hold_n"] = len(rows)
        out["validator_holds"] = rows[:800]
    info = {}
    for cid in (d.get("info") or [])[:300]:
        cid = str(cid)
        if not re.match(r"^[A-Za-z0-9_.:\-]{1,40}$", cid):
            continue
        try:
            import story_photo as SP
            c = SP.db_choice(cid) or {}
            row = SP._read(lambda k: k.execute("SELECT src FROM story_cards WHERE cid=?", (cid,)).fetchone())
            info[cid] = {"photo_src": c.get("src", ""), "caption": c.get("caption", ""), "label": c.get("label", ""),
                         "kind": c.get("kind", ""), "none": bool(c.get("none")), "card_src": (row[0] if row else "") or "",
                         "verdict": (_VR.get(cid) or {}).get("why")}
        except Exception as ex:
            info[cid] = {"error": str(ex)[:120]}
    out.update(held=len(_QAH), info=info)
    return out

def _tag_item(d):
    """Matt t288u: every Wire story carries >= 5 tags (location, subject, people, companies, viral SEO). $0, deterministic, memoized."""
    try:
        import wire_tags as _WG
        _WG.attach(d)
    except Exception:
        pass
    return d

def _tag_out(out):
    """Stamp tags on every item of an outgoing page (stored hub rows and cached pages included). No-op for items that already have them."""
    try:
        for it in (out.get("items") or ()) if isinstance(out, dict) else ():
            _tag_item(it)
    except Exception:
        pass
    return out

def _stored_tags(cid):
    raw = ((_SNAP.get("s") or {}).get("ready") or {}).get(cid)
    if not raw or raw in ("[]", "null"):
        return []
    try:
        v = json.loads(raw) if isinstance(raw, str) else raw
        return [("#" + str(t).lstrip("#")) for t in v if t] if isinstance(v, list) else []
    except Exception:
        return []

def _xu_build(r, rk, h, title, loc, links, what, dek, hid):
    import x_share
    item = {"cluster_id": r["id"], "title": title, "headline": h, "location": loc,
            "category": r["category"] or "", "brief": r["brief"] or "", "rank": rk,
            "watchlist": r["watchlist"] or 0, "hidden": hid, "links": links, "d": what or dek}
    stored = [t for t in _stored_tags(r["id"]) if not x_share._is_filler(t)]
    if _v_on():
        try:
            import wire_check as WC
            body = x_share.with_body(item)
            raw = stored[:5] if (len(stored) >= 5 and not hid) else x_share.hashtags(body)
            try:
                lt = x_share.location_tags(body)
            except Exception:
                lt = []
            # Prefer the longer of raw title vs display headline so category rescue and tag_ok see the full story.
            text = title if len(title or "") >= len(h or "") else (h or title or "")
            k = WC.category(cat_key(r["category"], title, False), text, what or dek)
            vt = WC.tags(raw, k, text, lt)
            if vt:   # 1-2 validated tags beat junk padding (rows outside the window publish without a verdict)
                # post exactly the validated tags: x_share.share_text re-runs finalize_tags, which pads with entity_fill
                # words (#Hicks, #Zealand, #Later) and replaced validated tags on about half the items
                xu, final = _vt_intent(x_share, body, vt)
            else:
                xu = x_share.intent_url(body); final = []
            # Trust WC.tags (already tag_ok + category fills). A second all(tag_ok) wipe used to
            # drop a valid 3-tag set to [] and leave the row stuck on a "tags" hold.
            _VT[r["id"]] = list(final)[:5] if len(final) >= 5 else list(final)[:5]
            return xu
        except Exception as ex:
            _WARM["err"] = f"vtags: {type(ex).__name__}: {ex}"[:160]
    if len(stored) >= 5 and not hid:
        return x_share.intent_url(x_share.with_body(item), tags=stored[:5])
    return x_share.intent_url(x_share.with_body(item))

def _plain_xu(cid, headline_text):
    """X compose URL with just the headline and the story link (no paid tag step)."""
    q = urllib.parse.quote
    return ("https://x.com/intent/post?text=" + q((headline_text or "")[:240], safe="") +
            "&url=" + q("https://blackout.network/wire/" + str(cid) + "?s=x", safe=""))

def _hub_xu(cid, headline_text, summary, cat_key, loc):
    """Hub row Post on X: headline + story link + 5 deterministic tags (hub_place.hashtags), headline trimmed to fit 280."""
    try:
        import wire_tags as _WG
        tags = _WG.build(headline_text or "", summary or "", cat_key or "", loc or "")   # Dec 2 2026 (Matt t288u): same tags the row shows
        return _WG.intent_url(cid, headline_text or "", tags)
    except Exception:
        return _plain_xu(cid, headline_text)

def _vt_intent(x_share, body, vt):
    """X intent URL with the validated tags (padded to 5). text + url + hashtags, one tap."""
    href, _h, tags = x_share.compose_intent(body, tags=list(vt)[:5])
    return href, tags

def _xu_for(r, rk, h, title, loc, links, what, dek, hid, compute):
    cid = r["id"]
    sig = hash((title, rk, loc, (r["brief"] or "")[:400], bool(hid)))
    e = _XC.get(cid)
    if e is not None and e[0] == sig:
        return e[1]
    if not compute:
        return ""
    xu = _xu_build(r, rk, h, title, loc, links, what, dek, hid)
    if len(_XC) >= _XC_MAX:
        for k in sorted(_XC, key=lambda k: _XC[k][2])[:_XC_MAX // 4]:
            _XC.pop(k, None)
    _XC[cid] = (sig, xu, time.time())
    return xu

def _note_headline(cid):
    """Stored template/desk headline, when the warmer has it in the snapshot."""
    s = _SNAP.get("s") or {}
    return (s.get("headlines") or {}).get(cid) or ""

def _display_headline(title, cid=None):
    """Cluster title, or a stored 4+ word source/lead headline when the title is thin."""
    h = headline(title)
    try:
        import wire_check as WC
        if not WC.thin_headline(h):
            return WC.headline(h)[0]
        alt = _note_headline(cid) if cid else ""
        if alt and not WC.thin_headline(alt):
            return WC.headline(alt)[0]
    except Exception:
        pass
    return h

_T_URL = re.compile(r"\b(?:https?://\s?|www\.)\S+|\b(?:youtu\.be|t\.co|bit\.ly|fascinating\.news)/\S*|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|news|co|uk|UK|io)/\S*", re.I)
_T_TAIL = re.compile(r"(?:\s+[#@][\w-]+)+\s*$")
_T_JUNK = re.compile(r"\s*(?:Source:\s*@\w+ on X\b.*|Original Post:.*|[\u2014-]\s*Grade any article at RUSH Newstream|IA: It'?s not clickbait(?: Users: It'?s not clickbait)?)\s*", re.I)

def _tidy_title(t):
    """Display-only clean-up of a social/aggregator headline: links, trailing #hashtags/@handles, 'Source: @x on X', a cut-off ellipsis. The stored title is untouched."""
    if not t: return t
    x = re.sub(r"^RE:\s+https?://\s?\S+\s+\d{10,}\s+", "", t)
    x = _T_JUNK.sub(" ", x)
    x = _T_URL.sub(" ", x)
    x = re.sub(r"\s+", " ", x).strip()
    x = _T_TAIL.sub("", x).strip(" -\u2013\u2014|:")
    if re.search(r"(?:\u2026|\.\.\.)\s*$", x):      # a headline cut mid-word by its source: end it at the last full sentence, or just drop the marker
        y = re.sub(r"(?:\u2026|\.\.\.)\s*$", "", x).rstrip()
        k = max(y.rfind(". "), y.rfind("! "), y.rfind("? "))
        x = (y[:k + 1] if k >= 40 else y).strip()
    return x if len(x) >= 12 and not x.startswith("#") else t

_DPL = {}
_DPQ = []
_DPQ_LK = threading.Lock()
_DPQ_T = {"t": None}

def _dp_worker():
    while True:
        job = None
        with _DPQ_LK:
            if _DPQ:
                job = _DPQ.pop(0)
        if job is None:
            time.sleep(1.0)
            continue
        cid, title, body, src = job
        try:
            import hub_place as _HP
            g = _HP.locate_headline_first(title or "", body, src or "") if str(cid).startswith("hl:") else _HP.locate(title or "", body, "", src or "")
        except Exception:
            g = None
        if len(_DPL) > 8000:
            _DPL.clear()
        _DPL[cid] = g
        time.sleep(0.01)          # yield to request threads

def _derived_place(cid, title, texts, src, d=None):
    """Place a story names (headline, dek, dateline, body) when its stored place is empty. Never computed on the request / pool-build path:
    a cache hit answers, a miss queues the story for one background thread (hub rows are also backfilled in the database at boot)."""
    k = str(cid)
    if k in _DPL:
        return _DPL[k]
    body = " ".join(str(x) for x in texts if x)[:2400]
    with _DPQ_LK:
        if len(_DPQ) < 5000 and not any(j[0] == k for j in _DPQ[-50:]):
            _DPQ.append((k, title, body, src))
        if _DPQ_T["t"] is None or not _DPQ_T["t"].is_alive():
            _DPQ_T["t"] = threading.Thread(target=_dp_worker, name="bn-wire-place", daemon=True)
            _DPQ_T["t"].start()
    return None

def _map_href(cid):
    """Same Heat Map deep link x7 posts: /map?story=<id>&s=x."""
    return "/map?story=%s&s=x" % urllib.parse.quote(str(cid), safe="-_")


def _has_map_loc(d):
    """Coordinates or a resolved Where (not empty, not 'Not listed')."""
    place = " ".join(str(d.get("loc") or "").split())
    if place and place.lower() != "not listed":
        return True
    try:
        la, lo = float(d.get("lat")), float(d.get("lon"))
    except (TypeError, ValueError):
        return False
    return abs(la) <= 90 and abs(lo) <= 180 and not (abs(la) < 0.01 and abs(lo) < 0.01)


def _gate_h(h, kind, loc, src, summary):
    """The shared headline gate (headline_gate.py): a headline that is only a place, a source, a bare alert label or a thin fragment is rebuilt into
    a full one; a good headline is returned untouched. Never trims, never drops."""
    try:
        import headline_gate as _HG
        return _HG.full_memo(h or "", kind or "", loc if loc and loc != "Not listed" else "", src or "", summary or "") or h
    except Exception:
        return h


def _item(r, archive, warm_budget=None, compute=None, apply_verdict=True):
    title = _tidy_title(_clean(r["title"])); h = _display_headline(title, r["id"] if "id" in r.keys() else None)
    alert = _alert_rewrite(title, r["location"] if r["location"] else "")      # Nov 29 2026: NWS/FAA/MeteoAlarm titles become readable, complete headlines
    if alert:
        h = alert[0]
    loc = _clean(r["location"])[:90] if r["location"] else ""
    links = _links(r["links"])
    fams = _j(r["families"], [])[:6]
    srcs = [s for s in (_j(r["sources"], []) if archive else []) if isinstance(s, str)][:4] or [l["s"] for l in links if l["s"]][:4]
    srcs = list(dict.fromkeys(srcs))
    try:
        import wire_block as WB
        srcs, links = WB.strip_sources(srcs, links)
        srcs = list(dict.fromkeys(srcs))[:4]
    except Exception:
        pass
    raw_src0 = srcs[0] if srcs else ""
    try:   # Dec 4 2026 (Matt t527u/t528u): a reader sees the outlet, never an internal feed label ("PR Newswire energy (patent filter)")
        import press_release as _PRo
        srcs = list(dict.fromkeys(_PRo.clean_outlet(x) for x in srcs))[:4]
        links = [dict(l, s=_PRo.clean_outlet(l.get("s"))) if isinstance(l, dict) and l.get("s") else l for l in links]
    except Exception:
        pass
    bp = _brief(r["brief"]) if not archive else {}
    what = _sent(bp.get("what") or "", 420)
    # one-line summary that adds something beyond the headline
    s = ""
    if what and len(_N(what) - _N(h)) >= 4: s = _sent(what, 150)
    if not s:
        bits = [loc] if loc and len(_N(loc) - _N(h)) >= 1 else []
        if srcs: bits.append("via " + ", ".join(srcs[:2]) + (f" +{len(srcs) - 2}" if len(srcs) > 2 else ""))
        s = " · ".join(bits)
    dek = what if what and what != s else ""
    if not dek and title != h and not alert: dek = _sent(title, 420)
    if alert:
        s = alert[1]
        dek = alert[2]
    try:
        import headline_clean as HC
        if s and HC.dek_duplicates_title(h, s):
            s = ""
        if dek and HC.dek_duplicates_title(h, dek):
            dek = ""
    except Exception:
        pass
    hq_drop = False
    try:
        import headline_quality as _HQ
        # Prefer the structured WHAT / dek over the short card line, so a caption
        # title can be rewritten from the real lead (t482u).
        lead = what or dek or s or ""
        t2, why = _HQ.apply(title, lead)
        if t2 is None:
            hq_drop = True
        elif t2 != title:
            title, h = t2, t2
    except Exception:
        pass
    h = _gate_h(h, cat_key(r["category"], title, archive), loc, raw_src0 or (srcs[0] if srcs else ""), what or dek or s)   # Dec 4 2026 (Matt): never a bare place/source/label
    rk = r["rank"]
    try: rk = int(rk) if rk is not None else None
    except (TypeError, ValueError): rk = None
    if rk is not None and rk > 6 and _NWS_WATCH_RX.search(str(r["title"] or "")): rk = 6   # Dec 4 2026 (t459u): NWS watches top out at 6
    t = r["t"]
    def _ll(v):
        try:
            return float(v) if v is not None and v != "" else None
        except (TypeError, ValueError):
            return None
    fs = r["fs"] if "fs" in r.keys() else None
    d = {"id": r["id"], "t": t, "h": h, "s": s, "d": dek, "k": cat_key(r["category"], title, archive),
            "g": region_key(loc, title, r["lat"], r["lon"]), "r": rk, "c": r["confidence"] or "", "loc": loc,
            "n": int(r["n_items"] or 0), "f": len(fams), "src": srcs, "l": links, "a": 1 if archive else 0,
            "w": r["watchlist"] or 0, "et": r["event_time"] if not archive else None,
            "do": 1 if ("dof" in r.keys() and r["dof"]) else 0,  # dated by day only: no time is shown
            "lat": _ll(r["lat"]), "lon": _ll(r["lon"]), "fs": fs,
            "u": (r["u"] if "u" in r.keys() else None)}
    if hq_drop:
        d["hq_drop"] = 1
    if archive:
        d["xu"] = ""          # the timeline shows no Post on X for archive rows
        _tag_item(d)           # Dec 2 2026 (Matt t288u): five tags minimum on every story, archive rows included
        d["ml"] = _map_href(d["id"]) if _has_map_loc(d) else ""
        d["h"] = _gate_h(d["h"], d["k"], d["loc"], raw_src0, what or dek or s)
        return d
    e = _VR.get(r["id"]) if apply_verdict else None
    if e is not None:          # validator corrections (category, headline, location) for the public row
        d["k"] = e["k"]; d["loc"] = e["loc"]; d["lat"] = e["lat"]; d["lon"] = e["lon"]
        # Keep a freshly repaired 4+ word headline over a stale thin verdict.
        try:
            import wire_check as WC
            if not WC.thin_headline(e.get("h") or "") or WC.thin_headline(h):
                d["h"] = e["h"]
        except Exception:
            d["h"] = e["h"]
        d["g"] = region_key(e["loc"], title, e["lat"], e["lon"])
    elif _v_on():
        d["k"] = _kfix(r["id"], d["k"], h, what or dek)
        # rows outside the validator window get the stateless fixes too: no dangling headline tail, no agency code as place
        try:
            import wire_check as WC
            d["h"] = WC.headline(d["h"])[0]
            nl, la, lo, note = WC.location(d["loc"], d["lat"], d["lon"])
            if note:
                d["loc"], d["lat"], d["lon"] = nl, la, lo
                d["g"] = region_key(nl, title, la, lo)
        except Exception:
            pass
    try:   # Dec 5 2026 (CD-111 v2, Matt): the validator / wire_check tag above can re-file a clear incident ("killed" -> conflict); the strict gate has the last word
        import wire_strict as _WSX2
        d["k"] = _WSX2.fix_key(d.get("h") or title, d["k"])
    except Exception:
        pass
    try:
        hid = False
        try:
            hid = bool(r["hidden"])
        except Exception:
            hid = False
        if (rk or 0) >= 5 and warm_budget is not None and warm_budget[0] > 0:
            try:
                import wire_check as WC
                if WC.story_cards_on():
                    import share_card; share_card.warm(str(r["id"]))
                    warm_budget[0] -= 1
            except Exception:
                pass
        go = _warming() if compute is None else compute
        if getattr(_TL, "pool_build", False):
            go = False          # pool build stays off the request-path tag budget; cached xu still attach
        if _hub_row(r):
            go = False          # hub rows: no paid X tags
        if _hub_row(r) and getattr(_TL, "fast_xu", False):
            d["xu"] = _plain_xu(r["id"], h or title)      # wire_depth's first pass: tags are added by its enrich pass
        elif _hub_row(r):   # Dec 1 2026 (Matt t95u-t101u): 5 free tags - location, topic, specifics - no paid tag step
            d["xu"] = _hub_xu(r["id"], h or title, what or dek, d["k"], d["loc"])
        else:
            d["xu"] = _xu_for(r, rk, h, title, loc, links, what, dek, hid, go)
        if not d["xu"] and _hub_row(r):   # Nov 30 2026 (Matt pt93u): hub rows still get a real X compose link (headline + story URL, no tags)
            d["xu"] = _plain_xu(r["id"], h or title)
    except Exception:
        d["xu"] = ""
    if d.get("loc") and d["loc"] != "Not listed" and _hub_row(r):
        # Dec 5 2026 (Matt t602u): a Chinese tunnel fire was tagged Winnipeg because the Winnipeg Free Press carried it. A stored place that is only
        # the outlet's own home market is re-checked against what the story says (cached, background thread, never on the request path).
        try:
            import hub_place as _HPH
            if _HPH.is_home_label(d["loc"], raw_src0):
                g_h = _derived_place("hl:" + str(r["id"]), title, [r["brief"] if "brief" in r.keys() else "", what, dek], raw_src0, d)
                if g_h and g_h.get("label") and g_h.get("how") not in ("source", "feed", "none", "global") and g_h["label"] != d["loc"]:
                    d["loc"] = g_h["label"]
                    d["lat"], d["lon"] = g_h.get("lat"), g_h.get("lon")
                    d["g"] = region_key(d["loc"], title, d["lat"], d["lon"])
        except Exception:
            pass
    if not d.get("loc") and (_hub_row(r) or d.get("g") == "gl"):
        # Dec 1 2026 (Matt pt94u): an unknown place reads "Not listed", never a fallback "Global" (a worldwide story still reads "Global")
        # Dec 4 2026 (Matt t527u/t528u): "Not listed" only when the headline, dek, dateline and body really name no place
        try:
            import hub_place as _HP
            g_ = _derived_place(r["id"], title, [r["brief"] if "brief" in r.keys() else "", what, dek], raw_src0, d)
            if g_ and g_.get("label"):
                d["loc"] = g_["label"]
                if d.get("lat") is None and g_.get("lat") is not None:
                    d["lat"], d["lon"] = g_["lat"], g_["lon"]
                d["g"] = region_key(d["loc"], title, d["lat"], d["lon"])
            else:
                d["loc"] = _HP.display("", title)
        except Exception:
            d["loc"] = "Not listed"
    d["h"] = _gate_h(d["h"], d["k"], d["loc"], raw_src0, what or dek or s)
    _tag_item(d)               # Dec 2 2026 (Matt t288u): >= 5 tags in order location, subject, people, companies, viral SEO (wire_tags.py)
    d["ml"] = _map_href(d["id"]) if _has_map_loc(d) else ""
    return d

# Nov 25 2026 (Matt's 390px screenshot): the list was ordered by last activity (a mass-updated column) while the stamps and day
# headers used event_time, so day headers jumped around and a date-only event_time (midnight UTC) showed as a fake 7:00 PM ET.
# One display time now drives the sort, the cursor, the day groups and the stamp:
#   - a real event_time (full timestamp, not midnight UTC, not later than first_seen: later means a validity/expiry time) -> event_time
#   - a date-only or midnight-UTC event_time on an earlier day -> that date, no time (dof=1, placed at 00:00 ET of that date)
#   - anything else -> first_seen (when the Wire first saw it)
_E, _F = "event_time", "COALESCE(first_seen, updated)"
_TS_FULL = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z"
_TS_DAY = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"
_DOF_SQL = (f"(({_E} GLOB '{_TS_FULL}' AND {_E} <= {_F} AND substr({_E},12)='00:00:00Z' AND substr({_E},1,10)||'T05:00:00Z' <= {_F}) "
            f"OR ({_E} GLOB '{_TS_DAY}' AND substr({_E},1,10)||'T05:00:00Z' <= {_F}))")
_TCOL = (f"(CASE WHEN {_E} GLOB '{_TS_FULL}' AND {_E} <= {_F} THEN "
         f"(CASE WHEN substr({_E},12)='00:00:00Z' THEN (CASE WHEN substr({_E},1,10)||'T05:00:00Z' <= {_F} THEN substr({_E},1,10)||'T05:00:00Z' ELSE {_F} END) ELSE {_E} END) "
         f"WHEN {_E} GLOB '{_TS_DAY}' AND substr({_E},1,10)||'T05:00:00Z' <= {_F} THEN substr({_E},1,10)||'T05:00:00Z' "
         f"ELSE {_F} END)")
# Nov 29 2026 3:45 PM ET: the scanner stores low-rank non-official clusters as watchlist=2 (background). Police, agency and obituary notices live there:
# live counts on Nov 29 were "dies at" 440 in 0-2 vs 21 in 0-1, "arrested" 184 vs 15, "police" 515 vs 54, "obituary" 11 vs 0. The Wire (display side only, scanner
# scoring untouched) also lists watchlist=2 rows whose stored category is crime or obituary, first seen on or after BN_WIRE_AGENCY_SINCE, through the same
# free template write-up, tags, card and validator gates as every other row. BN_WIRE_AGENCY=0 turns this off.
_AGENCY_CATS = ("crime", "obituary", "obituaries", "death", "deaths")
_AGENCY_SINCE = os.environ.get("BN_WIRE_AGENCY_SINCE", "2026-11-29T19:00:00Z")
def _agency_on():
    return os.environ.get("BN_WIRE_AGENCY", "1") != "0"
def _wl_sql():
    if not _agency_on():
        return "watchlist IN (0,1)"
    return ("(watchlist IN (0,1) OR (watchlist=2 AND LOWER(COALESCE(category,'')) IN (%s) AND first_seen >= '%s'))"
            % (",".join("'%s'" % c for c in _AGENCY_CATS), _AGENCY_SINCE.replace("'", "")))

_LIVE_COLS = (f"cluster_id id, {_TCOL} t, {_DOF_SQL} dof, first_seen fs, updated u, event_time, title, category, location, lat, lon, score, rank, confidence, watchlist, "
              "n_items, families, links, brief, NULL sources")
# archive rows dated by day only (t at midnight UTC) are placed at 00:00 ET of that date, so they group under that date
_ATCOL = "(CASE WHEN substr(t,12)='00:00:00Z' THEN substr(t,1,10)||'T05:00:00Z' ELSE t END)"
_ARCH_COLS = (f"id, {_ATCOL} t, (substr(t,12)='00:00:00Z') dof, t fs, NULL u, NULL event_time, title, category, location, lat, lon, score, rank, confidence, watchlist, n_items, families, links, "
              "NULL brief, sources")

# the 2000-2024 archive (archive_wire.py) adds its precomputed display category/region (ak, ag) and hashtags (tg)
_ARCH2_COLS = _ARCH_COLS + ", k ak, g ag, tags tg"

def _qwhere(words, cols):
    w, a = "", []
    for x in words:
        w += " AND (" + " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in cols) + ")"
        a += ["%" + x.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"] * len(cols)
    return w, a

def _miles(a, b, c, d):
    import math
    p = math.pi / 180
    x = 0.5 - math.cos((c - a) * p) / 2 + math.cos(a * p) * math.cos(c * p) * (1 - math.cos((d - b) * p)) / 2
    return 3958.8 * 2 * math.asin(math.sqrt(max(0, x)))

def _geo_clause(lat, lon, r_mi):
    """Bounding-box SQL plus args. Tight enough that a follow-up haversine drops almost nothing."""
    if lat is None or lon is None or not r_mi:
        return "", []
    import math
    dlat = float(r_mi) / 69.0
    dlon = float(r_mi) / (69.0 * max(0.2, abs(math.cos(math.radians(float(lat))))))
    return (" AND lat IS NOT NULL AND lon IS NOT NULL AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?",
            [float(lat) - dlat, float(lat) + dlat, float(lon) - dlon, float(lon) + dlon])

def _near(r, lat, lon, r_mi):
    if lat is None or lon is None or not r_mi: return True
    try:
        return _miles(float(lat), float(lon), float(r["lat"]), float(r["lon"])) <= float(r_mi) + 0.05
    except (TypeError, ValueError):
        return False

_POST_FETCH = 1000          # archive rows per scan batch when a post-filter (category/region/near) is on
_POST_LIVE = 4000           # live rows per batch then: one sort of clusters usually covers all of them
_SCAN_BUDGET_S = float(os.environ.get("BN_WIRE_SCAN_S", "2.0"))
_SEV = {"lo": (0, 3), "mid": (4, 6), "hi": (7, 10)}
_CAT_KEYS = {c[0] for c in CATS}
_CAT_ALIASES = {"figures": "people", "gov": "politics", "government": "politics", "political": "politics"}
_REG_KEYS = {"na", "la", "eu", "me", "af", "as", "oc", "sea", "gl"}

_ALL_RANKS = frozenset(range(11))

def rank_set(sev):
    """Dec 2 2026 (Matt pt328u, 0-10 multi-select): the rank filter as a frozenset of 0..10, or None for "every rank".
    Accepts the legacy bands (lo / mid / hi), a comma list of exact ranks ("0,5,10"), ranges ("4-6") and floors ("5+").
    Rank 0 is a real rank (never falsy). An empty, invalid or all-eleven selection means no rank filter."""
    s = str(sev if sev is not None else "").strip().lower()
    if not s:
        return None
    if s in _SEV:
        lo, hi = _SEV[s]
        return frozenset(range(lo, hi + 1))
    out = set()
    for part in s.replace(" ", "").split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,2})(?:(\+)|-(\d{1,2}))?", part)
        if not m:
            continue
        a = int(m.group(1))
        b = 10 if m.group(2) else (int(m.group(3)) if m.group(3) is not None else a)
        if a > b:
            a, b = b, a
        out.update(r for r in range(a, b + 1) if 0 <= r <= 10)
    if not out or out == _ALL_RANKS:
        return None
    return frozenset(out)

def norm_sev(sev=None, ranks=None, min_rank=None):
    """One canonical rank-filter string ("0,5,10") for cache keys and every downstream filter, or None.
    ranks= wins over min_rank= which wins over sev= (all three stay accepted, so old links keep working)."""
    rs = None
    if ranks not in (None, ""):
        rs = rank_set(ranks)
    elif min_rank not in (None, ""):
        try:
            mr = int(str(min_rank).strip())
        except ValueError:
            mr = None
        rs = rank_set(f"{max(0, min(10, mr))}+") if mr is not None else None
    else:
        rs = rank_set(sev)
    return ",".join(str(r) for r in sorted(rs)) if rs else None

def _rank_span(rs):
    """(lo, hi) when the set is one contiguous run (an indexed BETWEEN), else None."""
    if not rs:
        return None
    lo, hi = min(rs), max(rs)
    return (lo, hi) if len(rs) == hi - lo + 1 else None

def _sev_clause(sev):
    rs = rank_set(sev)
    if not rs:
        return "", []
    sp = _rank_span(rs)
    if sp:
        return " AND rank IS NOT NULL AND rank BETWEEN ? AND ?", [sp[0], sp[1]]
    rl = sorted(rs)
    return f" AND rank IS NOT NULL AND rank IN ({','.join('?' * len(rl))})", rl

def _keys(s, allowed):
    if not s:
        return None
    out = []
    for x in str(s).split(","):
        raw = x.strip()
        k = _CAT_ALIASES.get(raw.lower(), raw) if allowed == _CAT_KEYS else raw
        if k in allowed:
            out.append(k)
    return set(out) or None

def _time_cut(time_win):
    """Inclusive ISO UTC lower bound for event_time/first_seen, or None if unfiltered."""
    w = (time_win or "").strip().lower()
    if not w:
        return None
    now = datetime.now(timezone.utc)
    if w == "today":
        try:
            from zoneinfo import ZoneInfo
            et = now.astimezone(ZoneInfo("America/New_York"))
            start = et.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        except Exception:
            start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
        return start.strftime("%Y-%m-%dT%H:%M:%SZ")
    if w == "all":
        return None
    try:
        # Dec 2 2026 (Matt pt338u): the shared Time chips send 1h / 6h / 24h / 7d / 30d; a bare number is still days (older links)
        days = float(w[:-1]) / 24.0 if w.endswith("h") else float(w[:-1]) if w.endswith("d") else float(w)
    except ValueError:
        return None
    if not (0 < days <= 3650):
        return None
    from datetime import timedelta
    return (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

def _time_clause(time_win, live):
    cut = _time_cut(time_win)
    if not cut:
        return "", []
    if live:
        return f" AND {_TCOL} >= ?", [cut]
    return f" AND {_ATCOL} >= ?", [cut]

def _facet_ok(r, archive, cats, regs):
    if not cats and not regs:
        return True
    if archive and "ak" in r.keys():          # archive.wire rows carry their category/region (already filtered in SQL)
        return (not cats or r["ak"] in cats) and (not regs or r["ag"] in regs)
    title = _clean(r["title"])
    loc = _clean(r["location"])[:90] if r["location"] else ""
    if cats and _vk(r, title, archive) not in cats:
        return False
    if regs and region_key(loc, title, r["lat"], r["lon"]) not in regs:
        return False
    return True

# Dec 2 2026 (CD-26): the warm thread rebuilds the standard Wire pages every 6 s (requested pages every 2 s) and heat3.wire_fill
# re-reads the same windows; between scanner pushes the three source databases do not change, so the same SQL ran on the same data
# over and over (~40% of the web node's CPU in the profile). A read is now reused while its database file and WAL are unchanged
# (mtime / size / inode; any commit changes them). Exact: same SQL + same parameters + same file contents = same rows.
# Small results only (<= _QC_ROWS rows), at most _QC_MAX entries. BN_WIRE_QCACHE=0 turns it off.
from collections import OrderedDict as _OD
_QC = _OD(); _QC_LK = threading.Lock()
_QC_MAX = int(os.environ.get("BN_WIRE_QCACHE", "40") or 0)
_QC_ROWS = 1200
_QC_AGE = float(os.environ.get("BN_WIRE_QCACHE_AGE", "30") or 30)      # also bounds a same-tick write the file stamps could miss
_QC_ST = {"hit": 0, "miss": 0}
def _fsig(p):
    if p == "adb":
        try:
            import archive_wire as AW
            p = ADB_PATH or AW.DBF
        except Exception:
            return None
    files = [p, p + "-wal"]
    if p == DB:                                   # the live read also sees the attached cloud-hub clusters (_ro -> _attach_hub)
        hm = _hub_merge_on()
        files += [HUB_DB, HUB_DB + "-wal"] if hm else []
    out = [p == DB and _hub_merge_on()]
    for f in files:
        try: st = os.stat(f); out.append((st.st_mtime_ns, st.st_size, st.st_ino))
        except OSError: out.append(None)
    return (p, tuple(out))
def _qcached(src, sql, params, run):
    if _QC_MAX <= 0: return run()
    sig = _fsig(src)
    if sig is None: return run()
    key = (sig[0], sql, tuple(params))
    with _QC_LK:
        e = _QC.get(key)
        if e is not None and e[0] == sig[1] and time.time() - e[2] < _QC_AGE:
            _QC.move_to_end(key); _QC_ST["hit"] += 1
            return e[1]
    rows = run()
    _QC_ST["miss"] += 1
    if len(rows) <= _QC_ROWS:
        with _QC_LK:
            _QC[key] = (sig[1], rows, time.time()); _QC.move_to_end(key)
            while len(_QC) > _QC_MAX: _QC.popitem(last=False)
    return rows

def _fetch_window(ct, cid, fetch_n, newer, words, lists, lat, lon, r_mi, sev, time_win, cats=None, regs=None, meta=None, live_n=None):
    """One over-fetch from live + archive, already sorted in page direction.
    Nov 25 2026: rows past the "safe edge" (the nearer of the two sources' last rows when that source came back full)
    are dropped, because the other source was not read that far; meta gets done (both sources exhausted) and edge."""
    live_n = live_n or fetch_n
    op, order = (">", "ASC") if newer else ("<", "DESC")
    geo, ga = _geo_clause(lat, lon, r_mi)
    sv, sa = _sev_clause(sev)
    rows = []
    c = None
    try:
        qw, qa = _qwhere(words, ("title", "location"))
        tw, ta = _time_clause(time_win, True)
        std_wl = tuple(lists) == (0, 1)       # Nov 29 2026: the standard list also carries crime/obituary rows the scanner filed as background
        wl_sql = _wl_sql() if std_wl else f"watchlist IN ({','.join('?' * len(lists))})"
        sql = (f"SELECT {_LIVE_COLS} FROM clusters WHERE ({_TCOL}{op}? OR ({_TCOL}=? AND cluster_id{op}?)) "
               f"AND {wl_sql}{qw}{geo}{sv}{tw} "
               f"ORDER BY {_TCOL} {order}, cluster_id {order} LIMIT ?")
        lp = [ct, ct, cid, *([] if std_wl else lists), *qa, *ga, *sa, *ta, live_n]
        def _run_live():
            nonlocal c
            c = _ro(DB)
            return c.execute(sql, lp).fetchall()
        rows += [(r, False) for r in _qcached(DB, sql, lp, _run_live)]
    except sqlite3.Error:
        # Request path uses a short busy timeout; fail the page so page() can serve a cached window instead of
        # waiting on the archive DBs too (Matt t140u).
        raise
    finally:
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
    n_live = len(rows); last_live = rows[-1][0] if rows else None
    # Dec 2 2026 (CD-26): when the live read came back full, every archive row past the live edge is dropped by the safe-edge rule
    # below, so the archive reads only need rows the edge can keep. Archive display time is t, or t + 5 h for a date-only row, so
    # t >= edge - 5 h (older pages) / t <= edge (newer pages) is an exact, index-friendly superset of what survives.
    xw, xa = "", []
    if n_live >= live_n and last_live is not None and os.environ.get("BN_WIRE_ARCH_EDGE", "1") != "0":
        try:
            lt = str(last_live["t"] or "")
            if newer:
                xw, xa = " AND t <= ?", [lt]
            else:
                b = datetime.strptime(lt[:19], "%Y-%m-%dT%H:%M:%S") - timedelta(hours=5, seconds=1)
                xw, xa = " AND t >= ?", [b.strftime("%Y-%m-%dT%H:%M:%SZ")]
        except Exception:
            xw, xa = "", []
    h = _hdb()
    if h is not None:
        try:
            qw, qa = _qwhere(words, ("title", "location"))
            tw, ta = _time_clause(time_win, False)
            sql = (f"SELECT {_ARCH_COLS} FROM stories WHERE ({_ATCOL}{op}? OR ({_ATCOL}=? AND id{op}?)) "
                   f"AND watchlist IN ({','.join('?' * len(lists))}){qw}{geo}{sv}{tw}{xw} "
                   f"ORDER BY {_ATCOL} {order}, id {order} LIMIT ?")
            hp = [ct, ct, cid, *lists, *qa, *ga, *sa, *ta, *xa, fetch_n]
            rows += [(r, True) for r in _qcached(HDB, sql, hp, lambda: h.execute(sql, hp).fetchall())]
        finally:
            h.close()
    n_arch = len(rows) - n_live; last_arch = rows[-1][0] if n_arch else None
    # third source (Nov 27 2026, pt1974u): the 2000-2024 archive. Category/region filters run in SQL on its precomputed columns.
    n_a2 = 0; last_a2 = None
    a2 = _adb()
    if a2 is not None:
        try:
            qw, qa = _qwhere(words, ("title", "location"))
            tw, ta = _time_clause(time_win, False)
            fw, fa = "", []
            if cats: fw += f" AND k IN ({','.join('?' * len(cats))})"; fa += sorted(cats)
            if regs: fw += f" AND g IN ({','.join('?' * len(regs))})"; fa += sorted(regs)
            sql = (f"SELECT {_ARCH2_COLS} FROM stories WHERE ({_ATCOL}{op}? OR ({_ATCOL}=? AND id{op}?)) "
                   f"AND watchlist IN ({','.join('?' * len(lists))}){qw}{geo}{sv}{tw}{fw}{xw} "
                   f"ORDER BY {_ATCOL} {order}, id {order} LIMIT ?")
            ap = [ct, ct, cid, *lists, *qa, *ga, *sa, *ta, *fa, *xa, fetch_n]
            got = [(r, True) for r in _qcached("adb", sql, ap, lambda: a2.execute(sql, ap).fetchall())]
            rows += got; n_a2 = len(got); last_a2 = got[-1][0] if got else None
        finally:
            a2.close()
    key = lambda r: (r["t"] or "", r["id"])
    lasts = [key(x) for x, full in ((last_live, n_live >= live_n), (last_arch, n_arch >= fetch_n), (last_a2, n_a2 >= fetch_n)) if x is not None and full]
    safe = (min(lasts) if newer else max(lasts)) if lasts else None
    if safe is not None:
        rows = [(r, a) for r, a in rows if (key(r) <= safe if newer else key(r) >= safe)]
    rows.sort(key=lambda x: (x[0]["t"] or "", x[0]["id"]), reverse=not newer)
    if meta is not None:
        meta["done"] = safe is None
        meta["edge"] = safe if safe is not None else (key(rows[-1][0]) if rows else None)
    if geo:
        rows = [(r, a) for r, a in rows if _near(r, lat, lon, r_mi)]
    return rows

def _page_build(before=None, after=None, limit=100, q="", bg=False, lat=None, lon=None, r_mi=None,
                sev=None, cats=None, regs=None, time_win=None):
    """Page matching public rows. Loops past held/non-matching rows so `end` is the true end."""
    dp = _depth_page(before, after, limit, q, bg, lat, lon, r_mi, sev, cats, regs, time_win)
    if dp is not None:
        return dp
    limit = max(1, min(MAXL, int(limit)))
    words = [w for w in re.split(r"\s+", (q or "").strip()) if w][:6]
    lists = (0, 1, 2) if bg else (0, 1)
    newer = bool(after)
    cur = after if newer else before
    if cur:
        ct, _, cid = cur.partition("|"); cid = cid or ("" if newer else "~")
    else:
        ct, cid = ("0000-01-01T00:00:00Z", "") if newer else ("9999-12-31T23:59:59Z", "~")
    cats = _keys(cats, _CAT_KEYS)
    regs = _keys(regs, _REG_KEYS)
    sev = norm_sev(sev)
    # Rank is SQL-side; cats/regs/geo/public are post-filters, so over-fetch and continue.
    # Nov 25 2026 (pt1917u): a category filter scans the whole history. The old 24-batch cap (~4,800 of ~28k rows)
    # reported `end` early, so sparse categories looked empty. Now the scan runs to the true end within a time
    # budget; if the budget runs out first the page returns `next` = the scan edge with end=false and the client
    # keeps paging (it already loads again while the footer is in view).
    post = bool(cats or regs or (lat is not None))
    fetch_n = _POST_FETCH if post else min(MAXL, max((limit + 1) * 4, 80))
    # the warm thread builds pages nobody is waiting on; it shares the CPU with the photo worker and the validator, so a
    # 2 s budget cut its first page to ~20 items (Nov 25 10:50 PM). Give it 4x; a request still waits at most 2 s.
    # Request path stays at _SCAN_BUDGET_S (2 s) so a visitor is never held. The warm/pool thread may raise
    # this via _TL.scan_budget (never on the request path) so a 250-row rank filter can actually fill.
    deadline = time.time() + float(getattr(_TL, "scan_budget", None) or _SCAN_BUDGET_S)
    acc, seen, exhausted, cut = [], set(), False, False
    while True:
        fm = {}
        batch = _fetch_window(ct, cid, fetch_n, newer, words, lists, lat, lon, r_mi, sev, time_win, cats, regs, meta=fm,
                              live_n=_POST_LIVE if post else None)
        if fm.get("edge"):
            ct, cid = fm["edge"]
        if not batch and fm.get("done", True):
            exhausted = True
            break
        for r, a in batch:
            rid = r["id"]
            if rid in seen:
                continue
            if not _public_row(r, a) or not _facet_ok(r, a, cats, regs):
                continue
            seen.add(rid)
            acc.append((r, a))
        if len(acc) >= limit + 1:
            break
        if fm.get("done"):
            exhausted = True
            break
        if time.time() >= deadline:
            cut = True
            break
    more = len(acc) > limit
    rows = acc[:limit]
    # Do not warm share cards on the list path: photo work was stalling each page 5–7s.
    # Dec 5 2026 (CD-111 v6): load-older and search pages skipped _item_junk, so a station self-promo rebuilt by _gate_h lingered on /wire
    items = [it for it in (_item(r, a, warm_budget=[0]) for r, a in rows) if it and not _item_junk(it)]
    if newer:
        items.reverse()
    edge = (items[0] if newer else items[-1]) if items else None
    nxt = f"{edge['t']}|{edge['id']}" if edge and more else None
    if nxt is None and cut and not exhausted and not newer:
        nxt = f"{ct}|{cid}"          # scan budget ran out before the end: continue from the last row scanned
    return {"items": items, "next": nxt, "end": nxt is None, "dir": "newer" if newer else "older", "limit": limit}

def _reset_caches():
    """Forget cached pages, row tags and the gate snapshot (tests; also handy after a manual DB change)."""
    with _PC_LK:
        _PC["v"].clear(); _PC["t"].clear()
    _PA.clear(); _XC.clear(); _SNAP.clear()
    _LG["out"] = None; _LG["at"] = 0.0; _LG["saved"] = 0.0; _LG["tried"] = 0.0
    try:
        _pool_clear()
    except Exception:
        pass

def _warming():
    return bool(getattr(_TL, "warm", False))

def _pkey(before, after, limit, q, bg, lat, lon, r_mi, sev, cats, regs, time_win):
    return (before, after, int(limit) if limit is not None else 100, q or "", bool(bg),
            lat, lon, r_mi, norm_sev(sev) or "", cats or "", regs or "", time_win or "")

# ---- last good first page (Nov 28 2026 6:24 PM ET, COS-75: Matt's phone showed the boot status panel and no stories).
# The first page is built under a 2 s scan budget. When the registry sweep puts thousands of not-yet-public clusters at the top of the
# newest-first scan (or a restart empties the in-memory validator verdicts), a build can come back with zero public rows. That empty page
# was cached like any other, the server painted nothing, and /wire fell back to the boot panel. An empty build of the main first page now
# never replaces a page that had stories: the last good rows are kept (minus any held by post-publish QA) for up to _LG_MAX_AGE, and a
# copy is written to the state dir so a restart does not start from nothing. Real rows replace it on the next successful build.
_LG_MAX_AGE = 24 * 3600.0
_LG_FILL = 30           # a main first page with fewer public rows than this is topped up from the last good page during warm-up
_LG_WARM_S = 300.0      # ... for this long after the process starts (the validator re-checks every row after a restart)
_T_BOOT = time.time()
_LG = {"out": None, "at": 0.0, "saved": 0.0, "tried": 0.0}
_LG_DB = os.path.join(BASE, "wire_lastgood.db")      # Render-owned (render_rules.RENDER_OWNED): the deploy handoff copies it to the new instance
_LG_FILE = os.path.join(os.environ.get("BN_STATE_DIR", "/tmp/bn_state"), "wire_lastgood.json")   # older copy; read once if the DB has nothing
_MAIN_KEY = None

def _main_key():
    global _MAIN_KEY
    if _MAIN_KEY is None:
        _MAIN_KEY = _pkey(None, None, 100, "", False, None, None, None, None, None, None, None)
    return _MAIN_KEY

def _lg_accept(out, at):
    if isinstance(out, dict) and out.get("items") and time.time() - at < _LG_MAX_AGE and at >= _LG["at"]:
        _LG["out"], _LG["at"], _LG["saved"] = out, at, time.time()
        return True
    return False

def _lg_load():
    """Load the last good first page from the owned DB (or the older JSON file). Cheap; called again lazily while memory is empty,
    because the handoff can deliver the DB after this module was imported."""
    _LG["tried"] = time.time()
    try:
        if os.path.exists(_LG_DB):
            c = sqlite3.connect(f"file:{_LG_DB}?mode=ro", uri=True, timeout=3)
            try:
                row = c.execute("SELECT at, js FROM lg WHERE k='main'").fetchone()
            finally:
                c.close()
            if row and _lg_accept(json.loads(row[1]), float(row[0])):
                return
    except Exception:
        pass
    try:
        with open(_LG_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
        _lg_accept(d.get("out"), float(d.get("at") or 0))
    except Exception:
        pass

def _lg_write(now, out):
    try:
        c = sqlite3.connect(_LG_DB, timeout=3)
        try:
            c.execute("CREATE TABLE IF NOT EXISTS lg(k TEXT PRIMARY KEY, at REAL, js TEXT)")
            c.execute("INSERT OR REPLACE INTO lg VALUES('main', ?, ?)", (now, json.dumps(out, separators=(",", ":"))))
            c.commit()
        finally:
            c.close()
    except Exception:
        pass

def _lg_save(out):
    """Remember a good main first page; at most one disk write a minute. A thin page (a restart's first few rows) never replaces a full one."""
    now = time.time()
    n_new = len(out.get("items") or [])
    old = _LG.get("out")
    if old and n_new < min(_LG_FILL, len(old.get("items") or [])) and now - _LG["at"] < _LG_MAX_AGE:
        return
    _LG["out"], _LG["at"] = out, now
    if now - _LG["saved"] < 60:
        return
    _LG["saved"] = now
    _lg_write(now, out)

def _hq_hide(d):
    """True when a caption/alt-text title could not be rewritten into a real headline (t482u).

    When a stored last-good / pool row still carries the caption, rewrite the
    displayed headline in place so the public row says what happened.
    """
    if not d:
        return True
    if d.get("hq_drop"):
        return True
    try:
        import headline_quality as _HQ
        new, _ = _HQ.apply(d.get("h") or "", " ".join([str(d.get("s") or ""), str(d.get("d") or "")]))
        if new is None:
            return True
        if new != (d.get("h") or ""):
            d["h"] = new
        return False
    except Exception:
        return False

_IJ = {}
_IJ_TTL = float(os.environ.get("BN_ITEM_JUNK_TTL_S", "8") or 0)

def _item_junk(d):
    """_item_junk_raw with an 8 s verdict memo (Dec 4 2026, site stability). Every /wire, /api/wire_tl, pool and SSR request ran the full rule set
    (translation hold, QA gate, clerical rules, json.dumps of the links, _page_junk) over every item of the 2,500-row pool, and the depth mirror does the
    same over up to 90,000 rows; /wire took 25-50 s on the GIL-bound web node. Same item text and rank inside the TTL = same verdict.
    BN_ITEM_JUNK_TTL_S=0 restores a fresh evaluation on every call."""
    if _IJ_TTL <= 0 or not isinstance(d, dict):
        return _item_junk_raw(d)
    try:
        k = (d.get("id"), d.get("h"), d.get("s"), d.get("d"), d.get("r"), d.get("tp"), d.get("a"), len(d.get("l") or ()))
        now = time.time()
        hit = _IJ.get(k)
        if hit is not None and now - hit[0] < _IJ_TTL:
            return hit[1]
    except Exception:
        return _item_junk_raw(d)
    v = _item_junk_raw(d)
    try:
        # is_held() may rewrite the item in place (English swapped in, "tp" dropped): only an item it left untouched is safe to
        # answer from the memo, otherwise a hit would skip that rewrite and list source-language text.
        k2 = (d.get("id"), d.get("h"), d.get("s"), d.get("d"), d.get("r"), d.get("tp"), d.get("a"), len(d.get("l") or ()))
        if k2 == k:
            if len(_IJ) > 40000:
                _IJ.clear()
            _IJ[k] = (now, v)
    except Exception:
        pass
    return v

def _item_junk_raw(d):
    """The junk rules applied to an already built item (the last-good page is served from stored items, so a new rule must hide them too)."""
    try:   # Dec 4 2026 (Matt pt481u): a story whose English is not ready is held from every list, never shown in its source language
        import wire_translate as _WTR
        if _WTR.is_held(d):
            return True
    except Exception:
        pass
    if _hq_hide(d):
        return True
    try:
        import wire_qa_gate as _QG
        if _QG.entertainment_reason(d.get("h") or ""):      # Dec 3 2026 (Matt t442u): the last-good page is served from stored items
            return True
    except Exception:
        pass
    try:   # Dec 5 2026 (CD-111 v5): last-good / pool rows are already-built; judge the served headline so a station self-promo cannot linger
        import wire_strict as _WSXJ
        if _WSXJ.on():
            k = (d.get("k") or "").lower()
            if k not in ("deaths", "markets", "space", "faith", "people"):
                srcs = d.get("src") or []
                if isinstance(srcs, str):
                    srcs = [srcs]
                hosts = []
                for l in d.get("l") or []:
                    u = (l or {}).get("u") or ""
                    m = re.match(r"^https?://([^/]+)", u)
                    if m:
                        hosts.append(m.group(1).lower())
                ok, _nk, _why = _WSXJ.verdict(d.get("h") or "", "", k, int(d.get("r") or 0), srcs, hosts)
                if not ok:
                    return True
    except Exception:
        pass
    try:
        if clerical_junk(d.get("h") or "", " ".join([str(d.get("s") or ""), str(d.get("d") or "")])):
            return True
        links = json.dumps([{"url": (l or {}).get("u") or ""} for l in (d.get("l") or [])])
        return bool(_page_junk({"title": d.get("h") or "", "rank": d.get("r"), "n_items": d.get("n") or 1, "links": links, "category": d.get("k") or "", "brief": d.get("s") or ""}))
    except Exception:
        return False

def _lg_page():
    """The last good main first page without rows QA has held since, or None."""
    if not _LG.get("out") and time.time() - _LG.get("tried", 0.0) > 2.0:
        _lg_load()
    out = _LG.get("out")
    if not out or time.time() - _LG["at"] > _LG_MAX_AGE:
        return None
    items = [it for it in (out.get("items") or []) if it.get("id") not in _QAH and not _item_junk(it)]
    if not items:
        return None
    return dict(out, items=items, lastgood=True)

def seed_lastgood(out, persist=True):
    """Adopt a first page fetched from the instance being replaced (render_app's deploy handoff). Returns True when adopted."""
    if not isinstance(out, dict) or not out.get("items"):
        return False
    now = time.time()
    _LG["out"], _LG["at"] = {k: out.get(k) for k in ("items", "next", "end", "dir", "limit")}, now
    if persist:
        _LG["saved"] = now; _lg_write(now, _LG["out"])
    return True

def _lg_fill(out):
    """During warm-up a main first page with only a few rows is topped up with the last good rows (newest first, no duplicates)."""
    lg = _lg_page()
    if lg is None:
        return out
    live = out.get("items") or []
    if len(live) >= _LG_FILL and live:
        return out
    # After warm-up, a genuinely complete quiet page (end=True) may replace last-good.
    # A budget-cut thin page (end=False) is still topped up so /wire never greets with 5 rows (Matt t140u).
    if live and time.time() - _T_BOOT > _LG_WARM_S and out.get("end"):
        return out
    have = {it["id"] for it in live}
    lim = int(out.get("limit") or 100)
    merged = live + [it for it in lg["items"] if it["id"] not in have]
    merged.sort(key=lambda it: (it.get("t") or "", it["id"]), reverse=True)
    merged = merged[:lim]
    if not live:
        return lg
    last = merged[-1]
    more = len(merged) >= lim or not lg.get("end")
    return dict(out, items=merged, next=(lg.get("next") if merged[-1]["id"] == lg["items"][-1]["id"] else f"{last['t']}|{last['id']}") if more else None, end=not more, lastgood=True)

_lg_load()

def _pstore(key, out):
    """Cache a built page. Returns what was stored (the last good page when this build of the main first page came back empty)."""
    if key == _main_key():
        if out.get("items"):
            _lg_save(out)
        lg_out = _lg_fill(out)
        if lg_out is not out:
            _WARM["lg_kept"] = _WARM.get("lg_kept", 0) + 1
            out = lg_out
    with _PC_LK:
        _PC["v"][key] = out
        _PC["t"][key] = time.time()
        if len(_PC["v"]) > 64:
            for k in sorted(_PC["t"], key=_PC["t"].get)[:32]:
                _PC["v"].pop(k, None); _PC["t"].pop(k, None); _PA.pop(k, None)
    return out


# ---- preloaded filter pool (Dec 1 2026, Matt t103u)
# A compact in-memory union of the latest 250+ public stories for each major filter (All,
# Rank 7-10 / 4-6 / 0-3, and each category). Served by GET /api/wire_tl/pool and used by
# page() so a filter click is milliseconds, not a 2-90 s SQLite scan. Kill switch: BN_WIRE_POOL=0.
POOL_N = 250
_POOL = {"items": [], "at": 0.0, "ready": False, "counts": {}, "err": "", "building": False}
_POOL_LK = threading.Lock()

def pool_on():
    return os.environ.get("BN_WIRE_POOL", "1") != "0"

def _pool_clear():
    with _POOL_LK:
        _POOL.update(items=[], at=0.0, ready=False, counts={}, err="", building=False)

def _pool_item_ok(it, q, sev, cats, regs, time_win, lat, lon, r_mi):
    if not it:
        return False
    try:
        import wire_block as WB
        if WB.story_blocked(it.get("h"), it.get("src"), it.get("l"), " ".join(str(it.get(k) or "") for k in ("d", "s"))[:1200]):
            return False
    except Exception:
        pass
    words = [w for w in re.split(r"\s+", (q or "").strip()) if w][:6]
    if words:
        blob = " ".join([
            str(it.get("h") or ""), str(it.get("s") or ""), str(it.get("loc") or ""),
            " ".join(it.get("src") or []),
        ]).lower()
        if any(w.lower() not in blob for w in words):
            return False
    rs = rank_set(sev)
    if rs:
        r = it.get("r")
        try:
            r = -1 if r is None else int(round(float(r)))
        except (TypeError, ValueError):
            r = -1
        if r not in rs:
            return False
    cat_set = _keys(cats, _CAT_KEYS)
    if cat_set and (it.get("k") or "") not in cat_set:
        return False
    reg_set = _keys(regs, _REG_KEYS)
    if reg_set and (it.get("g") or "") not in reg_set:
        return False
    cut = _time_cut(time_win)
    if cut:
        tw = it.get("t") or ""
        if tw < cut:
            return False
    if lat is not None and lon is not None and r_mi is not None:
        if it.get("lat") is None or it.get("lon") is None:
            return False
        if not _near({"lat": it["lat"], "lon": it["lon"]}, lat, lon, r_mi):
            return False
    return True

def _pool_edge(sev):
    """The oldest "t|id" the warm pool fully covers for this rank filter ("" = it reaches the true end).
    Ranks 7-10 only: the high-rank scan's edge. Anything else (any low rank in the set, or no rank filter): the "all" scan's edge."""
    rs = rank_set(sev)
    if rs and rs <= frozenset(range(7, 11)):
        return _POOL.get("edge_hi") or ""
    return _POOL.get("edge_all") or ""

def _page_from_pool(before=None, after=None, limit=100, q="", bg=False, lat=None, lon=None, r_mi=None,
                    sev=None, cats=None, regs=None, time_win=None):
    """Serve a first/nearby page from the warm pool. None = caller should hit the database."""
    if not pool_on() or bg or not _POOL.get("ready"):
        return None
    items = list(_POOL.get("items") or [])
    if not items:
        return None
    items = [it for it in items if it and not _item_junk(it) and _pool_item_ok(it, q, sev, cats, regs, time_win, lat, lon, r_mi)]
    pool_edge = _pool_edge(sev)
    if pool_edge:
        et, _, eid = pool_edge.partition("|")
        items = [it for it in items if ((it.get("t") or ""), (it.get("id") or "")) >= (et, eid)]
    newer = bool(after)
    cur = after if newer else before
    if cur:
        ct, _, cid = cur.partition("|")
        cid = cid or ("" if newer else "~")
        def _key(it):
            return (it.get("t") or "", it.get("id") or "")
        if newer:
            items = [it for it in items if _key(it) > (ct, cid)]
            items.sort(key=lambda it: (it.get("t") or "", it.get("id") or ""))
        else:
            items = [it for it in items if _key(it) < (ct, cid or "~")]
            items.sort(key=lambda it: (it.get("t") or "", it.get("id") or ""), reverse=True)
    else:
        items.sort(key=lambda it: (it.get("t") or "", it.get("id") or ""), reverse=True)
    limit = max(1, min(MAXL, int(limit)))
    more = len(items) > limit
    rows = items[:limit]
    if newer:
        rows.reverse()
    # Cursor past the preloaded window: let page() hit the database for older/newer archive rows.
    # Never report end=True just because the pool ran out (that stalled "LOADING OLDER SIGNALS"
    # or stopped paging after a short first page — Matt t140u).
    if not rows:
        return None    # Dec 2 2026 (pt328u): an empty pool slice is not "No signals match" (e.g. only rank 0 + 10, older than the pool); ask SQLite
    edge = (rows[0] if newer else rows[-1]) if rows else None
    if more and edge:
        nxt = f"{edge['t']}|{edge['id']}"
        ended = False
    elif edge:
        nxt = f"{edge['t']}|{edge['id']}"
        ended = False          # pool edge is not the true end; the next request will fall through to SQLite
    else:
        nxt, ended = None, True
    return {"items": rows, "next": nxt, "end": ended, "dir": "newer" if newer else "older",
            "limit": limit, "pool": True}

_PP = {"k": None, "t": 0.0, "v": None, "busy": False}
_PP_LK = threading.Lock()
_PP_MAX_STALE = float(os.environ.get("BN_WIRE_POOL_STALE_S", "120") or 0)
_PP_TTL = float(os.environ.get("BN_WIRE_POOL_TTL_S", "5" if os.environ.get("RENDER") else "0") or 0)


def pool_payload():
    """Compact union for the /wire client: one fetch, then every major filter is instant.
    Dec 4 2026 (site stability): the payload is shared by every visitor and only changes when the pool is rebuilt, so it is kept for
    BN_WIRE_POOL_TTL_S (5 s) per pool build instead of re-tagging all ~2,500 items on each request. BN_WIRE_POOL_TTL_S=0 turns it off."""
    start_warm()
    if _PP_TTL <= 0:
        return _pool_payload_build()
    now = time.time()
    v, at = _PP["v"], _PP["t"]
    if v is not None and now - at < _PP_TTL:
        return v
    if v is not None and now - at < _PP_MAX_STALE:      # stale-while-revalidate: the visitor gets the last copy now, one thread rebuilds
        with _PP_LK:
            go = not _PP["busy"]
            if go:
                _PP["busy"] = True
        if go:
            threading.Thread(target=_pp_refresh, name="bn-wire-poolpay", daemon=True).start()
        return v
    with _PP_LK:
        if _PP["v"] is not None and time.time() - _PP["t"] < _PP_TTL:
            return _PP["v"]
        return _pool_payload_build()


def _pp_refresh():
    try:
        _pool_payload_build()
    except Exception:
        pass
    finally:
        _PP["busy"] = False


def _pool_payload_build():
    items = [_tag_item(it) for it in list(_POOL.get("items") or []) if it and not _item_junk(it)]
    v = {"items": items, "n": len(items), "counts": dict(_POOL.get("counts") or {}),
         "edge_all": _POOL.get("edge_all") or "", "edge_hi": _POOL.get("edge_hi") or "",
         "at": _POOL.get("at") or 0, "ready": bool(_POOL.get("ready") and len(items) >= 20),
         "err": _POOL.get("err") or "", "v": 1}
    _PP.update(t=time.time(), v=v)
    return v

def _pool_refresh():
    """Background rebuild of the preloaded union. Never called on the request path."""
    if not pool_on() or _POOL.get("building"):
        return
    _POOL["building"] = True
    prev_budget = getattr(_TL, "scan_budget", None)
    try:
        _TL.scan_budget = 8.0
        _TL.pool_build = True
        # One "all" scan plus a high-rank scan. Facet counts are computed in memory.
        # The previous 24×8 s facet scan starved bn-wire-warm, so /api/wire_tl/pool stayed
        # ready=false and request-path page builds blocked visitors for 5–12 s (Matt t140u).
        seen, counts, edges = {}, {}, {}
        for name, sev in (("all", None), ("hi", "hi")):
            try:
                out = _page_build(None, None, POOL_N, "", False, None, None, None, sev, None, None, None)
            except Exception as ex:
                _POOL["err"] = f"{type(ex).__name__}: {ex}"[:160]
                continue
            got = out.get("items") or []
            counts[name] = len(got)
            # Dec 2 2026 (pt328u): how deep each scan reaches ("t|id" of its oldest row; "" when it hit the true end). A mixed
            # rank set (say 0 + 9) must not page past the "all" edge using only the deeper high-rank scan, or the low-rank rows
            # in between would be skipped.
            edges[name] = "" if (out.get("end") or not got) else f"{got[-1].get('t')}|{got[-1].get('id')}"
            for it in got:
                i = it.get("id")
                if i and i not in seen:
                    seen[i] = it
            time.sleep(0.02)
        items = sorted(seen.values(), key=lambda it: (it.get("t") or "", it.get("id") or ""), reverse=True)
        items = [it for it in items if not _item_junk(it)]
        counts["mid"] = sum(1 for it in items if 4 <= int(it.get("r") or -1) <= 6)
        counts["lo"] = sum(1 for it in items if 0 <= int(it.get("r") or -1) <= 3)
        for key, _, _ in CATS:
            counts[key] = sum(1 for it in items if (it.get("k") or "") == key)
        with _POOL_LK:
            _POOL.update(items=items, at=time.time(), ready=len(items) >= 20, counts=counts,
                         edge_all=edges.get("all", ""), edge_hi=edges.get("hi", ""), err=_POOL.get("err") or "")
    finally:
        _TL.scan_budget = prev_budget
        _TL.pool_build = False
        _POOL["building"] = False

def _filter_item_list(items, before=None, after=None, limit=100, q="", bg=False, lat=None, lon=None, r_mi=None,
                      sev=None, cats=None, regs=None, time_win=None):
    """Slice an in-memory item list the same way _page_from_pool does. Empty-at-cursor returns None (caller hits DB)."""
    if not items:
        return None
    items = [it for it in items if it and not _item_junk(it) and _pool_item_ok(it, q, sev, cats, regs, time_win, lat, lon, r_mi)]
    pool_edge = _pool_edge(sev)
    if pool_edge:
        et, _, eid = pool_edge.partition("|")
        items = [it for it in items if ((it.get("t") or ""), (it.get("id") or "")) >= (et, eid)]
    newer = bool(after)
    cur = after if newer else before
    if cur:
        ct, _, cid = cur.partition("|")
        cid = cid or ("" if newer else "~")
        def _key(it):
            return (it.get("t") or "", it.get("id") or "")
        if newer:
            items = [it for it in items if _key(it) > (ct, cid)]
            items.sort(key=lambda it: (it.get("t") or "", it.get("id") or ""))
        else:
            items = [it for it in items if _key(it) < (ct, cid or "~")]
            items.sort(key=lambda it: (it.get("t") or "", it.get("id") or ""), reverse=True)
        if not items:
            return None
    else:
        items.sort(key=lambda it: (it.get("t") or "", it.get("id") or ""), reverse=True)
    limit = max(1, min(MAXL, int(limit)))
    more = len(items) > limit
    rows = items[:limit]
    if newer:
        rows.reverse()
    if not rows:
        return None    # Dec 2 2026 (pt328u): same as _page_from_pool, an empty in-memory slice falls through to SQLite
    edge = (rows[0] if newer else rows[-1]) if rows else None
    nxt = f"{edge['t']}|{edge['id']}" if edge else None
    # A window hit is never the true end (there may be older rows in SQLite past this cache).
    return {"items": rows, "next": nxt if (more or edge) else None, "end": not (more or edge),
            "dir": "newer" if newer else "older", "limit": limit, "warm": True}

def _page_from_cached_window(before=None, after=None, limit=100, q="", bg=False, lat=None, lon=None, r_mi=None,
                             sev=None, cats=None, regs=None, time_win=None):
    """Serve a first/nearby page from the pool or a warm cached first page without opening SQLite."""
    if bg:
        return None
    windows = []
    if _POOL.get("items"):
        windows.append(list(_POOL["items"]))
    for lim in (250, 100):
        key = _pkey(None, None, lim, "", False, None, None, None, None, None, None, None)
        hit = _PC["v"].get(key)
        if hit and hit.get("items"):
            windows.append(list(hit["items"]))
    # Merge unique rows so a cursor near the edge of one window can still be served from another.
    seen, merged = {}, []
    for w in windows:
        for it in w:
            i = (it or {}).get("id")
            if i and i not in seen and not _item_junk(it):
                seen[i] = it
                merged.append(it)
    if len(merged) < 8:
        return None
    return _filter_item_list(merged, before, after, limit, q, bg, lat, lon, r_mi, sev, cats, regs, time_win)

def _depth_page(before=None, after=None, limit=100, q="", bg=False, lat=None, lon=None, r_mi=None,
                sev=None, cats=None, regs=None, time_win=None):
    """Dec 1 2026 (Matt pt156u/pt157u, "It's a ghost town"): a Type or Region filter is one indexed read of the depth store
    (wire_depth.db: every public live row, the 2024-2026 archive and 60 days of every free feed, with k / g precomputed) merged
    with the 2000-2024 archive's indexed k / g columns. None when it does not apply (search, background list, near-me) or the
    store is not ready, so the previous path still runs."""
    if q or bg or lat is not None:
        return None
    cats = _keys(cats, _CAT_KEYS); regs = _keys(regs, _REG_KEYS)
    if not cats and not regs:
        return None
    try:
        import wire_depth as WD
        if not WD.ready():
            return None
    except Exception:
        return None
    limit = max(1, min(MAXL, int(limit)))
    newer = bool(after)
    cur = after if newer else before
    ct = cid = None
    if cur:
        ct, _, cid = cur.partition("|"); cid = cid or ("" if newer else "~")
    rs = rank_set(sev)
    rng = _rank_span(rs)
    rset = None if (rng or not rs) else rs
    cut = _time_cut(time_win)
    want = limit + 1
    try:
        got = WD.query(cats, regs, rng, cut, ct, cid, newer, want + 20, rset=rset)
    except sqlite3.Error:
        return None
    d_full = len(got) >= want + 20
    rows = [it for it in got if not _item_junk(it)]
    a_full = False
    a2 = _adb()
    if a2 is not None:
        try:
            op, order = (">", "ASC") if newer else ("<", "DESC")
            w, a = ["watchlist IN (0,1)"], []
            if cats: w.append(f"k IN ({','.join('?' * len(cats))})"); a += sorted(cats)
            if regs: w.append(f"g IN ({','.join('?' * len(regs))})"); a += sorted(regs)
            if rng: w.append("rank IS NOT NULL AND rank BETWEEN ? AND ?"); a += [rng[0], rng[1]]
            if cut: w.append(f"{_ATCOL} >= ?"); a.append(cut)
            if ct: w.append(f"({_ATCOL}{op}? OR ({_ATCOL}=? AND id{op}?))"); a += [ct, ct, cid]
            sql = (f"SELECT {_ARCH2_COLS} FROM stories WHERE {' AND '.join(w)} ORDER BY {_ATCOL} {order}, id {order} LIMIT ?")
            ar = a2.execute(sql, [*a, want]).fetchall()
            a_full = len(ar) >= want
            for r in ar:
                if not _public_row(r, True):
                    continue
                it = _item(r, True, warm_budget=[0])
                if r["ak"]: it["k"] = r["ak"]
                if r["ag"]: it["g"] = r["ag"]
                rows.append(it)
        except sqlite3.Error:
            pass
        finally:
            a2.close()
    seen, tk, out = set(), set(), []
    rows.sort(key=lambda it: (it.get("t") or "", it.get("id") or ""), reverse=not newer)
    for it in rows:
        i = it.get("id")
        if not i or i in seen:
            continue
        h = re.sub(r"[^a-z0-9]+", " ", (it.get("h") or "").lower()).strip()[:90]
        if h and h in tk:
            continue
        seen.add(i); tk.add(h); out.append(it)
    more = len(out) > limit or d_full or a_full
    items = out[:limit]
    if newer:
        items.reverse()
    edge = (items[0] if newer else items[-1]) if items else None
    nxt = f"{edge['t']}|{edge['id']}" if edge and more else None
    return {"items": items, "next": nxt, "end": nxt is None, "dir": "newer" if newer else "older", "limit": limit, "depth": True}

def page(*a, **kw):
    """Every item a page returns carries the t288u tags (stored hub rows and cached pages included)."""
    return _tag_out(_page_impl(*a, **kw))

def _page_impl(before=None, after=None, limit=100, q="", bg=False, lat=None, lon=None, r_mi=None,
         sev=None, cats=None, regs=None, time_win=None):
    """Page matching public rows. Cached 3 s; a stale copy (up to 20 s) is served while the warm thread rebuilds
    it, so a request rarely builds. Row tags and the public gate come from memory (see the speed layer above)."""
    sev = norm_sev(sev)    # Dec 2 2026: "hi", "7+", "7,8,9,10" and ranks=7-10 share one cache key
    args = (before, after, limit, q, bg, lat, lon, r_mi, sev, cats, regs, time_win)
    key = _pkey(*args)
    now = time.time()
    hit = _PC["v"].get(key)
    age = now - _PC["t"].get(key, 0)
    if len(_PA) > 96:
        _PA.clear()
    _PA[key] = (args, now)
    if hit is not None:
        # Drop clerical junk that was cached before the new filter (Matt t140u).
        items = [it for it in (hit.get("items") or []) if not _item_junk(it)]
        if len(items) != len(hit.get("items") or []):
            hit = dict(hit, items=items)
        if hit.get("items") or hit.get("end"):
            if age < _PC_TTL:
                return hit
            if age < _PC_STALE and _warm_alive():
                return hit
            if age < _PC_HARD and _warm_alive():
                return hit      # Nov 27 2026: a rebuild under load took 8-22 s and blocked the visitor; the warm thread is already rebuilding it
    start_warm()
    dp = _depth_page(*args)
    if dp is not None:
        return _pstore(key, dp)
    pooled = _page_from_pool(*args)
    if pooled is not None:
        return _pstore(key, pooled)
    # Uncached cursors (every "load older" request) and odd limits used to call _page_build
    # on the request path, which blocked 5–12 s on a locked UNION view (Matt t140u).
    if not _warming():
        sliced = _page_from_cached_window(*args)
        if sliced is not None and sliced.get("items"):
            return _pstore(key, sliced)
        prev_to = getattr(_TL, "db_timeout", None)
        _TL.db_timeout = 0.25
        try:
            out = _page_build(*args)
        except sqlite3.Error:
            if sliced is not None:
                return sliced
            if hit is not None and hit.get("items"):
                return hit
            lg = _lg_page()
            if lg and not (before or after or q or bg or cats or regs or sev or time_win or lat is not None):
                return lg
            out = {"items": [], "next": before or after, "end": False, "dir": "newer" if after else "older", "limit": limit, "busy": True}
        finally:
            _TL.db_timeout = prev_to
        return _pstore(key, out)
    out = _page_build(*args)
    return _pstore(key, out)

# ---- the one warm thread (name has no "loop": render_app's thread guard counts those)
_STD = [dict(limit=250), dict(limit=250, sev="hi"), dict(limit=250, sev="mid"), dict(limit=250, sev="lo"),
        dict(limit=100), dict(limit=100, sev="hi"), dict(limit=100, sev="mid"), dict(limit=100, sev="lo")]
_REQ_EVERY = max(1.0, float(os.environ.get("BN_WIRE_WARM_REQ_S", "4") or 4))   # Dec 3 2026: was a flat 2 s
_STD_KEYS = {}      # key -> args of the pages the warm thread always keeps fresh, even with no recent request

def start_warm():
    if os.environ.get("BN_WIRE_WARM", "1") == "0" or _warm_alive():
        return
    with _WARM_LK:
        if _warm_alive():
            return
        t = threading.Thread(target=_warm_main, name="bn-wire-warm", daemon=True)
        _WARM["thread"] = t
        t.start()

def _warm_main():
    _TL.warm = True
    while True:
        try:
            _warm_cycle()
        except Exception as ex:
            _WARM["err"] = f"{type(ex).__name__}: {ex}"[:160]
        time.sleep(1.0)

_PSIG = {}
_WARM_IDLE_S = float(os.environ.get("BN_WIRE_WARM_IDLE_S", "20") or 0)
def _warm_sig():
    """Fingerprint of everything a Wire page is built from; None = unknown (always rebuild)."""
    if _WARM_IDLE_S <= 0: return None
    try:
        ws = None
        try:
            import story_writer as _SW
            ws = _SW._notes_sig(_SW.cfg()["db"])
        except Exception:
            ws = None
        snap = _SNAP.get("s") or {}
        mp = snap.get("maps") or ({}, {}, {})
        return (_fsig(DB), _fsig(HDB), _fsig("adb"), ws, _V_STATS.get("evals"), _V_REL.get("n"), len(_VR), len(_XC),
                bool(snap.get("gate_on")), len(snap.get("brief") or ()), len(snap.get("ready") or ()), len(snap.get("np") or ()),
                tuple((len(x), hash(frozenset(x))) for x in mp if isinstance(x, dict)))
    except Exception:
        return None

def _warm_cycle():
    now = time.time()
    s = _SNAP.get("s")
    if s is None or now - s["t"] >= _SNAP_TTL:
        _snap_refresh(block=True)
    # 1. keep the standard pages fresh (every ~6 s) and rebuild pages asked for in the last 3 minutes (every ~2 s)
    for a in _STD:
        args = (None, None, a.get("limit", 100), "", False, None, None, None, a.get("sev"), None, None, None)
        _STD_KEYS[_pkey(*args)] = args
    # pages with a category/region/near filter can scan the whole history (up to _SCAN_BUDGET_S): rebuild those less often
    # Dec 2 2026 (CD-26 phase 3): every page asked for in the last 3 minutes was rebuilt every 2 s (up to 96 pages: crawlers and
    # paging create many one-off keys), the largest remaining CPU use on the web node. A page nobody has asked for in the last 20 s
    # now refreshes every 8 s and after 60 s every 20 s (a request still gets a copy <= 20 s old, the existing stale bound, and a
    # request for a page older than that rebuilds it). Standard pages build first, requested pages most recent first.
    # BN_WIRE_WARM_DECAY=0 restores the flat 2 s.
    decay = os.environ.get("BN_WIRE_WARM_DECAY", "1") != "0"
    def _every(args, last):
        base = 30.0 if (args[9] or args[10] or args[5] is not None) else _REQ_EVERY
        if not decay: return base
        idle = now - last
        return max(base, 20.0 if idle > 60 else 8.0 if idle > 20 else 0.0)
    req = sorted(((k, args, last) for k, (args, last) in list(_PA.items()) if now - last <= 180), key=lambda x: -x[2])
    todo = {}
    # Dec 3 2026 (Matt t451u, perf): idle_skips stayed 0 (the live DB changes every few seconds), so every standard page was rebuilt
    # every 6 s and every requested page every 2 s. 10 s / 4 s keeps the Wire well inside its 20 s stale bound with about half the
    # rebuilds. BN_WIRE_WARM_STD_S / BN_WIRE_WARM_REQ_S restore 6 / 2.
    std_every = max(1.0, float(os.environ.get("BN_WIRE_WARM_STD_S", "10") or 10))
    for k, args in _STD_KEYS.items():
        todo[k] = (args, std_every)
    for k, args, last in req:
        todo.setdefault(k, (args, _every(args, last)))
    sig = _warm_sig()
    duty = float(os.environ.get("BN_WIRE_WARM_DUTY", "1.0") or 0)
    for key, (args, every) in todo.items():
        if now - _PC["t"].get(key, 0) < every:
            continue
        # Dec 2 2026 (CD-26): nothing a page is built from changed since this page's last build (databases, write-ups, validator,
        # releases, tag cache): keep the copy up to _WARM_IDLE_S instead of rebuilding it every 2-6 s
        if sig is not None and _PSIG.get(key) == sig and now - _PC["t"].get(key, 0) < _WARM_IDLE_S:
            _WARM["idle_skips"] = _WARM.get("idle_skips", 0) + 1
            continue
        t0 = time.time()
        try:
            _pstore(key, _page_build(*args))
            _PSIG[key] = sig
        except sqlite3.Error as ex:
            _WARM["err"] = "page: " + str(ex)[:120]
        dt = time.time() - t0
        _WARM["builds"] = _WARM.get("builds", 0) + 1; _WARM["build_s"] = round(_WARM.get("build_s", 0.0) + dt, 2)
        # a requested (non-standard) page never takes more than duty/(1+duty) of the thread's time; standard pages are not slowed
        time.sleep(0.01 if (key in _STD_KEYS or duty <= 0) else min(2.0, max(0.01, dt * duty)))
    # 1b. keep the preloaded filter pool fresh (200+ per major filter, served in milliseconds)
    if now - _POOL.get("at", 0) > 20 or not _POOL.get("ready"):
        try:
            _pool_refresh()
        except Exception as ex:
            _POOL["err"] = f"{type(ex).__name__}: {ex}"[:160]
    # 2. fill the per-row tag cache a slice at a time (newest public live rows, then every rank 7+ row)
    _warm_rows(25)
    # 3. once per boot, prime every category page (the first filtered page after a boot took 22 s cold); one per cycle
    if _V_STATS.get("warmed") or not _v_on():
        _prime_cats()

_PRIMED = set()
def _prime_cats():
    for key in [c[0] for c in CATS]:
        if key in _PRIMED:
            continue
        _PRIMED.add(key)
        for lim in (100, 250):
            args = (None, None, lim, "", False, None, None, None, None, key, None, None)
            try:
                _pstore(_pkey(*args), _page_build(*args))
            except Exception as ex:
                _WARM["err"] = "prime: " + str(ex)[:120]
        return

def _warm_rows(n):
    c = _ro(DB)
    try:
        newest = list(c.execute(f"SELECT {_LIVE_COLS} FROM clusters WHERE {_wl_sql()} AND cluster_id NOT LIKE 'h-%' ORDER BY {_TCOL} DESC, cluster_id DESC LIMIT 700"))
        hi = list(c.execute(f"SELECT {_LIVE_COLS} FROM clusters WHERE {_wl_sql()} AND rank>=7 AND cluster_id NOT LIKE 'h-%' ORDER BY {_TCOL} DESC LIMIT 400"))
    finally:
        c.close()
    seen, rows = set(), []
    for r in newest + hi:
        if r["id"] not in seen:
            seen.add(r["id"]); rows.append(r)
    done = 0
    now = time.time()
    for r in rows:
        if done >= n:
            break
        e = _XC.get(r["id"])
        if e is not None and now - e[2] < _XC_TTL:
            continue
        if not _public_row(r, False, strict=False):
            continue
        try:
            _item(r, False, compute=True)            # fills _XC (rows with fewer than 3 tags too)
            if e is not None:
                pass
        except Exception:
            pass
        done += 1
        time.sleep(0.01)
    _warm_bake(rows[:150])
    if _v_on():
        _warm_old_photos(rows[:300])
        try:
            c = _ro(DB)
            try:
                win = list(c.execute(f"SELECT {_LIVE_COLS} FROM clusters WHERE {_wl_sql()} AND first_seen >= ? AND cluster_id NOT LIKE 'h-%' "
                                     f"ORDER BY first_seen DESC LIMIT 3000", (_v_cutoff(),)))
            finally:
                c.close()
        except sqlite3.Error:
            win = []
        _warm_validate(win or rows[:700])

def _warm_bake(rows):
    """Queue card bakes the way story_writer.allow() used to on every list call, once per story per 10 minutes."""
    try:
        import wire_check as WC
        if not WC.story_cards_on():
            return
    except Exception:
        return
    now = time.time()
    try:
        import share_card
    except Exception:
        return
    for r in rows:
        cid = r["id"]
        if now - _WARM["baked"].get(cid, 0) < 600 or not _public_row(r, False, strict=False):
            continue
        _WARM["baked"][cid] = now
        try:
            if not share_card.card_baked(cid):
                share_card.bake_card(cid)
        except Exception:
            pass
    if len(_WARM["baked"]) > 2000:
        _WARM["baked"].clear()

# ------------------------------------------------------------------ pre-publish validator (Nov 25 2026, Matt 9:28 PM ET, pt1925u)
# Every live row is checked by wire_check in the warm thread (never in a request): category vs text, photo vs category,
# location sanity, 3-5 rule-passing tags, headline, and a finished photo card. Only a passing row is public (list, realtime
# stream, Post on X). Deterministic fixes are applied (category, headline tail, location, tags; a wrong stored photo is
# deleted so the photo worker picks the category photo again); anything else is held until it passes.
_VR = {}        # cid -> verdict {"ok", "k", "h", "loc", "lat", "lon", "why", "at", "sig"}
_VT = {}        # cid -> validated tags actually in the Post on X text
_VDEL = {}      # cid -> last time a wrong stored photo was deleted (once an hour)
_VWARM = {}     # cid -> last photo-card request (once every 3 min)
_V_STATS = {"evals": 0, "ok": 0, "held": {}, "fixed": {}, "last": 0.0, "err": ""}
_V_CYC = {"del": 0, "warm": 0}
_V_REL = {"last": 0.0, "ids": [], "n": 0, "times": []}
_V_PACE_S = float(os.environ.get("BN_WIRE_PACE_S", "15") or 15)
_V_RECHECK_S = 15.0       # a held row is re-checked this often; a passing row every 5 minutes
_V_TAG_RECHECK_S = 45.0   # tag holds are a free recompute; 5 min was too slow for a ~1 min public target
_V_BUDGET_S = 1.5
_CN = None

def _v_on():
    try:
        import wire_check as WC
        return WC.on()
    except Exception:
        return False

_KF = {}
def _kfix(cid, k, h, text=""):
    """Stateless category fix (wire_check.category) for rows outside the validator window; cached per row."""
    v = _KF.get(cid)
    if v is not None and v[0] == k:
        return v[1]
    try:
        import wire_check as WC
        out = WC.category(k, h, text)
    except Exception:
        out = k
    if len(_KF) > 40000:
        _KF.clear()
    _KF[cid] = (k, out)
    return out

def _v_cutoff():
    h = float(os.environ.get("BN_WIRE_VALIDATE_H", "24") or 24)
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - h * 3600))

def _vk(r, title, archive):
    k = cat_key(r["category"], title, archive)
    if not archive:
        e = _VR.get(r["id"])
        if e is not None:
            return e["k"]
        if _v_on():
            return _kfix(r["id"], k, headline(title))
    return k

def _country_names():
    global _CN
    if _CN is None:
        try:
            import x_share
            _CN = {k.lower() for k in x_share._COUNTRIES} | {str(v).lower() for v in x_share._COUNTRIES.values()}
        except Exception:
            _CN = set()
    return _CN

def _v_eval(r, now):
    import wire_check as WC
    cid = r["id"]
    if len(_VT.get(cid) or []) < 3:
        _XC.pop(cid, None)                      # force _xu_build; empty/short tags were cached and never retried
        _VT.pop(cid, None)
    d = _item(r, False, compute=True, apply_verdict=False)  # fills tags; check the current headline, not a stale thin verdict
    if not d.get("xu"):
        _XC.pop(cid, None); d = _item(r, False, compute=True, apply_verdict=False)
    choice, has = WC.photo_state(cid)
    v = WC.check(d, choice=choice, has_photo=has, country_names=_country_names())
    why = list(v.get("reasons") or [])
    tg = _VT.get(cid) or []
    if len(tg) < 3:
        why.append("tags")
    if v.get("error"):
        why.append("validator-error")
    pv = v.get("photo") or ""
    cards = True
    try:
        import wire_check as _WC
        cards = _WC.story_cards_on()
    except Exception:
        cards = False
    if cards and pv.startswith("bad") and now - _VDEL.get(cid, 0) > 3600 and _V_CYC["del"] < 6:
        _V_CYC["del"] += 1
        _VDEL[cid] = now
        try:
            import story_photo, share_card
            story_photo.delete_stored_photo(cid)
            share_card._BAKED.discard(cid)
        except Exception:
            pass
        _VWARM.pop(cid, None)
    if cards and (not has or pv.startswith("bad")) and now - _VWARM.get(cid, 0) > 180 and _V_CYC["warm"] < 8:
        _VWARM[cid] = now; _V_CYC["warm"] += 1          # bounded: share_card.warm keeps at most 20 photo jobs in flight
        try:
            import share_card
            share_card.warm(cid)                # the paced photo worker builds the licensed photo card
        except Exception:
            pass
    for f in v.get("fixes") or []:
        _V_STATS["fixed"][f.split(":")[0]] = _V_STATS["fixed"].get(f.split(":")[0], 0) + 1
    ok = not why
    prev = _VR.get(cid)
    if ok and not (prev and prev["ok"]):
        # Matt 9:54 PM ET: a steady stream, one or two at a time. A fresh arrival (first seen in the last 30 min) is released
        # at most one every _V_PACE_S; a scan batch that becomes ready together streams out over a minute or two instead of landing
        # as one block. Older rows (boot warm-up) are released at once.
        fs = r["fs"] if "fs" in r.keys() else None
        fresh = bool(fs) and fs >= time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 1800))
        if fresh and _V_STATS.get("warmed") and now - _V_REL["last"] < _V_PACE_S:
            ok = False; why = ["paced"]
        elif fresh:
            _V_REL["last"] = now
        if ok:
            _V_REL["ids"].append(cid)
    _VR[cid] = {"ok": ok, "k": v.get("k") or d["k"], "h": v.get("h") or d["h"], "loc": v.get("loc", d["loc"]),
                "lat": v.get("lat"), "lon": v.get("lon"), "why": why, "at": now, "photo": pv}
    _V_STATS["evals"] += 1
    return ok

_OLDW = {}
def _warm_old_photos(rows):
    """Rows outside the validator window are public without a verdict; ask the paced photo worker for their photo cards
    too (newest first, 4 per cycle, each row once per 30 min) so older Wire items stop sharing the text fallback."""
    import share_card, wire_check as WC
    if not WC.story_cards_on():
        return
    # fresh stories first: only when the validator window has almost no rows waiting for a card
    if sum(1 for e in list(_VR.values()) if "no-photo-card" in e["why"]) > 20:
        return
    now = time.time(); n = 0; cut = _v_cutoff()
    for r in rows:
        if n >= 2:
            break
        fs = r["fs"] if "fs" in r.keys() else None
        if fs and fs >= cut:
            continue
        cid = r["id"]
        if now - _OLDW.get(cid, 0) < 1800 or not _public_row(r, False, strict=False):
            continue
        _OLDW[cid] = now
        try:
            if not WC.photo_state(cid)[1]:
                share_card.warm(cid); n += 1
        except Exception:
            pass
    if len(_OLDW) > 20000:
        _OLDW.clear()

_V_QUICK = {"no-photo-card", "paced", "photo-check-error", "validator-error", "photo-bad"}

def _warm_validate(rows):
    if not _v_on():
        return
    now = time.time(); t0 = now
    _V_CYC["del"] = 0; _V_CYC["warm"] = 0
    _V_STATS["window"] = len(rows)                 # Nov 29 2026: the Review box's real fill = rows with a verdict / rows in the window
    # Nov 25 10:40 PM: held rows re-checked every 15 s ate the whole budget, so most rows of the last 24 h were never
    # checked (and stayed hidden). Order: never-checked rows (newest first), then due re-checks. Only holds that can clear
    # by themselves (photo card building, pacing) re-check every 15 s; tag/category/headline holds re-check every 5 min.
    new_rows, due = [], []
    for r in rows:
        e = _VR.get(r["id"])
        if e is None:
            new_rows.append(r)
            continue
        reasons = [w.split(":")[0] for w in e["why"]]
        quick = all(w in _V_QUICK for w in reasons)
        tag_hold = (not e["ok"]) and any(w == "tags" or w.startswith("tags") for w in reasons)
        thin_hold = (not e["ok"]) and any(w == "thin-headline" or w.startswith("thin-headline") for w in reasons)
        if e["ok"] or (not quick and not tag_hold and not thin_hold):
            interval = 300.0
        elif tag_hold or thin_hold:
            interval = _V_TAG_RECHECK_S
        else:
            interval = _V_RECHECK_S
        if now - e["at"] >= interval:
            due.append(r)
    budget = _V_BUDGET_S * (3 if new_rows else 1)
    complete = True
    for r in new_rows + due:
        if time.time() - t0 > budget:
            complete = False
            break
        if not _public_row(r, False, strict=False):
            continue
        try:
            _v_eval(r, now)
        except Exception as ex:
            _V_STATS["err"] = f"{type(ex).__name__}: {ex}"[:160]
    held = {}
    for e in list(_VR.values()):
        for w in e["why"]:
            held[w.split(":")[0]] = held.get(w.split(":")[0], 0) + 1
    if not _V_STATS.get("warmed") and complete:
        _V_STATS["warmed"] = True                      # one full pass done: from now on fresh releases are paced
    rel, _V_REL["ids"] = _V_REL["ids"], []
    if rel:
        _release(rel)
    errs = held.get("photo-check-error", 0) + held.get("validator-error", 0)
    # fail open (logged in /api/wire_tl/vstatus) only when the checker itself is broken, never for real failures
    _V_STATS["degraded"] = len(_VR) >= 20 and errs > 0.8 * len(_VR)
    _V_STATS["held"] = held; _V_STATS["ok"] = sum(1 for e in list(_VR.values()) if e["ok"]); _V_STATS["last"] = now
    if len(_VR) > 6000:
        for k in sorted(_VR, key=lambda k: _VR[k]["at"])[:2000]:
            _VR.pop(k, None); _VT.pop(k, None)

def _release(ids):
    """Event-driven publish: a row that just passed is pushed to open pages now (realtime stream), not on the next poll."""
    with _PC_LK:
        for k in list(_PC["t"]):
            _PC["t"][k] = 0.0                          # next list read rebuilds, so the poll the event triggers sees the row
    _POOL["at"] = 0.0                                  # rebuild the preloaded filter pool on the next warm cycle
    # Drop the cluster snapshot too so /api/wire_tl is current within seconds, not a 20–60 s warm-cache lag.
    s = _SNAP.get("s")
    if s is not None:
        s["t"] = 0.0
    now = time.time()
    _V_REL["n"] += len(ids); _V_REL["times"] = [t for t in _V_REL["times"] if now - t < 3600] + [now] * len(ids)
    hm = sys.modules.get("heat3")          # CD-109: the map's Wire index re-reads the head of the Wire on every release
    if hm is not None:
        try: hm.wire_released(ids)
        except Exception: pass
    rt = sys.modules.get("realtime")
    if rt is not None and _V_STATS.get("warmed"):
        try:
            if rt.on():
                rt.announce(ids, src="release")
        except Exception as ex:
            _V_STATS["err"] = "release: " + str(ex)[:120]

def validator_status():
    return {"on": _v_on(), "degraded": bool(_V_STATS.get("degraded")), "checked": len(_VR), "public": _V_STATS["ok"], "held_by_reason": _V_STATS["held"],
            "fixed": _V_STATS["fixed"], "evals": _V_STATS["evals"], "released_total": _V_REL["n"],
            "released_last_hour": len([t for t in _V_REL["times"] if time.time() - t < 3600]), "pace_s": _V_PACE_S, "last": _V_STATS["last"], "err": _V_STATS["err"]}

def xu_for_id(cid):
    """Post-on-X URL for one live row (the timeline asks when a row was not pre-warmed). Computed once, then cached."""
    if not re.match(r"^[A-Za-z0-9_.:\-]{1,80}$", cid or ""):
        return ""
    c = _ro(DB)
    try:
        rows = list(c.execute(f"SELECT {_LIVE_COLS} FROM clusters WHERE {_wl_sql()} AND cluster_id=?", (cid,)))
    finally:
        c.close()
    if not rows or not _public_row(rows[0], False):
        return ""
    return _item(rows[0], False, compute=True).get("xu", "")

def items_for(ids):
    """Wire items (same shape as /api/wire_tl) for these live cluster ids, newest first. Used by the realtime stream (realtime.py)."""
    ids = [i for i in dict.fromkeys(ids or []) if i][:500]
    if not ids: return []
    c = _ro(DB)
    try: rows = list(c.execute(f"SELECT {_LIVE_COLS} FROM clusters WHERE {_wl_sql()} AND cluster_id IN ({','.join('?' * len(ids))})", ids))
    finally: c.close()
    rows.sort(key=lambda r: (r["t"] or "", r["id"]), reverse=True)
    rows = [r for r in rows if _public_row(r, False)]
    _wb = [20]
    return [_item(r, False, warm_budget=_wb) for r in rows]

def bust_meta():
    """Forget the cached meta (totals) so the next read rebuilds it (realtime.py calls this at most every 2 minutes)."""
    with _LK: _M["t"] = 0

_FR_LK = threading.Lock()
_FR_BUDGET_S = float(os.environ.get("BN_FRESH_BUDGET_S", "2.5"))     # Dec 5 2026: 4.5 s budget + a cold page() read made the first refresh after a deploy 8.5 s


def _fresh_page(args):
    """The refresh button's page: rebuilt from the database inside a budget, else the cached page. One rebuild at a time (a second tap while one is
    running just reads the cache). Returns None when the caller should read the cache."""
    key = _pkey(*args)
    box, done = {}, threading.Event()

    def run():
        try:
            try: _snap_refresh(block=False)
            except Exception: pass
            out = _tag_out(_pstore(key, _page_build(*args)))
            _PA[key] = (args, time.time())
            try: out["scan"] = pipeline_stats(force=True) if pipeline_on() else scan_stats()
            except Exception: pass
            box["out"] = out
        except Exception as ex:
            box["err"] = ex
        finally:
            done.set()
            try: _FR_LK.release()
            except Exception: pass

    if not _FR_LK.acquire(blocking=False):
        return None                      # a rebuild is already running: serve the cache
    try:
        threading.Thread(target=run, name="bn-wire-fresh", daemon=True).start()
    except Exception:
        try: _FR_LK.release()
        except Exception: pass
        return None
    if done.wait(_FR_BUDGET_S) and "out" in box:
        return box["out"]
    if "err" in box and isinstance(box["err"], sqlite3.Error):
        return None
    try:     # past the budget: the freshest copy already in memory, at once (any age; the rebuild running now lands in the cache for the next read)
        hit = _PC["v"].get(key)
        if hit is not None and (hit.get("items") or hit.get("end")):
            return dict(_tag_out(hit), stale=1)
    except Exception:
        pass
    out = page(*args)
    try: out = dict(out, stale=1)
    except Exception: pass
    return out


def bust_pages():
    """Drop cached Wire pages, the gate snapshot, and totals so the next list read is from the database."""
    with _PC_LK:
        _PC["v"].clear(); _PC["t"].clear()
    s = _SNAP.get("s")
    if s is not None:
        s["t"] = 0.0
    bust_meta()
    bust_pipe()

def scan_stats():
    """Real last-scan counts for the Refresh fallback line. Never invents rows or bypasses the publish gate."""
    out = {"last_scan": None, "sources": 0, "ok_sources": 0, "failed_sources": 0, "fetched": 0, "new_items": 0, "in_review": 0}
    try:
        c = _ro(DB)
        try:
            r = c.execute("SELECT finished, started, fetched, new_items, ok_sources, failed_sources FROM scans "
                          "WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        finally:
            c.close()
        if r:
            out["last_scan"] = r["finished"]
            ok = int(r["ok_sources"] or 0)
            bad = int(r["failed_sources"] or 0)
            out["ok_sources"] = ok
            out["failed_sources"] = bad
            out["sources"] = ok + bad
            out["fetched"] = int(r["fetched"] or 0)
            out["new_items"] = int(r["new_items"] or 0)
    except Exception:
        pass
    held = 0
    h = _V_STATS.get("held") or {}
    if isinstance(h, dict):
        held += sum(int(v or 0) for v in h.values())
    elif isinstance(h, (int, float)):
        held += int(h)
    held += len(_QAH)
    out["in_review"] = held
    return out

def pipeline_on():
    return os.environ.get("BN_WIRE_PIPELINE", "1") != "0"

def _scan_age_s(last_scan):
    if not last_scan:
        return None
    try:
        t = datetime.fromisoformat(str(last_scan).replace("Z", "+00:00")).timestamp()
        return max(0, int(time.time() - t))
    except Exception:
        return None

def _ago_label(age_s):
    if age_s is None:
        return "—"
    age_s = int(age_s)
    if age_s < 45:
        return "just now"
    m = int(round(age_s / 60.0))
    if m < 60:
        return f"{m}m ago"
    h, mm = divmod(m, 60)
    return f"{h}h {mm}m ago"

def _writer_pipeline():
    """Aggregate writer-queue counts only. Never returns titles, spend, keys or job rows."""
    out = {"writing": 0, "cids": set(), "running": 0, "median_s": None}
    try:
        path = os.path.join(BASE, "story_writer.db")
        try:
            import story_writer as SW
            path = SW.cfg().get("db") or path
        except Exception:
            pass
        if not path or not os.path.exists(path):
            return out
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            rows = list(c.execute("SELECT cid, status FROM jobs WHERE status IN ('queued','running')"))
            out["cids"] = {r[0] for r in rows if r[0]}
            out["writing"] = len(rows)
            out["running"] = sum(1 for r in rows if r[1] == "running")
            try:   # typical write time from history: started -> finished of the last 30 done jobs
                d = sorted(x[0] for x in c.execute(
                    "SELECT (julianday(finished)-julianday(started))*86400.0 FROM jobs WHERE status='done' AND started IS NOT NULL AND finished IS NOT NULL ORDER BY id DESC LIMIT 30")
                    if x[0] is not None and 1 <= x[0] <= 900)
                out["median_s"] = d[len(d) // 2] if d else None
            except Exception:
                out["median_s"] = None
        finally:
            c.close()
    except Exception:
        pass
    return out

def _pipe_ready(r):
    """Persistently ready for the Wire, without in-memory validator state.

    Used only by the pipeline strip so Passed/Posted/Review survive a restart and
    never inflate when the validator re-checks already-public rows. Junk filters,
    the write-up gate, and file-backed QA holds are all durable. The in-memory
    _VR verdict is intentionally ignored here.
    """
    if _social_junk(r) or _page_junk(r):
        return False
    try:
        import story_display as _SD
        if _SD.is_roundup(r["title"] if "title" in r.keys() else ""):
            return False
    except Exception:
        pass
    cid = r["id"] if "id" in r.keys() else r["cluster_id"]
    if _QAH and cid in _QAH:
        return False
    try:
        return bool(_gate_ok(cid))
    except Exception:
        return False

def _pipeline_hour(writing_cids=None):
    """Last-hour crop from blackout.db. passed == posted: first_seen of persistently ready rows.

    Review is the same crop that is not yet ready, minus any cid currently in the writer queue.
    Headlines are complete (never cut with an ellipsis).
    """
    writing_cids = set(writing_cids or ())
    cutoff = datetime.fromtimestamp(time.time() - 3600, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    posted, review, headlines = 0, 0, []
    try:
        c = _ro(DB)
        try:
            rows = list(c.execute(
                f"SELECT {_LIVE_COLS} FROM clusters WHERE {_wl_sql()} AND first_seen > ? "
                "ORDER BY first_seen DESC, cluster_id DESC LIMIT 400",
                (cutoff,),
            ))
        finally:
            c.close()
        for r in rows:
            if _social_junk(r) or _page_junk(r):
                continue
            cid = r["id"] if "id" in r.keys() else r["cluster_id"]
            if _pipe_ready(r):
                posted += 1
                if len(headlines) < 6:
                    raw = r["title"] if "title" in r.keys() else ""
                    try:
                        al = _alert_rewrite(_clean(raw), r["location"] if "location" in r.keys() and r["location"] else "")
                        h = al[0] if al else headline(_tidy_title(_clean(raw)))
                    except Exception:
                        h = _clean(raw)
                    h = " ".join((h or "").split())
                    if h:
                        headlines.append({"id": cid, "t": r["fs"] or r["t"], "h": h})
            elif cid not in writing_cids:
                review += 1
    except Exception:
        pass
    return {"published": posted, "passed": posted, "in_review": review, "headlines": headlines}

def _published_hour():
    """Backward-compatible helper for tests: (posted_count, headlines)."""
    d = _pipeline_hour()
    return d["published"], d["headlines"]

_PIPE = {"t": 0.0, "extra": None}
_PIPE_LK = threading.Lock()
_PIPE_TTL = 8.0

def bust_pipe():
    with _PIPE_LK:
        _PIPE["t"] = 0.0
        _PIPE["extra"] = None

def _scan_gap_s():
    """Median seconds between the last scan commits (scans table). None when there is not enough history."""
    try:
        c = _ro(DB)
        try:
            ts = [r[0] for r in c.execute("SELECT finished FROM scans WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 9")]
        finally:
            c.close()
        t = []
        for x in ts:
            try: t.append(datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp())
            except Exception: pass
        gaps = sorted(a - b for a, b in zip(t, t[1:]) if a - b > 5)
        return gaps[len(gaps) // 2] if len(gaps) >= 3 else None
    except Exception:
        return None

def _pipeline_extra(force=False):
    now = time.time()
    with _PIPE_LK:
        if not force and _PIPE["extra"] is not None and now - _PIPE["t"] < _PIPE_TTL:
            return _PIPE["extra"]
    wr = _writer_pipeline()
    hour = _pipeline_hour(wr.get("cids"))
    extra = {
        "writing_running": int(wr.get("running") or 0),
        "write_median_s": wr.get("median_s"),
        "scan_gap_s": _scan_gap_s(),
        "writing": int(wr.get("writing") or 0),
        "passed": int(hour.get("passed") or 0),
        "published": int(hour.get("published") or 0),
        "in_review": int(hour.get("in_review") or 0),
        "headlines": hour.get("headlines") or [],
    }
    with _PIPE_LK:
        _PIPE["t"] = time.time()
        _PIPE["extra"] = extra
    return extra

def _on_wire_hour():
    """Rows the public Wire is serving right now that were first seen in the last hour (the standard first page, or the last-good page). None when unknown."""
    try:
        out = _PC["v"].get(_pkey(None, None, 100, "", False, None, None, None, None, None, None, None)) or _lg_page()
        if not out:
            return None
        cut = datetime.fromtimestamp(time.time() - 3600, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return sum(1 for it in (out.get("items") or []) if (it.get("fs") or it.get("t") or "") >= cut)
    except Exception:
        return None

_WSTAGE_P = {"sources": 0.05, "validate": 0.85, "store": 0.92, "package": 0.97}

def _writing_progress(extra):
    """Real progress of the in-flight write-up from story_writer's stage markers: sources 5%, API call 10-78% (seconds in the call against the typical write time
    from history, never past 78%), validate 85%, store 92%, package 97%. Queued but not started: 0. Nothing in flight: None."""
    n = int(extra.get("writing") or 0)
    if n <= 0:
        return {"p": None, "stage": None, "running": 0}
    SW = _sw()
    wp = None
    try:
        wp = SW.write_progress() if SW else None
    except Exception:
        wp = None
    cur = (wp or {}).get("cur")
    if not cur:
        return {"p": 0.0, "stage": "queued", "running": 0}
    st = cur.get("stage"); now = time.time()
    if st == "api":
        med = extra.get("write_median_s") or 30.0
        p = 0.10 + 0.68 * min(1.0, max(0.0, (now - cur.get("api_t", now)) / max(8.0, 0.75 * med)))
    else:
        p = _WSTAGE_P.get(st, 0.05)
    return {"p": round(p, 3), "stage": st, "running": 1}

def pipeline_stats(force=False):
    """Public Wire pipeline snapshot. Scan counts are always live; the rest is cached ~8 s. Never invents numbers.
    Fills (0..1 or None) come from real state only: Review = rows with a validator verdict / rows in the window; Writing = stage markers of the in-flight
    write; Cleared = share of the last hour's intake that cleared; On Wire = rows actually served / rows cleared (waiting ones are held by the 15 s release pace).
    Scanned has no intermediate signal, so it is a pulse (scan_active) and never a percentage."""
    s = scan_stats()
    out = dict(s)
    ex = _pipeline_extra(force=force)
    out.update(ex)
    out["last_scan_age_s"] = _scan_age_s(s.get("last_scan"))
    cleared = int(out.get("passed") or 0)
    out["cleared"] = cleared
    ow = _on_wire_hour()
    on_wire = cleared if ow is None else min(ow, cleared) if cleared else ow
    out["on_wire"] = int(on_wire)
    out["published"] = int(on_wire)               # backward-compatible name
    out["waiting"] = max(0, cleared - int(on_wire))
    win = int(_V_STATS.get("window") or 0)
    rev_p = min(1.0, len(_VR) / win) if win else None
    paced = int((_V_STATS.get("held") or {}).get("paced", 0)) if isinstance(_V_STATS.get("held"), dict) else 0
    out["pace_left_s"] = round(max(0.0, _V_PACE_S - (time.time() - _V_REL["last"])), 1) if paced > 0 else 0
    wr = _writing_progress(ex)
    intake = cleared + int(out.get("in_review") or 0) + int(out.get("writing") or 0)
    gap = ex.get("scan_gap_s"); age = out["last_scan_age_s"]
    rt = sys.modules.get("realtime")
    try:
        mac = bool(rt and rt.ST.get("mac_seen") and time.time() - float(rt.ST["mac_seen"]) < 45)
    except Exception:
        mac = False
    out["scan_active"] = bool(mac and gap and age is not None and age >= 0.9 * gap)
    out["fill"] = {"scanned": None, "review": rev_p, "writing": wr["p"], "cleared": (round(cleared / intake, 3) if intake else None),
                   "wire": (round(out["on_wire"] / cleared, 3) if cleared else None)}
    out["write_stage"] = wr["stage"]
    out["active"] = bool(out["scan_active"] or out["writing"] or out["waiting"])
    try:
        sw = _sw()
        out["wdone"] = int(sw.write_progress().get("done_n", 0)) if sw else 0
    except Exception:
        out["wdone"] = 0
    return out

def hub_item(cid):
    """The public Wire item for one just-released hub row (same gates and serializer as /api/wire_tl), or None."""
    try:
        c = _ro(DB)
        try:
            r = c.execute(f"SELECT {_LIVE_COLS} FROM clusters WHERE cluster_id=?", (cid,)).fetchone()
        finally:
            c.close()
        if not r or not _public_row(r, False):
            return None
        it = _item(r, False, warm_budget=[0])
        return None if _item_junk(it) else it
    except Exception:
        return None

def _hub_bar_on():
    try:
        import wire_hub as _WH
        return _WH.on() and os.environ.get("BN_WIRE_HUBBAR", "1") != "0"
    except Exception:
        return False

def hub_bar_html():
    """Nov 30 2026 (Matt pt83u): one bar, styled like the Refresh button, showing the hub publisher's real stage for the next story
    (/api/wire_tl/pipe). At 100% the page pulls the story that was just inserted. Replaces the 5-box strip and its headline line."""
    try:
        import wire_hub as _WH
        d = _WH.pipe()
    except Exception:
        d = {"p": 0.10, "text": "Connecting to the wire"}
    p = max(0.0, min(1.0, float(d.get("p") or 0)))
    t = E(d.get("text") or "")
    label = '<i class="tl-hb-live" aria-hidden="true"></i>' + t
    return ('<div class="tl-hb" id="tl_hb" role="status" aria-live="polite" data-stage="%s" style="--p:%.1f%%">'
            '<i class="tl-hb-fill" aria-hidden="true"></i>'
            '<span class="tl-hb-a" id="tl_hb_a"><span class="tl-hb-t">%s</span><b class="tl-hb-pc">%d%%</b></span>'
            '<span class="tl-hb-b" id="tl_hb_b" aria-hidden="true"><span class="tl-hb-t">%s</span><b class="tl-hb-pc">%d%%</b></span></div>'
            ) % (E(d.get("stage") or ""), p * 100, label, round(p * 100), label, round(p * 100))

def pipeline_html():
    """Slim live strip in the Wire chrome. Never replaces the story list. Hidden when BN_WIRE_PIPELINE=0."""
    if _hub_bar_on():
        return hub_bar_html()
    if not pipeline_on():
        return ""
    try:
        s = pipeline_stats()
    except Exception:
        s = {"last_scan": None, "fetched": 0, "new_items": 0, "in_review": 0,
             "writing": 0, "passed": 0, "published": 0, "headlines": [], "last_scan_age_s": None}
    fetched = int(s.get("fetched") or 0)
    new_items = int(s.get("new_items") or 0)
    fills = s.get("fill") or {}
    stages = [
        ("scanned", "Scanned", new_items,
         f"{_fmt_n(new_items)} new items in the last scan" + (f" · {_fmt_n(fetched)} read" if fetched else "") + ". Pulses while a scan is likely running; there is no finer signal."),
        ("review", "Review", int(s.get("in_review") or 0), "New items from the last hour not yet cleared. Fill: share of the validator window with a verdict."),
        ("writing", "Writing", int(s.get("writing") or 0), "Write-ups in progress. Fill: the in-flight write's real stage."),
        ("cleared", "Cleared", int(s.get("cleared", s.get("passed")) or 0), "Stories from the last hour that passed the publish gate. Fill: share of the last hour's intake."),
        ("wire", "On Wire", int(s.get("on_wire", s.get("published")) or 0), "Cleared stories the Wire is serving now. Fill: share of cleared stories that are on the Wire."),
    ]
    cells = []
    for key, lab, n, title in stages:
        on = " on" if n else ""
        p = fills.get(key)
        pulse = " pulse" if (key == "scanned" and s.get("scan_active")) else ""
        style = ' style="--p:%d%%"' % round(max(0.0, min(1.0, float(p))) * 100) if p is not None else ""
        cells.append(
            '<div class="tl-pipe-st%s%s" data-k="%s" title="%s"%s>'
            '<b class="tl-pipe-n" data-n="%d">%s</b>'
            '<i class="tl-pipe-dot" aria-hidden="true"></i>'
            '<span class="tl-pipe-l">%s</span></div>'
            % (on, pulse, key, E(title), style, n, E(_fmt_n(n)), lab)
        )
    heads = s.get("headlines") or []
    first = E(heads[0]["h"]) if heads else ""
    ago = _ago_label(s.get("last_scan_age_s"))
    summary = (f"Last scan {ago}. {_fmt_n(new_items)} scanned, "
               f"{_fmt_n(stages[1][2])} in review, {_fmt_n(stages[2][2])} writing, "
               f"{_fmt_n(stages[3][2])} cleared, {_fmt_n(stages[4][2])} on the Wire in the last hour.")
    return (
        '<div class="tl-pipe" id="tl_pipe" role="status" data-scan="%s">'
        '<p class="tl-pipe-sr" id="tl_pipe_sr">%s</p>'
        '<div class="tl-pipe-top"><span class="tl-pipe-k">Last scan</span>'
        '<span class="tl-pipe-ago" id="tl_pipe_ago">%s</span></div>'
        '<div class="tl-pipe-row" id="tl_pipe_row">%s</div>'
        '<p class="tl-pipe-tick" id="tl_pipe_tick"%s><span>%s</span></p>'
        '</div>'
    ) % (E(s.get("last_scan") or ""), E(summary), E(ago), "".join(cells),
         "" if first else " hidden", first)

def count(q="", bg=False):
    words = [w for w in re.split(r"\s+", (q or "").strip()) if w][:6]
    lists = (0, 1, 2) if bg else (0, 1)
    n = 0; lo = hi = None
    c = _ro(DB)
    try:
        qw, qa = _qwhere(words, ("title", "location"))
        std_wl = tuple(lists) == (0, 1)
        r = c.execute(f"SELECT COUNT(*), MIN(first_seen), MAX({_TCOL}) FROM clusters WHERE {_wl_sql() if std_wl else 'watchlist IN (' + ','.join('?' * len(lists)) + ')'}{qw}", [*([] if std_wl else lists), *qa]).fetchone()
        n += r[0] or 0; lo, hi = r[1], r[2]
    finally: c.close()
    h = _hdb()
    if h is not None:
        try:
            qw, qa = _qwhere(words, ("title", "location"))
            r = h.execute(f"SELECT COUNT(*), MIN(t), MAX(t) FROM stories WHERE watchlist IN ({','.join('?' * len(lists))}){qw}", [*lists, *qa]).fetchone()
            n += r[0] or 0
            lo = min([x for x in (lo, r[1]) if x] or [None]) if (lo or r[1]) else None
            hi = max([x for x in (hi, r[2]) if x] or [None]) if (hi or r[2]) else None
        finally: h.close()
    a2 = _adb()
    if a2 is not None:
        try:
            qw, qa = _qwhere(words, ("title", "location"))
            r = a2.execute(f"SELECT COUNT(*), MIN(t), MAX(t) FROM stories WHERE watchlist IN ({','.join('?' * len(lists))}){qw}", [*lists, *qa]).fetchone()
            n += r[0] or 0
            lo = min([x for x in (lo, r[1]) if x] or [None]) if (lo or r[1]) else None
            hi = max([x for x in (hi, r[2]) if x] or [None]) if (hi or r[2]) else None
        finally: a2.close()
    return {"count": n, "earliest": lo, "latest": hi}

_M = {"t": 0, "key": None, "data": None}; _LK = threading.Lock()
def _stamp():
    out = []
    for p in (DB, HDB, os.path.join(BASE, "archive_wire", "wire_archive.db")):
        try: out.append(os.path.getmtime(p))
        except OSError: out.append(0)
    return tuple(out)

def meta():
    st = _stamp()
    with _LK:
        if _M["data"] and time.time() - _M["t"] < 600: return _M["data"]   # 10-minute TTL (the DB changes every scan)
    cats = {k: 0 for k, _, _ in CATS}; regs = {k: 0 for k, _ in REGIONS}; months = {}
    n = 0; lo = hi = None; arch = live = 0
    def take(rows, archive):
        nonlocal n, lo, hi
        for r in rows:
            n += 1; t = r["t"] or ""
            if t:
                lo = t if lo is None or t < lo else lo; hi = t if hi is None or t > hi else hi
                months[t[:7]] = months.get(t[:7], 0) + 1
            cats[cat_key(r["category"], _clean(r["title"]), archive)] += 1
            regs[region_key(r["location"], r["title"], r["lat"], r["lon"])] += 1
    c = _ro(DB)
    try:
        rows = c.execute(f"SELECT first_seen t, title, category, location, lat, lon FROM clusters WHERE {_wl_sql()}").fetchall()
        live = len(rows); take(rows, False)
        bgn = c.execute("SELECT COUNT(*) FROM clusters WHERE watchlist=2").fetchone()[0]
    finally: c.close()
    h = _hdb()
    if h is not None:
        try:
            rows = h.execute("SELECT t, title, category, location, lat, lon FROM stories WHERE watchlist IN (0,1)").fetchall()
            arch = len(rows); take(rows, True)
        finally: h.close()
    a2 = _adb()
    if a2 is not None:        # 2000-2024 archive: SQL aggregates on its precomputed columns (never loads its rows into memory)
        try:
            for k, v in a2.execute("SELECT k, COUNT(*) FROM stories WHERE watchlist IN (0,1) GROUP BY k"): cats[k] = cats.get(k, 0) + v
            for k, v in a2.execute("SELECT g, COUNT(*) FROM stories WHERE watchlist IN (0,1) GROUP BY g"): regs[k] = regs.get(k, 0) + v
            for k, v in a2.execute("SELECT substr(t,1,7), COUNT(*) FROM stories WHERE watchlist IN (0,1) GROUP BY 1"): months[k] = months.get(k, 0) + v
            r = a2.execute("SELECT COUNT(*), MIN(t), MAX(t) FROM stories WHERE watchlist IN (0,1)").fetchone()
            n += r[0]; arch += r[0]
            if r[1]: lo = r[1] if lo is None or r[1] < lo else lo
        finally: a2.close()
    out = {"total": n, "live": live, "archive": arch, "background": bgn, "earliest": lo, "latest": hi,
           "categories": [{"k": k, "label": l, "color": col, "n": cats[k]} for k, l, col in CATS],
           "regions": [{"k": k, "label": l, "n": regs[k]} for k, l in REGIONS],
           "months": sorted(months.items()), "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with _LK: _M.update(t=time.time(), key=st, data=out)
    return out

_BG = {"on": False}
_META_BUILD_LK = threading.Lock()
def meta_cached():
    """Last meta (possibly stale) without blocking the page; refreshes in a short-lived thread when older than 10 minutes."""
    d = _M["data"]
    if (d is None or time.time() - _M["t"] >= 600) and not _BG["on"]:
        _BG["on"] = True
        def run():
            try: meta()
            except Exception: pass
            finally: _BG["on"] = False
        threading.Thread(target=run, daemon=True).start()
    return d or {}

# ------------------------------------------------------------------ server-rendered first page
# Nov 28 2026 (Matt 12:24 AM ET: "User should be greeted with live data. No more loading time."). /wire's HTML already carries the newest
# rows, so the first paint shows current stories with no request, no loader and no animation. They come from the same in-memory page
# the API serves (the warm thread rebuilds it every ~6 s; page() gate, public rows, location fixes and verdicts included), read without
# ever building or waiting. app.js adopts the very same rows as its first page (BN_TL_BOOT), swaps the flow markup for the windowed list
# in one frame, then fetches anything newer in place. Nothing is rendered when the copy is missing or older than _SSR_MAX_AGE.
_SSR_N = 40                    # rows in the first paint (about three screens on a phone, two on a desktop)
_SSR_MAX_AGE = 300.0           # older than this and the page falls back to the client load rather than show stale stories
_SSR = {"src": None, "n": 0, "html": "", "boot": ""}
_SSR_LK = threading.Lock()
_ET = None
def _et():
    global _ET
    if _ET is None:
        from zoneinfo import ZoneInfo
        _ET = ZoneInfo("America/New_York")
    return _ET

def _ssr_dt(t):
    return datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(_et())

def _ssr_rkc(r):
    if r is None: return "rn"
    return "rh" if r >= 7 else "r" + str(max(0, min(6, int(r))))

def _ssr_row(it, cats):
    c = cats.get(it.get("k")) or cats.get("other") or ("Other", "#777")
    r = it.get("r")
    try: tm = "<abbr title=\"Dated by day only\">&mdash;</abbr>" if it.get("do") else E(_ssr_dt(it["t"]).strftime("%-I:%M %p"))
    except Exception: tm = ""
    major = " major" if (r is not None and r >= 7) else ""
    return ('<div class="tl-it%s" role="listitem" style="--c:%s"><button type="button" class="tl-hd" aria-expanded="false"><span class="tl-tm">%s</span>'
            '<span class="tl-nd" aria-hidden="true"></span><span class="tl-tx"><span class="tl-h">%s</span><span class="tl-s%s"><b class="tl-k">%s</b>%s%s</span></span>'
            '<span class="tl-rk %s" title="Rank %s">%s</span></button></div>') % (
        major, E(c[1]), tm, E(it.get("h")), " tl-sa" if it.get("a") else "", E(c[0]),
        '<b class="tl-ar">Archive</b>' if it.get("a") else "", E(it.get("s")) if it.get("s") else "",
        _ssr_rkc(r), "n/a" if r is None else r, "&ndash;" if r is None else r)

def _ssr_render(out):
    """(rows html, boot json) for the first _SSR_N rows of a page. Day labels and times are Eastern, like the client's."""
    items = [_tag_item(it) for it in (out.get("items") or [])[:_SSR_N]]
    if not items: return "", ""
    cats = {k: (l, col) for k, l, col in CATS}
    now = datetime.now(_et()); today = now.date(); yday = today.fromordinal(today.toordinal() - 1)
    parts, last = [], None
    for it in items:
        try: d = _ssr_dt(it["t"])
        except Exception: continue
        if d.date() != last:
            last = d.date()
            lab = "Today" if last == today else "Yesterday" if last == yday else d.strftime("%a, %b ") + str(d.day) + d.strftime(", %Y")
            parts.append('<div class="tl-day"><span>%s</span></div>' % E(lab))
        parts.append(_ssr_row(it, cats))
    full = len(out.get("items") or []) <= _SSR_N
    edge = items[-1]
    boot = {"items": items, "next": out.get("next") if full else "%s|%s" % (edge["t"], edge["id"]), "end": bool(out.get("end")) if full else False}
    return "".join(parts), json.dumps(boot, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

def ssr_first_page():
    """(rows html, boot script, age in ms) from memory only, or None. Never builds a page, never waits on the warm thread."""
    now = time.time()
    cands = []
    if pool_on() and (_POOL.get("ready") or len(_POOL.get("items") or []) >= 20):
        raw = list(_POOL.get("items") or [])
        items = [it for it in raw if not _item_junk(it)]
        if items:
            page = {"items": items[:100], "next": f"{items[min(99,len(items)-1)]['t']}|{items[min(99,len(items)-1)]['id']}" if items else None, "end": False, "dir": "older", "limit": 100, "pool": True}
            cands.append((len(page["items"]), _POOL.get("at") or now, page))
    for lim in (250, 100):
        key = _pkey(None, None, lim, "", False, None, None, None, None, None, None, None)
        hit = _PC["v"].get(key); at = _PC["t"].get(key, 0.0)
        if hit and hit.get("items") and now - at <= _SSR_MAX_AGE:
            items = [it for it in hit["items"] if not _item_junk(it)]
            if items:
                # Keep the same object when nothing was stripped so the SSR fragment can be reused.
                cands.append((len(items), at, hit if len(items) == len(hit["items"]) else dict(hit, items=items)))
    lg = _lg_page()
    if lg and lg.get("items"):
        items = [it for it in lg["items"] if not _item_junk(it)]
        if items:
            cands.append((len(items), _LG["at"], lg if len(items) == len(lg["items"]) else dict(lg, items=items)))
    if not cands:
        return None
    cands.sort(key=lambda x: x[0], reverse=True)
    out, at = cands[0][2], cands[0][1]
    age = time.time() - at
    with _SSR_LK:
        if _SSR["src"] is not out:
            try: html_, boot = _ssr_render(out)
            except Exception: return None
            _SSR.update(src=out, html=html_, boot=boot)
        html_, boot = _SSR["html"], _SSR["boot"]
    if not html_: return None
    return html_, boot, int(age * 1000)


def _fmt_n(n):
    return f"{int(n):,}"

# ------------------------------------------------------------------ page
_FILE = {}
def _file(name):
    p = os.path.join(STATIC, name)
    try: mt = os.path.getmtime(p)
    except OSError: return None
    hit = _FILE.get(name)
    if hit and hit[0] == mt: return hit[1]
    data = open(p, "rb").read(); _FILE[name] = (mt, data); return data

def _ver(name):
    # suffix busts a Cloudflare immutable cache if a previous probe used this mtime as ?v=
    try: return str(int(os.path.getmtime(os.path.join(STATIC, name)))) + "b"
    except OSError: return "0"

def _rt_ver():
    try: return str(int(os.path.getmtime(os.path.join(BASE, "realtime_static", "client.js")))) + "r"
    except OSError: return "0"

def ptr_on():
    """Matt t113u/t164u pull-to-refresh on /wire (banner is built by app.js). BN_WIRE_PTR=0 disables the gesture and the banner."""
    return os.environ.get("BN_WIRE_PTR", "1") != "0"

_PH = {"html": None, "at": 0.0, "busy": False}
_PH_LK = threading.Lock()
_PH_TTL = float(os.environ.get("BN_WIRE_HTML_TTL_S", "6" if os.environ.get("RENDER") else "0") or 0)   # on for the public node only, like wire_depth
_PH_MAX_STALE = float(os.environ.get("BN_WIRE_HTML_STALE_S", "300") or 0)


def _ph_refresh():
    try:
        h = _page_html_build()
        if h:
            _PH["html"], _PH["at"] = h, time.time()
    except Exception:
        pass
    finally:
        _PH["busy"] = False


def page_html():
    """Stale-while-revalidate wrapper (Dec 4 2026, site stability). The /wire document is the same for every visitor, but every request rebuilt it
    (SSR rows, pipeline strip and stats, menu) on the GIL-bound web node: 1 s when idle, 10-25 s whenever the background threads were busy.
    Fresh for BN_WIRE_HTML_TTL_S (6 s on the public node, off elsewhere); older copies are served at once while one background thread rebuilds, up to BN_WIRE_HTML_STALE_S (5 min).
    BN_WIRE_HTML_TTL_S=0 restores a build on every request."""
    if _PH_TTL <= 0:
        return _page_html_build()
    now = time.time()
    h, at = _PH["html"], _PH["at"]
    if h is not None and now - at < _PH_TTL:
        return h
    if h is not None and now - at < _PH_MAX_STALE:
        with _PH_LK:
            go = not _PH["busy"]
            if go:
                _PH["busy"] = True
        if go:
            threading.Thread(target=_ph_refresh, name="bn-wire-html", daemon=True).start()
        return h
    with _PH_LK:   # nothing usable cached: one request builds, the others wait for it and share the result
        h, at = _PH["html"], _PH["at"]
        if h is not None and time.time() - at < _PH_TTL:
            return h
        h = _page_html_build()
        if h:
            _PH["html"], _PH["at"] = h, time.time()
        return h


def _page_html_build():
    start_warm()
    try:
        import wire_v2; menu = wire_v2.menu_html(); w2 = wire_v2.ST
    except Exception:
        menu = ""; w2 = "/wire2/static"
    cfg = {"cats": [{"k": k, "label": l, "color": col} for k, l, col in CATS], "regions": [{"k": k, "label": l} for k, l in REGIONS]}
    v_css, v_js = _ver("app.css"), _ver("app.js")
    title = "The Wire: live threat feed | BLACKOUT.NETWORK"
    desc = "Every signal BLACKOUT.NETWORK has collected, in one timeline."
    try:
        import og
        ogmeta = og.tags(title=title, desc=desc, url="https://blackout.network/wire", key="wire", og_type="website")
    except Exception:
        ogmeta = ""
    ssr = ssr_first_page()
    if not ssr:
        # Nov 29 2026 (Matt 2:32 PM ET: the Wire must never show a status panel): no cached page and no last good page. Build the first page
        # right now (2 s scan budget, same public gate) rather than send an empty shell; the client fetch below still follows.
        try:
            page(limit=250)
            ssr = ssr_first_page()
        except Exception:
            ssr = None
    if ssr:
        ssr_html = '<div class="tl-ssr" id="tl_ssr">' + ssr[0] + '</div>'
        ssr_js = '<script>window.BN_TL_BOOT={"age":%d,"page":%s};</script>' % (ssr[2], ssr[1])
        boot_js = ""
    else:
        ssr_html = ssr_js = ""
        boot_js = ('<script>window.BN_TL_FIRST=fetch("/api/wire_tl?limit=250&_="+Date.now(),'
                   '{credentials:"same-origin",cache:"no-store",headers:{"Cache-Control":"no-store","Pragma":"no-cache"}})'
                   '.then(function(r){if(!r.ok)throw r.status;return r.json()});</script>')
    pipe_html = pipeline_html()
    try:   # Dec 2 2026 (Matt pt328u): the shared colour-coded 0-10 rank filter (same component as the Heat Map)
        import rank_filter as _RF
        rkf_head, rkf_html = _RF.head(), _RF.html("tl_rkf", "Rank, 0 to 10. Pick any mix")
        _RF_RAD, _RF_TIME = _RF.radius_btns("data-r", "tl-chip", None), _RF.time_btns("data-t", "tl-chip")
    except Exception:
        rkf_head, rkf_html = "", ""
        _RF_RAD = '<button type="button" class="tl-chip" data-r="25">25 mi</button>'; _RF_TIME = '<button type="button" class="tl-chip" data-t="all">All</button>'
    pipe_js = ""
    if pipe_html and 'id="tl_pipe"' in pipe_html:
        try:
            raw = json.dumps(pipeline_stats(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
            pipe_js = '<script>window.BN_TL_PIPE=%s;</script>' % raw
        except Exception:
            pipe_js = ""
    return f'''<!doctype html><html lang="en" data-bnt-home data-bn-w2 data-bn-tl data-bntr-foot><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{E(title)}</title><meta name="description" content="{E(desc)}"><link rel="canonical" href="https://blackout.network/wire">
{ogmeta}<meta name="theme-color" content="#000">
<!-- w2: own design system; server.pwa_head skips the shared theme layer when it sees /bnt/theme.css here -->
<link rel="stylesheet" href="{w2}/wire2.css?v=12"><link rel="stylesheet" href="/bn-refresh.css"><link rel="stylesheet" href="/api/wire_tl/app.css?v={v_css}"><link rel="stylesheet" href="/api/translate/app.css">{rkf_head}
<link rel="preload" href="/api/wire_tl/pool" as="fetch" crossorigin="anonymous"></head>
<body class="w2 tl bn-has-ref">
<header class="w2-bar" id="w2_bar"><a class="w2-wm notranslate" translate="no" href="/?intro=1" aria-label="BLACKOUT.NETWORK intro">blackout.network</a>
<div class="w2-bar-end"><button type="button" class="tl-snd" id="tl_soundb" aria-pressed="true" aria-label="Sound is on. Tap to mute"><svg class="tl-snd-on" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9v6h3.2L12 19V5L7.2 9H4z"/><path d="M16 9.4a3.6 3.6 0 010 5.2"/><path d="M18.3 7a7 7 0 010 10"/></svg><svg class="tl-snd-off" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9v6h3.2L12 19V5L7.2 9H4z"/><path d="M16.5 9.5l5 5M21.5 9.5l-5 5"/></svg><span class="tl-snd-lab">Sound</span></button>
<button type="button" class="w2-mbtn" id="w2_open" aria-label="Open menu" aria-controls="w2_menu" aria-expanded="false"><span class="bn-hx" aria-hidden="true"><span class="bn-hx-bar"></span><span class="bn-hx-bar"></span><span class="bn-hx-bar"></span></span></button></div></header>
{menu}
<main id="tl_main">
<p class="tl-stale" id="tl_stale" hidden aria-live="polite"></p>
<div id="tl_start"></div>
<div class="tl-ctl" id="tl_ctl">
 <div class="tl-row1">
  <label class="tl-search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M15.5 15.5 21 21" stroke="currentColor" stroke-width="1.4"/></svg>
   <input id="tl_q" type="search" inputmode="search" enterkeyhint="search" autocomplete="off" spellcheck="false" placeholder="Search every signal" aria-label="Search every signal"><button type="button" id="tl_qx" class="tl-qx" aria-label="Clear search" hidden>&times;</button></label>
  <button type="button" class="tl-b" id="tl_filt" aria-expanded="false" aria-controls="tl_sheet" aria-label="Filters"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16l-6 7.5V19l-4 2v-8.5L4 5z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="miter"/></svg><span>Filters</span><b class="tl-fbadge" id="tl_fbadge" hidden></b></button>
  <button type="button" class="tl-b" id="tl_when" aria-expanded="false" aria-controls="tl_jump" aria-label="Date" title="Date"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5.5" width="16" height="14" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M4 10h16M9 3.5v4M15 3.5v4" stroke="currentColor" stroke-width="1.4"/></svg><span>Date</span></button>
  <button type="button" class="tl-b tl-cond" id="tl_cond" aria-pressed="false" aria-label="Condense" title="Condense" disabled><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v6m0 0-3-3m3 3 3-3M12 21v-6m0 0-3 3m3-3 3 3M4 12h16" fill="none" stroke="currentColor" stroke-width="1.4"/></svg><span class="tl-cl">Condense</span></button>
  <button type="button" class="tl-b tl-ref bn-ref" id="tl_ref" aria-label="Refresh"><i class="tl-ref-fill" aria-hidden="true"><i class="tl-ref-sheen"></i></i><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66M20 4v5h-5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="miter"/></svg><span class="tl-ref-lab"><span class="tl-ref-lab-a">Refresh</span><span class="tl-ref-lab-b" aria-hidden="true">Refresh</span></span></button>
 </div>
 <div class="tl-sheet" id="tl_sheet" hidden>
  <div class="tl-sheet-h"><span>Filters</span><button type="button" class="tl-clear" id="tl_fclear">Clear all</button></div>
  <div class="tl-fg"><div class="tl-fh"><span class="tl-cg">Type</span><button type="button" class="tl-mini" id="tl_alltypes" aria-pressed="true">All types</button></div><div class="tl-chips wrap tl-allon" id="tl_chips_c" role="group" aria-label="Type"></div></div>
  <div class="tl-fg"><div class="tl-fh"><span class="tl-cg">Region</span><button type="button" class="tl-mini" id="tl_allregs" aria-pressed="true">All regions</button></div><div class="tl-chips wrap tl-allon" id="tl_chips_r" role="group" aria-label="Region"></div></div>
  <div class="tl-fg" role="group" aria-label="Location"><span class="tl-cg">Location</span>
   <form class="tl-loc" id="tl_locf"><input id="tl_loc" type="text" inputmode="search" enterkeyhint="search" autocomplete="off" spellcheck="false" maxlength="80" placeholder="ZIP or place" aria-label="ZIP or place"><button type="submit" class="tl-b" id="tl_locgo">Set</button></form>
   <div class="tl-chips wrap" id="tl_rad" role="group" aria-label="Radius">{_RF_RAD}</div>
   <p class="tl-loclab" id="tl_loclab" hidden></p>
  </div>
  <div class="tl-fg"><span class="tl-cg">Time</span><div class="tl-chips wrap" id="tl_time" role="group" aria-label="Time">{_RF_TIME}</div></div>
  <div class="tl-fg tl-fg-rk"><span class="tl-cg">Rank</span>{rkf_html}</div>
 </div>
 <div class="tl-jump" id="tl_jump" hidden><div class="tl-jq" id="tl_jq"></div><label class="tl-jd"><span>Go to date</span><input type="date" id="tl_date"></label></div>
 <div class="tl-stat"><button type="button" class="tl-now" id="tl_now" aria-label="Current date; tap to jump"></button><span id="tl_stat" aria-live="polite"></span><span id="tl_upd" class="tl-upd" hidden></span><button type="button" class="tl-clear" id="tl_clear" hidden>Clear</button></div>
 {pipe_html}
</div>
<section class="tl-wrap" aria-label="Timeline"><div class="tl-list" id="tl_list" role="list">{ssr_html}</div><div class="tl-foot" id="tl_foot"></div></section>
<button type="button" class="tl-newp" id="tl_new" hidden></button>
<button type="button" class="tl-top" id="tl_top" hidden aria-label="Back to the latest"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 15l6-6 6 6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg><span>Latest</span></button>
</main>
<footer class="w2-foot"><p class="w2-tag">Global threat monitoring</p><p class="w2-legal" id="site_foot">Independent early-warning signals. Not an official alert service. <a href="/scoring">How we score</a> · <a href="/privacy">Privacy</a> · <a href="/tos">Terms</a></p></footer>
<script>window.BN_TL={json.dumps(cfg)};window.BN_WIRE_PTR={1 if ptr_on() else 0};</script>{ssr_js}{boot_js}{pipe_js}
<script src="{w2}/wire2.js?v=3" defer></script><script src="/bn-refresh.js" defer></script><script src="/api/rt/client.js?v={_rt_ver()}" defer></script><script src="/api/wire_tl/crit.js?v={_ver("crit.js")}" defer></script><script src="/api/wire_tl/app.js?v={v_js}" defer></script><script src="/api/translate/app.js" defer></script></body></html>'''

# ------------------------------------------------------------------ location (keyless) + local crime
_ZIP = None
def _zip_table():
    global _ZIP
    if _ZIP is None:
        try:
            with open(os.path.join(BASE, "newsletter_zip.json"), encoding="utf-8") as fh:
                _ZIP = json.load(fh)
        except Exception:
            _ZIP = {}
    return _ZIP

def geocode_q(q):
    """US ZIP (full-precision Census ZCTA centroid) or a place name via the offline gazetteer. No API key."""
    q = re.sub(r"\s+", " ", str(q or "")).strip()[:80]
    if not q:
        return {"ok": False, "message": "Enter a US ZIP code or a place name."}
    m = re.fullmatch(r"(\d{5})(?:-\d{4})?", q)
    if m:
        z = _zip_table().get(m.group(1))
        if z:
            lab = (z[2] or "").strip() or ("ZIP " + m.group(1))
            return {"ok": True, "place": {"label": lab, "lat": float(z[0]), "lon": float(z[1]), "cc": "US", "kind": "zip", "zip": m.group(1)}}
    try:
        from newsletter import geocode_place
        p = geocode_place(q)
    except Exception:
        p = None
    if not p:
        return {"ok": False, "message": "We couldn't find that place. Try a US ZIP or a city like Sanford, FL."}
    return {"ok": True, "place": p}

def local_crime(q):
    """Cached local crime headlines for a US ZIP or city. Empty (not an error) when the flag is off or the place is outside the US."""
    q = re.sub(r"\s+", " ", str(q or "")).strip()[:80]
    if not q:
        return {"ok": False, "items": [], "message": "Enter a US ZIP or city."}
    try:
        import crime, crime_news
        if not crime_news.on():
            return {"ok": True, "items": [], "off": True}
        p = crime.resolve(q)
        a = crime_news.area_for(p) if p else None
        if not a:
            return {"ok": True, "items": [], "place": p}
        d = crime_news.reports(a, allow_fetch=True)
        items = []
        for i, r in enumerate(d.get("items") or []):
            when = r.get("date") or ""
            try:
                from datetime import datetime as _dt
                t = _dt.fromisoformat(when).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                t = when
            items.append({"id": "cr-%s-%s" % (i, (r.get("url") or "")[-16:]), "t": t, "h": r.get("title") or "",
                          "s": r.get("place") or r.get("source") or "", "d": "", "k": "crime", "g": "na", "r": None,
                          "c": "", "loc": r.get("place") or "", "n": 1, "f": 0, "src": [r.get("source") or ""],
                          "l": [{"u": r.get("url"), "s": r.get("source") or ""}], "a": 0, "w": 0, "et": None, "do": 0,
                          "lat": None, "lon": None, "fs": t, "crime": 1, "official": bool(r.get("official"))})
        return {"ok": True, "items": [_tag_item(it) for it in items], "fetched": d.get("fetched"), "place": p}
    except Exception as ex:
        return {"ok": False, "items": [], "error": str(ex)[:160]}


def handle_get(path, qs):
    if path in ("/wire-next", "/wire-next/"):
        return 301, b"", "text/html", {"Location": "/wire"}
    if not on(): return 404, {"error": "not found"}
    g = lambda k, d=None: ((qs.get(k) or [d])[0] or d)
    if path in ("/wire", "/wire/"):
        return 200, page_html(), "text/html"
    if path.startswith("/api/wire_tl/"):
        n = path[len("/api/wire_tl/"):]
        if n in FILES:
            b = _file(n)
            return (200, b, FILES[n]) if b is not None else (404, {"error": "not found"})
        if n == "meta":
            # Dec 3 2026 (Matt t451u, perf): when the 10-minute copy expired every request thread rebuilt meta() at once (a full Python
            # scan of the live + archive rows each), a top request-thread stack in cpu_prof. Serve the last copy and refresh it once in
            # the background (meta_cached); only the very first build waits, and only one thread builds it. BN_WIRE_META_SWR=0 = old path.
            try:
                if os.environ.get("BN_WIRE_META_SWR", "1") != "0":
                    if _M["data"]: return 200, meta_cached()
                    with _META_BUILD_LK: return 200, meta()
                return 200, meta()
            except sqlite3.Error as ex: return 503, {"error": "database busy: " + str(ex)[:160]}
        if n == "scan":
            try: return 200, pipeline_stats() if pipeline_on() else scan_stats()
            except sqlite3.Error as ex: return 503, {"error": "database busy: " + str(ex)[:160]}
        if n == "vstatus":
            return 200, validator_status()
        if n == "pool":   # Dec 1 2026 (Matt t103u): compact preloaded union for instant client-side filters
            try:
                start_warm()
                return 200, pool_payload()
            except Exception as ex:
                return 503, {"error": "pool: " + str(ex)[:160]}
        if n == "pipe":   # Nov 30 2026 (Matt pt83u): the hub publisher's real stage for the Wire's single progress bar
            try:
                import wire_hub as _WH
                return 200, (_WH.pipe() if _WH.on() else {"stage": "off"})
            except Exception as ex:
                return 503, {"error": "pipe: " + str(ex)[:160]}
        if n == "depth":   # Dec 1 2026 (Matt pt157u): filter depth store counts per Type / Region and feed stats (no secrets)
            try:
                import wire_depth as _WD
                return 200, _WD.status()
            except Exception as ex:
                return 503, {"error": "depth: " + str(ex)[:160]}
        if n == "hub":
            try:
                import wire_hub as _WH
                d = _WH.status(); d.pop("sources", None)      # summary only on the live site
                return 200, d
            except Exception as ex:
                return 503, {"error": "hub: " + str(ex)[:160]}
        if n == "count":
            q = (g("q", "") or "")[:80]
            try: return 200, count(q, g("bg") == "1")
            except sqlite3.Error as ex: return 503, {"error": "database busy: " + str(ex)[:160]}
        if n == "xu":
            try: return 200, {"xu": xu_for_id((g("id", "") or "")[:80])}
            except sqlite3.Error as ex: return 503, {"error": "database busy: " + str(ex)[:160]}
        if n == "xwarm":   # Dec 3 2026 (Matt t447u/t448u): opening Post on X pre-builds the crawler page + card so X's own crawl is a cache hit
            try:
                import wire_v2, threading as _th
                _cid = (g("id", "") or "")[:80]
                if wire_v2._STORY_ID_RE.match(_cid):
                    _th.Thread(target=wire_v2.warm_share, args=(_cid,), name="bn-xwarm", daemon=True).start()
                    return 200, {"ok": True}
                return 400, {"error": "bad id"}
            except Exception as ex:
                return 503, {"error": "xwarm: " + str(ex)[:120]}
        if n == "geo":
            return 200, geocode_q((g("q", "") or "")[:80])
        if n == "crime":
            return 200, local_crime((g("q", "") or "")[:80])
        return 404, {"error": "not found"}
    if path == "/api/wire_tl":
        before, after = g("before"), g("after")
        for x in (before, after):
            if x and not _CUR.match(x): return 400, {"error": "cursor must be an ISO UTC time like 2025-06-01T00:00:00Z, optionally |<id>"}
        if before and after: return 400, {"error": "use before or after, not both"}
        try: lim = int(g("limit", "100"))
        except ValueError: return 400, {"error": "limit must be a number"}
        if not 1 <= lim <= MAXL: return 400, {"error": f"limit must be 1..{MAXL}"}
        q = (g("q", "") or "")[:80]
        lat = lon = rmi = None
        try:
            if g("lat"): lat = float(g("lat"))
            if g("lon"): lon = float(g("lon"))
            if g("r"): rmi = float(g("r"))
        except (TypeError, ValueError):
            return 400, {"error": "lat, lon and r must be numbers"}
        if (lat is None) != (lon is None):
            return 400, {"error": "lat and lon are required together"}
        if lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return 400, {"error": "lat/lon out of range"}
        if lat is not None and rmi is None: rmi = 25
        if rmi is not None and not (1 <= rmi <= 500):
            return 400, {"error": "r must be 1..500 miles"}
        sev = norm_sev((g("sev", "") or "")[:40], (g("ranks", "") or "")[:40], (g("min_rank", "") or "")[:4])
        cats = (g("cats", "") or "")[:200]
        regs = (g("regs", "") or "")[:200]
        time_win = (g("time", "") or "")[:16]
        if g("fresh") == "1":   # the refresh button
            # Dec 5 2026 (Matt 4:16 AM ET: "COULD NOT REACH THE SERVER" on /wire while a refresh ran): this branch used to bust every cached page, take
            # the snapshot lock and rebuild the page on the request thread; with a scan running it took 45 s, the browser gave up at 8 s (twice) and
            # showed the error. Now the rebuild runs in ONE background thread with a short budget; past the budget the request returns the freshest
            # cached page at once (the rebuild lands in the cache for the next read). Never a 5xx or timeout for a refresh.
            _FRESH["t"] = time.time()
            args = (before, after, lim, q, g("bg") == "1", lat, lon, rmi, sev, cats, regs, time_win)
            try:
                out = _fresh_page(args)
                if out is not None:
                    return 200, out
            except sqlite3.Error as ex:
                pass
            try: return 200, page(*args)
            except sqlite3.Error as ex: return 503, {"error": "database busy: " + str(ex)[:160]}
        try: return 200, page(before, after, lim, q, g("bg") == "1", lat, lon, rmi, sev, cats, regs, time_win)
        except sqlite3.Error as ex: return 503, {"error": "database busy: " + str(ex)[:160]}
    return 404, {"error": "not found"}


# Dec 2 2026 (Matt t295u): Wire stories match the visitor's global site language. Every serialized item (/api/wire_tl, the pool, the
# SSR first page, the realtime stream, hub items) leaves the server in English, the site's base language: a non-English story is
# swapped for its cached English translation (original kept in "o", source language in "ol"). A cache miss never blocks: the item
# goes out as-is with "tp": 1 and is queued for wire_translate's background translator. Visitors who picked another language get
# the list translated in the browser through /api/translate/wire (wire_timeline_static/app.js). BN_WTR=0 turns this off.
_item_untranslated = _item


def _fix_home_loc(d):
    """Dec 5 2026 (Matt t602u): a serialized hub / feed-depth item whose place is only its outlet's home market (Dhaka Tribune -> Bangladesh for a Nigerian
    story) is re-checked against the headline (cached, background thread). Mutates and returns d."""
    try:
        if not d or not str(d.get("id") or "").startswith("h-"): return d
        loc = d.get("loc") or ""
        src = d.get("src")
        src0 = (src[0] if isinstance(src, list) and src else (src if isinstance(src, str) else "")) or ""
        if not loc or loc == "Not listed" or not src0: return d
        import hub_place as _HPH
        if not _HPH.is_home_label(loc, src0): return d
        g = _derived_place("hl:" + str(d["id"]), d.get("h") or "", [d.get("s"), d.get("d")], src0, d)
        if g and g.get("label") and g.get("how") not in ("source", "feed", "none", "global") and g["label"] != loc:
            d["loc"] = g["label"]; d["lat"], d["lon"] = g.get("lat"), g.get("lon")
            d["g"] = region_key(d["loc"], d.get("h") or "", d["lat"], d["lon"])
    except Exception:
        pass
    return d


def _item(r, archive, warm_budget=None, compute=None, apply_verdict=True):
    d = _item_untranslated(r, archive, warm_budget=warm_budget, compute=compute, apply_verdict=apply_verdict)
    try:
        import wire_translate as _WTR
        d = _WTR.apply(d)
    except Exception:
        pass
    _fix_home_loc(d)
    try:     # CD-111 v3: the category check ran on the original-language title; re-run it on the English text that is served
        if d and d.get("o") and not archive and d.get("h"):
            import wire_strict as _WSX3
            d["k"] = _WSX3.fix_key(d["h"], d.get("k") or "")
    except Exception:
        pass
    try:     # the English translation of a bare label is still a bare label: gate the text that is actually served
        if d and d.get("h"):
            d["h"] = _gate_h(d["h"], d.get("k"), d.get("loc"), (d.get("src") or [""])[0] if isinstance(d.get("src"), list) else d.get("src"), d.get("s") or d.get("d"))
    except Exception:
        pass
    return d
