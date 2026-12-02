"""Render-side scanner (Dec 1 2026, Matt t191u/t192u: "merge that onto the new thing ... get it off of the dependency of my Mac").

Until now the public node only SERVED blackout.db / geo.db: the Mac ran scanner.py + the heat-map geocoder and render_sync.py
uploaded both files every minute (plus rt_push.py deltas). This module runs the same scan cycle on Render itself:

  * one thread (bn-render-scan), guarded by an fcntl lock file, so a hot reload or a second import can never double-scan;
  * every BN_RENDER_SCAN_MIN minutes (default 10, floor 5): scanner.scan("render") (same sources, same scoring, the 24 h story-group
    cap from #414), then geo.run() for the map pins, then the realtime module announces new Wire items and drops caches;
  * after the first Render scan, blackout.db / geo.db carry a render_owner row. From then on the Mac's full-file pushes of those two
    files and its realtime row deltas are politely refused (HTTP 200, listed as refused) so the Mac can keep running untouched
    without overwriting Render's rows. Before that (cold start with nothing handed off), a Mac push is still accepted as the seed,
    so a restart never starts from an empty week when the Mac happens to be on.
  * cold start with no data at all: waits BN_RENDER_SCAN_GRACE_S (default 150 s) for the deploy handoff or a Mac seed, then scans
    from scratch (the site fills within ~1 minute).

Never calls push.py (phone alerts stay with whoever runs them), never changes scanner.py scoring, never calls a paid API.
Kill switch: BN_RENDER_SCANNER=0 (back to Mac-fed behaviour on the next deploy/restart)."""
from __future__ import annotations

import fcntl
import os
import sqlite3
import threading
import time
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "blackout.db")
GDB = os.path.join(BASE, "geo.db")
OWNED = ("blackout.db", "geo.db")
STATE_DIR = os.environ.get("BN_STATE_DIR", "/tmp/bn_state")
LOCK_F = os.path.join(STATE_DIR, "render_scan.lock")
ST = {"on": False, "thread": False, "started": None, "scans": 0, "last_scan": None, "last_result": None, "last_geo": None,
      "last_error": None, "seeded_from": None, "owner_since": None, "mac_refused": 0, "mac_rt_ignored": 0, "interval_s": None}
_LK = threading.Lock()
_OWN_CACHE = {}


def on():
    return os.environ.get("BN_RENDER_SCANNER", "1") != "0"


def interval_s():
    try:
        m = float(os.environ.get("BN_RENDER_SCAN_MIN", "10") or 10)
    except ValueError:
        m = 10.0
    return int(max(5.0, m) * 60)


def _iso(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t if t is not None else time.time()))


# ------------------------------------------------------------------ ownership marker
def _mark(path):
    c = sqlite3.connect(path, timeout=30)
    try:
        with c:
            c.execute("CREATE TABLE IF NOT EXISTS render_owner(k TEXT PRIMARY KEY, v TEXT)")
            c.execute("INSERT OR IGNORE INTO render_owner VALUES('owner','render')")
            c.execute("INSERT OR IGNORE INTO render_owner VALUES('since',?)", (_iso(),))
    finally:
        c.close()
    _OWN_CACHE.pop(path, None)


