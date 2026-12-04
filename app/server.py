#!/usr/bin/env python3
"""blackout.network dashboard + scheduler (stdlib HTTP server)."""
import json, os, re, time, threading, secrets, hmac, sqlite3, traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timezone, timedelta
import scanner
import push
import jets
import display_links
import et_days

BASE = scanner.BASE
CONFIG = f"{BASE}/config.json"
NOTIFY = f"{BASE}/notify_settings.json"
PASSFILE = f"{BASE}/ADMIN_PASSCODE.txt"
PORT = int(os.environ.get("BLACKOUT_PORT", "8787"))
ALLOWED = [5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 300, 360]   # scan interval choices, 5 min to 6 h (t225)
REFRESH_COOLDOWN = 120   # manual scans: at most one per 2 minutes (t225)
wake = threading.Event()
jet_wake = threading.Event()
jet_state = {"running": False, "last": None}
state = {"last_scan": None, "last_result": None, "next_scan": None, "last_manual": 0, "scanning": False}
fails = {}   # ip -> [timestamps] of bad passcodes

def load_json(p, default):
    try:
        with open(p) as f: return {**default, **json.load(f)}
    except Exception: return dict(default)
def save_json(p, d, mode=0o644):
    tmp = p + ".tmp"
    with open(tmp, "w") as f: json.dump(d, f, indent=1)
    os.chmod(tmp, mode); os.replace(tmp, p)
def cfg(): return load_json(CONFIG, {"interval_minutes": 60, "push_min_rank": 7, "push_min_sources": 2})
NOTIFY_DEFAULT = {"phone": "", "channels": {"sms": False, "email": True, "app": True}, "updated": None}
def notify(): 
    d = load_json(NOTIFY, NOTIFY_DEFAULT); d["channels"] = {**NOTIFY_DEFAULT["channels"], **(d.get("channels") or {})}; return d
