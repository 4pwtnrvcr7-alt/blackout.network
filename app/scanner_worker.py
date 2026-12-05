#!/usr/bin/env python3
"""BLACKOUT.NETWORK scanner worker (Dec 1 2026, Matt t201u: "Use the seven dollar month render").

Runs on its own Render Starter service (same image, dockerCommand `python3 scanner_worker.py`), so the 1c-2g public web service
never spends CPU on scanning and Matt's Mac is no longer needed for the Wire / map:

  every BN_WORKER_SCAN_MIN (10) min: scanner.scan() with the full add-on source set (worker_src/: sources_ext + sources_wide +
  sources_layers, the same modules the Mac runs) MINUS search scraping and social feeds (Google News, Telegram, YouTube, Reddit,
  Bluesky, Mastodon, GDELT, Bing), 24 h story-group cap included (scanner.py) -> geo.run() for map pins -> mark bn_origin ->
  signed push of blackout.db + geo.db to the public node (/internal/sync/push, BN_WORKER_SECRET; the node's worker_owner.py then
  ignores the Mac's copies). Every 60 s it also checks the node's boot id and re-pushes at once after a web deploy.

Cold start: pulls its own last DBs back from the node (/internal/worker/seed, only if the node holds a worker-made copy), so a
worker restart keeps the week. Never calls push.py, never calls a paid API, never logs a secret.
GET /healthz (and /) on $PORT: {ok, cycles, last_scan_utc, last_sync_utc, stories_pushed, rss_mb, sources, ...} - no secrets."""
import gzip, hashlib, hmac, io, json, os, re, sqlite3, sys, tarfile, tempfile, threading, time, traceback, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "worker_src"))   # full add-on sources shadow app/sources_ext.py for this process only
sys.path.insert(1, HERE)
os.environ.setdefault("BN_WEB_ONLY", "0")

NODE = (os.environ.get("BN_WORKER_NODE_URL") or "https://blackout.network").rstrip("/")
SECRET = os.environ.get("BN_WORKER_SECRET", "")
SCAN_S = int(max(2.0, float(os.environ.get("BN_WORKER_SCAN_MIN", "10") or 10)) * 60)
POLL_S = 60
UA = "blackout-scanner-worker/1.0"
BLOCK_FNS = {"f_telegram", "f_youtube_live", "f_google_news", "f_gdelt", "f_reddit", "f_bluesky", "f_mastodon"}
BLOCK_HOST = re.compile(r"(^|[/.@])(news\.google\.com|google\.com/search|bing\.com|t\.me|telegram\.(org|me)|youtube\.com|youtu\.be|reddit\.com|"
                        r"bsky\.app|bsky\.social|mastodon\.social|gdeltproject\.org|nitter\.net|x\.com|twitter\.com)", re.I)
ST = {"ok": True, "role": "scanner_worker", "started_utc": None, "cycles": 0, "last_scan_utc": None, "last_scan": None, "last_geo": None,
      "last_sync_utc": None, "last_sync": None, "syncs": 0, "sync_errors": 0, "stories_pushed": 0, "clusters_24h": 0, "sources": 0,
      "blocked_sources": [], "node_boot": None, "seeded": None, "last_error": None, "scan_s": SCAN_S}
_LK = threading.Lock()


def iso(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if t is None else t))


def rss_mb():
    try:
        for l in open("/proc/self/status"):
            if l.startswith("VmRSS:"): return round(int(l.split()[1]) / 1024, 1)
    except Exception: pass
    return None


# ------------------------------------------------------------------ scanner setup (safe sources only)
def load_scanner():
    import scanner
    keep, blocked = [], []
    for name, url, fn in scanner.SOURCES:
        fname = getattr(fn, "__name__", "")
        if fname in BLOCK_FNS or BLOCK_HOST.search(url or "") or re.search(r"google news|telegram|youtube|gdelt|reddit|bluesky|mastodon", name, re.I):
            blocked.append(name[:80]); continue
        keep.append((name, url, fn))
    scanner.SOURCES[:] = keep
    _get = scanner.get
    def guarded_get(url, **kw):   # defence in depth: no request to a blocked host, even from inside an allowed adapter
        if BLOCK_HOST.search(url or ""):
            raise RuntimeError("blocked host for the worker: " + (url or "")[:80])
        return _get(url, **kw)
    scanner.get = guarded_get
    ST["sources"] = len(keep); ST["blocked_sources"] = blocked
    return scanner


