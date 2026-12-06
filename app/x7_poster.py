#!/usr/bin/env python3
"""BLACKOUT.NETWORK rank 7+ X poster (Dec 4 2026, t459u-t462u; approved sample of Dec 4 2026).

From the day it is switched on, @BLKOUTNTW only gets Wire stories ranked 7 or higher, in the approved sample format:

    TORNADO WARNING: Tomball and Hooks Airport, Harris County, TX, 5:15 to 5:45 PM CST.

    A rotating storm is moving NE at 35 mph with quarter-size hail, fed by Gulf moisture and a strong trough.

    Take cover. Live map: https://blackout.network/map?story=<id>&s=x

    #Tomball #Texas #USA #Tornado #SevereWeather

Rules (tests/test_x7_poster.py):
  * Five Ws in tight lines, hook first (t462u): line 1 = WHAT + WHERE + WHEN, line 2 = the concrete facts (WHO is affected, numbers)
    and WHY, line 3 = the action + the map deep link, then hashtags. Every W must come from the fact pack (the Wire story + the official
    alert / outlook text). Every number in the post must appear in the fact pack. No source credit of any kind (x_attrib gate), no
    image/AI disclaimers, no #NWS-style source tags, never #latest. <= 280 weighted characters (the link counts 23).
  * Exactly ONE link, and only https://blackout.network/map?story=<id>&s=x (this poster is the one place links are allowed; X bills it at
    $0.20 instead of $0.015). The map must already support ?story= (checked live: map3.js carries the bnStoryDeepLink marker).
  * Tornado / other WATCHES are never posted (a watch is not a rank 7 event). Quakes and UAP are judged by the same gates since Dec 4 2026 (eq_x_poster / ufo_x_poster are retired; X7_EXCLUDE_KINDS restores a split).
  * Image: free public-domain imagery only (x7_image): NEXRAD + GOES-East + Black Marble + the NWS polygon for warnings; a NASA Black
    Marble map card for other located stories. Scored 0-100 (place .30, event .25, recency .15, quality .20, license/safety .10) with
    hard vetoes. NO HOLD EMAIL EXISTS (Matt pt667u, Dec 6 2026, R-061): the poster only ever posts a verified image or skips quietly (log line, no email).
    Place-driven threats (weather/NWS, quake, fire, flood, outage, conflict) always use the generated labeled map card; it is verified when it renders with the
    right place and passes the image gate + card QA. Other stories use a free-licence photo that x7_photo verified against the story (subject, event type,
    place, licence, not a duplicate), else a map card at an exact pin, else a verified topic-catalog card, else they skip.
  * One post per event cluster (same category + event + state within X7_CLUSTER_MIN), daily cap, min gap, write-ahead state, one post per
    story ever, first boot seeds everything as seen (no backlog flood).
  * CD-82 gate: with X7_REQUIRE_S4=1 (default) a story is only posted when its /wire/<id> page already serves the new story layout.
  * Every decision is logged (JSONL next to the state file, plus a copy on the web node's persistent disk via /internal/x7/event).
  * While X7 is live (X7_ENABLED=1 and not dry run) the rank 5+ wire_x_poster stands down (wire_x_poster.eligible checks x7_live()).

Env: X7_ENABLED (0) | X7_DRY_RUN (0) | X7_GATE (80) | X7_MIN_RANK (7) | X7_MAX_PER_DAY (24) | X7_MIN_GAP_S (300) | X7_POLL_S (60) |
X7_MAX_AGE_MIN (90, capped at 120) | X7_CLUSTER_MIN (60) | X7_REQUIRE_S4 (1) | X7_REQUIRE_DEEPLINK (1) | X7_VISION (1) | X7_MODEL (grok-4.3) |
X7_VISION_MODEL (grok-4.3) | X7_XAI_MAX_USD_DAY (1.00) | X7_PHOTO_SEARCH (1) | X7_NONPLACE_MAP (1) | X7_STATE | X7_NODE (BN_WORKER_NODE_URL) |
X7_PUBLIC_URL (https://blackout-scanner.onrender.com, where the approve links and hold images are served) | X7_SITE (https://blackout.network)
Secrets used, never logged: X_* (via eq_x_poster), XAI_API_KEY, BN_WORKER_SECRET (signs node calls)."""
import base64, hashlib, hmac, html, io, json, math, os, re, threading, time, traceback, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

import x_attrib as AT
import story_image as SI

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "blackout-scanner-worker/1.0 (x7-poster)"
_POOL = None
_POOL_LK = threading.Lock()


def pool():
    """t623u: one shared worker pool for the independent stages of a post (card render, radar frame, page wait, X timeline read, vision)."""
    global _POOL
    with _POOL_LK:
        if _POOL is None: _POOL = ThreadPoolExecutor(max_workers=int(os.environ.get("X7_POOL", "14") or 14), thread_name_prefix="x7-w")
        return _POOL
NWS_UA = "BLACKOUT.NETWORK x7-poster (hello@blackout.network)"
XAI_API = "https://api.x.ai/v1"
LIMIT = 280
LINK_W = 23
def excluded_kinds(env=None):
    """Wire kinds x7 never posts. Empty by default since Dec 4 2026 (Matt pt513u): eq_x / ufo_x are retired, so a rank 7+ quake or UAP story is
    judged by the same rank, age, image and link gates as everything else. X7_EXCLUDE_KINDS=quake,uap restores the old split."""
    e = os.environ if env is None else env
    return tuple(k.strip().lower() for k in str(e.get("X7_EXCLUDE_KINDS") or "").split(",") if k.strip())
MAX_AGE_CAP_MIN = 120.0             # a story older than this never posts, whatever X7_MAX_AGE_MIN says
MIN_RANK_FLOOR = 7                  # the poster never goes below rank 7, whatever X7_MIN_RANK says
STATUS = {"enabled": None, "mode": None, "gate": None, "polls": 0, "posted": 0, "posted_today": 0, "held": 0, "dry_run_logged": 0, "skipped": 0,
          "clustered": 0, "watch_dropped": 0, "waiting_cd82": 0, "waiting_deeplink": 0, "approved": 0, "hold_skipped": 0, "vision_ok": 0,
          "vision_fail": 0, "errors": 0, "last_poll_utc": None, "last_post_utc": None, "last_post_id": None, "last_error": None, "seeded": None}
_LK = threading.Lock()


def _log(msg):
    print("x7: " + msg, flush=True)


def read_deadline(r, maxbytes, total_s=90):
    """Read a response body with an overall deadline. A socket timeout only bounds each recv, so a server that trickles bytes (a CPU-starved web node, a stuck
    proxy) could hold the poll loop for hours; the 8 h silence on Dec 5 2026 ended only when the web node restarted (t602u)."""
    t0 = time.time(); buf = bytearray()
    while len(buf) < maxbytes:
        if time.time() - t0 > total_s: raise TimeoutError(f"response body took more than {total_s} s")
        ch = r.read(min(65536, maxbytes - len(buf)))
        if not ch: break
        buf += ch
    return bytes(buf)


_LOG_ONCE = {}


def _log_throttled(key, msg, every_s=600):
    """Dec 5 2026 (t602u): every silent skip/wait path in the poll loop says so on stdout (Render logs), at most once per key per `every_s`."""
    t = time.time()
    if t - _LOG_ONCE.get(key, 0) >= every_s:
        _LOG_ONCE[key] = t; _log(msg)


def _truthy(v, d="0"):
    return str(v if v is not None else d).strip().lower() in ("1", "true", "yes", "on")


def cfg(env=None):
    e = os.environ if env is None else env
    def f(k, d):
        try: return float(e.get(k, d) or d)
        except ValueError: return float(d)
    st_dir = os.path.dirname(e["EQ_X_STATE"]) if e.get("EQ_X_STATE") else HERE
    return {"enabled": _truthy(e.get("X7_ENABLED"), "0"), "dry_run": _truthy(e.get("X7_DRY_RUN"), "0"),
            "gate": f("X7_GATE", "80"), "min_rank": max(MIN_RANK_FLOOR, int(f("X7_MIN_RANK", "7"))), "max_per_day": int(f("X7_MAX_PER_DAY", "24")),
            "min_gap_s": f("X7_MIN_GAP_S", "300"), "poll_s": max(3, int(f("X7_POLL_S", "5"))), "max_age_min": min(MAX_AGE_CAP_MIN, f("X7_MAX_AGE_MIN", "90")),
            "cluster_min": f("X7_CLUSTER_MIN", "60"), "require_s4": _truthy(e.get("X7_REQUIRE_S4"), "1"),
            "require_deeplink": _truthy(e.get("X7_REQUIRE_DEEPLINK"), "1"), "vision": _truthy(e.get("X7_VISION"), "1"),
            "model": (e.get("X7_MODEL") or "grok-4.3").strip(), "vision_model": (e.get("X7_VISION_MODEL") or "grok-4.3").strip(),
            "xai_max_usd": f("X7_XAI_MAX_USD_DAY", "1.00"), "photo": _truthy(e.get("X7_PHOTO_SEARCH"), "1"),
            "state": e.get("X7_STATE") or os.path.join(st_dir, "x7_state.json"),
            "node": (e.get("X7_NODE") or e.get("BN_WORKER_NODE_URL") or "https://blackout.network").rstrip("/"),
            "public": (e.get("X7_PUBLIC_URL") or "https://blackout-scanner.onrender.com").rstrip("/"),
            "site": (e.get("X7_SITE") or "https://blackout.network").rstrip("/"),
            # t570u: v6 CRITICAL ALERT card (X7_CARD_V6=0 -> previous radar / map image) posted as a summary_large_image link card to /wire/<id> with UTMs
            # (X7_LINK_CARD=0 -> media upload + Heat Map link as before)
            "card": _truthy(e.get("X7_CARD_V6"), "1"), "link_card": _truthy(e.get("X7_LINK_CARD"), "1"),
            # CD-104 (t618u): every readiness wait is a fast poll (~2 s) capped inside the 60 s identify-to-post budget
            "page_wait_s": max(4.0, min(40.0, f("X7_PAGE_WAIT_S", "30"))), "page_poll_s": max(0.5, min(5.0, f("X7_PAGE_POLL_S", "1"))),
            "budget_s": f("X7_BUDGET_S", "60"), "ledger": _truthy(e.get("X7_LEDGER"), "1")}


def x7_live(env=None):
    """True when this poster is the live X voice (wire_x_poster then stands down)."""
    c = cfg(env)
    if not (c["enabled"] and not c["dry_run"]): return False
    try:
        import eq_x_poster as X
        return bool(X.creds(env)[0])
    except Exception:
        return False


# ------------------------------------------------------------------ text helpers
def x_len(t):
    t = re.sub(r"https?://\S+", "x" * LINK_W, str(t))
    n = 0
    for ch in t:
        o = ord(ch)
        n += 1 if (o <= 4351 or 8192 <= o <= 8205 or 8208 <= o <= 8223 or 8242 <= o <= 8247) else 2
    return n


def map_link(c, sid):
    return f"{c['site']}/map?story={urllib.parse.quote(str(sid), safe='-_')}&s=x"


def story_link(c, sid, kind="", rank=""):
    """t570u: the post's one link, a summary_large_image card for the story page. Tapping the image opens /wire/<id>; GA4 sees source x / social / x7_critical."""
    q = urllib.parse.quote(str(sid), safe="-_")
    term = re.sub(r"[^a-z0-9]+", "", str(kind or "story").lower()) or "story"
    try: r = int(rank)
    except (TypeError, ValueError): r = 0
    return (f"{c['site']}/wire/{q}?utm_source=x&utm_medium=social&utm_campaign=x7_critical&utm_content={q}&utm_term={term}-r{r}")


def post_link(c, it):
    return story_link(c, it.get("id"), it.get("k"), it.get("r")) if c.get("link_card") else map_link(c, it.get("id"))


_STORY_LINK_RE = r"/wire/{sid}\?utm_source=x&utm_medium=social&utm_campaign=x7_critical&utm_content={sid}&utm_term=[a-z0-9]+-r\d+"


_URL_ANY = re.compile(r"https?://\S+|\bwww\.\S+", re.I)


def links_ok(t, c, sid):
    """Exactly one URL, and it is this story's map deep link. No other domain-looking token."""
    urls = _URL_ANY.findall(t)
    if len(urls) != 1: return False
    q = re.escape(urllib.parse.quote(str(sid), safe="-_"))
    if c.get("link_card"):
        if not re.fullmatch(re.escape(c["site"]) + _STORY_LINK_RE.format(sid=q), urls[0]): return False
    elif urls != [map_link(c, sid)]: return False
    rest = t.replace(urls[0], " ")
    return not re.search(r"\b[a-z0-9-]+\.(?:com|net|org|gov|io|co|news|network|us|uk|ly|tv)\b", rest, re.I)


def _nums(s):
    return set(re.findall(r"\d+(?:[.:]\d+)?", str(s)))


def grounded(text, pack_text):
    """Every number in the post body appears in the fact pack (the link and hashtags are ignored)."""
    body = _URL_ANY.sub(" ", text); body = re.sub(r"#\w+", " ", body)
    have = _nums(pack_text)
    return all(n in have or n.replace(":", "") in have for n in _nums(body))


def text_ok(t, c, sid, pack_text):
    why = []
    if not t: return False, ["empty"]
    if x_len(t) > LIMIT: why.append(f"length {x_len(t)}")
    if not links_ok(t, c, sid): why.append("links")
    if AT.has_attribution(t) or AT.leaks(t): why.append("attribution")
    if AT.has_image_filler(t): why.append("image filler")
    if re.search(r"(?i)#(?:latest|nws|noaa|spc|ap|reuters|breaking|breakingnews)\b", t): why.append("banned tag")
    if re.search(r"(?i)\b(?:verified|first to|before the news|breaking)\b", t): why.append("banned word")
    if not grounded(t, pack_text): why.append("ungrounded number")
    try:
        import wire_translate as _WTR
        if not _WTR.english_ok(t): why.append("not English")
    except Exception:
        pass
    tags = re.findall(r"(?<!\w)#[A-Za-z][A-Za-z0-9]*", t)
    if not (3 <= len(tags) <= MAX_TAGS): why.append(f"{len(tags)} tags")
    return (not why), why


# ------------------------------------------------------------------ NWS fact pack
DIRS = {"north": "N", "northeast": "NE", "east": "E", "southeast": "SE", "south": "S", "southwest": "SW", "west": "W", "northwest": "NW",
        "north northeast": "NNE", "east northeast": "ENE", "east southeast": "ESE", "south southeast": "SSE", "south southwest": "SSW",
        "west southwest": "WSW", "west northwest": "WNW", "north northwest": "NNW"}
US_ST = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
         "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky",
         "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
         "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "NewHampshire", "NJ": "NewJersey", "NM": "NewMexico", "NY": "NewYork",
         "NC": "NorthCarolina", "ND": "NorthDakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "RhodeIsland",
         "SC": "SouthCarolina", "SD": "SouthDakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
         "WV": "WestVirginia", "WI": "Wisconsin", "WY": "Wyoming", "DC": "WashingtonDC", "PR": "PuertoRico", "GU": "Guam"}
# event -> (subject hashtags, action line); only warnings / emergencies post
EVENT_RULES = [
    (r"^Tornado (?:Warning|Emergency)$", ["#Tornado", "#SevereWeather"], "Take cover."),
    (r"^Severe Thunderstorm Warning$", ["#SevereWeather", "#Thunderstorm"], "Get indoors."),
    (r"^Flash Flood (?:Warning|Emergency)$", ["#FlashFlood", "#Flooding"], "Move to higher ground."),
    (r"^(?:Hurricane|Typhoon) Warning$", ["#Hurricane", "#Tropics"], "Follow evacuation orders."),
    (r"^Storm Surge Warning$", ["#StormSurge", "#Hurricane"], "Follow evacuation orders."),
    (r"^Tsunami Warning$", ["#Tsunami"], "Move inland or to high ground."),
    (r"^Extreme Wind Warning$", ["#ExtremeWind", "#Hurricane"], "Take shelter now."),
    (r"^Blizzard Warning$", ["#Blizzard", "#WinterStorm"], "Avoid travel."),
    (r"^Ice Storm Warning$", ["#IceStorm", "#WinterStorm"], "Avoid travel."),
    (r"^Fire Warning$", ["#Wildfire"], "Be ready to leave."),
    (r"^Dust Storm Warning$", ["#DustStorm"], "Pull off the road."),
    (r"^Extreme (?:Heat|Cold) Warning$", ["#ExtremeWeather"], "Limit time outdoors."),
]
HAIL = re.compile(r"\b(pea|marble|dime|penny|nickel|quarter|half dollar|ping pong ball|golf ball|hen egg|tennis ball|baseball|tea cup|grapefruit|softball)\s+size\s+hail", re.I)
HAIL_IN = re.compile(r"\b(\d+(?:\.\d+)?)\s*inch(?:es)?\s+hail", re.I)
GUST = re.compile(r"\b(\d{2,3})\s*mph\s+wind\s+gusts", re.I)


def is_watch(it):
    h = str(it.get("h") or "")
    return bool(re.search(r"\b(?:Watch|Outlook|Advisory|Statement)\b(?! for the)", h)) and not re.search(r"\b(?:Warning|Emergency)\b", h)


def alert_url(it):
    for l in it.get("l") or []:
        u = (l or {}).get("u") or ""
        if u.startswith("https://api.weather.gov/alerts/"): return u
    return ""


def fetch_json(url, accept="application/json", timeout=30, opener=None, ua=UA):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": accept})
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as r: return json.loads(read_deadline(r, 4_000_000, 90))


def _clock(s):
    m = re.search(r"(\d{1,2}):?(\d{2})\s*([AP]M)", s or "")
    return (int(m.group(1)), m.group(2), m.group(3)) if m else None


