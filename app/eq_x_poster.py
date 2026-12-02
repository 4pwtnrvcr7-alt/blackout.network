#!/usr/bin/env python3
"""BLACKOUT.NETWORK earthquake -> X auto-poster (Dec 2 2026, Matt t231u-t234u).

Deterministic, $0 AI: every NEW earthquake in the USGS GeoJSON feed at or above EQ_X_MIN_MAG becomes one X post with Matt's
approved Chladni sand plate card (eq_x_assets/earthquake-x-card.jpg.b64, bundled in the image and decoded to local disk, no external fetch).

Rules this module enforces (tests/test_eq_x_poster.py):
  * Post text never contains a URL or a dotted domain (X bills a post with a URL at $0.200, plain text at $0.015) and ends with
    "Tracking this and more on Blackout Network." (no dot in the name). <= 280 characters.
  * One post per quake, ever: dedupe by exact USGS event id (including magnitude revisions of the same id) AND by a tight
    same-origin window (90 seconds, 30 km) that only catches split-network reports of the same event. Aftershocks are NOT
    duplicates: a distinct USGS event id more than 90 seconds later posts even at the same epicenter. We only ever post
    from USGS, so EMSC/GEOFON/JMA/INGV rows on /wire can never cause a second post.
  * First boot (no state file) seeds every quake currently in the feed as already seen and posts nothing, so a deploy never
    back-floods @BlkoutNtw. State is a small JSON file; if the disk is wiped (redeploy) the next boot just re-seeds. A restart can
    therefore skip a quake but can never double post.
  * Fully isolated: runs in its own daemon thread, every call wrapped in try/except, nothing here touches the scanner, push or DBs.
  * Missing credentials -> clean dry run (logs the exact text that would be posted). Secrets are never logged.

Env: EQ_X_ENABLED (1) | EQ_X_MIN_MAG (4.5) | EQ_X_DRY_RUN (0) | EQ_X_POLL_S (120) | EQ_X_MIN_AGE_MIN (10, lets USGS settle the first
magnitude) | EQ_X_MAX_AGE_MIN (120) | EQ_X_MAX_PER_POLL (5) | EQ_X_MAX_PER_DAY (60) | EQ_X_STATE (path) | EQ_X_IMAGE (path)
Credentials (Render env): OAuth 1.0a X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET  -or-  OAuth 2.0 user token
X_USER_ACCESS_TOKEN (scopes tweet.write, media.write)."""
import base64, hashlib, hmac, json, math, os, re, threading, time, traceback, urllib.parse, uuid
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FEEDS = {"4.5": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson",
         "2.5": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson",
         "all": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"}
API = "https://api.x.com"
UA = "blackout-scanner-worker/1.0 (eq-x-poster)"
SIGNOFF = "Tracking this and more on Blackout Network."
LIMIT = 280
DEDUPE_SEC, DEDUPE_KM = 90, 30.0
KEEP_S = 3 * 86400

STATUS = {"enabled": None, "mode": None, "min_mag": None, "seeded": None, "polls": 0, "posted": 0, "dry_run_logged": 0, "errors": 0,
          "last_poll_utc": None, "last_error": None, "creds": None}


def _log(msg):
    print("eq_x: " + msg, flush=True)


# ------------------------------------------------------------------ config
def cfg(env=None):
    e = os.environ if env is None else env
    def f(k, d):
        try: return float(e.get(k, d) or d)
        except ValueError: return float(d)
    return {"enabled": str(e.get("EQ_X_ENABLED", "1")).strip() not in ("0", "false", "no", "off", ""),
            "dry_run": str(e.get("EQ_X_DRY_RUN", "0")).strip() in ("1", "true", "yes", "on"),
            "min_mag": f("EQ_X_MIN_MAG", "4.5"), "poll_s": max(30, int(f("EQ_X_POLL_S", "120"))),
            "min_age_min": f("EQ_X_MIN_AGE_MIN", "10"), "max_age_min": f("EQ_X_MAX_AGE_MIN", "120"),
            "max_per_poll": int(f("EQ_X_MAX_PER_POLL", "5")), "max_per_day": int(f("EQ_X_MAX_PER_DAY", "60")),
            "state": e.get("EQ_X_STATE") or os.path.join(HERE, "eq_x_state.json"),
            "image": e.get("EQ_X_IMAGE") or os.path.join(HERE, "eq_x_assets", "earthquake-x-card.jpg")}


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
        return {"id": str(ft.get("id")), "mag": float(p["mag"]), "place": p.get("place") or "", "time": int(p["time"]),
                "lon": float(g[0]), "lat": float(g[1]), "depth_km": (float(g[2]) if len(g) > 2 and g[2] is not None else None),
                "felt": p.get("felt"), "cdi": p.get("cdi"), "mmi": p.get("mmi"), "tsunami": int(p.get("tsunami") or 0),
                "alert": p.get("alert"), "status": p.get("status")}
    except (TypeError, ValueError):
        return None


def build_text(ev):
    """The approved post. Optional sentences are dropped (least important first) until it fits in 280 characters."""
    place = clean_place(ev.get("place")) or "Unknown location"
    head = f"M{float(ev['mag']):.1f} Earthquake \u2014 {place}"
    occ = f"Occurred {fmt_when(ev['time'])}"
    d = ev.get("depth_km")
    if d is not None and d >= 0:
        occ += f" at a depth of {d:.1f} km ({int(round(d * 0.621371))} mi)"
    occ += f" ({_hemi(ev['lat'], 'N', 'S')}, {_hemi(ev['lon'], 'E', 'W')})."
    felt = ev.get("felt")
    felt_s = None
    if felt and int(felt) > 0:
        n = int(felt)
        felt_s = f"{n:,} felt report{'s' if n != 1 else ''} logged"
        lvl = ev.get("cdi") if ev.get("cdi") is not None else ev.get("mmi")
        if lvl is not None:
            lab, rom = mmi_text(lvl); felt_s += f" with {lab} shaking (MMI {rom})"
        felt_s += "."
    elif ev.get("mmi") is not None:
        lab, rom = mmi_text(ev["mmi"]); felt_s = f"Instrumental shaking: {lab} (MMI {rom})."
    tsu = "Tsunami: monitor official bulletins." if ev.get("tsunami") == 1 else None
    pager = f"PAGER alert: {str(ev['alert']).lower()}." if ev.get("alert") else None
    src = "Source: USGS."
    def assemble(opt):
        body = " ".join([occ] + [x for x in opt if x] + [src])
        return f"{head}\n\n{body}\n\n{SIGNOFF}"
    for opt in ([felt_s, pager, tsu], [felt_s, tsu], [tsu], []):
        t = assemble(opt)
        if len(t) <= LIMIT: return t
    over = len(assemble([])) - LIMIT
    place = place[:max(8, len(place) - over - 1)].rstrip(" ,") + "\u2026"
    return assemble([]).replace(clean_place(ev.get("place")), place, 1)


_URLISH = re.compile(r"https?://|www\.|[A-Za-z0-9-]\.(?:com|net|org|io|co|gov|edu|info|me|us|app|ly|news|xyz)\b", re.I)


def text_ok(t):
    return len(t) <= LIMIT and not _URLISH.search(t) and "blackout.network" not in t.lower() and t.rstrip().endswith(SIGNOFF)


# ------------------------------------------------------------------ dedupe + state
def km_between(a_lat, a_lon, b_lat, b_lon):
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2
    return 12742.0 * math.asin(math.sqrt(h))


def is_duplicate(ev, records):
    """True when ev is the same quake as any record.

    Blocked: exact USGS event id (including magnitude revisions) and split-network same-origin events
    (<= DEDUPE_SEC seconds and <= DEDUPE_KM km). Aftershocks are not duplicates: a distinct USGS event
    id more than 90 seconds later posts even at the same epicenter.
    """
    for r in records:
        if r.get("id") == ev["id"]: return True
        if abs(r["time"] - ev["time"]) <= DEDUPE_SEC * 1000 and km_between(ev["lat"], ev["lon"], r["lat"], r["lon"]) <= DEDUPE_KM:
            return True
    return False


def ensure_image(path):
    """The card ships in the repo as text base64 (earthquake-x-card.jpg.b64, so it can travel through any git tooling); decode it
    to disk once. Returns the path to a real JPEG on local disk (zero external fetch)."""
    if os.path.exists(path) and os.path.getsize(path) > 1000: return path
    src = os.path.join(HERE, "eq_x_assets", "earthquake-x-card.jpg.b64")
    raw = base64.b64decode(open(src).read())
    for p in (path, os.path.join(__import__("tempfile").gettempdir(), "earthquake-x-card.jpg")):
        try:
            with open(p, "wb") as f: f.write(raw)
            return p
        except OSError:
            continue
    raise OSError("cannot materialise the card image")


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
    return {"id": ev["id"], "time": ev["time"], "lat": ev["lat"], "lon": ev["lon"], "mag": ev["mag"], "status": status,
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
    url = API + "/2/tweets"
    try:
        r = requests.post(url, headers={**auth_header(kind, c, "POST", url), "User-Agent": UA}, json={"text": text, "media": {"media_ids": [media_id]}}, timeout=60)
    except Exception as ex:
        raise Ambiguous(type(ex).__name__)
    if r.status_code in (200, 201):
        try: return str((r.json().get("data") or {}).get("id") or "")
        except ValueError: return ""
    if r.status_code >= 500 or r.status_code == 429: raise Ambiguous(f"HTTP {r.status_code}")
    raise Failed(f"create HTTP {r.status_code} {r.text[:200]}")


# ------------------------------------------------------------------ poll
def feed_url(min_mag):
    return FEEDS["4.5"] if min_mag >= 4.5 else FEEDS["2.5"] if min_mag >= 2.5 else FEEDS["all"]


def fetch_events(requests, min_mag):
    r = requests.get(feed_url(min_mag), headers={"User-Agent": UA}, timeout=25)
    r.raise_for_status()
    return [e for e in (event_from_feature(f) for f in r.json().get("features", [])) if e]


def poll_once(requests=None, env=None, now=None, events=None):
    """One poll. Returns a dict of what happened. Never raises."""
    out = {"seeded": 0, "posted": [], "dry": [], "skipped": 0, "failed": [], "error": None}
    try:
        c = cfg(env); now = time.time() if now is None else now
        if not c["enabled"]: out["error"] = "disabled"; return out
        if requests is None:
            import requests as _rq; requests = _rq
        evs = events if events is not None else fetch_events(requests, c["min_mag"])
        evs = [e for e in evs if e["mag"] >= c["min_mag"]]
        st = load_state(c["state"])
        if st is None:   # first boot: everything already in the feed is history
            st = {"v": 1, "created": int(now), "events": []}
            for e in evs: st["events"].append(_rec(e, "seeded"))
            save_state(c["state"], st)
            out["seeded"] = len(evs); STATUS["seeded"] = len(evs)
            _log(f"first boot: seeded {len(evs)} existing quakes (M{c['min_mag']}+) as seen, nothing posted")
            return out
        kind, cr = creds(env); live = bool(kind) and not c["dry_run"]
        STATUS["mode"] = ("live-" + kind) if live else ("dry-run (EQ_X_DRY_RUN=1)" if c["dry_run"] else "dry-run (no X credentials)")
        today0 = int(now) - int(now) % 86400
        sent_today = sum(1 for r in st["events"] if r["status"] == "posted" and r.get("ts", 0) >= today0)
        n_poll = 0
        for e in sorted(evs, key=lambda x: x["time"]):
            age_min = (now * 1000 - e["time"]) / 60000.0
            known = next((r for r in st["events"] if r["id"] == e["id"]), None)
            if known and not (known["status"] == "failed" and known["tries"] < 3 and age_min <= c["max_age_min"]): continue
            if not known and is_duplicate(e, st["events"]): st["events"].append(_rec(e, "dup")); out["skipped"] += 1; continue
            if age_min > c["max_age_min"]: st["events"].append(_rec(e, "stale")); out["skipped"] += 1; continue
            if age_min < c["min_age_min"]: continue                 # let USGS settle the first magnitude; picked up next poll
            if n_poll >= c["max_per_poll"] or sent_today >= c["max_per_day"]:
                st["events"].append(_rec(e, "capped")); out["skipped"] += 1; continue
            text = build_text(e)
            if not text_ok(text):
                st["events"].append(_rec(e, "badtext")); out["skipped"] += 1; _log(f"refusing {e['id']}: text failed the no-URL/280 check"); continue
            if not live:
                _log(f"DRY RUN ({STATUS['mode']}) would post {e['id']}:\n{text}")
                st["events"].append(_rec(e, "dry")); out["dry"].append(text); STATUS["dry_run_logged"] += 1; continue
            rec = known or _rec(e, "pending")
            if not known: st["events"].append(rec)
            rec["status"] = "pending"; save_state(c["state"], st)   # write-ahead: a crash after this point can never re-post
            try:
                mid = upload_image(requests, kind, cr, ensure_image(c["image"]))
                pid = create_post(requests, kind, cr, text, mid)
                rec["status"] = "posted"; rec["ts"] = int(time.time()); rec["post_id"] = pid
                out["posted"].append(pid); STATUS["posted"] += 1; sent_today += 1; n_poll += 1
                _log(f"posted {e['id']} M{e['mag']:.1f} -> post {pid}")
            except Ambiguous as ex:
                rec["status"] = "unknown"; STATUS["errors"] += 1; STATUS["last_error"] = f"create: {ex}"[:200]
                _log(f"create-post outcome unknown for {e['id']} ({ex}); not retrying so it cannot double post")
            except Failed as ex:
                rec["tries"] += 1; rec["status"] = "failed"; out["failed"].append(str(ex)[:200])
                STATUS["errors"] += 1; STATUS["last_error"] = str(ex)[:200]; _log(f"failed {e['id']} try {rec['tries']}/3: {str(ex)[:200]}")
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
    _log(f"init enabled={c['enabled']} min_mag={c['min_mag']} dry_run_env={c['dry_run']} creds={kind or 'none'} "
         f"-> {'LIVE' if (kind and not c['dry_run']) else 'DRY RUN (no posts)'} poll={c['poll_s']}s")
    try: _log(f"card image ready: {os.path.getsize(ensure_image(c['image']))} bytes")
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