def passcode():
    if not os.path.exists(PASSFILE):
        fd = os.open(PASSFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f: f.write(secrets.token_urlsafe(12) + "\n")
    os.chmod(PASSFILE, 0o600)
    return open(PASSFILE).read().strip()
def mask(phone): return f"***-***-{phone[-4:]}" if phone and len(phone) == 10 else ""
def norm_phone(s):
    d = re.sub(r"[\s().\-]", "", s or "")
    if d.startswith("+1"): d = d[2:]
    elif d.startswith("1") and len(d) == 11: d = d[1:]
    if not re.fullmatch(r"[2-9]\d{2}[2-9]\d{6}", d): return None
    return d
def public_settings():
    n = notify()
    return {"phone_masked": mask(n.get("phone")), "phone_saved": bool(n.get("phone")), "channels": n["channels"], "updated": n.get("updated"),
            "delivery_status": {"app": "active: delivered as a message in the Grok Bot chat by the hourly check",
                                "email": "not yet deliverable: no email sending mechanism configured",
                                "sms": "not yet deliverable: no SMS gateway configured"}}

def run_scan(trigger):
    state["scanning"] = True
    try:
        r = scanner.scan(trigger)
        if r.get("status") != "busy":
            state["last_scan"] = time.time(); state["last_result"] = r
            try: r["push"] = push.push_new()          # push hook runs after every completed scan
            except Exception as ex: r["push"] = {"status": "error", "error": str(ex)[:200]}
        return r
    finally:
        state["scanning"] = False

def scheduler():
    # first scan at startup if stale
    c = scanner.db(); last = c.execute("SELECT finished FROM scans ORDER BY id DESC LIMIT 1").fetchone(); c.close()
    if last:
        state["last_scan"] = scanner.parse_t(last[0]).timestamp()
    while True:
        iv = cfg()["interval_minutes"] * 60
        due = (state["last_scan"] or 0) + iv
        state["next_scan"] = due
        if time.time() >= due:
            try: run_scan("scheduled")
            except Exception: traceback.print_exc()
            continue
        wake.wait(timeout=min(60, max(1, due - time.time())))   # re-check config at least every 60s
        wake.clear()

def jet_loop():
    """Jet sampler: every min(jet_sample_minutes [default 5], interval_minutes). Writes only jets.db; never touches threat scoring."""
    while True:
        c = cfg(); st = jets.settings(c)
        jet_state["running"] = True
        try: jet_state["last"] = jets.run_pass(c)
        except Exception: traceback.print_exc()
        finally: jet_state["running"] = False
        jet_wake.wait(timeout=st["sample_minutes"] * 60); jet_wake.clear()

def q(sql, args=()):
    # Nov 25 2026: a box sync swaps blackout.db; one /api/state read hit "database is locked". Retry briefly instead of a 500.
    for i in range(4):
        try:
            c = scanner.db()
            try: return [dict(r) for r in c.execute(sql, args)]
            finally: c.close()
        except sqlite3.OperationalError as ex:
            if "locked" not in str(ex) and "busy" not in str(ex) or i == 3:
                raise
            time.sleep(0.25 * (i + 1))

def clusters_out(rows):
    try:
        import story_display as SD
    except Exception:
        SD = None
    out = []
    for r in rows:
        r["families"] = json.loads(r["families"] or "[]"); r["links"] = json.loads(r["links"] or "[]")
        if SD:
            r = SD.apply(r)
            if not SD.visible(r):
                continue
        try:
            import story_writer as SW
            cid = r.get("cluster_id") or r.get("id")
            # published = has a stored write-up (desk / template / API). The listing gate (allow)
            # can be off during boot; the push feed must still skip unready items and retry later.
            r["published"] = bool(SW.has_writeup(cid))
            if not SW.allow(cid):
                continue
        except Exception:
            r.setdefault("published", True)
        out.append(r)
    return out

def api_state():
    now = scanner.now()
    days7 = et_days.et_last_days(7, now)
    cut = scanner.iso(et_days.et_window_start(7, now))
    main = clusters_out(q("SELECT * FROM clusters WHERE watchlist=0 AND COALESCE(event_time, first_seen)>=? ORDER BY score DESC, event_time DESC LIMIT 400", (cut,)))[:150]
    watch = clusters_out(q("SELECT * FROM clusters WHERE watchlist=1 AND COALESCE(event_time, first_seen)>=? ORDER BY score DESC, event_time DESC LIMIT 400", (cut,)))[:150]
    nwatch = q("SELECT COUNT(*) n FROM clusters WHERE watchlist=1")[0]["n"]
    # Volume + severity trend: ET calendar days ending today, never future event_time dates
    # (the old substr(...,1,10) used the UTC date prefix and a rolling 168h window, so the
    # home-page "7 days" charts showed Nov 4 through Nov 14 on Nov 11).
    raw = q("""SELECT COALESCE(event_time, first_seen) t, category, score, watchlist FROM clusters
               WHERE COALESCE(event_time, first_seen)>=?""", (cut,))
    vol, trend = et_days.bucket_volume_trend(raw, days7, scanner.HIGH)
    geo = q("SELECT cluster_id, lat, lon, score, title, category, watchlist FROM clusters WHERE lat IS NOT NULL AND COALESCE(event_time, first_seen)>=?", (cut,))
    try:
        import story_display as SD
        geo = [SD.apply(r) for r in geo if SD.visible(r)]
        try:
            import story_writer as SW
            geo = [r for r in geo if SW.allow(r.get("cluster_id"))]
        except Exception:
            pass
    except Exception:
        pass
    health = q("SELECT * FROM source_health ORDER BY ok DESC, name")
    scans = q("SELECT * FROM scans ORDER BY id DESC LIMIT 10")
    pub = ""
    try: pub = open(f"{BASE}/PUBLIC_URL.txt").read().strip()
    except Exception: pass
    return {"generated": scanner.iso(scanner.now()), "high_threshold": scanner.HIGH, "main": main, "watchlist": watch, "watchlist_count": nwatch,
            "volume": vol, "trend": trend, "geo": geo, "sources": health, "scans": scans,
            "interval_minutes": cfg()["interval_minutes"], "allowed_intervals": ALLOWED,
            "next_scan": scanner.iso(datetime.fromtimestamp(state["next_scan"], timezone.utc)) if state["next_scan"] else None,
            "scanning": state["scanning"], "settings": public_settings(), "public_url": pub}

ITEM_TITLE_MAX = 200   # cap per headline (chars)
ITEM_MAX_PER_CLUSTER = 12
def api_state_items():
    """Read-only companion to /api/state: each listed cluster's own items (headline, source, family, URL, published time).
    Same cluster set as /api/state (top 150 main + top 150 watchlist, last 7 days). Newest first, capped per cluster.
    Adds a new endpoint only; /api/state is unchanged."""
    cut = scanner.iso(scanner.now() - timedelta(days=7)); out = {}
    ids = []
    try:
        import story_writer as SW
        allow = SW.allow
    except Exception:
        allow = lambda cid, *a, **k: True
    for w in (0, 1):
        n = 0
        for r in q("SELECT cluster_id FROM clusters WHERE watchlist=? AND COALESCE(event_time, first_seen)>=? ORDER BY score DESC, event_time DESC LIMIT 400", (w, cut)):
            if allow(r["cluster_id"]):
                ids.append(r["cluster_id"]); n += 1
                if n >= 150: break
    for i in range(0, len(ids), 200):
        chunk = ids[i:i + 200]
        rows = q(f"SELECT cluster_id, source, family, title, source_url, event_time, first_seen, official FROM alerts WHERE cluster_id IN ({','.join('?' * len(chunk))}) ORDER BY first_seen DESC", chunk)
        for r in rows:
            lst = out.setdefault(r["cluster_id"], [])
            if len(lst) >= ITEM_MAX_PER_CLUSTER: continue
            t = " ".join((r["title"] or "").split())
            lst.append({"title": t[:ITEM_TITLE_MAX], "source": r["source"], "family": r["family"], "url": r["source_url"],
                        "published": r["event_time"], "first_seen": r["first_seen"], "official": int(r["official"] or 0)})
    return {"generated": scanner.iso(scanner.now()), "title_max": ITEM_TITLE_MAX, "per_cluster_max": ITEM_MAX_PER_CLUSTER, "items": out}

# ---- add-on modules (Story Arcs, ...): separate files listed in addons.py, hot-reloaded on change ----
import importlib
_addon_mods = {}
_addon_lock = threading.Lock()
def _addon_mod(name):
    mt = os.path.getmtime(f"{BASE}/{name}.py")
    with _addon_lock:
        m = _addon_mods.get(name)
        if m is None or m[0] != mt:
            mod = importlib.reload(m[1]) if m else importlib.import_module(name)
            _addon_mods[name] = (mt, mod)
        return _addon_mods[name][1]
def addon_for(path):
    try: routes = _addon_mod("addons").ROUTES
    except Exception: traceback.print_exc(); return None
    for pre, name in routes.items():
        if path == pre or path.startswith(pre + "/"): return _addon_mod(name)
    return None

# "Report a problem" widget (reports.py): added to every HTML page that doesn't already load it (dashboard.html loads it itself).
_RW = b'<link rel="stylesheet" href="/api/report/app.css"><script src="/api/report/app.js" defer></script>'
# PWA / home-screen support + site title (pwa.py, static/pwa/): every full HTML page served through send() gets the manifest, icons,
# iOS/Android web-app meta tags and the install guide in its <head>, and the public title "BLACKOUT.NETWORK · Global threat monitoring" (Compliance format, TM never R) (tagline Nov 1; never shown without the brand).
SITE_TITLE = "BLACKOUT.NETWORK · Global threat monitoring".encode("utf-8")
# Light/dark theme (t323): set data-theme on <html> before first paint (saved choice, else the OS setting) + preload the self-hosted fonts.
THEME_HEAD = (b'<script>(function(){var d=document.documentElement,t;try{t=localStorage.getItem("bn_theme")}catch(e){}'
              b't="dark";'
              b'd.setAttribute("data-theme",t);d.style.colorScheme=t;var m=document.querySelector(\'meta[name="theme-color"]\');if(m)m.content="#05060a"})()</script>'
              b'<link rel="icon" type="image/svg+xml" href="/img/favicon.svg?v=b2">'
              b'<link rel="preload" href="/fonts/montserrat-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>'
              b'<link rel="preload" href="/fonts/inter-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>')
_BRANDED = b"BLACKOUT.NETWORK"
PWA_HEAD = (b'<link rel="manifest" href="/manifest.webmanifest?v=b2"><link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png?v=b2">'
            b'<link rel="icon" type="image/png" sizes="32x32" href="/icons/icon-32.png?v=b2"><link rel="icon" type="image/png" sizes="16x16" href="/icons/icon-16.png?v=b2">'
            b'<meta name="theme-color" content="#05060a"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">'
            b'<meta name="apple-mobile-web-app-title" content="BLACKOUT"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
            b'<link rel="icon" type="image/png" sizes="96x96" href="/icons/icon-96-v2.png?v=b2"><link rel="icon" type="image/png" sizes="192x192" href="/icons/icon-192-v2.png?v=b2">'   # BN favicons, new names so Google's favicon cache (YouTube channel links) refetches
            b'<link rel="icon" href="/favicon.ico?v=b2" sizes="48x48"><link rel="mask-icon" href="/img/safari-pinned-tab.svg?v=b2" color="#0B0D10">'   # BN master tile icon set (t333)
            b'<meta name="msapplication-TileColor" content="#0B0D10"><meta name="msapplication-TileImage" content="/icons/icon-mstile-150.png?v=b2">'
            b'<link rel="stylesheet" href="/install-guide.css"><script src="/install-guide.js" defer></script>')
ALERTS_HEAD = b'<link rel="stylesheet" href="/alerts.css"><script src="/alerts.js" defer></script>'   # Alerts bell + panel (webpush.py, t341)
PROGRESS_HEAD = b'<link rel="stylesheet" href="/bn-progress.css"><script src="/bn-progress.js" defer></script>'   # t480 shared search progress bar
GROWTH_HEAD = b'<link rel="stylesheet" href="/api/growth/app.css"><script src="/api/growth/app.js" defer></script>'   # growth.py: share/follow/visual Wire cards (Nov 1)
_OLD_TAGLINES = [b"The world's threats, scored and sourced, before cable news catches up.", b"The world&#x27;s threats, scored and sourced, before cable news catches up.",
                 b"The world&#39;s threats, scored and sourced, before cable news catches up."]
_DASH_FALLBACK = (b'<header class="bn-top" id="bn_topbar"><div class="bn-tbar"><a class="bn-logo" href="/"><span class="bn-word bnt-wm" aria-label="BLACKOUT.NETWORK">blackout.network</span></a></div>'
                  b'<div class="bn-pop" id="bn_settings" hidden><div class="ctl"><span id="status">loading\xe2\x80\xa6</span><button class="pri" id="refresh">Manual refresh</button>'
                  b'<label>Scans every <select id="interval"></select></label><span id="msg"></span></div></div></header>')
def dashboard_page():
    """dashboard.html with the shared top bar + sidebar (sitenav.py, t320/t321) in place of <!--BN_TOP-->."""
    b = open(f"{BASE}/dashboard.html", "rb").read()
    try:
        import sitenav
        top = sitenav.dashboard_top().encode("utf-8")
    except Exception:
        traceback.print_exc(); top = _DASH_FALLBACK
    b = b.replace(b"<!--BN_TOP-->", top, 1)
    if os.environ.get("BN_TIPS", "0") != "1":   # Nov 17 2026: Support Us / tips tab hidden; markup kept in dashboard.html between BN_TIPS markers
        b = re.sub(rb"<!--BN_TIPS-->.*?<!--/BN_TIPS-->", b"", b, flags=re.S)
        b = re.sub(rb"/\*BN_TIPS\*/.*?/\*/BN_TIPS\*/", b"", b, flags=re.S)
    if os.environ.get("BN_APPLE", "1") != "0":   # apple_style_v1 homepage (apple_v1.py): shown on "/" with no tab hash; the dashboard stays below, hidden
        try:
            import sitenav
            b = b.replace(b"<main id=\"tab-threat\">", _addon_mod("apple_v1").home_html(sitenav).encode("utf-8") + b"<main id=\"tab-threat\">", 1)
        except Exception: traceback.print_exc()
    try:   # design v3: Top of mind + What's coming bands at the top of The Wire (hidden when their data files are missing)
        b = b.replace(b"<!--BN_V3_WIRE-->", _addon_mod("design_v3").wire_html().encode("utf-8"), 1)
    except Exception: traceback.print_exc()
    try:   # JSON-LD NewsMediaOrganization (sameAs X + YouTube) + WebSite/SearchAction on the home page (growth.py)
        ld = _addon_mod("growth").home_ld_tag(); i = b.find(b"</head>")
        if i > 0 and b"application/ld+json" not in b[:i]: b = b[:i] + ld + b[i:]
    except Exception: traceback.print_exc()
    return b

def live_page():
    """/live (Nov 17 2026 new theme): the dashboard that used to be "/", every tab unchanged (/live#wire, /live#heatmap ...).
    With no tab hash it opens on the new live overview (theme.live_overview_html, real data from /api/live/summary)
    followed by the existing home sections."""
    b = dashboard_page()
    b = b.replace(b'<link rel="canonical" href="https://blackout.network/">', b'<link rel="canonical" href="https://blackout.network/live">', 1)
    b = b.replace(b'<meta property="og:url" content="https://blackout.network/">', b'<meta property="og:url" content="https://blackout.network/live">', 1)
    b = b.replace(b'https://blackout.network/og/home.png?v=5', b'https://blackout.network/og/live.png?v=5')
    try:
        ov = _addon_mod("theme").live_overview_html().encode("utf-8")
        k = b.find(b'<h1 class="bna-vh">')
        k = b.find(b"</h1>", k) + 5 if k >= 0 else -1
        if k > 4: b = b[:k] + ov + b[k:]
    except Exception: traceback.print_exc()
    try:   # Latest tab heroes (theme.tab_hero_html, BN_TAB_HERO): sits right above the tab page head; tabhero.js shows it on Latest tabs only
        th = _addon_mod("theme").tab_hero_html().encode("utf-8")
        j = b.find(b'<div class="bn-pagehead">')
        if th and j >= 0: b = b[:j] + th + b[j:]
    except Exception: traceback.print_exc()
    return b

def new_home_on():
    return os.environ.get("BN_NEW_HOME", "1").strip() != "0"

# GA4 (seo/batch-1; Compliance 2026-11-01_privacy-ga4.md + 2026-11-01_global-legal-gap.md): Google Analytics 4 (G-KND6CPBB1X), opt-out model.
# gtag.js is never loaded for: visitors in the EEA/UK/CH (CF-IPCountry, read here and not stored; no consent banner); visitors whose country is
# unknown when the browser time zone starts with "Europe/"; GPC or DNT; or a /privacy-choices opt-out (localStorage bn_analytics=denied).
# Consent Mode v2 defaults keep all ad signals denied. Google signals and ad personalization off, 13-month cookie expiry, tokens/emails stripped
# from page_location. Every full HTML page also gets "Cookie Policy" and "Your Privacy Choices" footer links. Inserted once; fragments untouched.
GA4_ID = b"G-KND6CPBB1X"
EU_REGION = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH".split())
GA_JS = r"""(function(){
window.dataLayer=window.dataLayer||[];window.gtag=window.gtag||function(){dataLayer.push(arguments);};var gtag=window.gtag;
var BN_GA_ID='G-KND6CPBB1X',PV=window.BN_POLICY_V||'',BV=1,MAXAGE=183*864e5;
function ls(k,v){try{if(v===undefined)return localStorage.getItem(k);if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v);}catch(e){return null;}}
function tz(){try{return Intl.DateTimeFormat().resolvedOptions().timeZone||'';}catch(e){return '';}}
/* seo/batch-1 consent (owner direction, Nov 1; Compliance banner spec A): EEA/UK/CH by CF-IPCountry; header missing -> browser
   timezone (Europe/* = consent region); timezone unknown too -> consent region. There GA loads only after "Accept analytics". */
var R=window.BN_GA_REGION,Z=tz();
var CR=R==='eu'||(R!=='ok'&&(Z===''||Z.indexOf('Europe/')===0));
var gpc=navigator.globalPrivacyControl===true, dnt=navigator.doNotTrack==='1'||window.doNotTrack==='1'||navigator.msDoNotTrack==='1';
function consent(){try{var c=JSON.parse(ls('bn_consent')||'null');if(!c||(c.choice!=='granted'&&c.choice!=='denied'))return null;
if(c.policy_version!==PV||c.banner_version!==BV||!(Date.now()-Date.parse(c.timestamp)<MAXAGE))return null;return c;}catch(e){return null;}}
function logConsent(choice){var c={choice:choice,timestamp:new Date().toISOString(),policy_version:PV,banner_version:BV,region:CR?'consent':'other'};ls('bn_consent',JSON.stringify(c));return c;}
function isStaff(){if(/[?&]internal=0(&|$)/.test(location.search))return false;
if(window.BN_GA_SKIP==='internal'||window.BN_GA_SKIP==='internal_ip')return true;
return (/(^|;\s*)bn_internal=1(;|$)/.test(document.cookie)||/[?&]internal=1(&|$)/.test(location.search)||/BlackoutNetwork-Internal/i.test(navigator.userAgent||''));}
function why(){if(isStaff())return (window.BN_GA_SKIP==='internal_ip')?'internal_ip':'internal';if(gpc)return 'gpc';if(dnt)return 'dnt';if(ls('bn_analytics')==='denied')return 'optout';
if(CR){var c=consent();if(!c)return 'consent_pending';if(c.choice!=='granted')return 'consent_denied';}return '';}
var skip=why();window.BN_GA_SKIP=skip;window.BN_CONSENT_REGION=CR;
gtag('consent','default',{ad_storage:'denied',ad_user_data:'denied',ad_personalization:'denied',analytics_storage:(CR||skip)?'denied':'granted',functionality_storage:'granted',security_storage:'granted'});
/* compliance 2026-11-02: one shared sanitizer (window.bnPII / bnSanitize) for bnTrack, bn-ga-events.js and page_location. Drops: emails,
   phone numbers, any run of 9+ digits, street addresses (house number + street word), PO Box, US ZIP+4. Tested on decoded text. */
/* G1/G2 (Compliance 2026-11-02): phone part replaced with the spec pattern (catches (407) 555-1234, +44 20 7946 0958, +1-407-555-1234,
   407.555.1234); address suffixes extended per spec plus trail/route/pike/crossing/run/path/row/sr/cr; Apt/Suite/Ste/Unit forms. */
/* G-fixes-2: + SSN shapes (123-45-6789, 123 45 6789) and precise lat,lon pairs (3+ decimals; 1-2 decimals kept). */
var PII=/@|%40|\b\d{3}[\s.\-]\d{2}[\s.\-]\d{4}\b|-?\d{1,2}\.\d{3,}\s*,?\s*-?\d{1,3}\.\d{3,}|(?:\+?\d{1,3}[\s.\-]?)?\(?\d{2,4}\)?[\s.\-]?\d{3,4}[\s.\-]?\d{3,4}|\d{9,}|\bp\.?\s*o\.?\s*box\b|\b\d{5}-\d{4}\b|\b(?:apt|suite|ste|unit)\s*#?\s*\d+|\b\d{1,6}[a-z]?\s+(?:[a-z0-9.'\-]+\s+){0,4}(?:st|street|ave|avenue|rd|road|blvd|boulevard|ln|lane|dr|drive|ct|court|way|pl|place|hwy|highway|pkwy|parkway|ter|terrace|cir|circle|trl|trail|loop|sq|square|plz|plaza|apt|suite|ste|unit|run|path|row|crossing|xing|pike|route|rte)\b|\b\d{1,6}\s+(?:highway|hwy|route|rte|sr|cr|state\s+road|county\s+road)\s*-?\d+\b|\b(?:sr|cr)[\s\-]?\d{1,4}\b/i;
function dec(v){try{return decodeURIComponent(String(v).replace(/\+/g,' '));}catch(e){return String(v);}}
window.bnPII=function(v){return typeof v==='string'&&(PII.test(v)||PII.test(dec(v)));};
/* site-generated ids (item_id, transaction_id, story_id): exempt from the digit rules (phone / 9+ digits) only when strictly id-shaped and
   containing at least one letter (pure-digit values stay filtered, so a phone number can't pass as an id). Free-text fields never exempt. */
var IDK={item_id:1,transaction_id:1,story_id:1};
window.bnIdOK=function(k,v){return !!IDK[k]&&typeof v==='string'&&/[a-z]/i.test(v)&&(/^[0-9a-f]{8,40}$/i.test(v)||/^[A-Za-z0-9_-]{6,64}$/.test(v));};
window.bnSanitize=function(v,k){return (window.bnPII(v)&&!window.bnIdOK(k,v))?undefined:v;};
/* page_location: place (/crime GET form), term, address, name, phone and tokens always removed. Site-search params q (/?q= SearchAction
   deep link), s, search, query are KEPT when the decoded value passes bnPII (GA site-search report) and dropped when not; any other
   param whose name/value looks like PII removed; newsletter token routes lose the whole query; the #fragment (#search=<q>) is never sent. */
/* G3: /report-status/<ref> (status.js pushState) and ?id= lose the reference ID; id/rid/ref removed everywhere. G4: same cleaner is used for
   page_referrer, which also loses key/code/session/auth/sid/state/password/sig params. */
var BN_STRIP=['token','email','e','zip','q_email','internal','place','term','address','name','phone','id','rid','ref','key','api_key','code','session','session_id','sessionid','sid','auth','auth_token','access_token','state','password','pass','sig','signature','otp'];
function bnCleanUrl(u){try{var url=new URL(u,location.href);
if(/^\/report-status(\/|$)/.test(url.pathname)){url.pathname='/report-status/';url.search='';}
var del=[];url.searchParams.forEach(function(v,k){if(BN_STRIP.indexOf(k.toLowerCase())>=0||window.bnPII(v)||window.bnPII(k)||/token|session|auth|secret|passw|email|^(id|rid|ref|key|api_key|code|sid|state|sig|signature|otp|pass)$/i.test(k))del.push(k);   /* case-insensitive (G-fixes-2) */});del.forEach(function(k){url.searchParams.delete(k);});
if(/^\/newsletter\/(confirm|unsubscribe|manage|breaking_off|stop_tracking|follow|unfollow)/.test(url.pathname))url.search='';url.hash='';return url.toString();}catch(e){return location.origin+location.pathname;}}
/* content_group (seo/batch-1): one of Home, Wire, Midterms, Solar, Weather, Preppers, Bushcraft, Network, Gov, Alerts, Stats, Legal */
var TABG={threat:'Wire',wire:'Wire',noise:'Wire',thread:'Wire',bcast:'Wire',broadcasts:'Wire',streams:'Wire',radio:'Wire',ai:'Wire',heatmap:'Wire',trends:'Wire',
finance:'Wire',jets:'Wire',spacex:'Wire',intel:'Wire',ranked:'Wire',figures:'Wire',sources:'Wire',net:'Network',network:'Network',grid:'Network',
solar_seismic:'Solar',solar:'Solar',weather:'Weather',midterms:'Midterms',politics:'Gov',gunlaws:'Gov',gov:'Gov',government:'Gov',
preppers:'Preppers',res:'Preppers',resources:'Preppers',med:'Preppers',medical:'Preppers',maps:'Preppers',bush:'Bushcraft',bushcraft:'Bushcraft'};
function tabKey(){var h=(location.hash||'').slice(1).split(/[\/=?&]/)[0].toLowerCase();return TABG[h]?h:'';}
function bnGroup(k){var p=location.pathname.toLowerCase();
if(/^\/(wire|story)(\/|$)/.test(p))return 'Wire';if(/^\/(midterms|elections?)\/?$/.test(p))return 'Midterms';
if(/^\/(privacy|cookies|cookie-policy|privacy-choices|do-not-sell|tos|terms)\/?$/.test(p))return 'Legal';
if(/^\/(stats|report-status)\/?$/.test(p))return 'Stats';if(/^\/(alerts|crime)(\/|$)/.test(p))return 'Alerts';
if(p==='/'||p===''||p==='/live'){k=k||tabKey();return k?TABG[k]:'Home';}
var s=p.split('/')[1];return TABG[s]||'Home';}
window.bnContentGroup=bnGroup;
/* G-fixes-2: /crime titles echo the geocoder label ('Crime in <place>'), which for international or free-text lookups can be user-typed text,
   so /crime always reports a generic page_title. */
function bnTitle(){return /^\/crime(\/|$)/.test(location.pathname)?'Crime lookup | BLACKOUT.NETWORK':document.title;}
function bnLoadGA(){if(window.bnGALoaded||window.BN_GA_SKIP||isStaff())return;window.bnGALoaded=true;var s=document.createElement('script');s.async=true;
s.src='https://www.googletagmanager.com/gtag/js?id='+BN_GA_ID;document.head.appendChild(s);gtag('js',new Date());
var gc={page_title:bnTitle(),allow_google_signals:false,allow_ad_personalization_signals:false,cookie_expires:34128000,page_location:bnCleanUrl(location.href),content_group:bnGroup()};
if(document.referrer)gc.page_referrer=bnCleanUrl(document.referrer);   /* G4: every referrer cleaned (same-site token pages included) */
/* CD-34: staff/QA (bn_internal=1, ?internal=1, BlackoutNetwork-Internal, or a trusted internal IP via window.BN_GA_SKIP)
   never load gtag at all. traffic_type=internal was not suppressing Realtime, so those hits are skipped instead. */
gtag('config',BN_GA_ID,gc);gtag('set',{page_title:bnTitle()});}
/* Events (seo/batch-1, spec in ga4-events.md): sent only when GA is loaded and allowed. Nothing is queued while GA is skipped
   (EEA/UK/CH, Europe/ timezone, GPC, DNT, opt-out), and nothing that looks like an email or phone number is ever sent. */
window.bnTrack=function(name,p){if(!window.bnGALoaded||window.BN_GA_SKIP)return false;var o={};p=p||{};
for(var k in p){if(!Object.prototype.hasOwnProperty.call(p,k))continue;var v=p[k];if(v==null||v==='')continue;
if(typeof v==='string'){if(window.bnPII(v)&&!window.bnIdOK(k,v))continue;v=v.slice(0,100);}else if(typeof v!=='number'&&typeof v!=='boolean')continue;o[k]=v;}
o.content_group=o.content_group||bnGroup();o.page_title=bnTitle();gtag('event',name,o);return true;};
var T=window.bnTrack;
function killGA(){window['ga-disable-'+BN_GA_ID]=true;gtag('consent','update',{analytics_storage:'denied'});
document.cookie.split(';').forEach(function(c){var n=c.split('=')[0].trim();if(n==='_ga'||n.indexOf('_ga_')===0){document.cookie=n+'=; Max-Age=0; path=/; domain=.blackout.network';document.cookie=n+'=; Max-Age=0; path=/';document.cookie=n+'=; Max-Age=0; path=/; domain='+location.hostname;}});}
window.bnSetAnalytics=function(choice){
if(choice==='denied'){if(CR)logConsent('denied');else ls('bn_analytics','denied');window.BN_GA_SKIP=why()||'optout';killGA();}
else{ls('bn_analytics',null);if(CR)logConsent('granted');window.BN_GA_SKIP=why();if(!window.BN_GA_SKIP){window['ga-disable-'+BN_GA_ID]=false;gtag('consent','update',{analytics_storage:'granted'});bnLoadGA();}}
if(window.bnConsentUI)window.bnConsentUI.sync();};
window.bnConsent=function(){return {region:CR?'consent':'other',skip:window.BN_GA_SKIP,record:consent(),gpc:gpc,dnt:dnt};};
bnLoadGA();
/* hooks are always installed; bnTrack drops everything until GA has loaded with consent, so nothing is queued */
function cat(){var s=document.getElementById('bn_story');if(s)return s.getAttribute('data-cat')||'';var b=document.querySelector('.tabs button.on[data-tab]');return tabKey()||(b&&b.getAttribute('data-tab'))||bnGroup().toLowerCase();}
function storyMeta(root){root=root||document.getElementById('bn_story');if(!root){var c=document.querySelector('article.acc.open,[data-cid].open,#m3_card[data-cid]');root=c||null;}if(!root)return {};var o={},rk=parseInt(root.getAttribute('data-rank'),10),cat=root.getAttribute('data-cat')||'',id=(root.getAttribute('data-story-id')||root.getAttribute('data-cid')||root.getAttribute('data-id')||'').slice(0,80),src=(root.getAttribute('data-source')||'').slice(0,100),reg=(root.getAttribute('data-region')||'').slice(0,100);if(cat)o.content_category=cat;if(!isNaN(rk))o.story_rank=rk;if(id)o.story_id=id;if(src)o.content_source=src;if(reg)o.content_region=reg;return o;}
function platform(){var ua=navigator.userAgent||'';var ios=/iPhone|iPad|iPod/.test(ua)||(/Macintosh/.test(ua)&&navigator.maxTouchPoints>1);
var sa=false;try{sa=matchMedia('(display-mode: standalone)').matches||navigator.standalone===true;}catch(e){}
return (ios?'ios':/Android/i.test(ua)?'android':'desktop')+(sa?'_app':'_web');}
var lastTab='';
/* G4: #search=<q> and /report-status/<ref> never reach GA: page_location is re-set clean on every hash/history change (before and after
   pushState/replaceState). Recommend also turning off Enhanced Measurement > Page views > "Page changes based on browser history events". */
/* !!! DEPLOY REQUIREMENT (G-fixes-2): this commit sends its own clean SPA page_view. GA4 Admin > Data streams > Enhanced measurement >
   Page views > "Page changes based on browser history events" MUST be switched OFF in the same deploy, or SPA page views double-count and
   GA's own history page_view could still carry an uncleaned URL. Live Admin change: awaiting Matt's yes via CoS. !!!
   bnReLoc: re-sets the clean page_location and sends one page_view per NEW cleaned URL (deduplicated back-to-back; never on initial load,
   which config covers). Respects consent (bnGALoaded && !BN_GA_SKIP) and BN_GA_OFF (whole script absent). */
var bnLastPV=bnCleanUrl(location.href);
function bnReLoc(){var c=bnCleanUrl(location.href);gtag('set',{page_location:c,page_title:bnTitle()});
if(c===bnLastPV)return;bnLastPV=c;if(!window.bnGALoaded||window.BN_GA_SKIP)return;gtag('event','page_view',{page_location:c,page_title:bnTitle(),content_group:bnGroup()});}
['pushState','replaceState'].forEach(function(m){try{var o=history[m];if(!o||o.bnWrapped)return;history[m]=function(st,t,u){if(u!=null){try{gtag('set',{page_location:bnCleanUrl(String(u))});}catch(x){}}var r=o.apply(this,arguments);bnReLoc();return r;};history[m].bnWrapped=1;}catch(e){}});
window.addEventListener('hashchange',function(){bnReLoc();gtag('set',{content_group:bnGroup()});},true);
window.addEventListener('popstate',function(){bnReLoc();gtag('set',{content_group:bnGroup()});},true);
document.addEventListener('click',function(e){var t=e.target;if(!t||!t.closest)return;
var b=t.closest('.tabs button[data-tab]');if(b){var k=b.getAttribute('data-tab');if(k&&k!==lastTab){lastTab=k;var g=bnGroup(TABG[k]?k:'');gtag('set',{content_group:g});T('tab_view',{content_category:k,content_group:g});}return;}
if(t.closest('.tab-ref,#refresh,[data-bn-refresh]')){T('refresh_click',{});return;}
var a=t.closest('a[href]');
if(a&&(a.hasAttribute('data-affiliate')||/(^|\s)sponsored(\s|$)/.test(a.getAttribute('rel')||''))){var h='';try{h=new URL(a.href).hostname.replace(/^www\./,'');}catch(x){}T('affiliate_click',{partner:a.getAttribute('data-affiliate')||h});return;}
var sh=t.closest('.bng-share .bng-copy,.bng-share .bng-native,.bng-share a[href*="/intent/"]');
if(sh){var sm=storyMeta(sh);sm.method=sh.classList.contains('bng-copy')?'copy_link':sh.classList.contains('bng-native')?'native':'x';if(!sm.content_category)sm.content_category=cat();T('share',sm);return;}
if(t.closest('.bn-theme-bar,.bn-theme-row,[data-bn-theme]')){setTimeout(function(){T('settings_change',{setting:'theme',value:document.documentElement.getAttribute('data-theme')||'toggle'});},0);}
},true);
document.addEventListener('change',function(e){var el=e.target;if(!el||!el.closest)return;
if(el.classList&&el.classList.contains('bntr-sel')){T('translate_language',{language_code:el.value});return;}
if(!el.closest('#bn_settings'))return;var ty=(el.type||'').toLowerCase();if(/^(text|email|tel|password|search|hidden|url)$/.test(ty)||el.tagName==='TEXTAREA')return;
T('settings_change',{setting:el.id||el.name||'setting',value:ty==='checkbox'?(el.checked?'on':'off'):String(el.value)});},true);
document.addEventListener('toggle',function(e){var d=e.target;if(!d||d.tagName!=='DETAILS'||!d.open||!d.hasAttribute('data-bn-expand'))return;if(d.hasAttribute('data-bn-bulk')){d.removeAttribute('data-bn-bulk');return;}T('expand',{content_category:d.getAttribute('data-cat')||cat(),item:(d.getAttribute('data-item')||'').slice(0,100)});},true);
var played=[];document.addEventListener('play',function(e){var m=e.target;if(!m||!/^(AUDIO|VIDEO)$/.test(m.tagName)||played.indexOf(m)>=0)return;played.push(m);
var c=m.closest&&m.closest('[data-station],.rd-card,.bnp,.card,section');var n=(m.getAttribute('data-station')||(c&&(c.getAttribute('data-station')||((c.querySelector('b,h3,h2')||{}).textContent)))||m.getAttribute('aria-label')||'').trim();
T('broadcast_play',{station:n||'unknown'});},true);
try{if(window.PushManager&&PushManager.prototype.subscribe&&!PushManager.prototype.subscribe.bnWrapped){var ps=PushManager.prototype.subscribe;
PushManager.prototype.subscribe=function(){return ps.apply(this,arguments).then(function(s){T('push_subscribe',{platform:platform()});T('push_optin',{platform:platform()});return s;});};PushManager.prototype.subscribe.bnWrapped=1;}}catch(e){}
try{var f0=window.fetch;if(f0&&!f0.bnWrapped){window.fetch=function(input,init){var u=typeof input==='string'?input:(input&&input.url)||'';var r=f0.apply(this,arguments);
if(/\/api\/newsletter\/subscribe(\?|$)/.test(u)&&init&&String(init.method||'').toUpperCase()==='POST'){var src='form';try{src=String(JSON.parse(init.body).source||'form');}catch(x){}
r.then(function(res){if(res&&res.ok){var loc=location.pathname==='/live'?'home'+(tabKey()?'_'+tabKey():''):location.pathname==='/'?'intro':location.pathname.replace(/^\/+|\/+$/g,'').replace(/\/[0-9a-f]{16}$/,'').replace(/\//g,'_');
var p={signup_source:src,form_location:loc||'home'};T('newsletter_signup',p);T('generate_lead',p);}},function(){});}
return r;};window.fetch.bnWrapped=1;}}catch(e){}
function onReady(){var p=location.pathname,st=document.getElementById('bn_story');
var ok=document.querySelector('.nl-result.ok h2');if(/^\/newsletter\/confirm\/?$/.test(p)&&ok&&/Subscription confirmed/.test(ok.textContent))T('newsletter_confirm',{});
if(st&&/^\/wire\/(?:h-)?[0-9a-f]{8,}\/?$/.test(p)){var sm=storyMeta(st);T('story_view',sm);
if(/[?&]utm_(source=push|medium=alert)/.test(location.search))T('alert_view',{alert_severity:st.getAttribute('data-tier')||'',content_category:sm.content_category||''});}
/* Dec 1 2026 (Matt t2213u): newsletter landings. GA4 already takes source/medium/campaign/content from the utm_* in page_location;
   this adds one newsletter_click event (campaign + section/story id only, sanitized) so GA4 can report clicks per brief and per story. */
try{var nq=new URLSearchParams(location.search),nf=function(v){return String(v||'').toLowerCase().replace(/[^a-z0-9_-]+/g,'_').slice(0,80);};
if(nq.get('utm_source')==='newsletter'&&nq.get('utm_medium')==='email'&&!window.bnNlClick){window.bnNlClick=1;T('newsletter_click',{newsletter_campaign:nf(nq.get('utm_campaign')),newsletter_content:nf(nq.get('utm_content'))});}}catch(e){}
if(window.bnShare&&!window.bnShare.bnWrapped){var s0=window.bnShare;window.bnShare=function(){var sm=storyMeta();sm.method=navigator.share?'native':'copy_link';if(!sm.content_category)sm.content_category=cat();T('share',sm);return s0.apply(this,arguments);};window.bnShare.bnWrapped=1;}}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',onReady);else onReady();
/* ---- cookie consent banner (consent region; reopened anywhere by footer "Cookie settings" or [data-bn-cookie-settings]) ---- */
var CSS='#bn_cb{position:fixed;left:0;right:0;bottom:0;z-index:4950;box-sizing:border-box;padding:18px 20px calc(18px + env(safe-area-inset-bottom));background:rgba(5,6,10,.94);color:#F5F5F7;border-top:1px solid rgba(255,255,255,.12);font:13px/1.5 Inter,system-ui,-apple-system,"Segoe UI",sans-serif;backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px)}'
+'#bn_cb .bn-cb-in{max-width:980px;margin:0 auto;display:flex;flex-direction:column;gap:14px}'
+'#bn_cb p{margin:0}#bn_cb b.bn-cb-h{font:600 11px/1 Inter,system-ui,sans-serif;letter-spacing:.16em;text-transform:uppercase;color:#F5F5F7;display:block;margin-bottom:8px}'
+'#bn_cb .bn-cb-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}'
+'#bn_cb .bn-cb-btn{flex:1 1 0;min-width:0;min-height:44px;padding:0 18px;border-radius:999px;border:1px solid #F2F2F4;background:transparent;color:#F2F2F4;font:600 11px/1 Inter,system-ui,sans-serif;letter-spacing:.14em;text-transform:uppercase;cursor:pointer}'
+'#bn_cb .bn-cb-btn:hover{background:#F2F2F4;color:#05060a}#bn_cb .bn-cb-btn:focus-visible{outline:1px solid #fff;outline-offset:3px}#bn_cb .bn-cb-btn[disabled]{opacity:.45;cursor:not-allowed}'
+'#bn_cb a{color:#C9CDD3;text-underline-offset:3px}#bn_cb .bn-cb-lk{flex:0 0 100%;text-align:left;font-size:12px;letter-spacing:.08em;text-transform:uppercase}#bn_cb .bn-cb-st{font-size:12px;color:#9AA0A8}'
+'#bn_cb .bn-cb-x{position:absolute;top:8px;right:8px;width:44px;height:44px;border:0;background:none;color:#F2F2F4;cursor:pointer;display:grid;place-items:center;padding:0}'
+'#bn_cb .bn-cb-x i{display:block;width:16px;height:16px;position:relative}#bn_cb .bn-cb-x i::before,#bn_cb .bn-cb-x i::after{content:"";position:absolute;left:0;top:7px;width:16px;height:1.5px;background:currentColor}#bn_cb .bn-cb-x i::before{transform:rotate(45deg)}#bn_cb .bn-cb-x i::after{transform:rotate(-45deg)}'
+'@media(min-width:760px){#bn_cb{padding:18px 24px}#bn_cb .bn-cb-in{flex-direction:row;align-items:center;gap:22px}#bn_cb .bn-cb-tx{flex:1}#bn_cb .bn-cb-row{flex:0 0 auto;flex-wrap:nowrap}#bn_cb .bn-cb-btn{flex:0 0 auto;min-width:160px}#bn_cb .bn-cb-lk{flex:0 0 auto}}'
+'html.bn-cb-on body{padding-bottom:var(--bn-cb-h,140px)}html.bn-cb-on #toasts,html.bn-cb-on .bnr-fab,html.bn-cb-on .bnig-toast{bottom:calc(var(--bn-cb-h,140px) + 12px)!important}'
+'html.bn-cb-on .bng-bar,html.bn-cb-on .bng-prompt{display:none!important}';
function esc(t){return String(t).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function fmtD(iso){try{return new Date(iso).toLocaleDateString(undefined,{year:'numeric',month:'short',day:'numeric'});}catch(e){return iso;}}
var UI={el:null,ro:null,
status:function(){var c=consent();if(gpc||dnt)return 'Your browser sends a '+(gpc?'Global Privacy Control':'Do Not Track')+' signal, so analytics stays off.';
 if(CR){return c?('Current choice: '+(c.choice==='granted'?'analytics accepted':'analytics rejected')+' on '+fmtD(c.timestamp)+'.'):'';}
 return ls('bn_analytics')==='denied'?'Current choice: analytics off in this browser.':'Current choice: analytics on (you can turn it off).';},
open:function(reopen){if(!document.body)return;if(!document.getElementById('bn_cb_css')){var st=document.createElement('style');st.id='bn_cb_css';st.textContent=CSS;document.head.appendChild(st);}
 var d=this.el;if(!d){d=document.createElement('div');d.id='bn_cb';d.setAttribute('role','region');d.setAttribute('aria-label','Cookie consent');this.el=d;}
 var off=gpc||dnt;
 d.innerHTML='<div class="bn-cb-in"><div class="bn-cb-tx"><p><b class="bn-cb-h">Can we count your visit?</b> We\'d like to use Google Analytics to see which pages are useful. It sets cookies on your device and sends usage data to Google. It\'s off unless you say yes, and the site works the same either way.</p>'
  +'<p class="bn-cb-st" aria-live="polite">'+esc(this.status())+'</p></div>'
  +'<div class="bn-cb-row"><button type="button" class="bn-cb-btn" data-cb="granted"'+(off?' disabled':'')+'>Accept analytics</button><button type="button" class="bn-cb-btn" data-cb="denied"'+(off?' disabled':'')+'>Reject</button>'
  +'<span class="bn-cb-lk"><a href="/cookies">Cookie Policy</a></span></div></div>'+(reopen||off?'<button type="button" class="bn-cb-x" aria-label="Close cookie settings"><i aria-hidden="true"></i></button>':'');
 if(!d.parentNode)document.body.appendChild(d);document.documentElement.classList.add('bn-cb-on');this.size();
 var me=this;if(window.ResizeObserver&&!this.ro){this.ro=new ResizeObserver(function(){me.size();});this.ro.observe(d);}
 if(reopen){var b=d.querySelector('.bn-cb-btn:not([disabled])')||d.querySelector('.bn-cb-x');if(b)try{b.focus({preventScroll:true});}catch(e){}}},
size:function(){if(this.el)document.documentElement.style.setProperty('--bn-cb-h',this.el.offsetHeight+'px');},
close:function(){if(this.el&&this.el.parentNode)this.el.parentNode.removeChild(this.el);document.documentElement.classList.remove('bn-cb-on');},
sync:function(){if(this.el&&this.el.parentNode){var s=this.el.querySelector('.bn-cb-st');if(s)s.textContent=this.status();}}};
window.bnConsentUI=UI;window.bnCookieSettings=function(){UI.open(true);};
document.addEventListener('click',function(e){var t=e.target;if(!t||!t.closest)return;
 var k=t.closest('[data-bn-cookie-settings],a[href="/cookies#settings"]');if(k){e.preventDefault();UI.open(true);return;}
 var b=t.closest('#bn_cb .bn-cb-btn');if(b&&!b.disabled){var ch=b.getAttribute('data-cb');if(!CR&&ch==='granted')ls('bn_analytics',null);window.bnSetAnalytics(ch);UI.close();return;}
 if(t.closest('#bn_cb .bn-cb-x'))UI.close();});
function boot(){if(CR&&!gpc&&!dnt&&!consent())UI.open(false);}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
})();"""
LEGAL_LINKS = (b'<span class="bn-legal-links"> \xc2\xb7 <a href="/cookies">Cookie Policy</a> \xc2\xb7 <a href="/cookies#settings" data-bn-cookie-settings>Cookie settings</a>'
               b' \xc2\xb7 <a href="/privacy-choices">Your Privacy Choices</a></span>')
# Consent policy version: stored with every banner choice (localStorage bn_consent). Bump it when /privacy or /cookies change in a
# material way and every visitor in the consent region is asked again. Choices also expire after 6 months (GA_JS MAXAGE).
CONSENT_POLICY_VERSION = "2026-11-01"
def ga_region(country):
    c = (country or "").strip().upper()
    if c in EU_REGION: return "eu"
    return "ok" if len(c) == 2 and c.isalpha() and c not in ("XX", "T1") else "unknown"
# seo/batch-1 kill switches (Render env vars; a restart applies them, no code deploy): BN_GA_OFF=1 stops the GA4 loader, the consent banner and all
# GA4 events on every page (no gtag request at all); BN_LEGAL_FOOTER_OFF=1 stops the injected Cookie Policy / Your Privacy Choices footer links.
def _flag(name): return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")

def ga_skip_reason(headers=None, path=""):
    """'internal' / 'internal_ip' when this request must not load gtag, else ''."""
    try:
        import usage_stats
        return usage_stats.ga_skip_reason(path or "", headers) or ""
    except Exception:
        return ""

def _standalone_page(b, path=""):
    """True for the hidden /comms/lab Messages app: no site footer, newsletter, follow, alerts, or other chrome."""
    pth = (path or "").split("?", 1)[0].rstrip("/") or "/"
    if pth == "/comms/lab":
        return True
    try:
        head = b[:8000] if isinstance(b, (bytes, bytearray)) else str(b).encode("utf-8", "replace")[:8000]
        return b"data-bn-standalone" in head
    except Exception:
        return False


def ga_head(b, country=None, ga=True, headers=None, path=""):
    try:
        lo = b[:6000].lower(); h = lo.find(b"<head>")
        if h < 0 or b"<html" not in lo: return b
        # Hidden /comms/lab Messages app: never load the public analytics tag, and never inject a legal footer
        # (a leftover footer is what let the site Follow / Get the free brief band appear on this page).
        if _standalone_page(b, path):
            return b
        pth = (path or "").split("?", 1)[0].rstrip("/") or "/"
        if pth == "/comms/lab":
            ga = False
        skip = ga_skip_reason(headers, path) if ga else ""
        if skip and b"BN_GA_SKIP" not in b[:60000]:
            # Decision lives on the HTML (no-store), not on cached /bn-ga.js.
            tag = ("<script>window.BN_GA_SKIP=" + json.dumps(skip) + ";</script>").encode("utf-8")
            m = re.search(rb"<meta charset=[^>]*>", b[:60000], re.I); i = m.end() if m and m.start() < b.lower().find(b"</head>") else h + 6
            b = b[:i] + tag + b[i:]
        elif ga and not skip and not _flag("BN_GA_OFF") and b"BN_GA_REGION" not in b[:60000]:
            tag = ("<script>window.BN_GA_REGION=" + json.dumps(ga_region(country)) + ";window.BN_POLICY_V=" + json.dumps(CONSENT_POLICY_VERSION) + ";</script>"
                   "<script src=\"/bn-ga.js?v=" + asset_version().decode() + "\" defer></script>"
                   "<script src=\"/bn-ga-events.js\" defer></script>").encode("utf-8")
            m = re.search(rb"<meta charset=[^>]*>", b[:60000], re.I); i = m.end() if m and m.start() < b.lower().find(b"</head>") else h + 6   # after <meta charset>, else right after <head>
            b = b[:i] + tag + b[i:]
        lo = b.lower(); j = lo.rfind(b"</footer>"); fs = lo.rfind(b"<footer", 0, j) if j >= 0 else -1
        if not _flag("BN_LEGAL_FOOTER_OFF") and b'href="/privacy-choices"' not in (b[fs:j] if j >= 0 else b'') and b"bn-legal-ft" not in b:   # footer links on every full page (last </footer>, else a small footer before </body>)
            if j >= 0: b = b[:j] + LEGAL_LINKS + b[j:]
            else:
                k = b.lower().rfind(b"</body>")
                if k >= 0: b = (b[:k] + b'<footer class="bn-legal-ft" style="text-align:center;font:12px/1.6 Inter,system-ui,sans-serif;color:#8b95a3;padding:14px 12px 24px">'
                                b'<a href="/privacy" style="color:inherit">Privacy</a> \xc2\xb7 <a href="/tos" style="color:inherit">Terms</a>' + LEGAL_LINKS + b'</footer>' + b[k:])
    except Exception: pass
    return b

def _deactivated_off(path, query=""):
    try:
        import deactivated
        return deactivated.gone(path, query)   # Dec 3 2026 t434u: off and unlisted pages return 410 Gone
    except Exception:
        traceback.print_exc(); return False

def _send_gone(handler):
    """HTTP 410 + X-Robots-Tag noindex for a retired/unlinked legacy page."""
    import deactivated
    return handler.send(410, deactivated.GONE_HTML, "text/html", headers=deactivated.gone_headers())

def _deactivated_page(b):
    """Nov 24 2026: links to hidden pages removed (deactivated.clean) and window.BN_OFF set in <head> (menus, bn-apple.js, linkguard.js)."""
    try:
        lo = b[:4000].lower()
        if b"<html" not in lo: return b
        import deactivated
        if not deactivated.ON: return b
        if b"href=" in b: b = deactivated.clean(b.decode("utf-8")).encode("utf-8")
        if b"window.BN_OFF=" not in b[:60000]:
            hh = b[:4000].lower().find(b"<head>")
            if hh >= 0: b = b[:hh + 6] + deactivated.js_config().encode("utf-8") + b[hh + 6:]
    except Exception:
        traceback.print_exc()
    return b

def pwa_head(b, path=""):
    try:
        if _standalone_page(b, path): return b
        if b"<html" in b[:4000].lower() and b"href=" in b:   # Nov 24 2026: drop links to deactivated pages (deactivated.clean) from every page
            try:
                import deactivated
                if deactivated.ON: b = deactivated.clean(b.decode("utf-8")).encode("utf-8")
            except Exception:
                traceback.print_exc()
        if b"<html" in b[:4000].lower() and b"window.BN_OFF=" not in b[:60000]:   # Nov 24 2026: deactivated-pages list for the link guard and menus
            try:
                import deactivated
                hh = b[:4000].lower().find(b"<head>")
                if hh >= 0: b = b[:hh + 6] + deactivated.js_config().encode("utf-8") + b[hh + 6:]
            except Exception:
                traceback.print_exc()
        h = b[:4000].lower().find(b"<head>")
        if h >= 0 and b"<html" in b[:4000].lower() and b"bn_theme" not in b[:30000]:   # light/dark theme before first paint (t323)
            b = b[:h + 6] + THEME_HEAD + b[h + 6:]
        if b"<html" in b[:4000].lower() and b"window.bnScroll" not in b[:40000]:   # new pages/tabs start at the top (sitenav.scroll_script)
            try:
                import sitenav
                sc = sitenav.scroll_script().encode("utf-8")
                hh = b[:4000].lower().find(b"<head>")
                if hh >= 0: b = b[:hh + 6] + sc + b[hh + 6:]
            except Exception:
                pass
        al = b[:120000].lower(); j = al.find(b"</head>")   # Alerts bell + Web Push (webpush.py, t341)
        if j >= 0 and b"<html" in al[:4000] and b"/alerts.js" not in al[:j]: b = b[:j] + ALERTS_HEAD + b[j:]
        al = b[:120000].lower(); j = al.find(b"</head>")
        if j >= 0 and b"<html" in al[:4000] and b"/api/growth/app.js" not in al[:j]: b = b[:j] + GROWTH_HEAD + b[j:]
        al = b[:120000].lower(); j = al.find(b"</head>")
        if j >= 0 and b"<html" in al[:4000] and b"/bn-progress.js" not in al[:j]: b = b[:j] + PROGRESS_HEAD + b[j:]
        al = b[:200000].lower(); j = al.find(b"</head>")   # shared theme (theme.py): plain-text wordmark, accordions, peek panels, /live hash bridge
        if new_home_on() and j >= 0 and b"<html" in al[:4000] and b"/bnt/theme.css" not in al[:j]:
            try: b = b[:j] + _addon_mod("theme").head_links() + b[j:]
            except Exception: traceback.print_exc()
        lo = b[:20000].lower(); i = lo.find(b"</head>")
        if i < 0 or b"<html" not in lo: return b          # fragments (cards, iframes, JSON) are left alone
        if b"/manifest.webmanifest" not in lo[:i]: b = b[:i] + PWA_HEAD + b[i:]
        # one theme-color, matching the solid top bar (#05060a), so iOS Safari tints the status area the same near-black (Matt 4:10 PM)
        if b"<head>" in b[:20000]:
            b = re.sub(rb'<meta name="theme-color" content="[^"]*">', b"", b[:20000]).replace(b"<head>", b'<head><meta name="theme-color" content="#05060a">', 1) + b[20000:]
        # per-page titles such as "How we score | BLACKOUT.NETWORK" (sitenav.py, t302) are kept; any other title becomes the site title
        b = re.sub(rb"<title>([^<]*)</title>", lambda m: m.group(0) if _BRANDED in m.group(1) else b"<title>" + SITE_TITLE + b"</title>", b, count=1)
        b = re.sub(rb'(<meta (?:property="og:title"|name="twitter:title") content=")([^"]*)(")', lambda m: m.group(0) if _BRANDED in m.group(2) else m.group(1) + SITE_TITLE + m.group(3), b)
        b = re.sub(rb'(<meta name="viewport" content="width=device-width,\s*initial-scale=1)(")', rb"\g<1>,viewport-fit=cover\g<2>", b, count=1)
        for t in _OLD_TAGLINES: b = b.replace(t, SITE_TITLE)
        return b
    except Exception: return b

# t338/t343: Render's free tier drops some of a page's ~40 parallel requests (502/503). (1) every same-origin JS/CSS URL in a page gets
# ?v=<build> so Cloudflare and browsers can cache it for a year (Cache-Control immutable below) and the origin rarely sees asset requests;
# (2) BN_RETRY_HEAD retries a failed script/stylesheet (twice, with backoff) and same-origin GET fetches that come back 502/503/504.
_ASSET_RE = re.compile(rb'((?:src|href)=["\']?)(/?(?:api/[a-z_]+/[\w.-]+|sitenav|theme|install-guide|alerts|linkguard|bn-eggs|bn-icons|bn-v3|bn-apple-home|bn-apple|bn-lazy|bn-ga-events|bn-ga|bn-progress|bn-refresh|cohesion)\.(?:js|css)|/?api/[a-z_]+/[\w.-]+\.(?:js|css))(["\'\s>])')
_ASSET_V = {"t": 0, "v": b"0"}
def asset_version():
    now = time.time()
    if now - _ASSET_V["t"] > 20:
        h = 0
        try:
            for d in [BASE, f"{BASE}/static"] + [e.path for e in os.scandir(BASE) if e.is_dir() and e.name.endswith("_static")]:
                for e in os.scandir(d):
                    if e.name.endswith((".js", ".css", ".html")): h = (h * 31 + int(e.stat().st_mtime) + len(e.name)) % 0xFFFFFFFFFF
        except Exception: pass
        _ASSET_V.update(t=now, v=format(h, "x").encode())
    return _ASSET_V["v"]
def version_assets(b, path=""):
    try:
        if _standalone_page(b, path): return b
        v = asset_version(); lo = b[:6000].lower(); h = lo.find(b"<head>")
        if h >= 0 and b"<html" in lo and b"bnRetry" not in b[:40000]: b = b[:h + 6] + BN_RETRY_HEAD + b[h + 6:]
        j = b.rfind(b"</body>")   # dead-link guard + easter eggs (bn_extras.py) on every full page
        if j > 0 and b"<html" in lo and b"/linkguard.js" not in b: b = b[:j] + b'<script src="/bn-icons.js"></script><script src="/linkguard.js" defer></script><script src="/bn-eggs.js" defer></script>' + b[j:]   # bn-icons runs before first paint (no emoji flash)
        standalone = b"data-bnt-home" in b[:600]   # the "/" onboarding (theme.py) has its own look: no design-v3 / apple layers
        if os.environ.get("BN_DESIGN_V3", "1") != "0" and b"<html" in lo and b"/bn-v3.css" not in b and not standalone:   # design v3 phase 1 (design_v3.py); BN_DESIGN_V3=0 = off
            k = b.find(b"</head>")
            if k > 0: b = b[:k] + b'<link rel="stylesheet" href="/bn-v3.css">' + b[k:]
            j = b.rfind(b"</body>")
            if j > 0: b = b[:j] + b'<script src="/bn-v3.js" defer></script>' + b[j:]
        if os.environ.get("BN_APPLE", "1") != "0" and b"<html" in lo and b"/bn-apple.css" not in b and not standalone:   # apple_style_v1 (apple_v1.py); on by default; BN_APPLE=0 = off
            k = b.find(b"</head>")
            if k > 0: b = b[:k] + _addon_mod("apple_v1").head_tag() + b[k:]
            j = b.rfind(b"</body>")
            if j > 0: b = b[:j] + b'<script src="/bn-apple.js" defer></script>' + b[j:]
        return _ASSET_RE.sub(lambda m: m.group(1) + m.group(2) + b"?v=" + v + m.group(3), b)
    except Exception: return b
# Nov 17 2026 (Matt, 11:20 AM ET): the main menu must be reachable on EVERY page. Safety net for full HTML pages that ship
# without the shared header/menu (e.g. /newsletter/sample, the HTML 500 page): a fixed MENU button + the shared drawer.
# Pages with their own menu (shared drawer #bn-menu, the intro h-menu4, Wire v2 #w2_open) or data-bn-nomenu are left alone.
_FB_SKIP = ("/api/", "/internal/", "/embed", "/wire2/")
_FB_CSS = (b'<style id="bn_fbm">.bn-fbm{position:fixed;z-index:6900;top:calc(8px + env(safe-area-inset-top));right:calc(8px + env(safe-area-inset-right));'
           b'display:inline-flex;align-items:center;justify-content:center;gap:0;width:40px;height:40px;min-width:40px;min-height:40px;padding:0;background:transparent;color:#F2F2F4;border:0;border-radius:0;'
           b'text-decoration:none;box-shadow:none}'
           b'.bn-fbm:focus-visible{outline:2px solid #F2F2F4;outline-offset:2px}'
           b'body.bn-fbm-on .bntr-float{top:calc(60px + env(safe-area-inset-top))!important}'
           b'body.bn-fbm-on:has(#bn-menu.bn-open) .bn-fbm,body.bn-fbm-on:has(#bn-menu.bn-open) .bntr-float{visibility:hidden}'
           b'body.bn-fbm-on #bn-menu [data-bn-theme]{display:none!important}</style>')
def menu_fallback(b, path=""):
    try:
        if path.startswith(_FB_SKIP) or os.environ.get("BN_MENU_FALLBACK", "1") == "0": return b
        lo = b[:4000].lower()
        if b"<html" not in lo or b'id="bn-menu"' in b or b"h-menu4" in b or b'id="w2_open"' in b or b"data-bn-nomenu" in b[:4000]: return b
        import sitenav as SN, sitenav_ui as UI
        btn = ('<a class="bn-fbm bn-burger" href="#bn-menu" role="button" aria-label="Open menu" aria-controls="bn-menu" aria-expanded="false" aria-haspopup="dialog">'
               + UI.I_MENU + '</a>')
        body = (btn + UI.drawer(SN, "")).encode("utf-8")
        head = _FB_CSS + (b"" if b"/sitenav.css" in b else b'<link rel="stylesheet" href="/sitenav.css">')
        tail = b"" if b"/sitenav.js" in b else b'<script src="/sitenav.js" defer></script>'
        k = b.find(b"</head>")
        if k > 0: b = b[:k] + head + b[k:]
        m = re.search(rb"<body[^>]*>", b)
        if not m: return b
        b = b[:m.end()] + body + b'<script>document.body.classList.add("bn-fbm-on")</script>' + b[m.end():]
        j = b.rfind(b"</body>")
        b = (b[:j] + tail + b[j:]) if j > 0 else b + tail
        return b
    except Exception:
        traceback.print_exc(); return b

def credits_link(b, path=""):
    """Matt 12:07 PM: credits never sit on top of images/video; every full page footer links "Image credits" (/credits, this page's section)."""
    try:
        if _standalone_page(b, path): return b
        if os.environ.get("BN_CREDITS_PAGE", "1") == "0" or path.startswith(("/api/", "/internal/", "/embed", "/wire2/")): return b
        lo = b[:4000].lower()
        if b"<html" not in lo or b'href="/credits' in b: return b
        p = path.split("?", 1)[0]
        key = {"/": "intro", "/live": "live", "/dashboard": "live", "/wire": "wire"}.get(p) or ("wire" if p.startswith("/wire/") else "")
        link = ('<span class="bn-cred-link"> \u00b7 <a href="/credits' + ("#" + key if key else "") + '">Image credits</a></span>').encode("utf-8")
        j = b.lower().rfind(b"</footer>")
        if j >= 0: return b[:j] + link + b[j:]
        k = b.lower().rfind(b"</body>")
        if k >= 0: return b[:k] + b'<footer class="bn-cred-ft" style="text-align:center;font:12px/1.6 Inter,system-ui,sans-serif;color:#8b95a3;padding:0 12px 24px"><a href="/credits" style="color:inherit">Image credits</a></footer>' + b[k:]
        return b
    except Exception:
        traceback.print_exc(); return b

def error_page_html():
    """HTML 500 for people (API clients keep JSON); no exception text. Gets the shared header + menu."""
    try:
        import sitenav as SN, sitenav_ui as UI
        top, head = SN.header_html(""), UI.THEME_SCRIPT + '<script src="/sitenav.js" defer></script>'
    except Exception:
        top, head = "", ""
    return ("<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content=\"width=device-width,initial-scale=1\">"
            "<title>Something went wrong | BLACKOUT.NETWORK</title><meta name=robots content=noindex><link rel=stylesheet href=/sitenav.css>" + head +
            "<style>body{margin:0;background:var(--bn-bg,#0B0D10);color:var(--bn-text,#E6E9EE);font:15px/1.6 var(--bn-font-body,Inter,system-ui,sans-serif)}"
            "main{padding:48px 20px;max-width:760px;margin:0 auto}h1{font:800 28px/1.2 var(--bn-font-ui,Montserrat,system-ui,sans-serif);margin:0 0 8px}a{color:var(--bn-link,#4aa3ff)}</style></head><body>" + top +
            "<main id=main><h1>Something went wrong</h1><p>This page could not load right now. Please try again in a minute.</p>"
            "<p><a href=\"/live\">Go to Live</a> &middot; <a href=\"/wire\">The Wire</a></p></main></body></html>")

def theme_assets(b):
    """Nov 17 push B: shared theme links for full pages that skip pwa_head (/stats, /midterms, /mesh*, /report-status via reports._send)."""
    b = _deactivated_page(b)   # Nov 24 2026: these pages skip pwa_head, so add the deactivated-pages cleaning + window.BN_OFF here too
    if not new_home_on(): return b
    try:
        al = b[:200000].lower(); j = al.find(b"</head>")
        if j >= 0 and b"<html" in al[:4000] and b"/bnt/theme.css" not in al[:j]: b = b[:j] + _addon_mod("theme").head_links() + b[j:]
    except Exception: traceback.print_exc()
    return b

def apple_assets(b):   # apple_style_v1 for full pages that skip version_assets (/midterms, /stats: "text/html; charset=utf-8"; /report-status via reports._send). BN_APPLE=0 = off (unchanged bytes)
    try:
        lo = b[:6000].lower()
        if os.environ.get("BN_APPLE", "1") != "0" and b"<html" in lo and b"/bn-apple.css" not in b:
            k = b.find(b"</head>")
            if k > 0: b = b[:k] + _addon_mod("apple_v1").head_tag() + b[k:]
            j = b.rfind(b"</body>")
            if j > 0: b = b[:j] + b'<script src="/bn-apple.js" defer></script>' + b[j:]
        return b
    except Exception: return b
BN_RETRY_HEAD = (b'<script>/*bnRetry*/(function(){if(window.__bnRetry)return;window.__bnRetry=1;var o=location.origin;'
  b'addEventListener("error",function(e){var t=e.target;if(!t||t===window||!t.tagName)return;var tag=t.tagName,u=tag=="SCRIPT"?t.src:tag=="LINK"&&t.rel=="stylesheet"?t.href:"";'
  b'if(!u||u.indexOf(o)!==0)return;var n=+(t.getAttribute("data-bn-retry")||0);if(n>=2)return;setTimeout(function(){var c=document.createElement(tag);'
  b'if(tag=="SCRIPT"){c.src=u+(u.indexOf("?")<0?"?":"&")+"r="+(n+1);c.async=false}else{c.rel="stylesheet";c.href=u+(u.indexOf("?")<0?"?":"&")+"r="+(n+1)}'
  b'c.setAttribute("data-bn-retry",n+1);(t.parentNode||document.head).insertBefore(c,t.nextSibling)},700*(n+1)*(n+1))},true);'
  b'var F=window.fetch;if(!F)return;window.fetch=function(i,init){var m=((init&&init.method)||(i&&i.method)||"GET").toUpperCase(),u=typeof i=="string"?i:(i&&i.url)||"";'
  b'var same=u.indexOf("://")<0||u.indexOf(o)===0;if(m!="GET"||!same||(init&&init.bnNoRetry)||/\\/api\\/stream/.test(u))return F.apply(this,arguments);var a=arguments,s=this,k=0;'
  b'return new Promise(function(res,rej){(function go(){F.apply(s,a).then(function(r){if((r.status==502||r.status==503||r.status==504)&&k<3){k++;setTimeout(go,500*k*k)}else res(r)},'
  b'function(err){if(k<2&&!(init&&init.signal&&init.signal.aborted)){k++;setTimeout(go,600*k)}else rej(err)})})()})}})()</script>')

# Visitor beacon (analytics 2026-11-01): our own counter counts a unique visitor only when a page's script reports it (POST /api/hit,
# usage_stats.beacon), so page-only checkers (curl, link checkers, scanners, link previews) never count as visitors. No cookies, no
# identifiers in the request: the server hashes IP + User-Agent with the daily key. Skipped for DNT/GPC, the staff cookie, and webdriver.
# Only on the public web node (BN_WEB_ONLY=1, set by render_app.py); BN_HIT_BEACON=0 turns it off, BN_HIT_BEACON=1 forces it on.
HIT_JS = (b"<script>(function(){try{var n=navigator;if(n.webdriver||n.globalPrivacyControl===true||n.doNotTrack==='1'||window.doNotTrack==='1'"
          b"||/(^|;\\s*)bn_internal=1(;|$)/.test(document.cookie)||/[?&]internal=[01](&|$)/.test(location.search))return;var sent=0;"
          b"function go(){if(sent||document.visibilityState==='hidden'||document.visibilityState==='prerender')return;sent=1;"
          b"var d=JSON.stringify({p:location.pathname});try{if(n.sendBeacon&&n.sendBeacon('/api/hit',new Blob([d],{type:'text/plain'})))return;}catch(e){}"
          b"try{fetch('/api/hit',{method:'POST',body:d,keepalive:true,credentials:'same-origin',headers:{'Content-Type':'text/plain'}});}catch(e){}}"
          b"if(document.readyState==='complete')setTimeout(go,800);else addEventListener('load',function(){setTimeout(go,800);});"
          b"document.addEventListener('visibilitychange',function(){setTimeout(go,800);});}catch(e){}})();</script>")
def hit_beacon(b):
    try:
        f = os.environ.get("BN_HIT_BEACON", "").strip()
        if f == "0" or (f != "1" and os.environ.get("BN_WEB_ONLY") != "1"): return b
        lo = b[:6000].lower()
        if b"<html" not in lo or b"/api/hit" in b: return b
        i = b.lower().rfind(b"</body>")
        return b[:i] + HIT_JS + b[i:] if i >= 0 else b
    except Exception: return b

def report_widget(b, path=""):
    try:
        if _standalone_page(b, path): return b
        i = b.rfind(b"</body>")
        if i < 0 or b"/api/report/app.js" in b or b"data-bn-noreport" in b or b"http-equiv=refresh" in b[:600]: return b
        return b[:i] + _RW + b[i:]
    except Exception: return b

class H(BaseHTTPRequestHandler):
    server_version = "Blackout/1.0"
    def log_message(self, fmt, *a): pass
    def ip(self): return self.headers.get("CF-Connecting-IP") or self.client_address[0]
    def send(self, code, body, ctype="application/json", headers=None):
        b = body if isinstance(body, bytes) else (json.dumps(body, default=str) if ctype == "application/json" else body).encode()
        if ctype == "application/json" and b"://" in b:   # t347: show people the human page, not the raw API/RSS endpoint (display only)
            try: b = display_links.rewrite_json(b.decode("utf-8")).encode("utf-8")
            except Exception: pass
        if code >= 500 and ctype == "application/json" and not self.path.startswith(("/api/", "/internal/")) and "text/html" in (self.headers.get("Accept") or ""):
            b, ctype = error_page_html().encode("utf-8"), "text/html"   # Nov 17: people get an HTML error page with the menu, not raw JSON
        if code < 300:   # skip HTML rewrites on redirects (e.g. /wire-next 301)
            _lp = (self.path or "").split("?", 1)[0].rstrip("/")
            lab = _lp == "/comms/lab" or (_lp == "/comms" and b"data-bn-standalone" in (b[:8000] if isinstance(b, bytes) else b"")) or (_lp == "/comms2" and b"data-bn-standalone" in (b[:8000] if isinstance(b, bytes) else b""))   # unlocked /comms serves the standalone app
            if ctype.startswith("text/html") and lab:
                # /comms/lab is a standalone Messages app: no site footer, newsletter, follow, alerts, install guide, or other chrome.
                try: b = _addon_mod("perf_load").rewrite(b)
                except Exception: traceback.print_exc()
            else:
                if ctype == "text/html": b = version_assets(report_widget(pwa_head(b, self.path), self.path), self.path)
                if ctype.startswith("text/html; "): b = apple_assets(b)   # apple_style_v1 on /midterms and /stats
                if ctype.startswith("text/html; "): b = theme_assets(b)   # Nov 17 push B: shared theme on "text/html; charset=utf-8" pages (/stats, /midterms, /mesh*)
                if ctype.startswith("text/html"): b = menu_fallback(b, self.path)   # Nov 17: menu on every full page
                if ctype.startswith("text/html"): b = ga_head(b, self.headers.get("CF-IPCountry"), headers=self.headers, path=self.path)   # GA4 also on pages returned as "text/html; charset=utf-8" (e.g. /stats)
                if ctype.startswith("text/html"): b = credits_link(b, self.path)   # Nov 17 (Matt 12:07): "Image credits" footer link on every page
                if ctype.startswith("text/html"): b = hit_beacon(b)   # own visitor counter (public node only)
                if ctype.startswith("text/html") and self.command in ("GET", "HEAD"):   # Dec 2 2026 (Matt t331u): rotating 1200x630 share card on the core pages
                    try: b = _addon_mod("og_images").rewrite(b, self.path, self.command)
                    except Exception: traceback.print_exc()
                if ctype.startswith("text/html"):
                    try: b = _addon_mod("perf_load").rewrite(b)
                    except Exception: traceback.print_exc()
        raw_type = (ctype or "").split(";", 1)[0].strip().lower()
        binary_type = raw_type.startswith(("image/", "audio/", "video/", "font/")) or raw_type in ("application/pdf", "application/octet-stream")
        # Range: Safari <audio> probes Accept-Ranges / 206 on the critical-alert MP3 (Matt t145u)
        if code == 200 and raw_type.startswith("audio/"):
            rh = (self.headers.get("Range") or "").strip()
            total = len(b)
            if rh.startswith("bytes=") and "," not in rh:
                spec = rh[6:].strip(); start = end = None
                try:
                    if spec.startswith("-"):
                        n = int(spec)
                        if n < 0 and total:
                            start, end = max(total + n, 0), total - 1
                    elif "-" in spec:
                        a, c = spec.split("-", 1)
                        start = int(a) if a else 0
                        end = int(c) if c else total - 1
                except ValueError:
                    start = end = None
                if start is not None and end is not None:
                    if start >= total or end < start:
                        self.send_response(416)
                        self.send_header("Content-Type", raw_type)
                        self.send_header("Content-Range", "bytes */" + str(total))
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Content-Length", "0")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.send_header("Referrer-Policy", "same-origin")
                        self.end_headers()
                        return
                    end = min(end, total - 1)
                    b = b[start:end + 1]
                    code = 206
                    if headers is None: headers = {}
                    else: headers = dict(headers)
                    headers["Content-Range"] = "bytes %d-%d/%d" % (start, end, total)
                    headers["Accept-Ranges"] = "bytes"
        self.send_response(code)
        self.send_header("Content-Type", raw_type if binary_type else (ctype if "charset=" in ctype.lower() else ctype + "; charset=utf-8"))
        if raw_type.startswith("audio/") and not (headers and "Accept-Ranges" in headers):
            self.send_header("Accept-Ranges", "bytes")
        if headers:
            for k, v in headers.items(): self.send_header(k, v)
        versioned = "v=" in (self.path.split("?", 1)[1] if "?" in self.path else "") and code in (200, 206) and (ctype in ("application/javascript", "text/css") or raw_type.startswith("audio/"))
        wimg = code in (200, 206) and ctype == "image/webp" and self.path.startswith("/wire2/static/img/")   # Push F: Wire v2 hero images (renamed, never edited in place)
        # Dec 2 2026 (CD-26): the site icons / manifest (?v=b2, bumped by hand when the mark changes) and the unversioned GA events
        # helper were no-store, so every page view re-fetched them from the 1-CPU origin. Short public caches only; HTML and APIs stay no-store.
        pth = self.path.split("?", 1)[0]
        icon = code == 200 and "v=" in (self.path.split("?", 1)[1] if "?" in self.path else "") and (pth in ("/favicon.ico", "/manifest.webmanifest", "/apple-touch-icon.png") or pth.startswith(("/icons/", "/img/")))
        small_js = code == 200 and pth == "/bn-ga-events.js"
        g3 = code == 200 and pth.startswith("/api/signal/") and "v=g3" in (self.path.split("?", 1)[1] if "?" in self.path else "")   # Dec 4 2026 (t489u): photoreal globe assets, renamed (?v=g3*) on any change
        self.send_header("Cache-Control", "private, no-store" if pth.startswith(("/comms", "/api/comms")) else "public, max-age=2592000, immutable" if ctype.startswith("font/") or wimg else "public, max-age=31536000, immutable" if versioned or g3
                         else "public, max-age=86400" if icon else "public, max-age=600" if small_js else "no-store"); self.send_header("X-Content-Type-Options", "nosniff")
        # hotfix/confirm-origin: was no-referrer, which makes Safari send "Origin: null" on same-site form POSTs (403 on /newsletter/confirm).
        # same-origin keeps the real Origin for our own POSTs and still sends no Referer (no token leak) to any other site.
        self.send_header("Referrer-Policy", "same-origin"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    # Security headers (Security Officer baseline 2026-11-01). Added to EVERY response (send(), redirects, add-on raw replies)
    # at end_headers(); headers already set by the handler (send() sets nosniff + Referrer-Policy) are never duplicated.
    # HSTS: 6 months, no includeSubDomains (M365/Resend CNAMEs like autodiscover/sip/email are not verified HTTPS sites), no preload.
    # CSP is Report-Only for now; frame-ancestors is ignored in Report-Only mode, so X-Frame-Options does the real anti-framing.
    CSP_REPORT_ONLY = "; ".join([
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' https://unpkg.com https://cdn.jsdelivr.net https://translate.google.com https://translate.googleapis.com https://www.gstatic.com https://www.googletagmanager.com",
        "style-src 'self' 'unsafe-inline' https://unpkg.com https://cdn.jsdelivr.net https://fonts.googleapis.com https://translate.googleapis.com https://www.gstatic.com",
        "font-src 'self' data: https://fonts.gstatic.com",
        "img-src 'self' data: blob: https:",
        "media-src 'self' blob: https:",
        "connect-src 'self' https://api.rainviewer.com https://tilecache.rainviewer.com https://tiles.openfreemap.org https://tiles.versatiles.org https://gibs.earthdata.nasa.gov https://tiles.maps.eox.at https://s3.amazonaws.com https://services.swpc.noaa.gov https://unpkg.com https://cdn.jsdelivr.net https://translate.googleapis.com https://translate-pa.googleapis.com https://www.google-analytics.com https://*.google-analytics.com https://www.googletagmanager.com",
        "frame-src 'self' https://www.youtube-nocookie.com https://www.youtube.com https://rumble.com https://t.me https://translate.google.com",
        "worker-src 'self' blob:",
        "manifest-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'self'",
    ])
    SECURITY_HEADERS = (("Strict-Transport-Security", "max-age=15552000"), ("X-Frame-Options", "SAMEORIGIN"),
                        ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "strict-origin-when-cross-origin"),
                        ("Content-Security-Policy-Report-Only", CSP_REPORT_ONLY))
    def end_headers(self):
        try:
            sent = b"".join(getattr(self, "_headers_buffer", []) or []).lower()
            for k, v in self.SECURITY_HEADERS:
                if (k.lower() + ":").encode() not in sent: self.send_header(k, v)
        except Exception: pass
        return super().end_headers()
    def body(self):
        n = min(int(self.headers.get("Content-Length") or 0), 2_000_000 if self.path.startswith("/api/reports/") else 16000 if self.path.startswith("/api/report") else 64000 if self.path.startswith("/api/translate/wire") else 96000 if self.path.startswith(("/comms/relay/", "/api/comms/relay/")) else 40000 if self.path.startswith("/comms/map/") else 3_000_000 if self.path.startswith("/comms/auth/") else 10000)
        self._raw = self.rfile.read(n)   # kept for add-ons that accept form posts (newsletter: no-JS forms, RFC 8058 one-click unsubscribe)
        try: return json.loads(self._raw or b"{}")
        except Exception: return {}
    def authed(self, d):
        ip = self.ip(); t = time.time()
        fails[ip] = [x for x in fails.get(ip, []) if t - x < 600]
        if len(fails[ip]) >= 5: return "locked"
        given = str(d.get("passcode") or self.headers.get("X-Admin-Passcode") or "")
        if given and hmac.compare_digest(given.encode(), passcode().encode()): return "ok"
        fails[ip].append(t); return "bad"

    TAB_PATHS = set("wire noise thread broadcasts streams radio network grid ai solar midterms spacex figures preppers tips weather trends "
                    "politics gunlaws finance jets medical resources bushcraft intel ranked games government maps".split())
    # Dec 2 2026 (Matt t249u): missing HTML pages 302 to /wire. Machine-readable paths stay a real 404.
    _ASSET_EXT = re.compile(r"\.(?:js|css|png|jpe?g|webp|gif|svg|ico|json|xml|txt|map|woff2?|webmanifest)$", re.I)

    def _keep_real_404(self, path):
        """True when a missing path must stay HTTP 404: APIs, /static, asset files, or a client that only accepts JSON."""
        p = (path or "").split("?", 1)[0]
        if p.startswith(("/api/", "/internal/", "/static/")):
            return True
        rx = getattr(self, "_ASSET_EXT", None) or H._ASSET_EXT
        if rx.search(p):
            return True
        headers = getattr(self, "headers", None)
        accept = headers.get("Accept") if headers is not None and hasattr(headers, "get") else ""
        types = [a.split(";", 1)[0].strip().lower() for a in (accept or "").split(",") if a.strip()]
        return bool(types) and all(t == "application/json" for t in types)

    def not_found_page(self, path):
        """t347: a dashboard tab name typed as a path (/maps) -> 302 to /#maps.
        Matt t249u: any other unknown HTML page -> 302 to /wire. API / internal / static / asset paths and
        JSON-only clients keep a real HTTP 404. /wire/<id> is left to story.py (which 302s unresolvable ids itself).
        Returns True if a response was sent."""
        if H._keep_real_404(self, path): return False
        # /wire/<id> has its own story page (or a 302 to /wire from story._archived). Never replace it here.
        if re.match(r"^/wire/(?:[0-9a-f]{16}|h-[0-9a-f]{6,40})/?$", path or ""): return False   # CD-29: hub ids (h-...) too
        seg = path.strip("/").lower()
        if seg == "elon": seg = "figures"   # t353: the old Elon Musk tab is now Key Figures
        if seg == "ready":   # seo/ready-hub: /ready is a real page (ready.py); variants like /ready/ or /READY 301 to /ready (keep ?utm_*)
            q = urlparse(self.path).query
            self.send_response(301); self.send_header("Location", "/ready" + ("?" + q if q else "")); self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "public, max-age=3600"); self.end_headers(); return True
        if seg in ("tips", "support", "support-us", "donate", "tip") and os.environ.get("BN_TIPS", "0") != "1":   # Nov 17 2026: Support Us hidden; Dec 3 2026 t434u: 410 (do not chain to /live)
            _send_gone(self); return True
        if seg in ("heatmap", "heat-map", "heat_map"):   # Matt 5:25 PM: always the full-screen /map, never the old /live#heatmap panel
            q = urlparse(self.path).query
            self.send_response(302); self.send_header("Location", "/map" + ("?" + q if q else "")); self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store"); self.end_headers(); return True
        if seg in self.TAB_PATHS:
            q = urlparse(self.path).query   # seo/batch-1: keep ?utm_* (and any other query) through the tab redirect
            try:
                import og
                if og.is_crawler(self.headers.get("User-Agent")) and seg in og.TAB_SHARE and seg not in og.REAL_PATHS:
                    return self.send(200, og.share_page(seg), "text/html")
            except Exception:
                pass
            self.send_response(302); self.send_header("Location", ("/live" if new_home_on() else "/") + ("?" + q if q else "") + "#" + seg); self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store"); self.end_headers(); return True
        # Matt t249u: people never land on a dead "Page not found". Send them to the live Wire.
        self.send_response(302); self.send_header("Location", "/wire"); self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store"); self.end_headers(); return True

    def do_GET(self):
        try:
            import bot_shield
            if bot_shield.enforce(self):
                return
        except Exception:
            pass
        u = urlparse(self.path); qs = parse_qs(u.query)
        try:
            import sitenav_ui
            sitenav_ui.set_page_path(u.path)
        except Exception:
            pass
        try:
            try:
                import deactivated; _rn = deactivated.renamed(u.path, u.query)   # Nov 24 2026: /network(/...) -> /grid(/...); /finance -> /markets
            except Exception: _rn = None
            if _rn and not _deactivated_off(_rn):
                self.send_response(302); self.send_header("Location", _rn); self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store"); self.end_headers(); return
            if _deactivated_off(u.path, u.query) or (_rn and _deactivated_off(_rn)):   # Dec 3 2026 t434u: retired pages -> 410 Gone + noindex (incl. /network/starlink)
                return _send_gone(self)
            if u.path in ("/", "/index.html"):
                if new_home_on():   # Nov 17 2026: "/" = cinematic onboarding (theme.py); the dashboard moved to /live. BN_NEW_HOME=0 = old "/"
                    try: return self.send(200, _addon_mod("theme").home_page().encode("utf-8"), "text/html")
                    except Exception: traceback.print_exc()
                return self.send(200, dashboard_page(), "text/html")
            if u.path == "/live":
                return self.send(200, live_page() if new_home_on() else dashboard_page(), "text/html")
            if u.path in ("/live/", "/dashboard", "/dashboard/"):
                self.send_response(301); self.send_header("Location", "/live" + ("?" + u.query if u.query else "")); self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "public, max-age=3600"); self.end_headers(); return
            if u.path == "/api/state": return self.send(200, api_state())
            if u.path == "/api/state_items": return self.send(200, api_state_items())
            if u.path == "/api/health":
                return self.send(200, {"ok": True, "scanning": state["scanning"], "last_scan": state["last_scan"], "interval_minutes": cfg()["interval_minutes"]})
            if u.path == "/api/settings": return self.send(200, public_settings())
            if u.path == "/api/config": return self.send(200, {"interval_minutes": cfg()["interval_minutes"], "allowed": ALLOWED})
            if u.path == "/api/jets": return self.send(200, {**jets.api_state(cfg()), "sampler": jet_state})
            if u.path in ("/api/jet_spikes/new", "/api/jet_spikes"):
                since = (qs.get("since") or [None])[0]
                sd = scanner.parse_t(since) if since else scanner.now() - timedelta(hours=1 if u.path.endswith("new") else 24 * 30)
                if not sd: return self.send(400, {"error": "since must be ISO-8601, e.g. 2026-10-29T04:00:00Z"})
                items = jets.new_spikes(sd)
                return self.send(200, {"since": scanner.iso(sd), "now": scanner.iso(scanner.now()), "count": len(items), "items": items,
                                       "note": "Informational only. Jet spikes never change threat ranks/scores."})
            if u.path == "/api/new_high":
                since = (qs.get("since") or [None])[0]
                mn = int((qs.get("min") or [scanner.HIGH])[0])
                mode = (qs.get("mode") or ["alert"])[0]
                sd = scanner.parse_t(since) if since else scanner.now() - timedelta(hours=1)
                if not sd: return self.send(400, {"error": "since must be ISO-8601, e.g. 2026-10-29T04:00:00Z"})
                if mode == "alert":   # push hook: rank >= push_min_rank AND confirmed by >= push_min_sources independent source families
                    cf = cfg(); pr = int(cf.get("push_min_rank", 7)); ps = int(cf.get("push_min_sources", 2))
                    rows = clusters_out(q("""SELECT * FROM clusters WHERE watchlist=0 AND high_at>=? AND rank>=? AND eff_families>=?
                                             ORDER BY rank DESC, score DESC""", (scanner.iso(sd), pr, ps)))
                else:                 # mode=all: every main-feed item with score>=min or rank>=7
                    rows = clusters_out(q("SELECT * FROM clusters WHERE watchlist=0 AND high_at>=? AND (score>=? OR rank>=7) ORDER BY rank DESC, score DESC",
                                          (scanner.iso(sd), mn)))
                return self.send(200, {"since": scanner.iso(sd), "min_score": mn, "mode": mode,
                                       "push_rule": {"push_min_rank": int(cfg().get("push_min_rank", 7)), "push_min_sources": int(cfg().get("push_min_sources", 2))} if mode == "alert" else None, "count": len(rows), "now": scanner.iso(scanner.now()),
                                       "items": [{k: r[k] for k in ("cluster_id", "score", "confidence", "category", "title", "location", "lat", "lon",
                                                                     "event_time", "high_at", "families", "links", "brief", "rank", "rising", "eff_families")} for r in rows]})
            m = addon_for(u.path)
            if m and hasattr(m, "handle_stream"): return m.handle_stream(u.path, qs, self)   # long-lived add-on responses (SSE /api/stream)
            if m:
                import inspect
                if "headers" in inspect.signature(m.handle_get).parameters:   # netpages: same-origin gate for IODA JSON
                    r = m.handle_get(u.path, qs, headers={k.lower(): v for k, v in self.headers.items()})
                else: r = m.handle_get(u.path, qs)
                try:   # Dec 4 2026 (Matt pt481u): story pages leave in English (translated now) or not at all (503 "Translating", never foreign text)
                    import wire_translate as _wtr
                    r = _wtr.guard_response(u.path, r)
                except Exception: pass
                if not (r and r[0] == 404 and self.not_found_page(u.path)): return self.send(*r)
                return
            if self.not_found_page(u.path): return
            return self.send(404, {"error": "not found"})
        except (BrokenPipeError, ConnectionResetError): return
        except Exception as ex:
            traceback.print_exc(); return self.send(500, {"error": str(ex)})

    def do_POST(self):
        try:
            import bot_shield
            if bot_shield.enforce(self):
                return
        except Exception:
            pass
        u = urlparse(self.path); d = self.body()
        try:
            if _deactivated_off(u.path):   # Dec 3 2026 t434u: retired pages are gone for POST too
                return _send_gone(self)
            if u.path == "/api/refresh":
                left = REFRESH_COOLDOWN - (time.time() - state["last_manual"])
                if left > 0: return self.send(429, {"status": "rate_limited", "retry_after_s": int(left) + 1})
                if state["scanning"]: return self.send(409, {"status": "busy"})
                state["last_manual"] = time.time()
                r = run_scan("manual")
                wake.set()
                return self.send(200, r)
            if u.path == "/api/interval":
                a = self.authed(d)
                if a != "ok": return self.send(429 if a == "locked" else 403, {"error": "too many attempts, wait 10 min" if a == "locked" else "admin passcode required"})
                try: m = int(d.get("minutes"))
                except Exception: m = None
                if m not in ALLOWED: return self.send(400, {"error": f"minutes must be one of {ALLOWED}"})
                c = cfg(); c["interval_minutes"] = m; save_json(CONFIG, c); wake.set()
                return self.send(200, {"status": "ok", "interval_minutes": m})
            if u.path == "/api/jets/settings":
                a = self.authed(d)
                if a != "ok": return self.send(429 if a == "locked" else 403, {"error": "too many attempts, wait 10 min" if a == "locked" else "admin passcode required"})
                c = cfg()
                if "k" in d:
                    try: k = round(float(d["k"]), 2)
                    except Exception: k = None
                    if k is None or not (jets.K_MIN <= k <= jets.K_MAX): return self.send(400, {"error": f"k must be between {jets.K_MIN} and {jets.K_MAX}"})
                    c["jet_spike_k"] = k
                if "enabled" in d: c["jet_spike_alerts_enabled"] = bool(d["enabled"])
                save_json(CONFIG, c)
                return self.send(200, {"status": "ok", "jet_spike_k": c.get("jet_spike_k", 2.0), "jet_spike_alerts_enabled": c.get("jet_spike_alerts_enabled", True)})
            if u.path == "/api/settings":
                a = self.authed(d)
                if a != "ok": return self.send(429 if a == "locked" else 403, {"error": "too many attempts, wait 10 min" if a == "locked" else "admin passcode required"})
                n = notify()
                if "phone" in d and str(d["phone"]).strip() != "":
                    p = norm_phone(str(d["phone"]))
                    if not p: return self.send(400, {"error": "Phone must be a valid US 10-digit number, e.g. (555) 555-0100"})
                    n["phone"] = p
                if d.get("clear_phone"): n["phone"] = ""
                ch = d.get("channels") or {}
                for k in ("sms", "email", "app"):
                    if k in ch: n["channels"][k] = bool(ch[k])
                if n["channels"]["sms"] and not n["phone"]:
                    return self.send(400, {"error": "Save a valid phone number before enabling SMS"})
                n["updated"] = scanner.iso(scanner.now())
                save_json(NOTIFY, n, 0o600)
                return self.send(200, {"status": "saved", **public_settings()})
            m = addon_for(u.path)
            if m and hasattr(m, "handle_post"):
                import inspect
                sig = inspect.signature(m.handle_post).parameters
                if "headers" in sig:   # newsletter: same-origin check, query-string token, raw form body
                    return self.send(*m.handle_post(u.path, d if isinstance(d, dict) else {}, ip=self.ip(), qs=parse_qs(u.query),
                                                    headers={k.lower(): v for k, v in self.headers.items()}, raw=getattr(self, "_raw", b"")))
                if "ip" in sig: return self.send(*m.handle_post(u.path, d, ip=self.ip()))   # in-memory rate limiting only
                return self.send(*m.handle_post(u.path, d))
            return self.send(404, {"error": "not found"})
        except Exception as ex:
            traceback.print_exc(); return self.send(500, {"error": str(ex)})

    def do_PUT(self):   # Comms Lab encrypted vault upload only: PUT /comms/auth/vault
        try:
            import bot_shield
            if bot_shield.enforce(self):
                return
        except Exception:
            pass
        u = urlparse(self.path); d = self.body()
        try:
            if u.path.rstrip("/") != "/comms/auth/vault": return self.send(405, {"error": "method not allowed"})
            return self.send(*_addon_mod("comms").handle_put(u.path, d if isinstance(d, dict) else {}, ip=self.ip(), headers={k.lower(): v for k, v in self.headers.items()}))
        except Exception as ex:
            traceback.print_exc(); return self.send(500, {"error": "server error"})

    def do_DELETE(self):   # Comms Map only: remove your own ephemeral pin (/comms/map/presence) or Public Booster (/comms/map/boosters)
        try:
            import bot_shield
            if bot_shield.enforce(self):
                return
        except Exception:
            pass
        u = urlparse(self.path); d = self.body()
        try:
            if not u.path.startswith("/comms/map/"): return self.send(405, {"error": "method not allowed"})
            if not d:
                q = parse_qs(u.query); d = {k: (q.get(k) or [""])[0] for k in ("id", "key")}
            return self.send(*_addon_mod("comms").handle_delete(u.path, d, ip=self.ip(), headers={k.lower(): v for k, v in self.headers.items()}))
        except Exception as ex:
            traceback.print_exc(); return self.send(500, {"error": str(ex)})

if __name__ == "__main__":
    passcode()
    if not os.path.exists(CONFIG): save_json(CONFIG, {"interval_minutes": 60})
    if not os.path.exists(NOTIFY): save_json(NOTIFY, NOTIFY_DEFAULT, 0o600)
    threading.Thread(target=scheduler, daemon=True).start()
    threading.Thread(target=jet_loop, daemon=True).start()
    try: import newsletter; newsletter.ensure_worker(force=True)   # newsletter scheduler: separate light process (newsletter_worker.py)
    except Exception: traceback.print_exc()
    print(f"Blackout dashboard on http://127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