def nws_pack(alert):
    """Structured, quote-only facts from an api.weather.gov alert (GeoJSON Feature). Nothing inferred beyond the text."""
    p = alert.get("properties") or {}
    g = alert.get("geometry") or {}
    ring = None
    if g.get("type") == "Polygon":
        ring = [tuple(x) for x in g["coordinates"][0]]
    elif g.get("type") == "MultiPolygon":
        ring = [tuple(x) for x in max(g["coordinates"], key=lambda poly: len(poly[0]))[0]]
    desc = re.sub(r"\s+", " ", p.get("description") or "")
    hl = p.get("headline") or ""
    m = re.search(r"issued (\w+ \d{1,2}) at (\d{1,2}:\d{2}\s?[AP]M) ([A-Z]{2,4}) until (\w+ \d{1,2}) at (\d{1,2}:\d{2}\s?[AP]M) ([A-Z]{2,4})", hl)
    t0 = t1 = tz = ""
    if m:
        t0, t1, tz = m.group(2).replace(" ", ""), m.group(5).replace(" ", ""), m.group(3)
        same_day = m.group(1) == m.group(4)
    else:
        same_day = True
    mot = re.search(r"\bAt (\d{3,4}) ([AP]M) ([A-Z]{2,4}), (?:a |an )?(.+?) (?:was|were) (?:located|reported|observed) (.+?)(?:, moving (\w+(?: \w+)?) at (\d{1,3}) mph|, nearly stationary| and is stationary|\.)", desc)
    storm = place = direction = speed = ""
    if mot:
        storm, place = mot.group(4), mot.group(5)
        direction = DIRS.get((mot.group(6) or "").lower(), "") if mot.group(6) else ""
        speed = mot.group(7) or ""
    hazard = (re.search(r"HAZARD\.\.\.(.+?)(?:\.|SOURCE)", desc) or [None, ""])[1]
    source = (re.search(r"SOURCE\.\.\.(.+?)\.", desc) or [None, ""])[1]
    locs = []
    ml = re.search(r"Locations impacted include\.\.\.\s*(.+?)(?:\.|$)", desc)
    if ml:
        locs = [x.strip() for x in re.split(r",\s*|\s+and\s+", ml.group(1)) if x.strip()]
    hail = HAIL.search(desc); hail_in = HAIL_IN.search(desc); gust = GUST.search(desc)
    states = []
    for u in (p.get("geocode") or {}).get("UGC") or []:
        st = u[:2]
        if st in US_ST and st not in states: states.append(st)
    counties = [re.sub(r",\s*[A-Z]{2}$", "", a.strip()) for a in (p.get("areaDesc") or "").split(";") if a.strip()]
    aid = str(alert.get("id") or p.get("id") or "").strip()
    if "/alerts/" in aid:
        aid = aid.rsplit("/alerts/", 1)[-1]
    return {"id": aid, "event": p.get("event") or "", "headline": hl, "sender": p.get("senderName") or "", "sent": p.get("sent") or "", "expires": p.get("ends") or p.get("expires") or "",
            "t0": t0, "t1": t1, "tz": tz, "same_day": same_day, "storm": storm, "storm_place": place, "dir": direction, "speed": speed,
            "hazard": hazard, "source": source, "locations": locs, "hail": (hail.group(0) if hail else ""), "hail_in": (hail_in.group(1) if hail_in else ""),
            "gust": (gust.group(1) if gust else ""), "states": states, "counties": counties, "area": p.get("areaDesc") or "",
            "emergency": bool(re.search(r"TORNADO EMERGENCY|FLASH FLOOD EMERGENCY", desc)), "pds": "PARTICULARLY DANGEROUS SITUATION" in desc,
            "observed": ("OBSERVED" in str((p.get("parameters") or {}).get("tornadoDetection") or "").upper()
                         or bool(re.search(r"SOURCE\.\.\.[^.]*confirmed tornado", desc, re.I))),
            "ring": ring, "desc": desc[:2500]}


def event_rule(ev):
    for rx, tags, action in EVENT_RULES:
        if re.match(rx, ev or ""): return tags, action
    return None, ""


def time_span(pk):
    a, b = _clock(pk["t0"]), _clock(pk["t1"])
    if not (a and b): return ""
    if not pk["same_day"]: return f"until {b[0]}:{b[1]} {b[2]} {pk['tz']}"
    if a[2] == b[2]: return f"{a[0]}:{a[1]} to {b[0]}:{b[1]} {b[2]} {pk['tz']}"
    return f"{a[0]}:{a[1]} {a[2]} to {b[0]}:{b[1]} {b[2]} {pk['tz']}"


_PLACE_SKIP = re.compile(r"\b(?:Airport|County|Parish|Interstate|Highway|Lake|Reservoir|Park|Mile|Marker|Bridge|Dam|Base|Island|River|Creek|Bay|Beach|Mountain|Forest|Area)\b", re.I)


def pick_city(pk):
    """First 'Locations impacted' entry that is a town, resolved in the gazetteer inside (or within 25 km of) the warning polygon."""
    try:
        import geo
    except Exception:
        geo = None
    st = pk["states"][0] if pk["states"] else ""
    for name in pk["locations"] + ([pk["storm_place"]] if pk["storm_place"] else []):
        nm = re.sub(r"^(?:near|over|\d+ miles? \w+ of)\s+", "", name, flags=re.I).strip()
        nm = re.sub(r",.*$", "", nm)
        if not nm or _PLACE_SKIP.search(nm) or len(nm) < 3: continue
        hit = None
        if geo:
            try: hit = geo.cities_named(nm, {"US"}, {f"US.{st}"} if st else None)
            except Exception: hit = None
        if not hit: continue
        if pk["ring"]:
            import x7_image as XI
            inside = XI.inpoly(hit["lon"], hit["lat"], pk["ring"])
            cx = sum(p[0] for p in pk["ring"]) / len(pk["ring"]); cy = sum(p[1] for p in pk["ring"]) / len(pk["ring"])
            km = 111.0 * math.hypot((hit["lon"] - cx) * math.cos(math.radians(cy)), hit["lat"] - cy)
            if not inside and km > 25: continue
        return {"name": hit["name"], "lat": hit["lat"], "lon": hit["lon"]}
    return None


