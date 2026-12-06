"""BLACKOUT.NETWORK bulk feed fetcher (2026-12-05, CD-108: Matt pt627u/pt628u "way more sources, goal over a million; first 10,000 good feeds").

SEPARATE from the core scan cycle on purpose: a daemon thread fetches EVERY feed in bulk_feeds.jsonl once per cycle
(BN_BULK_CYCLE_S, default 600) with its own thread pool, per-host rate limit and conditional GETs (ETag / If-Modified-Since). The scanner's one
"[bulk]" source only DRAINS the items that thread produced, so the 191 core feeds and their cycle time are never slowed by it.
No feed is skipped or demoted: each cycle attempts all of them, and the cycle log line reports configured / fetched / ok / fail / cycle_s.
Items must classify into a real category (S.classify != other), are capped per feed, low base score, never official, so one lone local item
can raise nothing above rank 4 (rank_cluster caps non-official single sources) while many independent outlets still corroborate each other.
Kill switches: env BN_BULK=0, or a file named sources_bulk_off next to this module. Feed list is public RSS/Atom only (no social, no search scraping).
"""
import gzip, json, os, re, threading, time, hashlib, email.utils
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
import requests
import scanner as S
try:
    import ml_classify as ML
except Exception:   # never let the classifier take the scanner down
    ML = None
try:
    import bulk_strict as STRICT
except Exception:
    STRICT = None
STRICT_ON = os.environ.get("BN_BULK_STRICT", "1") != "0"
if os.environ.get("BN_BULK_ML", "0") != "1":   # Dec 5 2026 dry run: multilingual keyword match was ~50% precise (sport, film, economy hits); off until it passes QA
    ML = None

HERE = os.path.dirname(os.path.abspath(__file__))
LIST = os.path.join(os.path.dirname(HERE), os.environ.get("BN_BULK_LIST", "bulk_feeds.jsonl"))   # main scanner: bulk_feeds.jsonl; shard worker: bulk_feeds_shard1.jsonl
REMOTE = (os.environ.get("BN_BULK_REMOTE_URL") or "").rstrip("/")          # main scanner pulls the shard worker's items from here (GET /items)
TOKEN = os.environ.get("BN_BULK_TOKEN", "")
UA = {"User-Agent": "Mozilla/5.0 (BlackoutNetwork early-warning research monitor; +https://blackout.network)",
      "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"}
CYCLE_S = int(os.environ.get("BN_BULK_CYCLE_S", "600") or 600)
WORKERS = int(os.environ.get("BN_BULK_WORKERS", "48") or 48)
TIMEOUT = float(os.environ.get("BN_BULK_TIMEOUT", "10") or 10)
MAX_BYTES = 400_000
PER_FEED = 2
DRAIN_MAX = int(os.environ.get("BN_BULK_DRAIN_MAX", "1200") or 1200)   # items handed to ingest per core cycle (newest first), so a first fill never swamps clustering
MAXAGE_D = 2
SEEN_KEEP = int(os.environ.get("BN_BULK_SEEN_KEEP", "600") or 0)        # CD-115: per-feed seen ids kept (0 = old clear-at-400)
V2_BYPASS = os.environ.get("BN_BULK_V2_BYPASS", "1") != "0"
V2_OTHER = os.environ.get("BN_BULK_V2_OTHER", "1") != "0"                # CD-115: strict-v2 incidents with no scanner category publish as "other"              # CD-115: strict-v2 matches skip the THREAT keyword pre-filter
PER_HOST = 2
ST = {"started": False, "configured": 0, "cycles": 0, "last": {}}
_BUF, _SEEN, _COND, _TITLES, _GRAMDOM = deque(maxlen=20000), {}, {}, set(), {}
_SD = [0, []]   # strict-filter drops this cycle: count, sample titles
_LK = threading.Lock(); _HOSTSEM = {}