# ------------------------------------------------------------------ signed node calls
def _sign(method, path, body=b""):
    ts = str(int(time.time()))
    sig = hmac.new(SECRET.encode(), f"{ts}\n{method}\n{path}\n{hashlib.sha256(body).hexdigest()}".encode(), hashlib.sha256).hexdigest()
    return {"X-BN-Ts": ts, "X-BN-Sig": sig, "User-Agent": UA}


def node(method, path, body=b"", timeout=120, ctype="application/gzip"):
    h = _sign(method, path.split("?")[0] if path.startswith("/internal/sync/") else path, body)
    if body: h["Content-Type"] = ctype
    req = urllib.request.Request(NODE + path, data=body if method == "POST" else None, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read(2000)


def snapshot(path):
    fd, tmp = tempfile.mkstemp(suffix=".db", dir=tempfile.gettempdir()); os.close(fd)
    s = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30); d = sqlite3.connect(tmp)
    try: s.backup(d)
    finally: d.close(); s.close()
    with open(tmp, "rb") as f: h = hashlib.sha256(f.read()).hexdigest()
    return tmp, h


def push(base, force=False):
    files, tmps = {}, []
    try:
        for rel in ("blackout.db", "geo.db"):
            p = os.path.join(base, rel)
            if os.path.exists(p):
                tp, h = snapshot(p); tmps.append(tp); files[rel] = (tp, h)
        if "blackout.db" not in files: return {"skipped": "no db"}
        sig = "|".join(f"{k}:{v[1]}" for k, v in sorted(files.items()))
        if not force and sig == ST.get("_last_sig") and ST.get("node_boot") == ST.get("_pushed_boot"): return {"skipped": "unchanged"}
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tf:
            meta = json.dumps({"source": "scanner-worker", "hashes": {k: v[1] for k, v in files.items()}}).encode()
            ti = tarfile.TarInfo("__meta__.json"); ti.size = len(meta); tf.addfile(ti, io.BytesIO(meta))
            for rel, (tp, _) in files.items(): tf.add(tp, arcname=rel)
        body = buf.getvalue()
        code, rb = node("POST", "/internal/sync/push", body, timeout=300)
        res = {"code": code, "bytes": len(body)}
        try: res.update({k: v for k, v in json.loads(rb).items() if k in ("installed", "refused", "boot_id", "error")})
        except Exception: pass
        if code == 200 and res.get("installed"):
            ST["_last_sig"] = sig; ST["_pushed_boot"] = res.get("boot_id"); ST["node_boot"] = res.get("boot_id")
            ST["syncs"] += 1; ST["last_sync_utc"] = iso()
        else:
            ST["sync_errors"] += 1
        ST["last_sync"] = res
        return res
    finally:
        for t in tmps:
            try: os.unlink(t)
            except OSError: pass


def seed(base):
    """Cold start: fetch our own last DBs back from the node (only if it holds a worker-made copy)."""
    got = []
    for rel in ("blackout.db", "geo.db"):
        try:
            code, body = node("GET", f"/internal/worker/seed?file={rel}", timeout=120)
            if code != 200: continue
            raw = gzip.decompress(body)
            if raw[:16] != b"SQLite format 3\x00": continue
            tmp = os.path.join(base, rel + ".seed")
            with open(tmp, "wb") as f: f.write(raw)
            os.replace(tmp, os.path.join(base, rel)); got.append(f"{rel}:{len(raw)}")
        except Exception as ex:
            ST["last_error"] = f"seed {rel}: {ex}"[:200]
    ST["seeded"] = got or "none (fresh start)"
    return got


def mark(db):
    c = sqlite3.connect(db, timeout=30)
    try:
        with c:
            c.execute("CREATE TABLE IF NOT EXISTS bn_origin(k TEXT PRIMARY KEY, v TEXT)")
            c.execute("INSERT OR REPLACE INTO bn_origin VALUES('owner','scanner-worker')")
            c.execute("INSERT OR REPLACE INTO bn_origin VALUES('updated',?)", (iso(),))
    finally:
        c.close()