def big_city_near(lat, lon, km=70, min_pop=250000):
    try:
        import geo
        G = geo.gaz()
    except Exception:
        return None
    best = None
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for i in G.grid.get((int(lat // 1) + dx, int(lon // 1) + dy), []):
                c = G.cities[i]
                if (c[6] or 0) < min_pop: continue
                d = 111.0 * math.hypot((c[3] - lon) * math.cos(math.radians(lat)), c[2] - lat)
                if d <= km and (best is None or c[6] > best[1][6]): best = (d, c)
    return {"name": best[1][1] or best[1][0], "lat": best[1][2], "lon": best[1][3]} if best else None


def where_phrase(pk, city):
    """'Tomball, Harris County, TX' | 'Bentonia, Madison and Yazoo counties, MS' | 'Chireno, TX, and parts of 3 counties' (TX and LA when it spans two)."""
    sts = pk["states"][:2]
    st = " and ".join(sts)
    cs = [c for c in pk["counties"] if c]
    unit = "Parish" if sts == ["LA"] else "County"
    if len(cs) == 1: cty = cs[0] if re.search(r"(?:County|Parish|City)$", cs[0]) else f"{cs[0]} {unit}"
    elif len(cs) == 2: cty = f"{cs[0]} and {cs[1]} {'parishes' if unit == 'Parish' else 'counties'}"
    else: cty = ""
    head = city["name"] if city else ""
    if len(cs) > 2:
        many = f"parts of {len(cs)} {'parishes' if unit == 'Parish' else 'counties'}"
        return f"{head}, {st}, and {many}" if head else f"{many} in {st}"
    return ", ".join(b for b in (head, cty, st) if b)


def storm_line(pk):
    """Line 2 (WHO/WHAT facts + WHY of the warning), quote-only from the alert text."""
    ev = pk["event"]
    if re.match(r"^Tornado", ev):
        if pk["observed"]: what = "A radar-confirmed tornado" if re.search(r"radar confirmed", pk["source"], re.I) else "A confirmed tornado"
        elif re.search(r"rotation", pk["source"], re.I): what = "A rotating storm"
        else: what = "A storm capable of a tornado"
    elif re.match(r"^Severe Thunderstorm", ev): what = "A severe thunderstorm"
    elif re.match(r"^Flash Flood", ev): what = "Flash flooding"
    else: what = ""
    if not what: return ""
    s = what
    if pk["dir"] and pk["speed"]: s += f" is moving {pk['dir']} at {pk['speed']} mph"
    elif re.match(r"^Flash Flood", ev): s += " is underway or imminent"
    else: s += " is in the warned area"
    extras = []
    if pk["hail"]: extras.append(pk["hail"].lower().replace(" size", "-size"))
    elif pk["hail_in"]: extras.append(f"{pk['hail_in']}-inch hail")
    if pk["gust"]: extras.append(f"{pk['gust']} mph gusts")
    if extras: s += " with " + " and ".join(extras)
    return s


def why_from_source(pk):
    src = pk["source"].lower()
    if "radar indicated rotation" in src: return "Radar shows the rotation."
    if "radar confirmed tornado" in src: return "Radar confirms a tornado."
    if re.search(r"spotter|public|law enforcement|emergency management", src) and "tornado" in src: return "Spotters confirmed the tornado."
    if "radar indicated" in src: return "Radar shows the storm."
    if "doppler radar" in src and "rain" in src: return "Heavy rain is falling."
    return ""


def spc_why(opener=None):
    """Plain cause text from the SPC Day 1 outlook (public). Returns (text, url) or ("", url)."""
    url = "https://www.spc.noaa.gov/products/outlook/day1otlk.html"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": NWS_UA})
        with (opener or urllib.request.urlopen)(req, timeout=20) as r: raw = r.read(600_000).decode("latin-1", "replace")
        txt = re.sub(r"<[^>]+>", " ", raw); txt = html.unescape(re.sub(r"\s+", " ", txt))
        m = re.search(r"\.\.\.SUMMARY\.\.\.(.+?)(?:\.\.\s?[A-Z0-9_]+\s?\.\.|CLICK TO GET)", txt)
        return (m.group(1).strip()[:2000] if m else ""), url
    except Exception:
        return "", url


# ------------------------------------------------------------------ hashtags
def _pascal(s):
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", s) if w)


_COUNTY_SKIP = re.compile(r"\d|\b(?:zone|zones|waters|coastal|offshore|lake|bay|sound|gulf|area|region|counties|nearshore)\b", re.I)
NO_COUNTY_STATES = ("AK", "HI", "PR", "GU", "DC")      # areaDesc there is zones / boroughs / one city, not counties
MAX_COUNTY_TAGS = 5
MAX_TAGS = 8


def county_tags(pk):
    """Hashtags for the counties (parishes) the alert itself names, for a story with no city. '#HindsCounty', '#OrleansParish'. Source names only:
    nothing is inferred, zones / marine areas / odd strings are skipped, ASCII only, de-duplicated."""
    st = pk["states"][0] if pk["states"] else ""
    if st not in US_ST or st in NO_COUNTY_STATES: return []
    unit = "Parish" if st == "LA" else "County"
    out = []
    for name in pk["counties"]:
        n = re.sub(r"\s+", " ", unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()).strip()
        if not n or len(n) > 30 or _COUNTY_SKIP.search(n): continue
        base = n if re.search(r"(?:County|Parish|City)$", n) else f"{n} {unit}"
        t = "#" + _pascal(base)
        if re.fullmatch(r"#[A-Za-z][A-Za-z0-9]{3,40}", t) and t not in out: out.append(t)
    return out[:MAX_COUNTY_TAGS]


def nws_tags(pk, city, subj):
    """Full tag list, most important first: the city, else every named county; then the full state name and #USA; then the event tags.
    A city is never invented: no city in the alert means counties (when the alert names them) plus state and country."""
    st = pk["states"][0] if pk["states"] else ""
    tags = []
    if city: tags.append("#" + _pascal(city["name"]))
    else: tags += county_tags(pk)
    if st in US_ST: tags.append("#" + US_ST[st])
    tags.append("#USA")
    for t in subj:
        if t not in tags: tags.append(t)
    return tags[:MAX_TAGS] if not city else tags[:6]


def tag_sets(tags, subj, pk, city):
    """Fallbacks when 280 is tight: drop event tags from the end first, then extra counties from the end. The place tags (state, #USA, and the
    city or first county) always stay."""
    sets = [list(tags)]
    cur = list(tags)
    for t in reversed([t for t in subj if t in cur]):
        if len(cur) <= 3: break
        cur = [x for x in cur if x != t]; sets.append(list(cur))
    cts = [t for t in cur if t in county_tags(pk)] if not city else []
    for t in reversed(cts[1:]):
        cur = [x for x in cur if x != t]; sets.append(list(cur))
    return sets


def wire_tags_clean(it):
    """Story hashtags for non-NWS stories: the Wire's own tags minus source/office tags, word-boundary checked against the story text."""
    tg = [t for t in (it.get("tg") or []) if isinstance(t, str) and t.startswith("#")]
    try:
        import wire_tags as WT
        tg = WT.nws_office_fix(tg, it)
    except Exception:
        pass
    blob = " ".join(str(it.get(k) or "") for k in ("h", "d", "s", "loc"))
    out = []
    for t in tg:
        b = t[1:]
        if re.fullmatch(r"(?i)latest|nws|noaa|news|breakingnews|breaking|alert|developing|worldnews|weatheralert", b): continue
        out.append(t)
    return out[:6]


# ------------------------------------------------------------------ composing
def assemble(hook, body, action, link, tags):
    mid = body.strip()
    if "/wire/" in link:          # t570u link card: the URL goes last so X shows the card in its place
        act = action.strip()
        parts = [hook] + ([mid] if mid else []) + ([act] if act else []) + [" ".join(tags) + "\n" + link]
        return "\n\n".join(parts)
    act = (action + " " if action else "") + "Live map: " + link
    return f"{hook}\n\n{mid}\n\n{act}\n\n{' '.join(tags)}" if mid else f"{hook}\n\n{act}\n\n{' '.join(tags)}"


def fit(hook_variants, body_variants, action, link, tags, sets=None):
    """First combination that fits 280: longest hook/body first, then fewer tags. `sets` (compose_nws) is the ordered list of tag fallbacks that always keeps
    the place tags; without it tags are dropped from the end down to 3 (the old rule, non-NWS callers)."""
    for ts in (sets or [tags[:n] for n in range(len(tags), 2, -1)]):
        for hv in hook_variants:
            for bv in body_variants:
                t = assemble(hv, bv, action, link, ts)
                if x_len(t) <= LIMIT: return t
    return ""


def _ai_ok(c, st):
    d = st.setdefault("xai", {}); day = time.strftime("%Y-%m-%d", time.gmtime())
    if d.get("day") != day: d.clear(); d.update(day=day, usd=0.0)
    return bool((os.environ.get("XAI_API_KEY") or "").strip()) and d["usd"] < c["xai_max_usd"]


def _ai_spend(st, usd):
    st.setdefault("xai", {})["usd"] = float(st["xai"].get("usd", 0.0)) + float(usd or 0)


def call_xai(messages, model, timeout=45, opener=None, json_mode=True, max_tokens=400):
    key = (os.environ.get("XAI_API_KEY") or "").strip()
    if not key: raise RuntimeError("no xAI key")
    body = {"model": model, "messages": messages, "temperature": 0.2, "max_tokens": max_tokens}
    if json_mode: body["response_format"] = {"type": "json_object"}
    req = urllib.request.Request(XAI_API + "/chat/completions", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "blackout-x7/1.0"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r: d = json.loads(read_deadline(r, 4_000_000, timeout + 30))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"xAI HTTP {e.code}")
    u = d.get("usage") or {}
    usd = float(u["cost_in_usd_ticks"]) / 1e10 if u.get("cost_in_usd_ticks") is not None else (int(u.get("prompt_tokens") or 0) * 3 + int(u.get("completion_tokens") or 0) * 15) / 1e6
    return d["choices"][0]["message"]["content"], usd


_WHY_SYS = ("You write ONE short clause (max 10 words) for a breaking-weather post explaining WHY storms are happening in the named US state, "
            "using ONLY the facts in the outlook text given, and only if that text covers that state or its region. Start with 'fed by', 'as' "
            "or 'on'. Grammatical, with articles ('a warm front'). Name the weather cause only: no places, no states, no compass directions. Plain words, no numbers, no agencies, no sources, no hype. Reply as JSON {\"why\": \"...\"}; reply {\"why\": \"\"} if the "
            "text gives no cause for that state.")
REGIONS = {"TX": "texas|southern plains|gulf coast|arklatex|south[- ]central|red river|hill country|rio grande", "OK": "oklahoma|southern plains|red river|ozarks",
           "LA": "louisiana|lower mississippi|gulf coast|arklatex|central gulf|southeast", "MS": "mississippi|southeast|deep south|lower mississippi|mid-south|central gulf",
           "AL": "alabama|southeast|deep south|tennessee valley|central gulf", "GA": "georgia|southeast|carolinas", "FL": "florida|southeast|peninsula|panhandle",
           "AR": "arkansas|arklatex|ozarks|mid-south|lower mississippi", "TN": "tennessee|mid-south|tennessee valley|ohio valley|southeast",
           "KY": "kentucky|ohio valley|tennessee valley", "KS": "kansas|central plains|plains", "NE": "nebraska|central plains|plains", "MO": "missouri|ozarks|mid mississippi|midwest",
           "IA": "iowa|midwest|upper mississippi", "IL": "illinois|midwest|mid mississippi|ohio valley", "IN": "indiana|ohio valley|midwest", "OH": "ohio|ohio valley|great lakes",
           "SC": "carolina|carolinas|southeast", "NC": "carolina|carolinas|mid-atlantic|southeast", "VA": "virginia|mid-atlantic", "SD": "dakota|northern plains",
           "ND": "dakota|northern plains", "MN": "minnesota|upper midwest|upper mississippi", "WI": "wisconsin|upper midwest|great lakes", "MI": "michigan|great lakes",
           "PA": "pennsylvania|northeast|mid-atlantic", "NY": "new york|northeast", "CO": "colorado|high plains|rockies", "NM": "new mexico|high plains|southwest"}


def ai_why(spc_text, c, st, state="", opener=None):
    if not spc_text or not state or not _ai_ok(c, st): return ""
    rx = REGIONS.get(state) or re.escape(US_ST.get(state, state).lower())
    if not re.search(rf"\b(?:{rx})\b", spc_text.lower()): return ""          # the national outlook does not cover this state today
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", US_ST.get(state, state))
    try:
        out, usd = call_xai([{"role": "system", "content": _WHY_SYS}, {"role": "user", "content": f"State: {name}\n\nOutlook: {spc_text[:1800]}"}], c["model"], timeout=6, opener=opener)
        _ai_spend(st, usd)
        why = str((json.loads(out) or {}).get("why") or "").strip().rstrip(".")
    except Exception:
        return ""
    if re.search(r"(?i)\b(?:north|south|east|west|central|upper|lower|mid)\w*\b|\b(?:valley|plains|coast|states?|region)\b", why): return ""   # cause only, never a place
    if any(re.search(rf"(?i)\b{re.escape(re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', v))}\b", why) for v in US_ST.values()): return ""
    if not why or len(why.split()) > 12 or re.search(r"\d", why) or AT.has_attribution(f"A storm is moving {why}.") or AT.leaks(why): return ""
    low = spc_text.lower()
    stop = {"storms", "storm", "today", "across", "region", "strong", "severe", "thunderstorms", "with", "while", "where", "ahead", "along", "under"}
    verbs = r"(?:advanc|push|mov|lift|surg|stream|continu|spread|build|flow|fuel|feed|driv|sweep|clash|meet|collid|rid|head|sit|stall|swing)\w*"
    content = [w for w in re.findall(r"[a-z]{5,}", why.lower()) if w not in stop and not re.fullmatch(verbs, w)]
    if not content or any(w[:5] not in low for w in content): return ""      # every weather word must come from the outlook
    return why


_GEN_SYS = ("You write a breaking-news post for BLACKOUT.NETWORK, a global threat-monitoring wire, in an original, sharp, human voice. Use ONLY "
            "the facts given. Answer WHO, WHAT, WHEN, WHERE and WHY. Output JSON {\"hook\": one line, max 110 chars, WHAT + WHERE + WHEN, "
            "no emoji, no 'BREAKING'; \"body\": max 2 short sentences with the concrete facts (who, numbers, stakes) and WHY (the cause or "
            "context given; if none is given write what is still unknown); \"who\": ..., \"what\": ..., \"when\": ..., \"where\": ..., "
            "\"why\": ... (each a few words copied from the facts)}. Never name a news outlet, agency feed, platform or source; never write "
            "'according to', 'reported', 'via', 'sources say'. No numbers that are not in the facts. No hashtags, no links.")


def generic_text(it, c, st, link, tags, when_txt, opener=None):
    """(text, how, ws) for a non-NWS rank 7+ story. how = 'ai' | 'template'."""
    facts = {"headline": it.get("h"), "writeup": it.get("d"), "summary": it.get("s"), "place": it.get("loc"), "when": when_txt,
             "category": it.get("k"), "rank": it.get("r")}
    pack = " ".join(str(v or "") for v in facts.values())
    if _ai_ok(c, st):
        try:
            out, usd = call_xai([{"role": "system", "content": _GEN_SYS}, {"role": "user", "content": json.dumps(facts)}], c["model"], opener=opener)
            _ai_spend(st, usd)
            j = json.loads(out) or {}
            hook = AT.gate(str(j.get("hook") or "").strip()); body = AT.gate(str(j.get("body") or "").strip())
            ws = {k: str(j.get(k) or "").strip() for k in ("who", "what", "when", "where", "why")}
            if hook and body and all(ws.values()):
                t = fit([hook], [body, re.split(r"(?<=[.!?])\s+", body)[0]], "", link, tags)
                if t and grounded(t, pack): return t, "ai", ws
        except Exception as ex:
            _log(f"ai text failed for {it.get('id')}: {str(ex)[:120]}")
    h = AT.gate(re.sub(r"\s+", " ", str(it.get("h") or "")).strip().rstrip("."))
    d = AT.gate(re.sub(r"\s+", " ", str(it.get("d") or it.get("s") or "")).strip())
    sents = [x for x in re.split(r"(?<=[.!?])\s+", d) if x and x.lower()[:40] not in h.lower()]
    loc = str(it.get("loc") or "")
    hook = h + ("" if (not loc or loc.split(",")[0].lower() in h.lower()) else f" in {loc.split(',')[0]}") + f", {when_txt}."
    bodies = [" ".join(sents[:2]), " ".join(sents[:1])] if sents else [""]
    t = fit([hook, h + "."], bodies, "", link, tags)
    ws = {"who": "", "what": h, "when": when_txt, "where": loc, "why": " ".join(sents[:1])}
    return t, "template", ws


def compose_nws(it, pk, c, st, link, opener=None):
    """(text, ws, tags, city) in the sample format, deterministic except the optional SPC-grounded WHY clause."""
    subj, action = event_rule(pk["event"])
    city = pick_city(pk)
    tags = nws_tags(pk, city, subj or [])
    ev = pk["event"].upper()
    if pk["emergency"]: ev = "TORNADO EMERGENCY" if ev.startswith("TORNADO") else "FLASH FLOOD EMERGENCY" if ev.startswith("FLASH") else ev
    span = time_span(pk)
    where = where_phrase(pk, city)
    hooks = [f"{ev}: {where}, {span}.", f"{ev}: {where}."] if span else [f"{ev}: {where}."]
    line = storm_line(pk)
    w_src = why_from_source(pk)
    spc_txt, spc_url = ("", "")
    why_ai = ""
    if re.match(r"^(?:Tornado|Severe Thunderstorm)", pk["event"]):
        spc_txt, spc_url = spc_why(opener)
        why_ai = ai_why(spc_txt, c, st, (pk['states'] or [''])[0], opener)
    bodies = []
    if line and why_ai: bodies.append(f"{line}, {why_ai}.")
    if line and line.startswith("A rotating storm") and "rotation" in w_src:
        bodies.append("Radar shows a rotating storm" + line[len("A rotating storm is"):] + ".")     # WHY of the warning, no repeat
    elif line and w_src and not ("confirm" in line and "confirm" in w_src): bodies.append(f"{line}. {w_src}")
    if line: bodies.append(line + ".")
    if not bodies and w_src: bodies.append(w_src)
    text = fit(hooks, bodies or [""], action, link, tags, tag_sets(tags, subj or [], pk, city))
    ws = {"who": (city["name"] if city else where), "what": pk["event"], "when": span, "where": where,
          "why": why_ai or w_src or (pk["storm"] if pk["storm"] else "")}
    return text, ws, tags, city, {"spc_url": spc_url, "spc_text": spc_txt[:600]}


# ------------------------------------------------------------------ scoring (place .30, event .25, recency .15, quality .20, license/safety .10)
WEIGHTS = {"place": 0.30, "event": 0.25, "recency": 0.15, "quality": 0.20, "license": 0.10}


def score_radar(meta, pk, city):
    v = []
    place = 98 if (pk["ring"] and meta.get("poly_samples", 0) > 50) else 60
    if city is None: place -= 6
    echo, core = meta.get("echo_in_polygon", 0), meta.get("core_in_polygon", 0)
    radar_event = bool(re.match(r"^(?:Tornado|Severe Thunderstorm|Flash Flood)", pk["event"]))
    event = (96 if core >= 0.02 else 88 if echo >= 0.3 else 60) if radar_event else 82
    if radar_event and echo < 0.05: v.append("no radar echo inside the warning polygon")
    ra, ga = meta.get("radar_age_min", 99), meta.get("goes_age_min", 99)
    recency = 96 if ra <= 12 else 88 if ra <= 25 else 70 if ra <= 45 else 30
    if ra > 60: v.append("radar frame older than 60 min")
    quality = 90 if meta.get("goes_ok") else 60
    if ga > 60: quality -= 15
    if not meta.get("labels"): quality -= 5
    lic = 100 if all("Public domain" in (s.get("license") or "") for s in meta.get("sources", [])) else 0
    if lic == 0: v.append("non-free source")
    s = {"place": place, "event": event, "recency": recency, "quality": quality, "license": lic}
    return round(sum(s[k] * WEIGHTS[k] for k in WEIGHTS), 1), s, v


BIG_CC = {"US", "CA", "RU", "BR", "AU"}      # a centroid of one of these is hundreds of km from the event: no pin rather than a wrong one


def pin_for(it):
    """(lat, lon, source) for a story. Its own pin first; else the offline gazetteer centroid of the story's own place (state, then country), but only when
    the headline does not name a different country (a Chinese tunnel fire filed under Winnipeg gets no pin). (None, None, why) when nothing safe exists.
    Dec 5 2026 (t602u): rank 7+ stories without a pin were all skipped as 'no pin for the map link', although the post now links the story page."""
    if it.get("lat") is not None and it.get("lon") is not None:
        try: return float(it["lat"]), float(it["lon"]), "pin"
        except (TypeError, ValueError): pass
    loc = re.sub(r"\s+", " ", str(it.get("loc") or "")).strip(" ,")
    if not loc: return None, None, "no place"
    try:
        import geo
        ex = geo.extract(loc, trust=True)
        acc = [a for a in ex.get("acc") or [] if a.get("cc")]
        ctry = [a["cc"] for a in acc if a.get("level") == "country"]
        if ctry: acc = [a for a in acc if a["cc"] == ctry[0]]            # 'St Lawrence Island, USA' must not resolve to Jersey
        cc = (acc[0]["cc"] if acc else None)
        if not cc: return None, None, "place not in the gazetteer"
        tcc = geo.story_ccs(str(it.get("h") or ""), "")
        if tcc and cc not in tcc: return None, None, f"place {cc} conflicts with the headline ({','.join(sorted(tcc))})"
        for a in acc:                                                     # a named city is a real point (Sydney), fine even in a huge country
            cy = a.get("city") if a.get("level") == "city" else None
            if cy and cy.get("lat") is not None and cy.get("lon") is not None and (cy.get("pop") or 0) >= 15000:
                return float(cy["lat"]), float(cy["lon"]), "centroid-city"
        if cc in BIG_CC: return None, None, f"{cc}: a state or country centroid is too far from the event to pin"
        rec = None
        for a in acc:
            if a.get("level") == "state" and a.get("a1"): rec = geo.admin_centroid(a1=a["a1"]); break
        if rec is None:
            rec = geo.admin_centroid(cc=cc)
        if rec: return float(rec["lat"]), float(rec["lon"]), "centroid-" + str(rec.get("precision") or "state")
    except Exception as ex:
        return None, None, f"geocode failed: {type(ex).__name__}"
    return None, None, "no centroid"


def score_card(it, src, now):
    """Programmatic confidence for a v6 globe card built from the story's own facts: place (own pin > state centroid > country), event (the card headline
    matched a specific rule), recency, quality (the card still has to pass the deterministic gate + vision >= 7/10 afterwards), license (NASA public domain)."""
    place = {"pin": 95, "centroid-city": 90, "centroid-state": 82, "centroid-country": 70}.get(src, 0)
    try:
        import alert_card as AC
        specific = AC.wire_head(it) not in set(AC.KIND_HEAD.values()) | {"MAJOR ALERT"}
    except Exception:
        specific = False
    fs = _iso_ts(it.get("fs") or it.get("t")) or now
    age = max(0.0, (now - fs) / 60.0)
    s = {"place": place, "event": 90 if specific else 72, "recency": 96 if age <= 30 else 88 if age <= 60 else 75 if age <= 90 else 40, "quality": 90, "license": 100}
    v = [] if place else ["no pin"]
    return round(sum(s[k] * WEIGHTS[k] for k in WEIGHTS), 1), s, v


def card_vision_for_gate(v):
    """The v6 card verdict ({score 0-10, legible, watermark, credit_text, ...}) in the shape story_image.gate reads. Dec 5 2026 (t602u): the raw card verdict
    has no 'looks_wonderful', so story_image.gate rejected EVERY v6 card with 'vision: no look score' and nothing posted after #607."""
    if not isinstance(v, dict): return None
    try: look = max(0.0, min(100.0, float(v.get("score")) * 10.0))
    except (TypeError, ValueError): look = None
    return {"looks_wonderful": look, "watermark_or_logo": bool(v.get("watermark")), "credit_text": bool(v.get("credit_text")), "stray_text": False,
            "burned_caption": False, "letterbox_or_stretched": bool(v.get("text_cut_off")), "blurry": False, "artifacts": bool(v.get("muddy")), "placeholder": False}


def score_mapcard(meta, it):
    s = {"place": 92 if it.get("lat") is not None else 0, "event": 40, "recency": 50, "quality": 82, "license": 100}
    v = [] if it.get("lat") is not None else ["no pin"]
    return round(sum(s[k] * WEIGHTS[k] for k in WEIGHTS), 1), s, v


_VIS_SYS = ("You are the picture editor who decides whether an image is good enough to publish on a news account. Score 0-100 how well the image matches the story: right place, "
            "right type of event, no text or date in the image that contradicts the story, no third-party watermark, no gore, nothing misleading. "
            "The BLACKOUT.NETWORK wordmark, the red event tag, the place and time labels, map place names and the white outlined warning area are added by the "
            "publisher on purpose; do not count them as problems. Everything else is judged strictly: "
            "watermark_or_logo = any third-party watermark or logo; stray_text = any other text overlay; credit_text = any photo or source credit written into the picture; "
            "burned_caption = a caption or headline burned into the picture; letterbox_or_stretched = black or white bars, or content visibly stretched or squashed; "
            "blurry = soft focus, motion blur or an upscaled look; artifacts = visible JPEG blocks, banding or noise; placeholder = a logo-only, stock or placeholder picture. "
            "looks_wonderful = 0-100, how good it looks as a share card at 1200 px wide: sharp, well framed, clear subject, strong composition. "
            'Reply JSON {"score": n, "problems": ["..."], "looks_wonderful": n, "watermark_or_logo": bool, "stray_text": bool, "credit_text": bool, '
            '"burned_caption": bool, "letterbox_or_stretched": bool, "blurry": bool, "artifacts": bool, "placeholder": bool}.')
_VIS_FLAGS = ("watermark_or_logo", "stray_text", "credit_text", "burned_caption", "letterbox_or_stretched", "blurry", "artifacts", "placeholder")


def vision_check(jpg, story_line, c, st, opener=None):
    """(score|None, problems, verdict|None). verdict carries the strict flags story_image.gate reads. Never raises."""
    if not c["vision"] or not _ai_ok(c, st): return None, ["vision off"], None
    try:
        msg = [{"role": "system", "content": _VIS_SYS},
               {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpg).decode(), "detail": "high"}},
                                            {"type": "text", "text": "Story: " + story_line[:600]}]}]
        out, usd = call_xai(msg, c["vision_model"], timeout=60, opener=opener, max_tokens=500)
        _ai_spend(st, usd)
        j = json.loads(out) or {}
        sc = float(j.get("score"))
        v = {k: bool(j.get(k)) for k in _VIS_FLAGS}
        try: v["looks_wonderful"] = max(0.0, min(100.0, float(j.get("looks_wonderful"))))
        except (TypeError, ValueError): v["looks_wonderful"] = None
        STATUS["vision_ok"] += 1
        return max(0.0, min(100.0, sc)), [str(x)[:120] for x in (j.get("problems") or [])][:5], v
    except Exception as ex:
        STATUS["vision_fail"] += 1
        return None, [f"vision error {str(ex)[:80]}"], None


def vision_score(jpg, story_line, c, st, opener=None):
    sc, prob, _v = vision_check(jpg, story_line, c, st, opener)
    return sc, prob


def confidence(prog, vetoes, vis):
    """min(programmatic, vision); disagreement > 15 caps at 79 (HOLD); no vision caps a radar composite at 85, anything else at 79."""
    if vetoes: return 0.0
    if vis is None: return min(prog, 85.0)
    if abs(prog - vis) > 15: return min(79.0, prog, vis)
    return round(min(prog, vis), 1)


# ------------------------------------------------------------------ state + log
def load_state(path):
    try:
        with open(path) as f: s = json.load(f)
        if isinstance(s, dict) and isinstance(s.get("keys"), dict): return s
    except (OSError, ValueError):
        pass
    return None


def save_state(path, s):
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f: json.dump(s, f)
        os.replace(tmp, path)
    except OSError as ex:
        _log(f"cannot save state: {ex}")


def new_state():
    return {"v": 1, "seeded": False, "keys": {}, "posts": [], "holds": {}, "clusters": {}, "xai": {}, "queue": []}


