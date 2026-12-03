"""Automatic light maintenance on the public web node (Dec 3 2026, Matt t451u "cleaning automatically").

One daemon thread (bn-auto-maint) waits BN_AUTO_CLEANUP_BOOT_S (default 900 s, so it never competes with a deploy's warmup), then every
BN_AUTO_CLEANUP_S seconds (default 10800 = 3 h):
  1. For each Render-written cache / Wire database on the allowlist below: PRAGMA wal_checkpoint(PASSIVE) (folds the WAL back into the
     main file without waiting on or blocking any reader or writer) and PRAGMA optimize (refreshes index statistics). No VACUUM, no
     DELETE, no schema change, short busy timeout, a pause between files.
  2. Drops expired entries from bounded in-memory caches (the Wire query cache) and runs gc + glibc malloc_trim so freed memory goes
     back to the OS.
HARD RULE: newsletter.db (subscribers), votes.db, webpush.db, source_submissions.db, wire_permalinks.db and the box-synced scanner data
(blackout.db, geo.db, trends_history.db) are never opened. Files on the /var/data persistent disk are never touched (disk_persist owns them).
/tmp is already trimmed every minute by tmp_janitor.py. Kill switch: BN_AUTO_CLEANUP=0. Status: auto_maintenance.STATS (logged each run)."""
import ctypes, gc, os, sqlite3, threading, time

BASE = os.path.dirname(os.path.abspath(__file__))
ALLOW = ("wire_depth_data/wire_depth.db", "wire_translate.db", "xtags.db", "cards.db", "wire_lastgood.db", "story_places.db", "wire_hub.db")
NEVER = ("newsletter", "votes", "webpush", "source_submissions", "wire_permalinks", "blackout.db", "geo.db", "trends_history")
STATS = {"runs": 0, "last": None, "last_s": None, "dbs": {}, "qc_dropped": 0, "err": ""}
_T = {"thread": None}

def on():
    return os.environ.get("BN_AUTO_CLEANUP", "1") != "0"

def _safe(path):
    p = os.path.realpath(path)
    name = os.path.basename(p).lower()
    if any(n in name for n in NEVER):
        return False
    if p.startswith("/var/data"):
        return False
    return p.endswith(".db") and os.path.isfile(p)

def _db_paths():
    out = []
    try:
        import wire_depth
        out.append(wire_depth.DB)
    except Exception:
        pass
    out += [os.path.join(BASE, r) for r in ALLOW]
    seen, keep = set(), []
    for p in out:
        rp = os.path.realpath(p)
        if rp not in seen and _safe(rp):
            seen.add(rp); keep.append(rp)
    return keep

def _maint_db(path):
    c = sqlite3.connect(path, timeout=2.0)
    try:
        c.execute("PRAGMA busy_timeout=2000")
        r = c.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        c.execute("PRAGMA optimize")
        return {"ckpt": list(r) if r else None, "mb": round(os.path.getsize(path) / 1e6, 1)}
    finally:
        c.close()

def _trim_memory():
    dropped = 0
    try:
        import sys
        WT = sys.modules.get("wire_timeline")
        if WT is not None and hasattr(WT, "_QC"):
            now = time.time(); age = float(getattr(WT, "_QC_AGE", 30))
            with WT._QC_LK:
                for k in [k for k, e in list(WT._QC.items()) if now - e[2] >= age]:
                    WT._QC.pop(k, None); dropped += 1
    except Exception as ex:
        STATS["err"] = ("qc %s" % ex)[:160]
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass
    return dropped

def run_once():
    t0 = time.time()
    res = {}
    for p in _db_paths():
        assert "newsletter" not in os.path.basename(p).lower()
        try:
            res[os.path.basename(p)] = _maint_db(p)
        except Exception as ex:
            res[os.path.basename(p)] = {"err": ("%s: %s" % (type(ex).__name__, ex))[:120]}
        time.sleep(2.0)
    d = _trim_memory()
    STATS.update(runs=STATS["runs"] + 1, last=time.strftime("%Y-%m-%d %H:%M:%S %Z"), last_s=round(time.time() - t0, 1), dbs=res,
                 qc_dropped=STATS["qc_dropped"] + d)
    print(f"auto_maint: run {STATS['runs']} in {STATS['last_s']}s dbs={res} qc_dropped={d}", flush=True)
    return STATS

def _run():
    time.sleep(max(0, int(os.environ.get("BN_AUTO_CLEANUP_BOOT_S", "900") or 900)))
    while True:
        try:
            if on():
                run_once()
        except Exception as ex:
            STATS["err"] = ("%s: %s" % (type(ex).__name__, ex))[:160]
        time.sleep(max(600, int(os.environ.get("BN_AUTO_CLEANUP_S", "10800") or 10800)))

def start():
    if not on() or (_T["thread"] and _T["thread"].is_alive()):
        return False
    t = threading.Thread(target=_run, name="bn-auto-maint", daemon=True)
    _T["thread"] = t; t.start()
    return True
