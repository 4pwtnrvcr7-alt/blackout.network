#!/usr/bin/env python3
"""BLACKOUT.NETWORK earthquake -> X auto-poster (Dec 2 2026, Matt t231u-t234u; multi-network fastest-first t282u-t285u).

Deterministic, $0 AI: every NEW M5.0+ earthquake reported by ANY of the fast public seismic networks that /wire reads becomes one
X post with Matt's approved Chladni sand plate card (eq_x_assets/earthquake-x-card.jpg.b64, bundled in the image, no external fetch).
Fastest source posts first, with no settle delay (EQ_X_MIN_AGE_MIN=0): the moment a network lists an M5.0+ quake it is posted.

Networks polled every EQ_X_POLL_S (30 s), in parallel, each isolated by its own try/except and timeout so one slow or dead network can
never block the others (all free public structured feeds, same ones /wire uses; conditional requests keep it polite):
  USGS (global GeoJSON), EMSC (SeismicPortal FDSN, global), GEOFON (GFZ RSS, global), INGV (FDSN, Europe/Med + large global),
  JMA (Japan bosai JSON), GeoNet (New Zealand), Geoscience Australia (Australia + region).

Rules this module enforces (tests/test_eq_x_poster.py):
  * Post text never contains a URL or a dotted domain (X bills a post with a URL at $0.200, plain text at $0.015) and ends with
    "Live updates at blackout.network". <= 280 characters. The sign-off is the only place a blackout.network URL may appear; the body still has no other URL or domain. Source label is plain text (USGS, EMSC...).
  * Every post carries 5 to 7 hashtags (Dec 2 2026, Matt pt311u "No tags"): location parsed from the place string (#Sumatra #Indonesia, or #Tonopah #Nevada #USA with abbreviations expanded), then
    #Earthquake (+ #Tsunami only when the network flags one) #Seismic #Quake #BreakingNews #EarthquakeAlert; all pass x_tag_guard. Never #Latest. text_ok refuses < 5 or > 7.
  * Times are America/New_York (EST/EDT, printed "ET"). Geoscience Australia stamps the epicentre's LOCAL clock with a "Z"; parse_ga removes
    that offset using the record's own hours_since_quake (fallback event_creation_time), so Sumatra 13:17 UTC reads 8:17 AM ET, never 3:17 PM.
    An event dated more than 10 min in the future is never posted.
  * One post per quake, ever: dedupe by exact (network, event id) (including magnitude revisions) AND by origin proximity.
    Same network: 90 s / 30 km (only catches split reports, so a genuine aftershock more than 90 s later still posts).
    Different networks: 120 s / 100 km of origin time and epicenter (offshore/deep quakes differ by tens of km and seconds between
    agencies), so EMSC posting first and USGS/GEOFON listing the same quake minutes later never double posts.
  * First boot (no state file) seeds every quake currently listed by every reachable network as already seen and posts nothing, so a
    deploy never back-floods @BlkoutNtw. A network that is unreachable at first boot, or newly added to an old state file, is seeded
    the first time it answers. State is a small JSON file; a restart can skip a quake but can never double post.
  * Cards: five square 1024x1024 cards (eq_x_assets/earthquake-x-card-1..5.jpg.b64, one shared overlay) rotate round-robin; the next-card
    index is persisted in the state file (card_idx) so a restart never resets to card 1. A failed post does not advance the rotation.
  * Fully isolated: runs in its own daemon thread, every call wrapped in try/except, nothing here touches the scanner, push or DBs.
  * Missing credentials -> clean dry run (logs the exact text that would be posted). Secrets are never logged.

Env: EQ_X_ENABLED (0 since Dec 4 2026: retired, x7_poster is the only X voice) | EQ_X_MIN_MAG (5.0) | EQ_X_DRY_RUN (0) | EQ_X_POLL_S (30) | EQ_X_MIN_AGE_MIN (0, post at once) |
EQ_X_MAX_AGE_MIN (120) | EQ_X_MAX_PER_POLL (5) | EQ_X_MAX_PER_DAY (60) | EQ_X_NETWORKS (all; comma list of USGS,EMSC,GEOFON,INGV,JMA,GEONET,GA) |
EQ_X_STATE (path) | EQ_X_CARD_PATH or EQ_X_IMAGE (path: use this ONE image for every post, no rotation)
Credentials (Render env): OAuth 1.0a X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET  -or-  OAuth 2.0 user token
X_USER_ACCESS_TOKEN (scopes tweet.write, media.write)."""
import base64, hashlib, hmac, html, json, math, os, re, threading, time, traceback, unicodedata, urllib.parse, uuid
from concurrent.futures import ThreadPoolExecutor, wait as _fwait
from datetime import datetime, timedelta, timezone

import x_attrib as AT

HERE = os.path.dirname(os.path.abspath(__file__))
USGS_FEEDS = {("4.5", "day"): "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson",
              ("4.5", "hour"): "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_hour.geojson",
              ("2.5", "day"): "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson",
              ("2.5", "hour"): "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_hour.geojson",
              ("all", "day"): "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson",
              ("all", "hour"): "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_hour.geojson"}
API = "https://api.x.com"
UA = "blackout-scanner-worker/1.0 (eq-x-poster)"
SIGNOFF = AT.SIGNOFF
LIMIT = 280
DEDUPE_SEC, DEDUPE_KM = 90, 30.0              # same network: tight, so genuine aftershocks still post
XDEDUPE_SEC, XDEDUPE_KM = 120, 100.0          # different networks: the same quake as seen by another agency
HTTP_TIMEOUT, FETCH_BUDGET_S = 12, 20
DEEP_AFTER_S = 600                            # a network silent for 10 min re-reads its long window on return
KEEP_S = 3 * 86400
FUTURE_SLACK_MIN = 10                         # event times further ahead than this are mis-parsed, never posted

STATUS = {"enabled": None, "mode": None, "min_mag": None, "networks": {}, "seeded": None, "polls": 0, "posted": 0, "dry_run_logged": 0, "errors": 0,
          "last_poll_utc": None, "last_error": None, "creds": None}


def _log(msg):
    print("eq_x: " + msg, flush=True)


