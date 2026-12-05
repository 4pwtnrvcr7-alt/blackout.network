"""Wire depth store (Dec 1 2026, Matt t156u/t157u: "Those are rookie numbers ... We need thousands of items to look through for
each [filter]" / "It's a ghost town").

Why it exists: a Type or Region filter on /wire used to be served from the in-memory pool (the newest ~300 stories of "All" plus
rank 7+), so Religion, UFO / UAP, Cyber, Infrastructure, Patents ... showed 0-1 items and "End of results". The cloud hub only
publishes stories under 3 hours old, one at a time (~2 a minute for every category together), so the sparse categories could never
fill up either.

What it does (one background thread, "bn-wire-depth", its own SQLite file wire_depth.db in WAL mode, the only writer):
  * Depth ingest: every free public feed in wire_hub_sources (S, the hub's set, and D, the depth-only set) is read every ~25 min with
    ETag / Last-Modified, and EVERY entry of the feed published in the last INGEST_DAYS days (feeds carry 10-100 entries) is kept with
    the publisher's own time. Beat feeds (cyber, finance, religion, patents ...) file their entries under that beat; general news
    feeds go through the hub's own publish gate (threat words, sports / entertainment / policy / forecast filters) and the Wire's
    display classifier. GovInfo dumps, Federal Register meeting notices, Times Now World and blocked sources stay out.
  * Mirror: the public live rows (blackout.db + wire_hub.db through the Wire's own gates) and the 2024-2026 trends_history archive are
    copied in with their display category (k) and region (g) precomputed.
  * Each row stores the finished Wire item JSON plus k / g / rank / time on composite indexes (k, t, id) and (g, t, id), so a filtered
    /api/wire_tl page is one indexed read (a few ms) instead of a scan of the whole history, and never blocks on the hub's writer.

Cold boot (Render has no persistent disk): the file lives in the state dir and is rebuilt on each instance. The trends_history archive
and the live rows are mirrored in the first seconds; the first feed pass walks the sources round-robin by beat with more workers and
stores rows fast (place and Post-on-X tags are added by a later enrich pass), so every Type has real items within the first minute. Kill switch: BN_WIRE_DEPTH=0 (the Wire then uses the previous filtered path). Never calls a paid API,
never touches scanner.py, scoring, push.py, jets.py, aviation_watch.py or config.json, and opens blackout.db read-only."""
import gzip, hashlib, html, json, os, re, sqlite3, threading, time, urllib.error, urllib.request, zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
# In a subdirectory of the app dir on purpose: not a top-level *.db (render_sync never pushes it, the deploy handoff does not carry it;
# each instance rebuilds it from the feeds in minutes, so the 120 s handoff export and the box's 96 MB pull limit stay untouched) and
# not under /tmp (Render's 2 GB /tmp eviction limit, see tmp_janitor.py).
DB = os.environ.get("BN_WIRE_DEPTH_DB") or os.path.join(BASE, "wire_depth_data", "wire_depth.db")
INGEST_DAYS = float(os.environ.get("BN_WIRE_DEPTH_DAYS", "60"))      # feed entries older than this are not taken (no 2015 strays)
KEEP_DAYS = float(os.environ.get("BN_WIRE_DEPTH_KEEP_DAYS", "150"))   # feed rows older than this are pruned
# Slow beats (a patent office, a UAP or obituary desk posts a few items a week): their feeds' full windows are real history, so entries
# up to SPARSE_DAYS old are kept for these Types (still dated by the publisher; nothing undated, nothing from the future).
SPARSE = ("patents", "uap", "faith", "deaths", "scandal", "unrest", "people", "space", "wreck")
SPARSE_DAYS = float(os.environ.get("BN_WIRE_DEPTH_SPARSE_DAYS", "365"))
MAX_FEED_ROWS = int(os.environ.get("BN_WIRE_DEPTH_MAX", "90000"))    # hard cap on feed rows (oldest go first)
EVERY_S = int(os.environ.get("BN_WIRE_DEPTH_EVERY", "1500"))          # seconds between reads of one feed (ETag makes repeats cheap)
WORKERS = int(os.environ.get("BN_WIRE_DEPTH_WORKERS", "3"))
# CPU share: the public node has 1 CPU and request threads share the GIL with this one. After every story the thread sleeps
# YIELD_S, so it never holds more than about half the CPU (a filtered page stays a few ms even mid-hydration).
YIELD_S = float(os.environ.get("BN_WIRE_DEPTH_YIELD", "0.004"))
# Dec 3 2026 (Matt t451u, perf): the full live + archive mirror (re-serializes up to 90k rows) ran every 10 min, ~15% of the CPU; the
# 45 s incremental pass still copies every new row, so 15 min loses nothing. BN_WIRE_DEPTH_FULL_S=600 restores the old cadence.
FULL_S = max(120, int(os.environ.get("BN_WIRE_DEPTH_FULL_S", "900") or 900))
BOOT_WORKERS = int(os.environ.get("BN_WIRE_DEPTH_BOOT_WORKERS", "4"))
READY_MIN = 200
UA = "BLACKOUT.NETWORK wire hub (+https://blackout.network)"
ST = {"thread": None, "started": None, "cycles": 0, "fetched": 0, "fetch_err": 0, "not_modified": 0, "parsed": 0, "added": 0,
      "rejected": {}, "mirror_live": 0, "mirror_hist": 0, "last_mirror": None, "last_full_mirror": None, "hydrated": False,
      "first_pass_s": None, "err": None, "pruned": 0, "last_cycle_s": None}
_LK = threading.Lock()
_W = {"conn": None}

def on():
    v = os.environ.get("BN_WIRE_DEPTH")
    if v is not None and v != "":
        return v != "0"
    return bool(os.environ.get("RENDER"))          # the public node only; the box never runs it unless BN_WIRE_DEPTH=1

def read_on():
    return os.environ.get("BN_WIRE_DEPTH", "") != "0" and os.path.exists(DB)