def log_event(c, rec):
    rec = dict(rec); rec.setdefault("ts", int(time.time())); rec.setdefault("utc", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(rec["ts"])))
    try:
        with open(os.path.splitext(c["state"])[0] + "_log.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
    except OSError:
        pass
    try: node_call(c, "/internal/x7/event", {"kind": "log", "rec": rec}, timeout=15)
    except Exception: pass


def _secret():
    return os.environ.get("BN_WORKER_SECRET", "")


def node_call(c, path, payload, timeout=30):
    sec = _secret()
    if len(sec) < 32: raise RuntimeError("no worker secret")
    body = json.dumps(payload).encode()
    ts = str(int(time.time()))
    sig = hmac.new(sec.encode(), f"{ts}\nPOST\n{path}\n{hashlib.sha256(body).hexdigest()}".encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(c["node"] + path, data=body, method="POST",
                                 headers={"X-BN-Ts": ts, "X-BN-Sig": sig, "User-Agent": UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(read_deadline(r, 4_000_000, timeout + 30) or b"{}")


def et_day(ts):
    try:
        import eq_x_poster as X
        return X.to_et(datetime.fromtimestamp(ts, timezone.utc)).strftime("%Y-%m-%d")
    except Exception:
        return time.strftime("%Y-%m-%d", time.gmtime(ts - 5 * 3600))


def et_label(ts):
    try:
        import eq_x_poster as X
        d = X.to_et(datetime.fromtimestamp(ts, timezone.utc))
        return d.strftime("%b %-d, %-I:%M %p") + " ET"
    except Exception:
        return time.strftime("%b %d, %H:%M UTC", time.gmtime(ts))


def sent_today(st, now):
    d = et_day(now)
    return sum(1 for p in st["posts"] if p.get("status") in ("posted", "pending", "unknown") and et_day(p["ts"]) == d)


def last_post_ts(st):
    ts = [p["ts"] for p in st["posts"] if p.get("status") in ("posted", "pending", "unknown")]
    return max(ts) if ts else 0


def keys_of(it):
    ks = ["i:" + str(it.get("id"))]
    for l in it.get("l") or []:
        u = str((l or {}).get("u") or "").strip().lower().split("?")[0]
        if u: ks.append("l:" + u)
    return ks


def cluster_key(it, pk=None):
    """Dec 5 2026 (t611u/t618u): cluster only true same-event repeats. A new NWS warning id or a different county/area is a new event.
    The Baylor, TX warning was skipped as clustered because every Tornado Warning in Texas shared nws|Tornado Warning|TX, including one that never posted."""
    if pk:
        aid = str(pk.get("id") or "").strip()
        if aid:
            return "nws|id|" + aid
        counties = ",".join(sorted(x.lower() for x in (pk.get("counties") or []) if x)) or (pk.get("area") or it.get("loc") or "").strip().lower()
        return f"nws|{pk.get('event') or '?'}|{(pk.get('states') or ['?'])[0]}|{counties}"
    loc = str(it.get("loc") or "").split(",")[-1].strip().lower()
    toks = sorted(set(re.findall(r"[a-z]{5,}", str(it.get("h") or "").lower())))[:6]
    return f"{it.get('k')}|{loc}|{' '.join(toks)}"


def clustered(st, key, now, mins):
    t = st["clusters"].get(key)
    return bool(t and now - t < mins * 60)


# ------------------------------------------------------------------ live gates (CD-82 story page, map deep link)
_GATE_CACHE = {}


def _page_has(url, marker, ttl=600, timeout=30):
    """True when url returns 200 and carries marker. Only a success is cached (CD-104): a miss used to be cached for 5-15 min, which held a
    rank 7+ post far past the 60 s budget after one slow page load."""
    k = (url, marker); hit = _GATE_CACHE.get(k)
    if hit and hit[1] and time.time() - hit[0] < ttl: return True
    ok = False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; blackout-x7-gate/1.0)"})
        with urllib.request.urlopen(req, timeout=timeout) as r: ok = r.status == 200 and marker in read_deadline(r, 3_000_000, timeout + 5).decode("utf-8", "replace")
    except Exception:
        ok = False
    if ok: _GATE_CACHE[k] = (time.time(), True)
    return ok


def story_page_ready(c, sid, timeout=30):
    """CD-82: the new story layout (class="s4") is what /wire/<id> serves."""
    return _page_has(f"{c['site']}/wire/{urllib.parse.quote(str(sid), safe='-_')}", 'class="s4"', ttl=300, timeout=timeout)


def wait_story_page(c, sid, deadline, sleep=time.sleep, clock=time.time):
    """CD-104: poll /wire/<id> every ~2 s until it is 200 with the story layout, never past deadline. (ok, waited_s, tries)."""
    t0 = clock(); n = 0
    while True:
        n += 1
        left = deadline - clock()
        if story_page_ready(c, sid, timeout=max(2.0, min(8.0, left))): return True, clock() - t0, n
        if clock() + c["page_poll_s"] >= deadline: return False, clock() - t0, n
        sleep(c["page_poll_s"])


def deeplink_ready(c):
    if c.get("link_card"): return True       # CD-104: the post links /wire/<id>, not the map; the map deep link is not on the post's path
    return _page_has(f"{c['site']}/map", "bnStoryDeepLink", ttl=900, timeout=10) or _map_js_has(c)


def _map_js_has(c):
    try:
        req = urllib.request.Request(c["site"] + "/map", headers={"User-Agent": "Mozilla/5.0 (compatible; blackout-x7-gate/1.0)"})
        with urllib.request.urlopen(req, timeout=30) as r: page = r.read(2_000_000).decode("utf-8", "replace")
        m = re.search(r'src="(/api/signal/map3\.js[^"]*)"', page)
        return bool(m) and _page_has(c["site"] + html.unescape(m.group(1)), "bnStoryDeepLink", ttl=900)
    except Exception:
        return False


# ------------------------------------------------------------------ the Wire
def fetch_wire(c, opener=None):
    q = urllib.parse.urlencode({"limit": 200, "time": 1, "min_rank": c["min_rank"]})
    req = urllib.request.Request(c["node"] + "/api/wire_tl?" + q, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=60) as r: d = json.loads(read_deadline(r, 8_000_000, 90))
    except Exception as ex:
        # t622u: a web deploy (502) or a 500 must not blank the candidate list: keep working from the last good answer for WIRE_STALE_S
        if _WIRE_LAST["items"] and time.time() - _WIRE_LAST["t"] < WIRE_STALE_S:
            _log_throttled("wirestale", f"wire fetch failed ({type(ex).__name__} {str(ex)[:60]}); using the last good answer from {int(time.time() - _WIRE_LAST['t'])} s ago", 60)
            return list(_WIRE_LAST["items"])
        raise
    items = [it for it in (d.get("items") or []) if isinstance(it, dict) and it.get("id")]
    _WIRE_LAST.update(t=time.time(), items=items)
    return items


def _iso_ts(v):
    try: return datetime.strptime(str(v)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError): return None


def eligible(it, c):
    try: r = int(it.get("r") or 0)
    except (TypeError, ValueError): r = 0
    if r < c["min_rank"] or it.get("k") in excluded_kinds() or it.get("a"): return False, "rank/category"
    if is_watch(it): return False, "watch"
    try:
        import wire_qa_gate as QG
        if QG.entertainment_reason(it.get("h") or ""): return False, "entertainment"
    except Exception:
        pass
    try:    # Dec 4 2026 (Matt t527u/t528u): wire-service press releases and promo copy are never posted (official recalls / agency releases pass)
        import wire_block as WB
        if WB.press_release_reason(it.get("h") or "", " ".join(str(it.get(k) or "") for k in ("d", "s")), it.get("src"), it.get("l")): return False, "press release"
    except Exception:
        pass
    return True, ""


# ------------------------------------------------------------------ build one candidate post
VISION_BUDGET_S = 10  # Dec 5 2026 (t618u, t623u: 20 -> 10 s): card vision must fit the identification-to-post budget; a timeout posts on the deterministic gate


def vision_card(jpg, story_line, c, st, opener=None, deadline_s=VISION_BUDGET_S):
    """Card QA by the vision model: {'score': 0-10, flags...} or None. Never raises.
    Dec 5 2026 (t618u): one or two tries inside a 20 s deadline so a slow xAI call cannot miss the 60 s post window.
    A timeout returns None; the caller posts an alert card on the deterministic gate and does not fall back to stock."""
    import alert_card as AC
    if not c["vision"]: return None
    if not _ai_ok(c, st):
        _log_throttled("aibudget", "card vision skipped: no xAI key or the daily xAI budget is spent (X7_XAI_MAX_USD_DAY)"); return None
    msg = [{"role": "system", "content": AC.VISION_SYS},
           {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpg).decode(), "detail": "high"}},
                                        {"type": "text", "text": "Story: " + story_line[:600]}]}]
    t_end = time.time() + max(2, float(deadline_s or VISION_BUDGET_S))
    attempt = 0
    while time.time() < t_end and attempt < 2:
        attempt += 1
        try:
            out, usd = call_xai(msg, c["vision_model"], timeout=max(2, t_end - time.time()), opener=opener, max_tokens=400)
            _ai_spend(st, usd)
            j = json.loads(out) or {}
            if not isinstance(j, dict): raise ValueError("verdict is not an object")
            STATUS["vision_ok"] += 1
            return j
        except Exception as ex:
            STATUS["vision_fail"] += 1
            _log(f"card vision failed (try {attempt}/2): {type(ex).__name__} {str(ex)[:120]}")
    return None


PLACE_KINDS = {"weather", "quake", "hazard", "infra", "conflict"}
_PLACE_HEAD = re.compile(r"\b(?:earthquake|tsunami|volcan\w*|eruption|wildfire|brush fire|flood\w*|power outage|without power|missile|air ?strikes?|drone (?:strike|attack)|tornado|hurricane|typhoon|cyclone)\b", re.I)
_RADAR_VETO = re.compile(r"no radar echo|radar frame older", re.I)
PHOTO_WAIT_S = 22.0         # the photo search + verification runs while the text is composed; this is the most the card stage waits for it


def place_driven(it, pk=None):
    """R-061: place-driven threats (NWS warnings, quake, fire, flood, outage, conflict) always use the generated labeled map card; they never hold and never
    need a photo. Everything else looks for a verified photo first."""
    if pk: return True
    return it.get("k") in PLACE_KINDS or bool(_PLACE_HEAD.search(str(it.get("h") or "")))


def score_place_card(it, pk, now, vis):
    """Confidence of OUR OWN map card for a place-driven alert, from the facts the card shows: the polygon or pin, the specific event, how fresh the alert is, and
    the card's own QA. The radar/GOES evidence score judges a radar composite, not this card, so it must not veto it (Mooringsport 79, R-061)."""
    place = 98 if (pk and pk.get("ring")) else (92 if it.get("lat") is not None else 80)
    fs = _iso_ts(it.get("fs") or it.get("t")) or now
    age = max(0.0, (now - fs) / 60.0)
    s = {"place": place, "event": 90, "recency": 96 if age <= 30 else 88 if age <= 60 else 75 if age <= 90 else 60, "quality": 90 if vis is not None else 85, "license": 100}
    return round(sum(s[k] * WEIGHTS[k] for k in WEIGHTS), 1)


def _nonplace_map_ok(out, c=None):
    """A non-place story may fall back to a map card only at an exact place (its own pin, or a named city): never a state/country centroid."""
    return _truthy(os.environ.get("X7_NONPLACE_MAP"), "1") and out.get("pin_src") in ("pin", "centroid-city")


def _http_bytes(url, timeout=15, maxb=9_000_000, opener=None):
    req = urllib.request.Request(url, headers={"User-Agent": "BLACKOUTNETWORK-x7/1.0 (https://blackout.network/; hello@blackout.network)"})
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
        return read_deadline(r, maxb, timeout + 10)


def _photo_vision(c, st, opener=None):
    import x7_photo as XP
    def vision(body, line):
        if not c["vision"] or not _ai_ok(c, st): return None
        msg = [{"role": "system", "content": XP._VERIFY_SYS},
               {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(body).decode(), "detail": "high"}},
                                            {"type": "text", "text": "Story: " + line[:700]}]}]
        out, usd = call_xai(msg, c["vision_model"], timeout=25, opener=opener, max_tokens=400)
        _ai_spend(st, usd)
        j = json.loads(out)
        return j if isinstance(j, dict) else None
    return vision


def _photo_card(it, c, st, opener=None, now=None):
    """R-061: find and VERIFY a free-licence photo for a non-place story and compose the v6 card on it. -> {"jpg","meta","log"} or None. Never raises, never posts.
    Verified = free licence + vision says subject, event type and place match, nothing contradicts, no watermark/credit/person/gore, confidence >= 85, not a repeat."""
    import x7_photo as XP, alert_card as AC
    log = []
    try:
        t0 = time.time()
        cands = XP.search(it)
        log.append(f"{len(cands)} free-licence candidate(s) in {time.time() - t0:.1f}s")
        if not cands: return {"jpg": None, "meta": None, "log": log}
        sid = it.get("id")
        cand, body, v, vlog = XP.pick(it, cands, _photo_vision(c, st, opener), lambda u: _http_bytes(u), lambda u, b: ledger_dup(c, u or "", b, sid))
        log += vlog
        if not cand: return {"jpg": None, "meta": None, "log": log}
        bg = XP.cover_crop(body)
        from PIL import Image
        src_w = Image.open(io.BytesIO(body)).size[0]
        ts = _iso_ts(it.get("fs") or it.get("t")) or (now or time.time())
        rows = AC.wire_rows(it, ts); head = AC.wire_head(it)
        if len(rows) < 3: raise AC.CardError(f"only {len(rows)} real stats")
        with _RENDER_LK:
            img, info = AC.compose(bg, head, rows, None)
        jpg = AC.jpeg(img)
        flat = [(l, v2 if isinstance(v2, str) else "".join(t for t, _ in v2)) for l, v2 in rows]
        meta = {"kind": "alert_card", "card": AC.VERSION, "layout": "C_photo", "headline": head, "stats": flat, "bytes": len(jpg), "w": AC.W, "h": AC.H, "third_party": True,
                "source_w": src_w, "photo_orig": cand.get("orig") or cand.get("url"), "photo_conf": float(v.get("confidence") or 0), "photo_src": cand.get("src"), "photo_title": cand.get("title"),
                "sources": [{"what": f"Photo: {cand.get('title')}" + (f", {cand.get('credit')}" if cand.get("credit") else ""), "license": cand.get("license"),
                             "url": cand.get("page") or cand.get("orig")}], **info}
        return {"jpg": jpg, "meta": meta, "log": log, "orig": cand.get("orig") or cand.get("url")}
    except Exception as ex:
        log.append(f"photo stage error {type(ex).__name__}: {str(ex)[:100]}")
        return {"jpg": None, "meta": None, "log": log}


def _page_card_image(c, link, opener=None):
    """(image url, bytes) of the twitter:image the story page serves, as Twitterbot sees it."""
    req = urllib.request.Request(link, headers={"User-Agent": TWITTERBOT_UA, "Accept": "text/html"})
    with (opener or urllib.request.urlopen)(req, timeout=10) as r:
        page = r.read(3_000_000).decode("utf-8", "replace")
    ti = re.search(r'<meta name="twitter:image" content="([^"]+)"', page) or re.search(r'<meta property="og:image" content="([^"]+)"', page)
    if not ti: raise ValueError("page has no twitter:image")
    img = html.unescape(ti.group(1))
    if re.search(r"share-logo|logo-1200|/favicon|apple-touch", img, re.I): raise ValueError("share image is the logo")
    u = img if img.startswith("http") else c["site"] + img
    return u, _http_bytes(u, 10, MAX_IMG, opener)


def _catalog_verified(it, out, c, st, opener=None):
    """R-061: the story page's topic-catalog card used to post unseen (conf 85). It now posts only when we have LOOKED at it: quality gate, a vision check that it
    honestly illustrates this story (score >= 85, no watermark/credit/caption), and it is not a repeat of any used image. (ok, why)."""
    try:
        u, body = _page_card_image(c, out["link"], opener)
        meta = {"kind": "catalog_fallback", "third_party": True}
        if SI.gate_on():
            ok, why, _m = SI.gate(body, dict(meta, source_w=None))
            if not ok: return False, "catalog card image gate: " + "; ".join(why[:3])
        sc, prob, verdict = vision_check(body, f"{it.get('h')} | {out['ws'].get('where')} | {out['ws'].get('when')}", c, st, opener)
        if verdict is None or sc is None: return False, "catalog card not verifiable (vision unavailable)"
        if sc < 85: return False, f"catalog card does not clearly illustrate the story (vision {sc:g})"
        if SI.gate_on():
            ok, why, _m = SI.gate(body, meta, verdict)
            if not ok: return False, "catalog card vision gate: " + "; ".join(why[:3])
        dup = ledger_dup(c, u, body, it.get("id"))
        if dup: return False, f"catalog card repeats a used image ({dup.get('why')})"
        return True, ""
    except Exception as ex:
        return False, f"catalog card check failed: {type(ex).__name__} {str(ex)[:80]}"


def _card_stage(out, it, pk, city, old_jpg, old_meta, prog, vetoes, c, st, now, opener=None, pre_card=None, pre_photo=None):
    """R-061 (Dec 6 2026): the poster never HOLDs and never emails. A story ends here as POST (a verified image) or SKIP (quietly, with the reason in the log).
    Place-driven threats (NWS warning, quake, fire, flood, outage, conflict): the generated labeled map card; verified = it rendered with the right place and passed
    the image gate + card QA (+ a unique base); never held by a radar/GOES evidence score or by vision-vs-score disagreement.
    Other stories: (1) a free-licence photo x7_photo verified against the story, (2) a map card at an EXACT pin, (3) the topic-catalog card only after we verified it,
    (4) otherwise skip. (A chart card for markets/crypto does not exist in x7 yet, so no chart rung.)
    t570u/t622u/t623u history: card built at post time and QA'd (gate + vision >= 7/10); a failing card is rebuilt on a different unique base inside the time budget."""
    import alert_card as AC
    place = place_driven(it, pk)
    sid = it.get("id")
    if place and vetoes:
        vetoes = [v for v in vetoes if not _RADAR_VETO.search(v)]      # radar evidence judges the radar composite, not the map card that posts
    mode = "map"; jpg = meta = None; fail = None
    if not place and c.get("photo") and pre_photo is not None and not vetoes:
        try: ph = pre_photo.result(timeout=PHOTO_WAIT_S)
        except Exception as ex: ph = {"jpg": None, "log": [f"photo stage {type(ex).__name__}"]}
        out["photo_log"] = (ph or {}).get("log")
        if ph and ph.get("jpg"): jpg, meta, mode = ph["jpg"], ph["meta"], "photo"
        else: out["reasons"].append("no verified photo: " + "; ".join(((ph or {}).get("log") or ["none"])[-3:])[:200])
    if mode == "map" and not place and not _nonplace_map_ok(out):
        fail = "card not built: no verified photo and no exact place for a map card"

    def build_map():
        if pre_card is not None: return pre_card.result(timeout=90)          # t623u: rendered concurrently with the text and the radar frame
        if pk and pk.get("ring"):
            st_full = US_ST.get((pk.get("states") or [""])[0], "")
            return AC.card_nws(pk, city, when_utc=datetime.fromtimestamp(now, timezone.utc), st_full=st_full, opener=opener)
        return AC.card_wire(it, ts=_iso_ts(it.get("fs") or it.get("t")) or now, opener=opener)

    if mode == "map" and not fail:
        try: jpg, meta = build_map()
        except Exception as ex: fail = f"card not built: {str(ex)[:120]}"

    def qa(jpg, meta, fail, mode):
        t_end = time.time() + CARD_REGEN_BUDGET_S
        regen = 0
        while True:
            verdict = vis = None
            if jpg and not fail:
                if mode == "photo":
                    dup = ledger_dup(c, "", jpg, sid)
                    if dup: fail = f"card image gate: repeats a used image ({dup.get('why')})"
                else:
                    jpg, meta, why_dup = _unique_card(jpg, meta, it, pk, city, now, c, opener)
                    if why_dup: fail = why_dup
            if jpg and not fail and SI.gate_on():
                g_ok, g_why, g_m = SI.gate(jpg, meta, card_vision_for_gate(verdict) if (mode == "photo" and verdict) else None)
                out["image_gate"] = {"ok": g_ok, "reasons": g_why, "metrics": g_m}
                # a photo card is third-party material: its gate verdict needs the card QA below, so only the card-level (non-vision) reasons fail here
                g_why2 = [w for w in g_why if not w.startswith("third-party photo needs")] if mode == "photo" else g_why
                if g_why2: fail = "card image gate: " + "; ".join(g_why2[:3])
            if jpg and not fail and not vetoes:
                verdict = vision_card(jpg, f"{it.get('h')} | {out['ws'].get('where')} | {out['ws'].get('when')}", c, st, opener,
                                      deadline_s=max(4.0, min(VISION_BUDGET_S, t_end - time.time())) if regen else VISION_BUDGET_S)
                if verdict is None:
                    if mode == "photo": fail = "card QA: vision unavailable for a third-party photo"       # a photo needs a vision verdict, never the bare gate
                    elif "vision timed out or failed; posting the alert card on the deterministic gate" not in out["reasons"]:
                        out["reasons"].append("vision timed out or failed; posting the alert card on the deterministic gate")
                else:
                    okv, whyv = AC.vision_ok(verdict)
                    if okv:
                        try: vis = float(verdict.get("score")) * 10.0
                        except Exception: vis = None
                        if mode == "photo" and SI.gate_on():
                            g_ok, g_why, _gm = SI.gate(jpg, meta, card_vision_for_gate(verdict))
                            if not g_ok: fail = "card image gate: " + "; ".join(g_why[:3])
                    else:
                        fail = "card QA: " + ", ".join(whyv)
            if (not fail) or vetoes or mode == "photo" or regen >= CARD_REGEN_MAX or time.time() >= t_end or not re.match(r"card (QA|image gate|not built)", fail or ""):
                return jpg, meta, fail, verdict, vis
            regen += 1
            _log(f"card {sid}: {fail}; rebuilding on a different base ({regen}/{CARD_REGEN_MAX})")
            out["reasons"].append(f"card rebuilt ({regen}): {fail}")
            try:
                jpg, meta = _alt_card(it, pk, city, now, opener, regen)
                fail = None
                meta = dict(meta or {}, regen=regen)
            except Exception as ex:
                return None, meta, f"card not built: {str(ex)[:120]}", verdict, vis

    verdict = vis = None
    if jpg and not fail:
        jpg, meta, fail, verdict, vis = qa(jpg, meta, fail, mode)
    if mode == "photo" and (fail or not jpg):
        out["reasons"].append(f"photo card unusable ({fail}); falling back")
        mode = "map"; jpg = meta = None
        if _nonplace_map_ok(out):
            fail = None
            try: jpg, meta = build_map()
            except Exception as ex: fail = f"card not built: {str(ex)[:120]}"
            if jpg and not fail: jpg, meta, fail, verdict, vis = qa(jpg, meta, fail, mode)
        else:
            fail = "card not built: no verified photo and no exact place for a map card"
    own = bool(jpg) and not fail
    how = ""
    if own:
        if mode == "photo": conf, how = round(float(meta.get("photo_conf") or 0), 1), "photo"
        elif place: conf, how = score_place_card(it, pk, now, vis), "map card"
        else: conf, how = round(float(prog), 1), "map card at exact pin"
        if vetoes: conf = 0.0
    else:
        conf = confidence(prog, vetoes, None)
    cat = False
    if not own and not vetoes and c.get("link_card"):
        ok_c, why_c = _catalog_verified(it, out, c, st, opener)
        if ok_c: cat, conf, how = True, 85.0, "topic-catalog card (verified)"
        else: out["reasons"].append("catalog card not used: " + why_c)
    if not own and not cat:
        jpg, meta = None, {"kind": "catalog_fallback", "reason": fail}
        out["card_fallback"] = fail
    elif cat:
        jpg, meta = None, {"kind": "catalog_fallback", "reason": fail, "verified": True}
        out["card_fallback"] = fail
    post_ok = (own or cat) and not vetoes and (conf >= c["gate"] or (own and place))
    out.update(image=jpg, image_meta=meta, vision=card_vision_for_gate(verdict), card=bool(jpg), old_image_meta={k: v for k, v in (old_meta or {}).items() if k != "sources"},
               scores={"programmatic": prog, "vision": vis, "vetoes": vetoes}, confidence=conf, decision="post" if post_ok else "skip", verified=how if post_ok else "")
    if vetoes: out["reasons"] += vetoes
    if fail and not cat: out["reasons"].append("no verified image: " + fail)
    if own and not post_ok and not vetoes: out["reasons"].append(f"confidence {conf} < {c['gate']}")