# ------------------------------------------------------------------ config
def cfg(env=None):
    e = os.environ if env is None else env
    def f(k, d):
        try: return float(e.get(k, d) or d)
        except ValueError: return float(d)
    return {"enabled": str(e.get("EQ_X_ENABLED", "0")).strip() not in ("0", "false", "no", "off", ""),
            "dry_run": str(e.get("EQ_X_DRY_RUN", "0")).strip() in ("1", "true", "yes", "on"),
            "min_mag": f("EQ_X_MIN_MAG", "5.0"), "poll_s": max(15, int(f("EQ_X_POLL_S", "30"))),
            "min_age_min": max(0.0, f("EQ_X_MIN_AGE_MIN", "0")), "max_age_min": f("EQ_X_MAX_AGE_MIN", "120"),
            "max_per_poll": int(f("EQ_X_MAX_PER_POLL", "5")), "max_per_day": int(f("EQ_X_MAX_PER_DAY", "60")),
            "nets": [x.strip().upper() for x in str(e.get("EQ_X_NETWORKS") or "").split(",") if x.strip()],
            "state": e.get("EQ_X_STATE") or os.path.join(HERE, "eq_x_state.json"),
            "image": e.get("EQ_X_IMAGE") or os.path.join(HERE, "eq_x_assets", "earthquake-x-card.jpg"),
            "custom_image": e.get("EQ_X_CARD_PATH") or e.get("EQ_X_IMAGE") or None}      # explicit path = backwards compatible single card


