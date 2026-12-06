"""Cloud wire hub (preview, Nov 30 2026, Matt: "one always-on hub, nothing on my Mac").

One process does it all, inside the preview web service: pull public agency feeds and publisher RSS (wire_hub_sources.py),
drop non-threat items (the Wire's own relevance and junk gates plus a finance/sports/entertainment/lifestyle filter),
merge repeats of the same story (a second outlet becomes a second source link, not a second story), categorise, and publish
into blackout.db clusters (cluster_id "h-...", watchlist=1) at a steady pace. Nothing here depends on the Mac: when the hub
is on, box/Mac pushes of blackout.db and realtime deltas are refused on this service (render_app).

Pacing: accepted stories wait in a queue (hub_queue) and are released one at a time, faster when more are waiting, never
held more than MAX_HOLD_S. Sources keep their own times (event_time = the publisher's time); first_seen/updated = release.
State (seen keys, queue, per-source ETags) lives in blackout.db, which the deploy handoff copies to the next instance.

On by default only on the preview (BN_PREVIEW_TOKEN set); BN_WIRE_HUB=0 turns it off, BN_WIRE_HUB=1 forces it on.
Never calls a paid API. Hub rows skip the paid write-up, tag and place readers (they carry their own source summary).
"""
import email.utils, gzip, http.client, hashlib, html, json, os, re, sqlite3, threading, time, urllib.request, urllib.error, zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
# Live site (Nov 30 2026, Matt): the hub keeps its OWN database. blackout.db stays the Mac's (pushed, read-only here), so Mac pushes
# never wipe hub stories and the hub never touches the map/alerts/write-up data. wire_timeline reads both (UNION view, h- ids).
DB = os.environ.get("BN_WIRE_HUB_DB") or os.path.join(BASE, "wire_hub.db")
MAC_DB = os.path.join(BASE, "blackout.db")
UA = "BLACKOUT.NETWORK wire hub (+https://blackout.network)"
MAX_AGE_S = 3 * 3600          # older items are marked seen, never published
FIRST_AGE_S = 3600            # first run on an empty hub: only the last hour
MAX_HOLD_S = 45 * 60
DROP_HOLD_S = 120 * 60
CYCLE_S = 15
ST = {"thread": None, "started": None, "last_ingest": None, "cycles": 0, "src": {}, "accepted": 0, "merged": 0,
      "released": 0, "rejected": {}, "err": None, "rel_times": [], "last_release": 0.0, "hold_s": []}
_LK = threading.Lock()

def on():
    v = os.environ.get("BN_WIRE_HUB")
    if v is not None and v != "":
        return v != "0"
    return bool(os.environ.get("BN_PREVIEW_TOKEN"))

def is_hub_id(cid):
    return str(cid or "").startswith("h-")

def last_ingest():
    return ST["last_ingest"] if on() else None

