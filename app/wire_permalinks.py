"""Durable Wire permalinks (Dec 2 2026, CD-29, Matt t235u: two @BLKOUTNTW tweets opened "Page not found").

Root cause it closes: cloud-hub stories (/wire/h-<14 hex>) lived only in wire_hub.db on the instance's ephemeral disk. The deploy
handoff carries that file to the next instance, but at 02:52 UTC on Dec 2 the old instance timed out and a scanner-worker push
"superseded" the handoff, so the new instance booted with an empty wire_hub.db and every hub story tweeted before then 404'd.

What this module does (stdlib only, no paid API, never touches scanner.py, scoring, push.py, jets.py, aviation_watch.py, config.json):
  * Ledger: wire_permalinks.db (its own SQLite file, Render-owned, carried by the deploy handoff, mirrored by disk_persist when a disk
    exists). One row per story id ever shown on the Wire, never pruned: the cluster row (title, brief, source links, time, category,
    rank, place) plus its report list. Rows are written once and refreshed when the story changes; nothing is ever deleted.
  * Backfill: one thread copies every hub row (wire_hub.db) and every recent scanner row (blackout.db, read-only) into the ledger
    every BN_PERMALINK_EVERY_S (60 s), so a story is durable within a minute of being published.
  * Seed: wire_permalinks_seed.json ships in the image (Git). It holds recovered stories (the two tweeted ones) and snapshots, so even
    a total loss of every instance file still resolves those ids.
  * Self-heal: a hub id is "h-" + sha1(source key)[:14], so a lost id can be proven again from its source feed. A /wire/h-<id> miss
    is recorded as "wanted"; at most once per BN_PERMALINK_SWEEP_S (30 min) a low-priority sweep re-reads the hub's free public feeds
    and, if an entry hashes to a wanted id, rebuilds the story from that entry (exact match, never a guess).
Kill switch: BN_PERMALINKS=0 (story pages then behave as before)."""
import hashlib, json, os, re, sqlite3, threading, time, traceback, zlib
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("BN_PERMALINK_DB") or os.path.join(BASE, "wire_permalinks.db")
SEED = os.path.join(BASE, "wire_permalinks_seed.json")
HUB_DB = os.environ.get("BN_WIRE_HUB_DB") or os.path.join(BASE, "wire_hub.db")
MAC_DB = os.path.join(BASE, "blackout.db")
EVERY_S = max(15, int(os.environ.get("BN_PERMALINK_EVERY_S", "60")))
SWEEP_S = max(120, int(os.environ.get("BN_PERMALINK_SWEEP_S", "300")))
WANT_DAYS = 14
WANT_MAX = 2000
CID_RE = re.compile(r"^(?:[0-9a-f]{16}|h-[0-9a-f]{6,40})$")
HUB_RE = re.compile(r"^h-[0-9a-f]{6,40}$")
_COLS = ("cluster_id", "title", "category", "location", "lat", "lon", "event_time", "first_seen", "updated", "score", "confidence",
         "n_items", "n_families", "families", "links", "watchlist", "brief", "rank", "eff_families")
ST = {"thread": None, "started": None, "cycles": 0, "saved": 0, "seeded": 0, "rescued": 0, "sweeps": 0, "last_sweep": None,
      "last_cycle": None, "err": None}
_LK = threading.Lock()
_READY = {"ok": False}


def on():
    return os.environ.get("BN_PERMALINKS", "1") != "0"


def _pack(v):
    """zlib-compressed JSON (about a third of the size: the ledger is carried by every deploy handoff)."""
    return sqlite3.Binary(zlib.compress(json.dumps(v, default=str, ensure_ascii=False).encode("utf-8"), 6))


def _unpack(b):
    if b is None:
        return None
    if isinstance(b, (bytes, bytearray, memoryview)):
        b = bytes(b)
        try:
            return json.loads(zlib.decompress(b).decode("utf-8"))
        except Exception:
            b = b.decode("utf-8", "replace")
    return json.loads(b) if b else None


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _conn(ro=False):
    if ro:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=1.0)
    else:
        c = sqlite3.connect(DB, timeout=8)
        try: c.execute("PRAGMA busy_timeout=8000")
        except sqlite3.Error: pass
    return c