# ------------------------------------------------------------------ database
_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, t TEXT NOT NULL, k TEXT, g TEXT, r INTEGER, src TEXT, sid TEXT, tkey TEXT,
       gen INTEGER DEFAULT 0, at REAL, j TEXT, row TEXT, en INTEGER DEFAULT 1)""",
    "CREATE INDEX IF NOT EXISTS ix_d_t ON items(t, id)",
    "CREATE INDEX IF NOT EXISTS ix_d_kt ON items(k, t, id)",
    "CREATE INDEX IF NOT EXISTS ix_d_gt ON items(g, t, id)",
    "CREATE INDEX IF NOT EXISTS ix_d_tkey ON items(tkey)",
    "CREATE INDEX IF NOT EXISTS ix_d_src ON items(src, gen)",
    "CREATE INDEX IF NOT EXISTS ix_d_en ON items(en) WHERE en = 0",
    """CREATE TABLE IF NOT EXISTS feeds(id TEXT PRIMARY KEY, etag TEXT, lm TEXT, hsh TEXT, ok_at REAL, err_at REAL, n_ok INTEGER DEFAULT 0,
       n_err INTEGER DEFAULT 0, last_err TEXT, last_n INTEGER DEFAULT 0, last_new INTEGER DEFAULT 0, total_new INTEGER DEFAULT 0)""",
    "CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)",
]

def _wdb():
    c = _W.get("conn")
    if c is None:
        os.makedirs(os.path.dirname(DB) or ".", exist_ok=True)
        c = sqlite3.connect(DB, timeout=10, check_same_thread=False)
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA busy_timeout=10000")
        except sqlite3.Error:
            pass
        with c:
            for s in _SCHEMA:
                c.execute(s)
        _W["conn"] = c
    return c

def _rdb():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=0.5)
    try:
        c.execute("PRAGMA busy_timeout=500")
    except sqlite3.Error:
        pass
    return c

def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ------------------------------------------------------------------ read side (wire_timeline)
_RC = {"at": 0.0, "n": 0, "counts": None}

def ready():
    """True once the store has enough rows to serve filtered pages (checked at most every 10 s)."""
    if not read_on():
        return False
    now = time.time()
    if now - _RC["at"] < 10:
        return _RC["n"] >= READY_MIN
    _RC["at"] = now
    try:
        c = _rdb()
        try:
            _RC["n"] = c.execute("SELECT COUNT(*) FROM (SELECT 1 FROM items LIMIT ?)", (READY_MIN,)).fetchone()[0]
        finally:
            c.close()
    except sqlite3.Error:
        _RC["n"] = 0
    return _RC["n"] >= READY_MIN

def query(cats=None, regs=None, rng=None, cut=None, ct=None, cid=None, newer=False, n=41, rset=None):
    """Item dicts matching the facets, newest first (oldest first when newer). Cursor (ct, cid) is exclusive."""
    w, a = [], []
    if cats:
        w.append("k IN (%s)" % ",".join("?" * len(cats))); a += sorted(cats)
    if regs:
        w.append("g IN (%s)" % ",".join("?" * len(regs))); a += sorted(regs)
    if rng:
        w.append("r BETWEEN ? AND ?"); a += [rng[0], rng[1]]
    elif rset:   # Dec 2 2026: a non-contiguous set of exact ranks (0-10 multi-select)
        rl = sorted(int(x) for x in rset)
        w.append("r IN (%s)" % ",".join("?" * len(rl))); a += rl
    if cut:
        w.append("t >= ?"); a.append(cut)
    if ct:
        w.append("(t, id) %s (?, ?)" % (">" if newer else "<")); a += [ct, cid or ("" if newer else "~")]
    order = "ASC" if newer else "DESC"
    sql = "SELECT j FROM items" + (" WHERE " + " AND ".join(w) if w else "") + f" ORDER BY t {order}, id {order} LIMIT ?"
    a.append(int(n))
    c = _rdb()
    try:
        out = []
        for (j,) in c.execute(sql, a):
            try:
                it = json.loads(j)
                try:
                    import wire_timeline as _WT
                    _WT._fix_home_loc(it)      # Dec 5 2026 (Matt t602u): outlet-home place re-checked against the headline
                except Exception:
                    pass
                out.append(it)
            except Exception:
                pass
        return out
    finally:
        c.close()

def counts(force=False):
    """Per-category / per-region / per-source-kind row counts (cached 30 s)."""
    now = time.time()
    if not force and _RC.get("counts") and now - _RC.get("cat", 0) < 30:
        return _RC["counts"]
    out = {"k": {}, "g": {}, "src": {}, "total": 0, "newest": None, "oldest_feed": None}
    if not os.path.exists(DB):
        return out
    try:
        c = _rdb()
        try:
            out["k"] = dict(c.execute("SELECT k, COUNT(*) FROM items GROUP BY k").fetchall())
            out["g"] = dict(c.execute("SELECT g, COUNT(*) FROM items GROUP BY g").fetchall())
            out["src"] = dict(c.execute("SELECT src, COUNT(*) FROM items GROUP BY src").fetchall())
            out["total"] = sum(out["src"].values())
            out["newest"] = c.execute("SELECT MAX(t) FROM items").fetchone()[0]
            out["oldest_feed"] = c.execute("SELECT MIN(t) FROM items WHERE src='rss'").fetchone()[0]
            out["feeds_ok"] = c.execute("SELECT COUNT(*) FROM feeds WHERE ok_at IS NOT NULL").fetchone()[0]
            out["feeds_err"] = c.execute("SELECT COUNT(*) FROM feeds WHERE ok_at IS NULL AND err_at IS NOT NULL").fetchone()[0]
            out["feeds_contributing"] = c.execute("SELECT COUNT(*) FROM feeds WHERE total_new > 0").fetchone()[0]
        finally:
            c.close()
        if _RC.get("arch") is None:
            import wire_timeline as WT
            a = WT._adb()
            if a is not None:
                try:
                    _RC["arch"] = {"k": dict(a.execute("SELECT k, COUNT(*) FROM stories WHERE watchlist IN (0,1) GROUP BY k").fetchall()),
                                   "g": dict(a.execute("SELECT g, COUNT(*) FROM stories WHERE watchlist IN (0,1) GROUP BY g").fetchall())}
                finally:
                    a.close()
        if _RC.get("arch"):
            out["archive_2000_2024"] = _RC["arch"]
    except sqlite3.Error as ex:
        out["err"] = str(ex)[:120]
    _RC["counts"] = out; _RC["cat"] = now
    return out

def story_row(cid):
    """Cluster-shaped row for /wire/<id> of a feed-depth item (story.py falls back here when wire_hub.db has no such row)."""
    if not os.path.exists(DB):
        return None
    try:
        c = _rdb()
        try:
            r = c.execute("SELECT row FROM items WHERE id=? AND row IS NOT NULL", (cid,)).fetchone()
        finally:
            c.close()
        if not r or not r[0]:
            return None
        d = json.loads(r[0])
        try:    # Dec 5 2026 (Matt t602u): a stored place that is only the outlet's home is re-checked against the story
            import hub_place as _HP
            src0 = ((json.loads(d.get("links") or "[]") if isinstance(d.get("links"), str) else (d.get("links") or [{}])) or [{}])[0].get("source") or ""
            if _HP.is_home_label(d.get("location") or "", src0):
                g = _HP.locate_headline_first(d.get("title") or "", re.sub(r"^WHAT:\s*", "", d.get("brief") or ""), src0)
                if g and g.get("label") and g.get("how") not in ("source", "feed", "none", "global"):
                    d["location"] = g["label"][:200]; d["lat"], d["lon"] = g.get("lat"), g.get("lon")
        except Exception:
            pass
        out = {"high_at": None, "rising": 0, "mentions_3h": 0, "eff_families": 1, "pushed_at": None}
        out.update({k: v for k, v in d.items() if not k.startswith("_")})
        return out
    except Exception:
        return None

# ------------------------------------------------------------------ classification
# display keys (wire_timeline.CATS)
_BEAT_OF_CAT = {"cyber": "cyber", "financial": "markets", "finance": "markets", "patent": "patents", "patents": "patents",
                "obituary": "deaths", "space weather": "space", "spiritual/religious": "faith", "religion": "faith", "ufo/uap": "uap",
                "political": "politics", "crime": "crime", "disease": "disease", "war/conflict": "conflict", "people": "people",
                "infrastructure": "infra", "wreck": "wreck", "hazard": "hazard"}
PURE = {"cyber", "markets", "faith", "patents", "deaths", "politics", "scandal", "unrest", "people"}
GATED = {"space", "uap"}
HINT = {"infra", "wreck", "hazard", "crime", "conflict", "disease", "weather", "quake", "other"}
SPACEWX = re.compile(r"\b(solar|sun\b|sunspot|flare|geomagnetic|aurora\w*|northern lights|southern lights|coronal|CME|space weather|radio blackout|"
                     r"radiation storm|proton|kp\s?\d|g[1-5] (?:storm|watch|warning)|x-?class|m-?class|asteroid|meteor\w*|fireball|bolide|comet|"
                     r"near-earth|space debris|re-?entry|reentr\w*|satellite (?:fail|loss|collision|break)|cosmic ray|magnetosphere|ionospher\w*|"
                     r"heliophysics|parker solar|soho|sdo\b|goes-?\d+|dscovr|planetary defense|impact (?:risk|threat)|kessler)\b", re.I)
UAPX = re.compile(r"\b(ufos?|uaps?|unidentified (?:flying|aerial|anomalous)|anomalous phenomen\w*|aliens?|extraterrestrial\w*|non-human|nhi\b|seti|"
                  r"technosignature\w*|biosignature\w*|alien life|life beyond earth|disclosure|aaro|grusch|elizondo|roswell|area 51|crop circle\w*|"
                  r"abduct\w*|sighting\w*|orbs?\b|tic tac|drones? (?:over|sighting|swarm|mystery)|mystery drones?|skinwalker|paranormal|cryptid\w*|"
                  r"bigfoot|oumuamua|3i/atlas|interstellar (?:object|comet|visitor)|wow! signal|fast radio burst|mystery (?:object|signal|lights?))\b", re.I)
_ENT = re.compile(r"\b(movie|film review|box office|album|singer|rapper|actor|actress|celebrity|hollywood|netflix|disney\+?|oscars?|grammys?|emmys?|"
                  r"red carpet|kardashian|taylor swift|tv show|reality show|recipe|horoscope|travel tips|gift guide|black friday|cyber monday deals?|"
                  r"wwe|ufc|wrestl\w*|quiz|crossword|wordle|puzzle|lottery|powerball|mega millions|jackpot|podcast episode|sponsored|advertorial|giveaway|coupon|"
                  r"best (?:deals?|buys?)|deal of the day|on sale|% off|webinar|register now|sign up now|subscribe)\b", re.I)
_THIN = re.compile(r"^\s*(?:untitled|no title|test|home|news|index|feed|rss)\s*$", re.I)

# Re-homing for general news feeds (a story the live hub would not publish as breaking, e.g. "soft news" or "no threat word", still
# belongs under its Type when the headline clearly names one; the ranked live Wire is unchanged).
MARKETX = re.compile(r"\b(stocks?|shares|equities|bonds?|treasur(?:y|ies) yields?|yields|dow jones|dow\b|nasdaq|s&p 500|ftse|nikkei|hang seng|dax\b|"
                     r"central bank|federal reserve|the fed\b|interest rates?|rate (?:cut|hike)s?|inflation|recession|gdp|bitcoin|crypto\w*|ethereum|"
                     r"ipo\b|earnings|bankrupt\w*|tariffs?|currency|rupee|yen\b|euro\b|dollar|oil prices?|brent|opec|imf\b|world bank|debt|"
                     r"market (?:rout|crash|sell-?off|rally)|wall street|layoffs?|merger|acquisition|antitrust)\b", re.I)
FAITHX = re.compile(r"\b(church\w*|pope|vatican|papal|mosque\w*|temple|synagogue\w*|religio\w+|bishops?|archbishop|imam|rabbi\w*|christian\w*|"
                    r"muslims?|islam\w*|jewish|jews|judaism|hindu\w*|buddhis\w*|sikh\w*|faith|clergy|priests?|nuns?|diocese|evangelical\w*|"
                    r"catholic\w*|orthodox|pilgrim\w*|blasphemy|sharia|ramadan|easter|christmas mass|cathedral|monaster\w*|missionar\w*|"
                    r"worship\w*|congregation\w*|anglican|lutheran|methodist|baptist|mormon|latter-day|dalai lama|shrine)\b", re.I)
POLX = re.compile(r"\b(election\w*|parliament\w*|senate|senators?|congress\w*|lawmakers?|legislat\w+|ministers?|minister|president\w*|"
                  r"prime minister|chancellor|vote[sd]?|voting|voters?|ballot\w*|campaign\w*|coalition|referendum|cabinet|opposition|"
                  r"governor|mayor|white house|kremlin|downing street|elysee|bundestag|knesset|duma|supreme court|impeach\w*|"
                  r"sanctions?|diplomat\w*|summit|treaty|ceasefire talks|peace talks|bill\b|executive order|policy|regime|junta|coup)\b", re.I)
PEOPLEX = re.compile(r"\b(?:President|Prime Minister|PM|Pope|King|Queen|Prince|Princess|Chancellor|Senator|Sen\.|Rep\.|Governor|Gov\.|"
                     r"Mayor|CEO|billionaire|Ambassador|General|Gen\.|Archbishop|Cardinal|Sheikh|Crown Prince|Emir|Sultan|Justice)\s+"
                     r"[A-Z][a-z\u00e0-\u024f]+(?:\s+[A-Z][a-z\u00e0-\u024f]+)?", 0)
_PEOPLE_RX = {"at": 0.0, "rx": []}

def _profiled(title):
    """True when the headline names a person with a /people profile (people.py)."""
    now = time.time()
    if now - _PEOPLE_RX["at"] > 900:
        _PEOPLE_RX["at"] = now
        try:
            import people as PP
            _PEOPLE_RX["rx"] = [rx for _, rx in (PP._D.get("rx") or [])] if PP.block() is not None else []
        except Exception:
            _PEOPLE_RX["rx"] = []
    return any(rx.search(title) for rx in _PEOPLE_RX["rx"])

def _rehome(title, k):
    """A Type for a general-feed headline the classifier filed under Other (None when nothing fits)."""
    if k and k != "other":
        return k
    if UAPX.search(title) and re.search(r"\b(ufos?|uaps?|alien|extraterrestrial|seti|technosignature|non-human|aaro|sighting)", title, re.I):
        return "uap"
    if SPACEWX.search(title) and re.search(r"\b(solar|geomagnetic|aurora|flare|coronal|asteroid|meteor|fireball|debris|re-?entry|comet)", title, re.I):
        return "space"
    if FAITHX.search(title):
        return "faith"
    if MARKETX.search(title):
        return "markets"
    if _profiled(title) or PEOPLEX.search(title):
        return "people"
    if POLX.search(title):
        return "politics"
    return None

_SOFT_WHY = {"no threat in headline", "soft news (sport/politics/business/aftermath)", "policy/legal process",
             "finance/sports/entertainment/lifestyle", "obituary", "forecast/feature/first-person", "thin headline"}

def _tkey(title):
    w = re.findall(r"[a-z0-9]+", (title or "").lower())
    return " ".join(w)[:90]

def _region(title, summary, loc, lat, lon, src_region):
    import wire_timeline as WT
    if loc:
        g = WT._best(loc, ("sea",))
        if g and g != "gl":
            return g
    if lat is not None and lon is not None:
        g = WT._reg_ll(lat, lon)
        if g:
            return g
    g = WT._best(title or "", ("sea", "gl"))
    if g:
        return g
    if src_region and src_region not in ("gl", ""):
        return src_region
    g = WT._best((summary or "")[:300], ("sea", "gl"))
    return g or src_region or "gl"

# ------------------------------------------------------------------ gates
def _light_reject(title, summary, src, link):
    """The always-on quality gate for beat feeds (no threat word needed)."""
    import wire_hub as WH, wire_timeline as WT
    try:
        import wire_block as WB
        if WB.source_blocked(src.get("name") or "") or WB.story_blocked(title, [src.get("name") or ""], [{"url": link}], summary or ""):
            return "blocked source"
    except Exception:
        pass
    if len(title) < 14 or len(title.split()) < 3 or _THIN.match(title):
        return "thin headline"
    if WH._clerical_item(title, summary) or WT.clerical_junk(title, summary):
        return "clerical junk"
    if WH.SPORTJ.search(title) or WH._sports_drought(title):
        return "sports"
    if _ENT.search(title):
        return "entertainment/lifestyle/ads"
    row = {"title": title, "rank": 3, "n_items": 1, "category": "", "links": json.dumps([{"url": link}]), "brief": summary}
    try:
        if WT._page_junk(row):
            return "page junk"
    except Exception:
        pass
    return None

def classify(src, it):
    """(k, hubcat, why) for one feed entry. why is the rejection reason or None."""
    import wire_hub as WH, wire_timeline as WT
    title = it["title"].strip(); summary = it.get("summary") or ""
    beat = src.get("beat") or _BEAT_OF_CAT.get((src.get("cat") or "").lower(), "")
    official = bool(src.get("official"))
    link = it.get("link") or src["url"]
    scat = src.get("cat") or ""
    if beat in GATED:
        rx = SPACEWX if beat == "space" else UAPX
        if rx.search(title) or (src.get("pure") and rx.search(summary[:400])) or src.get("pure") == 2:
            why = _light_reject(title, summary, src, link)
            hubcat = "space weather" if beat == "space" else "ufo/uap"
            return beat, hubcat, why
        beat = ""             # a general story on a space / UAP site: classify it like any news item below
        scat = ""
    if beat in PURE:
        why = _light_reject(title, summary, src, link)
        if beat == "markets":
            why = why if why != "entertainment/lifestyle/ads" or not re.search(r"\b(stocks?|market|bank|shares?|bonds?|crypto|bitcoin|fed\b|rate)", title, re.I) else None
        hubcat = {"cyber": "cyber", "markets": "financial", "faith": "spiritual/religious", "patents": "patent", "deaths": "obituary",
                  "politics": "political", "people": "people", "scandal": "", "unrest": ""}.get(beat, "")
        return beat, hubcat, why
    host = WH._host(link) or WH._host(src["url"])
    rank = it["rank"] if it.get("rank") is not None else WH._news_rank(title)
    hubcat = WH._cat_for(title, scat) if not official or not scat else scat
    if beat in HINT:
        why = _light_reject(title, summary, src, link)
        if not why and not official and not WH._strong(title) and beat not in ("infra", "hazard", "other"):
            why = "no threat in headline"
        k = WT.cat_key(hubcat, title, False)
        if k == "other" and beat != "other":
            k = beat
        return k, hubcat, why
    why = WH._reject(title, hubcat, rank, [host, WH._host(src["url"])], official, src.get("name") or "")
    k = WT.cat_key(hubcat, title, False)
    if why in _SOFT_WHY:
        if why == "obituary" and WT._is_obit(title):
            k = "deaths"
        elif why == "thin headline":
            return k, hubcat, why
        elif why == "finance/sports/entertainment/lifestyle" and not MARKETX.search(title):
            return k, hubcat, why
        k2 = _rehome(title, k)
        if not k2 or (k2 == "other"):
            return k, hubcat, why
        k = k2; why = None
        hubcat = {"markets": "financial", "faith": "spiritual/religious", "politics": "political", "people": "people", "deaths": "obituary",
                  "uap": "ufo/uap", "space": "space weather"}.get(k, hubcat)
    elif not why and k == "other":
        k = _rehome(title, k) or "other"
    if not why:
        why = _light_reject(title, summary, src, link)
    return k, hubcat, why

# ------------------------------------------------------------------ sources
def _structured():
    """Depth-only structured feeds (free, keyless JSON)."""
    d0 = (datetime.now(timezone.utc) - timedelta(days=55)).strftime("%Y-%m-%d")
    d1 = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
    p0 = (datetime.now(timezone.utc) - timedelta(days=100)).strftime("%Y-%m-%dT00:00:00.000")
    p1 = datetime.now(timezone.utc).strftime("%Y-%m-%dT23:59:59.000")
    S = [
        {"id": "d_donki_flr", "kind": "donki_flr", "url": f"https://kauai.ccmc.gsfc.nasa.gov/DONKI/WS/get/FLR?startDate={d0}&endDate={d1}", "every": 3600,
         "cat": "space weather", "official": True, "name": "NASA CCMC DONKI", "region": "gl", "beat": "space", "pure": 2},
        {"id": "d_donki_cme", "kind": "donki_cme", "url": f"https://kauai.ccmc.gsfc.nasa.gov/DONKI/WS/get/CME?startDate={d0}&endDate={d1}", "every": 3600,
         "cat": "space weather", "official": True, "name": "NASA CCMC DONKI", "region": "gl", "beat": "space", "pure": 2},
        {"id": "d_donki_gst", "kind": "donki_gst", "url": f"https://kauai.ccmc.gsfc.nasa.gov/DONKI/WS/get/GST?startDate={d0}&endDate={d1}", "every": 3600,
         "cat": "space weather", "official": True, "name": "NASA CCMC DONKI", "region": "gl", "beat": "space", "pure": 2},
        {"id": "d_donki_sep", "kind": "donki_sep", "url": f"https://kauai.ccmc.gsfc.nasa.gov/DONKI/WS/get/SEP?startDate={d0}&endDate={d1}", "every": 3600,
         "cat": "space weather", "official": True, "name": "NASA CCMC DONKI", "region": "gl", "beat": "space", "pure": 2},
        {"id": "d_swpc_alerts", "kind": "swpc_all", "url": "https://services.swpc.noaa.gov/products/alerts.json", "every": 900,
         "cat": "space weather", "official": True, "name": "NOAA SWPC", "region": "gl", "beat": "space", "pure": 2},
        {"id": "d_kev", "kind": "kev_all", "url": "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", "every": 3600,
         "cat": "cyber", "official": True, "name": "CISA Known Exploited Vulnerabilities", "region": "gl", "beat": "cyber"},
        {"id": "d_nvd_crit", "kind": "nvd", "url": f"https://services.nvd.nist.gov/rest/json/cves/2.0?cvssV3Severity=CRITICAL&pubStartDate={p0}&pubEndDate={p1}&resultsPerPage=2000",
         "every": 7200, "cat": "cyber", "official": True, "name": "NIST NVD", "region": "gl", "beat": "cyber"},
        {"id": "d_eonet_all", "kind": "eonet_all", "url": "https://eonet.gsfc.nasa.gov/api/v3/events?days=60&status=all&limit=1000", "every": 3600,
         "cat": "natural disaster", "official": True, "name": "NASA EONET", "region": "gl", "beat": "hazard"},
        {"id": "d_usgs_45m", "kind": "usgs", "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_month.geojson", "every": 1800,
         "cat": "natural disaster", "official": True, "name": "earthquake.usgs.gov", "region": "gl", "beat": "quake"},
        {"id": "d_usgs_25w", "kind": "usgs", "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_week.geojson", "every": 1800,
         "cat": "natural disaster", "official": True, "name": "earthquake.usgs.gov", "region": "gl", "beat": "quake"},
        {"id": "d_usgs_sig", "kind": "usgs", "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_month.geojson", "every": 1800,
         "cat": "natural disaster", "official": True, "name": "earthquake.usgs.gov", "region": "gl", "beat": "quake"},
    ]
    return S

def catalog():
    import wire_hub_sources as WS
    import wire_hub as WH
    out, seen = [], set()
    kinds = set(WH._KIND) | set(_PARSERS)
    try:
        import wire_depth_sources as DS
        extra = list(DS.D)
    except Exception:
        extra = []
    for s in list(WS.S) + extra + _structured():
        if s["kind"] not in kinds or s["kind"] in ("seattle", "sfpd", "dallaspd"):   # live dispatch feeds stay live-only (CD-30)
            continue
        u = s["url"]
        if u in seen:
            continue
        seen.add(u)
        out.append(s)
    return out

# ------------------------------------------------------------------ structured parsers (depth windows, not the hub's 1-hour ones)
def _p_donki_flr(src, b):
    import wire_hub as WH
    out = []
    for f in json.loads(b) or []:
        cls = f.get("classType") or ""; t0 = f.get("peakTime") or f.get("beginTime")
        loc = f.get("sourceLocation") or ""; ar = f.get("activeRegionNum")
        title = "Solar flare %s%s%s" % (cls, (" from sunspot region %s" % ar) if ar else "", (" (%s)" % loc) if loc else "")
        summ = "NASA CCMC DONKI: %s-class solar flare began %s, peaked %s, ended %s.%s" % (cls, f.get("beginTime"), f.get("peakTime"), f.get("endTime") or "n/a",
               (" Linked events: " + ", ".join(x.get("activityID", "") for x in (f.get("linkedEvents") or [])[:4])) if f.get("linkedEvents") else "")
        rank = 5 if cls.startswith("X") else 3 if cls.startswith("M") else 2
        out.append({"key": "donki:" + (f.get("flrID") or title + str(t0)), "title": title, "link": f.get("link") or "https://kauai.ccmc.gsfc.nasa.gov/DONKI/",
                    "pub": WH._when((t0 or "").replace("Z", "") + "Z" if t0 and not t0.endswith("Z") else t0), "summary": summ, "loc": "", "lat": None, "lon": None,
                    "rank": rank, "grp": None})
    return out

def _p_donki_cme(src, b):
    import wire_hub as WH
    out = []
    for f in json.loads(b) or []:
        t0 = f.get("startTime") or ""
        an = (f.get("cmeAnalyses") or [{}])
        a0 = next((x for x in an if x.get("isMostAccurate")), an[0] if an else {}) or {}
        sp = a0.get("speed"); ty = a0.get("type")
        earth = any((e.get("isEarthGB") or e.get("isEarthMinorImpact")) for x in an for e in ((x.get("enlilList") or [{}])[0].get("impactList") or []) if isinstance(e, dict)) if an else False
        title = "Coronal mass ejection%s%s%s" % ((" at %s km/s" % int(sp)) if sp else "", (" (type %s)" % ty) if ty else "", " with possible Earth impact" if earth else "")
        summ = "NASA CCMC DONKI: CME detected %s%s. %s" % (t0, (" from " + f.get("sourceLocation")) if f.get("sourceLocation") else "", (f.get("note") or "")[:300])
        out.append({"key": "donki:" + (f.get("activityID") or title + t0), "title": title, "link": f.get("link") or "https://kauai.ccmc.gsfc.nasa.gov/DONKI/",
                    "pub": WH._when(t0 + ("" if t0.endswith("Z") else "Z")) if t0 else None, "summary": summ, "loc": "", "lat": None, "lon": None,
                    "rank": 4 if earth else 2, "grp": None})
    return out

def _p_donki_gst(src, b):
    import wire_hub as WH
    out = []
    for f in json.loads(b) or []:
        t0 = f.get("startTime") or ""
        kps = [x.get("kpIndex") for x in (f.get("allKpIndex") or []) if x.get("kpIndex") is not None]
        kp = max(kps) if kps else None
        g = "G%d " % max(1, min(5, int(kp) - 4)) if kp and kp >= 5 else ""
        title = "%sgeomagnetic storm%s" % (g, (" reaches Kp %s" % kp) if kp else "")
        title = title[0].upper() + title[1:]
        out.append({"key": "donki:" + (f.get("gstID") or title + t0), "title": title, "link": f.get("link") or "https://kauai.ccmc.gsfc.nasa.gov/DONKI/",
                    "pub": WH._when(t0 + ("" if t0.endswith("Z") else "Z")) if t0 else None,
                    "summary": "NASA CCMC DONKI: geomagnetic storm starting %s, peak Kp %s." % (t0, kp), "loc": "Global", "lat": None, "lon": None,
                    "rank": 5 if kp and kp >= 7 else 4 if kp and kp >= 6 else 3, "grp": None})
    return out

def _p_donki_sep(src, b):
    import wire_hub as WH
    out = []
    for f in json.loads(b) or []:
        t0 = f.get("eventTime") or ""
        ins = ", ".join(x.get("displayName", "") for x in (f.get("instruments") or [])[:2])
        out.append({"key": "donki:" + (f.get("sepID") or t0), "title": "Solar energetic particle event detected%s" % ((" by " + ins) if ins else ""),
                    "link": f.get("link") or "https://kauai.ccmc.gsfc.nasa.gov/DONKI/", "pub": WH._when(t0 + ("" if t0.endswith("Z") else "Z")) if t0 else None,
                    "summary": "NASA CCMC DONKI: solar energetic particle (radiation) event at %s." % t0, "loc": "Global", "lat": None, "lon": None,
                    "rank": 3, "grp": None})
    return out

_SWPC_T = re.compile(r"^(?:ALERT|WARNING|WATCH|SUMMARY|EXTENDED WARNING|CONTINUED ALERT|CANCEL \w+)\s*:?.*", re.M)
def _p_swpc_all(src, b):
    import wire_hub as WH
    out = []
    for it in json.loads(b) or []:
        if not isinstance(it, dict):
            continue
        msg = it.get("message") or ""
        m = _SWPC_T.search(msg)
        if not m:
            continue
        title = WH._txt(m.group(0), 200)
        title = re.sub(r"^(ALERT|WARNING|WATCH|SUMMARY|EXTENDED WARNING|CONTINUED ALERT)\s*:\s*", lambda x: "NOAA space weather " + x.group(1).lower() + ": ", title)
        ts = WH._when((it.get("issue_datetime") or "").replace(" ", "T") + "Z") if it.get("issue_datetime") else None
        out.append({"key": "swpc:%s:%s" % (it.get("product_id"), it.get("issue_datetime")), "title": title, "link": "https://www.swpc.noaa.gov/products/alerts-watches-and-warnings",
                    "pub": ts, "summary": WH._txt(msg, 600), "loc": "Global", "lat": None, "lon": None,
                    "rank": 4 if re.search(r"\b(G[3-5]|S[3-5]|R[3-5]|X\d)\b", msg) else 3, "grp": None})
    return out

def _p_kev_all(src, b):
    import wire_hub as WH
    d = json.loads(b); out = []
    cut = time.time() - INGEST_DAYS * 2 * 86400
    for v in d.get("vulnerabilities") or []:
        ts = WH._when(v.get("dateAdded"))
        if not ts or ts < cut:
            continue
        cve = v.get("cveID") or ""
        name = v.get("vulnerabilityName") or v.get("product") or "Known exploited vulnerability"
        title = "CISA flags actively exploited %s: %s" % (cve, name) if cve else name
        rw = (v.get("knownRansomwareCampaignUse") or "").lower() == "known"
        out.append({"key": "kev:" + (cve or title), "title": WH._txt(title, 240), "link": "https://nvd.nist.gov/vuln/detail/" + cve if cve else "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                    "pub": ts + 13 * 3600, "summary": WH._txt((v.get("shortDescription") or name) + (" Used in ransomware campaigns." if rw else ""), 500),
                    "loc": "Global", "lat": None, "lon": None, "rank": 4 if rw else 3, "grp": None})
    return out

def _p_nvd(src, b):
    import wire_hub as WH
    d = json.loads(b); out = []
    for v in d.get("vulnerabilities") or []:
        c = v.get("cve") or {}
        cve = c.get("id") or ""
        desc = next((x.get("value") for x in c.get("descriptions") or [] if x.get("lang") == "en"), "") or ""
        if not cve or not desc or (c.get("vulnStatus") or "").lower() == "rejected":
            continue
        score = None
        for key in ("cvssMetricV31", "cvssMetricV30"):
            for m in (c.get("metrics") or {}).get(key) or []:
                score = (m.get("cvssData") or {}).get("baseScore") or score
        first = re.split(r"(?<=[.!?])\s", desc.strip(), 1)[0][:170]
        title = "Critical %s%s: %s" % (cve, (" (CVSS %s)" % score) if score else "", first)
        out.append({"key": "nvd:" + cve, "title": WH._txt(title, 240), "link": "https://nvd.nist.gov/vuln/detail/" + cve,
                    "pub": WH._when((c.get("published") or "")[:19] + "Z"), "summary": WH._txt(desc, 500), "loc": "Global", "lat": None, "lon": None,
                    "rank": 3, "grp": None})
    return out

_EONET_K = {"wildfires": "weather", "severeStorms": "weather", "floods": "weather", "snow": "weather", "drought": "weather", "tempExtremes": "weather",
            "volcanoes": "quake", "earthquakes": "quake", "landslides": "hazard", "seaLakeIce": "hazard", "dustHaze": "hazard", "manmade": "hazard",
            "waterColor": "hazard"}
def _p_eonet_all(src, b):
    import wire_hub as WH
    out = []
    for ev in json.loads(b).get("events") or []:
        title = ev.get("title") or ""
        if not title:
            continue
        geos = ev.get("geometry") or []
        g0 = geos[-1] if geos else {}
        co = g0.get("coordinates") or [None, None]
        lon, lat = (co[0], co[1]) if len(co) >= 2 and not isinstance(co[0], list) else (None, None)
        cats = [c.get("id") for c in ev.get("categories") or [] if c]
        srcs = ev.get("sources") or []
        link = (srcs[0].get("url") if srcs and isinstance(srcs[0], dict) else None) or "https://eonet.gsfc.nasa.gov/api/v3/events/" + str(ev.get("id") or "")
        ts = WH._when((geos[0] if geos else {}).get("date"))
        out.append({"key": "eonet:" + str(ev.get("id") or title), "title": WH._txt(title, 240), "link": link, "pub": ts,
                    "summary": "NASA EONET: %s." % ", ".join(c.get("title") or "" for c in ev.get("categories") or []), "loc": "", "lat": lat, "lon": lon,
                    "rank": 3, "grp": None, "_k": _EONET_K.get(cats[0] if cats else "", "hazard"),
                    "_g": "sea" if cats and cats[0] == "seaLakeIce" else None})
    return out

_PARSERS = {"donki_flr": _p_donki_flr, "donki_cme": _p_donki_cme, "donki_gst": _p_donki_gst, "donki_sep": _p_donki_sep, "swpc_all": _p_swpc_all,
            "kev_all": _p_kev_all, "nvd": _p_nvd, "eonet_all": _p_eonet_all}

def _parse(src, b):
    import wire_hub as WH
    fn = _PARSERS.get(src["kind"]) or WH._KIND.get(src["kind"])
    return fn(src, b) if fn else []

# ------------------------------------------------------------------ fetch + ingest
def _fetch(src, etag, lm, timeout=15):
    h = {"User-Agent": UA, "Accept": "application/json, application/geo+json, application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
         "Accept-Encoding": "gzip, deflate"}
    if etag: h["If-None-Match"] = etag
    if lm: h["If-Modified-Since"] = lm
    req = urllib.request.Request(src["url"], headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            t0 = time.time(); parts = []; n = 0
            while n < 4_000_000:                       # a trickling server can not hold a worker past 25 s
                chunk = r.read(65536)
                if not chunk:
                    break
                parts.append(chunk); n += len(chunk)
                if time.time() - t0 > 25:
                    raise TimeoutError("feed read over 25 s")
            b = b"".join(parts)
            enc = (r.headers.get("Content-Encoding") or "").lower()
            if enc == "gzip" or b[:2] == b"\x1f\x8b":
                b = gzip.decompress(b)
            elif enc == "deflate":
                b = zlib.decompress(b)
            return 200, b, r.headers.get("ETag"), r.headers.get("Last-Modified")
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 304, b"", etag, lm
        raise

_SEEN = {"ids": None, "rej": set(), "tkeys": None}

def _seen(c):
    if _SEEN["ids"] is None:
        _SEEN["ids"] = {r[0] for r in c.execute("SELECT id FROM items WHERE src='rss'")}
        _SEEN["tkeys"] = {r[0] for r in c.execute("SELECT tkey FROM items WHERE tkey IS NOT NULL AND tkey != ''")}
    return _SEEN["ids"]

def _rej(why):
    ST["rejected"][why] = ST["rejected"].get(why, 0) + 1

def _build(src, it, k, hubcat, now, full=True):
    """(row, item, t) for one accepted entry. The item is the Wire's own serializer output (wire_timeline._item)."""
    import wire_timeline as WT
    title = it["title"].strip()[:300]; summary = it.get("summary") or ""
    pub = it.get("pub") or now
    cid = "h-" + hashlib.sha1(it["key"][:400].encode()).hexdigest()[:14]
    loc = (it.get("loc") or "").strip(); lat, lon = it.get("lat"), it.get("lon")
    if not loc and full:
        try:
            import hub_place as HP
            g = HP.locate(title, summary, "", src.get("name") or "", lat, lon)
            if g and g.get("label"):
                loc = g["label"]
                if lat is None and g.get("lat") is not None:
                    lat, lon = g["lat"], g["lon"]
        except Exception:
            pass
    gk = it.get("_g") or _region(title, summary, loc, lat, lon, src.get("region") or "gl")
    ts = _iso(pub)
    official = bool(src.get("official"))
    rank = it["rank"] if it.get("rank") is not None else 3
    link = it.get("link") or src["url"]
    host = re.sub(r"^https?://(www\.)?", "", link).split("/")[0]
    row = {"cluster_id": cid, "title": title, "category": hubcat or "", "location": loc[:200] or None, "lat": lat, "lon": lon,
           "event_time": ts, "first_seen": ts, "updated": ts, "score": int(rank) * 10, "rank": int(rank),
           "confidence": "High" if official else "Low", "n_items": 1, "n_families": 1, "families": json.dumps([host or src.get("name")]),
           "links": json.dumps([{"source": src.get("name") or host, "url": link}]), "watchlist": 1,
           "brief": ("WHAT: " + summary[:500]) if summary and len(summary) > 30 else None}
    r = {"id": cid, "t": ts, "dof": 0, "fs": ts, "u": ts, "event_time": ts, "title": title, "category": hubcat or "", "location": row["location"],
         "lat": lat, "lon": lon, "score": row["score"], "rank": row["rank"], "confidence": row["confidence"], "watchlist": 1, "n_items": 1,
         "families": row["families"], "links": row["links"], "brief": row["brief"], "sources": None}
    WT._TL.fast_xu = True
    try:
        item = WT._item(_RowDict(r), False, warm_budget=[0], compute=False, apply_verdict=False)
    finally:
        WT._TL.fast_xu = False
    item["k"] = k; item["g"] = gk
    if full:
        try:
            item["xu"] = WT._hub_xu(cid, item.get("h") or title, item.get("d") or summary, k, row["location"] or "") or item.get("xu")
        except Exception:
            pass
    return row, item, ts, cid