# ------------------------------------------------------------------ database
_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS clusters(cluster_id TEXT PRIMARY KEY, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL,
      event_time TEXT, first_seen TEXT, updated TEXT, score INTEGER, confidence TEXT, n_items INTEGER, n_families INTEGER,
      families TEXT, links TEXT, watchlist INTEGER, brief TEXT, high_at TEXT, rising INTEGER DEFAULT 0, mentions_3h INTEGER DEFAULT 0,
      eff_families INTEGER DEFAULT 0, rank INTEGER DEFAULT 0, pushed_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, finished TEXT, trigger TEXT,
      fetched INTEGER, new_items INTEGER, ok_sources INTEGER, failed_sources INTEGER, error TEXT)""",
    "CREATE TABLE IF NOT EXISTS hub_seen(k TEXT PRIMARY KEY, at REAL)",
    "CREATE TABLE IF NOT EXISTS hub_queue(cid TEXT PRIMARY KEY, at REAL, rank INTEGER, row TEXT)",
    "CREATE TABLE IF NOT EXISTS hub_src(id TEXT PRIMARY KEY, etag TEXT, lm TEXT, ok_at REAL, first_done INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS hub_recent(cid TEXT PRIMARY KEY, at REAL, toks TEXT, hosts TEXT, grp TEXT)",
]

def _db():
    c = sqlite3.connect(DB, timeout=8)
    try: c.execute("PRAGMA synchronous=NORMAL")       # WAL + NORMAL: a commit is cheap (one commit per source below)
    except sqlite3.Error: pass
    try: c.execute("PRAGMA busy_timeout=8000")
    except sqlite3.Error: pass
    return c

def ensure_db():
    c = _db()
    try:
        try:
            c.execute("PRAGMA journal_mode=WAL")        # readers (the Wire) never block the hub's writes, and vice versa
        except sqlite3.Error:
            pass
        with c:
            for s in _SCHEMA:
                c.execute(s)
            for ix in (
                "CREATE INDEX IF NOT EXISTS ix_hub_clusters_first ON clusters(first_seen DESC)",
                "CREATE INDEX IF NOT EXISTS ix_hub_clusters_rank_first ON clusters(rank, first_seen DESC)",
                "CREATE INDEX IF NOT EXISTS ix_hub_clusters_pushed ON clusters(pushed_at DESC)",
                "CREATE INDEX IF NOT EXISTS ix_hub_queue_rank ON hub_queue(rank, at)",
            ):
                try:
                    c.execute(ix)
                except Exception:
                    pass
    finally:
        c.close()

def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ------------------------------------------------------------------ fetch
def _fetch(src, etag=None, lm=None, timeout=12):
    h = {"User-Agent": UA, "Accept": "application/json, application/geo+json, application/rss+xml, application/xml, text/xml, */*",
         "Accept-Encoding": "gzip, deflate"}
    if etag: h["If-None-Match"] = etag
    if lm: h["If-Modified-Since"] = lm
    req = urllib.request.Request(src["url"], headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read(6_000_000)
            enc = (r.headers.get("Content-Encoding") or "").lower()
            if enc == "gzip" or b[:2] == b"\x1f\x8b":
                b = gzip.decompress(b)
            elif enc == "deflate":
                b = zlib.decompress(b)
            return 200, b, r.headers.get("ETag"), r.headers.get("Last-Modified")
    except http.client.IncompleteRead as e:
        # CD-115 (Dec 6 2026): Nexstar feeds (WFLA, WGN, KXAN, WATE) end the chunked body early. Keep what arrived;
        # the lenient parser below reads the complete <item>s. Switch: BN_HUB_PARTIAL=0.
        if os.environ.get("BN_HUB_PARTIAL", "1") == "0" or not e.partial:
            raise
        b = e.partial
        if b[:2] == b"\x1f\x8b":
            try: b = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(b)
            except Exception: raise e
        return 200, b, None, None
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 304, b"", etag, lm
        raise

# ------------------------------------------------------------------ parsing helpers
_TAG = re.compile(r"<[^>]+>")
def _txt(s, n=600):
    s = html.unescape(_TAG.sub(" ", html.unescape(str(s or ""))))
    s = " ".join(s.split())
    try:    # Dec 3 2026 (Matt t442u): no "(Picture: AFP/Getty Images)" or "... Continued Source" in a stored summary
        import wire_qa_gate as _QG
        s = _QG.strip_boilerplate(s)
    except Exception:
        pass
    return s[:n]

def _when(s):
    if not s:
        return None
    s = str(s).strip()
    try:
        return email.utils.parsedate_to_datetime(s).timestamp()
    except Exception:
        pass
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except Exception:
        return None

def _strip_ns(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""

def _rss_items(b):
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(b)
    except ET.ParseError:
        b2 = re.sub(rb"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", b"&amp;", b)
        try:
            root = ET.fromstring(b2)
        except ET.ParseError:
            if os.environ.get("BN_HUB_LENIENT_XML", "1") == "0":
                raise
            return _rss_items_lenient(b)
    out = []
    for el in root.iter():
        nm = _strip_ns(el.tag)
        if nm not in ("item", "entry"):
            continue
        d = {"cat_tags": []}
        for ch in el:
            cn = _strip_ns(ch.tag)
            if cn == "title":
                # t482u: never use media:title / itunes:title (those are photo captions).
                raw_tag = ch.tag if isinstance(ch.tag, str) else ""
                ns = raw_tag[1:raw_tag.find("}")].lower() if raw_tag.startswith("{") else ""
                if "search.yahoo.com/mrss" in ns or "itunes" in ns or "googleplay" in ns:
                    cap = (ch.text or "").strip()
                    if cap:
                        d.setdefault("media_title", cap)
                    continue
                d.setdefault("title", (ch.text or "").strip())
            elif cn == "link":
                href = ch.get("href")
                if href and (ch.get("rel") in (None, "alternate")): d.setdefault("link", href.strip())
                elif ch.text and ch.text.strip(): d.setdefault("link", ch.text.strip())
            elif cn in ("pubdate", "published", "updated", "date", "issued") and ch.text: d.setdefault("pub", ch.text.strip())
            elif cn in ("description", "summary", "content", "encoded") and ch.text: d.setdefault("desc", ch.text)
            elif cn == "guid" and ch.text: d["guid"] = ch.text.strip()
            elif cn == "id" and ch.text: d.setdefault("guid", ch.text.strip())
            elif cn == "category":
                d["cat_tags"].append((ch.text or ch.get("term") or "").strip())
            elif cn == "point" and ch.text:
                try:
                    la, lo = [float(x) for x in ch.text.split()[:2]]; d["lat"], d["lon"] = la, lo
                except Exception: pass
            elif cn == "lat" and ch.text:
                try: d["lat"] = float(ch.text)
                except Exception: pass
            elif cn in ("long", "lon") and ch.text:
                try: d["lon"] = float(ch.text)
                except Exception: pass
            elif cn == "alertlevel" and ch.text: d["alertlevel"] = ch.text.strip()
            elif cn == "eventtype" and ch.text: d["eventtype"] = ch.text.strip()
            elif cn == "country" and ch.text: d["country"] = ch.text.strip()
        if d.get("title"):
            out.append(d)
    return out

_LX_ITEM = re.compile(rb"<(item|entry)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
def _lx(blk, *names):
    for nm in names:
        m = re.search(rb"<" + nm + rb"\b([^>]*)>(.*?)</" + nm + rb"\s*>", blk, re.S | re.I)
        if m:
            v = m.group(2).strip()
            if v.startswith(b"<![CDATA["): v = v[9:].rsplit(b"]]>", 1)[0]
            return v.decode("utf-8", "replace").strip()
    return ""
def _rss_items_lenient(b):
    """CD-115 (Dec 6 2026): regex fallback for feeds that are not well-formed XML (KTLA/KDVR stray bytes, truncated
    Nexstar bodies, bad entities). Only complete <item>/<entry> blocks; same dict shape as _rss_items."""
    out = []
    for m in _LX_ITEM.finditer(b or b""):
        blk = m.group(2)
        t = html.unescape(_lx(blk, rb"title"))
        if not t: continue
        link = _lx(blk, rb"link")
        if not link:
            lm = re.search(rb"<link\b[^>]*href=[\"']([^\"']+)", blk, re.I)
            link = lm.group(1).decode("utf-8", "replace") if lm else ""
        d = {"cat_tags": [], "title": t, "link": html.unescape(link)}
        pub = _lx(blk, rb"pubDate", rb"published", rb"updated", rb"dc:date")
        if pub: d["pub"] = pub
        desc = _lx(blk, rb"description", rb"summary", rb"content:encoded", rb"content")
        if desc: d["desc"] = desc
        g = _lx(blk, rb"guid", rb"id")
        if g: d["guid"] = g
        out.append(d)
    return out

# ------------------------------------------------------------------ filters, categories, rank
HUBJUNK = re.compile(
    r"(\b(stocks?|shares|share price|dow jones|nasdaq|s&p 500|ftse|dax|nikkei|hang seng|sensex|nifty|earnings|quarterly|profits?|revenue|ipo|"
    r"investors?|bitcoin|crypto\w*|interest rates?|mortgage|inflation|gdp|tariffs?|trade deal|oil prices?|gold prices?|bond yields?|wall street|"
    r"nfl|nba|mlb|nhl|mls|premier league|champions league|la liga|serie a|bundesliga|football|soccer|cricket|rugby|tennis|golf|formula ?1|f1|"
    r"grand prix|olympics?|world cup|super bowl|playoffs?|quarterback|touchdown|coach(es|ing)?|transfer window|striker|midfielder|wicket|innings|"
    r"movie|film|box office|album|singer|rapper|actor|actress|celebrity|hollywood|netflix|disney|oscars?|grammys?|emmys?|red carpet|"
    r"royal family|prince harry|meghan|kardashian|taylor swift|tv show|reality show|series finale|"
    r"recipe|diet|weight loss|dating|horoscope|travel tips|holiday shopping|gift guide|black friday|cyber monday|giving tuesday|deals?|sale|"
    r"quiz|crossword|wordle|puzzle|lottery|powerball|mega millions|jackpot|softball|baseball|basketball|hockey|ponzi|land battle|custody battle|legal battle|"
    r"opinion|analysis|explainer|podcast|newsletter|photos of the|in pictures|live blog|what we know|"
    r"poll shows|approval rating|campaign trail|primary race|fundraising)\b)", re.I)
HARD_EV = re.compile(
    r"(\bkill(s|ed|ing)?\b|\bdead\b|\bdeaths?\b|death toll|\bdie[sd]\b|injur|wounded|shooting|shot dead|\bshot\b|gunman|gunmen|gunfire|stabb|murder|homicide|"
    r"manslaughter|assault|rape|kidnap|abduct|hostage|robber|carjack|arson|explosi|\bbomb|missile|airstrike|air strike|drone strike|shelling|"
    r"rocket (attack|fire|strike)|rockets? (hit|fired|struck|launched at)|attack|terror|militant|insurgen|\bwar\b|invasion|troops|clashes|ceasefire|riot|unrest|coup|martial law|curfew|"
    r"\barrest(ed|s)?\b|charged with|indicted|sentenced|convicted|manhunt|fugitive|\bcrash(es|ed)?\b|collision|derail|capsiz|\bsank\b|sinking|"
    r"wildfire|bushfire|\bfires?\b|blaze|flood|storm|hurricane|typhoon|cyclone|tornado|blizzard|avalanche|landslide|mudslide|earthquake|quake|tsunami|"
    r"eruption|volcan|heatwave|drought|evacuat|outbreak|epidemic|pandemic|cholera|measles|mpox|ebola|bird flu|h5n1|dengue|overdose|poison|contaminat|"
    r"spill|blackout|power cut|cyber|hack|ransomware|breach|malware|vulnerabilit|exploit|zero-day|ddos|famine|casualt|"
    # Dec 1 2026 (Matt t206u/t208u): factual reporting on hate crimes, extremism, riots, looting and mass protests
    r"hate crime|antisemit\w* (attack|assault|incident|vandal\w*|graffiti|threat\w*|arson)|islamophobic (attack|assault|incident)|racially motivated|swastika|"
    r"neo-nazi|white supremac\w*|extremis\w* (arrest|plot|attack|charged)|terror plot|vandali[sz]\w*|loot(ing|ed|ers)|tear gas|"
    r"(thousands|tens of thousands|hundreds of thousands) (of )?(protesters|demonstrators)|mass protests?|protesters? (clash|storm|torch|set fire)|"
    # Dec 2 2026 (CD-30, Matt pt239u): crime words the gate was missing, plus es/pt/fr/de/it/nl/sv crime desk terms
    r"homicid|slain|robbed|burglar|\btheft|stolen|standoff|\bjailed\b|(pleads?|pleaded|found) guilty|fentanyl|handgun|firearm|machete|strangl|"
    r"domestic violence|blackmail|extort|sexual(ly)? abus|child (abuse|exploitation)|"
    r"asesin|homicidio|homicídio|balacera|balead|ejecutad|feminicid|femminicid|secuestr|tiroteo|tiroteio|enfrentamiento armado|ataque armado|"
    r"\brobo\b|asalt|assalto|fosa clandestina|muert[oa]s?\b|meurtre|assassin|fusillade|poignard|braquage|\btué|\bmord(es|et|en)?\b|getötet|erstochen|"
    r"erschossen|schüsse|messerangriff|überfall|festgenommen|vergewaltig|omicidio|uccis[oa]|accoltell|sparatoria|rapina|arrestat|moord|"
    r"doodgeschoten|steekpartij|schietpartij|overval|aangehouden|skjuten|skottlossning|knivhuggen|\brån\b|gripen)", re.I)
WEAK_EV = re.compile(
    r"\b(victims?|warning|alert|threats?|police|cops|missing|cases|recalls?|leak|emergency|sanctions?|nuclear|humanitarian|protest(s|ers)?|survivors?|"
    r"rescue[ds]?|refugees?|displaced|virus|disease|toxic|chemical|outages?|collapse[ds]?|scam|fraud|investigation|suspect|court|trial|jail(ed)?|prison|"
    r"wanted|weapon|gun|knife|polic[ií]a|policiaca|polizei|politie|polisen|carabinieri|gendarmerie|detenid[oa]s?|captur\w*|sospechos[oa])\b", re.I)
OBIT = re.compile(r"\b(cause of death|dies from|died from|died of|incalculable loss|legend|dies aged|dies at \d+|died aged|has died|passes away|passed away|obituary|remembered|tributes? (paid|pour)|funeral)\b", re.I)
VIOLENT = re.compile(r"\b(killed|shot|stabbed|murder\w*|attack\w*|explosion|crash\w*|fire|flood\w*|storm|quake|evacuat\w*|arrest\w*|bomb\w*|missile|strike|riot\w*|clash\w*|loot\w*|unrest|tear gas|hate crime)\b", re.I)
FORECAST = re.compile(r"\b(forecast|chance of|are possible|is possible|quiet weather|drying out|what to expect|first alert|weather (update|outlook|tonight|today)|"
                      r"anniversary|reflects?|one-on-one|interview|exclusive:|podcast|watch live|livestream|photos:|video:|timeline:|years? (ago|later|on|into)|shock twist|"
                      r"best kind of|rare look|scientists|study (finds|shows|says)|researchers|impact alert|possible (today|tonight|this|on|in)|"
                      r"\w+day and \w+day night|looks to relocate|did you (see|hear|notice))\b|^(why|how|what|who|where|when|should|could|can|is|are|do|does)\b.*\?\s*$|^(I|I'm|I've|My|We)\b|^[A-Z][\w ]{2,30} (18|19)\d\d:|\b(18|19)\d\d:", re.I)
POLICY = re.compile(r"\b(insurance|policy|policies|proposal|unveils? (a |bold )?plan|plans? to overhaul|bill\b|legislation|lawmakers|budget|funding|grants?|tax|regulation|ruling|new (law|rules?)|age verification|appeal|lawsuit|sues|hearing|council|committee|deportations?)\b", re.I)
SPORTJ = re.compile(r"\b\d+-\d+ (win|victory|defeat|loss|draw|lead)\b|\bvictory over\b|\b(wickets?|batting|batsman|bowlers?|t20|odi|test match|innings|runs? chase|fixture|kick-?off|half-?time|goalkeeper|line-?up|hat-?trick|semi-?final|quarter-?final|title race|race weekend|week \d+|injury update|offseason|draft pick|roster)\b", re.I)

SOFT = re.compile(r"\b(reopens?|reopened|elimination game|playoff|through the years|polite|midterms?|carmakers?|model launch(es)?|neurosurgeons|"
                  r"budget cuts?|fear (the )?cost|honou?rs? (the )?first responders|free (flood )?clean-?up|clean-?up assistance|reporting rules|bombshell|"
                  r"what it means|here'?s what|raises concerns?|not a precursor|neighbou?r dispute|obstructions|ai tool news|marks \d+\w* birthday|"
                  # Nov 30 9:40 PM ET (live): local-feed soft news seen on the preview
                  r"names? (a |its )?(new |next |interim )?(police |fire )?chief|(new|next|interim) (police |fire )?chief|sworn in|permits?|"
                  r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twenty)[- ]years? (after|since|later|ago|on)|years after|marks \w+ years|vigil|"
                  r"honou?r(s|ed|ing)?|awards?|awarded|recogni[sz]ed|medal|ceremony|pays? off|mortgages?|foundation|donat(es|ed|ion|ions)|fundrais\w*|charity|gofundme|"
                  r"stormy stretch|looms?|quiet start|week ahead|weekend outlook|rain chances|cool(s|ing)? down|warm(s|ing)? up|"
                  r"distribut(es|ing|ed)|appliances|calls (grow|mount)|not guilty|acquitt\w*|(posts?|posted|record(s|ed)?) zero crimes?|zero crimes?|declared [\w-]*-?free|insurgency-free|risk is not raised|not raised after|no (added|increased|raised) risk|rates relief|no rates|relief for (impacted |affected )?businesses|"
                  r"remainder of (the )?season|rest of (the )?season|season-ending|knee injury|hamstring|acl|injured reserve|\bqb\b|day-to-day)\b", re.I)


# Dec 1 2026 (Matt t109u screenshot): "Open drought" / title drought in golf, tennis, NBA, NFL
# must not classify as Weather & fire.
_SPORT_WX = re.compile(
    r"\b(Australian Open|U\.?S\.? Open|French Open|Wimbledon|PGA|LPGA|Masters Tournament|"
    r"title drought|winless drought|scoring drought|championship drought|playoff drought|"
    r"goal drought|batting drought|Open drought|"
    r"\bNBA\b|\bNFL\b|\bMLB\b|\bNHL\b|\bMLS\b|Premier League|Champions League|"
    r"\bgolf\b|\btennis\b|\bplayoffs?\b)\b", re.I)

def _sports_drought(t):
    """True when 'drought' is a sports metaphor, not a weather drought."""
    if not t or not re.search(r"\bdrought\b", t, re.I):
        return False
    if re.search(r"\b(farm|crop|farmers?|reservoir|rainfall|water shortage|wildfire|"
                 r"California drought|hydrolog|aquifer|irrigation|famine)\b", t, re.I):
        return False
    return bool(_SPORT_WX.search(t) or re.search(r"\b(title|winless|scoring|championship|playoff|goal|batting)?\s*drought\b", t, re.I) and _SPORT_WX.search(t) or re.search(r"\bOpen drought\b", t, re.I))

def _wx_text(t):
    """Strip sports-metaphor 'drought' so weather classifiers do not fire."""
    if _sports_drought(t):
        return re.sub(r"\bdrought\b", " ", t, flags=re.I)
    return t

def _strong(t):
    t = re.sub(r"cardiac arrest|heart attack", " ", t, flags=re.I)
    t = _wx_text(t)
    return bool(HARD_EV.search(t)) or len({m.group(0).lower() for m in WEAK_EV.finditer(t)}) >= 2

import war_cue as _WAR
_WARW = re.compile(r"missile|airstrike|air strike|drone|shelling|troops|\bwar\b|invasion|militar|army|frontline|ceasefire|hezbollah|hamas|houthi|\bidf\b|navy|naval|blockade|boat strike|insurgen|militant|rebel|jihad|russian forces|ukrainian forces|forces attack|artillery|bombardment|warship|fighter jet", re.I)
def _cat_for(title, base):
    """Nov 30 10:20 PM ET: title rules first (a feed's default tag no longer labels a bear attack or a choking death as conflict).
    Dec 2 2026 (CD-27): official and beat politics/people feeds keep their tag when the title is not a more specific type."""
    if base == "ufo/uap": return base        # Dec 2 2026 (Matt t287u): a UFO / UAP beat feed keeps its tag ("storm", "drone" in a sighting headline)
    hit = _cat_title(title)
    if hit: return hit
    if base == "war/conflict" and not _WARW.search(title or ""): return ""
    return base or ""

def _cat_title(title):
    t = title
    try:   # Dec 3 2026 (Matt t442u): "Epidemic Sound" is not disease, "Attack on Titan" is not war, "kill ... character" is not crime
        import wire_qa_gate as _QG
        t = _QG.neutralize(t)
    except Exception:
        pass
    try:
        import wire_relevance as _WR
        if _WR.UAP_RX.search(t or ""): return "ufo/uap"   # Dec 2 2026 (Matt t287u): UFO / UAP stories from any feed land in the UFO / UAP type
    except Exception:
        pass
    if re.search(r"geomagnetic|solar flare|solar storm|coronal|radio blackout|space weather|\bCME\b|sunspot|solar wind", t, re.I):
        return "space weather"
    t = _wx_text(t)
    if re.search(r"\b(bear|shark|dog|cougar|mountain lion|alligator|crocodile|snake|bull|elephant|tiger|wolf|wolves)\b.{0,40}\b(attack\w*|maul\w*|bit(e|ten)|kill\w*)|\b(attack\w*|maul\w*|bitten|killed) by (a |an )?(bear|shark|dog|cougar|mountain lion|alligator|crocodile|snake)", t, re.I):
        return "natural disaster"
    if re.search(r"\b(pizza|food|sandwich|sweets?|candy|grapes?|sausage|hot dog|meal)\b.{0,30}\bkill(s|ed)?\b", t, re.I):
        return "natural disaster"
    if re.search(r"\bchok(e|ed|es|ing)\b|choking|drown(s|ed|ing)?\b|electrocut\w*|carbon monoxide", t, re.I) and not re.search(r"shooting|gunman|murder|stabb|strangl", t, re.I):
        return "natural disaster"
    if re.search(r"\b(hit|struck|mowed down|run over|ran over|hit and killed|struck and killed)\b.{0,40}\b(by (a |an )?(car|van|truck|bus|driver|vehicle|train))|\b(van|car|truck|bus|lorry) driver\b.{0,60}\b(hit|struck|killed)|hit-and-run|hit and run", t, re.I):
        return "wreck"
    if re.search(r"cyber|hack|ransomware|malware|data breach|phishing|vulnerabilit|zero-day|ddos|data leak", t, re.I): return "cyber"
    if re.search(r"outbreak|epidemic|pandemic|virus|disease|cholera|measles|mpox|ebola|bird flu|h5n1|dengue|infection|\bcases\b", t, re.I): return "disease"
    if re.search(r"earthquake|quake|tsunami|eruption|volcan|wildfire|bushfire|flood|storm|hurricane|typhoon|cyclone|tornado|blizzard|avalanche|landslide|heatwave|drought", t, re.I):
        return "natural disaster"
    # Matt t127u: War & conflict ALWAYS outranks Crime (e.g. "Russian forces attack
    # residential building in Zaporizhzhia, killing man..." is not a crime story).
    if _WAR.is_war(t) or re.search(r"missile|airstrike|air strike|drone strike|shelling|troops|\bwar\b|invasion|militar|army|frontline|ceasefire|hezbollah|hamas|houthi|\bidf\b", t, re.I):
        return "war/conflict"
    if re.search(r"\bcrash(es|ed)?\b|collision|derail|capsiz|\bsank\b|sinking|plane|helicopter|pile-?up|wreck|\bbus\b.*\b(killed|dead|injur)", t, re.I) and not re.search(r"shooting|gunman|murder|stabb", t, re.I):
        return "wreck"
    if re.search(r"\bbod(?:y|ies)\s+(?:was\s+|were\s+)?(?:recovered|found|discovered|pulled)|\b(?:another|unidentified)\s+bod(?:y|ies)|\bremains\s+(?:were\s+)?(?:found|discovered|recovered)|found dead|death remains (?:unresolved|unsolved)|suspicious death", t, re.I):
        return "crime"   # Dec 3 2026 (Matt t442u): Lady Bird Lake body story was #WorldAffairs
    if re.search(r"shooting|shot|gunman|murder|homicide|stabb|robber|carjack|arrest|charged|indicted|sentenced|convicted|police|cops|assault|kidnap|rape|manhunt|fugitive|arson|execution|jail|prison|court|killing|\bkill", t, re.I):
        return "crime"
    # Dec 2 2026 (CD-30): more crime wording, and es/pt/fr/de/it/nl/sv crime-desk terms (Mexico, LatAm, Europe)
    if re.search(r"slain|robbed|burglar|\btheft|stolen|standoff|fentanyl|handgun|firearm|machete|strangl|domestic violence|blackmail|extort|"
                 r"asesin|homicidio|homicídio|balacera|balead|ejecutad|feminicid|femminicid|secuestr|tiroteo|tiroteio|\brobo\b|asalt|assalto|"
                 r"detenid|polic[ií]a|meurtre|fusillade|poignard|braquage|interpell|\bmord(es|et|en)?\b|getötet|erstochen|erschossen|schüsse|"
                 r"messerangriff|überfall|festgenommen|vergewaltig|polizei|omicidio|uccis[oa]|accoltell|sparatoria|rapina|arrestat|carabinieri|"
                 r"moord|doodgeschoten|steekpartij|schietpartij|overval|aangehouden|politie|skjuten|skottlossning|knivhuggen|\brån\b|gripen|polisen", t, re.I):
        return "crime"
    if re.search(r"\bfires?\b|blaze|explosi|gas leak|chemical|spill|collapse", t, re.I): return "wreck" if re.search(r"explosi|collapse|spill|gas leak", t, re.I) else "natural disaster"
    # Dec 2 2026 (CD-27): official actions, briefings and named-figure moves from general desks.
    if re.search(r"executive order|presidential (?:memorandum|action|proclamation)|white house|"
                 r"prime minister|secretary of (?:state|defense|defence|the treasury|homeland)|"
                 r"attorney general|first lady|cabinet (?:secretary|minister|meeting)|"
                 r"state department|pentagon briefing|nato summit|signed into law|"
                 r"federal register|house speaker|majority leader", t, re.I):
        return "political"
    return ""

def _news_rank(t):
    m = re.search(r"\b(\d{2,5})\s+(?:people\s+)?(?:killed|dead|die|died|deaths)\b", t, re.I)
    if m and int(m.group(1)) >= 10: return 5
    if re.search(r"\b(dozens|scores|hundreds|thousands) (?:of people )?(?:killed|dead|feared dead)\b|massacre|mass shooting|terror attack", t, re.I): return 5
    if re.search(r"\b(killed|dead|deaths?|died)\b", t, re.I): return 4
    return 3

# ---- Dec 1 2026 (Matt t205u): Rank 7+ for hub stories, same strict bar as scanner.rank_cluster for media:
# a non-official story reaches 7 only with 3+ independent outlets AND crisis wording (scanner BOOST_RX) or a mass-casualty count;
# coverage of a past event (trial, anniversary) never promotes. 100+ dead (or "hundreds killed") with 3+ outlets -> 8.
_MASS_N = re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d{2,6})\s+(?:people\s+|civilians\s+|soldiers\s+|protesters\s+|migrants\s+|passengers\s+)?(?:were\s+|are\s+|have\s+been\s+)?(?:killed|dead|feared dead|died|deaths)\b", re.I)
_MASS_W = re.compile(r"\b(dozens|scores|hundreds|thousands) (?:of )?(?:people |civilians |soldiers |protesters |migrants |passengers )?(?:were |are |have been )?(?:killed|dead|feared dead)\b|massacre|mass casualt|mass shooting|terror(?:ist)? attack", re.I)
_RX = {}
def _scanner_rx():
    if "b" not in _RX:
        try:
            import scanner as _S
            _RX["b"], _RX["p"] = re.compile(_S.BOOST_RX, re.I), re.compile(_S.PAST_RX, re.I)
        except Exception:
            _RX["b"] = _RX["p"] = None
    return _RX["b"], _RX["p"]

def _dead_n(t):
    best = 0
    for m in _MASS_N.finditer(t or ""):
        try: best = max(best, int(m.group(1).replace(",", "")))
        except Exception: pass
    for m in re.finditer(r"\b(?:kill(?:s|ed|ing)?|death toll (?:rises |climbs |jumps )?(?:to|at|of)|claim(?:s|ed|ing)? (?:the )?lives of)\s+(?:at least\s+|more than\s+|over\s+|nearly\s+|some\s+)?(\d{1,3}(?:,\d{3})+|\d{2,6})\b(?!\s*(?:km|miles|years|%|percent|kg))", t or "", re.I):
        try: best = max(best, int(m.group(1).replace(",", "")))
        except Exception: pass
    for m in re.finditer(r"\b(?:leav(?:es|ing)|left)\s+(?:at least\s+|more than\s+|over\s+)?(\d{1,3}(?:,\d{3})+|\d{2,6})\s+(?:people\s+)?dead\b", t or "", re.I):
        try: best = max(best, int(m.group(1).replace(",", "")))
        except Exception: pass
    if re.search(r"\b(hundreds|thousands) (?:of )?(?:people |civilians )?(?:were |are |have been )?(?:killed|dead|feared dead)\b", t or "", re.I): best = max(best, 100)
    return best

HUB_AFTER = re.compile(r"\b(arrest(?:s|ed|ing)?|probe|investigat\w*|inquiry|charged|lawsuit|sues|vaccines?|testing|hearing|aftermath|survivors|memorial|rebuild\w*|reopen\w*|has killed|have (?:been )?killed|have died|so far|since|this year|deadliest outbreak)\b", re.I)
def promoted_rank(title, rank, n_outlets, official=False):
    """Rank for a non-official story confirmed by n_outlets independent outlets (never lowers a rank)."""
    rank = int(rank or 0)
    if official or n_outlets < 3: return rank
    t = title or ""
    boost, past = _scanner_rx()
    n = _dead_n(t)
    if not ((boost is not None and boost.search(t)) or n >= 10 or _MASS_W.search(t)): return rank
    if past is not None and past.search(t): return rank
    if HUB_AFTER.search(t): return rank   # follow-ups (arrests, probes, vaccines) and cumulative tolls are not new Rank 7+ events
    if n >= 100: return max(rank, 8)
    mass = n >= 10 or bool(_MASS_W.search(t))
    if not mass:   # scanner.rank_cluster: "ballistic missile", "stampede", "tsunami warning" wording alone is a 6, not a 7
        weak = re.compile(r"ballistic missile|stampede|tsunami warning", re.I)
        strong = boost is not None and any(not weak.fullmatch(m.group(0)) for m in boost.finditer(t))
        if not strong: return max(rank, 6)
    return max(rank, 7)

HIGH_CONSEQ_DZ = re.compile(r"ebola|marburg|bundibugyo|nipah|h5n1|h5n6|h7n9|avian influenza|bird flu|mers\b|plague|smallpox|novel (virus|pathogen|coronavirus)|mystery illness|unknown disease|anthrax", re.I)
def disease_rank(title):
    """Official health agencies (WHO, ECDC, CDC, WHO AFRO): PHEIC / pandemic -> 9, high-consequence pathogen outbreak -> 6."""
    t = title or ""
    if re.search(r"pandemic declared|declares? (a )?pandemic|\bPHEIC\b|public health emergency of international concern", t, re.I): return 9
    if HIGH_CONSEQ_DZ.search(t) and re.search(r"outbreak|cases?|deaths?|spread|confirmed|infection|disease outbreak news", t, re.I): return 6
    return None

def _reject(title, cat, rank, hosts, official, source_name=""):
    """None when the item may be published, else the reason."""
    try:
        import wire_block as WB
        if WB.story_blocked(title, [source_name] if source_name else None):
            return "blocked source"
    except Exception:
        pass
    try:
        import wire_relevance as WR
        why = WR.offtopic(title, cat, rank, hosts)
        if why: return why
    except Exception:
        pass
    try:
        import wire_timeline as WT
        if rank < 5 and WT._alert_minor(title): return "routine alert"
        row = {"title": title, "rank": rank, "n_items": 1, "category": cat, "links": json.dumps([{"url": "https://" + h + "/"} for h in hosts])}
        if WT._page_junk(row): return "page junk"
    except Exception:
        pass
    dedicated = (cat or "").lower() in ("obituary", "patent", "patents", "financial", "space weather",
                                        "spiritual/religious", "people", "ufo/uap", "political")
    strict_exempt = (cat or "").lower() in ("obituary", "patent", "patents", "financial", "space weather", "spiritual/religious", "people")   # CD-111 v2: political and ufo/uap beats go through the strict gate too
    if not official and not strict_exempt:
        # Dec 5 2026 (CD-111, Matt): off-topic stories and false category tags never publish; anything unsure does not publish
        try:
            import wire_strict as WSX
            import wire_timeline as WT2
            import wire_translate as WTRX
            if WSX.on() and WSX.is_english(title):      # non-English: judged at read time on its English translation
                ok, _k, why = WSX.verdict(title, "", WT2.cat_key(cat, title, False), rank or 0,
                                          [source_name] if source_name else [], list(hosts or []))
                if not ok:
                    return "strict gate: " + str(why)
        except Exception:
            pass
    if official or dedicated:
        # Dedicated beat feeds (patents, obituaries, finance, space weather, religion, UAP)
        # must be able to publish without a "threat word". Still drop obvious sports/celeb on finance.
        if dedicated and not official and SPORTJ.search(title) and (cat or "").lower() == "financial":
            if not re.search(r"\b(stock|share|bank|treasury|sanction|sec\b|fed\b|market|bond|inflation)\b", title, re.I):
                return "sports"
        return None
    if not official:
        if _sports_drought(title):
            return "sports"
        if HUBJUNK.search(title) and not re.search(r"\b(killed|dead|shooting|attack|explosion|crash|fire|flood|storm|earthquake|arrested)\b", title, re.I):
            return "finance/sports/entertainment/lifestyle"
        if SPORTJ.search(title): return "sports"
        if OBIT.search(title) and not VIOLENT.search(title): return "obituary"
        if POLICY.search(title) and not VIOLENT.search(title): return "policy/legal process"
        if FORECAST.search(title): return "forecast/feature/first-person"
        if SOFT.search(title): return "soft news (sport/politics/business/aftermath)"
        if not _strong(title): return "no threat in headline"
        if len(title) < 25 or len(title.split()) < 5: return "thin headline"
    return None

# ------------------------------------------------------------------ per-kind item builders -> candidate dicts
def _host(u):
    m = re.match(r"^https?://([^/]+)", u or "")
    h = (m.group(1) if m else "").lower()
    return h[4:] if h.startswith("www.") else h

NWS_KEEP_ADV = re.compile(r"Warning|Watch|Emergency|Statement", re.I)
def _c_nws(src, b):
    d = json.loads(b)
    out = []
    for f in d.get("features") or []:
        p = f.get("properties") or {}
        ev = p.get("event") or ""
        if not NWS_KEEP_ADV.search(ev) or re.search(r"^(Special Weather Statement|Marine Weather Statement|Hydrologic Outlook|Beach Hazards Statement|Rip Current Statement|Hurricane Local Statement|Tropical Cyclone Local Statement)$", ev):
            continue
        if re.search(r"^Test|Administrative|Child Abduction", ev):
            continue
        hl = p.get("headline") or ""
        if not hl: continue
        sev = (p.get("severity") or "").lower()
        rank = {"extreme": 7, "severe": 5, "moderate": 4, "minor": 2}.get(sev, 3)
        if re.search(r"\bWatch\b", ev): rank = min(rank, 6)      # Dec 4 2026 (t459u): a watch (possible) is never a rank 7 event; warnings keep 7
        lat = lon = None
        g = f.get("geometry") or {}
        try:
            if g.get("type") == "Polygon":
                pts = g["coordinates"][0]; lon = sum(x[0] for x in pts) / len(pts); lat = sum(x[1] for x in pts) / len(pts)
        except Exception: pass
        area = p.get("areaDesc") or ""
        office = p.get("senderName") or ""
        out.append({"key": "nws:" + (p.get("id") or f.get("id") or hl), "title": hl, "link": f.get("id") or p.get("@id") or "https://alerts.weather.gov/",
                    "pub": _when(p.get("sent") or p.get("effective")), "summary": _txt((p.get("description") or ""), 600),
                    "loc": area[:200], "lat": lat, "lon": lon, "rank": rank, "grp": "nws:%s|%s" % (ev, office)})
    return out

def _c_usgs(src, b):
    d = json.loads(b); out = []
    for f in d.get("features") or []:
        p = f.get("properties") or {}
        if (p.get("type") or "earthquake") not in ("earthquake", "volcanic eruption"): continue
        m = p.get("mag")
        if m is None or m < 2.5: continue
        c = (f.get("geometry") or {}).get("coordinates") or [None, None]
        rank = 8 if m >= 7.5 else 7 if m >= 6.5 else 6 if m >= 6 else 5 if m >= 5 else 3 if m >= 4 else 2
        pager = (p.get("alert") or "").lower()      # USGS PAGER impact level, same rule as scanner.rank_cluster
        if pager == "red": rank = max(rank, 8)
        elif pager == "orange": rank = max(rank, 7)
        elif pager == "yellow": rank = max(rank, 6)
        title = p.get("title") or ("M %.1f - %s" % (m, p.get("place") or ""))
        summ = "Magnitude %.1f earthquake, %s. Depth %s km. Source: USGS." % (m, p.get("place") or "location pending", round(c[2]) if len(c) > 2 and c[2] is not None else "n/a")
        if p.get("tsunami"): summ += " The USGS feed flags this event for tsunami evaluation."
        if pager: summ += " USGS PAGER alert level: %s." % pager
        out.append({"key": "usgs:" + str(f.get("id")) + ((":" + pager) if pager else ""), "title": title, "link": p.get("url") or "https://earthquake.usgs.gov/",
                    "pub": (p.get("time") or 0) / 1000.0 or None, "summary": summ, "loc": p.get("place") or "",
                    "lat": c[1], "lon": c[0], "rank": rank, "grp": "usgs:" + str(f.get("id"))})
    return out

def _c_gdacs(src, b):
    out = []
    for it in _rss_items(b):
        lvl = (it.get("alertlevel") or "").lower(); et = (it.get("eventtype") or "").upper()
        if et == "EQ" and lvl not in ("orange", "red"): continue     # USGS covers routine quakes
        if et == "WF" and lvl == "green": continue
        rank = {"red": 8, "orange": 7 if et in ("EQ", "TC") else 6}.get(lvl, 3)   # orange quake/cyclone: significant population exposure
        out.append({"key": "gdacs:" + (it.get("guid") or it.get("link") or it["title"]), "title": _txt(it["title"], 240), "link": it.get("link") or "https://www.gdacs.org/",
                    "pub": _when(it.get("pub")), "summary": _txt(it.get("desc"), 600), "loc": it.get("country") or "",
                    "lat": it.get("lat"), "lon": it.get("lon"), "rank": rank, "grp": None})
    return out

def _c_ukflood(src, b):
    d = json.loads(b); out = []
    for it in d.get("items") or []:
        sev = it.get("severityLevel")
        if sev not in (1, 2): continue
        area = it.get("description") or (it.get("floodArea") or {}).get("label") or ""
        kind = "Severe flood warning" if sev == 1 else "Flood warning"
        out.append({"key": "ukflood:%s|%s" % (it.get("floodAreaID"), it.get("timeRaised")), "title": "%s: %s (England)" % (kind, area),
                    "link": "https://check-for-flooding.service.gov.uk/target-area/%s" % it.get("floodAreaID"),
                    "pub": _when(it.get("timeRaised")), "summary": _txt(it.get("message") or "", 600) or ("%s in force for %s. Source: Environment Agency." % (kind, area)),
                    "loc": (area + ", England")[:200], "lat": None, "lon": None, "rank": 5 if sev == 1 else 4, "grp": "ukflood:%s" % it.get("floodAreaID")})
    return out

SEA_KEEP = re.compile(r"fire(?! alarm)|mvi|motor vehicle|rescue|hazmat|hazardous|gas leak|natural gas|explosion|collapse|shooting|stabbing|\bmci\b|multiple casualty", re.I)
SEA_DROP = re.compile(r"alarm|service response|elevator|rubbish|dumpster|bark|food on stove|trans to amr|aid response|medic response|standby|assist|investigate out of service|nurseline|single medic|low acuity|crisis|car fire w/exp|brush fire - minor", re.I)
def _c_seattle(src, b):
    from zoneinfo import ZoneInfo
    out = []
    for r in json.loads(b):
        ty = (r.get("type") or "").strip()
        if not ty or not SEA_KEEP.search(ty) or SEA_DROP.search(ty): continue
        addr = re.sub(r"^\d+\s+", "", (r.get("address") or "").strip())
        addr = re.sub(r"\s+", " ", addr).title()
        try:
            t = datetime.fromisoformat((r.get("datetime") or "")[:19]).replace(tzinfo=ZoneInfo("America/Los_Angeles")).timestamp()
        except Exception:
            t = None
        tyc = re.sub(r"^MVI - ", "", ty)
        title = "Seattle Fire Department responds to %s on %s, Seattle" % (tyc.lower() if tyc.isupper() else tyc[0].lower() + tyc[1:], addr or "a city street")
        try: lat, lon = float(r.get("latitude")), float(r.get("longitude"))
        except Exception: lat = lon = None
        out.append({"key": "seafire:" + str(r.get("incident_number") or (ty + str(r.get("datetime")))), "title": title,
                    "link": "https://web.seattle.gov/sfd/realtime911/", "pub": t,
                    "summary": "Seattle Fire Department real-time 911 dispatch: %s, %s. Incident %s." % (ty, addr or "Seattle", r.get("incident_number") or "n/a"),
                    "loc": (addr + ", Seattle, Washington") if addr else "Seattle, Washington", "lat": lat, "lon": lon, "rank": 3 if re.search(r"fire in|building|commercial|residential|hazmat|explosion|collapse|mci|multiple", ty, re.I) else 2, "grp": None})
    return out

# ---- Dec 2 2026 (CD-30, Matt pt239u): live police dispatch from official public open-data portals (Socrata, no key, no scraping).
# Only serious call types are kept (guns, shootings, stabbings, robberies, kidnappings, homicides); everything else (traffic stops,
# alarms, welfare checks, noise) stays off the Wire. Each item says it is an initial dispatch report, not a confirmed crime.
# Both portals publish local wall-clock times without a zone: converted with the US DST rule (no tzdata needed on the image).
def _us_local_ts(s, std_off_h):
    try:
        d = datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S")
    except Exception:
        return None
    y = d.year
    mar1 = datetime(y, 3, 1); dst_start = mar1 + timedelta(days=(6 - mar1.weekday()) % 7 + 7, hours=2)    # 2nd Sunday of March, 2 AM
    nov1 = datetime(y, 11, 1); dst_end = nov1 + timedelta(days=(6 - nov1.weekday()) % 7, hours=2)          # 1st Sunday of November, 2 AM
    off = std_off_h + (1 if dst_start <= d < dst_end else 0)
    return (d - timedelta(hours=off)).replace(tzinfo=timezone.utc).timestamp()

_SF_SERIOUS = re.compile(r"SHOOTING|SHOTS? FIRED|SHOT ?SPOTTER|PERSON W/GUN|PERSON W/KNIFE|W/WEAPON|AGG ASSAULT|ADW|ROBBERY|STRONGARM|"
                         r"CARJACK|STABB|HOMICIDE|KIDNAP|EXPLOSI|BOMB|HOSTAGE|BARRICAD", re.I)
_SF_WORDS = [(r"SHOOTING|SHOTS? FIRED|SHOT ?SPOTTER", "Shooting / shots fired"), (r"PERSON W/GUN", "Person with a gun"),
             (r"PERSON W/KNIFE", "Person with a knife"), (r"FIGHT W/WEAPON", "Fight with weapons"), (r"AGG ASSAULT|ADW", "Aggravated assault with a deadly weapon"),
             (r"STRONGARM", "Strong-arm robbery"), (r"ROBBERY", "Robbery"), (r"CARJACK", "Carjacking"), (r"STABB", "Stabbing"),
             (r"HOMICIDE", "Homicide"), (r"KIDNAP", "Kidnapping"), (r"EXPLOSI|BOMB", "Explosive / bomb threat"), (r"HOSTAGE|BARRICAD", "Barricaded suspect / hostage")]

def _c_sfpd(src, b):
    out = []
    for r in json.loads(b) or []:
        if not isinstance(r, dict) or r.get("sensitive_call") in (True, "true"): continue
        if (r.get("agency") or "Police") != "Police": continue
        ty = (r.get("call_type_final_desc") or r.get("call_type_original_desc") or "").strip()
        if not _SF_SERIOUS.search(ty): continue
        words = next((w for rx, w in _SF_WORDS if re.search(rx, ty, re.I)), ty.title())
        hood = (r.get("analysis_neighborhood") or "").strip()
        lat = lon = None
        pt = r.get("intersection_point") or {}
        try:
            lon, lat = float(pt["coordinates"][0]), float(pt["coordinates"][1])
            lat, lon = round(lat, 3), round(lon, 3)      # ~100 m: a neighborhood pin, not an exact address
        except Exception:
            lat = lon = None
        t = _us_local_ts(r.get("received_datetime"), -8)
        where = (hood + ", San Francisco") if hood else "San Francisco"
        title = "SFPD dispatch: %s reported in %s" % (words, where)
        out.append({"key": "sfpd:" + str(r.get("cad_number") or r.get("id") or title), "title": title,
                    "link": "https://data.sfgov.org/d/gnap-fj3t", "pub": t,
                    "summary": "San Francisco Police dispatched call (public open-data CAD feed, about 10 minutes behind): %s, priority %s%s. "
                               "Initial 911/dispatch report only, not a confirmed crime." % (ty, r.get("priority_final") or r.get("priority_original") or "n/a",
                                                                                          (", " + hood) if hood else ""),
                    "loc": where + ", CA", "lat": lat, "lon": lon, "rank": 3, "grp": None})
    return out

_DAL_SERIOUS = re.compile(r"gun ?fire|shoot|\bshot|robbery|hold ?up|stab|cutting|kidnap|abduct|homicide|murder|carjack|bomb|explos|hostage|barricad|officer (down|shot|needs)", re.I)
def _c_dallaspd(src, b):
    out = []
    for r in json.loads(b) or []:
        if not isinstance(r, dict): continue
        nat = (r.get("nature_of_call") or "").strip()
        if not _DAL_SERIOUS.search(nat): continue
        words = re.sub(r"^[0-9A-Z/\-]+\s*-\s*", "", nat).strip() or nat
        words = {"Random Gun Fire": "Random gunfire"}.get(words, words)
        d = (r.get("date") or "")[:10]; tm = (r.get("time") or "")[:8]
        t = _us_local_ts(d + "T" + tm, -6) if d and tm else None
        blk = " ".join(x for x in [(r.get("block") or "").strip(), (r.get("location") or "").strip()] if x)
        div = (r.get("division") or "").strip()
        title = "Dallas Police dispatch: %s reported%s" % (words, (" near " + blk) if blk else "") + (" (%s)" % div if div else "")
        out.append({"key": "dalpd:" + str(r.get("incident_number") or title), "title": title[:260],
                    "link": "https://www.dallasopendata.com/d/9fxf-t2tr", "pub": t,
                    "summary": "Dallas Police active call (public open-data feed): %s, priority %s, %s division, status %s. "
                               "Initial 911/dispatch report only, not a confirmed crime." % (nat, r.get("priority") or "n/a", div or "n/a", r.get("status") or "n/a"),
                    "loc": "Dallas, TX", "lat": None, "lon": None, "rank": 3, "grp": None})
    return out

def _c_rss(src, b):
    out = []
    for it in _rss_items(b):
        t = _txt(it["title"], 260)
        if not t: continue
        link = it.get("link") or ""
        out.append({"key": "rss:" + (link.split("?")[0] if link and "nhc.noaa" not in link and "gdacs" not in link else (it.get("guid") or t)),
                    "title": t, "link": link, "pub": _when(it.get("pub")), "summary": _txt(it.get("desc"), 500),
                    "loc": "", "lat": it.get("lat"), "lon": it.get("lon"), "rank": None, "grp": None})
    return out

def _clean_region(reg):
    try:
        import headline_gate as _HG
        return _HG.clean_region(reg)
    except Exception:
        return reg

def _quake_where(reg):
    try:
        import headline_gate as _HG
        return _HG.quake_where(reg) or ("near " + reg)
    except Exception:
        return "near " + reg

def _c_emsc(src, b):
    d = json.loads(b); out = []
    for f in d.get("features") or []:
        p = f.get("properties") or {}
        m = p.get("mag"); reg_raw = (p.get("flynn_region") or "").title(); reg = _clean_region(reg_raw)
        if m is None or m < 3.5: continue
        c = (f.get("geometry") or {}).get("coordinates") or [None, None]
        lat, lon = p.get("lat", c[1]), p.get("lon", c[0])
        if lat is not None and lon is not None and -170 < lon < -50 and 15 < lat < 72:
            continue                                   # North America: USGS reports these
        rank = 7 if m >= 6.5 else 6 if m >= 6 else 5 if m >= 5 else 3 if m >= 4 else 2
        uid = p.get("unid") or f.get("id")
        out.append({"key": "emsc:" + str(uid), "title": ("M%.1f earthquake %s" % (m, _quake_where(reg_raw))) if reg else ("M%.1f earthquake, location pending" % m),   # Dec 5 2026: never "M 3.9 - Panama" (thin) or a bare feed name
                    "link": "https://www.seismicportal.eu/eventdetails.html?unid=%s" % uid, "pub": _when(p.get("time")),
                    "summary": "Magnitude %.1f earthquake, %s, depth %s km. Source: EMSC (European-Mediterranean Seismological Centre)." % (m, reg or "location pending", p.get("depth")),
                    "loc": reg, "lat": lat, "lon": lon, "rank": rank, "grp": None})
    return out


def swpc_rank(msg):
    """NOAA scale level -> rank, mirroring scanner.rank_cluster (G/S/R 3 -> 5, 4 -> 7, 5 -> 9). Observed products (ALERT/SUMMARY)
    count in full; forecasts (WATCH/WARNING) are capped at 5."""
    m = msg or ""
    lvl = 0
    for g in re.findall(r"\b[GSR]([1-5])\b", m): lvl = max(lvl, int(g))
    k = re.search(r"K-index of (\d)", m)
    if k: lvl = max(lvl, {9: 5, 8: 4, 7: 3, 6: 2, 5: 1}.get(int(k.group(1)), 0))
    r = {0: 4, 1: 4, 2: 4, 3: 5, 4: 7, 5: 9}[lvl]
    if re.search(r"^\s*(WATCH|WARNING)\b", m, re.I | re.M) and not re.search(r"^\s*(ALERT|SUMMARY)\b", m, re.I | re.M):
        r = min(r, 5)
    return r

def _c_swpc(src, b):
    """NOAA SWPC alerts/notifications JSON (list of product dicts)."""
    d = json.loads(b)
    items = d if isinstance(d, list) else (d.get("notifications") or d.get("alerts") or [])
    now = time.time(); out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        msg = it.get("message") or it.get("message_body") or ""
        title = (msg.splitlines()[0] if msg else "") or it.get("product_id") or "SWPC alert"
        title = _txt(title, 240)
        if not title:
            continue
        ts = _when(it.get("issue_datetime") or it.get("issued") or "")
        if ts and now - ts > 5 * 86400:
            continue
        pid = it.get("product_id") or it.get("message_code") or title
        out.append({"key": "swpc:%s:%s" % (pid, it.get("issue_datetime") or ""), "title": title,
                    "link": "https://www.swpc.noaa.gov/", "pub": ts, "summary": _txt(msg, 600),
                    "loc": "Earth (global)", "lat": None, "lon": None, "rank": swpc_rank(msg or title), "grp": None})
    return out[:20]

def _c_eonet(src, b):
    """NASA EONET v3 open events JSON."""
    d = json.loads(b); out = []
    for ev in d.get("events") or []:
        title = ev.get("title") or ""
        if not title:
            continue
        geos = ev.get("geometry") or []
        geo0 = geos[-1] if geos else {}
        coords = geo0.get("coordinates") or [None, None]
        lon = coords[0] if len(coords) >= 2 else None
        lat = coords[1] if len(coords) >= 2 else None
        cats = ", ".join((c.get("title") or "") for c in (ev.get("categories") or []) if c)
        srcs = ev.get("sources") or []
        link = (srcs[0].get("url") if srcs and isinstance(srcs[0], dict) else None) or (
            "https://eonet.gsfc.nasa.gov/api/v3/events/" + str(ev.get("id") or ""))
        out.append({"key": "eonet:" + str(ev.get("id") or title), "title": _txt(title, 240), "link": link,
                    "pub": _when(geo0.get("date")), "summary": _txt(cats or title, 500),
                    "loc": "", "lat": lat, "lon": lon, "rank": 3, "grp": None})
    return out

def _c_kev(src, b):
    """CISA Known Exploited Vulnerabilities JSON — newest entries only (avoids ingesting the whole catalog)."""
    d = json.loads(b)
    vulns = list(d.get("vulnerabilities") or [])
    vulns.sort(key=lambda v: v.get("dateAdded") or "", reverse=True)
    cutoff = time.time() - 21 * 86400
    out = []
    for v in vulns[:15]:
        ts = _when(v.get("dateAdded"))
        if ts and ts < cutoff and len(out) >= 5:
            break
        cve = v.get("cveID") or ""
        name = v.get("vulnerabilityName") or v.get("product") or "Known exploited vulnerability"
        title = "CISA flags %s: %s" % (cve, name) if cve else name
        out.append({"key": "kev:" + (cve or title), "title": _txt(title, 240),
                    "link": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                    "pub": ts, "summary": _txt(v.get("shortDescription") or name, 500),
                    "loc": "", "lat": None, "lon": None, "rank": 3, "grp": None})
    return out

def tsunami_rank(cat):
    c = (cat or "").lower()
    if "warning" in c or "threat" in c: return 8          # same as scanner (tsunami warning/threat -> 8)
    if "advisory" in c or "watch" in c: return 6
    return 3

def _c_tsunami(src, b):
    """NOAA tsunami.gov Atom (NTWC PAAQ / PTWC PHEB): the bulletin category (Warning/Advisory/Watch/Threat/Information) sets the rank."""
    out = []
    for it in _rss_items(b):
        desc = it.get("desc") or ""
        cat = (re.search(r"Category:\s*(?:</strong>)?\s*([A-Za-z ]+)", desc) or [None, ""])[1].strip()
        mag = (re.search(r"Magnitude:\s*(?:</strong>)?\s*([\d.]+)", desc) or [None, ""])[1]
        region = " ".join((it.get("title") or "").split()).title()
        kind = ("Tsunami " + cat) if cat and cat.lower() not in ("information",) else "Tsunami information statement"
        title = "%s: %s%s" % (kind, region or "location pending", (" (M%s)" % mag) if mag else "")
        out.append({"key": "tsunami:" + (it.get("guid") or it.get("link") or title), "title": title[:240],
                    "link": it.get("link") or "https://www.tsunami.gov/", "pub": _when(it.get("pub")),
                    "summary": "%s issued by %s for %s. Source: NOAA tsunami.gov." % (kind, src.get("name") or "tsunami.gov", region or "the affected region"),
                    "loc": region, "lat": it.get("lat"), "lon": it.get("lon"), "rank": tsunami_rank(cat), "grp": None})
    return out

def _c_bsky(src, b):
    """Bluesky public profile RSS: items carry no <title>, only the post text in <description>. Title = the post's first sentence."""
    import xml.etree.ElementTree as ET
    out = []
    try:
        root = ET.fromstring(b)
    except ET.ParseError:
        return out
    for el in root.iter("item"):
        txt = " ".join(re.sub(r"https?://\S+", " ", el.findtext("description") or "").split())
        if not txt: continue
        txt = re.sub(r"^(BREAKING|JUST IN|NEW|UPDATE|URGENT|ALERT)\s*[:|\-]\s*", "", txt, flags=re.I)
        m = re.match(r"(.{25,240}?[.!?])(\s|$)", txt)
        title = (m.group(1) if m else txt[:240]).strip()
        link = (el.findtext("link") or "").strip()
        out.append({"key": "bsky:" + ((el.findtext("guid") or "").strip() or link or title), "title": title, "link": link,
                    "pub": _when(el.findtext("pubDate")), "summary": _txt(txt, 500) if len(txt) > len(title) + 20 else "",
                    "loc": "", "lat": None, "lon": None, "rank": None, "grp": None})
    return out

_KIND = {"bsky": _c_bsky, "tsunami": _c_tsunami, "emsc": _c_emsc, "nws": _c_nws, "usgs": _c_usgs, "gdacs": _c_gdacs, "ukflood": _c_ukflood,
         "seattle": _c_seattle, "rss": _c_rss, "swpc": _c_swpc, "eonet": _c_eonet, "kev": _c_kev, "sfpd": _c_sfpd, "dallaspd": _c_dallaspd}

# ------------------------------------------------------------------ dedupe tokens
_STOP = set("that this with from have after over were their about into than they them been said says will would could amid more most".split())
_GENERIC = set(("killed dead death deaths dies died shot shooting shootings police officer officers suspect suspects arrested arrest charged charges "
                "court crash crashes fire fires injured injuries woman women man men people person child children teen teens family county city "
                "state home house year years told report reports news update live video watch local near north south east west road highway "
                "authorities sheriff deputies investigation investigating found missing storm weather sentenced sentence prison jail years convicted guilty "
                "pleads plead player players cases case attack attacks attacked brutal vehicle vehicles causes caused large major chief former "
                "allegedly alleged accused victim victims officials official department community crews firefighters hospital hospitalized "
                "arrests charges teenager teenagers student students school identified identify fatal fatally deadly killing murder murders "
                "trial judge jury lawsuit business owner driver drivers motorcycle multiple several dozens hundreds thousands").split())
def _toks(t):
    return sorted({w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if len(w) >= 4 and w not in _STOP})

def _similar(a, b, near=False):
    """Same story from another outlet. near: both seen within 6 h, where two shared distinctive words are enough
    ("naked ... yelled ... GTA VI" from two stations)."""
    a, b = set(a), set(b)
    if not a or not b: return False
    s = len(a & b)
    if s >= 3 and s >= 0.6 * min(len(a), len(b)):
        return True
    ra, rb = a - _GENERIC, b - _GENERIC
    if not ra or not rb: return False
    r = len(ra & rb)
    if r >= 3 and r >= 0.4 * min(len(ra), len(rb)):
        return True
    if near and r >= 3 and r >= 0.3 * min(len(ra), len(rb)):   # Nov 30 10:20 PM ET: "judge halts Fort Hood ... execution" x "judge pauses Hasan's execution ... Fort Hood"
        return True
    return near and r >= 2 and r >= 0.4 * min(len(ra), len(rb)) and all(len(w) >= 5 for w in (ra & rb))

# ------------------------------------------------------------------ ingest one source
_BODY = {}
_SEEN = {"set": None}
# Dec 2 2026 (CD-30): at most SRC_CAP new stories from one source per poll (unseen items stay for the next poll), so a busy
# metro desk or a dispatch feed cannot drown the other categories and regions on the Wire. BN_HUB_SRC_CAP=0 turns it off.
SRC_CAP = int(os.environ.get("BN_HUB_SRC_CAP", "8") or 0)
# Dec 2 2026 (CD-35): keep most of each due-batch for frequent/critical feeds so a wave of
# country mini-feeds (every >= 600 s) cannot starve the existing catalog. BN_HUB_BATCH still
# defaults to 12 (Matt t140u: larger pools starved /api/wire_tl on the 1c-2g plan).
# BN_HUB_SLOW_SLOTS=0 restores the old "first 12 of the sorted due list" behaviour.
HUB_BATCH = int(os.environ.get("BN_HUB_BATCH", "24") or 24)   # Dec 6 2026 (CD-115): 12 -> 24; 1,086 feeds at 180-900 s need ~3 fetches/s, 12 per cycle gave ~0.5/s
HUB_SLOW_SLOTS = int(os.environ.get("BN_HUB_SLOW_SLOTS", "4") or 0)
_CRIT_IDS = {"nws", "usgs", "emsc", "tsunami", "seattlefire", "swpc_alerts"}

def select_due_batch(due, next_map, batch=None, slow_slots=None):
    """Critical first, then the most overdue; at most `slow_slots` of a large due list may be every>=600."""
    batch = HUB_BATCH if batch is None else batch
    slow_slots = HUB_SLOW_SLOTS if slow_slots is None else slow_slots
    due = sorted(due, key=lambda s: (0 if s["id"] in _CRIT_IDS else 1, next_map.get(s["id"], 0), s["id"]))
    if not due:
        return []
    if not slow_slots or len(due) <= batch:
        return due[:batch]
    fast, slow = [], []
    for s in due:
        if s["id"] in _CRIT_IDS or int(s.get("every") or 0) < 600:
            fast.append(s)
        else:
            slow.append(s)
    out = fast[:max(0, batch - slow_slots)] + slow[:slow_slots]
    if len(out) < batch:
        taken = {s["id"] for s in out}
        for s in due:
            if s["id"] not in taken:
                out.append(s)
            if len(out) >= batch:
                break
    return out[:batch]

# Dec 6 2026 (CD-115, Matt-approved volume plan step 1): row-by-row SELECTs of big tables release and re-take the GIL once per row
# (sqlite3_step). On the busy 1-core web node (15+ threads) each re-take waits ~5 ms, so loading hub_seen (~100k+ keys) row by row
# took 15-20 min after every web boot (cpu_prof: bn-wire-hub parked in _seen_set at 2% CPU) and the hub published nothing meanwhile.
# _rows1 returns the same rows from ONE sqlite step (json_group_array), so the GIL is taken once. Kill switch: BN_HUB_FAST_ROWS=0.
def _rows1(c, inner_sql, ncols, params=()):
    """Rows of `inner_sql` (columns aliased c0..c{ncols-1}) as a list of tuples, fetched in a single sqlite step."""
    if os.environ.get("BN_HUB_FAST_ROWS", "1") != "0":
        try:
            cols = ",".join("c%d" % i for i in range(ncols))
            r = c.execute("SELECT json_group_array(json_array(%s)) FROM (%s)" % (cols, inner_sql), params).fetchone()
            return [tuple(x) for x in json.loads(r[0] if r and r[0] else "[]")]
        except (sqlite3.Error, ValueError):
            pass
    return [tuple(x) for x in c.execute(inner_sql, params).fetchall()]

def _seen_set(c):
    if _SEEN["set"] is None:
        _SEEN["set"] = {r[0] for r in _rows1(c, "SELECT k AS c0 FROM hub_seen", 1)}
    return _SEEN["set"]

def _ingest_source(src, c, now, recent, res):
    """Parse + filter one fetched source. Returns (n_parsed, n_accepted, n_merged). Writes hub_seen/hub_queue/hub_src rows on c."""
    try:
        import wire_block as WB
        if WB.source_blocked(src.get("name") or src.get("id") or ""):
            return 0, 0, 0
    except Exception:
        pass
    row = c.execute("SELECT first_done FROM hub_src WHERE id=?", (src["id"],)).fetchone()
    first_done = row[0] if row else 0
    code, b, etag2, lm2 = res
    if code == 304:
        c.execute("UPDATE hub_src SET ok_at=? WHERE id=?", (now, src["id"]))
        return 0, 0, 0
    hsh = hashlib.sha1(b).hexdigest()
    if _BODY.get(src["id"]) == hsh:                    # unchanged body (feeds without ETag): nothing new, skip the parse
        c.execute("UPDATE hub_src SET ok_at=? WHERE id=?", (now, src["id"]))
        return 0, 0, 0
    _BODY[src["id"]] = hsh
    cands = _KIND[src["kind"]](src, b)
    acc = mer = 0
    empty_hub = ST.get("empty_hub")
    seen = _seen_set(c)
    cap = SRC_CAP
    for it in cands:
        k = it["key"][:400]
        if k in seen:
            continue
        if cap and acc >= cap:                         # CD-30: one busy feed never floods the queue; the rest wait for its next poll
            _BODY.pop(src["id"], None); _rej("per-source cap (next poll)"); break
        seen.add(k)
        c.execute("INSERT OR IGNORE INTO hub_seen(k, at) VALUES (?,?)", (k, now))
        pub = it.get("pub")
        if not first_done and pub is None:
            continue                                   # first poll of an undated feed: baseline only
        age = now - pub if pub else 0
        if pub and (age > (FIRST_AGE_S if empty_hub else MAX_AGE_S) or age < -3600):
            _rej("too old"); continue
        title = it["title"].strip()
        try:
            import headline_quality as _HQ
            title2, why = _HQ.apply(title, it.get("summary") or "")
            if title2 is None:
                _rej(why or "caption headline"); continue
            title = title2
        except Exception:
            pass
        official = bool(src["official"])
        rank = it["rank"] if it.get("rank") is not None else _news_rank(title)
        if it.get("rank") is None and official and (src.get("cat") or "") == "disease":
            rank = max(rank, disease_rank(title) or 0)
        cat = _cat_for(title, src["cat"]) if not official or not src["cat"] else src["cat"]
        if src["kind"] == "seattle": cat = "crime" if re.search(r"shooting|stabbing", title, re.I) else ("wreck" if re.search(r"motor vehicle|mvi", title, re.I) else "natural disaster" if re.search(r"fire", title, re.I) else "")
        host = _host(it.get("link")) or _host(src["url"])
        if (src.get("cat") or "") == "ufo/uap" and not official and src.get("pure") != 2:
            try:
                import wire_relevance as _WR
                if not _WR.UAP_RX.search(title):          # mixed science / news / paranormal feed: only the UFO / UAP stories
                    _rej("not UFO/UAP (mixed feed)"); continue
            except Exception:
                pass
        why = _reject(title, cat, rank, [host, _host(src["url"])], official, src.get("name") or "")
        if why:
            _rej(why); continue
        try:   # Dec 4 2026 (Matt t527u/t528u): wire-service press releases and promo copy never enter the Wire (official recalls / agency releases pass)
            import wire_block as _WBp
            if _WBp.press_release_reason(title, it.get("summary") or "", [src.get("name") or ""], [{"u": it.get("link") or ""}]):
                _rej("press release"); continue
        except Exception:
            pass
        if _clerical_item(title, it.get("summary") or ""):
            _rej("clerical junk"); continue
        toks = _toks(title)
        # repeats: same NWS event+office (3 h) or same story from another outlet (12 h) -> extra source on the first story
        hit = None
        for r in recent:
            if it.get("grp") and r["grp"] == it["grp"] and now - r["at"] < 3 * 3600:
                hit = r; break
            if not it.get("grp") and not r["grp"] and now - r["at"] < 12 * 3600 and _similar(toks, r["toks"], now - r["at"] < 6 * 3600):
                hit = r; break
        if hit and hit.get("mac"):
            _rej("already on the Wire (Mac row)"); continue   # the Mac pipeline already has this story: never a duplicate
        if hit:
            _merge(c, hit, src, it, host); mer += 1; continue
        cid = "h-" + hashlib.sha1(k.encode()).hexdigest()[:14]
        row = {"cluster_id": cid, "title": title[:300], "category": cat, "location": (it.get("loc") or "")[:200] or None,
               "lat": it.get("lat"), "lon": it.get("lon"), "event_time": _iso(pub) if pub else None,
               "links": [{"source": src["name"], "url": it.get("link") or src["url"]}], "families": [host or src["name"]],
               "brief": ("WHAT: " + it["summary"]) if it.get("summary") and len(it["summary"]) > 30 else None,
               "rank": int(rank), "confidence": "High" if official else "Low", "src": src["id"]}
        c.execute("INSERT OR IGNORE INTO hub_queue(cid, at, rank, row) VALUES (?,?,?,?)", (cid, now, int(rank), json.dumps(row)))
        rr = {"cid": cid, "at": now, "toks": toks, "hosts": [host], "grp": it.get("grp")}
        recent.append(rr)
        c.execute("INSERT OR REPLACE INTO hub_recent(cid, at, toks, hosts, grp) VALUES (?,?,?,?,?)", (cid, now, json.dumps(toks), json.dumps([host]), it.get("grp")))
        acc += 1
    c.execute("INSERT OR REPLACE INTO hub_src(id, etag, lm, ok_at, first_done) VALUES (?,?,?,?,1)", (src["id"], etag2, lm2, now))
    return len(cands), acc, mer

_GOVINFO_META = re.compile(
    r"Content Files\s+PDF\s+XML\s+TEXT|Descriptive Metadata\s+\(MODS\)|Preservation Metadata\s+\(PREMIS\)",
    re.I)
_FR_CLERICAL = re.compile(
    r"\bNotice of Meeting\b|\bNotice of Request Under Blanket Authorization\b",
    re.I)

def _clerical_item(title, summary=""):
    """GovInfo bill metadata dumps and routine FR meeting/blanket-authorization notices (Matt t140u)."""
    title = title or ""; summary = summary or ""
    if _GOVINFO_META.search(title) or _GOVINFO_META.search(summary):
        return True
    if _FR_CLERICAL.search(title):
        return True
    return False

def _rej(why):
    ST["rejected"][why] = ST["rejected"].get(why, 0) + 1

def _merge(c, hit, src, it, host):
    """Add a second outlet as a source link of the story it repeats (queued or already published). Never a new story.
    Dec 1 2026 (Matt t205u): an official update with a higher rank (PAGER, tsunami category) raises the story's rank, and a
    third independent outlet can promote a crisis / mass-casualty story to Rank 7-8 (promoted_rank)."""
    try:
        import wire_block as WB
        if WB.source_blocked(src.get("name") or "") or WB.title_blocked(it.get("title") or ""):
            return
    except Exception:
        pass
    up = int(it.get("rank") or 0) if (src.get("official") and it.get("rank") is not None) else 0
    if host in hit["hosts"] and not up:
        return
    new_host = host not in hit["hosts"]
    if new_host: hit["hosts"].append(host)
    link = {"source": src["name"], "url": it.get("link") or src["url"]}
    q = c.execute("SELECT row FROM hub_queue WHERE cid=?", (hit["cid"],)).fetchone()
    if q:
        row = json.loads(q[0])
        if new_host:
            row["links"].append(link); row["families"].append(host)
            if row.get("confidence") == "Low": row["confidence"] = "Medium"
        rk = max(int(row.get("rank") or 0), up)
        rk = promoted_rank(row.get("title") or "", rk, len(set(row["families"])), row.get("confidence") == "High")
        row["rank"] = rk
        c.execute("UPDATE hub_queue SET row=?, rank=? WHERE cid=?", (json.dumps(row), rk, hit["cid"]))
    else:
        r = c.execute("SELECT links, families, n_items, confidence, rank, title, high_at FROM clusters WHERE cluster_id=?", (hit["cid"],)).fetchone()
        if r:
            links = json.loads(r[0] or "[]")[:9] + ([link] if new_host else []); fams = json.loads(r[1] or "[]") + ([host] if new_host else [])
            conf = "Medium" if (r[3] or "") == "Low" and new_host else r[3]
            rk = max(int(r[4] or 0), up)
            rk = promoted_rank(r[5] or "", rk, len(set(fams)), (r[3] or "") == "High")
            hi = r[6] or (_iso(time.time()) if rk >= 7 else None)
            c.execute("UPDATE clusters SET links=?, families=?, n_items=?, n_families=?, eff_families=?, confidence=?, rank=?, score=?, high_at=? WHERE cluster_id=?",
                      (json.dumps(links), json.dumps(fams), int(r[2] or 1) + (1 if new_host else 0), len(set(fams)), len(set(fams)), conf, rk, rk * 10, hi, hit["cid"]))
    c.execute("UPDATE hub_recent SET hosts=? WHERE cid=?", (json.dumps(hit["hosts"]), hit["cid"]))
    ST["merged"] += 1

# ------------------------------------------------------------------ Mac rows (read-only) for cross-pipeline dedupe
_MAC = {"at": 0.0, "rows": []}
def _mac_recent(now):
    """Recent Mac-pipeline Wire rows from blackout.db (read-only), refreshed every 5 min: a hub item that repeats one is skipped."""
    if os.environ.get("BN_WIRE_HUB_MACDEDUPE", "1") == "0" or os.path.abspath(MAC_DB) == os.path.abspath(DB):
        return []
    if now - _MAC["at"] < 300:
        return _MAC["rows"]
    rows = []
    try:
        if os.path.exists(MAC_DB):
            k = sqlite3.connect(f"file:{MAC_DB}?mode=ro", uri=True, timeout=5)
            try:
                for cid, title, fs in _rows1(k, "SELECT cluster_id AS c0, title AS c1, first_seen AS c2 FROM clusters WHERE watchlist IN (0,1) AND first_seen >= ? "
                                                "ORDER BY first_seen DESC LIMIT 5000", 3, (_iso(now - 12 * 3600),)):
                    try: at = datetime.fromisoformat(str(fs).replace("Z", "+00:00")).timestamp()
                    except Exception: at = now
                    rows.append({"cid": cid, "at": at, "toks": _toks(title), "hosts": [], "grp": None, "mac": True})
            finally:
                k.close()
    except sqlite3.Error:
        return _MAC["rows"]
    _MAC["at"], _MAC["rows"] = now, rows
    return rows

# ------------------------------------------------------------------ cycle + publisher
_NEXT = {}
def ingest_cycle(now=None, sources=None):
    import wire_hub_sources as WS
    now = now or time.time()
    if not _NEXT:                                      # first cycle after a boot: spread the sources over 2 minutes (0.1-CPU instance)
        import random
        # Dec 1 2026: do not fire all official feeds at once on boot (750-source catalog).
        _CRIT = {"nws", "usgs", "emsc", "tsunami", "seattlefire", "swpc_alerts"}
        for s in (sources or WS.S):
            if s["id"] in _CRIT:
                _NEXT[s["id"]] = now + random.uniform(0, 10)
            elif s.get("official"):
                _NEXT[s["id"]] = now + random.uniform(0, min(90, max(15, s["every"])))
            else:
                _NEXT[s["id"]] = now + random.uniform(0, min(180, s["every"]))
    due = [s for s in (sources or WS.S) if _NEXT.get(s["id"], 0) <= now]
    if not due:
        return None
    # Dec 1 2026 (Matt pt157u): critical feeds first, then the most overdue.
    # Dec 2 2026 (CD-35): cap how many long-interval country feeds ride in each batch.
    srcs = select_due_batch(due, _NEXT)
    for s in srcs:
        _NEXT[s["id"]] = now + s["every"]
    # fetch in parallel (network), parse + write serially (one sqlite writer)
    fetched = {}
    def fetch_only(s):
        c = sqlite3.connect(DB, timeout=2)
        try:
            try: c.execute("PRAGMA busy_timeout=2000")
            except sqlite3.Error: pass
            row = c.execute("SELECT etag, lm FROM hub_src WHERE id=?", (s["id"],)).fetchone()
        finally:
            c.close()
        try:
            return s, _fetch(s, *(row or (None, None))), None
        except Exception as ex:
            return s, None, ex
        finally:
            ST["ing"]["done"] = ST["ing"].get("done", 0) + 1
            _scan_note_fetch(s, ST["ing"]["done"], ST["ing"]["total"])
    ST["ing"] = {"running": True, "done": 0, "total": len(srcs)}
    _scan_set(phase="fetch", beat=_src_beat(srcs[0]) if srcs else "seismic",
              text=_beat_text(_src_beat(srcs[0]) if srcs else "seismic", True),
              done=0, total=len(srcs), p=0.10)
    t_f = time.time()
    with ThreadPoolExecutor(max(1, int(os.environ.get("BN_HUB_FETCH_WORKERS", "6") or 6))) as ex:   # CD-115: 3 -> 6 (network wait, not CPU)
        for s, res, err in ex.map(fetch_only, srcs):
            fetched[s["id"]] = (s, res, err)
    ST["fetch_s"] = round(time.time() - t_f, 1)
    ST["ing"]["running"] = False
    _scan_set(phase="parse", text="Cross-checking & deduplicating signals", p=0.50,
              done=0, total=max(1, len(fetched)))
    c = _db()
    ok = bad = parsed = accepted = 0
    try:
        ST["empty_hub"] = (len(_SEEN["set"]) if _SEEN["set"] is not None else c.execute("SELECT COUNT(*) FROM hub_seen").fetchone()[0]) == 0
        recent = []
        for cid, at, toks, hosts, grp in _rows1(c, "SELECT cid AS c0, at AS c1, toks AS c2, hosts AS c3, grp AS c4 FROM hub_recent WHERE at > ?", 5, (now - 12 * 3600,)):
            recent.append({"cid": cid, "at": at, "toks": json.loads(toks or "[]"), "hosts": json.loads(hosts or "[]"), "grp": grp})
        recent += _mac_recent(now)
        t_parse = time.time()
        parsed_i = 0
        # parse in beat order so the bar walks real work types, not a random source list
        _beat_rank = {k: i for i, k in enumerate(_BEAT_IDS)}
        items = sorted(fetched.items(), key=lambda kv: (_beat_rank.get(_src_beat(kv[1][0]), 9), kv[0]))
        n_items = max(1, len(items))
        for sid, (s, res, err) in items:
            parsed_i += 1
            frac = parsed_i / n_items
            if frac < 0.45:
                _scan_set(phase="parse", beat=_src_beat(s), text="Cross-checking & deduplicating signals",
                          p=0.50 + 0.10 * frac, done=parsed_i, total=n_items)
            elif frac < 0.80:
                _scan_set(phase="score", beat=_src_beat(s), text="Scoring threat severity",
                          p=0.60 + 0.10 * frac, done=parsed_i, total=n_items)
            else:
                _scan_set(phase="places", beat=_src_beat(s), text="Extracting city/state locations",
                          p=0.70 + 0.12 * frac, done=parsed_i, total=n_items)
            st = ST["src"].setdefault(sid, {"ok": 0, "err": 0, "acc": 0, "last_err": None, "last_ok": None, "name": s["name"]})
            if err is not None:
                bad += 1; st["err"] += 1; st["last_err"] = ("%s: %s" % (type(err).__name__, err))[:140]; continue
            try:
                with c:                                 # one short write transaction per source: the release thread never waits long
                    n, a, m = _ingest_source(s, c, now, recent, res)
                ok += 1; st["ok"] += 1; st["acc"] += a; st["last_ok"] = now; st["last_err"] = None; parsed += n; accepted += a
            except Exception as ex2:
                _SEEN["set"] = None                     # keys added in memory by the rolled-back source are re-read next time
                bad += 1; st["err"] += 1; st["last_err"] = ("parse %s: %s" % (type(ex2).__name__, ex2))[:140]
            time.sleep(0.03)                            # let the web threads breathe on the 1c-2g instance
        ST["parse_s"] = round(time.time() - t_parse, 1)
        with c:
            c.execute("INSERT INTO scans(started, finished, trigger, fetched, new_items, ok_sources, failed_sources, error) VALUES (?,?,?,?,?,?,?,?)",
                      (_iso(now), _iso(time.time()), "hub", parsed, accepted, ok, bad, None))
            c.execute("DELETE FROM hub_seen WHERE at < ?", (now - 4 * 86400,))
            c.execute("DELETE FROM hub_recent WHERE at < ?", (now - 24 * 3600,))
            c.execute("DELETE FROM scans WHERE trigger='hub' AND id < (SELECT MAX(id) - 3000 FROM scans)")
        if now - ST.get("hq_sweep_at", 0) >= 600:
            try:
                import headline_quality as _HQ
                n = _HQ.sweep_clusters(c)
                ST["hq_sweep_at"] = now
                ST["hq_swept"] = len(n)
                if n:
                    try:
                        import wire_timeline as _WT
                        _WT._reset_caches()
                    except Exception:
                        pass
            except Exception as ex:
                ST["hq_sweep_err"] = ("%s: %s" % (type(ex).__name__, ex))[:140]
    finally:
        c.close()
    if ok:
        ST["last_ingest"] = time.time()
    ST["accepted"] += accepted
    _scan_set(phase="watch", text=_beat_text(_next_due_beat(time.time()) or "seismic", False),
              p=0.82, done=ST.get("ing", {}).get("total") or 0, total=ST.get("ing", {}).get("total") or 0)
    return {"sources": len(srcs), "ok": ok, "bad": bad, "parsed": parsed, "accepted": accepted}

def _interval(q):
    return 29 if q <= 2 else 25 if q <= 8 else 20 if q <= 25 else 14 if q <= 60 else 8      # Nov 30 8:50 PM ET: ~2/min target (Matt)


# Dec 1 2026 (Matt t105u): the /wire pill bar reports the REAL hub scan beat/phase (no source counts
# or URLs) and never parks at 5%. Beats follow the work actually running, or the next due beat while
# the 15 s cycle waits for the next due feeds.
_BEAT_IDS = ("seismic", "crime", "conflict", "cyber")
_BEAT_ACTIVE = {
    "seismic": "Sweeping seismic & weather feeds",
    "crime": "Scanning regional crime & emergency wires",
    "conflict": "Checking conflict & geopolitical wires",
    "cyber": "Scanning cyber & infrastructure advisories",
}
_BEAT_WATCH = {
    "seismic": "Monitoring seismic & weather feeds",
    "crime": "Monitoring regional crime & emergency wires",
    "conflict": "Monitoring conflict & geopolitical wires",
    "cyber": "Monitoring cyber & infrastructure advisories",
}

def _src_beat(s):
    kind = (s.get("kind") or "") if s else ""
    cat = (s.get("cat") or "") if s else ""
    blob = " ".join([(s or {}).get("name") or "", (s or {}).get("id") or "", cat, kind]).lower()
    if kind in ("usgs", "nws", "gdacs", "ukflood", "emsc", "swpc", "eonet") or cat in ("natural disaster", "weather", "space weather") or any(
        x in blob for x in ("weather", "earthquake", "tsunami", "nhc", "flood", "seismic", "rfs", "volcano")
    ):
        return "seismic"
    if kind == "seattle" or cat in ("crime",) or "fire" in blob or "police" in blob or "emergency" in blob:
        return "crime"
    if kind == "kev" or cat == "cyber" or "cisa" in blob or "infra" in blob or "advisory" in blob:
        return "cyber"
    if cat == "disease" or "who.int" in blob or "health" in blob:
        return "crime"
    return "conflict"

def _beat_text(beat, active):
    table = _BEAT_ACTIVE if active else _BEAT_WATCH
    return table.get(beat) or table["seismic"]

def _scan_set(**kw):
    sc = ST.setdefault("scan", {})
    sc.update(kw)
    sc["t"] = time.time()

def _scan_note_fetch(s, done, total):
    total = max(1, int(total or 1))
    done = max(0, int(done or 0))
    beat = _src_beat(s)
    _scan_set(phase="fetch", beat=beat, text=_beat_text(beat, True),
              done=done, total=total, p=0.10 + 0.40 * min(1.0, done / total))

def _next_due_beat(now):
    try:
        import wire_hub_sources as WS
        srcs = {s["id"]: s for s in WS.S}
    except Exception:
        srcs = {}
    due = []
    for sid, when in list(_NEXT.items()):
        s = srcs.get(sid)
        if s is not None:
            due.append((when, _src_beat(s)))
    if not due:
        return None
    due.sort()
    return due[0][1]

def _pipe_scan_progress(now):
    """Idle/scan progress from the real ingest cycle (never returns 5%)."""
    sc = ST.get("scan") or {}
    ing = ST.get("ing") or {}
    active_phase = sc.get("phase") if (ing.get("running") or sc.get("phase") in ("fetch", "parse", "places", "dedup", "score")) else None
    if active_phase:
        p = sc.get("p")
        if p is None:
            tot = max(1, int(ing.get("total") or sc.get("total") or 1))
            p = 0.10 + 0.40 * min(1.0, float(ing.get("done") or 0) / tot)
        p = min(0.90, max(0.10, float(p)))
        text = sc.get("text") or _beat_text(sc.get("beat") or "seismic", True)
        return {"p": p, "p_next": min(0.92, p + 0.05), "eta_s": 1.0, "text": text, "stage": active_phase}
    t0 = ST.get("cycle_t0") or ST.get("last_ingest") or ST.get("started") or now
    due = ST.get("cycle_due") or (t0 + CYCLE_S)
    span = max(8.0, due - t0)
    # After the due time, sit in the high 80s until the next cycle starts (still moving slowly via p_next).
    if now >= due:
        p = 0.82
        p_next = 0.86
        beat = _next_due_beat(now) or "seismic"
        return {"p": p, "p_next": p_next, "eta_s": 1.2, "text": _beat_text(beat, False), "stage": "scan"}
    frac = max(0.0, min(0.99, (now - t0) / span))
    p = 0.10 + 0.72 * frac
    idx = min(len(_BEAT_IDS) - 1, int(frac * len(_BEAT_IDS)))
    beat = _next_due_beat(now) or _BEAT_IDS[idx]
    p_next = 0.10 + 0.72 * min(0.99, (now + 1.0 - t0) / span)
    return {"p": p, "p_next": min(0.90, p_next), "eta_s": 1.0, "text": _beat_text(beat, False), "stage": "scan"}

# Nov 30 2026 10:25 PM ET (Matt pt83u): the Wire's progress bar shows this publisher's REAL state for the next story. Each stage below is
# the actual work running at that moment (pick from the queue, re-check the publish gate + duplicates, classify, insert); nothing is
# simulated. The release pace (_interval) spaces the stages out; PIPE is what /api/wire_tl/pipe returns.
PIPE = {"stage": "idle", "cid": None, "t0": 0.0, "due": 0.0, "cat": "", "n_src": 0, "src": "", "checked": 0, "note": "",
        "seq": 0, "last_id": None, "last_at": 0.0, "last_cat": "", "dropped": 0}
VERIFY_AT, STAGE_AT, MIN_CYCLE_S, DWELL_S = 0.34, 0.68, 7.5, 2.4   # every stage stays on screen >= 2.4 s (page polls every 1.2 s)
_CATLAB = {"war/conflict": "Conflict", "natural disaster": "Hazard", "crime": "Crime", "wreck": "Crash", "cyber": "Cyber", "disease": "Health"}

def _pipe_label(cat, title):
    try:
        import wire_timeline as WT
        k = WT.cat_key(cat, title, False)
        for kk, lab, _c in WT.CATS:
            if kk == k: return lab
    except Exception:
        pass
    return _CATLAB.get(cat, "Threat")

def _published_recent(c, now, cid):
    out = []
    for pc, title in c.execute("SELECT cluster_id, title FROM clusters WHERE cluster_id LIKE 'h-%' AND first_seen >= ?", (_iso(now - 12 * 3600),)):
        if pc != cid: out.append(_toks(title))
    return out

def _verify(c, now, cid, row):
    """Release-time re-check (real): the publish gate with the current filters, then duplicates against published hub + Mac rows."""
    hosts = [h for h in (_host(l.get("url")) for l in row.get("links") or []) if h][:3] or ["example.com"]
    official = row.get("confidence") == "High"
    why = None if official else _reject(row["title"], row.get("category") or "", int(row.get("rank") or 3), hosts, official,
                                    next(((l or {}).get("source") for l in row.get("links") or [] if (l or {}).get("source")), "") or "")
    if not why and not official:   # Dec 4 2026 (Matt t527u/t528u): queued press releases are dropped at release time too
        try:
            import wire_block as _WBp
            if _WBp.press_release_reason(row["title"], row.get("brief") or "", [(l or {}).get("source") or "" for l in row.get("links") or []], row.get("links") or []):
                why = "press release"
        except Exception:
            pass
    toks = _toks(row["title"])
    pub = _published_recent(c, now, cid); mac = _mac_recent(now)
    if not why and not official:
        if any(_similar(toks, t, True) for t in pub): why = "duplicate of a published story"
        elif any(_similar(toks, m["toks"], now - m["at"] < 6 * 3600) for m in mac): why = "already on the Wire (Mac row)"
    return why, len(pub) + len(mac), len(set(hosts))

def _insert_cluster(c, cid, row, now):
    """Publish one verified hub row into clusters (the shared tail of the staged lane and the rank 7+ fast lane)."""
    ts = _iso(now)
    row["event_time"] = ts      # Nov 30 10:25 PM ET (Matt pt83u): dated by its Wire publish time so it drops in at the top at 100%
    g = _place_for(row)
    if g:
        row["location"] = g["label"] or row.get("location")
        if row.get("lat") is None and g.get("lat") is not None: row["lat"], row["lon"] = g["lat"], g["lon"]
    with c:
        c.execute("""INSERT OR IGNORE INTO clusters(cluster_id, title, category, location, lat, lon, event_time, first_seen, updated, score,
                     confidence, n_items, n_families, families, links, watchlist, brief, high_at, rising, mentions_3h, eff_families, rank, pushed_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,0,?,?,?,NULL)""",
                  (cid, row["title"], row["category"], row["location"], row["lat"], row["lon"], row["event_time"], ts, ts,
                   row["rank"] * 10, row["confidence"], len(row["links"]), len(set(row["families"])), json.dumps(row["families"]),
                   json.dumps(row["links"][:10]), row["brief"], ts if row["rank"] >= 7 else None, len(row["links"]),
                   len(set(row["families"])), row["rank"]))
        c.execute("DELETE FROM hub_queue WHERE cid=?", (cid,))
        if g: _place_mark(c, cid, None, None, None, g)

# Dec 5 2026 (Matt 60 s rule, t625): rank 7+ critical alerts skip the paced queue. Same release-time gate (_verify) and the same category
# repair as the staged lane; only the pacing (7.5-29 s per story, FIFO behind older rank 5+ rows) is gone. BN_HUB_FAST_RANK=99 turns it off.
FAST_RANK = int(os.environ.get("BN_HUB_FAST_RANK", "7"))

def release_fast(now=None):
    """Release every queued rank >= FAST_RANK row right now (oldest first, at most 5 per pass). Returns [(cid, accepted_at)]."""
    now = now or time.time()
    done = []
    c = _db()
    try:
        rows = c.execute("SELECT cid, at, row FROM hub_queue WHERE rank >= ? ORDER BY rank DESC, at ASC LIMIT 5", (FAST_RANK,)).fetchall()
        for cid, at, rj in rows:
            try: row = json.loads(rj)
            except Exception:
                with c: c.execute("DELETE FROM hub_queue WHERE cid=?", (cid,))
                continue
            why, checked, nsrc = _verify(c, now, cid, row)
            if why:
                with c: c.execute("DELETE FROM hub_queue WHERE cid=?", (cid,))
                _rej("release check: " + why); PIPE["dropped"] += 1
                continue
            if row.get("confidence") != "High":
                cat = _cat_for(row["title"], "ufo/uap" if row.get("category") == "ufo/uap" else "")
                if cat != (row.get("category") or ""): row["category"] = cat
            _insert_cluster(c, cid, row, now)
            ST["hold_s"] = (ST["hold_s"] + [now - at])[-500:]
            ST["last_release"] = now; ST["released"] += 1; ST["fast_released"] = ST.get("fast_released", 0) + 1
            ST["rel_times"] = [t for t in ST["rel_times"] if now - t < 3600] + [now]
            done.append((cid, at))
    finally:
        c.close()
    return done

def release_due(now=None):
    """One step of the publisher (called every ~1 s): the rank 7+ fast lane first, then the staged lane. Returns the released cluster ids."""
    now = now or time.time()
    fast = []
    try:
        fast = release_fast(now) if FAST_RANK <= 10 else []
    except Exception as ex:
        ST["err"] = ("fast release %s: %s" % (type(ex).__name__, ex))[:200]
    if fast:
        _after_release([f[0] for f in fast], dict(fast), now, fast=True)
    return _release_staged(now) + [f[0] for f in fast]

def _release_staged(now):
    """One step of the staged publisher. Returns the released cluster ids."""
    c = _db()
    out = []
    try:
        q = c.execute("SELECT COUNT(*) FROM hub_queue").fetchone()[0]
        with c:                                         # held far too long: drop rather than flood the Wire with stale items
            nd = c.execute("DELETE FROM hub_queue WHERE at < ?", (now - DROP_HOLD_S,)).rowcount if q else 0
        if nd:
            ST["dropped_held"] = ST.get("dropped_held", 0) + nd
            q = c.execute("SELECT COUNT(*) FROM hub_queue").fetchone()[0]
        PIPE["queue"] = q
        cid = PIPE["cid"]
        r = c.execute("SELECT at, row FROM hub_queue WHERE cid=?", (cid,)).fetchone() if cid else None
        if cid and not r:                              # vanished (merged/dropped elsewhere): start over
            PIPE.update(stage="idle", cid=None); cid = None
        if not cid:
            if not q:
                if PIPE["stage"] not in ("pushed", "rejected") or now - PIPE["t0"] > 4: PIPE.update(stage="idle", cid=None)
                return []
            if PIPE["stage"] in ("pushed", "rejected") and now - PIPE["t0"] < 2.5:
                return []                              # let the page show the 100% / rejected step
            stale = c.execute("SELECT 1 FROM hub_queue WHERE at < ? LIMIT 1", (now - MAX_HOLD_S,)).fetchone()
            gap = min(_interval(q), 8) if stale else _interval(q)
            rr = c.execute("SELECT cid, at, row FROM hub_queue ORDER BY (rank >= 5) DESC, at ASC LIMIT 1").fetchone()
            row = json.loads(rr[2])
            PIPE.update(stage="identified", cid=rr[0], t0=now, ts=now, due=max(ST["last_release"] + gap, now + MIN_CYCLE_S),
                        cat=_pipe_label(row.get("category") or "", row["title"]), n_src=len(row.get("links") or []),
                        src=((row.get("links") or [{}])[0].get("source") or "")[:40], checked=0, note="")
            return []
        at, row = r[0], json.loads(r[1])
        span = max(1.0, PIPE["due"] - PIPE["t0"]); frac = (now - PIPE["t0"]) / span
        if PIPE["stage"] == "identified" and frac >= VERIFY_AT and now - PIPE.get("ts", 0) >= DWELL_S:
            why, checked, nsrc = _verify(c, now, cid, row)
            PIPE.update(checked=checked, n_src=max(PIPE["n_src"], nsrc))
            if why:
                with c: c.execute("DELETE FROM hub_queue WHERE cid=?", (cid,))
                _rej("release check: " + why); PIPE["dropped"] += 1
                PIPE.update(stage="rejected", cid=None, t0=now, note=why)
                return []
            PIPE.update(stage="verified", ts=now)
            return []
        if PIPE["stage"] == "verified" and frac >= STAGE_AT and now - PIPE.get("ts", 0) >= DWELL_S:
            cat = _cat_for(row["title"], "ufo/uap" if row.get("category") == "ufo/uap" else "") if row.get("confidence") != "High" else (row.get("category") or "")
            if row.get("confidence") != "High" and cat != (row.get("category") or ""):
                row["category"] = cat
                with c: c.execute("UPDATE hub_queue SET row=? WHERE cid=?", (json.dumps(row), cid))
            PIPE.update(stage="staged", ts=now, cat=_pipe_label(row.get("category") or "", row["title"]))
            return []
        if PIPE["stage"] == "staged" and now >= PIPE["due"] and now - PIPE.get("ts", 0) >= DWELL_S:
            _insert_cluster(c, cid, row, now)
            ST["hold_s"] = (ST["hold_s"] + [now - at])[-500:]
            out.append(cid)
            ST["last_release"] = now; ST["released"] += 1
            ST["rel_times"] = [t for t in ST["rel_times"] if now - t < 3600] + [now]
    finally:
        c.close()
    if out:
        _after_release(out, {}, now)
    return out

def _after_release(out, accepted, now, fast=False):
    """Everything that follows a release: drop the page caches, feed the pipe bar, hand rank 7+ to the x7 fresh feed (page pre-warm + signed feed)."""
    try:
        import wire_timeline as WT
        WT._release(out)
    except Exception as ex:
        ST["err"] = "release hook: " + str(ex)[:120]
    try:
        import x7_fresh
        x7_fresh.on_release(out, accepted, now)
    except Exception as ex:
        ST["err"] = "x7 fresh hook: " + str(ex)[:120]
    try:
        import wire_timeline as WT
        PIPE["item"] = WT.hub_item(out[0])
    except Exception:
        PIPE["item"] = None
    if not fast or PIPE["stage"] in ("idle", "pushed", "rejected"):
        PIPE.update(stage="pushed", cid=None, t0=now, last_id=out[0], last_at=time.time(), seq=PIPE["seq"] + 1, last_cat=PIPE.get("cat") or "")

def pipe():
    """The publisher's live state for the Wire's progress bar.

    p is the current accurate position; p_next / eta_s let the client ease inside
    the current stage so the fill never stalls. Publish stages (identified ->
    verified -> staged -> pushed) still win when a story is on the way; otherwise
    the bar follows the real hub scan cycle (Matt t105u, Dec 1 2026). No source
    counts or URLs. Idle never parks at 5%.
    """
    now = time.time(); st = PIPE["stage"]
    ing = ST.get("ing") or {}
    scanning = bool(ing.get("running") or (ST.get("scan") or {}).get("phase") in ("fetch", "parse", "places", "dedup", "score"))
    d = {"stage": st, "seq": PIPE["seq"], "last_id": PIPE["last_id"],
         "last_age_s": round(now - PIPE["last_at"], 1) if PIPE["last_at"] else None,
         "scanning": scanning, "t": round(now, 2)}
    span = max(1.0, PIPE["due"] - PIPE["t0"])
    if st == "identified":
        d.update(p=0.25, p_next=0.55, eta_s=round(max(0.0, PIPE["t0"] + VERIFY_AT * span - now), 1), text="New threat identified")
    elif st == "verified":
        d.update(p=0.55, p_next=0.85, eta_s=round(max(0.0, PIPE["t0"] + STAGE_AT * span - now), 1), text="Verifying & geotagging")
    elif st == "staged":
        d.update(p=0.85, p_next=1.0, eta_s=round(max(0.0, PIPE["due"] - now), 1), text="Pushing to Wire · %s" % PIPE["cat"])
    elif st == "pushed":
        d["item"] = PIPE.get("item")
        d.update(p=1.0, p_next=1.0, eta_s=0, text="Pushed to Wire · %s" % (PIPE.get("last_cat") or "new story"))
    elif st == "rejected":
        d.update(p=0.0, p_next=0.0, eta_s=0, text="Held back · did not pass the publish check")
    else:
        d.update(_pipe_scan_progress(now))
    if float(d.get("p") or 0) <= 0.05 and st not in ("rejected",):
        d.update(_pipe_scan_progress(now))
    return d

def _hub_run():
    ensure_db()
    ST["started"] = time.time()
    nxt = 0.0
    while True:
        try:
            if on():
                now = time.time()
                if now >= nxt:
                    nxt = now + CYCLE_S
                    ST["cycle_t0"] = now
                    ST["cycle_due"] = nxt
                    ingest_cycle(now)
                    ST["cycles"] += 1
        except Exception as ex:
            ST["err"] = ("%s: %s" % (type(ex).__name__, ex))[:200]
        time.sleep(2)

def sweep(now=None):
    """After a deploy that tightens the filters: take down already-published hub stories (last 24 h) the current filters reject.
    Official-agency rows are left alone. Returns the removed cluster ids."""
    import wire_hub_sources as WS
    now = now or time.time()
    off = {x["name"] for x in WS.S if x["official"]}
    gone = []
    c = _db()
    try:
        rows = c.execute("SELECT cluster_id, title, category, rank, links FROM clusters WHERE cluster_id LIKE 'h-%' AND first_seen >= ?",
                         (_iso(now - float(os.environ.get("BN_SWEEP_HOURS", "72")) * 3600),)).fetchall()
        for cid, title, cat, rank, links in rows:
            try: ls = json.loads(links or "[]")
            except Exception: ls = []
            if any(l.get("source") in off for l in ls):
                continue
            hosts = [h for h in (_host(l.get("url")) for l in ls) if h][:3] or ["example.com"]
            src0 = next((l.get("source") for l in ls if l.get("source")), "")
            why = _reject(title or "", cat or "", rank or 3, hosts, False, src0 or "")
            if why:
                gone.append(cid); _rej("swept: " + why)
        if gone:
            with c:
                c.executemany("DELETE FROM clusters WHERE cluster_id=?", [(g,) for g in gone])
    finally:
        c.close()
    if gone:
        ST["swept"] = ST.get("swept", 0) + len(gone)
        try:
            import wire_timeline as WT
            WT._release([])
        except Exception:
            pass
    return gone

# ------------------------------------------------------------------ places (Dec 1 2026, Matt pt94u: city, state, country - or "Not listed", never a fake "Global")
def _place_on():
    return os.environ.get("BN_HUB_PLACE", "1") != "0"

def _place_for(row):
    """hub_place.locate for a queued row: {'label', 'lat', 'lon', 'how'} or None (off / error)."""
    if not _place_on(): return None
    try:
        import hub_place as HP
        src = ((row.get("links") or [{}])[0].get("source") or "")
        return HP.locate(row.get("title") or "", row.get("brief") or "", row.get("location") or "", src, row.get("lat"), row.get("lon"))
    except Exception as ex:
        ST["err"] = ("place %s: %s" % (type(ex).__name__, ex))[:200]
        return None

def _place_mark(c, cid, orig_loc, orig_lat, orig_lon, g):
    import hub_place as HP
    c.execute("CREATE TABLE IF NOT EXISTS hub_loc(cid TEXT PRIMARY KEY, v INTEGER, orig_loc TEXT, orig_lat REAL, orig_lon REAL, label TEXT, how TEXT, at REAL)")
    c.execute("INSERT OR REPLACE INTO hub_loc(cid, v, orig_loc, orig_lat, orig_lon, label, how, at) VALUES (?,?,?,?,?,?,?,?)",
              (cid, HP.VERSION, orig_loc, orig_lat, orig_lon, g.get("label"), g.get("how"), time.time()))

def backfill_places():
    """One pass per hub_place.VERSION over published hub rows (idempotent: hub_loc remembers each row's version and its
    original location/lat/lon, so a rollback can restore them). Returns the number of rows updated."""
    if not _place_on(): return 0
    import hub_place as HP
    c = _db(); n = 0
    try:
        with c:
            c.execute("CREATE TABLE IF NOT EXISTS hub_loc(cid TEXT PRIMARY KEY, v INTEGER, orig_loc TEXT, orig_lat REAL, orig_lon REAL, label TEXT, how TEXT, at REAL)")
        with c:   # Dec 4 2026: rows already placed by v3 with a real place cannot change in v4 -> mark them current in SQL, no Python pass over every row
            # v5 (Dec 5 2026): rows placed from the outlet's home ("source") are re-checked; only rows placed from the story text are marked current
            c.execute("""UPDATE hub_loc SET v=? WHERE v >= 3 AND v < ? AND COALESCE(how,'') NOT IN ('source', 'none', '') AND cid IN
                         (SELECT cluster_id FROM clusters WHERE cluster_id LIKE 'h-%' AND TRIM(COALESCE(location,'')) NOT IN ('', 'Not listed'))""",
                      (HP.VERSION, HP.VERSION))
        rows = c.execute("""SELECT k.cluster_id, k.title, k.brief, k.location, k.lat, k.lon, k.links, h.v, h.how FROM clusters k
                            LEFT JOIN hub_loc h ON h.cid = k.cluster_id WHERE k.cluster_id LIKE 'h-%' AND (h.v IS NULL OR h.v < ?)
                            ORDER BY k.first_seen DESC LIMIT 3000""",
                         (HP.VERSION,)).fetchall()
        done = []
        import location_tags as _LT
        bumped = []
        for cid, title, brief, loc, lat, lon, links, hv, hhow in rows:
            if hv is not None and hv >= 2 and (loc or "").strip() not in ("", "Not listed") and (hhow or "") not in ("source", "none", "") and not (_LT.has_origin(title) or _LT.has_origin(brief)):
                bumped.append(cid); continue          # already placed by v2 and no origin phrase: nothing can change, just mark it current (v4 re-locates rows with no place: datelines, AP states, body text)
            try: src = (json.loads(links or "[]") or [{}])[0].get("source") or ""
            except Exception: src = ""
            prev = c.execute("SELECT orig_loc, orig_lat, orig_lon FROM hub_loc WHERE cid=?", (cid,)).fetchone()
            o_loc, o_lat, o_lon = prev if prev else (loc, lat, lon)
            try:
                g = HP.locate(title or "", brief or "", o_loc or "", src, o_lat, o_lon)
            except Exception:
                continue
            time.sleep(0.002)          # yield: this runs on the publisher thread beside live requests
            nl = g.get("label") or o_loc
            nla, nlo = (o_lat, o_lon) if o_lat is not None else (g.get("lat"), g.get("lon"))
            if not g.get("label") and (hhow or "") == "source" and not (o_loc or "").strip():
                nl, nla, nlo = "Not listed", None, None       # the outlet's home was the only reason for the old label; the story names no place
            elif g.get("label") and (hhow or "") == "source" and g.get("how") != "feed" and o_lat is None:
                nla, nlo = g.get("lat"), g.get("lon")          # never keep the coordinates of the outlet's old (wrong) label
            done.append((cid, o_loc, o_lat, o_lon, g, nl, nla, nlo))
        for i in range(0, len(bumped), 500):
            with c:
                c.executemany("UPDATE hub_loc SET v=? WHERE cid=?", [(HP.VERSION, x) for x in bumped[i:i + 500]])
        for i in range(0, len(done), 200):
            with c:
                for cid, o_loc, o_lat, o_lon, g, nl, nla, nlo in done[i:i + 200]:
                    c.execute("UPDATE clusters SET location=?, lat=?, lon=? WHERE cluster_id=?", (nl, nla, nlo, cid))
                    _place_mark(c, cid, o_loc, o_lat, o_lon, g)
                    n += 1
    finally:
        c.close()
    ST["places_backfilled"] = ST.get("places_backfilled", 0) + n
    if n:
        try:
            import wire_timeline as WT
            WT._release([])
        except Exception:
            pass
    return n

def _rel_run():
    """Separate publisher thread: a slow ingest pass (0.15 CPU) never holds back the steady release."""
    try:   # live site: off by default (published stories are never removed); BN_WIRE_HUB_SWEEP=1 turns the boot clean-up on
        if on() and os.environ.get("BN_WIRE_HUB_SWEEP", "0") == "1":
            sweep()
    except Exception as ex:
        ST["err"] = ("sweep %s: %s" % (type(ex).__name__, ex))[:200]
    try:
        if on(): backfill_places()
    except Exception as ex:
        ST["err"] = ("places %s: %s" % (type(ex).__name__, ex))[:200]
    while True:
        try:
            if on():
                release_due()
        except Exception as ex:
            ST["err"] = ("release %s: %s" % (type(ex).__name__, ex))[:200]
        time.sleep(1.0)

def start():
    """Start (or restart, if one died) the ingest and publisher threads. Safe to call repeatedly."""
    if not on():
        return
    with _LK:
        ensure_db()
        t = ST["thread"]
        if not (t and t.is_alive()):
            t = threading.Thread(target=_hub_run, name="bn-wire-hub", daemon=True)
            ST["thread"] = t
            t.start()
        r = ST.get("rel_thread")
        if not (r and r.is_alive()):
            r = threading.Thread(target=_rel_run, name="bn-wire-hub-pub", daemon=True)
            ST["rel_thread"] = r
            r.start()

def status():
    q = None
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
        try: q = c.execute("SELECT COUNT(*) FROM hub_queue").fetchone()[0]
        finally: c.close()
    except Exception:
        pass
    hs = sorted(ST["hold_s"])
    now = time.time()
    srcs = {k: {"name": v["name"], "ok": v["ok"], "err": v["err"], "accepted": v["acc"], "last_err": v["last_err"],
                "last_ok_age_s": int(now - v["last_ok"]) if v["last_ok"] else None} for k, v in ST["src"].items()}
    return {"on": on(), "alive": bool(ST["thread"] and ST["thread"].is_alive()), "started": ST["started"], "cycles": ST["cycles"],
            "pub_alive": bool(ST.get("rel_thread") and ST["rel_thread"].is_alive()), "dropped_held": ST.get("dropped_held", 0), "swept": ST.get("swept", 0), "places_backfilled": ST.get("places_backfilled", 0),
            "last_ingest_age_s": int(now - ST["last_ingest"]) if ST["last_ingest"] else None, "queue": q,
            "accepted": ST["accepted"], "merged": ST["merged"], "released": ST["released"],
            "released_last_hour": len([t for t in ST["rel_times"] if now - t < 3600]),
            "hold_median_s": int(hs[len(hs) // 2]) if hs else None, "hold_max_s": int(hs[-1]) if hs else None,
            "rejected": ST["rejected"], "err": ST["err"], "parse_s": ST.get("parse_s"), "fetch_s": ST.get("fetch_s"), "sources_ok": sum(1 for v in srcs.values() if v["last_ok_age_s"] is not None and v["last_ok_age_s"] < 1800),
            "sources_total": len(srcs), "sources": srcs}