def creds(env=None):
    """('oauth1'|'oauth2'|None, dict). Values are never logged."""
    e = os.environ if env is None else env
    k1 = {k: (e.get(k) or "").strip() for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")}
    if all(k1.values()): return "oauth1", k1
    t2 = (e.get("X_USER_ACCESS_TOKEN") or "").strip()
    if t2: return "oauth2", {"X_USER_ACCESS_TOKEN": t2}
    return None, {}


# ------------------------------------------------------------------ time / text
def _nth_sunday(y, m, n):
    d = datetime(y, m, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(days=7 * (n - 1))


def to_et(dt_utc):
    """UTC-aware datetime -> naive-looking ET wall clock (zoneinfo; US DST rule fallback if tzdata is missing)."""
    try:
        from zoneinfo import ZoneInfo
        return dt_utc.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        y = dt_utc.year
        s = _nth_sunday(y, 3, 2).replace(hour=7, tzinfo=timezone.utc)    # 2:00 EST = 07:00 UTC
        e = _nth_sunday(y, 11, 1).replace(hour=6, tzinfo=timezone.utc)   # 2:00 EDT = 06:00 UTC
        return dt_utc.astimezone(timezone(timedelta(hours=-4 if s <= dt_utc < e else -5)))


def fmt_when(ms):
    t = to_et(datetime.fromtimestamp(ms / 1000.0, timezone.utc))
    h = t.hour % 12 or 12
    return f"{t.strftime('%b')} {t.day} at {h}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'} ET"


def _hemi(v, pos, neg):
    return f"{abs(v):.2f}\u00b0{pos if v >= 0 else neg}"


MMI_LABEL = {1: "minimal", 2: "weak", 3: "weak", 4: "light", 5: "moderate", 6: "strong", 7: "very strong", 8: "severe", 9: "violent",
             10: "extreme", 11: "extreme", 12: "extreme"}
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X", 11: "XI", 12: "XII"}


def mmi_text(v):
    n = max(1, min(12, int(round(float(v)))))
    return MMI_LABEL[n], ROMAN[n]


def source_label(net):
    """Plain-text source name, never a domain: letters, digits and spaces only."""
    n = re.sub(r"[^A-Za-z0-9 ]", "", str(net or "USGS")).strip()
    return n or "USGS"


def clean_place(s):
    """No URL-shaped text can survive: 'St.Helena' -> 'St. Helena', any scheme/www dropped."""
    s = re.sub(r"https?://\S+|www\.\S+", "", str(s or "")).strip()
    s = re.sub(r"(?<=[A-Za-z])\.(?=[A-Za-z])", ". ", s)
    return re.sub(r"\s+", " ", s)


def event_from_feature(ft):
    """USGS GeoJSON feature -> flat dict (None when unusable)."""
    try:
        p, g = ft.get("properties") or {}, (ft.get("geometry") or {}).get("coordinates") or []
        if p.get("type", "earthquake") != "earthquake" or p.get("mag") is None or p.get("time") is None or len(g) < 2: return None
        return {"net": "USGS", "id": str(ft.get("id")), "mag": float(p["mag"]), "place": p.get("place") or "", "time": int(p["time"]),
                "lon": float(g[0]), "lat": float(g[1]), "depth_km": (float(g[2]) if len(g) > 2 and g[2] is not None else None),
                "felt": p.get("felt"), "cdi": p.get("cdi"), "mmi": p.get("mmi"), "tsunami": int(p.get("tsunami") or 0),
                "alert": p.get("alert"), "status": p.get("status")}
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ hashtags (5 to 7 on every post: location + subject + viral SEO)
try:
    import x_tag_guard as _XG            # Matt's hard hashtag guard (t119u-t121u): single words / allowlisted compounds, <= 18 chars
except Exception:                          # never let a missing helper silence the tags
    _XG = None

_COUNTRY_TAG = {"united states of america": "USA", "united states": "USA", "usa": "USA", "u s a": "USA", "us": "USA",
                "united kingdom": "UK", "uk": "UK", "united arab emirates": "UAE", "russian federation": "Russia",
                "czech republic": "Czechia", "new zealand": "NewZealand", "south korea": "SouthKorea", "north korea": "NorthKorea",
                "papua new guinea": "PapuaNewGuinea", "democratic republic of the congo": "DRC", "taiwan region": "Taiwan",
                "japan region": "Japan"}
_GENERIC = {"sea", "seas", "islands", "island", "isles", "isle", "ridge", "rise", "region", "regions", "coast", "coastal", "north", "south", "east",
            "west", "northern", "southern", "eastern", "western", "central", "mid", "off", "offshore", "near", "of", "the", "and", "area", "zone",
            "trench", "basin", "fracture", "plateau", "prefecture", "province", "state", "county", "bay", "gulf", "strait", "channel", "peninsula",
            "mountains", "mountain", "range", "part", "pacific", "ocean", "side", "border", "off the", "new"}
_STATE_USA = {"alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida", "georgia", "hawaii",
              "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan",
              "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada", "newhampshire", "newjersey", "newmexico", "newyork",
              "northcarolina", "northdakota", "ohio", "oklahoma", "oregon", "pennsylvania", "rhodeisland", "southcarolina", "southdakota",
              "tennessee", "texas", "utah", "vermont", "virginia", "washington", "westvirginia", "wisconsin", "wyoming", "dc"}


def _ok_tag(s):
    if _XG is not None:
        try: return bool(_XG.ok_tag(s))
        except Exception: pass
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9]{1,17}", s or ""))


def _ascii(s):
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()


def _place_tag(name):
    """One clean legal hashtag (no #) from a place fragment, or None. Never a 3+ word join or an unlisted two-word mashup."""
    low = re.sub(r"[^a-z ]", " ", _ascii(name).lower()); low = re.sub(r"\s+", " ", low).strip()
    if not low: return None
    if low in _COUNTRY_TAG: c = _COUNTRY_TAG[low]; return c if _ok_tag(c) else None
    words = [w for w in re.findall(r"[A-Za-z0-9]+", _ascii(name))]
    whole = "".join(w[:1].upper() + w[1:] for w in words)
    if len(words) == 1 and _ok_tag(whole): return whole
    if len(words) >= 2 and _ok_tag(whole) and _XG is not None and _XG.allowed_compound(whole): return _XG.COMPOUND_ALLOW_L.get(whole.lower(), whole)
    best = None
    for w in words:                                       # most specific single word: longest non-generic, 4+ letters
        if w.lower() in _GENERIC or len(w) < 4 or w.isdigit(): continue
        cand = w[:1].upper() + w[1:]
        if _ok_tag(cand) and (best is None or len(cand) > len(best)): best = cand
    return best


def place_hashtags(place, limit=3):
    """'Off West Coast of Sumatra, Indonesia' -> ['Sumatra', 'Indonesia'];  '21 km W of Pariaman, Indonesia' -> ['Pariaman', 'Indonesia'].
    '22 km SE of Tonopah, NV' / 'Tonopah, Nevada' -> ['Tonopah', 'Nevada', 'USA']. Distance prefixes, 'Off/Offshore/Near'
    and 'Coast of' are parsed away; 2-letter state abbreviations expand to the full name; at most `limit` tags, no duplicates."""
    s = clean_place(place)
    if not s or s.lower() == "unknown location": return []
    try:
        import location_tags as LT
        tags = [t for t in LT.extract(s, "", "") if t and (_ok_tag(t) or LT._legal(t))]
        if tags:
            # Prefer extract() (expands CO/AK, adds implied #USA) but fill any gap with the legacy parser.
            seen = {t.lower() for t in tags}
            # keep going if extract only found a country and the legacy parser can add a city
    except Exception:
        tags = []
    out, seen = list(tags), {t.lower() for t in tags}
    def add(tag):
        if tag and tag.lower() not in seen: seen.add(tag.lower()); out.append(tag)
    # If extract already found a real place + maybe a country, don't let the legacy parser prepend generic leftovers ("North").
    has_place = any(t.upper() not in {"USA", "UK", "US", "UAE", "DRC", "EU"} for t in out)
    if not out or not has_place:
        for part in [x.strip() for x in s.split(",") if x.strip()]:
            n = re.sub(r"^\d+(?:\.\d+)?\s*(?:km|mi)\s+[NSEW]{1,3}\s+of\s+", "", part, flags=re.I)
            n = re.sub(r"^(?:off|offshore|near|coastal)\s+(?:the\s+)?", "", n, flags=re.I)
            n = re.sub(r"^(?:coastal\s+)", "", n, flags=re.I)
            if n.lower() not in _COUNTRY_TAG:
                m = re.search(r"\bof\s+(.+)$", n, re.I)
                if m: n = m.group(1)
            n = re.sub(r"\s+(?:region|area)$", "", n, flags=re.I)
            add(_place_tag(n))
        if any(x.lower() in _STATE_USA for x in out) and "usa" not in seen:
            add("USA")
    return out[:limit]


def quake_hashtags(ev):
    """5 to 7 tags, always: location tags first, then #Earthquake #Seismic (+ #Tsunami only when the network flags one), then viral SEO."""
    loc = place_hashtags(ev.get("place"), 3)
    subject = ["Earthquake"] + (["Tsunami"] if ev.get("tsunami") == 1 else []) + ["Seismic"]
    out, seen = [], set()
    for t in loc + subject + ["Quake", "BreakingNews", "EarthquakeAlert"]:
        if t.lower() not in seen and _ok_tag(t) and len(out) < 7: seen.add(t.lower()); out.append(t)
    return ["#" + t for t in out]


def build_text(ev):
    """The approved post + 5-7 hashtags. Optional sentences and extra hashtags (never below 5) are dropped until it fits in 280 characters."""
    place = clean_place(ev.get("place")) or "Unknown location"
    head = f"M{float(ev['mag']):.1f} Earthquake \u2014 {place}"
    occ = f"Occurred {fmt_when(ev['time'])}"
    d = ev.get("depth_km")
    if d is not None and d >= 0:
        occ += f" at a depth of {d:.1f} km ({int(round(d * 0.621371))} mi)"
    occ += f" ({_hemi(ev['lat'], 'N', 'S')}, {_hemi(ev['lon'], 'E', 'W')})."
    felt = ev.get("felt")
    felt_s = felt_short = None
    if felt and int(felt) > 0:
        n = int(felt)
        rep = f"{n:,} felt report{'s' if n != 1 else ''}"
        felt_s = rep + " logged"
        lvl = ev.get("cdi") if ev.get("cdi") is not None else ev.get("mmi")
        felt_short = rep + "."
        if lvl is not None:
            lab, rom = mmi_text(lvl); felt_s += f" with {lab} shaking (MMI {rom})"; felt_short = f"{rep} (MMI {rom})."
        felt_s += "."
    elif ev.get("mmi") is not None:
        lab, rom = mmi_text(ev["mmi"]); felt_s = f"Instrumental shaking: {lab} (MMI {rom})."; felt_short = f"Shaking: MMI {rom}."
    tsu = "Tsunami: monitor official bulletins." if ev.get("tsunami") == 1 else None
    pager = f"PAGER alert: {str(ev['alert']).lower()}." if ev.get("alert") else None
    tags = quake_hashtags(ev)
    def assemble(opt, n=None, plc=None):
        body = " ".join([occ] + [x for x in opt if x])   # no "Source: USGS" line: we are the source (Matt t384u)
        h = head if plc is None else head.replace(place, plc, 1)
        return f"{h}\n\n{body}\n\n{' '.join(tags[:n] if n else tags)}\n\n{SIGNOFF}"
    for opt in ([felt_s, pager, tsu], [felt_short, pager, tsu], [felt_short, tsu], [tsu], []):
        for n in range(len(tags), 4, -1):                      # shed the extra hashtags first, but never go below 5
            t = assemble(opt, n)
            if len(t) <= LIMIT: return t
    n = min(5, len(tags)) if len(tags) >= 5 else len(tags)
    over = len(assemble([], n)) - LIMIT
    short = place[:max(8, len(place) - over - 1)].rstrip(" ,") + "\u2026"
    return assemble([], n, short)


# no URL, no www, no bare domain of any shape (the same rule wire_x_poster enforces): X bills $0.015 plain, $0.20 with a link
_URLISH = re.compile(r"https?://|www\.|[A-Za-z0-9-]\.(?:com|net|org|io|co|gov|edu|info|me|us|app|ly|news|xyz)\b", re.I)
_DOMAINISH = re.compile(r"(?<![\w@#])(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})\.)+[A-Za-z][A-Za-z0-9-]{1,62}\b(?:/[^\s]*)?")


def has_link(t):
    t = AT.without_signoff(t)
    return bool(_URLISH.search(t) or _DOMAINISH.search(t) or "blackout.network" in t.lower())


def hashtag_count(t):
    return len(re.findall(r"(?<!\w)#[A-Za-z][A-Za-z0-9]*", str(t or "")))


def text_ok(t):
    return (len(t) <= LIMIT and not has_link(t) and t.rstrip().endswith(SIGNOFF)
            and 5 <= hashtag_count(t) <= 7 and not re.search(r"(?<!\w)#[Ll]atest\b", t or ""))


# ------------------------------------------------------------------ dedupe + state
def km_between(a_lat, a_lon, b_lat, b_lon):
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2
    return 12742.0 * math.asin(math.sqrt(h))


def _net(r):
    return r.get("net") or "USGS"          # records written before multi-network support were all USGS


def is_duplicate(ev, records):
    """True when ev is the same quake as any record.

    Blocked: exact (network, event id) (including magnitude revisions); the same network within DEDUPE_SEC / DEDUPE_KM
    (split reports); and ANOTHER network within XDEDUPE_SEC / XDEDUPE_KM of origin time and epicenter (the same quake as
    seen by a different agency, which differs by seconds and tens of km). A same-network aftershock more than 90 seconds later
    is not a duplicate and posts.
    """
    net = _net(ev)
    for r in records:
        same = _net(r) == net
        if same and r.get("id") == ev["id"]: return True
        sec, km = (DEDUPE_SEC, DEDUPE_KM) if same else (XDEDUPE_SEC, XDEDUPE_KM)
        if abs(r["time"] - ev["time"]) <= sec * 1000 and km_between(ev["lat"], ev["lon"], r["lat"], r["lon"]) <= km:
            return True
    return False


N_CARDS = 5


def card_default_path(i):
    return os.path.join(HERE, "eq_x_assets", f"earthquake-x-card-{i + 1}.jpg")


def _materialise(path, src, default_path):
    raw = None
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        if os.path.abspath(path) != default_path: return path      # a custom path from the environment
        with open(src) as f: raw = base64.b64decode(f.read())
        with open(path, "rb") as f: same = f.read() == raw
        if same: return path             # the bundled card on disk is current; a stale older card is rewritten below
    if raw is None:
        with open(src) as f: raw = base64.b64decode(f.read())
    for p in (path, os.path.join(__import__("tempfile").gettempdir(), os.path.basename(default_path))):
        try:
            with open(p, "wb") as f: f.write(raw)
            return p
        except OSError:
            continue
    raise OSError("cannot materialise the card image")


def ensure_image(path):
    """Legacy single card (earthquake-x-card.jpg.b64): decode to disk once. Returns the path to a real JPEG on local disk."""
    return _materialise(path, os.path.join(HERE, "eq_x_assets", "earthquake-x-card.jpg.b64"), os.path.join(HERE, "eq_x_assets", "earthquake-x-card.jpg"))


def ensure_card(i):
    """Rotation card i (0-based): earthquake-x-card-{i+1}.jpg.b64 decoded to local disk (zero external fetch)."""
    i %= N_CARDS
    return _materialise(card_default_path(i), os.path.join(HERE, "eq_x_assets", f"earthquake-x-card-{i + 1}.jpg.b64"), card_default_path(i))


def pick_card(c, st):
    """(index, path) of the card for the next post: the persisted round-robin index, or the one explicit EQ_X_CARD_PATH / EQ_X_IMAGE (index -1)."""
    try:
        if c.get("custom_image"): return -1, ensure_image(c["custom_image"])
        i = int(st.get("card_idx") or 0) % N_CARDS
        return i, ensure_card(i)
    except (OSError, ValueError) as ex:
        raise Failed(f"card image: {ex}")


def load_state(path):
    try:
        with open(path) as f: s = json.load(f)
        if isinstance(s, dict) and isinstance(s.get("events"), list): return s
    except (OSError, ValueError):
        pass
    return None


def save_state(path, s):
    tmp = path + ".tmp"
    with open(tmp, "w") as f: json.dump(s, f)
    os.replace(tmp, path)


def _rec(ev, status):
    return {"net": _net(ev), "id": ev["id"], "time": ev["time"], "lat": ev["lat"], "lon": ev["lon"], "mag": ev["mag"], "status": status,
            "tries": 0, "ts": int(time.time())}


def prune(s, now=None):
    cut = int(((now or time.time()) - KEEP_S) * 1000)
    s["events"] = [r for r in s["events"] if r["time"] >= cut]


# ------------------------------------------------------------------ X API
def q(v): return urllib.parse.quote(str(v), safe="~")


def oauth1_header(method, url, c, params=None):
    o = {"oauth_consumer_key": c["X_API_KEY"], "oauth_nonce": uuid.uuid4().hex, "oauth_signature_method": "HMAC-SHA1",
         "oauth_timestamp": str(int(time.time())), "oauth_token": c["X_ACCESS_TOKEN"], "oauth_version": "1.0"}
    allp = {**(params or {}), **o}
    base = "&".join([method.upper(), q(url), q("&".join(f"{q(k)}={q(v)}" for k, v in sorted(allp.items())))])
    key = f"{q(c['X_API_SECRET'])}&{q(c['X_ACCESS_TOKEN_SECRET'])}"
    o["oauth_signature"] = base64.b64encode(hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()
    return "OAuth " + ", ".join(f'{q(a)}="{q(b)}"' for a, b in sorted(o.items()))


def auth_header(kind, c, method, url):
    return {"Authorization": "Bearer " + c["X_USER_ACCESS_TOKEN"]} if kind == "oauth2" else {"Authorization": oauth1_header(method, url, c)}


class Ambiguous(Exception):
    """The create-post call may or may not have gone through (timeout/5xx): never retried, so it can never double post."""


class Failed(Exception):
    """Definite failure before a post existed (media upload or a 4xx create): safe to retry a couple of times."""


def upload_image(requests, kind, c, path):
    url = API + "/2/media/upload"
    with open(path, "rb") as f: data = f.read()
    try:
        r = requests.post(url, headers={**auth_header(kind, c, "POST", url), "User-Agent": UA},
                          files={"media": (os.path.basename(path), data, "image/jpeg")},
                          data={"media_category": "tweet_image", "media_type": "image/jpeg"}, timeout=90)
    except Exception as ex:
        raise Failed(f"media upload {type(ex).__name__}")
    if r.status_code not in (200, 201): raise Failed(f"media upload HTTP {r.status_code} {r.text[:200]}")
    try:
        d = r.json(); mid = str((d.get("data") or d).get("id") or (d.get("data") or d).get("media_id_string") or "")
    except ValueError:
        mid = ""
    if not mid: raise Failed("media upload returned no id")
    return mid


def create_post(requests, kind, c, text, media_id):
    # Matt t417u: "No sources ever here. No credit here. Ever." Every X poster (eq, wire, ufo) publishes through this function, so this is the last gate.
    import x_attrib as _AT
    text = _AT.gate(text)
    if _AT.leaks(text): raise Failed("source attribution still present after the gate; refusing to publish")
    url = API + "/2/tweets"
    try:
        r = requests.post(url, headers={**auth_header(kind, c, "POST", url), "User-Agent": UA}, json=({"text": text, "media": {"media_ids": [media_id]}} if media_id else {"text": text}), timeout=60)
    except Exception as ex:
        raise Ambiguous(type(ex).__name__)
    if r.status_code in (200, 201):
        try: return str((r.json().get("data") or {}).get("id") or "")
        except ValueError: return ""
    if r.status_code >= 500 or r.status_code == 429: raise Ambiguous(f"HTTP {r.status_code}")
    raise Failed(f"create HTTP {r.status_code} {r.text[:200]}")


# ------------------------------------------------------------------ networks (pure parsers + fetchers)
_ISO = re.compile(r"(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:\.(\d+))?\s*(Z|[+-]\d\d:?\d\d)?$")


def parse_iso_ms(v, assume_utc=True):
    """ISO-ish timestamp -> epoch milliseconds (None when unparseable). Accepts 1-6 digit fractions, Z or +hh:mm, and bare UTC."""
    m = _ISO.match(str(v or "").strip())
    if not m: return None
    y, mo, d, h, mi, sec, frac, tz = m.groups()
    try: dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(sec), tzinfo=timezone.utc)
    except ValueError: return None
    ms = int(dt.timestamp() * 1000) + (int((frac + "000")[:3]) if frac else 0)
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1; t = tz[1:].replace(":", "")
        ms -= sign * (int(t[:2]) * 60 + int(t[2:])) * 60000
    return ms


def _ev(net, id_, mag, place, t, lat, lon, depth=None, **kw):
    try:
        e = {"net": net, "id": str(id_), "mag": float(mag), "place": place or "", "time": int(t), "lat": float(lat), "lon": float(lon),
             "depth_km": (abs(float(depth)) if depth is not None else None), "felt": None, "cdi": None, "mmi": None, "tsunami": 0,
             "alert": None, "status": None}
        e.update(kw); return e
    except (TypeError, ValueError):
        return None


def parse_usgs(js):
    return [e for e in (event_from_feature(f) for f in (js or {}).get("features", [])) if e]


def parse_emsc(js):
    out = []
    for f in (js or {}).get("features", []):
        try:
            p, g = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates") or []
            if p.get("evtype") not in (None, "ke") or p.get("mag") is None: continue
            t = parse_iso_ms(p.get("time"))
            lat, lon = p.get("lat", g[1] if len(g) > 1 else None), p.get("lon", g[0] if g else None)
            depth = p.get("depth", g[2] if len(g) > 2 else None)
            if t is None or lat is None or lon is None: continue
            e = _ev("EMSC", p.get("unid") or f.get("id"), p["mag"], (p.get("flynn_region") or "").title(), t, lat, lon, depth)
            if e: out.append(e)
        except (TypeError, ValueError, IndexError, AttributeError):
            continue
    return out


def parse_geofon(txt):
    out = []
    for it in re.findall(r"<item>(.*?)</item>", txt or "", re.S):
        tm = re.search(r"<title>M ([\d.]+), (.*?)</title>", it, re.S)
        dm = re.search(r"<description>\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(\d+) km", it)
        gid = re.search(r"<guid[^>]*>(.*?)</guid>", it)
        if not (tm and dm and gid): continue
        t = parse_iso_ms(dm.group(1))
        e = _ev("GEOFON", gid.group(1).strip(), tm.group(1), html.unescape(tm.group(2).strip()), t, dm.group(2), dm.group(3), dm.group(4)) if t else None
        if e: out.append(e)
    return out


def parse_ingv(txt):
    out = []
    for ln in (txt or "").splitlines():
        if not ln or ln.startswith("#"): continue
        c = ln.split("|")
        if len(c) < 13 or (len(c) > 13 and c[13].strip() not in ("", "earthquake")): continue
        t = parse_iso_ms(c[1])
        e = _ev("INGV", c[0].strip(), c[10], c[12].strip(), t, c[2], c[3], c[4]) if t else None
        if e: out.append(e)
    return out


def parse_jma(js):
    """JMA bosai list: many bulletins per event; the intensity-only flash has no magnitude/epicenter and is skipped."""
    out, seen = [], set()
    for x in js if isinstance(js, list) else []:
        try:
            eid = x.get("eid")
            if not eid or eid in seen or not x.get("mag") or not x.get("cod"): continue
            m = re.match(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)?", x["cod"])
            t = parse_iso_ms(x.get("at") or x.get("rdt"))
            if not m or t is None: continue
            depth = abs(float(m.group(3))) / 1000.0 if m.group(3) else None
            place = (x.get("en_anm") or x.get("anm") or "Japan").strip()
            e = _ev("JMA", eid, x["mag"], place + ", Japan" if "Japan" not in place else place, t, m.group(1), m.group(2), depth)
            if e: seen.add(eid); out.append(e)
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def parse_geonet(js):
    out = []
    for f in (js or {}).get("features", []):
        try:
            p, g = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates") or []
            if p.get("magnitude") is None or len(g) < 2 or p.get("quality") == "deleted": continue
            t = parse_iso_ms(p.get("time"))
            e = _ev("GeoNet", p.get("publicID"), p["magnitude"], (p.get("locality") or "") + ", New Zealand", t, g[1], g[0], p.get("depth")) if t else None
            if e: out.append(e)
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def ga_origin_ms(p, now=None):
    """Geoscience Australia's `epicentral_time` carries a 'Z' but is NOT UTC: it is the wall clock of the epicentre's own time zone with the
    Z label stuck on (a Sumatra quake at 13:17 UTC is listed as 20:17Z, +7 h; Vanuatu +11, Aleutians -10, NZ +12; verified Dec 2 2026 against
    USGS, EMSC and GEOFON). Posting that as UTC put a 8:17 AM ET quake at '3:17 PM ET'. The same record's `hours_since_quake` is computed by the
    server from the true UTC origin, so the whole-hour shift is recovered from it and removed (milliseconds of the stamp are kept).
    Fallback when it is missing: `event_creation_time` (true UTC, minutes after the origin). Neither present -> None (never guess a time)."""
    raw = parse_iso_ms(p.get("epicentral_time"))
    if raw is None: return None
    now = time.time() if now is None else now
    def snap(true_s, tol_s):
        shift = round((raw / 1000.0 - true_s) / 3600.0)
        if abs(raw / 1000.0 - shift * 3600 - true_s) <= tol_s: return raw - shift * 3600000
        return None
    try:
        hs = p.get("hours_since_quake")
        if hs is not None:
            r = snap(now - float(hs) * 3600.0, 20 * 60)
            if r is not None: return r
    except (TypeError, ValueError):
        pass
    cre = parse_iso_ms(p.get("event_creation_time"))
    if cre is not None:
        shift = round((raw - cre) / 3600000.0)
        r = raw - shift * 3600000
        if -5 * 60000 <= cre - r <= 12 * 3600000: return r      # created at or shortly after the origin (reviewed events: up to hours)
    return None


def parse_ga(js, now=None):
    out = []
    for f in (js or {}).get("features", []):
        try:
            p = f.get("properties") or {}
            if p.get("display_flag") not in (None, "Y") or not p.get("preferred_magnitude"): continue
            t = ga_origin_ms(p, now)
            e = _ev("Geoscience Australia", p.get("event_id"), p["preferred_magnitude"], p.get("description"), t, p["latitude"], p["longitude"], p.get("depth")) if t else None
            if e: out.append(e)
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return out


def _iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts))