CARD_JITTER = ((0.0, 0.0), (0.45, 0.0), (-0.45, 0.35), (0.0, -0.6))
CARD_REGEN_MAX = 2          # t622u: a card that fails its quality gate is rebuilt on a different base this many times
CARD_REGEN_BUDGET_S = 12    # ...and only while this many seconds of card work remain, so the 60 s identify-to-post budget holds


def _alt_card(it, pk, city, now, opener, i):
    """One alert card on a different unique base (an earlier satellite frame for an NWS polygon, a shifted globe centre for a pinned story)."""
    import alert_card as AC
    if pk and pk.get("ring"):
        st_full = US_ST.get((pk.get("states") or [""])[0], "")
        with _RENDER_LK:
            return AC.card_nws(pk, city, when_utc=datetime.fromtimestamp(now - 1800 * i, timezone.utc), st_full=st_full, opener=opener)
    dy, dx = CARD_JITTER[i % len(CARD_JITTER)]
    it2 = dict(it, lat=float(it["lat"]) + dy, lon=float(it["lon"]) + dx)
    with _RENDER_LK:
        return AC.card_wire(it2, ts=_iso_ts(it.get("fs") or it.get("t")) or now, opener=opener)


_TRANSIENT_RE = re.compile(r"HTTP Error 5\d\d|HTTP 5\d\d|web node (5\d\d|0)\b|timed out|TimeoutError|URLError|Connection|RemoteDisconnected|IncompleteRead|SSLError|"
                           r"Bad Gateway|Service Unavailable|Gateway Time|page check failed|fetch as Twitterbot failed|share image fetch failed|"
                           r"not registered on the story page: (?!web node 4)", re.I)


def transient_web(why):
    """t622u: True when a story-page / web-node check failed because the WEB is down or slow (a deploy 502, a 500, a timeout), not because the card is bad.
    Such a post is never blocked: it is retried every poll until /wire/<id> answers 200, or the story/warning is too old."""
    return bool(why) and bool(_TRANSIENT_RE.search(str(why)))


_PENDING = {}               # story id -> built post waiting for the web to come back (memory only; a scanner restart re-evaluates the fresh story)
_WIRE_LAST = {"t": 0.0, "items": []}   # last good /api/wire_tl answer: a web outage must not blank the candidate list
WIRE_STALE_S = 600


def _unique_card(jpg, meta, it, pk, city, now, c, opener=None):
    """t615u: an alert card whose background repeats an image already used (same place, same base) is rebuilt on a different base:
    an earlier satellite frame for an NWS polygon, a shifted globe centre for a pinned story. (jpg, meta, '' or why no unique card exists)."""
    import alert_card as AC
    sid = it.get("id")
    dup = ledger_dup(c, "", jpg, sid)
    if not dup: return jpg, meta, ""
    _log(f"card {sid}: background repeats {dup.get('why')} of {dup.get('story')}; rebuilding on a fresh base")
    for i in range(1, len(CARD_JITTER)):
        try:
            j2, m2 = _alt_card(it, pk, city, now, opener, i)
        except Exception:
            continue
        if not ledger_dup(c, "", j2, sid):
            m2 = dict(m2 or {}, unique_retry=i)
            return j2, m2, ""
    return None, meta, "no unique alert card (every base repeats a used image)"


def render_concurrency(env=None):
    """How many card/radar renders may run at once. Default 3 (Standard 2 GB plan). 1 restores the old 512 MB one-at-a-time lock. Capped at 3 so a burst stays well under 2 GB."""
    src = os.environ if env is None else env
    raw = src.get("X7_RENDER_CONCURRENCY", "3")
    try:
        n = int(str(raw).strip() or "3")
    except (TypeError, ValueError):
        n = 3
    return max(1, min(n, 3))


class _RenderLock:
    """A semaphore of size render_concurrency(), readable at acquire time so tests can change the env. Thread-safe; size 1 is the old Lock()."""
    def __init__(self):
        self._mu = threading.Lock()
        self._sem = None
        self._n = None
        self._local = threading.local()

    def _sem_for(self):
        n = render_concurrency()
        with self._mu:
            if self._sem is None or self._n != n:
                self._sem = threading.BoundedSemaphore(n)
                self._n = n
            return self._sem

    def __enter__(self):
        sem = self._sem_for()
        sem.acquire()
        stack = getattr(self._local, "stack", None)
        if stack is None:
            stack = []
            self._local.stack = stack
        stack.append(sem)
        return self

    def __exit__(self, *exc):
        self._local.stack.pop().release()
        return False


_RENDER_LK = _RenderLock()   # default 3 concurrent renders on the 2 GB plan; X7_RENDER_CONCURRENCY=1 serializes again


def _nws_card(pk, city, now, opener=None):
    """The v6 CRITICAL ALERT card for an NWS polygon (the same call _card_stage always made), runnable ahead of the text."""
    import alert_card as AC
    st_full = US_ST.get((pk.get("states") or [""])[0], "")
    with _RENDER_LK:
        return AC.card_nws(pk, city, when_utc=datetime.fromtimestamp(now, timezone.utc), st_full=st_full, opener=opener)


def _wire_card(it, now, opener=None):
    """The v6 card for a pinned (non-NWS) story, rendered ahead of the card stage so a photo that does not verify costs no extra time."""
    import alert_card as AC
    with _RENDER_LK:
        return AC.card_wire(it, ts=_iso_ts(it.get("fs") or it.get("t")) or now, opener=opener)


def _radar_card(pk, city, now, opener=None):
    """The NEXRAD + GOES composite for an NWS polygon (scoring input and the old fallback image); same arguments build() always passed."""
    import x7_image as XI
    sent = _iso_ts(pk["sent"][:19]) if pk["sent"] else None
    off = re.search(r"([+-])(\d\d):?(\d\d)$", pk["sent"] or "")
    if sent and off: sent -= (1 if off.group(1) == "+" else -1) * (int(off.group(2)) * 3600 + int(off.group(3)) * 60)
    cx = sum(p[0] for p in pk["ring"]) / len(pk["ring"]); cy = sum(p[1] for p in pk["ring"]) / len(pk["ring"])
    cnt = [x for x in pk["counties"] if x]
    area = (f"{cnt[0]} County" if len(cnt) == 1 else f"{len(cnt)} counties" if cnt else "") + (f", {pk['states'][0]}" if pk["states"] else "")
    if pk["states"][:1] == ["LA"]: area = area.replace("counties", "parishes").replace(" County", " Parish")
    t0 = _clock(pk["t0"]); lab = f"{t0[0]}:{t0[1]} {t0[2]} {pk['tz']}" if t0 else ""
    big = big_city_near(cy, cx)
    with _RENDER_LK:
        return XI.compose_alert(pk["ring"], ("TORNADO EMERGENCY" if pk["emergency"] and pk["event"].startswith("Tornado") else pk["event"].upper()),
                                f"{area} · {lab}" if lab else area, lab, city=city, big_city=big,
                                when_utc=datetime.fromtimestamp(min(now, max(sent or now, now - 1800)), timezone.utc), opener=opener)


def build(it, c, st, opener=None, now=None):
    """Everything short of publishing: text, image, scores, decision. Returns a dict (never raises)."""
    now = time.time() if now is None else now
    sid = it["id"]; link = post_link(c, it)
    out = {"id": sid, "rank": it.get("r"), "k": it.get("k"), "headline": it.get("h"), "link": link, "text": "", "decision": "skip", "reasons": [],
           "scores": {}, "confidence": 0.0, "image": None, "image_meta": {}, "ws": {}, "how": ""}
    try:
        au = alert_url(it)
        pk = None
        if au:
            try: pk = nws_pack(fetch_json(au, "application/geo+json", opener=opener, ua=NWS_UA))
            except Exception as ex: out["reasons"].append(f"alert fetch failed: {str(ex)[:80]}")
        if pk and re.search(r"\bWatch\b", pk["event"]):
            out.update(decision="skip", reasons=["watch"]); return out
        if pk and event_rule(pk["event"])[0] is None and not re.search(r"Warning|Emergency", pk["event"]):
            out.update(decision="skip", reasons=[f"event {pk['event']} not posted"]); return out
        if pk and pk.get("expires"):
            ex = _iso_ts(pk["expires"][:19]); off = re.search(r"([+-])(\d\d):?(\d\d)$", pk["expires"])
            if ex and off: ex -= (1 if off.group(1) == "+" else -1) * (int(off.group(2)) * 3600 + int(off.group(3)) * 60)
            if ex and now > ex:
                out.update(decision="skip", reasons=["warning already expired"]); return out
            if ex: out["exp_ts"] = ex
        pack_text = " ".join(str(it.get(k) or "") for k in ("h", "d", "s", "loc"))
        f_radar = f_card = f_photo = None
        if pk and pk["ring"]:
            # t623u: the v6 card (the image that posts) and the radar frame (scoring input) do not depend on the text: render them (up to render_concurrency() at a time) while the text is
            # composed (SPC outlook + WHY clause) instead of after it (~35 s serial)
            city0 = pick_city(pk)
            f_radar = pool().submit(_radar_card, pk, city0, now, opener)
            if c["card"]: f_card = pool().submit(_nws_card, pk, city0, now, opener)
        if pk:
            text, ws, tags, city, extra = compose_nws(it, pk, c, st, link, opener)
            pack_text += " " + pk["desc"] + " " + pk["headline"] + " " + extra.get("spc_text", "")
            out.update(text=text, ws=ws, how="nws", tags=tags, cluster=cluster_key(it, pk), spc=extra.get("spc_url"))
            try:   # CD-104: source time = the NWS 'sent' stamp (the warning's issue time), for source_to_post
                _st = _iso_ts((pk.get("sent") or "")[:19]); _of = re.search(r"([+-])(\d\d):?(\d\d)$", pk.get("sent") or "")
                if _st and _of: _st -= (1 if _of.group(1) == "+" else -1) * (int(_of.group(2)) * 3600 + int(_of.group(3)) * 60)
                if _st: out["src_ts"] = _st
            except Exception: pass
            if pk["ring"]:
                jpg, meta = f_radar.result(timeout=90)
                prog, sc, vetoes = score_radar(meta, pk, city)
            else:
                import x7_image as XI
                jpg, meta = XI.compose_mapcard(it.get("lat") or 0, it.get("lon") or 0, pk["event"].upper(), where_phrase(pk, city), et_label(now), opener=opener)
                prog, sc, vetoes = score_mapcard(meta, it)
        else:
            when_txt = et_label(_iso_ts(it.get("fs") or it.get("t")) or now)
            tags = wire_tags_clean(it)
            text, how, ws = generic_text(it, c, st, link, tags, when_txt, opener)
            pack_text += " " + when_txt          # the hook carries the story's first-seen date; it is a fact from the pack, not an invented number
            out.update(text=text, ws=ws, how=how, tags=tags, cluster=cluster_key(it))
            plat, plon, psrc = pin_for(it)
            if plat is None:
                out["reasons"].append("no pin and no safe place: " + str(psrc)); out["decision"] = "skip"; return out
            it = dict(it, lat=plat, lon=plon); out["pin_src"] = psrc
            if c["card"] and c.get("photo") and not place_driven(it):
                f_photo = pool().submit(_photo_card, it, c, st, opener, now)        # R-061: search + verify a free-licence photo while the text is composed
            if c["card"] and (place_driven(it) or _nonplace_map_ok(out)):
                f_card = pool().submit(_wire_card, it, now, opener)                 # the map card renders while the text/photo work runs (only where a map card may post)
            if c["card"]:
                jpg, meta = None, {}
                prog, sc, vetoes = score_card(it, psrc, now)
            else:
                import x7_image as XI
                tagw = {"conflict": "CONFLICT", "crime": "CRIME", "wreck": "CRASH", "infra": "INFRASTRUCTURE", "hazard": "HAZARD", "disease": "HEALTH ALERT",
                        "cyber": "CYBER ATTACK", "unrest": "UNREST", "weather": "SEVERE WEATHER", "space": "SPACE WEATHER", "markets": "MARKETS"}.get(it.get("k"), "MAJOR ALERT")
                jpg, meta = XI.compose_mapcard(float(it["lat"]), float(it["lon"]), tagw, str(it.get("loc") or "")[:40], when_txt, opener=opener)
                prog, sc, vetoes = score_mapcard(meta, it)
        ok, why = text_ok(out["text"], c, sid, pack_text)
        if not ok: vetoes = list(vetoes) + ["text: " + ", ".join(why)]
        missing = [k for k in ("what", "when", "where") if not (out["ws"].get(k) or "").strip()]
        if missing: vetoes = list(vetoes) + ["missing W: " + ",".join(missing)]
        if c["card"]:
            _card_stage(out, it, pk, locals().get("city"), jpg, meta, prog, vetoes, c, st, now, opener, pre_card=f_card, pre_photo=f_photo)
            return out
        # t519u: the image must look wonderful or nothing posts. Deterministic quality gate first (size, aspect, sharpness, upscale, JPEG, bars, placeholder),
        # then the strict vision verdict (watermark, stray text, credit text, caption, letterbox, blur, artifacts). A failure is a SKIP (no HOLD email, no fallback image).
        img_fail = []
        if SI.gate_on():
            g_ok, g_why, g_m = SI.gate(jpg, meta)
            out["image_gate"] = {"ok": g_ok, "reasons": g_why, "metrics": g_m}
            if not g_ok: img_fail = ["image gate: " + w for w in g_why]
        vis, vprob, verdict = (None, [], None)
        if not vetoes and not img_fail:
            vis, vprob, verdict = vision_check(jpg, f"{it.get('h')} | {out['ws'].get('where')} | {out['ws'].get('when')}", c, st, opener)
            if verdict is not None and SI.gate_on():
                g_ok, g_why, g_m = SI.gate(jpg, meta, verdict)
                out["image_gate"] = {"ok": g_ok, "reasons": g_why, "metrics": g_m, "vision": verdict}
                if not g_ok: img_fail = ["image gate: " + w for w in g_why]
        conf = confidence(prog, vetoes, vis)
        out.update(image=jpg, image_meta=meta, vision=verdict, scores={"programmatic": prog, "parts": sc, "vision": vis, "vision_notes": vprob, "vetoes": vetoes},
                   confidence=conf, decision="post" if conf >= c["gate"] else "skip")
        if img_fail:
            out.update(decision="skip", confidence=0.0); out["reasons"] += img_fail; out["image_rejected"] = True
        if vetoes: out["reasons"] += vetoes
        if conf < c["gate"] and not vetoes and not img_fail: out["reasons"].append(f"confidence {conf} < {c['gate']}")
    except Exception as ex:
        out["reasons"].append(f"build error {type(ex).__name__}: {str(ex)[:160]}"); out["decision"] = "skip"
        traceback.print_exc()
    return out


# ------------------------------------------------------------------ HOLD flow (retired, R-061)
def decide(hid, action, exp, sig, now=None, env=None):
    """R-061: holds are retired (no email is ever sent, so no live link exists). An old link in someone's inbox answers 410 and does nothing."""
    return 410, "Hold approvals are retired. The poster only posts a verified image, so nothing was posted from this link."


# ------------------------------------------------------------------ publishing
def hard_gate(c, b, now):
    """Last check before anything reaches X (Dec 4 2026, pt513u). '' = clear, else the reason it must not post. Never relaxed by a HOLD approval:
    rank 7+, fresh, a real JPEG attached, and exactly our one Heat Map link for this story. No text-only fallback exists."""
    try: r = int(b.get("rank") or 0)
    except (TypeError, ValueError): r = 0
    if r < c["min_rank"]: return f"rank {r} below {c['min_rank']}"
    fs = b.get("fs")
    if not isinstance(fs, (int, float)): return "no first-seen time"
    if (now - fs) / 60.0 > min(c["max_age_min"], MAX_AGE_CAP_MIN): return "story too old"
    jpg = b.get("image")
    catalog = c.get("link_card") and (b.get("image_meta") or {}).get("kind") == "catalog_fallback"
    if not catalog and not (isinstance(jpg, (bytes, bytearray)) and jpg[:2] == b"\xff\xd8" and len(jpg) >= 4000): return "no image"
    if not links_ok(b.get("text") or "", c, b.get("id")): return "story link missing or wrong"
    return ""


