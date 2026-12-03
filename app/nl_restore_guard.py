"""Guard for newsletter.db restores (Nov 24 2026, pt1847u).

After a Render restart the box may push its render_mirror/newsletter.db copy. That mirror can go stale
(it last refreshed Nov 9 while Render had newer signups). Never overwrite the live subscriber list with
an older or smaller copy. Comparison is read-only (file:?mode=ro) on both files; this module never writes
a subscriber row. Used by render_app._apply_tar when installing an "owned" newsletter.db (box restore or
deploy handoff). A missing or empty live file still accepts the copy (first boot / wiped disk).
"""
import os, sqlite3
from datetime import datetime, timezone

TS_COLS = ("updated", "created", "confirmed_at", "unsubscribed_at", "last_sent_at",
           "confirm_sent_at", "tracking_consent_at")

def _parse_ts(v):
    if not v: return None
    s = str(v).strip()
    if s.endswith("Z"): s = s[:-1] + "+00:00"
    try: return datetime.fromisoformat(s)
    except Exception:
        return None

def stats(path):
    """Read-only: {rows, active, newest} for a newsletter.db. Missing or unreadable -> zeros (treat as empty)."""
    out = {"rows": 0, "active": 0, "newest": None, "newest_raw": ""}
    if not path or not os.path.exists(path): return out
    try:
        k = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=15)
        try:
            out["rows"] = int(k.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0])
            out["active"] = int(k.execute("SELECT COUNT(*) FROM subscribers WHERE status='active'").fetchone()[0])
            cols = {r[1] for r in k.execute("PRAGMA table_info(subscribers)")}
            use = [c for c in TS_COLS if c in cols]
            if use:
                union = " UNION ALL ".join(f"SELECT {c} AS t FROM subscribers WHERE {c} IS NOT NULL AND TRIM({c})!=''" for c in use)
                raw = k.execute(f"SELECT t FROM ({union})").fetchall()
                best, best_raw = None, ""
                for (t,) in raw:
                    p = _parse_ts(t)
                    if p is None: continue
                    if p.tzinfo is None: p = p.replace(tzinfo=timezone.utc)
                    if best is None or p > best: best, best_raw = p, str(t)
                out["newest"], out["newest_raw"] = best, best_raw
        finally:
            k.close()
    except Exception:
        return {"rows": 0, "active": 0, "newest": None, "newest_raw": ""}
    return out

def force_allowed():
    """Explicit operator override only: BN_NL_FORCE_RESTORE=1 in the environment (never set by any code path here)."""
    return os.environ.get("BN_NL_FORCE_RESTORE", "").strip() == "1"

def should_restore(live_path, incoming_path, force=False):
    """-> (ok, reason). ok=False means keep the live file and skip the incoming copy.

    Dec 2 2026 hard rule ("don't let this happen again"): a copy with ZERO subscriber rows is never installed (not even over an
    empty or missing live file: an empty copy is never a restore) unless force=True or BN_NL_FORCE_RESTORE=1.

    Skip when the live list exists and is non-empty AND the copy has fewer active subscribers,
    fewer subscriber rows, or an older newest timestamp. Equal-or-better copies (deploy handoff
    from the still-running instance) are allowed.
    """
    live = stats(live_path)
    inc = stats(incoming_path)
    live_desc = f"live {live['active']} active/{live['rows']} rows, newest {live['newest_raw'] or 'none'}"
    inc_desc = f"copy {inc['active']} active/{inc['rows']} rows, newest {inc['newest_raw'] or 'none'}"
    if force or force_allowed():
        return True, f"FORCED restore of newsletter.db ({live_desc}; {inc_desc})"
    if inc["rows"] == 0:
        return False, f"REJECTED 0-row newsletter.db copy; keeping the live list and falling back to the last non-empty backup ({live_desc}; {inc_desc})"
    if live["rows"] == 0 and live["active"] == 0:
        return True, f"no live subscriber list; installing the copy ({inc_desc})"
    why = []
    if inc["active"] < live["active"]:
        why.append(f"fewer active subscribers ({inc['active']} < {live['active']})")
    if inc["rows"] < live["rows"]:
        why.append(f"fewer subscriber rows ({inc['rows']} < {live['rows']})")
    if inc["newest"] is not None and live["newest"] is not None and inc["newest"] < live["newest"]:
        why.append(f"older (newest {inc['newest_raw']} < {live['newest_raw']})")
    if why:
        return False, "skipping restore of newsletter.db: copy is " + " and ".join(why) + f"; keeping the live list ({live_desc}; {inc_desc})"
    return True, f"copy is not older or smaller ({live_desc}; {inc_desc})"