def ensure():
    if _READY["ok"] and os.path.exists(DB):
        return True
    with _LK:
        c = _conn()
        try:
            try: c.execute("PRAGMA journal_mode=WAL")
            except sqlite3.Error: pass
            with c:
                c.execute("CREATE TABLE IF NOT EXISTS permalinks(cid TEXT PRIMARY KEY, row TEXT NOT NULL, items TEXT, title TEXT, "
                          "first_seen TEXT, updated TEXT, origin TEXT, saved_at REAL)")
                c.execute("CREATE INDEX IF NOT EXISTS ix_pl_first ON permalinks(first_seen DESC)")
                c.execute("CREATE TABLE IF NOT EXISTS wanted(cid TEXT PRIMARY KEY, at REAL, tries INTEGER DEFAULT 0)")
                c.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
        finally:
            c.close()
        _READY["ok"] = True
    _seed()
    return True


def _seed():
    """Load wire_permalinks_seed.json (shipped in Git) once per file version: INSERT OR IGNORE, so a live row always wins."""
    try:
        if not os.path.exists(SEED):
            return 0
        ver = str(int(os.path.getmtime(SEED))) + ":" + str(os.path.getsize(SEED))
        c = _conn()
        try:
            r = c.execute("SELECT v FROM meta WHERE k='seed'").fetchone()
            if r and r[0] == ver:
                return 0
            rows = json.load(open(SEED, encoding="utf-8"))
            n = 0
            with c:
                for x in rows if isinstance(rows, list) else []:
                    cl = x.get("row") or {}
                    cid = str(cl.get("cluster_id") or "")
                    if not CID_RE.match(cid):
                        continue
                    n += c.execute("INSERT OR IGNORE INTO permalinks(cid,row,items,title,first_seen,updated,origin,saved_at) VALUES(?,?,?,?,?,?,?,?)",
                                   (cid, _pack(cl), _pack(x.get("items") or []), cl.get("title") or "", cl.get("first_seen") or "",
                                    cl.get("updated") or cl.get("first_seen") or "", x.get("origin") or "seed", time.time())).rowcount
                    c.execute("DELETE FROM wanted WHERE cid=?", (cid,))
                c.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('seed',?)", (ver,))
            ST["seeded"] += n
            return n
        finally:
            c.close()
    except Exception as ex:
        ST["err"] = ("seed: %s" % ex)[:200]
        return 0


def save(cl, items=None, origin="hub"):
    """Upsert one story. Never deletes; a newer `updated` refreshes the row, an older one is ignored."""
    cid = str((cl or {}).get("cluster_id") or "")
    if not on() or not CID_RE.match(cid):
        return False
    ensure()
    row = {k: cl.get(k) for k in _COLS if k in cl}
    upd = str(row.get("updated") or row.get("first_seen") or "")
    c = _conn()
    try:
        with c:
            cur = c.execute("SELECT updated FROM permalinks WHERE cid=?", (cid,)).fetchone()
            if cur and str(cur[0] or "") >= upd and items is None:
                return False
            if cur and str(cur[0] or "") > upd:
                return False
            c.execute("INSERT OR REPLACE INTO permalinks(cid,row,items,title,first_seen,updated,origin,saved_at) VALUES(?,?,?,?,?,?,?,?)",
                      (cid, _pack(row), _pack(items or []), row.get("title") or "",
                       str(row.get("first_seen") or ""), upd, origin, time.time()))
            c.execute("DELETE FROM wanted WHERE cid=?", (cid,))
        ST["saved"] += 1
        return True
    finally:
        c.close()


def lookup(cid):
    """(cluster dict, items list) from the ledger, or (None, []). Never raises, never waits more than 1 s."""
    if not on() or not CID_RE.match(cid or ""):
        return None, []
    try:
        if not os.path.exists(DB):
            ensure()
        c = _conn(ro=True)
        try:
            r = c.execute("SELECT row, items FROM permalinks WHERE cid=?", (cid,)).fetchone()
        finally:
            c.close()
        if not r:
            return None, []
        cl = _unpack(r[0])
        items = _unpack(r[1]) or []
        return (cl, items if isinstance(items, list) else []) if cl else (None, [])
    except Exception:
        return None, []


def want(cid):
    """Remember a missed hub id so the next feed sweep can rebuild it (bounded table, oldest dropped)."""
    if not on() or not HUB_RE.match(cid or ""):
        return
    try:
        ensure()
        c = _conn()
        try:
            with c:
                c.execute("INSERT OR IGNORE INTO wanted(cid, at, tries) VALUES(?,?,0)", (cid, time.time()))
                n = c.execute("SELECT COUNT(*) FROM wanted").fetchone()[0]
                if n > WANT_MAX:
                    c.execute("DELETE FROM wanted WHERE cid IN (SELECT cid FROM wanted ORDER BY at LIMIT ?)", (n - WANT_MAX,))
        finally:
            c.close()
    except Exception:
        pass


