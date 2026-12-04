"""Keep data/story_reports.json across Render deploys (Dec 4 2026).

A redeploy starts with an empty ephemeral disk. The box's push.py restores the file on its next cycle, but until then
every /wire/<id> page loses the analyst briefs (the Dec 4 6:54 AM ET deploy wiped the file; Render's manifest was None).

This module stores a copy on the service's persistent disk (/var/data/story_reports/story_reports.json) and copies it
back at boot, before the deploy handoff and before the port opens. Same empty-file rule as newsletter.db: a missing,
unreadable, or empty file (no notes) never overwrites a non-empty one, in either direction.

Dec 4 2026 (evening): the old "fewer notes => REJECTED" rule refused every box push, because box builds shrink as old write-ups
expire (401 -> 392 -> 385), so live pages froze on 6:31 AM ET data. decide() now accepts a genuinely NEWER file (generated_at) even with
fewer notes, and still rejects empty/invalid files, an older file with no more notes, and a drop of more than half the notes (corrupt or
truncated builds). Undated or same-timestamp files keep the strict "never fewer notes" rule.

Active when the persistent disk is a real mount (disk_persist.on()) or BN_STORY_REPORTS_DISK is set to a writable path.
BN_STORY_REPORTS_DISK=0 turns it off. No-op without a disk. Never talks to the network, never opens blackout.db.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile

REL = "data/story_reports.json"
BASE = os.path.dirname(os.path.abspath(__file__))
STATE = {"on": False, "disk": None, "restored": False, "saved": None, "last_error": None, "last_why": ""}


def live_path():
    return os.path.join(BASE, REL)


def disk_path():
    v = os.environ.get("BN_STORY_REPORTS_DISK", "")
    if v == "0": return None
    if v and v not in ("1",): return v
    try:
        import disk_persist
        if disk_persist.on(): return os.path.join(disk_persist.DIR, "story_reports", "story_reports.json")
    except Exception:
        pass
    return None


def on():
    return disk_path() is not None


def stats(path, key="notes"):
    """Read-only: {ok, notes, generated_at, size} for a story_reports.json. ok is False for missing, unreadable, or empty notes."""
    out = {"ok": False, "notes": 0, "generated_at": "", "size": 0}
    try:
        out["size"] = os.path.getsize(path)
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict): return out
        notes = d.get(key)
        if not isinstance(notes, dict) or not notes: return out
        out["ok"] = True
        out["notes"] = len(notes)
        out["generated_at"] = str(d.get("generated_at") or d.get("updated_at") or "")
        return out
    except Exception:
        return out


def is_full(path=None):
    return stats(path or live_path())["ok"]


def _when(iso):
    s = str(iso or "").replace("Z", "+00:00")
    try:
        from datetime import datetime, timezone
        t = datetime.fromisoformat(s)
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except Exception:
        return None


MAX_DROP = float(os.environ.get("BN_STORY_REPORTS_MAX_DROP", "0.5"))   # a newer file may lose at most this share of the live notes


def decide(inc, cur, what="story_reports.json", count="notes", max_drop="default", verb="install"):
    """The one replace rule (stats dicts from stats()). Returns (ok, why); why starts with REJECTED: when not ok.
    - empty/invalid incoming never replaces anything
    - nothing valid in place: take it
    - both dated: older and not richer -> reject; strictly newer -> accept even with fewer notes, unless it drops more than max_drop (default 50%)
    - undated or same timestamp: fewer notes -> reject (old strict rule)"""
    max_drop = MAX_DROP if max_drop == "default" else max_drop   # None switches the drop rule off
    if not inc["ok"]:
        return False, f"REJECTED: incoming {what} is empty or invalid; never overwrite"
    if not cur["ok"]:
        return True, f"no live {what}; {verb}ing {inc['notes']} {count} ({inc['generated_at'] or 'no timestamp'})"
    ti, tc = _when(inc["generated_at"]), _when(cur["generated_at"])
    if ti and tc and ti < tc and inc["notes"] <= cur["notes"]:
        why = [f"older ({inc['generated_at']} < {cur['generated_at']})"]
        if inc["notes"] < cur["notes"]: why.insert(0, f"fewer {count} ({inc['notes']} < {cur['notes']})")
        return False, "REJECTED: incoming has " + " and ".join(why) + "; live kept"
    if ti and tc and ti > tc:
        if max_drop is not None and inc["notes"] < cur["notes"] * (1 - max_drop):
            return False, (f"REJECTED: incoming has fewer {count} ({inc['notes']} < {cur['notes']}) and drops more than "
                           f"{int(max_drop * 100)}% (looks truncated); live kept")
        extra = f"; {cur['notes'] - inc['notes']} expired/removed" if inc["notes"] < cur["notes"] else ""
        return True, f"incoming is newer ({inc['notes']} {count}, {inc['generated_at']} > {cur['generated_at']}){extra}"
    if inc["notes"] < cur["notes"]:
        return False, f"REJECTED: incoming has fewer {count} ({inc['notes']} < {cur['notes']}) and no newer timestamp; live kept"
    return True, f"incoming is as new or newer ({inc['notes']} {count}, {inc['generated_at'] or 'no timestamp'})"


def should_restore(live, src):
    """May we copy src over live? Never install an empty/invalid src; a newer file wins even with fewer notes (see decide)."""
    return decide(stats(src), stats(live))


def should_save(new, dest):
    """May we write new over the disk copy dest? Same rule, in the save direction."""
    ok, why = decide(stats(new), stats(dest), verb="sav")
    return ok, why.replace("incoming", "new copy", 1) if not ok else why


def _atomic_copy(src, dest):
    d = os.path.dirname(dest) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".sr_", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "wb") as out, open(src, "rb") as inp:
            shutil.copyfileobj(inp, out); out.flush(); os.fsync(out.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest); tmp = None
    finally:
        if tmp:
            try: os.unlink(tmp)
            except OSError: pass


def restore_on_boot():
    """Copy the disk file into data/story_reports.json when the live file is missing or empty. Returns True when installed."""
    STATE["disk"] = disk_path(); STATE["on"] = bool(STATE["disk"]); STATE["restored"] = False
    if not STATE["on"]:
        print("story_reports persist: off (no persistent disk)", flush=True); return False
    src = STATE["disk"]
    dest = live_path()
    ok, why = should_restore(dest, src)
    STATE["last_why"] = why
    print("story_reports persist restore: " + why, flush=True)
    if not ok: return False
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        _atomic_copy(src, dest)
        STATE["restored"] = True
        print(f"story_reports persist: restored {stats(dest)['notes']} notes from {src}", flush=True)
        return True
    except Exception as ex:
        STATE["last_error"] = f"restore: {ex}"
        print("story_reports persist restore failed: " + str(ex)[:200], flush=True)
        return False


def save_once(src=None):
    """Mirror the live file (or src) onto the persistent disk, never writing an empty file over a full one. Returns True when written."""
    if not on(): return False
    src = src or live_path()
    dest = disk_path()
    ok, why = should_save(src, dest)
    STATE["last_why"] = why
    if not ok:
        print("story_reports persist save: " + why, flush=True)
        return False
    try:
        _atomic_copy(src, dest)
        STATE["saved"] = dest
        print(f"story_reports persist: saved {stats(dest)['notes']} notes to {dest}", flush=True)
        return True
    except Exception as ex:
        STATE["last_error"] = f"save: {ex}"
        print("story_reports persist save failed: " + str(ex)[:200], flush=True)
        return False