def count(db, sql):
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
        try: return c.execute(sql).fetchone()[0]
        finally: c.close()
    except sqlite3.Error: return None


def cycle(scanner, geo):
    t0 = time.time()
    r = scanner.scan("worker")
    ST["last_scan"] = {k: r.get(k) for k in ("status", "fetched", "new", "ok_sources", "failed_sources", "configured_sources", "fetched_sources", "fetch_s", "error")}
    ST["last_scan_utc"] = iso()
    try:
        g = geo.run("worker", nom_budget=60, max_seconds=240)
        ST["last_geo"] = {k: g.get(k) for k in ("scanned", "geocoded", "located", "nominatim_calls", "error", "seconds")} if isinstance(g, dict) else str(g)[:120]
    except Exception as ex:
        ST["last_geo"] = {"error": str(ex)[:200]}
    mark(scanner.DB)
    ST["clusters_24h"] = count(scanner.DB, f"SELECT COUNT(*) FROM clusters WHERE first_seen >= '{iso(time.time() - 86400)}'")
    ST["stories_pushed"] = count(scanner.DB, "SELECT COUNT(*) FROM clusters")
    try: res = push(scanner.BASE, force=True)
    except Exception as ex: res = {"error": str(ex)[:200]}; ST["last_error"] = "push: " + str(ex)[:200]; ST["sync_errors"] += 1
    _retry_note(res)
    ST["cycles"] += 1
    print(f"worker cycle {ST['cycles']}: scan={ST['last_scan']} geo={ST['last_geo']} push={res} stories={ST['stories_pushed']} "
          f"rss={rss_mb()}MB total_s={round(time.time() - t0, 1)}", flush=True)
    try:   # t618u: hand new rank 7+ stories to x7 in-process as soon as this cycle published them (no 60 s poll wait, no map3)
        import x7_poster
        t_id = time.time()
        x7_out = x7_poster.offer_fresh(identified_at=t_id)
        if x7_out:
            print("x7 offer_fresh: " + ", ".join(f"{r.get('id')}={r.get('decision')} {r.get('elapsed_s')}s" for r in x7_out)[:300], flush=True)
    except Exception as ex:
        print(f"x7 offer_fresh: {ex}", flush=True)


RETRY_MAX = int(os.environ.get("BN_WORKER_PUSH_RETRIES", "3"))   # Dec 2 2026 (CD-26): fast retries after a failed push


def _ok(res):
    return isinstance(res, dict) and (res.get("code") == 200 and res.get("installed") or res.get("skipped"))


def _retry_note(res):
    """A failed push (Cloudflare 524, timeout, 5xx while the node is busy) is retried on the next 60 s poll, up to RETRY_MAX times,
    instead of waiting a full scan cycle (10 min) with stale data on the site."""
    if _ok(res): ST["_retry_n"] = 0
    else: ST["_retry_n"] = (ST.get("_retry_n") or 0) + 1


def loop():
    try:
        scanner = load_scanner()
        import geo
        base = scanner.BASE
        if not os.path.exists(scanner.DB) or (count(scanner.DB, "SELECT COUNT(*) FROM clusters") or 0) == 0:
            if SECRET: seed(base)
        print(f"scanner worker: {ST['sources']} sources ({len(ST['blocked_sources'])} blocked), seed={ST['seeded']}, every {SCAN_S}s, node {NODE}", flush=True)
        last_scan = 0.0
        while True:
            try:
                if time.time() - last_scan >= SCAN_S:
                    last_scan = time.time(); cycle(scanner, geo)
                elif 0 < (ST.get("_retry_n") or 0) <= RETRY_MAX and SECRET:   # last push failed: retry 60 s later, not a cycle later
                    n = ST["_retry_n"]
                    try: res = push(base, force=True)
                    except Exception as ex: res = {"error": str(ex)[:200]}; ST["last_error"] = "push retry: " + str(ex)[:200]; ST["sync_errors"] += 1
                    _retry_note(res)
                    if not _ok(res) and ST["_retry_n"] > RETRY_MAX: ST["_retry_n"] = 0   # give up until the next cycle
                    print(f"push retry {n}/{RETRY_MAX} -> {res}", flush=True)
                else:   # web deploy -> new boot id -> push our copy at once
                    code, body = node("GET", "/internal/sync/manifest", timeout=30)
                    if code == 200:
                        b = json.loads(body).get("boot_id")
                        if b and b != ST.get("_pushed_boot") and ST["cycles"]:
                            ST["node_boot"] = b; print(f"node boot changed -> push {push(base, force=True)}", flush=True)
            except Exception as ex:
                ST["last_error"] = str(ex)[:300]; traceback.print_exc()
            time.sleep(POLL_S)
    except Exception as ex:
        ST["ok"] = False; ST["last_error"] = str(ex)[:300]; traceback.print_exc()