def owns(path=DB):
    """True when this file was produced/continued by the Render scanner (marker row present). Cached on (mtime, size)."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return False
    try:
        wst = os.stat(path + "-wal"); wsig = (wst.st_mtime_ns, wst.st_size)
    except FileNotFoundError:
        wsig = None
    sig = (st.st_mtime_ns, st.st_size, wsig)
    hit = _OWN_CACHE.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    val = False
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            r = c.execute("SELECT v FROM render_owner WHERE k='owner'").fetchone()
            val = bool(r and r[0] == "render")
        finally:
            c.close()
    except sqlite3.Error:
        val = False
    _OWN_CACHE[path] = (sig, val)
    return val


def refuse_mac_file(rel):
    """render_app: should a Mac/box full-file push of `rel` be refused (Render already owns it)?"""
    if not on() or rel not in OWNED:
        return False
    if owns(DB):
        ST["mac_refused"] += 1
        return True
    return False


def ignore_mac_rows():
    """realtime: should Mac row deltas for blackout.db/geo.db be ignored?"""
    if on() and owns(DB):
        ST["mac_rt_ignored"] += 1
        return True
    return False


def _rows(path, sql):
    if not os.path.exists(path):
        return 0
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            r = c.execute(sql).fetchone()
            return int(r[0] or 0) if r else 0
        finally:
            c.close()
    except sqlite3.Error:
        return 0


# ------------------------------------------------------------------ one cycle
def cycle(after=None, trigger="render"):
    import scanner
    t0 = time.time()
    seeded = _rows(DB, "SELECT COUNT(*) FROM clusters") > 0
    if ST["seeded_from"] is None:
        ST["seeded_from"] = "existing data (handoff/Mac seed)" if seeded else "empty (fresh start)"
    r = scanner.scan(trigger)
    if r.get("status") == "busy":
        return r
    try:
        _mark(DB)
        if ST["owner_since"] is None:
            ST["owner_since"] = _iso()
    except sqlite3.Error as ex:
        ST["last_error"] = f"mark: {ex}"
    ST["scans"] += 1; ST["last_scan"] = _iso(); ST["last_result"] = {k: r.get(k) for k in ("status", "fetched", "new", "ok_sources", "failed_sources", "fetch_s", "error")}
    try:
        import geo
        g = geo.run("render-scan", max_seconds=240)
        ST["last_geo"] = {k: g.get(k) for k in ("scanned", "geocoded", "located", "nominatim_calls", "error", "seconds")} if isinstance(g, dict) else str(g)[:200]
        if os.path.exists(GDB):
            _mark(GDB)
    except Exception as ex:
        ST["last_geo"] = {"error": str(ex)[:200]}
        traceback.print_exc()
    if after:
        try:
            after()
        except Exception:
            traceback.print_exc()
    print(f"render scan: {ST['last_result']} geo={ST['last_geo']} total_s={round(time.time() - t0, 1)}", flush=True)
    return r


def _worker(ready, after, paused):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        fh = open(LOCK_F, "w")
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)      # one scanner per instance, ever
    except OSError:
        print("render scan: another scanner holds the lock; not starting", flush=True)
        ST["thread"] = False
        return
    grace = int(os.environ.get("BN_RENDER_SCAN_GRACE_S", "150"))
    t0 = time.time()
    while True:      # wait for the deploy handoff to settle, then for data (handoff / Mac seed) or the grace period
        r = True
        try:
            r = ready() if ready else True
        except Exception:
            r = True
        if r and (_rows(DB, "SELECT COUNT(*) FROM clusters") > 0 or time.time() - t0 > grace):
            break
        if time.time() - t0 > 900:
            break
        time.sleep(5)
    iv = interval_s(); ST["interval_s"] = iv
    last = 0.0
    while True:
        try:
            if paused and paused():
                time.sleep(10); continue
            if time.time() - last >= iv:
                last = time.time()
                cycle(after)
        except Exception as ex:
            ST["last_error"] = str(ex)[:300]
            traceback.print_exc()
        time.sleep(15)


def start(ready=None, after=None, paused=None):
    ST["on"] = on()
    if not ST["on"]:
        print("render scan: off (BN_RENDER_SCANNER=0)", flush=True)
        return False
    with _LK:
        if ST["thread"]:
            return True
        ST["thread"] = True; ST["started"] = _iso()
    threading.Thread(target=_worker, args=(ready, after, paused), name="bn-render-scan", daemon=True).start()
    return True


def status():
    out = dict(ST)
    out["owns_blackout_db"] = owns(DB)
    out["owns_geo_db"] = owns(GDB)
    out["clusters"] = _rows(DB, "SELECT COUNT(*) FROM clusters")
    out["clusters_24h"] = _rows(DB, f"SELECT COUNT(*) FROM clusters WHERE first_seen >= '{_iso(time.time() - 86400)}'")
    return out
