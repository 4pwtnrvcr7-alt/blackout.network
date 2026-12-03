"""Render persistent disk mirror for the public node's sqlite state (Nov 30 2026, Matt approved a 5 GB disk at /var/data).

Why a mirror and not moving the files: ~60 modules open their databases at BASE/<name>.db, and the box push / deploy handoff
install files with os.replace(), which would replace a symlink with a plain file on the ephemeral filesystem. So the live files
stay at BASE and this module keeps a consistent copy of each on the disk:

  * restore_on_boot()  - before the deploy handoff starts, copy every mirrored DB from the disk into BASE (the image never ships
                         live data, so the disk copy is the newer one at boot). No-op when the disk is empty (first boot).
  * start()            - one background thread; every BN_DISK_SAVE_S (default 300 s) it snapshots each DB whose file or -wal
                         changed since its last copy (sqlite backup API, WAL inclusive) to a temp file on the disk, then
                         os.replace()s it in, so a crash mid-copy never leaves a broken mirror.

Active only when the mirror dir is a real mount point (the Render disk) or BN_DISK_PERSIST=1; BN_DISK_PERSIST=0 turns it off.
Without a disk it does nothing, so it is safe to deploy before the disk exists. Never changes a row, a score or a URL.
"""
from __future__ import annotations

import os
import shutil
import threading
import time
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get("BN_PERSIST_DIR") or "/var/data"
MIRROR = os.path.join(DIR, "db")
SAVE_S = max(30, int(os.environ.get("BN_DISK_SAVE_S", "300")))
BASE_FILES = ["blackout.db", "geo.db", "trends_history.db"]
STATE = {"on": False, "dir": DIR, "restored": [], "saved": {}, "last_save": None, "last_error": None, "save_s": SAVE_S}
_seen = {}


def on():
    v = os.environ.get("BN_DISK_PERSIST", "")
    if v == "0": return False
    if v == "1": return True
    try: return os.path.ismount(DIR) and os.access(DIR, os.W_OK)
    except Exception: return False


def files():
    try:
        import render_rules as R
        owned = list(R.RENDER_OWNED)
    except Exception:
        owned = []
    out = []
    for f in BASE_FILES + owned:
        if f and f not in out and "/" not in f: out.append(f)
    return out


def _is_sqlite(p):
    try:
        with open(p, "rb") as fh: return fh.read(16) == b"SQLite format 3\x00"
    except Exception: return False


def _sig(p):
    sig = []
    for suf in ("", "-wal"):
        try:
            st = os.stat(p + suf); sig.append((st.st_mtime_ns, st.st_size))
        except FileNotFoundError: sig.append(None)
    return tuple(sig)


def restore_on_boot():
    STATE["on"] = on()
    if not STATE["on"]: return []
    os.makedirs(MIRROR, exist_ok=True)
    done = []
    for f in files():
        src = os.path.join(MIRROR, f); dest = os.path.join(BASE, f)
        if not os.path.isfile(src) or not _is_sqlite(src): continue
        if f == "newsletter.db":   # Dec 2 2026: an empty mirror copy is never restored over anything
            try:
                import nl_restore_guard as G
                ok, why = G.should_restore(dest, src)
                print("disk persist newsletter.db restore: " + why, flush=True)
                if not ok: continue
            except Exception as ex:
                STATE["last_error"] = f"restore guard {f}: {ex}"; continue
        try:
            tmp = dest + ".bndisk_tmp"
            shutil.copyfile(src, tmp); os.chmod(tmp, 0o644); os.replace(tmp, dest)
            for suf in ("-wal", "-shm"):
                try: os.unlink(dest + suf)
                except FileNotFoundError: pass
            _seen[f] = _sig(dest); done.append(f)
        except Exception as ex:
            STATE["last_error"] = f"restore {f}: {ex}"
    STATE["restored"] = done
    print(f"disk persist: on, dir {DIR}, restored {len(done)} DBs: {','.join(done) or '-'}", flush=True)
    return done


def save_once(force=False):
    import handoff_db
    os.makedirs(MIRROR, exist_ok=True)
    saved = []
    for f in files():
        src = os.path.join(BASE, f)
        if not os.path.isfile(src): continue
        sig = _sig(src)
        if not force and _seen.get(f) == sig: continue
        tmp = None
        try:
            tmp = handoff_db.snapshot_sqlite(src, MIRROR)
            if f == "newsletter.db":   # Dec 2 2026: never save a 0-row / much smaller subscriber DB over the mirror; keep the previous good copy
                import nl_restore_guard as G
                mp = os.path.join(MIRROR, f); ok, why = G.should_save(tmp, mp)
                if not ok:
                    print("disk persist newsletter.db: " + why, flush=True); STATE["last_error"] = why[:200]
                    os.unlink(tmp); tmp = None; _seen[f] = _sig(src); continue
                if os.path.exists(mp) and G.stats(mp)["rows"] > 0:
                    shutil.copyfile(mp, os.path.join(MIRROR, "newsletter.lastgood.db"))
            os.replace(tmp, os.path.join(MIRROR, f)); tmp = None
            _seen[f] = _sig(src); saved.append(f)   # after the copy: its PASSIVE checkpoint touches the file and WAL itself
            STATE["saved"][f] = time.strftime("%Y-%m-%d %H:%M:%S %Z")
        except Exception as ex:
            STATE["last_error"] = f"save {f}: {ex}"
        finally:
            if tmp:
                try: os.unlink(tmp)
                except OSError: pass
    STATE["last_save"] = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    return saved


def _loop(ready):
    while True:
        try:
            if ready is None or ready(): save_once()
        except Exception:
            traceback.print_exc()
        time.sleep(SAVE_S)


def start(ready=None):
    STATE["on"] = on()
    if not STATE["on"]: return False
    threading.Thread(target=_loop, args=(ready,), name="bn-disk-persist", daemon=True).start()
    return True


def status():
    out = dict(STATE)
    if STATE["on"]:
        try:
            du = shutil.disk_usage(DIR); out["disk_used_mb"] = round(du.used / 1e6); out["disk_total_mb"] = round(du.total / 1e6)
        except Exception: pass
        try: out["mirrored"] = {f: os.path.getsize(os.path.join(MIRROR, f)) for f in os.listdir(MIRROR) if f.endswith(".db")}
        except Exception: pass
    return out