THREAT = re.compile(r"\b(killed|dead|deaths?|died|casualt|injur|wounded|evacuat|missile|airstrike|strikes?|attack|shelling|drone|troops|invasion|war\b|"
                    r"explosion|blast|outbreak|epidemic|virus|infect|riot|clashes|unrest|curfew|sanction|emergency|martial law|coup|"
                    r"default|collapse|crash|quake|earthquake|tsunami|flood|cyclone|hurricane|typhoon|wildfire|eruption|volcan|tornado|storm|"
                    r"ransomware|hack|breach|outage|blackout|cyber|terror|hostage|shooting|shot|gunman|stabb|murder|arrest|police|fire\b|"
                    r"nuclear|radiation|chemical|spill|derail|ebola|marburg|h5n1|bird flu|cholera|mpox|measles|plague|hijack|warship|ceasefire|"
                    r"protest|crackdown|explosi|missing|rescue|collapsed|landslide|blaze|power cut)", re.I)
NOISE = re.compile(r"\b(podcast|quiz|recipe|recipes|cheesecake|review|opinion|horoscope|crossword|in pictures|watch:|live blog|sport|football|soccer|cricket|nba|nfl|"
                   r"oscar|celebrity|thesis|dissertation|seminar|lecture|webinar|conference|workshop|book|novel|album|concert|festival|fashion|gaming|game|games|movie|deals?|guide|hacks?|hackathon|tinder|eshop|trailer|season|episode|wedding|"
                   r"wins?|won|beat|beats|team|teams|match|league|cup|coach|players?|goals?|derby|tournament|olympics?|transfer|tribute|christmas|charity|awards?|"
                   r"selected|selection|anniversary|bus strikes?|rail strikes?|strike action|walkout|horror film|star wars|solar war|price war|trade war|culture war)\b", re.I)

def enabled():
    return os.environ.get("BN_BULK", "1") != "0" and not os.path.exists(os.path.join(HERE, "sources_bulk_off")) and os.path.exists(LIST)

def load():
    with open(LIST, "r", encoding="utf-8") as f: return [json.loads(l) for l in f if l.strip()]

def _one(feed):
    u = feed["url"]; host = urlparse(u).netloc.lower()
    with _LK: sem = _HOSTSEM.setdefault(host, threading.Semaphore(PER_HOST))
    h = dict(UA); c = _COND.get(u)
    if c:
        if c.get("etag"): h["If-None-Match"] = c["etag"]
        if c.get("lm"): h["If-Modified-Since"] = c["lm"]
    with sem:
        try:
            r = requests.get(u, headers=h, timeout=(5, TIMEOUT), stream=True)
            if r.status_code == 304: r.close(); return feed, True, []
            r.raise_for_status()
            parts, n, t_end = [], 0, time.monotonic() + 20      # overall read deadline: a slow-drip host cannot hold a worker
            for ch in r.iter_content(65536):
                if time.monotonic() > t_end: break          # read to the cap or EOF (a single read() can return a partial buffer)
                parts.append(ch); n += len(ch)
                if n >= MAX_BYTES: break
            body = b"".join(parts); r.close()
            if not body.strip(): return feed, False, "EmptyBody"
            _COND[u] = {"etag": r.headers.get("ETag") or "", "lm": r.headers.get("Last-Modified") or ""}
            try: rows = S.rss_items(body)
            except Exception as ex:
                if len(body) < MAX_BYTES - 100: return feed, False, f"ParseError: {str(ex)[:60]}"
                try: rows = S.rss_items(_trim(body))
                except Exception as ex2: return feed, False, f"ParseError: {str(ex2)[:60]}"
            return feed, True, _items(feed, rows)
        except Exception as ex:
            return feed, False, f"{type(ex).__name__}: {str(ex)[:60]}"

def _trim(b):
    """Feeds bigger than MAX_BYTES arrive cut mid-item (unclosed CDATA): keep whole items only and close the document."""
    i = max(b.rfind(b"</item>"), b.rfind(b"</entry>"))
    if i < 0: return b
    end = i + (7 if b[i:i + 7] == b"</item>" else 8)
    tail = b"</channel></rss>" if b[i:i + 7] == b"</item>" else b"</feed>"
    return b[:end] + tail

def _grams(t):
    w = re.findall(r"\w+", t.lower()); return {" ".join(w[i:i + 3]) for i in range(len(w) - 2)}