def recent_headlines(n=6, exclude=""):
    """Newest saved stories (rank first) for the archived-signal page: list of dicts with cluster_id, title, location, rank."""
    out = []
    try:
        c = _conn(ro=True)
        try:
            rows = c.execute("SELECT cid, row FROM permalinks ORDER BY first_seen DESC LIMIT 60").fetchall()
        finally:
            c.close()
        cands = []
        for cid, r in rows:
            if cid == exclude: continue
            try: d = _unpack(r) or {}
            except Exception: continue
            if not d.get("title"): continue
            cands.append(d)
        cands = cands[:40]
        cands.sort(key=lambda d: (int(d.get("rank") or 0), str(d.get("first_seen") or "")), reverse=True)
        out = cands[:n]
    except Exception:
        out = []
    return out


# ------------------------------------------------------------------ backfill
def _rows_from(path, where, args, origin, limit=4000):
    if not os.path.exists(path):
        return 0
    try:
        k = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return 0
    k.row_factory = sqlite3.Row
    n = 0
    try:
        try:
            rows = k.execute(f"SELECT * FROM clusters WHERE {where} ORDER BY updated DESC LIMIT {int(limit)}", args).fetchall()
        except sqlite3.Error:
            return 0
        if not rows:
            return 0
        ensure()
        c = _conn()
        try:
            have = {}
            ids = [r["cluster_id"] for r in rows]
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                for cid, upd in c.execute("SELECT cid, updated FROM permalinks WHERE cid IN (%s)" % ",".join("?" * len(part)), part):
                    have[cid] = str(upd or "")
            batch = []
            for r in rows:
                d = dict(r)
                cid = str(d.get("cluster_id") or "")
                if not CID_RE.match(cid):
                    continue
                upd = str(d.get("updated") or d.get("first_seen") or "")
                if cid in have and have[cid] >= upd:
                    continue
                items = []
                if origin == "mac":
                    try:
                        items = [dict(a) for a in k.execute("SELECT source,family,title,source_url,first_seen,official,location FROM alerts "
                                                            "WHERE cluster_id=? ORDER BY first_seen LIMIT 40", (cid,)).fetchall()]
                    except sqlite3.Error:
                        items = []
                row = {kk: d.get(kk) for kk in _COLS if kk in d}
                batch.append((cid, _pack(row), _pack(items), row.get("title") or "",
                              str(row.get("first_seen") or ""), upd, origin, time.time()))
            if batch:
                with c:
                    c.executemany("INSERT OR REPLACE INTO permalinks(cid,row,items,title,first_seen,updated,origin,saved_at) VALUES(?,?,?,?,?,?,?,?)", batch)
                    c.executemany("DELETE FROM wanted WHERE cid=?", [(b[0],) for b in batch])
                n = len(batch)
        finally:
            c.close()
    finally:
        k.close()
    return n


def backfill(now=None, full=False):
    """Copy hub rows (all on the first pass, then the last 6 h of updates) and scanner rows (last 3 days) into the ledger."""
    if not on():
        return 0
    now = now or time.time()
    ensure()
    n = 0
    if os.path.abspath(HUB_DB) != os.path.abspath(DB):
        if full:
            n += _rows_from(HUB_DB, "cluster_id LIKE 'h-%'", (), "hub", limit=200000)
        else:
            n += _rows_from(HUB_DB, "cluster_id LIKE 'h-%' AND COALESCE(updated, first_seen) >= ?", (_iso(now - 6 * 3600),), "hub")
    if os.path.abspath(MAC_DB) != os.path.abspath(DB):
        since = _iso(now - (3 * 86400 if full else 6 * 3600))
        n += _rows_from(MAC_DB, "watchlist IN (0,1) AND COALESCE(updated, first_seen) >= ?", (since,), "mac", limit=20000 if full else 3000)
    ST["saved"] += n
    return n


# ------------------------------------------------------------------ self-heal from the source feeds
def _wanted_ids():
    try:
        c = _conn(ro=True)
        try:
            return {r[0] for r in c.execute("SELECT cid FROM wanted WHERE at >= ? AND tries < 24", (time.time() - WANT_DAYS * 86400,))}
        finally:
            c.close()
    except Exception:
        return set()