# ----------------------------------------------------------------------------------------------------------------------
# Dec 2 2026: wipe guard for every other place a subscriber DB gets copied (disk mirror save, deploy-handoff export, boot recovery).
SHRINK_FLOOR = 0.5   # a save/handoff copy with fewer than half the live rows is treated as damaged

def should_save(live_path, backup_path, force=False):
    """-> (ok, reason): may the live DB be copied over the backup/mirror? Never when live has 0 rows while the backup has some, nor when
    it lost more than half the rows (an unsubscribe changes status; it never deletes rows). Equal or growing copies are fine."""
    live, bak = stats(live_path), stats(backup_path)
    desc = f"live {live['active']} active/{live['rows']} rows; backup {bak['active']} active/{bak['rows']} rows"
    if force or force_allowed(): return True, "forced; " + desc
    if bak["rows"] == 0: return (live["rows"] > 0, ("copy ok; " if live["rows"] > 0 else "nothing worth saving (0 rows); ") + desc)
    if live["rows"] == 0: return False, "REJECTED saving a 0-row newsletter.db over a non-empty backup; " + desc
    if live["rows"] < bak["rows"] * SHRINK_FLOOR: return False, "REJECTED saving a much smaller newsletter.db over the backup; " + desc
    return True, "copy ok; " + desc

def best_backup(candidates):
    """First candidate path with at least one subscriber row (most recent first as given), or None."""
    for p in candidates:
        if p and os.path.exists(p) and stats(p)["rows"] > 0: return p
    return None

def snapshot_to(src, dest):
    """Atomic consistent copy of a sqlite file (backup API) to dest."""
    tmp = dest + ".nlg_tmp"
    try: os.unlink(tmp)
    except FileNotFoundError: pass
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=20); d = sqlite3.connect(tmp)
    try: s.backup(d); d.commit()
    finally: d.close(); s.close()
    os.chmod(tmp, 0o644); os.replace(tmp, dest)

def recover_if_wiped(live_path, candidates, log=print):
    """Boot/tick safety net. When the live subscriber DB has 0 rows (or is missing) and a candidate backup has rows, install it.
    Returns the candidate used, or None. Never touches a live DB that has any row."""
    live = stats(live_path)
    if live["rows"] > 0: return None
    src = best_backup([p for p in candidates if p and os.path.abspath(p) != os.path.abspath(live_path)])
    if not src: return None
    try:
        snapshot_to(src, live_path)
        for suf in ("-wal", "-shm"):
            try: os.unlink(live_path + suf)
            except FileNotFoundError: pass
        st = stats(live_path)
        log(f"newsletter.db WIPE RECOVERY: live had 0 rows; restored {st['active']} active/{st['rows']} rows from {src}")
        return src
    except Exception as ex:
        log(f"newsletter.db wipe recovery failed from {src}: {type(ex).__name__}: {ex}")
        return None

LASTGOOD_EVERY_S = 600
def keep_lastgood(live_path, lastgood_path, log=print, now=None):
    """Keep one private copy of the newest non-empty subscriber DB (refreshed at most every 10 min, only through should_save)."""
    import time
    now = now or time.time()
    try:
        if os.path.exists(lastgood_path) and now - os.path.getmtime(lastgood_path) < LASTGOOD_EVERY_S: return False
        ok, why = should_save(live_path, lastgood_path)
        if not ok:
            if "REJECTED" in why: log("newsletter.db lastgood not updated: " + why)
            return False
        if stats(live_path)["rows"] == 0: return False
        snapshot_to(live_path, lastgood_path); return True
    except Exception as ex:
        log(f"newsletter.db lastgood failed: {type(ex).__name__}: {ex}"); return False