def node_post_raw(c, path, payload, timeout=60):
    """Like node_call, but returns (http code, dict) so a 4xx gate refusal from the web node can be read."""
    sec = _secret()
    if len(sec) < 32: raise RuntimeError("no worker secret")
    body = json.dumps(payload).encode(); ts = str(int(time.time()))
    sig = hmac.new(sec.encode(), f"{ts}\nPOST\n{path}\n{hashlib.sha256(body).hexdigest()}".encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(c["node"] + path, data=body, method="POST",
                                 headers={"X-BN-Ts": ts, "X-BN-Sig": sig, "User-Agent": UA, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return r.status, json.loads(read_deadline(r, 4_000_000, timeout + 30) or b"{}")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b"{}")
        except ValueError: return e.code, {}


def page_serves_image(c, sid, sha, opener=None):
    """True when the live /wire/<id> page carries THIS image (same sha) as its hero, og:image and twitter:image, and the image URL returns the same bytes."""
    s10 = sha[:10]
    want = f"/og/story/{sid}.jpg?v={s10}"
    try:
        req = urllib.request.Request(f"{c['site']}/wire/{sid}?x7v={s10}", headers={"User-Agent": UA, "Accept": "text/html"})
        with (opener or urllib.request.urlopen)(req, timeout=10) as r: page = r.read(3_000_000).decode("utf-8", "replace")
        og = re.search(r'<meta property="og:image" content="([^"]+)"', page); tw = re.search(r'<meta name="twitter:image" content="([^"]+)"', page)
        if not (og and tw and og.group(1).endswith(want) and tw.group(1).endswith(want)): return False, "page og:image / twitter:image is not the registered image"
        if f'class="s4-himg" src="{want}"' not in page: return False, "page hero is not the registered image"
        req = urllib.request.Request(f"{c['site']}{want}", headers={"User-Agent": UA})
        with (opener or urllib.request.urlopen)(req, timeout=10) as r: body = r.read(MAX_IMG)
        if hashlib.sha256(body).hexdigest() != sha: return False, "served image differs from the registered image"
        return True, ""
    except Exception as ex:
        return False, f"page check failed: {type(ex).__name__} {str(ex)[:80]}"


MAX_IMG = 4_500_000


def ensure_story_image(c, b, opener=None, sleep=time.sleep):
    """The one image the post, the story page hero and the share card all use (t519u + t520u). '' = the post may go out; else why it must not.
    1) re-run the quality gate on the exact bytes, 2) register them on the web node (which gates again and stores them), 3) prove the live page serves them."""
    jpg = b.get("image")
    ok, why, m = SI.gate(jpg, b.get("image_meta") or {}, b.get("vision"))
    if not ok: return "image gate: " + "; ".join(why[:4])
    sha = hashlib.sha256(jpg).hexdigest()
    creds = [{"what": x.get("what"), "license": x.get("license"), "url": x.get("url")} for x in ((b.get("image_meta") or {}).get("sources") or []) if isinstance(x, dict)]
    payload = {"kind": "image", "id": b["id"], "sha": sha, "jpg_b64": base64.b64encode(jpg).decode(), "credits": creds, "alt": str(b.get("headline") or "")[:200],
               "meta": {k: v for k, v in (b.get("image_meta") or {}).items() if k in ("source_w", "source_h", "third_party", "upscaled", "kind")},
               "image_kind": (b.get("image_meta") or {}).get("kind") or ""}
    last = "unknown"
    for i in range(3):
        try:
            code, r = node_post_raw(c, "/internal/x7/image", payload, timeout=20)
            if code == 200 and r.get("sha") == sha: break
            if code in (400, 422): return f"web node refused the image ({code}): {'; '.join(r.get('reasons') or [r.get('error') or ''])[:160]}"
            last = f"web node {code}"
        except Exception as ex:
            last = f"{type(ex).__name__} {str(ex)[:80]}"
        sleep(2)
    else:
        return "image not registered on the story page: " + last
    t_end = time.time() + 20                                              # CD-104 / t622u: ~2 s polls inside a hard 20 s cap (a hanging web must not hold the poll lock)
    for i in range(20):
        okp, why = page_serves_image(c, b["id"], sha, opener)
        if okp: return ""
        last = why
        if time.time() + 1 >= t_end: break
        sleep(1)                                                          # t623u: 1 s polls (was 2 s) while the page picks up the registered card
    return "story page does not serve the image: " + last


TWITTERBOT_UA = "Twitterbot/1.0"


def card_ready(c, link, sha=None, opener=None):
    """t570u: what X's card crawler will see for the post's exact link. '' = a summary_large_image card renders with a real image (the registered card
    when sha is given, else the page's topic-catalog card - never the lowercase-b logo); else the reason the post must not go out."""
    try:
        req = urllib.request.Request(link, headers={"User-Agent": TWITTERBOT_UA, "Accept": "text/html"})
        with (opener or urllib.request.urlopen)(req, timeout=10) as r:
            if r.status != 200: return f"page HTTP {r.status}"
            page = r.read(3_000_000).decode("utf-8", "replace")
    except Exception as ex:
        return f"page fetch as Twitterbot failed: {type(ex).__name__} {str(ex)[:80]}"
    tc = re.search(r'<meta name="twitter:card" content="([^"]+)"', page)
    ti = re.search(r'<meta name="twitter:image" content="([^"]+)"', page) or re.search(r'<meta property="og:image" content="([^"]+)"', page)
    if not tc or tc.group(1) != "summary_large_image": return "page has no summary_large_image twitter:card"
    if not ti: return "page has no twitter:image"
    img = html.unescape(ti.group(1))
    if re.search(r"share-logo|logo-1200|/favicon|apple-touch", img, re.I): return "share image is the logo"
    if sha and f"v={sha[:10]}" not in img: return "twitter:image is not the registered card"
    try:
        u = img if img.startswith("http") else c["site"] + img
        req = urllib.request.Request(u, headers={"User-Agent": TWITTERBOT_UA})
        with (opener or urllib.request.urlopen)(req, timeout=10) as r:
            ct = r.headers.get("Content-Type", ""); body = r.read(MAX_IMG)
        if not ct.startswith("image/"): return f"share image is {ct[:30]}"
        from PIL import Image as _I
        im = _I.open(io.BytesIO(body))
        if im.size[0] < 1200 or not (1.7 <= im.size[0] / im.size[1] <= 2.1): return f"share image {im.size[0]}x{im.size[1]} is not a large card"
        if sha and hashlib.sha256(body).hexdigest() != sha: return "share image bytes differ from the registered card"
    except Exception as ex:
        return f"share image fetch failed: {type(ex).__name__} {str(ex)[:80]}"
    sid = _sid_of(link)
    dup = ledger_dup(c, img, body, sid)
    if dup: return f"share image already used ({dup.get('why')} of {dup.get('story') or dup.get('url') or 'an earlier post'}); no duplicate imagery"
    CARD_SEEN[sid] = (img, body)
    return ""


CARD_SEEN = {}


def _sid_of(link):
    m = re.search(r"/(?:wire/|map\?story=)([A-Za-z0-9_-]+)", str(link or ""))
    return m.group(1) if m else ""


# ------------------------------------------------------------------ no duplicate imagery (t615u): ledger on the web disk, local mirror here
LEDGER_LOCAL = []          # [{url, sha, story, dh, ph, src}] seeded from @BLKOUTNTW + every post this process made (used when the web ledger is unreachable)


def _ledger_call(c, payload, timeout=8):
    try:
        code, r = node_post_raw(c, "/internal/x7/ledger", payload, timeout=timeout)
        return r if code == 200 else None
    except Exception:
        return None


def ledger_dup(c, url, body, story):
    """The used image this candidate repeats for another story (web ledger + local mirror), else None."""
    if not c.get("ledger", True): return None
    import image_ledger as IL
    dh, ph = IL.hashes(body) if body else (None, None)
    sha = hashlib.sha256(body).hexdigest() if body else ""
    k = IL.url_key(url)
    for e in LEDGER_LOCAL:
        if e.get("story") == story: continue
        if (k and e.get("url") == k) or (sha and e.get("sha") == sha) or IL.near(dh, ph, e.get("dh"), e.get("ph")):
            return dict(e, why="url" if k and e.get("url") == k else ("sha" if sha and e.get("sha") == sha else "near-duplicate"))
    r = _ledger_call(c, {"kind": "check", "url": url or "", "sha": sha, "dh": dh, "ph": ph, "story": story or ""})
    return (r or {}).get("dup")


def ledger_add(c, items):
    import image_ledger as IL
    for it in items:
        it["url"] = IL.url_key(it.get("url"))
        LEDGER_LOCAL.append(it)
    del LEDGER_LOCAL[:-5000]
    r = _ledger_call(c, {"kind": "add", "items": items}, timeout=15)
    return (r or {}).get("added")


def ledger_entry(body, url, story, src):
    import image_ledger as IL
    dh, ph = IL.hashes(body) if body else (None, None)
    return {"url": url or "", "sha": hashlib.sha256(body).hexdigest() if body else "", "story": story or "", "dh": dh, "ph": ph, "src": src}


def ledger_seed_from_x(c, kind, cr, requests=None, n=100, deadline_s=150):
    """First boot: every image already on @BLKOUTNTW (attached media and the og:image of each /wire/<id> link card) goes into the ledger."""
    t0 = time.time(); items = []
    try:
        if requests is None: import requests
        import eq_x_poster as X
        if kind != "oauth1": return 0
        u = X.API + "/2/users/me"
        r = requests.get(u, headers={**X.auth_header(kind, cr, "GET", u), "User-Agent": UA}, timeout=20)
        uid = (r.json().get("data") or {}).get("id") if r.status_code == 200 else None
        if not uid: return 0
        u = f"{X.API}/2/users/{uid}/tweets"
        params = {"max_results": str(n), "tweet.fields": "entities,attachments", "expansions": "attachments.media_keys", "media.fields": "url,preview_image_url,type"}
        r = requests.get(u, params=params, headers={"Authorization": X.oauth1_header("GET", u, cr, params), "User-Agent": UA}, timeout=20)
        if r.status_code != 200: return 0
        d = r.json()
        media = {m.get("media_key"): (m.get("url") or m.get("preview_image_url")) for m in ((d.get("includes") or {}).get("media") or [])}
        for t in d.get("data") or []:
            if time.time() - t0 > deadline_s: break
            blob = " ".join(str(x.get("expanded_url") or x.get("unwound_url") or "") for x in ((t.get("entities") or {}).get("urls") or []))
            sids = re.findall(r"/wire/([A-Za-z0-9_-]+)", blob)
            story = sids[0] if sids else "x:" + str(t.get("id"))
            for mk in ((t.get("attachments") or {}).get("media_keys") or []):
                mu = media.get(mk)
                if not mu: continue
                try:
                    with urllib.request.urlopen(urllib.request.Request(mu, headers={"User-Agent": UA}), timeout=15) as rr: body = rr.read(MAX_IMG)
                    items.append(ledger_entry(body, mu, story, "x_media"))
                except Exception: pass
            for x in ((t.get("entities") or {}).get("urls") or []):      # X's own copy of the link card image (what followers saw)
                ims = [im for im in (x.get("images") or []) if isinstance(im, dict) and im.get("url") and int(im.get("width") or 0) >= 600]
                for im in ims[:1]:
                    try:
                        with urllib.request.urlopen(urllib.request.Request(im["url"], headers={"User-Agent": UA}), timeout=15) as rr: body = rr.read(MAX_IMG)
                        items.append(ledger_entry(body, "", story, "x_card_img"))
                    except Exception: pass
            for sid in sids[:1]:
                try:
                    req = urllib.request.Request(f"{c['site']}/wire/{sid}", headers={"User-Agent": TWITTERBOT_UA})
                    with urllib.request.urlopen(req, timeout=15) as rr: page = rr.read(3_000_000).decode("utf-8", "replace")
                    m = re.search(r'<meta name="twitter:image" content="([^"]+)"', page) or re.search(r'<meta property="og:image" content="([^"]+)"', page)
                    if not m: continue
                    iu = html.unescape(m.group(1)); iu = iu if iu.startswith("http") else c["site"] + iu
                    with urllib.request.urlopen(urllib.request.Request(iu, headers={"User-Agent": TWITTERBOT_UA}), timeout=15) as rr: body = rr.read(MAX_IMG)
                    items.append(ledger_entry(body, iu, sid, "x_card"))
                except Exception: pass
    except Exception as ex:
        _log(f"ledger seed error {type(ex).__name__} {str(ex)[:80]}")
    if items:
        added = ledger_add(c, items)
        _log(f"ledger: seeded {len(items)} image(s) from @BLKOUTNTW posts and link cards ({'web ledger ' + str(added) if added is not None else 'web ledger unreachable, local only'})")
    return len(items)


def publish(c, text, jpg, requests=None):
    import eq_x_poster as X
    if requests is None: import requests
    kind, cr = X.creds()
    if not kind: raise X.Failed("no X credentials")
    if c.get("link_card"):
        return X.create_post(requests, kind, cr, text, None)       # t570u: no media; X renders the /wire/<id> summary_large_image card
    path = os.path.join("/tmp", f"x7_{hashlib.sha1(jpg).hexdigest()[:12]}.jpg")
    with open(path, "wb") as f: f.write(jpg)
    try:
        mid = X.upload_image(requests, kind, cr, path)
        return X.create_post(requests, kind, cr, text, mid)
    finally:
        try: os.remove(path)
        except OSError: pass


_X_UID = {}
_X_RECENT = {"t": 0.0, "ids": None}


def x_recent_cached(kind, cr, requests=None, ttl=30.0):
    """t623u: x_recent_wire_ids for the housekeeping pass of every poll. Polls are now ~5 s apart, so the timeline is read at most every ttl s there
    (production only; injected test clients always read). The pre-post check on a candidate is always a fresh read."""
    if requests is not None: return x_recent_wire_ids(kind, cr, requests)
    t = time.time()
    if _X_RECENT["ids"] is not None and t - _X_RECENT["t"] < ttl: return _X_RECENT["ids"]
    ids = x_recent_wire_ids(kind, cr, requests)
    if ids is not None: _X_RECENT.update(t=t, ids=ids)
    return ids


def x_recent_wire_ids(kind, cr, requests=None, n=50):
    """Story ids already linked from @BLKOUTNTW's own latest posts (None when X cannot be read). The scanner has no disk, so every deploy / restart lost the
    poster state and the first-boot seed swallowed every fresh rank 7+ story as 'seen'; with this the seed only needs to cover what X really has."""
    try:
        if requests is None: import requests
        import eq_x_poster as X
        if kind != "oauth1": return None
        uid = _X_UID.get(id(requests)) if requests is not None else _X_UID.get("prod")
        if not uid:
            u = X.API + "/2/users/me"
            r = requests.get(u, headers={**X.auth_header(kind, cr, "GET", u), "User-Agent": UA}, timeout=30)
            if r.status_code != 200: return None
            uid = (r.json().get("data") or {}).get("id")
            if not uid: return None
            _X_UID[id(requests) if requests is not None else "prod"] = uid        # t623u: the account id never changes; one read per fresh check, not two
        u = f"{X.API}/2/users/{uid}/tweets"
        params = {"max_results": str(n), "tweet.fields": "entities,text"}
        h = X.oauth1_header("GET", u, cr, params)
        r = requests.get(u, params=params, headers={"Authorization": h, "User-Agent": UA}, timeout=30)
        if r.status_code != 200: return None
        ids = set()
        for t in (r.json().get("data") or []):
            urls = ((t.get("entities") or {}).get("urls") or [])
            blob = " ".join(str(x.get("expanded_url") or x.get("unwound_url") or x.get("url") or "") for x in urls)
            blob += " " + str(t.get("text") or "")
            ids.update(re.findall(r"/(?:wire/|map\?story=)([A-Za-z0-9_-]+)", blob))
        return ids
    except Exception:
        return None


_POLL_LK = threading.RLock()
BURST_GAP_S = 1.0
_LAST_POST = {"t": 0.0}
MAX_BUILDS = 3             # t623u: stories built concurrently per poll (was two, one after the other)
_SEEN_AT = {}              # story id -> when this process first listed it as a candidate


def _release_memory():
    """t624u / 2 GB plan: a v6 card build peaks ~300 MB on top of the scanner's 250-360 MB baseline; three in parallel stay well under 2 GB. Hand the pages back
    (gc + glibc malloc_trim) as soon as the batch is done so the next alert, which can come right behind, never starts from a fat process. Never raises."""
    try:
        import gc, ctypes
        gc.collect()
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def poll_once(items=None, env=None, now=None, opener=None, requests=None):
    """One pass. Serialized (CD-104): the in-process offer() from the scanner cycle and the poll loop never build or post the same story twice."""
    with _POLL_LK:
        return _poll_once(items, env, now, opener, requests)


def _build_and_prepare(c, st, it, opener, now, live, fs0=None):
    """t625u: build() plus, for a story that is going to post, the web checks of publishing (image registration, page serves it, card crawler check) in
    the same worker, so the 2nd and 3rd story of a batch are ready the moment the 1st is posted instead of each doing ~5 s of checks in turn. The posts and
    every safety decision still run one by one in rank order; a failed or skipped prep is simply redone in order."""
    b = build(it, c, st, opener, now)
    b["_t_built"] = time.time()
    if fs0 is not None: b["fs"] = fs0
    try:
        if (live and _truthy(os.environ.get("X7_PREPARE", "1"), "1") and b.get("decision") == "post" and b.get("text")
                and (b.get("image") or (c.get("link_card") and (b.get("image_meta") or {}).get("kind") == "catalog_fallback"))
                and not hard_gate(c, b, now)):
            t_p = time.time(); b["_prep"] = _prepare_checks(c, b); b["prep_s"] = time.time() - t_p
    except Exception as ex:
        _log(f"prepare {it.get('id')} failed {type(ex).__name__} {str(ex)[:80]} (re-run in order)")
    return b


def _poll_once(items=None, env=None, now=None, opener=None, requests=None):
    out = {"posted": [], "dry": [], "held": [], "skipped": 0, "seeded": 0, "error": None}
    try:
        c = cfg(env); now = time.time() if now is None else now
        import eq_x_poster as X
        kind, cr = X.creds(env)
        live = bool(kind) and not c["dry_run"]
        STATUS.update(enabled=c["enabled"], mode=("live-" + kind) if live else ("dry-run" if kind else "dry-run-no-creds"), gate=c["gate"])
        with _LK:
            st = load_state(c["state"]) or new_state()
        STATUS["stage"] = "fetch_wire"
        if items is None: items = fetch_wire(c, opener)
        if not st.get("seeded"):
            # Dec 5 2026 (t602u): seed only what must not post (too old to post anyway, or already on X). Seeding every story swallowed the fresh ones on each
            # scanner restart. If X cannot be read, fall back to seeding everything (never a duplicate or a flood).
            on_x = x_recent_wire_ids(kind, cr, requests) if live else None
            n_seed = 0
            for it in items:
                fs = _iso_ts(it.get("fs") or it.get("t"))
                stale = fs is None or (now - fs) / 60.0 > c["max_age_min"]
                if on_x is None or stale or it.get("id") in on_x:
                    n_seed += 1
                    for k in keys_of(it): st["keys"][k] = int(now)
            st["seeded"] = True; save_state(c["state"], st); out["seeded"] = n_seed; STATUS["seeded"] = True
            _log(f"first boot: seeded {n_seed} of {len(items)} rank {c['min_rank']}+ stories as seen ({'X unreadable: all' if on_x is None else str(len(on_x)) + ' ids on X'}); nothing posted")
            return out
        STATUS["seeded"] = True
        # Dec 5 2026 (t614u/t618u): a manual @BLKOUTNTW post (Matt sharing /wire/<id>) must never be auto-posted after the fact.
        # First boot already seeds ids on the timeline; also re-read during a running process so a post that goes up between polls is skipped.
        if live:
            on_x = x_recent_cached(kind, cr, requests)
            if on_x:
                n_x = 0
                for it in items:
                    if it.get("id") in on_x and not any(k in st["keys"] for k in keys_of(it)):
                        for k in keys_of(it): st["keys"][k] = int(now)
                        n_x += 1
                        _log(f"skip {it.get('id')} [{it.get('k')} r{it.get('r')}]: already on @BLKOUTNTW (manual or prior post)")
                if n_x:
                    save_state(c["state"], st)
        # 1) R-061: the HOLD / approve queue is retired. A queue left in an old state file is dropped, never posted.
        if st.get("queue"):
            log_event(c, {"event": "retired_hold_queue_dropped", "n": len(st["queue"])}); st["queue"] = []
        # 1b) t622u: posts that waited for the web (deploy 502 / story page 500) go first
        _retry_pending(c, st, live, out, requests)
        # 2) new stories
        cand = []
        for it in items:
            if any(k in st["keys"] for k in keys_of(it)): continue
            ok, why = eligible(it, c)
            if not ok:
                if why == "watch": STATUS["watch_dropped"] += 1
                _log(f"skip {it.get('id')} [{it.get('k')} r{it.get('r')}]: not eligible ({why}): {str(it.get('h') or '')[:90]}")
                for k in keys_of(it): st["keys"][k] = int(now)
                out["skipped"] += 1; continue
            fs = _iso_ts(it.get("fs") or it.get("t"))
            if fs is None or (now - fs) / 60.0 > c["max_age_min"] or fs - now > 3600:
                _log(f"skip {it.get('id')} [{it.get('k')} r{it.get('r')}]: age {'unknown' if fs is None else str(int((now - fs) / 60)) + ' min'} (cap {int(c['max_age_min'])}): {str(it.get('h') or '')[:90]}")
                for k in keys_of(it): st["keys"][k] = int(now)
                out["skipped"] += 1; continue
            cand.append((-int(it.get("r") or 0), -fs, it))
        cand.sort(key=lambda x: (x[0], x[1]))
        t_poll = time.time()
        for _, _nfs, _it in cand:
            _SEEN_AT.setdefault(_it["id"], t_poll)                  # t623u: when this process first had the story (for the stage breakdown)
        # t623u: the slow parts of each candidate (story-page wait, X timeline read, text + card + radar + vision) run CONCURRENTLY, for up to MAX_BUILDS
        # stories at once; the safety decisions and the posts below stay sequential and in rank order, exactly as before.
        batch = []
        for _, nfs, it in cand[:MAX_BUILDS]:
            if sent_today(st, now) + len(batch) >= c["max_per_day"]:
                _log_throttled("maxday", f"waiting: {sent_today(st, now)} posts today (cap {c['max_per_day']}); {len(cand)} candidate(s) unposted"); break
            gate_notes = []
            if c["require_deeplink"] and not deeplink_ready(c):
                STATUS["waiting_deeplink"] += 1
                _log_throttled("deeplink", f"waiting: map deep link not live on {c['site']}/map; {len(cand)} candidate(s) held back")
                if live: break                                      # not recorded: posts once the map deep link is live (while fresh)
                gate_notes.append("live would wait: map deep link not live")
            fs0 = -nfs
            job = {"it": it, "fs0": fs0, "notes": gate_notes, "t0": time.time()}
            if c["require_s4"]:
                # CD-104: poll the story page fast inside the budget instead of skipping to the next poll; t623u: while the card is being built
                deadline = time.time() + max(4.0, min(c["page_wait_s"], c["budget_s"] - 20 - max(0.0, time.time() - fs0)))
                job["page"] = pool().submit(wait_story_page, c, it["id"], deadline)
            if live: job["xrec"] = pool().submit(x_recent_wire_ids, kind, cr, requests)     # fresh manual-post check, read while we build; enforced before the post
            job["build"] = pool().submit(_build_and_prepare, c, st, it, opener, now, live, fs0)
            batch.append(job)
        for job in batch:
            it = job["it"]; fs0 = job["fs0"]; gate_notes = job["notes"]
            STATUS["stage"] = "build " + str(it["id"])
            b = job["build"].result()
            t_built = b.get("_t_built") or time.time()
            STATUS["stage"] = "decided " + str(it["id"])
            b["fs"] = fs0
            b.setdefault("src_ts", _iso_ts(it.get("t")))
            b["t_seen"] = _SEEN_AT.get(it["id"]); b["t_build0"] = job["t0"]; b["t_built"] = t_built
            page_ok = True
            if job.get("page") is not None and b["decision"] != "skip":
                okp, waited, tries = job["page"].result()
                page_ok = okp
                if waited > 4: _log(f"page {it['id']}: /wire/{it['id']} {'200 after' if okp else 'still not 200 after'} {waited:.1f}s ({tries} tries)")
                if not okp:
                    STATUS["waiting_cd82"] += 1
                    late = time.time() - fs0 > c["budget_s"]
                    _log(f"waiting: /wire/{it['id']} not 200 with the story layout after {waited:.1f}s; deferred until it is" + (" ALERT over 60s" if late else ""))
                    if late: log_event(c, {"event": "latency_alert", "id": it["id"], "stage": "story page", "identify_to_now_s": round(time.time() - fs0, 1)})
                    gate_notes.append("live would wait: /wire/<id> not 200 yet")
            b["reasons"] += gate_notes
            for k in keys_of(it): st["keys"][k] = int(now)
            ck = b.get("cluster") or cluster_key(it)
            if b["decision"] != "skip" and clustered(st, ck, now, c["cluster_min"]):
                b["decision"] = "skip"; b["reasons"].append("clustered:" + ck); STATUS["clustered"] += 1
            rec = {"event": "decision", "id": it["id"], "rank": it.get("r"), "k": it.get("k"), "decision": b["decision"], "confidence": b["confidence"], "verified": b.get("verified") or "", "photo": b.get("photo_log"),
                   "scores": b["scores"], "reasons": b["reasons"], "text": b["text"], "how": b.get("how"), "ws": b.get("ws"),
                   "image": {k: v for k, v in (b.get("image_meta") or {}).items() if k != "bbox"}}
            log_event(c, rec)
            _log(f"decision {it['id']} [{it.get('k')} r{it.get('r')}] {b['decision']} conf {b['confidence']} img={(b.get('image_meta') or {}).get('kind') or ('none' if not b.get('image') else '?')} "
                 f"verified={b.get('verified') or '-'} reasons={'; '.join(b['reasons'])[:240]} vetoes={(b.get('scores') or {}).get('vetoes')}")
            if b["decision"] != "post" and live:
                _register_card_async(c, b)                     # t615u: a manual share of this story gets its own unique card, never catalog stock
            if b["decision"] == "skip":
                out["skipped"] += 1; STATUS["skipped"] += 1; continue
            cat_ok = bool(c.get("link_card")) and (b.get("image_meta") or {}).get("kind") == "catalog_fallback"
            if b["decision"] != "post" or not (b.get("image") or cat_ok) or not b["text"]:
                # R-061: no verified image (or no text): skip quietly. A log line and a decision record, never an email.
                _log(f"skip {it['id']} [{it.get('k')} r{it.get('r')}]: no verified image or text ({'; '.join(b['reasons'])[:200]})"
                     + (" ALERT: a place-driven rank 7+ alert was NOT posted (no map card could be built)" if place_driven(it) and b["text"] else ""))
                log_event(c, {"event": "skip_unverified", "id": it["id"], "reasons": b["reasons"][:6]})
                out["skipped"] += 1; STATUS["skipped"] += 1
                continue
            if not live:
                st["clusters"][ck] = int(now)
                _log(f"DRY RUN would post {it['id']} [{it.get('k')} r{it.get('r')}] conf {b['confidence']}:\n{b['text']}")
                out["dry"].append(b["text"]); STATUS["dry_run_logged"] += 1
                try:
                    if b.get("image"):
                        with open(os.path.join(os.path.dirname(c["state"]) or ".", f"x7_dry_{it['id']}.jpg"), "wb") as f: f.write(b["image"])
                except OSError: pass
                continue
            # live from here: a manual @BLKOUTNTW post of this story, read fresh while we built, always wins
            try: on_x_now = job["xrec"].result(timeout=20) or set()
            except Exception: on_x_now = set()
            if it.get("id") in on_x_now:
                _log(f"skip {it.get('id')}: already on @BLKOUTNTW (manual or prior post); built card discarded")
                out["skipped"] += 1; continue
            now_p = now + (time.time() - t_poll)                     # the poll's clock advanced by the time the builds took (== time.time() in production)
            if sent_today(st, now_p) >= c["max_per_day"]:
                _log_throttled("maxday", f"waiting: {sent_today(st, now)} posts today (cap {c['max_per_day']})"); break
            gap = BURST_GAP_S - (time.time() - _LAST_POST["t"])
            if gap > 0 and int(c["min_gap_s"] or 0) > 0: time.sleep(min(BURST_GAP_S, gap))      # a very short burst pause between two posts (was 5 s, t623u: 1 s)
            if not page_ok:                                          # t623u: built, but /wire/<id> is not 200 yet: wait for it in _PENDING (retried every poll)
                if not _defer_for_web(c, b, time.time(), "story page not 200 with the story layout yet"):
                    _log(f"skip {it['id']}: /wire/{it['id']} never reached the story layout and the story/warning is too old to post")
                continue                                          # never post to a page that is not live
            STATUS["stage"] = "publish " + str(it["id"])
            b["t_pub0"] = time.time()
            pid = _publish_record(c, st, b, now_p, requests, prep=b.pop("_prep", None))
            if pid:
                _LAST_POST["t"] = time.time()
                st["clusters"][ck] = int(now)
                out["posted"].append(pid)
        STATUS["stage"] = "idle"
        if batch: _release_memory()
        STATUS["posted_today"] = sent_today(st, now)
        _log_throttled("beat", f"alive: {len(items)} rank {c['min_rank']}+ on the wire, {len(cand)} candidate(s) this poll, {out['skipped']} skipped, {STATUS['posted']} posted since boot, "
                               f"{sent_today(st, now)} today, vision ok/fail {STATUS['vision_ok']}/{STATUS['vision_fail']}", 900)
        _prune(st, now); save_state(c["state"], st)
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"[:300]; STATUS["errors"] += 1; STATUS["last_error"] = out["error"]
        _log("poll error " + out["error"])
    return out


def _prepare_checks(c, b):
    """t625u: the network half of publishing (register the exact image on the story page and prove the page serves it; prove X's card crawler sees it
    and that it is not a duplicate image). Pure checks of the web: nothing is posted and no state is written. Returns
    {"stage": None|"image"|"card", "bad": reason or "", "image_ok": bool, "card_ok": bool}."""
    out = {"stage": None, "bad": "", "image_ok": False, "card_ok": False}
    catalog = (b.get("image_meta") or {}).get("kind") == "catalog_fallback"
    if SI.gate_on() and not catalog:
        bad = ensure_story_image(c, b)
        if bad:
            out.update(stage="image", bad=bad); return out
        out["image_ok"] = True
    if c.get("link_card"):
        urls = _URL_ANY.findall(b.get("text") or "")
        bad = card_ready(c, urls[0] if urls else "", None if catalog else hashlib.sha256(b["image"]).hexdigest())
        if bad:
            out.update(stage="card", bad=bad); return out
        out["card_ok"] = True
    return out


def _publish_record(c, st, b, now, requests=None, prep=None):
    import eq_x_poster as X
    bad = hard_gate(c, b, now)
    if bad:
        st["posts"].append({"id": b["id"], "status": "blocked", "ts": int(now), "confidence": b.get("confidence"), "approved": bool(b.get("approved"))})
        log_event(c, {"event": "blocked_by_hard_gate", "id": b["id"], "reason": bad}); STATUS["skipped"] += 1
        _log(f"blocked {b['id']}: {bad}"); save_state(c["state"], st)
        return None
    catalog = (b.get("image_meta") or {}).get("kind") == "catalog_fallback"
    # t625u: the image registration + card check can run ahead (in parallel with the earlier stories of the batch); a clean result or a hard refusal is reused,
    # a transient web error is re-run here, in order, exactly as before (so it still defers).
    pre = prep if (prep and (not prep.get("bad") or not transient_web(prep["bad"]))) else _prepare_checks(c, b)
    bad = pre.get("bad")
    if pre.get("stage") == "image":
        if bad and transient_web(bad) and _defer_for_web(c, b, now, bad): return None
        if bad:
            st["posts"].append({"id": b["id"], "status": "blocked", "ts": int(now), "confidence": b.get("confidence"), "approved": bool(b.get("approved"))})
            log_event(c, {"event": "blocked_by_image_gate", "id": b["id"], "reason": bad}); STATUS["skipped"] += 1
            _log(f"blocked {b['id']}: {bad}"); save_state(c["state"], st)
            return None
    if pre.get("image_ok"):
        log_event(c, {"event": "image_on_story_page", "id": b["id"], "sha": hashlib.sha256(b["image"]).hexdigest()})
    if pre.get("stage") == "card":
        if bad and transient_web(bad) and _defer_for_web(c, b, now, bad): return None
        if bad:
            st["posts"].append({"id": b["id"], "status": "blocked", "ts": int(now), "confidence": b.get("confidence"), "approved": bool(b.get("approved"))})
            log_event(c, {"event": "blocked_by_card_check", "id": b["id"], "reason": bad}); STATUS["skipped"] += 1
            _log(f"blocked {b['id']}: {bad}"); save_state(c["state"], st)
            return None
    if pre.get("card_ok"):
        log_event(c, {"event": "card_ready", "id": b["id"], "catalog": bool(catalog)})
    rec = {"id": b["id"], "status": "pending", "ts": int(now), "confidence": b.get("confidence"), "approved": bool(b.get("approved"))}
    st["posts"].append(rec); save_state(c["state"], st)              # write-ahead: never a double post
    try:
        pid = publish(c, b["text"], b["image"], requests)
        rec.update(status="posted", post_id=pid)
        STATUS["posted"] += 1; STATUS["last_post_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)); STATUS["last_post_id"] = pid
        log_event(c, {"event": "posted", "id": b["id"], "post_id": pid, "url": f"https://x.com/BLKOUTNTW/status/{pid}", "text": b["text"],
                      "confidence": b.get("confidence"), "approved": bool(b.get("approved"))})
        _log(f"posted {b['id']} -> {pid}")
        try:
            seen = CARD_SEEN.pop(b["id"], None)
            ent = []
            if b.get("image"): ent.append(ledger_entry(b["image"], f"/og/story/{b['id']}.jpg", b["id"], "x7_card"))
            if seen: ent.append(ledger_entry(seen[1], seen[0], b["id"], "x7_share"))
            po = (b.get("image_meta") or {}).get("photo_orig")
            if po: ent.append(ledger_entry(None, po, b["id"], "x7_photo_src"))        # R-061: the source photo itself is never used again
            if ent: ledger_add(c, ent)
        except Exception as ex:
            _log(f"ledger add failed {type(ex).__name__} {str(ex)[:80]}")
        _latency(c, b, pid)
        return pid
    except X.Ambiguous as ex:
        rec["status"] = "unknown"; STATUS["errors"] += 1; STATUS["last_error"] = f"create: {ex}"[:200]
        log_event(c, {"event": "post_unknown", "id": b["id"], "error": str(ex)[:200]})
    except Exception as ex:
        rec["status"] = "failed"; STATUS["errors"] += 1; STATUS["last_error"] = str(ex)[:200]
        log_event(c, {"event": "post_failed", "id": b["id"], "error": str(ex)[:200]})
    finally:
        save_state(c["state"], st)
    return None


def _defer_for_web(c, b, now, why):
    """t622u: the story page / web node is down or erroring (deploy 502, 500, timeout). The post is NOT blocked and NOT recorded as handled: it waits in _PENDING
    and the poll loop retries it every ~15 s (page polled every ~2 s) until /wire/<id> is 200, then posts with the /wire link. ALERT once past the 60 s budget.
    Returns False when it must not wait (story or warning too old: the normal hard gate then blocks it)."""
    t = time.time()
    if (b.get("exp_ts") and t > b["exp_ts"]) or hard_gate(c, dict(b, image=b.get("image") or b""), t) in ("story too old",):
        return False
    b["_retry"] = True
    if not b.get("_deferred_at"):
        b["_deferred_at"] = t
        _log(f"deferred {b['id']}: web not ready ({str(why)[:100]}); retrying until /wire/{b['id']} is 200 (card is built and held in memory)")
    fs = b.get("fs") if isinstance(b.get("fs"), (int, float)) else None
    if fs is not None and t - fs > c.get("budget_s", 60) and not b.get("_alerted"):
        b["_alerted"] = True
        _log(f"ALERT over 60s: {b['id']} identified {t - fs:.0f}s ago and still waiting for the web ({str(why)[:80]})")
        try: log_event(c, {"event": "latency_alert", "id": b["id"], "stage": "web outage", "identify_to_now_s": round(t - fs, 1)})
        except Exception: pass
    _PENDING[b["id"]] = b
    while len(_PENDING) > 12: _PENDING.pop(next(iter(_PENDING)), None)
    return True


def _retry_pending(c, st, live, out, requests=None):
    """t622u: retry every post that waited for the web; runs first in each poll (and after each scanner-cycle offer)."""
    if not live: return
    for sid, b in list(_PENDING.items()):
        _PENDING.pop(sid, None)
        t = time.time()
        if b.get("exp_ts") and t > b["exp_ts"]:
            _log(f"pending {sid}: its warning expired while the web was down; not posting"); continue
        okp, waited, tries = wait_story_page(c, sid, t + 10)
        if not okp:
            _PENDING[sid] = b
            if b.get("fs") is not None and t - b["fs"] > c.get("budget_s", 60) and not b.get("_alerted"):
                b["_alerted"] = True; _log(f"ALERT over 60s: {sid} still waiting for /wire/{sid} to return 200 ({t - b['fs']:.0f}s since identified)")
            continue
        b["_retry"] = False
        pid = _publish_record(c, st, b, time.time(), requests)
        if b.get("_retry"): continue                   # still not ready: _defer_for_web put it back
        if pid:
            out["posted"].append(pid)
            _log(f"pending {sid}: posted {pid} after the web came back ({b.get('_deferred_at') and int(time.time() - b['_deferred_at'])} s deferred)")
            if b.get("cluster"): st["clusters"][b["cluster"]] = int(t)


def _register_card_async(c, b):
    """t615u: put a rank 7+ story's gated, unique v6 card on its /wire/<id> page even when x7 does not post it (clustered, held, Matt posting
    it himself), so the share card is that story's own image, not a repeated topic-catalog photo. Background thread: never delays a post."""
    jpg = b.get("image"); meta = b.get("image_meta") or {}
    if not (isinstance(jpg, (bytes, bytearray)) and meta.get("kind") == "alert_card" and SI.gate_on()): return
    def _go():
        try:
            ok, why, _m = SI.gate(jpg, meta, b.get("vision"))
            if not ok: return
            sha = hashlib.sha256(jpg).hexdigest()
            payload = {"kind": "image", "id": b["id"], "sha": sha, "jpg_b64": base64.b64encode(jpg).decode(), "alt": str(b.get("headline") or "")[:200],
                       "credits": [{"what": x.get("what"), "license": x.get("license"), "url": x.get("url")} for x in (meta.get("sources") or []) if isinstance(x, dict)],
                       "meta": {k: v for k, v in meta.items() if k in ("source_w", "source_h", "third_party", "upscaled", "kind")}, "image_kind": "alert_card"}
            code, r = node_post_raw(c, "/internal/x7/image", payload)
            if code == 200 and r.get("sha") == sha:
                ledger_add(c, [ledger_entry(jpg, f"/og/story/{b['id']}.jpg", b["id"], "x7_card_page")])
                _log(f"card {b['id']}: registered as the story page share card ({b.get('decision')})")
        except Exception as ex:
            _log(f"card {b.get('id')}: page registration failed {type(ex).__name__} {str(ex)[:80]}")
    try: threading.Thread(target=_go, name="x7-card-page", daemon=True).start()
    except Exception: pass


def _latency(c, b, pid):
    """CD-104: identify-to-post (wire first-seen) and source-to-post (NWS sent / source time) for every live post; ALERT over the budget."""
    t = time.time()
    idt = b.get("fs") if isinstance(b.get("fs"), (int, float)) else None
    src = b.get("src_ts") if isinstance(b.get("src_ts"), (int, float)) else None
    i2p = None if idt is None else round(t - idt, 1)
    s2p = None if src is None else round(t - src, 1)
    over = i2p is not None and i2p > c.get("budget_s", 60)
    # t623u: where the seconds went. to_seen = wire first-seen -> this process first listed the story; build = text + radar + card + vision + page wait
    # (concurrent); wait = decision made -> publish started; publish = image registration + page/card checks + the X post
    stg = {}
    try:
        ts, b0, b1, p0 = (b.get(k) if isinstance(b.get(k), (int, float)) else None for k in ("t_seen", "t_build0", "t_built", "t_pub0"))
        if idt is not None and ts: stg["to_seen"] = round(ts - idt, 1)
        if b0 and b1: stg["build"] = round(b1 - b0, 1)
        if b1 and p0: stg["wait"] = round(p0 - b1, 1)
        if isinstance(b.get("prep_s"), (int, float)): stg["prep"] = round(b["prep_s"], 1)       # t625u: image registration + card check, run in parallel before the post (inside "wait")
        if p0: stg["publish"] = round(t - p0, 1)
        wt = _FRESH_TR.get(b.get("id")) or {}
        if wt.get("accepted") and wt.get("released"):       # t625u: the web's own stages (hub accept -> release -> listed on the fresh feed), epoch seconds on the web clock
            stg["hub_wait"] = round(wt["released"] - wt["accepted"], 1)
            if wt.get("listed"): stg["web_list"] = round(wt["listed"] - wt["released"], 1)
            if wt.get("listed") and ts: stg["feed_to_seen"] = round(ts - wt["listed"], 1)
            if idt is not None and wt.get("accepted"): stg["accept_to_post"] = round(t - wt["accepted"], 1)
    except Exception: pass
    _log(f"latency {b['id']} post={pid} identify_to_post={i2p}s source_to_post={s2p}s" + (f" stages={stg}" if stg else "") + (" ALERT over 60s" if over else ""))
    try: log_event(c, {"event": "latency", "id": b["id"], "post_id": pid, "identify_to_post_s": i2p, "source_to_post_s": s2p, "alert": over, "stages": stg})
    except Exception: pass


def _prune(st, now):
    st["keys"] = {k: v for k, v in st["keys"].items() if now - v < 4 * 86400}
    st["posts"] = [p for p in st["posts"] if now - p["ts"] < 7 * 86400]
    st["holds"] = {k: v for k, v in st["holds"].items() if now - v["ts"] < 2 * 86400}
    st["clusters"] = {k: v for k, v in st["clusters"].items() if now - v < 86400}


# ------------------------------------------------------------------ HTTP (mounted by scanner_worker.H)
def http_get(path, qs):
    """(code, content_type, body bytes) or None when the path is not ours."""
    if path.startswith("/x7/img/") or path == "/x7/decide":
        return 410, "text/plain", b"retired: x7 no longer holds posts for approval"            # R-061: old hold links and hold images are gone
    return None


def http_post(path, body):
    if path != "/x7/decide": return None
    code, msg = decide("", "", 0, "")
    page = f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><body style='background:#0b0d12;color:#f2f4f8;font:17px system-ui;padding:24px'><p>{html.escape(msg)}</p>"
    return code, "text/html; charset=utf-8", page.encode()


# ------------------------------------------------------------------ thread
def offer(it, identified_at=None, env=None, opener=None, requests=None, now=None):
    """Event-driven entry (t618u): post one rank 7+ story immediately, no 60 s poll wait and no map3 round-trip.
    identified_at is when the scanner first had this story (defaults to its first-seen). Logs identify_to_post seconds and ALERT if over 60."""
    t_id = identified_at or _iso_ts((it or {}).get("fs") or (it or {}).get("t")) or time.time()
    now = time.time() if now is None else now
    rec = {"id": (it or {}).get("id"), "decision": "skip", "posted": None, "elapsed_s": None, "reasons": []}
    try:
        c = cfg(env)
        import eq_x_poster as X
        kind, cr = X.creds(env)
        live = bool(kind) and not c["dry_run"]
        with _LK:
            st = load_state(c["state"]) or new_state()
        if not st.get("seeded"):
            poll_once(items=[it] if it else [], env=env, now=now, opener=opener, requests=requests)
            st = load_state(c["state"]) or st
            # first boot seeds only stale / already-on-X and returns without posting; fall through for a fresh item
        if not it or not it.get("id"):
            rec["reasons"] = ["no item"]; rec["elapsed_s"] = time.time() - t_id; return rec
        if any(k in st["keys"] for k in keys_of(it)):
            rec["reasons"] = ["already seen"]; rec["elapsed_s"] = time.time() - t_id; return rec
        if live:
            on_x = x_recent_wire_ids(kind, cr, requests) or set()
            if it.get("id") in on_x:
                for k in keys_of(it): st["keys"][k] = int(now)
                save_state(c["state"], st)
                _log(f"skip {it.get('id')}: already on @BLKOUTNTW (manual or prior post)")
                rec["reasons"] = ["already on X"]; rec["elapsed_s"] = time.time() - t_id; return rec
        ok, why = eligible(it, c)
        if not ok:
            for k in keys_of(it): st["keys"][k] = int(now)
            save_state(c["state"], st)
            rec["reasons"] = [why or "not eligible"]; rec["elapsed_s"] = time.time() - t_id; return rec
        out = poll_once(items=[it], env=env, now=now, opener=opener, requests=requests)
        rec["decision"] = "posted" if out.get("posted") else ("dry" if out.get("dry") else ("held" if out.get("held") else "skip"))
        rec["posted"] = (out.get("posted") or [None])[0]
        rec["reasons"] = [out.get("error")] if out.get("error") else []
    except Exception as ex:
        rec["reasons"] = [f"{type(ex).__name__}: {ex}"[:200]]
        _log("offer error " + rec["reasons"][0])
    rec["elapsed_s"] = time.time() - t_id
    over = rec["elapsed_s"] > 60
    _log(f"latency {rec.get('id')} identify_to_post={rec['elapsed_s']:.1f}s decision={rec['decision']}"
         + (" ALERT over 60s" if over else ""))
    return rec


def offer_batch(items, identified_at=None, env=None, opener=None, requests=None):
    """t624u (Dec 5 2026): offer every rank 7+ story of one scanner cycle TOGETHER. offer() ran one story at a time (a full build + post each, back to back),
    so the 2nd and 3rd warning of a tornado outbreak waited behind the 1st (~25 s each). Same pre-checks as offer() (already seen, already on @BLKOUTNTW, eligible),
    then ONE poll_once over the survivors: their story-page waits, X timeline read and text/card/radar/vision builds overlap (MAX_BUILDS at a time) and the safety
    decisions and posts still run one by one in rank order, so no duplicate, no manual-post double and no gate changes. Returns one record per item."""
    t_wall = time.time()
    recs = {}
    cands = []
    try:
        c = cfg(env)
        import eq_x_poster as X
        kind, cr = X.creds(env)
        live = bool(kind) and not c["dry_run"]
        now = time.time()
        with _LK:
            st = load_state(c["state"]) or new_state()
        if not st.get("seeded"):
            poll_once(items=list(items), env=env, now=now, opener=opener, requests=requests)       # first boot seeds only stale / already-on-X; fresh ones fall through
            st = load_state(c["state"]) or st
        on_x = None
        for it in items:
            rec = {"id": (it or {}).get("id"), "decision": "skip", "posted": None, "elapsed_s": None, "reasons": []}
            recs[id(it)] = rec
            if not it or not it.get("id"):
                rec["reasons"] = ["no item"]; continue
            if any(k in st["keys"] for k in keys_of(it)):
                rec["reasons"] = ["already seen"]; continue
            if live:
                if on_x is None: on_x = x_recent_wire_ids(kind, cr, requests) or set()          # one timeline read for the whole batch
                if it.get("id") in on_x:
                    for k in keys_of(it): st["keys"][k] = int(now)
                    save_state(c["state"], st)
                    _log(f"skip {it.get('id')}: already on @BLKOUTNTW (manual or prior post)")
                    rec["reasons"] = ["already on X"]; continue
            ok, why = eligible(it, c)
            if not ok:
                for k in keys_of(it): st["keys"][k] = int(now)
                save_state(c["state"], st)
                rec["reasons"] = [why or "not eligible"]; continue
            cands.append(it)
        if cands:
            out = poll_once(items=cands, env=env, now=now, opener=opener, requests=requests)
            st2 = load_state(c["state"]) or {}
            done = {p.get("id"): p for p in (st2.get("posts") or []) if p.get("status") == "posted" and int(p.get("ts") or 0) >= int(now) - 1}
            for it in cands:
                rec = recs[id(it)]; pr = done.get(it.get("id"))
                if pr: rec["decision"] = "posted"; rec["posted"] = pr.get("post_id")
                else: rec["decision"] = "dry" if out.get("dry") else ("held" if out.get("held") else "skip")
                rec["reasons"] = [out.get("error")] if out.get("error") else []
    except Exception as ex:
        for rec in recs.values(): rec["reasons"] = [f"{type(ex).__name__}: {ex}"[:200]]
        _log("offer_batch error " + f"{type(ex).__name__}: {ex}"[:200])
    out_l = []; cand_ids = {id(x) for x in cands}
    for it in items:
        rec = recs.get(id(it)) or {"id": (it or {}).get("id"), "decision": "skip", "posted": None, "elapsed_s": None, "reasons": ["not offered"]}
        t_id = identified_at or _iso_ts((it or {}).get("fs") or (it or {}).get("t")) or t_wall
        rec["elapsed_s"] = time.time() - t_id
        if id(it) in cand_ids:
            _log(f"latency {rec.get('id')} identify_to_post={rec['elapsed_s']:.1f}s decision={rec['decision']}" + (" ALERT over 60s" if rec["elapsed_s"] > 60 else ""))
        out_l.append(rec)
    return out_l


def offer_fresh(identified_at=None, env=None, opener=None, requests=None):
    """In-process handoff after a scanner cycle: fetch the live wire once (not map3) and offer every new rank 7+ immediately."""
    c = cfg(env)
    try:
        items = fetch_wire(c, opener)
    except Exception as ex:
        _log(f"offer_fresh fetch_wire failed: {type(ex).__name__} {ex}"[:200])
        return []
    cands = []
    for it in items:
        try:
            if int(it.get("r") or 0) < c["min_rank"]: continue
        except (TypeError, ValueError):
            continue
        cands.append(it)
    return offer_batch(cands, identified_at=identified_at, env=env, opener=opener, requests=requests)


# ------------------------------------------------------------------ t625u: the web hands x7 each rank 7+ story the moment the hub releases it
_FRESH_TR = {}            # story id -> web trace {accepted, released, item, page, listed}  (epoch seconds, web clock)
FRESH = {"since": 0.0, "n": 0, "last": None, "errors": 0}


def fetch_fresh(c, since, wait=15.0, caller=None):
    """POST /internal/x7/fresh (scanner-signed, uncached; long-polls up to `wait` s). Returns (items, trace-by-id). Raises on any web error."""
    d = (caller or node_call)(c, "/internal/x7/fresh", {"since": since, "wait": wait}, timeout=wait + 10)
    ents = [e for e in (d.get("items") or []) if isinstance(e, dict) and isinstance(e.get("item"), dict) and e["item"].get("id")]
    return [e["item"] for e in ents], {e["id"]: (e.get("tr") or {}) for e in ents}


def fresh_step(c=None, caller=None, offerer=None):
    """One long-poll round: any story the web released since the last round is offered at once through offer_batch (same gates as every other path).
    Returns the offer records. The poll loop and the scanner-cycle handoff stay as fallbacks; keys/_POLL_LK keep all three from posting a story twice."""
    c = c or cfg()
    items, trs = fetch_fresh(c, FRESH["since"], caller=caller)
    if not items: return []
    for sid, tr in trs.items():
        FRESH["since"] = max(FRESH["since"], float(tr.get("listed") or 0))
    co = float(os.environ.get("X7_FRESH_COALESCE_S", "0.5") or 0)
    if co > 0:                      # siblings of one burst (a tornado outbreak) are listed milliseconds apart: collect them so they build and post as ONE batch
        time.sleep(co)
        try:
            i2, t2 = fetch_fresh(c, FRESH["since"], wait=0.0, caller=caller)
            have = {it["id"] for it in items}
            items += [it for it in i2 if it["id"] not in have]; trs.update(t2)
            for tr in t2.values(): FRESH["since"] = max(FRESH["since"], float(tr.get("listed") or 0))
        except Exception:
            pass
    for sid, tr in trs.items():
        _FRESH_TR[sid] = tr
    if len(_FRESH_TR) > 200:
        for k in list(_FRESH_TR)[:100]: _FRESH_TR.pop(k, None)
    items = [it for it in items if int(it.get("r") or 0) >= c["min_rank"]]
    if not items: return []
    FRESH["n"] += len(items); FRESH["last"] = time.time()
    for it in items:
        tr = trs.get(it["id"]) or {}
        _log(f"fresh {it['id']} [{it.get('k')} r{it.get('r')}] from the web: hub accept->release {((tr.get('released') or 0) - (tr.get('accepted') or 0)):.1f}s, "
             f"release->listed {((tr.get('listed') or 0) - (tr.get('released') or 0)):.1f}s, page_ok={tr.get('page_ok')}")
    return (offerer or offer_batch)(items)


def fresh_loop():
    time.sleep(8)
    FRESH["since"] = time.time() - 300
    fail = 0
    while True:
        try:
            c = cfg()
            if not c["enabled"] or not x7_live() or not _truthy(os.environ.get("X7_FRESH", "1"), "1"):
                time.sleep(30); continue
            fresh_step(c); fail = 0
        except urllib.error.HTTPError as ex:
            fail += 1; FRESH["errors"] += 1
            _log_throttled("freshhttp", f"fresh feed HTTP {ex.code}; the 5 s poll covers until it is back", 300)
            time.sleep(30 if ex.code in (403, 404) else min(2 ** fail, 30))
        except Exception as ex:
            fail += 1; FRESH["errors"] += 1
            _log_throttled("freshfail", f"fresh feed failed ({type(ex).__name__} {str(ex)[:80]}); the 5 s poll covers until it is back", 120)
            time.sleep(min(2 ** fail, 30))


def loop():
    time.sleep(2)
    c = cfg()
    _log(f"init enabled={c['enabled']} dry_run={c['dry_run']} gate={c['gate']} min_rank={c['min_rank']} require_s4={c['require_s4']} "
         f"require_deeplink={c['require_deeplink']} vision={c['vision']} max_per_day={c['max_per_day']} live={x7_live()}")
    if not c["enabled"]: return
    def _watch():
        while True:
            time.sleep(60)
            t0 = STATUS.get("poll_started")
            if t0 and time.time() - t0 > 300:
                _log_throttled("stuck", f"poll running for {int((time.time() - t0) / 60)} min, stage: {STATUS.get('stage')}", 300)
    try: threading.Thread(target=_watch, name="x7-watch", daemon=True).start()
    except Exception: pass
    while True:
        try:
            STATUS["poll_started"] = time.time()
            poll_once(); STATUS["polls"] += 1; STATUS["last_poll_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        except Exception:
            traceback.print_exc()
        STATUS["poll_started"] = None
        time.sleep(cfg()["poll_s"])


def start():
    def _prewarm():
        try:
            import alert_card as AC  # fonts, palettes, imports
            getattr(AC, "W", None)
        except Exception:
            pass
    try: threading.Thread(target=_prewarm, name="x7-prewarm", daemon=True).start()
    except Exception:
        pass
    def _seed_ledger():
        try:
            c = cfg()
            if not (c["enabled"] and c.get("ledger")): return
            import eq_x_poster as X
            kind, cr = X.creds()
            if kind: ledger_seed_from_x(c, kind, cr)
        except Exception as ex:
            _log(f"ledger seed failed {type(ex).__name__} {str(ex)[:80]}")
    try: threading.Thread(target=_seed_ledger, name="x7-ledger-seed", daemon=True).start()
    except Exception: pass
    try: threading.Thread(target=loop, name="x7-poster", daemon=True).start()
    except Exception as ex: _log(f"could not start: {ex}")
    try: threading.Thread(target=fresh_loop, name="x7-fresh", daemon=True).start()
    except Exception as ex: _log(f"could not start fresh loop: {ex}")


def status():
    d = dict(STATUS); d["live"] = x7_live(); return d
