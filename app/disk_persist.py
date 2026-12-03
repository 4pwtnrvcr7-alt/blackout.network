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
# Dec 3 2026 (Matt t422u): shared X links landed on /wire because every deploy booted with an empty wire_hub.db + permalink ledger: the mirror
# had never written a single file (save loop waited on has_data() and one slow big DB, then slept 5 min). These small files are saved FIRST,
# every PRIORITY_S, independent of everything else, and once more on SIGTERM.
PRIORITY_FILES = ["wire_permalinks.db", "wire_hub.db", "newsletter.db"]
PRIORITY_S = max(15, int(os.environ.get("BN_DISK_PRIORITY_S", "30")))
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
    for f in PRIORITY_FILES + BASE_FILES + owned:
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


def save_once(force=False, only=None):
    import handoff_db
    os.makedirs(MIRROR, exist_ok=True)
    saved = []
    for f in (only or files()):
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
            STATE["last_save"] = STATE["saved"][f]
            if f in PRIORITY_FILES:
                print(f"disk persist: saved {f} ({os.path.getsize(os.path.join(MIRROR, f))} bytes)", flush=True)
        except Exception as ex:
            STATE["last_error"] = f"save {f}: {ex}"
        finally:
            if tmp:
                try: os.unlink(tmp)
                except OSError: pass
    if saved or not only: STATE["last_save"] = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    return saved


def _persist_worker(ready):   # NOT named "loop": render_app blocks any thread target containing "loop" (that silently disabled the mirror)
    last_full = 0.0
    while True:
        try:
            save_once(only=PRIORITY_FILES)   # the small, story-critical files: never gated on ready(), never behind a big DB
            if time.time() - last_full >= SAVE_S and (ready is None or ready()):
                last_full = time.time()
                save_once()
        except Exception:
            traceback.print_exc()
            STATE["last_error"] = "loop: " + traceback.format_exc().splitlines()[-1][:200]
        time.sleep(PRIORITY_S)


def _install_sigterm():
    """Render sends SIGTERM before replacing the instance: flush the priority files once, then hand over to the previous handler."""
    try:
        import signal
        if threading.current_thread() is not threading.main_thread(): return
        prev = signal.getsignal(signal.SIGTERM)

        def _h(signum, frame):
            try: save_once(force=True, only=PRIORITY_FILES)
            except Exception: pass
            if callable(prev): return prev(signum, frame)
            signal.signal(signal.SIGTERM, signal.SIG_DFL); os.kill(os.getpid(), signal.SIGTERM)
        signal.signal(signal.SIGTERM, _h)
    except Exception:
        traceback.print_exc()


def start(ready=None):
    STATE["on"] = on()
    if not STATE["on"]: return False
    threading.Thread(target=_persist_worker, args=(ready,), name="bn-disk-persist", daemon=True).start()
    _install_sigterm()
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