class _RowDict(dict):
    def keys(self):
        return list(super().keys())

def ingest(src, res, now):
    """Parse one fetched source and store its new entries. Returns (parsed, added)."""
    c = _wdb()
    code, b, etag, lm = res
    if code == 304:
        with c:
            c.execute("INSERT INTO feeds(id, etag, lm, ok_at, n_ok) VALUES (?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET ok_at=excluded.ok_at, n_ok=n_ok+1, last_new=0",
                      (src["id"], etag, lm, now))
        ST["not_modified"] += 1
        return 0, 0
    hsh = hashlib.sha1(b).hexdigest()
    prev = c.execute("SELECT hsh FROM feeds WHERE id=?", (src["id"],)).fetchone()
    if prev and prev[0] == hsh:
        with c:
            c.execute("UPDATE feeds SET ok_at=?, n_ok=n_ok+1, last_new=0, etag=?, lm=? WHERE id=?", (now, etag, lm, now and src["id"]) if False else (now, etag, lm, src["id"]))
        return 0, 0
    cands = _parse(src, b)
    seen = _seen(c)
    tk = _SEEN["tkeys"]
    rows = []
    cut_old = now - INGEST_DAYS * 86400
    sbeat = src.get("beat") or _BEAT_OF_CAT.get((src.get("cat") or "").lower(), "")
    if sbeat in SPARSE:
        cut_old = now - SPARSE_DAYS * 86400
    for it in cands:
        key = it.get("key") or ""
        if not key or not it.get("title"):
            continue
        cid = "h-" + hashlib.sha1(key[:400].encode()).hexdigest()[:14]
        if cid in seen or cid in _SEEN["rej"]:
            continue
        pub = it.get("pub")
        if not pub or pub < cut_old or pub > now + 3600:
            _SEEN["rej"].add(cid); _rej("undated/too old" if not pub or pub < cut_old else "future date"); continue
        title = it["title"].strip()
        tkey = _tkey(title)
        if tkey in tk:
            _SEEN["rej"].add(cid); _rej("duplicate headline"); continue
        try:
            k, hubcat, why = classify(src, it)
        except Exception as ex:
            k, hubcat, why = None, "", "classify error"
        if it.get("_k") and not why:
            k = it["_k"]
        if why or not k:
            _SEEN["rej"].add(cid); _rej(why or "no category"); continue
        try:
            row, item, ts, cid = _build(src, it, k, hubcat, now, full=ST["hydrated"])
        except Exception as ex:
            _SEEN["rej"].add(cid); _rej("build error"); ST["err"] = ("build %s: %s" % (type(ex).__name__, ex))[:200]; continue
        try:
            import wire_timeline as WT
            if WT._item_junk_raw(item):
                _SEEN["rej"].add(cid); _rej("item junk"); continue
        except Exception:
            pass
        rows.append((cid, ts, item["k"], item["g"], item.get("r"), "rss", src["id"], tkey, 0, now, json.dumps(item, separators=(",", ":")),
                     json.dumps(row, separators=(",", ":")), 1 if ST["hydrated"] else 0))
        seen.add(cid); tk.add(tkey)
        time.sleep(YIELD_S)
        if len(_SEEN["rej"]) > 400000:
            _SEEN["rej"].clear()
    with c:
        if rows:
            c.executemany("INSERT OR IGNORE INTO items(id, t, k, g, r, src, sid, tkey, gen, at, j, row, en) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.execute("""INSERT INTO feeds(id, etag, lm, hsh, ok_at, n_ok, last_n, last_new, total_new) VALUES (?,?,?,?,?,1,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET etag=excluded.etag, lm=excluded.lm, hsh=excluded.hsh, ok_at=excluded.ok_at, n_ok=n_ok+1,
                     last_n=excluded.last_n, last_new=excluded.last_new, total_new=total_new+excluded.last_new, last_err=NULL""",
                  (src["id"], etag, lm, hsh, now, len(cands), len(rows), len(rows)))
    ST["parsed"] += len(cands); ST["added"] += len(rows)
    return len(cands), len(rows)

def _feed_err(src, ex, now):
    c = _wdb()
    with c:
        c.execute("""INSERT INTO feeds(id, err_at, n_err, last_err) VALUES (?,?,1,?) ON CONFLICT(id) DO UPDATE SET err_at=excluded.err_at,
                     n_err=n_err+1, last_err=excluded.last_err""", (src["id"], now, ("%s: %s" % (type(ex).__name__, ex))[:160]))
    ST["fetch_err"] += 1

# ------------------------------------------------------------------ mirror (public live rows + trends_history archive)
def mirror(full=False):
    """Copy the Wire's public live rows (and, on a full pass, the trends_history archive) into the store with k / g precomputed."""
    import wire_timeline as WT
    c = _wdb()
    gen = int(time.time())
    WT._TL.db_timeout = 4.0           # background thread: a longer busy wait is fine here (never the request path)
    n_live = n_hist = 0
    try:
        since = "0000" if full else _iso(time.time() - 3 * 3600)
        try:
            lc = WT._ro(WT.DB)
        except Exception:
            lc = None
        if lc is not None:
            try:
                sql = (f"SELECT {WT._LIVE_COLS} FROM clusters WHERE {WT._TCOL} >= ? AND {WT._wl_sql()} "
                       f"ORDER BY {WT._TCOL} DESC, cluster_id DESC LIMIT 30000")
                rows = lc.execute(sql, (since,)).fetchall()
            except sqlite3.Error:
                rows = []
            finally:
                lc.close()
            batch = []
            for r in rows:
                try:
                    if not WT._public_row(r, False):
                        continue
                    it = WT._item(r, False, warm_budget=[0], compute=False)
                    if WT._item_junk_raw(it):
                        continue
                except Exception:
                    continue
                time.sleep(YIELD_S / 2)
                batch.append((it["id"], it["t"] or "", it.get("k"), it.get("g"), it.get("r"), "live", None, _tkey(it.get("h")), gen, time.time(),
                              json.dumps(it, separators=(",", ":")), None))
                if len(batch) >= 400:
                    with c:
                        c.executemany("INSERT OR REPLACE INTO items(id, t, k, g, r, src, sid, tkey, gen, at, j, row) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", batch)
                    n_live += len(batch); batch = []; time.sleep(0.05)
            if batch:
                with c:
                    c.executemany("INSERT OR REPLACE INTO items(id, t, k, g, r, src, sid, tkey, gen, at, j, row) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", batch)
                n_live += len(batch)
            if full and rows:
                with c:
                    c.execute("DELETE FROM items WHERE src='live' AND gen < ?", (gen,))
        if full:
            h = WT._hdb()
            if h is not None:
                try:
                    mt = str(int(os.path.getmtime(WT.HDB)))
                    have = c.execute("SELECT v FROM meta WHERE k='hist_mtime'").fetchone()
                    if not have or have[0] != mt:
                        rows = h.execute(f"SELECT {WT._ARCH_COLS} FROM stories WHERE watchlist IN (0,1) ORDER BY t DESC LIMIT 60000").fetchall()
                        batch = []
                        for r in rows:
                            try:
                                it = WT._item(r, True, warm_budget=[0])
                                if WT._item_junk_raw(it):
                                    continue
                            except Exception:
                                continue
                            if len(batch) % 20 == 0:
                                time.sleep(YIELD_S)
                            batch.append((it["id"], it["t"] or "", it.get("k"), it.get("g"), it.get("r"), "hist", None, None, gen, time.time(),
                                          json.dumps(it, separators=(",", ":")), None))
                            if len(batch) >= 1000:
                                with c:
                                    c.executemany("INSERT OR REPLACE INTO items(id, t, k, g, r, src, sid, tkey, gen, at, j, row) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", batch)
                                n_hist += len(batch); batch = []; time.sleep(0.05)
                        if batch:
                            with c:
                                c.executemany("INSERT OR REPLACE INTO items(id, t, k, g, r, src, sid, tkey, gen, at, j, row) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", batch)
                            n_hist += len(batch)
                        with c:
                            c.execute("DELETE FROM items WHERE src='hist' AND gen < ?", (gen,))
                            c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('hist_mtime', ?)", (mt,))
                finally:
                    h.close()
    finally:
        WT._TL.db_timeout = None
    ST["mirror_live"] = n_live if full else ST["mirror_live"]
    if n_hist: ST["mirror_hist"] = n_hist
    ST["last_mirror"] = time.time()
    if full: ST["last_full_mirror"] = time.time()
    _RC["at"] = 0
    return n_live, n_hist

def enrich(budget_s=0.6, n=30):
    """Place + 5 free Post-on-X tags for rows stored fast during the first pass (hub_place.locate costs ~15 ms a story,
    so the first pass skips it to fill every Type quickly; this pass adds it a few dozen rows at a time)."""
    import wire_timeline as WT
    c = _wdb()
    t0 = time.time(); done = 0
    rows = c.execute("SELECT id, j, row FROM items WHERE en = 0 ORDER BY t DESC LIMIT ?", (n,)).fetchall()
    ups = []
    for cid, j, rowj in rows:
        if time.time() - t0 > budget_s:
            break
        try:
            it = json.loads(j); row = json.loads(rowj) if rowj else {}
            title = row.get("title") or it.get("h") or ""
            summary = re.sub(r"^WHAT:\s*", "", row.get("brief") or "")
            loc = row.get("location") or ""
            if not loc:
                import hub_place as HP
                g = HP.locate(title, summary, "", (json.loads(row.get("families") or "[]") or [""])[0], row.get("lat"), row.get("lon"))
                if g and g.get("label"):
                    loc = g["label"][:200]; row["location"] = loc
                    if row.get("lat") is None and g.get("lat") is not None:
                        row["lat"], row["lon"] = g["lat"], g["lon"]; it["lat"], it["lon"] = g["lat"], g["lon"]
                    it["loc"] = WT._clean(loc)[:90]
                    if it.get("g") in ("gl", None):
                        it["g"] = _region(title, summary, loc, row.get("lat"), row.get("lon"), "gl")
            it["xu"] = WT._hub_xu(cid, it.get("h") or title, it.get("d") or summary, it.get("k"), loc) or it.get("xu")
            ups.append((json.dumps(it, separators=(",", ":")), json.dumps(row, separators=(",", ":")), it.get("g"), cid))
            time.sleep(YIELD_S * 3)
        except Exception:
            ups.append((j, rowj, None, cid))
        done += 1
    if ups:
        with c:
            c.executemany("UPDATE items SET j=?, row=?, g=COALESCE(?, g), en=1 WHERE id=?", ups)
    ST["enriched"] = ST.get("enriched", 0) + done
    return done

def prune(now=None):
    now = now or time.time()
    c = _wdb()
    with c:
        n = c.execute("DELETE FROM items WHERE src='rss' AND t < ? AND (k NOT IN (%s) OR t < ?)" % ",".join("?" * len(SPARSE)),
                      (_iso(now - KEEP_DAYS * 86400), *SPARSE, _iso(now - (SPARSE_DAYS + 30) * 86400))).rowcount
        tot = c.execute("SELECT COUNT(*) FROM items WHERE src='rss'").fetchone()[0]
        if tot > MAX_FEED_ROWS:
            n += c.execute("DELETE FROM items WHERE id IN (SELECT id FROM items WHERE src='rss' ORDER BY (k IN (%s)) ASC, t ASC LIMIT ?)"
                           % ",".join("?" * len(SPARSE)), (*SPARSE, tot - MAX_FEED_ROWS)).rowcount
    if n:
        _SEEN["ids"] = None
        ST["pruned"] += n
    return n

# ------------------------------------------------------------------ scheduler
_NEXT = {}

def _order_first_pass(srcs):
    """Round-robin by beat so every Type gets feeds in the first minute (starved beats first)."""
    import wire_timeline as WT
    groups = {}
    for s in srcs:
        b = s.get("beat") or _BEAT_OF_CAT.get((s.get("cat") or "").lower(), "") or "general"
        groups.setdefault(b, []).append(s)
    order = ["uap", "faith", "patents", "space", "cyber", "infra", "markets", "wreck", "hazard", "deaths", "scandal", "unrest", "people",
             "politics", "crime", "disease", "conflict", "weather", "quake", "other", "general"]
    keys = [k for k in order if k in groups] + [k for k in groups if k not in order]
    out = []
    while any(groups.get(k) for k in keys):
        for k in keys:
            if groups.get(k):
                out.append(groups[k].pop(0))
                if k == "general" and groups.get(k):
                    out.append(groups[k].pop(0))
    return out

def cycle(now=None, max_n=None, workers=None):
    """One scheduler step: fetch the due sources in parallel, ingest serially (one writer)."""
    now = now or time.time()
    srcs = catalog()
    if not _NEXT:
        c = _wdb()
        ok_at = dict(c.execute("SELECT id, ok_at FROM feeds WHERE ok_at IS NOT NULL").fetchall())
        import random
        for s in srcs:
            last = ok_at.get(s["id"])
            ev = max(EVERY_S, int(s.get("every") or 0))
            _NEXT[s["id"]] = (last + ev + random.uniform(0, 300)) if last and now - last < ev else now - random.uniform(0, 5)
    due = [s for s in srcs if _NEXT.get(s["id"], 0) <= now]
    if not due:
        return 0
    if not ST["hydrated"]:
        due = _order_first_pass(due)
    else:
        due.sort(key=lambda s: _NEXT.get(s["id"], 0))
    due = due[: (max_n or (20 if not ST["hydrated"] else 12))]
    c = _wdb()
    meta = {r[0]: (r[1], r[2]) for r in c.execute("SELECT id, etag, lm FROM feeds WHERE id IN (%s)" % ",".join("?" * len(due)), [s["id"] for s in due])}
    for s in due:
        _NEXT[s["id"]] = now + max(EVERY_S, int(s.get("every") or 0)) + (hash(s["id"]) % 240)
    def one(s):
        try:
            return s, _fetch(s, *meta.get(s["id"], (None, None))), None
        except Exception as ex:
            return s, None, ex
    t0 = time.time()
    with ThreadPoolExecutor(workers or (BOOT_WORKERS if not ST["hydrated"] else WORKERS)) as ex:
        results = list(ex.map(one, due))
    ST["fetched"] += len(results)
    for s, res, err in results:
        if err is not None:
            try: _feed_err(s, err, now)
            except Exception: pass
            continue
        try:
            ingest(s, res, time.time())
        except Exception as ex2:
            _SEEN["ids"] = None
            try: _feed_err(s, ex2, now)
            except Exception: pass
        time.sleep(0.01)
    ST["last_cycle_s"] = round(time.time() - t0, 1)
    ST["cycles"] += 1
    _RC["at"] = 0
    return len(results)

def _run():
    ST["started"] = time.time()
    try:
        _wdb()
    except Exception as ex:
        ST["err"] = ("db %s: %s" % (type(ex).__name__, ex))[:200]
        return
    # the first feed batches run before the first full mirror (the 2024-2026 archive is mostly quakes and weather), so the sparse Types
    # are filled first; the mirror follows about 20 s later
    last_full = time.time() - 880; last_inc = time.time(); last_prune = time.time()
    first_t0 = time.time()
    while True:
        try:
            if not on():
                time.sleep(30); continue
            now = time.time()
            if now - last_full > FULL_S:
                last_full = now; last_inc = now
                mirror(full=True)
            elif now - last_inc > 45:
                last_inc = now
                mirror(full=False)
            n = cycle()
            if not ST["hydrated"] and n == 0 and ST["cycles"] > 0:
                ST["hydrated"] = True; ST["first_pass_s"] = round(time.time() - first_t0, 1)
            if ST["hydrated"]:
                try:
                    enrich()
                except Exception as ex:
                    ST["err"] = ("enrich %s: %s" % (type(ex).__name__, ex))[:200]
            if now - last_prune > 3600:
                last_prune = now; prune()
            time.sleep(1.5 if (n and not ST["hydrated"]) else 3.0)
        except Exception as ex:
            ST["err"] = ("%s: %s" % (type(ex).__name__, ex))[:200]
            time.sleep(10)

def start():
    """Start the depth thread once (safe to call repeatedly)."""
    if not on():
        return False
    with _LK:
        t = ST["thread"]
        if t and t.is_alive():
            return True
        t = threading.Thread(target=_run, name="bn-wire-depth", daemon=True)
        ST["thread"] = t
        t.start()
    return True

def status():
    d = {k: v for k, v in ST.items() if k != "thread"}
    d["alive"] = bool(ST["thread"] and ST["thread"].is_alive())
    d["on"] = on()
    try:
        d["sources"] = len(catalog())
    except Exception:
        d["sources"] = None
    d["counts"] = counts()
    return d