def _urls(c, now, deep):
    """(url, parser, response kind) per network. Windows are rounded so the URL (and so ETag) is stable between polls."""
    ms = c["min_mag"]; hrs = 24 if deep else 3
    start = _iso(int(now // 600) * 600 - hrs * 3600)
    mm = f"{ms:g}"
    usgs_set = "4.5" if ms >= 4.5 else "2.5" if ms >= 2.5 else "all"
    ga = ("https://earthquakes.ga.gov.au/geoserver/earthquakes/wms?service=WFS&version=1.0.0&request=GetFeature&typeName=earthquakes:earthquakes_seven_days"
          f"&outputFormat=application/json&cql_filter=" + urllib.parse.quote(f"display_flag='Y' AND preferred_magnitude>={mm} AND hours_since_quake<{hrs}"))
    return {
        "USGS": (USGS_FEEDS[(usgs_set, "day" if deep else "hour")], parse_usgs, "json", {}),
        "EMSC": (f"https://www.seismicportal.eu/fdsnws/event/1/query?format=json&minmag={mm}&start={start}&limit=300&orderby=time", parse_emsc, "json", {}),
        "GEOFON": ("https://geofon.gfz.de/eqinfo/list.php?fmt=rss", parse_geofon, "text", {}),
        "INGV": (f"https://webservices.ingv.it/fdsnws/event/1/query?format=text&minmag={mm}&starttime={start}&orderby=time&limit=300", parse_ingv, "text", {}),
        "JMA": ("https://www.jma.go.jp/bosai/quake/data/list.json", parse_jma, "json", {}),
        "GEONET": ("https://api.geonet.org.nz/quake?MMI=-1", parse_geonet, "json", {"Accept": "application/vnd.geo+json;version=2"}),
        "GA": (ga, parse_ga, "json", {}),
    }


NET_ORDER = ["USGS", "EMSC", "GEOFON", "INGV", "JMA", "GEONET", "GA"]      # also the tie-break when two networks list a quake in one poll
NET_LABEL = {"USGS": "USGS", "EMSC": "EMSC", "GEOFON": "GEOFON", "INGV": "INGV", "JMA": "JMA", "GEONET": "GeoNet", "GA": "Geoscience Australia"}
LABEL_KEY = {v: k for k, v in NET_LABEL.items()}
_COND = {}          # url -> (etag, last_modified, parsed events): conditional requests, a 304 reuses the parsed events
_LAST_OK = {}       # network label -> epoch seconds of the last good fetch


def fetch_network(requests, key, url, parser, kind, extra_headers):
    h = {"User-Agent": UA, **extra_headers}
    prev = _COND.get(url)
    if prev:
        if prev[0]: h["If-None-Match"] = prev[0]
        if prev[1]: h["If-Modified-Since"] = prev[1]
    r = requests.get(url, headers=h, timeout=HTTP_TIMEOUT)
    if getattr(r, "status_code", 200) == 304 and prev: return prev[2]
    r.raise_for_status()
    evs = parser(r.json() if kind == "json" else r.text)
    hd = getattr(r, "headers", None) or {}
    if len(_COND) > 40: _COND.clear()
    _COND[url] = (hd.get("ETag"), hd.get("Last-Modified"), evs)
    return evs


def fetch_all(requests, c, now, deep_labels=()):
    """{label: [events] | 'error text'} for every enabled network, fetched in parallel; a slow or failing network only affects itself."""
    keys = [k for k in NET_ORDER if not c["nets"] or k in c["nets"] or NET_LABEL[k].upper() in c["nets"]]
    res = {}
    def one(k):
        label = NET_LABEL[k]
        deep = label in deep_labels or (now - _LAST_OK.get(label, 0)) > DEEP_AFTER_S
        url, parser, kind, hdr = _urls(c, now, deep)[k]
        return fetch_network(requests, k, url, parser, kind, hdr)
    ex = ThreadPoolExecutor(max_workers=len(keys) or 1, thread_name_prefix="eq-x-net")
    try:
        futs = {ex.submit(one, k): k for k in keys}
        done, _ = _fwait(list(futs), timeout=FETCH_BUDGET_S)
        for f, k in futs.items():
            label = NET_LABEL[k]
            try:
                if f not in done: res[label] = "timeout"; continue
                res[label] = f.result(); _LAST_OK[label] = time.time()
            except Exception as exn:
                res[label] = f"{type(exn).__name__}: {str(exn)[:120]}"
    finally:
        ex.shutdown(wait=False)
    return res


def _net_status(res, now):
    """Per-network health in STATUS, logging only transitions so a dead network cannot spam the logs."""
    for label, v in res.items():
        ok = isinstance(v, list); old = STATUS["networks"].get(label)
        STATUS["networks"][label] = {"ok": ok, "events": len(v) if ok else None, "error": None if ok else v,
                                     "last_ok_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)) if ok else (old or {}).get("last_ok_utc")}
        if old is None and not ok or old is not None and old["ok"] != ok:
            _log(f"network {label} {'recovered' if ok else 'failing: ' + str(v)[:120]}")


# ------------------------------------------------------------------ poll
def _norm_events(events):
    """Test/legacy shapes: a plain list is USGS; a dict is {label: list | error}."""
    if isinstance(events, dict): return events
    return {"USGS": list(events)}


def poll_once(requests=None, env=None, now=None, events=None):
    """One poll across every network. Returns a dict of what happened. Never raises."""
    out = {"seeded": 0, "posted": [], "dry": [], "skipped": 0, "failed": [], "error": None, "networks": {}}
    try:
        c = cfg(env); now = time.time() if now is None else now
        if not c["enabled"]: out["error"] = "disabled"; return out
        if requests is None:
            import requests as _rq; requests = _rq
        st = load_state(c["state"])
        first = st is None
        deep = [lab for lab, n in ((st or {}).get("nets") or {}).items() if not n.get("seeded")]
        res = _norm_events(events) if events is not None else fetch_all(requests, c, now, deep)
        _net_status(res, now)
        out["networks"] = {k: (len(v) if isinstance(v, list) else "error") for k, v in res.items()}
        if not any(isinstance(v, list) for v in res.values()):
            out["error"] = "no seismic network reachable: " + "; ".join(f"{k}: {v}" for k, v in list(res.items())[:3]); STATUS["errors"] += 1
            STATUS["last_error"] = out["error"][:200]; return out
        evs_by = {k: [e for e in v if e["mag"] >= c["min_mag"]] for k, v in res.items() if isinstance(v, list)}
        if first: st = {"v": 2, "created": int(now), "events": [], "nets": {}}
        elif not isinstance(st.get("nets"), dict): st["nets"] = {"USGS": {"seeded": True}}; st["v"] = 2      # pre multi-network state
        for label in res:
            st["nets"].setdefault(label, {"seeded": False, "cutoff": int(now * 1000)})
        # seed: first boot = everything listed; a network added later / down at boot = what it lists from before it first answered
        seeded_now = {}
        for label, lst in evs_by.items():
            n = st["nets"][label]
            if n.get("seeded"): continue
            cut = float("inf") if first else n.get("cutoff", int(now * 1000))
            keep = []
            for e in lst:
                if e["time"] <= cut: st["events"].append(_rec(e, "seeded")); seeded_now[label] = seeded_now.get(label, 0) + 1
                else: keep.append(e)
            evs_by[label] = keep; n["seeded"] = True
        if seeded_now:
            out["seeded"] = sum(seeded_now.values()); STATUS["seeded"] = (STATUS.get("seeded") or 0) + out["seeded"]
            _log(f"{'first boot' if first else 'late seed'}: seeded " + ", ".join(f"{k}={v}" for k, v in seeded_now.items()) +
                 f" existing quakes (M{c['min_mag']:g}+) as seen, nothing posted")
        pend = [l for l in res if not st["nets"][l].get("seeded")]
        if first:
            for l in pend: st["nets"][l]["cutoff"] = int(now * 1000)
            save_state(c["state"], st)
            if pend: _log("not yet reachable at first boot, will seed when they answer: " + ", ".join(pend))
            return out
        kind, cr = creds(env); live = bool(kind) and not c["dry_run"]
        STATUS["mode"] = ("live-" + kind) if live else ("dry-run (EQ_X_DRY_RUN=1)" if c["dry_run"] else "dry-run (no X credentials)")
        today0 = int(now) - int(now) % 86400
        sent_today = sum(1 for r in st["events"] if r["status"] == "posted" and r.get("ts", 0) >= today0)
        n_poll = 0
        prio = {NET_LABEL[k]: i for i, k in enumerate(NET_ORDER)}
        todo = sorted((e for lst in evs_by.values() for e in lst), key=lambda x: (prio.get(_net(x), 99), x["time"]))
        for e in todo:
            net = _net(e)
            age_min = (now * 1000 - e["time"]) / 60000.0
            if age_min < -FUTURE_SLACK_MIN: out["skipped"] += 1; continue      # a feed time more than 10 min in the future is bad data: never post it
            known = next((r for r in st["events"] if r["id"] == e["id"] and _net(r) == net), None)
            if known and not (known["status"] == "failed" and known["tries"] < 3 and age_min <= c["max_age_min"]): continue
            if not known and is_duplicate(e, st["events"]): st["events"].append(_rec(e, "dup")); out["skipped"] += 1; continue
            if age_min > c["max_age_min"]: st["events"].append(_rec(e, "stale")); out["skipped"] += 1; continue
            if c["min_age_min"] > 0 and age_min < c["min_age_min"]: continue      # optional settle delay (default 0: post at once)
            if n_poll >= c["max_per_poll"] or sent_today >= c["max_per_day"]:
                st["events"].append(_rec(e, "capped")); out["skipped"] += 1; continue
            text = build_text(e)
            if not text_ok(text):
                st["events"].append(_rec(e, "badtext")); out["skipped"] += 1; _log(f"refusing {net} {e['id']}: text failed the no-URL/280 check"); continue
            if not live:
                _log(f"DRY RUN ({STATUS['mode']}) would post {net} {e['id']}:\n{text}")
                st["events"].append(_rec(e, "dry")); out["dry"].append(text); STATUS["dry_run_logged"] += 1; continue
            rec = known or _rec(e, "pending")
            if not known: st["events"].append(rec)
            rec["status"] = "pending"; save_state(c["state"], st)   # write-ahead: a crash after this point can never re-post
            try:
                ci, cpath = pick_card(c, st)
                mid = upload_image(requests, kind, cr, cpath)
                pid = create_post(requests, kind, cr, text, mid)
                rec["status"] = "posted"; rec["ts"] = int(time.time()); rec["post_id"] = pid; rec["card"] = ci + 1
                if ci >= 0: st["card_idx"] = (ci + 1) % N_CARDS          # persisted in the state file: restarts continue the rotation
                out["posted"].append(pid); STATUS["posted"] += 1; sent_today += 1; n_poll += 1
                _log(f"posted {net} {e['id']} M{e['mag']:.1f} card {ci + 1}/{N_CARDS} -> post {pid}")
            except Ambiguous as ex:
                rec["status"] = "unknown"; STATUS["errors"] += 1; STATUS["last_error"] = f"create: {ex}"[:200]
                if ci >= 0: st["card_idx"] = (ci + 1) % N_CARDS
                _log(f"create-post outcome unknown for {net} {e['id']} ({ex}); not retrying so it cannot double post")
            except Failed as ex:
                rec["tries"] += 1; rec["status"] = "failed"; out["failed"].append(str(ex)[:200])
                STATUS["errors"] += 1; STATUS["last_error"] = str(ex)[:200]; _log(f"failed {net} {e['id']} try {rec['tries']}/3: {str(ex)[:200]}")
            save_state(c["state"], st)
        prune(st, now); save_state(c["state"], st)
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"[:300]; STATUS["errors"] += 1; STATUS["last_error"] = out["error"]
        _log("poll error " + out["error"])
    return out


def loop():
    time.sleep(20)
    c = cfg(); kind, _ = creds()
    STATUS.update(enabled=c["enabled"], min_mag=c["min_mag"], creds=kind or "none")
    nets = [NET_LABEL[k] for k in NET_ORDER if not c["nets"] or k in c["nets"] or NET_LABEL[k].upper() in c["nets"]]
    _log(f"init enabled={c['enabled']} min_mag={c['min_mag']} dry_run_env={c['dry_run']} creds={kind or 'none'} "
         f"-> {'LIVE' if (kind and not c['dry_run']) else 'DRY RUN (no posts)'} min_age_min={c['min_age_min']:g} poll={c['poll_s']}s "
         f"networks={'|'.join(nets)}")
    try:
        if c["custom_image"]: _log(f"card image ready: {os.path.getsize(pick_card(c, {})[1])} bytes (single custom card, no rotation)")
        else:
            sizes = [os.path.getsize(ensure_card(i)) for i in range(N_CARDS)]
            nxt = (load_state(c["state"]) or {}).get("card_idx") or 0
            _log(f"cards ready: {N_CARDS} square cards, bytes " + " ".join(f"{i + 1}:{n}" for i, n in enumerate(sizes)) + f"; rotation next=card {nxt % N_CARDS + 1}")
    except Exception as ex: _log(f"card image problem: {ex}")
    if not c["enabled"]: return
    while True:
        try:
            r = poll_once()
            STATUS["polls"] += 1; STATUS["last_poll_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        except Exception:
            traceback.print_exc()
        time.sleep(cfg()["poll_s"])


def start():
    """Start the poster thread. Never raises, never blocks."""
    try:
        threading.Thread(target=loop, name="eq-x-poster", daemon=True).start()
    except Exception as ex:
        _log(f"could not start: {ex}")


def status():
    return dict(STATUS)