def _items(feed, rows):
    out = []; fam = urlparse(feed["url"]).netloc.lower().removeprefix("www."); dom = ".".join(fam.split(".")[-2:])
    seen = _SEEN.setdefault(feed["url"], {})   # CD-115: insertion-ordered dict, oldest ids trimmed (was a set cleared at 400 -> whole feed re-seen)
    cut = S.now() - timedelta(days=MAXAGE_D)
    for e in rows:
        t = S.parse_t(e.get("pubDate") or e.get("updated") or e.get("published") or e.get("date"))
        if not t or t < cut: continue
        title = S.strip(e.get("title"))
        if len(title.split()) < 3: continue
        link = e.get("link") or feed["url"]
        nid = hashlib.sha1((e.get("guid") or e.get("id") or link or title).encode("utf-8", "replace")).hexdigest()[:20]
        if nid in seen: continue
        seen[nid] = 1
        desc = S.strip(e.get("description") or e.get("summary") or e.get("content"))[:400]
        if NOISE.search(title): continue
        en = bool(THREAT.search(title))                                    # English incident headline (same rails as the wide-net news feeds)
        if not en and V2_BYPASS and STRICT is not None and STRICT.strict(title):   # CD-115: a strict-v2 incident headline needs no THREAT keyword
            en = True
        mcat = None if en or ML is None else ML.classify(title, desc)      # else: multilingual incident keywords (es, fr, de, ru, ar, zh, ja, ...)
        if not en and not mcat: continue
        if STRICT_ON and (STRICT is None or not STRICT.strict(title)):   # only high-confidence incident headlines publish; the rest is logged
            with _LK:
                _SD[0] += 1
                if len(_SD[1]) < 8: _SD[1].append(title[:90])
            continue
        nt = re.sub(r"[^a-z0-9 ]", "", title.lower())[:90]
        with _LK:
            if nt in _TITLES: continue                                     # same headline from another feed this cycle
            _TITLES.add(nt)
        gr = _grams(title)
        with _LK:
            if any(len(_GRAMDOM.get(g, ())) >= 3 and dom not in _GRAMDOM[g] for g in gr): continue   # templated spam / syndicated copy seen on 3+ other domains
            for g in gr: _GRAMDOM.setdefault(g, set()).add(dom)
        cat = S.classify(title + " " + desc, "other") if en else mcat
        if cat == "other" or not cat:
            # CD-115: local crime / crashes / fires have no scanner category; a strict-v2 headline keeps "other" (BN_BULK_V2_OTHER=0 = old drop)
            if not (V2_OTHER and STRICT_ON and STRICT is not None and en): continue
            cat = "other"
        out.append(S.item(feed.get("site") or fam, fam, "bulk|" + nid, title, cat, link, t, location=None, base=5, official=False,
                          extra={"tier": "news", "bulk": True, "cc": feed.get("cc"), "desc": desc[:200]}))
        if len(out) >= PER_FEED: break
    if SEEN_KEEP <= 0:
        if len(seen) > 400: seen.clear()                                   # legacy behaviour (BN_BULK_SEEN_KEEP=0)
    elif len(seen) > SEEN_KEEP:
        for k in list(seen)[:len(seen) - SEEN_KEEP]: del seen[k]
    return out

def _cycle(feeds):
    if len(_TITLES) > 60000: _TITLES.clear()
    _GRAMDOM.clear(); _SD[0] = 0; _SD[1].clear()
    t0 = time.monotonic(); ok = fail = n_items = 0; fails = {}
    with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="bulk") as ex:
        for feed, good, res in ex.map(_one, feeds):
            if good:
                ok += 1; n_items += len(res)
                for it in res: _BUF.append(it)
            else:
                fail += 1; fails[res.split(":")[0]] = fails.get(res.split(":")[0], 0) + 1
    el = round(time.monotonic() - t0, 1)
    ST["cycles"] += 1
    ST["last"] = {"configured": len(feeds), "fetched": ok + fail, "ok": ok, "fail": fail, "new_items": n_items, "cycle_s": el, "fail_kinds": fails,
                  "strict_dropped": _SD[0], "strict_dropped_sample": list(_SD[1])}
    print(f"bulk watchdog: configured={len(feeds)} fetched={ok + fail} ok={ok} fail={fail} new_items={n_items} cycle_s={el} "
          f"fail_kinds={dict(sorted(fails.items(), key=lambda kv: -kv[1])[:6])} strict_dropped={_SD[0]} sample={_SD[1][:5]}", flush=True)
    if ok + fail < len(feeds): print(f"ALERT bulk watchdog: fetched {ok + fail} < configured {len(feeds)}", flush=True)
    if el > CYCLE_S: print(f"ALERT bulk watchdog: cycle {el}s exceeds {CYCLE_S}s", flush=True)