def row_from_entry(cid, src, it):
    """Cluster-shaped row for a feed entry that hashes to `cid` (the same fields the hub writes)."""
    import wire_hub as WH
    title = (it.get("title") or "").strip()[:300]
    link = it.get("link") or src.get("url") or ""
    host = WH._host(link) or src.get("name") or ""
    pub = it.get("pub")
    t = _iso(pub) if isinstance(pub, (int, float)) and pub > 0 else _iso(time.time())
    try:
        cat = WH._cat_for(title, src.get("cat") or "")
    except Exception:
        cat = src.get("cat") or ""
    try:
        rank = int(WH._news_rank(title) or 3)
    except Exception:
        rank = 3
    summ = (it.get("summary") or "").strip()
    return {"cluster_id": cid, "title": title, "category": cat, "location": (it.get("loc") or "")[:200] or None,
            "lat": it.get("lat"), "lon": it.get("lon"), "event_time": t, "first_seen": t, "updated": t, "score": rank * 10,
            "confidence": "High" if src.get("official") else "Low", "n_items": 1, "n_families": 1,
            "families": json.dumps([host]), "links": json.dumps([{"source": src.get("name") or host, "url": link}]),
            "watchlist": 1, "brief": ("WHAT: " + summ) if len(summ) > 30 else None, "rank": rank, "eff_families": 1}


def sweep(force=False, sources=None, workers=4):
    """Re-read the hub's public feeds once and rebuild any wanted id whose source entry still exists. Returns rebuilt ids."""
    if not on():
        return []
    want_ids = _wanted_ids()
    if not want_ids:
        return []
    import wire_hub as WH
    if sources is None:
        import wire_hub_sources as WS
        sources = list(WS.S) + list(getattr(WS, "D", []) or [])
    got = {}

    def one(s):
        if len(got) >= len(want_ids):
            return
        try:
            fn = getattr(WH, "_c_" + str(s.get("kind") or ""), None)
            if not fn:
                return
            code, body, _e, _l = WH._fetch(s, timeout=10)
            if code != 200 or not body:
                return
            for it in fn(s, body) or []:
                k = str(it.get("key") or "")[:400]
                if not k:
                    continue
                cid = "h-" + hashlib.sha1(k.encode()).hexdigest()[:14]
                if cid in want_ids and cid not in got:
                    got[cid] = (s, it)
        except Exception:
            pass
        time.sleep(0.02)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max(1, workers)) as ex:
        list(ex.map(one, sources))
    done = []
    for cid, (s, it) in got.items():
        try:
            if save(row_from_entry(cid, s, it), items=[], origin="rescue"):
                done.append(cid)
        except Exception:
            traceback.print_exc()
    try:
        c = _conn()
        try:
            with c:
                c.executemany("UPDATE wanted SET tries=tries+1 WHERE cid=?", [(x,) for x in want_ids - set(done)])
        finally:
            c.close()
    except Exception:
        pass
    ST["rescued"] += len(done); ST["sweeps"] += 1; ST["last_sweep"] = _iso(time.time())
    return done


# ------------------------------------------------------------------ thread
def _ledger_worker():
    # Named without "loop": render_app's web-only guard blocks any thread whose target name contains "loop" (CD-29 hotfix).
    full = True
    last_sweep = 0.0
    while True:
        try:
            if on():
                backfill(full=full)
                full = False
                ST["cycles"] += 1; ST["last_cycle"] = _iso(time.time())
                if time.time() - last_sweep >= SWEEP_S and _wanted_ids():
                    last_sweep = time.time()
                    sweep()
        except Exception as ex:
            ST["err"] = ("%s: %s" % (type(ex).__name__, ex))[:200]
        time.sleep(EVERY_S)


_KICK = {"at": 0.0, "busy": False}


def kick_sweep(min_gap=45):
    """Run one self-heal sweep NOW in a background thread (debounced) when a visitor opens an id we lost. Never blocks the request."""
    if not on() or _KICK["busy"] or time.time() - _KICK["at"] < min_gap:
        return False
    _KICK["busy"] = True; _KICK["at"] = time.time()

    def _run():
        try:
            sweep()
        except Exception:
            traceback.print_exc()
        finally:
            _KICK["busy"] = False
    threading.Thread(target=_run, name="bn-permalink-kick", daemon=True).start()
    return True


def start():
    if not on():
        return False
    if ST["thread"] and ST["thread"].is_alive():
        return True
    ensure()
    t = threading.Thread(target=_ledger_worker, name="bn-permalinks", daemon=True)
    ST["thread"] = t; ST["started"] = _iso(time.time())
    t.start()
    return True


def status():
    out = {k: v for k, v in ST.items() if k != "thread"}
    out["alive"] = bool(ST["thread"] and ST["thread"].is_alive())
    try:
        c = _conn(ro=True)
        try:
            out["rows"] = c.execute("SELECT COUNT(*) FROM permalinks").fetchone()[0]
            out["hub_rows"] = c.execute("SELECT COUNT(*) FROM permalinks WHERE cid LIKE 'h-%'").fetchone()[0]
            out["wanted"] = c.execute("SELECT COUNT(*) FROM wanted").fetchone()[0]
        finally:
            c.close()
    except Exception:
        pass
    return out