class H(BaseHTTPRequestHandler):
    def _x7(self, r):
        code, ctype, body = r
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store"); self.send_header("X-Robots-Tag", "noindex"); self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        # rank 7+ X poster HOLD decisions (x7_poster.http_post): signed one-time links, the confirm page posts here
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            import x7_poster; r = x7_poster.http_post(self.path.split("?")[0], self.rfile.read(n) if n else b"")
        except Exception:
            r = (500, "text/plain", b"error")
        if r is None:
            self.send_response(404); self.end_headers(); return
        self._x7(r)

    def do_GET(self):
        if self.path.startswith("/x7/"):
            try:
                import x7_poster
                from urllib.parse import urlsplit, parse_qs
                u = urlsplit(self.path); r = x7_poster.http_get(u.path, parse_qs(u.query))
            except Exception:
                r = (500, "text/plain", b"error")
            if r is None:
                self.send_response(404); self.end_headers(); return
            self._x7(r); return
        if self.path.split("?")[0] not in ("/", "/healthz"):
            self.send_response(404); self.end_headers(); return
        d = {k: v for k, v in ST.items() if not k.startswith("_")}
        d["rss_mb"] = rss_mb(); d["now_utc"] = iso(); d["secret_set"] = len(SECRET) >= 32
        try:
            import eq_x_poster; d["eq_x"] = eq_x_poster.status()   # counts and mode only, never a credential
        except Exception: pass
        try:
            import ufo_x_poster; d["ufo_x"] = ufo_x_poster.status()
        except Exception: pass
        try:
            import wire_x_poster; d["wire_x"] = wire_x_poster.status()
        except Exception: pass
        try:
            import x7_poster; d["x7"] = x7_poster.status()
        except Exception: pass
        b = json.dumps(d).encode()
        self.send_response(200 if ST["ok"] else 503); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass


if __name__ == "__main__":
    ST["started_utc"] = iso()
    if len(SECRET) < 32: print("WARNING: BN_WORKER_SECRET not set (needs 32+ chars); scanning only, no push", flush=True)
    threading.Thread(target=loop, name="bn-worker", daemon=True).start()
    try:   # earthquake -> X poster (Dec 2 2026): its own thread, fully isolated; an X error can never touch the scan loop
        import eq_x_poster; eq_x_poster.start()
    except Exception as _ex:
        print(f"eq_x poster not started: {_ex}", flush=True)
    try:   # UFO / UAP -> X poster (Dec 2 2026): same isolation; reads the public UFO feeds itself, rotating 10-card set
        import ufo_x_poster; ufo_x_poster.start()
    except Exception as _ex:
        print(f"ufo_x poster not started: {_ex}", flush=True)
    try:   # all-category /wire -> X poster (Dec 2 2026, Matt t309u-t310u): Rank 5+, 18 topic cards, never quake/uap; same isolation
        import wire_x_poster; wire_x_poster.start()
    except Exception as _ex:
        print(f"wire_x poster not started: {_ex}", flush=True)
    try:   # rank 7+ X poster (Dec 4 2026, t459u-t462u): approved sample format, image gate 80, HOLD email below; off unless X7_ENABLED=1
        import x7_poster; x7_poster.start()
    except Exception as _ex:
        print(f"x7 poster not started: {_ex}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "10000"))), H).serve_forever()
