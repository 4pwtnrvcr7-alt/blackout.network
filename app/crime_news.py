"""Local crime REPORTS layer (Matt, Nov 17 2026): real, recent incident items for one area, not just statistics.

For a resolved crime.py place (ZIP, city or county) this pulls the last ~7 days of public items from:
  1. official police / sheriff release pages listed in REGISTRY (per county FIPS), parsed from their own HTML or RSS;
  2. local outlets' own RSS feeds listed in REGISTRY (kept only when the item names a place in the area);
  3. Google News RSS searches scoped to the city / county + state + crime terms (kept only when the headline names a
     place in the area and, for registry areas, only from the area's known local outlets and agencies).
Each item is headline + date + place + source + link. Nothing is invented or rewritten: the headline is the outlet's
own headline (outlet suffix removed). No images, so no mugshots. Items are deduped and cached per area
(memory + small JSON file, 30 min fresh, served stale up to 24 h when a source fails). Any failure returns [] and the
page / newsletter fall back to statistics only. Rollback: Render env BN_CRIME_NEWS=0.
"""
import concurrent.futures as CF, html, json, os, re, tempfile, threading, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

FLAG = "BN_CRIME_NEWS"
def on(): return os.environ.get(FLAG, "").strip() != "0"

ETZ = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (compatible; BLACKOUT.NETWORK crime reports; +https://blackout.network/crime)"
DAYS_NEWS, DAYS_OFFICIAL, DAYS_BACKFILL, MIN_RECENT = 7, 30, 30, 4   # older items (marked "earlier") only fill a thin week
FRESH_S, STALE_S = 1800, 86400
TIMEOUT_S, DEADLINE_S = 6, 20
CACHE_DIR = os.path.join(tempfile.gettempdir(), "bn_crime_news")

STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
          "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
          "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
          "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
          "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
          "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
          "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}

# Per-county registry (FIPS). agencies: official release pages; feeds: outlet RSS; outlets: domains trusted as local for the area.
_ORL_OUTLETS = ["orlandosentinel.com", "wftv.com", "wesh.com", "clickorlando.com", "fox35orlando.com", "mynews13.com", "wmfe.org",
                "seminolesheriff.org", "sanfordfl.gov", "ocso.com", "orlando.gov", "flhsmv.gov", "fdle.state.fl.us", "mysanfordherald.com"]
_ORL_FEEDS = [("WKMG News 6 ClickOrlando", "https://www.clickorlando.com/arc/outboundfeeds/rss/category/news/local/?outputType=xml"),
              ("WFTV Channel 9", "https://www.wftv.com/arc/outboundfeeds/rss/category/news/local/?outputType=xml"),
              ("FOX 35 Orlando", "https://www.fox35orlando.com/rss.xml"),
              ("WESH Channel 2", "https://www.wesh.com/topstories-rss")]   # Orlando Sentinel has no open RSS (403); it is read via Google News site: search
_ORL_SITES = ["wesh.com", "orlandosentinel.com", "clickorlando.com", "wftv.com", "fox35orlando.com", "mynews13.com", "mysanfordherald.com"]
REGISTRY = {
    "12117": {"county": "Seminole County", "st": "FL",   # Sanford, Lake Mary, Longwood, Oviedo, Winter Springs, Altamonte Springs, Casselberry
              "places": ["Sanford", "Lake Mary", "Longwood", "Oviedo", "Winter Springs", "Altamonte Springs", "Casselberry", "Geneva", "Chuluota", "Heathrow",
                         "Seminole County", "Seminole deputies", "Seminole sheriff", "Sanford police", "Sanford officers", "Oviedo police"],
              "agencies": [{"name": "Seminole County Sheriff's Office", "url": "https://www.seminolesheriff.org/reports/List.aspx?mediareporttypeid=3", "parser": "scso_list"},
                           {"name": "Seminole County Sheriff's Office", "url": "https://www.seminolesheriff.org/", "parser": "scso"},
                           {"name": "Sanford Police Department", "gnews": "(\"Sanford police\" OR \"Sanford officers\") Florida"},
                           {"name": "Sanford Police Department", "gnews": "site:sanfordfl.gov (arrest OR arrested OR charged OR shooting OR robbery OR homicide)"}],
              "feeds": _ORL_FEEDS, "outlets": _ORL_OUTLETS, "sites": _ORL_SITES},
    "12095": {"county": "Orange County", "st": "FL", "places": ["Orlando", "Orange County", "Apopka", "Winter Park", "Ocoee", "Winter Garden", "Maitland", "Pine Hills", "Parramore"],
              "agencies": [], "feeds": _ORL_FEEDS, "outlets": _ORL_OUTLETS, "sites": _ORL_SITES},
}

CRIME_RX = re.compile(r"\b(police|polic[ei]a|deput(y|ies)|sheriff'?s?|trooper|FHP|arrest(s|ed)?|charged|charges|indicted|accused|suspects?|shoot(ing|ings|er)?|shot|"
                      r"stabb(ed|ing)|murder(ed|s)?|homicide|killed|kill(ing)?|manslaughter|robber(y|ies)|robbed|burglar(y|ies|ized)?|theft|stole[n]?|carjack(ing|ed)?|"
                      r"assault(ed)?|battery|kidnapp(ing|ed)|abduct(ed|ion)|traffick(ing|ed)|fraud|scam|DUI|hit-and-run|hit and run|gunfire|gunman|"
                      r"armed|weapon|firearm|drugs?|fentanyl|cocaine|meth|narcotics|sex(ual)? (offender|abuse|battery|assault)|child (porn|abuse)|"
                      r"missing|amber alert|manhunt|standoff|lockdown|vandal(ism|ized)|arson|investigation|investigating|detectives?|crime)\b", re.I)
NOT_CRIME_RX = re.compile(r"\b(weather|forecast|flood(ing)?|rain|hurricane|storm|football|basketball|baseball|game|stadium|recipe|restaurant|inspection|"
                          r"concert|festival|parade|holiday|veterans|ribbon|retir(es|ing|ement)|hiring|recruit|election|budget|commission|comptroller)\b", re.I)
INCIDENT_RX = re.compile(r"\b(arrest(s|ed)?|charged|charges|indicted|accused|suspects?|shoot(ing|ings|er)?|shot|stabb(ed|ing)|murder(ed|s)?|homicide|killed|"
                         r"manslaughter|robber(y|ies)|robbed|burglar(y|ies|ized)?|theft|stole[n]?|carjack(ing|ed)?|assault(ed)?|battery|kidnapp(ing|ed)|abduct(ed|ion)|"
                         r"traffick(ing|ed)|fraud|DUI|hit-and-run|hit and run|gunfire|gunman|standoff|manhunt|missing|amber alert|arson|vandal(ism|ized)|"
                         r"sentenced|convicted|pleads? guilty|deadly|dead|death investigation|crash|"
                         r"expos(ed|es|ing) (him|her)self|indecent|lewd|peeping|voyeur|molest(ed|ing|ation)?|trespass(ing|ed)?|threat(s|en|ens|ened|ening)|overdos(e|ed)|"
                         r"drug bust|busted|police (say|said|investigat\w+)|deputies (say|said|investigat\w+)|(police|deputies|sheriff)\s*:)\b", re.I)
SKIP_RX = re.compile(r"\bmug ?shots?\b|\bbooking photos?\b|\bjail log\b", re.I)

_mem = {}; _lock = threading.Lock()

def _get(url, timeout=TIMEOUT_S, tries=1):
    """Fetch URL. Google News searches retry once on a timeout (Nov 26 WESH follow-up was dropped by a single timeout)."""
    if "news.google.com" in (url or "") and tries < 2:
        tries = 2
    last = None
    for i in range(max(1, tries)):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/html;q=0.9, */*;q=0.5"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(2_500_000).decode("utf-8", "replace")
        except urllib.error.HTTPError:
            raise
        except (TimeoutError, urllib.error.URLError, OSError) as e:
            last = e
            transient = isinstance(e, TimeoutError) or "timed out" in str(e).lower() or "timeout" in type(e).__name__.lower()
            if not transient or i + 1 >= max(1, tries):
                raise
            time.sleep(0.5 * (i + 1))
    raise last

def _dom(u):
    try: return urllib.parse.urlsplit(u).netloc.lower().removeprefix("www.")
    except Exception: return ""

def _clean(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", str(t or ""))); return re.sub(r"\s+", " ", t).strip()

def _ts(s):
    try:
        d = parsedate_to_datetime(s); return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        try: return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        except Exception: return None

def _rss(text):
    out = []
    try: root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError: return out
    for it in root.iter("item"):
        s = it.find("source")
        out.append({"title": _clean(it.findtext("title")), "url": (it.findtext("link") or "").strip(), "when": _ts(it.findtext("pubDate") or ""),
                    "desc": _clean(it.findtext("description"))[:400], "src_name": _clean(s.text) if s is not None else "",
                    "src_url": (s.get("url") if s is not None else "") or ""})
    return out

def _gnews(q, days=DAYS_NEWS):
    u = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q + f" when:{days}d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    rows = _rss(_get(u))
    for r in rows:   # Google appends " - Outlet" to the outlet's headline; keep the outlet's own words only
        if r["src_name"] and r["title"].endswith(" - " + r["src_name"]): r["title"] = r["title"][: -len(r["src_name"]) - 3].strip()
        r["via"] = "Google News"
    return rows

def _scso(url):
    """Seminole County Sheriff's Office front page: <h4>headline</h4> Month D, YYYY - summary ... <a href=...mediareports/...>."""
    s = _get(url); out = []
    for m in re.finditer(r"<h4>(.*?)</h4>\s*([A-Z][a-z]+ \d{1,2}, \d{4})\s*[-\u2013\u2014].*?<a href=\"([^\"]*mediareports/[^\"]+)\"", s, re.S):
        try: d = datetime.strptime(m.group(2), "%B %d, %Y").replace(hour=12, tzinfo=ETZ)
        except ValueError: continue
        out.append({"title": _clean(m.group(1)), "url": urllib.parse.urljoin(url, html.unescape(m.group(3))), "when": d, "desc": "",
                    "src_name": "Seminole County Sheriff's Office", "src_url": url, "official": True})
    return out

def _scso_list(url):
    """SCSO annual press-release list: <a href=".../mediareports/...">Title - MM/DD/YYYY</a>."""
    out, years = [], [datetime.now(ETZ).year]
    if datetime.now(ETZ).month == 1: years.append(years[0] - 1)
    base = "https://www.seminolesheriff.org/reports/List.aspx?mediareporttypeid=3&year="
    for y in years:
        s = _get(base + str(y))
        for m in re.finditer(r'<a href="([^"]*mediareports/[^"]+)"[^>]*>(.*?)</a>', s, re.S | re.I):
            title = _clean(m.group(2))
            dm = re.search(r"^(.*?)\s*[-–—]\s*(\d{1,2})/(\d{1,2})/(\d{4})$", title)
            if not dm: continue
            title, mo, d, yr = dm.group(1).strip(), int(dm.group(2)), int(dm.group(3)), int(dm.group(4))
            try: when = datetime(yr, mo, d, 12, tzinfo=ETZ)
            except ValueError: continue
            href = urllib.parse.urljoin(base, html.unescape(m.group(1).replace(" ", "%20")))
            out.append({"title": title[:200], "url": href, "when": when, "desc": "",
                        "src_name": "Seminole County Sheriff's Office", "src_url": base + str(y), "official": True})
    return out
PARSERS = {"scso": _scso, "scso_list": _scso_list}

def _is_gnews(u):
    host = (urllib.parse.urlsplit(u or "").hostname or "").lower()
    return "news.google.com" in host

def _direct_url(u):
    """Best-effort publisher URL for a Google News wrapper. Never raises; returns the original URL if unwrap fails.
    Fast base64 payload first, then the Google News splash + batchexecute resolver (same path as story_writer)."""
    if not u or not _is_gnews(u): return u
    try:
        import story_writer as _SW
        pub = _SW._gnews_embedded_url(u)
        if pub and not _is_gnews(pub): return pub
        gid = _SW._gnews_id(u)
        if not gid: return u
        html_body = _get(f"https://news.google.com/rss/articles/{gid}?hl=en-US&gl=US&ceid=US:en", timeout=8)
        sg = re.search(r'data-n-a-sg="([^"]+)"', html_body or "")
        ts = re.search(r'data-n-a-ts="([^"]+)"', html_body or "")
        aid = re.search(r'data-n-a-id="([^"]+)"', html_body or "")
        if not sg or not ts: return u
        use_id = (aid.group(1) if aid else gid)
        inner = (
            '["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,'
            'null,null,null,null,null,0,1],"X","X",1,[1,1,1],1,1,null,0,0,null,0],'
            f'"{use_id}",{ts.group(1)},"{sg.group(1)}"]'
        )
        body = urllib.parse.urlencode({"f.req": __import__("json").dumps([[["Fbv4je", inner, None, "generic"]]])}).encode()
        req = urllib.request.Request(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute?rpcids=Fbv4je",
            data=body,
            headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
        )
        raw = urllib.request.urlopen(req, timeout=8).read(200_000).decode("utf-8", "replace")
        pub, _amp, _err = _SW._parse_garturlres(raw)
        if pub and not _is_gnews(pub): return pub
    except Exception:
        pass
    return u

def area_for(place, county_name=None, agency_cities=()):
    """place: crime.resolve() dict. -> {key, label, city, county, st, places[], registry} or None (US local places only)."""
    if not place or place.get("cc") != "US" or place.get("kind") not in ("zip", "city", "county"): return None
    st = (place.get("st") or "").upper()[:2]; fips = place.get("fips") or ""
    reg = REGISTRY.get(fips) or {}
    city = place.get("city") or ""
    if not city and place.get("kind") == "zip":
        lab = place.get("label") or ""; city = lab.split(",")[0].strip() if "," in lab and not lab.upper().startswith("ZIP") else ""
    county = reg.get("county") or county_name or ""
    places = list(dict.fromkeys([x for x in ([city] + list(reg.get("places") or []) + [county] + list(agency_cities)) if x and len(x) >= 4]))[:24]
    if not places: return None
    key = re.sub(r"[^a-z0-9]+", "-", f"{fips or 'x'}-{city or county}-{st}".lower()).strip("-")
    return {"key": key, "label": place.get("label") or city or county, "city": city, "county": county, "st": st, "fips": fips,
            "places": places, "registry": bool(reg), "reg": reg}


# ---- where did it happen? (Dec 3 2026: the Ormond Beach / Seminole County card). The label is the county the STORY names for the incident,
# never the subscriber's county by default. A person's hometown ("Ormond Beach woman ...") is not the incident place.
_EXTRA_CITY_COUNTY = {   # towns that often appear in Central Florida crime headlines but are not in REGISTRY
    "Volusia County": ["Ormond Beach", "Daytona Beach", "Daytona Beach Shores", "Holly Hill", "South Daytona", "Port Orange", "New Smyrna Beach", "Edgewater",
                       "Oak Hill", "DeLand", "Deltona", "Orange City", "DeBary", "Lake Helen", "Pierson", "Ponce Inlet", "Ormond-by-the-Sea"],
    "Brevard County": ["Titusville", "Cocoa", "Melbourne", "Palm Bay", "Rockledge", "Merritt Island", "Cocoa Beach", "Satellite Beach", "Viera"],
    "Lake County": ["Eustis", "Mount Dora", "Leesburg", "Clermont", "Tavares", "Lady Lake", "Mascotte", "Groveland", "Umatilla"],
    "Osceola County": ["Kissimmee", "St. Cloud", "Celebration", "Poinciana"],
    "Flagler County": ["Palm Coast", "Bunnell", "Flagler Beach"],
    "Polk County": ["Lakeland", "Winter Haven", "Haines City", "Bartow"],
}
_RESIDENT_RX = re.compile(r"\b([A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]+){0,2}) (?:man|woman|men|women|teen|teens|boy|girl|couple|mother|father|mom|dad|driver|resident|residents|native|grandmother|grandfather|student|worker|nurse|teacher|veteran)\b")
_DATELINE_RX = re.compile(r"(?<![A-Za-z])([A-Z]{3,}(?: [A-Z]{3,}){0,2}) COUNTY, (?:Fla\.|FLA\.|Florida)")
_AGENCY_CTY_RX = re.compile(r"\b((?-i:[A-Z][a-z]+(?: [A-Z][a-z]+)?)) County (?:Sheriff|deputies|deputy|Fire|police|jail|detectives|Corrections)", re.I)

def _city_county_map(area=None):
    m = {}
    for fips, reg in REGISTRY.items():
        cn = reg.get("county")
        for pl in reg.get("places") or []:
            if pl and " " not in pl.strip() or pl in ("Lake Mary", "Winter Springs", "Altamonte Springs", "Winter Park", "Winter Garden", "Pine Hills"):
                if not pl.endswith("County") and not pl.endswith(("police", "deputies", "sheriff", "officers")): m[pl.lower()] = cn
    for cn, cities in _EXTRA_CITY_COUNTY.items():
        for ct in cities: m.setdefault(ct.lower(), cn)
    return m

def _county_name(raw):
    raw = re.sub(r"\s+", " ", (raw or "").strip()).title().replace("Dekalb", "DeKalb")
    return raw if raw.lower().endswith("county") else raw + " County"

def incident_county(title, text="", area=None):
    """-> 'Seminole County' / 'Volusia County' / None: the county where the story says the incident happened.
    Priority: the dateline ('SEMINOLE COUNTY, Fla. -'), then '<X> County deputies/Sheriff/jail', then a known town named in the
    headline or text, skipping a town that is only the suspect's or victim's hometown ('Ormond Beach woman ...')."""
    blob = f"{title or ''}. {text or ''}"
    m = _DATELINE_RX.search(blob)
    if m: return _county_name(m.group(1))
    m = _AGENCY_CTY_RX.search(blob)
    if m and m.group(1).lower() not in ("the", "this", "that", "a", "any"): return _county_name(m.group(1))
    homes = {x.lower() for x in _RESIDENT_RX.findall(blob)}
    cmap = _city_county_map(area)
    best = None
    for city, cn in cmap.items():
        if city in homes: continue
        mm = re.search(r"(?<![A-Za-z])" + re.escape(city) + r"(?![A-Za-z])", blob, re.I)
        if mm and (best is None or mm.start() < best[0]): best = (mm.start(), cn)
    return best[1] if best else None

_ORG_HIT = re.compile(r"\b(deputies|sheriff|police|officers)$", re.I)
def place_label(hit, county=None, area=None):
    """The place shown on the card: the incident county when the story names one (so a county-level match like 'Seminole deputies'
    reads 'Seminole County'), else the matched town."""
    if hit and _ORG_HIT.search(hit) and hit.lower().endswith(("deputies", "sheriff")):
        return county or (area or {}).get("county") or hit
    if hit and _ORG_HIT.search(hit): return re.sub(r"\s+(police|officers|deputies|sheriff)$", "", hit, flags=re.I)
    if county and hit and hit.endswith("County"): return county
    return hit

def _place_hit(text, places):
    for p in places:
        if re.search(r"(?<![A-Za-z])" + re.escape(p) + r"(?![A-Za-z])", text, re.I): return p
    return None

def _other_state(title, st):
    for ab, nm in STATES.items():
        if ab == st: continue
        if re.search(r"(?<![A-Za-z])" + re.escape(nm) + r"(?![A-Za-z])", title): return True
    return False

def _norm(t): return set(w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2)

_STOP = {"the","and","for","with","from","that","this","after","being","according","says","said","office","officers","police","deputies","deputy","sheriff","department","florida","county","near","last","seen","issued","over","into","onto","during","under","about","into","out","was","were","has","have","been","into","man","men","woman","women","boy","girl","teen","teens","teenager","people","person","one","two","three"}
_TYPE_RX = (
    ("missing", re.compile(r"\b(missing|found safe|child alert|amber alert|missing child)\b", re.I)),
    ("kidnap", re.compile(r"\b(kidnapp(?:ing|ed)|abduct(?:ed|ion))\b", re.I)),
    ("shoot", re.compile(r"\b(shooting|shot|gunfire|gunman)\b", re.I)),
    ("fire", re.compile(r"\b(house fire|arson|fire that killed)\b", re.I)),
    ("csam", re.compile(r"\b(csam|child porn)\b", re.I)),
    ("burglary", re.compile(r"\bburglar", re.I)),
    ("robbery", re.compile(r"\brobber", re.I)),
    ("homicide", re.compile(r"\b(homicide|murder|manslaughter)\b", re.I)),
    ("assault", re.compile(r"\b(assault|battery|stabbing|stabb(?:ed|ing))\b", re.I)),
    ("dui", re.compile(r"\b(dui|dwi)\b", re.I)),
    ("arrest", re.compile(r"\b(arrest(?:ed|s)?|charged|charges)\b", re.I)),
)
_DISTINCTIVE = {"missing", "kidnap", "shoot", "fire", "csam", "burglary", "robbery", "homicide", "assault", "dui"}

def _ents(title):
    t = title or ""
    ages = set(re.findall(r"\b(\d{1,2})\s*-?\s*year-?olds?\b", t, re.I))
    if re.search(r"\b(teen(?:ager)?s?|juvenile|child)\b", t, re.I):
        ages.add("youth")
    if ages & set("0123456789") or any(a.isdigit() and 10 <= int(a) <= 17 for a in ages if a.isdigit()):
        ages.add("youth")
    streets = set(re.findall(r"\b([a-z]+(?:\s+[a-z]+){0,2}\s+(?:road|rd|street|st|avenue|ave|blvd|drive|dr|court|ct|lane|ln|way|parkway|pkwy|circle|cir))\b", t.lower()))
    types = set(name for name, rx in _TYPE_RX if rx.search(t))
    return {"ages": ages, "streets": streets, "types": types}

def _place_compat(pa, pb, places):
    a, b = (pa or "").strip().lower(), (pb or "").strip().lower()
    if not a or not b or a == b: return True
    if a in b or b in a: return True
    names = {p.lower() for p in (places or []) if p}
    return a in names and b in names

def _same_event(a, b, places=()):
    """True when two local headlines are the same incident (shared entities, nearby place, date within 3 days)."""
    try:
        da = datetime.fromisoformat(str(a.get("date") or ""))
        db = datetime.fromisoformat(str(b.get("date") or ""))
        if da.tzinfo is None: da = da.replace(tzinfo=ETZ)
        if db.tzinfo is None: db = db.replace(tzinfo=ETZ)
    except Exception:
        return False
    if abs((da - db).total_seconds()) > 3 * 86400:
        return False
    if not _place_compat(a.get("place"), b.get("place"), places):
        return False
    ta, tb = _norm(a.get("title") or "") - _STOP, _norm(b.get("title") or "") - _STOP
    jac = len(ta & tb) / max(1, len(ta | tb))
    if jac >= 0.40:
        return True
    ea, eb = _ents(a.get("title") or ""), _ents(b.get("title") or "")
    if ea["streets"] & eb["streets"]:
        return True
    if (ea["ages"] & eb["ages"]) and (ea["types"] & eb["types"]):
        return True
    shared_t = ea["types"] & eb["types"] & _DISTINCTIVE
    if shared_t and (a.get("place") or "").lower() == (b.get("place") or "").lower() and abs((da - db).total_seconds()) <= 2 * 86400 and len(ta & tb) >= 2:
        return True
    return False

def _better_item(a, b):
    """Prefer official, then an outcome (found/arrested/charged) over an alert, then newer, then a direct URL."""
    if a.get("official") and not b.get("official"): return True
    if b.get("official") and not a.get("official"): return False
    def outcome(x):
        return 1 if re.search(r"\b(found|arrested|charged|convicted|sentenced|guilty)\b", x.get("title") or "", re.I) else 0
    if outcome(a) != outcome(b): return outcome(a) > outcome(b)
    if (a.get("date") or "") != (b.get("date") or ""): return (a.get("date") or "") > (b.get("date") or "")
    if _is_gnews(b.get("url") or "") and not _is_gnews(a.get("url") or ""): return True
    return False

def _cluster(items, places=()):
    """One row per incident. Later or more official source wins; a direct URL can replace a Google wrapper on the kept row."""
    groups = []
    for it in items:
        for g in groups:
            if any(_same_event(it, x, places) for x in g):
                g.append(it); break
        else:
            groups.append([it])
    out = []
    for g in groups:
        best = g[0]
        for x in g[1:]:
            if _better_item(x, best): best = x
        if _is_gnews(best.get("url") or ""):
            for x in g:
                if x.get("url") and not _is_gnews(x["url"]):
                    best = dict(best, url=x["url"], domain=x.get("domain") or best.get("domain"))
                    break
        out.append(best)
    return out

def _collect(a):
    jobs = []; reg = a["reg"]; stn = STATES.get(a["st"], a["st"])
    for ag in reg.get("agencies") or []:
        if ag.get("parser") in PARSERS: jobs.append(("official", ag["name"], lambda ag=ag: PARSERS[ag["parser"]](ag["url"])))
        if ag.get("gnews"): jobs.append(("news", ag["name"], lambda ag=ag: _gnews(ag["gnews"])))
    for nm, u in reg.get("feeds") or []:
        jobs.append(("feed", nm, lambda u=u, nm=nm: [dict(r, src_name=nm, src_url=u, via="") for r in _rss(_get(u))]))
    terms = "(police OR deputies OR sheriff OR arrested OR charged OR shooting OR stabbing OR robbery OR burglary OR homicide OR murder)"
    pl = [x for x in a["places"] if " " not in x or x.endswith("County") or x in ("Lake Mary", "Winter Springs", "Altamonte Springs")][:8]
    ors = " OR ".join(f'"{x}"' for x in pl)
    if reg.get("sites") and ors:
        sites = " OR ".join("site:" + d for d in reg["sites"])
        jobs.append(("news", "Google News", lambda: _gnews(f"({sites}) ({ors}) {terms}")))
        jobs.append(("news", "Google News", lambda: _gnews(f"({sites}) ({ors}) {terms}", DAYS_BACKFILL)))
    elif len(pl) > 1: jobs.append(("news", "Google News", lambda: _gnews(f"({ors}) {stn} {terms}")))
    # Dec 2 2026 (Sanford brief had 0 local crime): one broad OR query is capped at 100 rows and a week of flood coverage filled them all, so
    # crime stories never reached the filters. Also ask per town, crime terms only, last 7 days, limited to the area's outlets when it has them.
    if reg.get("sites"):
        sites_q = "(" + " OR ".join("site:" + d for d in reg["sites"]) + ") "
        for tw in [x for x in pl if not x.endswith("County")][:6]:
            jobs.append(("news", "Google News", lambda tw=tw: _gnews(f'{sites_q}"{tw}" {terms}', DAYS_NEWS)))
    elif a["city"]:
        jobs.append(("news", "Google News", lambda: _gnews(f'"{a["city"]}" {stn} {terms}', DAYS_NEWS)))
    if a["city"]: jobs.append(("news", "Google News", lambda: _gnews(f'"{a["city"]}" {stn} {terms}', DAYS_BACKFILL)))
    if a["county"]: jobs.append(("news", "Google News", lambda: _gnews(f'"{a["county"]}" {stn} {terms}', DAYS_BACKFILL)))
    rows, errs, t0 = [], [], time.time()
    with CF.ThreadPoolExecutor(max_workers=6) as ex:
        fut = {ex.submit(fn): (kind, nm) for kind, nm, fn in jobs}
        try:
            for f in CF.as_completed(fut, timeout=DEADLINE_S):
                kind, nm = fut[f]
                try: rows += [dict(r, _kind=kind) for r in f.result()]
                except Exception as e: errs.append(f"{nm}: {type(e).__name__}")
        except CF.TimeoutError:
            errs.append("deadline")
    now = datetime.now(timezone.utc); out, seen_u, seen_t = [], set(), []
    allow = set(reg.get("outlets") or [])
    # Prefer official, then a publisher URL (not a Google News wrapper), then newest.
    def _rank(r):
        return (not r.get("official"), _is_gnews(r.get("url") or ""), -(r["when"].timestamp() if r.get("when") else 0))
    for r in sorted(rows, key=_rank):
        t = r.get("title") or ""; w = r.get("when"); blob = t + " " + (r.get("desc") or "")
        if not t or not w or not r.get("url"): continue
        age = (now - w).total_seconds() / 86400
        if age < -0.5 or age > (DAYS_OFFICIAL if r.get("official") else DAYS_BACKFILL): continue
        if SKIP_RX.search(t) or not CRIME_RX.search(blob) or (not r.get("official") and not INCIDENT_RX.search(blob)) or (NOT_CRIME_RX.search(t) and not re.search(r"\b(arrest|charged|shooting|shot|killed|deputies|police)\b", blob, re.I)): continue
        dom = _dom(r.get("src_url") or "") or _dom(r.get("url") or "")
        if _is_gnews(r.get("url") or "") and not _dom(r.get("src_url") or ""):
            # Google News items: trust the <source url> host, not news.google.com
            dom = _dom(r.get("src_url") or "")
        if a["registry"] and not r.get("official") and dom not in allow: continue   # registry areas: known local outlets only
        hit = _place_hit(blob, a["places"])
        if r.get("official"): hit = hit or (a["county"] or a["city"])
        if not hit or _other_state(t, a["st"]): continue
        cty = incident_county(t, r.get("desc") or "", a)
        if cty and a.get("county") and cty.lower() != a["county"].lower() and not r.get("official"): continue   # the story places the incident in another county
        hit = place_label(hit, cty, a)
        u = r["url"]; nt = _norm(t)
        if u in seen_u: continue
        # Title-dupe: keep the first (which, given sort order, is official or a direct publisher URL).
        if any(len(nt & s) / max(1, len(nt | s)) > 0.55 for s in seen_t):
            # Upgrade a previously kept Google wrapper to this direct URL.
            for i, prev in enumerate(out):
                if len(nt & _norm(prev["title"])) / max(1, len(nt | _norm(prev["title"]))) > 0.55:
                    if _is_gnews(prev["url"]) and not _is_gnews(u):
                        out[i]["url"] = u; out[i]["domain"] = dom or prev["domain"]; seen_u.add(u)
                    break
            continue
        seen_u.add(u); seen_t.append(nt)
        out.append({"title": t[:200], "url": u, "date": w.astimezone(ETZ).isoformat(timespec="minutes"), "place": hit,
                    "source": r.get("src_name") or dom, "domain": dom, "official": bool(r.get("official")), "earlier": age > DAYS_NEWS, "county": cty})
    out = _cluster(out, a.get("places") or [])
    out.sort(key=lambda x: x["date"], reverse=True)
    recent = [x for x in out if not x["earlier"]][:12]
    older = [x for x in out if x["earlier"]][:max(0, MIN_RECENT - len(recent)) + 2] if len(recent) < MIN_RECENT else []
    final = recent + older
    leftover = [x for x in final if _is_gnews(x.get("url"))][:6]
    if leftover:
        with CF.ThreadPoolExecutor(max_workers=4) as ex:
            fmap = {ex.submit(_direct_url, x["url"]): x for x in leftover}
            try:
                for f in CF.as_completed(fmap, timeout=8):
                    x = fmap[f]
                    try:
                        u = f.result()
                        if u and not _is_gnews(u):
                            x["url"] = u; x["domain"] = _dom(u) or x.get("domain")
                    except Exception:
                        pass
            except CF.TimeoutError:
                errs.append("unwrap deadline")
    return final, errs, round(time.time() - t0, 2)

def _cache_path(key): return os.path.join(CACHE_DIR, key[:80] + ".json")

def reports(a, allow_fetch=True):
    """-> {"items": [...], "fetched": iso, "stale": bool, "errors": [...]} for area a (area_for()). Never raises."""
    if not a or not on(): return {"items": [], "fetched": None, "stale": False, "errors": ["off" if a else "no area"]}
    k = a["key"]; now = time.time()
    with _lock: c = _mem.get(k)
    if not c:
        try:
            with open(_cache_path(k)) as fh: c = json.load(fh)
        except Exception: c = None
    if c and now - c.get("t", 0) < FRESH_S: return dict(c["d"], stale=False)
    if not allow_fetch: return dict(c["d"], stale=True) if c and now - c.get("t", 0) < STALE_S else {"items": [], "fetched": None, "stale": False, "errors": ["not cached"]}
    try:
        items, errs, secs = _collect(a)
        d = {"items": items, "fetched": datetime.now(ETZ).isoformat(timespec="minutes"), "errors": errs, "secs": secs}
        if items or not c:
            c = {"t": now, "d": d}
            with _lock: _mem[k] = c
            try:
                os.makedirs(CACHE_DIR, exist_ok=True); tmp = _cache_path(k) + ".tmp"
                with open(tmp, "w") as fh: json.dump(c, fh)
                os.replace(tmp, _cache_path(k))
            except Exception: pass
            return dict(d, stale=False)
        return dict(c["d"], stale=True, errors=errs)   # every source failed or came back empty: keep the last good list
    except Exception as e:
        if c and now - c.get("t", 0) < STALE_S: return dict(c["d"], stale=True)
        return {"items": [], "fetched": None, "stale": False, "errors": [type(e).__name__]}

def fmt_date(iso):
    try: d = datetime.fromisoformat(iso).astimezone(ETZ)
    except Exception: return ""
    return d.strftime("%a %b %-d")