def _loop():
    try: feeds = load()
    except Exception as ex:
        print(f"bulk: feed list load failed: {type(ex).__name__}: {ex}", flush=True); return
    ST["configured"] = len(feeds)
    time.sleep(20)                               # let the first core cycle start before the bulk thread competes for the network
    while True:
        t0 = time.monotonic()
        try: _cycle(feeds)
        except Exception as ex: print(f"bulk: cycle error {type(ex).__name__}: {ex}", flush=True)
        time.sleep(max(5.0, CYCLE_S - (time.monotonic() - t0)))

def _start():
    with _LK:
        if ST["started"]: return
        ST["started"] = True
    threading.Thread(target=_loop, name="bulk-fetch", daemon=True).start()

_RING, _SEQ = deque(maxlen=20000), [0]
def take_since(since):
    """Shard worker side: items with seq > since (moved out of _BUF into a numbered ring so a failed GET loses nothing)."""
    with _LK:
        while True:
            try: it = _BUF.popleft()
            except IndexError: break
            _SEQ[0] += 1; _RING.append((_SEQ[0], it))
        out = [it for q, it in _RING if q > since][:DRAIN_MAX]
        last = max([q for q, _ in _RING if q > since][:DRAIN_MAX] or [since])
    return out, last

_REMOTE_ST = {"since": 0, "ok": 0, "fail": 0, "last_err": None, "last_n": 0, "remote": {}}
def _pull_remote():
    if not REMOTE: return []
    try:
        r = requests.get(f"{REMOTE}/items", params={"since": _REMOTE_ST["since"]}, headers={"X-BN-Bulk-Token": TOKEN, **UA}, timeout=(5, 25))
        r.raise_for_status(); j = r.json()
        if j.get("since") is not None and int(j["since"]) < _REMOTE_ST["since"]: _REMOTE_ST["since"] = 0   # shard restarted: its numbering restarted
        _REMOTE_ST.update(since=int(j.get("last") or _REMOTE_ST["since"]), ok=_REMOTE_ST["ok"] + 1, last_n=len(j.get("items") or []), remote=j.get("stats") or {})
        return [it for it in (j.get("items") or []) if isinstance(it, dict) and it.get("id") and it.get("title")]
    except Exception as ex:
        _REMOTE_ST.update(fail=_REMOTE_ST["fail"] + 1, last_err=f"{type(ex).__name__}: {str(ex)[:100]}")
        print(f"bulk: shard pull failed: {_REMOTE_ST['last_err']}", flush=True)
        return []

def drain():
    _start(); allv = _pull_remote()
    while True:
        try: allv.append(_BUF.popleft())
        except IndexError: break
    allv.sort(key=lambda it: it.get("event_time") or "", reverse=True)
    out, rest = allv[:DRAIN_MAX], allv[DRAIN_MAX:]
    for it in reversed(rest): _BUF.appendleft(it)          # backlog waits for the next cycle (bounded by the deque)
    rs = _REMOTE_ST["remote"].get("last") or {}
    print(f"bulk drain: local_configured={ST['configured']} shard_configured={_REMOTE_ST['remote'].get('configured', 0)} "
          f"total_configured={ST['configured'] + int(_REMOTE_ST['remote'].get('configured') or 0)} shard_fetched={rs.get('fetched')} shard_ok={rs.get('ok')} "
          f"shard_cycle_s={rs.get('cycle_s')} shard_items={_REMOTE_ST['last_n']} shard_pull_fail={_REMOTE_ST['fail']} handed={len(out)} backlog={len(rest)}", flush=True)
    return out, {"backlog": len(rest), "bulk_configured": ST["configured"], "shard": {k: v for k, v in _REMOTE_ST.items() if k != "remote"}, **ST["last"]}

def sources():
    if not enabled(): return []
    try: n = len(load())
    except Exception: n = 0
    return [(f"[bulk] directory feeds ({n} RSS/Atom feeds, own fetcher)" + (" + shard worker" if REMOTE else ""), os.path.basename(LIST), drain)]

BULK_SOURCES = sources()
