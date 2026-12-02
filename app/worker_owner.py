"""Scanner worker ownership of blackout.db / geo.db on the public node (Dec 1 2026, Matt t201u: "$7/mo Render" scanner worker).

The worker (scanner_worker.py, its own Render Starter service) scans, geocodes and pushes blackout.db + geo.db here over the signed
sync channel with its own secret (BN_WORKER_SECRET, scoped to push / manifest / seed only). Its blackout.db carries a bn_origin row
(owner=scanner-worker, updated=<UTC>). While that marker is fresh (< BN_WORKER_STALE_S, default 30 min), the Mac's full-file pushes
of blackout.db / geo.db and its realtime row deltas are politely ignored, so the two never overwrite each other (no lock storms).
If the worker stops for 30 min, the Mac's pushes are accepted again automatically (fallback). Never changes a row or a score."""
from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "blackout.db")
WORKER_FILES = ("blackout.db", "geo.db")
OWNER = "scanner-worker"
ST = {"mac_refused": 0, "mac_rt_ignored": 0, "worker_pushes": 0, "last_worker_push": None}
_C = {}


def stale_s():
    try:
        return max(300, int(os.environ.get("BN_WORKER_STALE_S", "1800")))
    except ValueError:
        return 1800


def marker(path=None):
    path = path or DB
    """(owner, updated_iso) from the DB's bn_origin table, cached on file signature; (None, None) when absent."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None, None
    try:
        w = os.stat(path + "-wal"); ws = (w.st_mtime_ns, w.st_size)
    except FileNotFoundError:
        ws = None
    sig = (st.st_mtime_ns, st.st_size, ws)
    hit = _C.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    val = (None, None)
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
        try:
            d = dict(c.execute("SELECT k, v FROM bn_origin").fetchall())
            val = (d.get("owner"), d.get("updated"))
        finally:
            c.close()
    except sqlite3.Error:
        pass
    _C[path] = (sig, val)
    return val


def age_s(path=None):
    owner, upd = marker(path)
    if owner != OWNER or not upd:
        return None
    try:
        t = datetime.strptime(upd, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    return max(0.0, time.time() - t)


def worker_owns(path=None):
    if os.environ.get("BN_WORKER_OWNS", "1") == "0":
        return False
    a = age_s(path)
    return a is not None and a < stale_s()


def refuse_mac_file(rel):
    if rel in WORKER_FILES and worker_owns():
        ST["mac_refused"] += 1
        return True
    return False


def ignore_mac_rows():
    if worker_owns():
        ST["mac_rt_ignored"] += 1
        return True
    return False


def status():
    a = age_s()
    return {"worker_owns": worker_owns(), "marker_age_s": round(a) if a is not None else None, "stale_s": stale_s(), **ST}
