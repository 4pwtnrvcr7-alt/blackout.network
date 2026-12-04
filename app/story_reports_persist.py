"""Keep data/story_reports.json across Render deploys (Dec 4 2026).

A redeploy starts with an empty ephemeral disk. The box's push.py restores the file on its next cycle, but until then
every /wire/<id> page loses the analyst briefs (the Dec 4 6:54 AM ET deploy wiped the file; Render's manifest was None).

This module stores a copy on the service's persistent disk (/var/data/story_reports/story_reports.json) and copies it
back at boot, before the deploy handoff and before the port opens. Same empty-file rule as newsletter.db: a missing,
unreadable, or empty file (no notes) never overwrites a non-empty one, in either direction.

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


def stats(path):
    """Read-only: {ok, notes, generated_at, size} for a story_reports.json. ok is False for missing, unreadable, or empty notes."""
    out = {"ok": False, "notes": 0, "generated_at": "", "size": 0}
    try:
        out["size"] = os.path.getsize(path)
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict): return out
        notes = d.get("notes")
        if not isinstance(notes, dict) or not notes: return out
        out["ok"] = True
        out["notes"] = len(notes)
        out["generated_at"] = str(d.get("generated_at") or "")
        return out
    except Exception:
        return out


def is_full(path=None):
    return stats(path or live_path())["ok"]


def _when(iso):
    s = str(iso or "").replace("Z", "+00:00")
    try:
        from datetime import datetime
        return datetime.fromisoformat(s)
    except Exception:
        return None


def should_restore(live, src):
    """May we copy src over live? Never install an empty/invalid src. Never replace a fuller live file with a thinner one."""
    inc, cur = stats(src), stats(live)
    if not inc["ok"]:
        return False, "REJECTED: incoming story_reports.json is empty or invalid; never overwrite"
    if not cur["ok"]:
        return True, f"no live story_reports; installing {inc['notes']} notes ({inc['generated_at'] or 'no timestamp'})"
    why = []
    if inc["notes"] < cur["notes"]:
        why.append(f"fewer notes ({inc['notes']} < {cur['notes']})")
    ti, tc = _when(inc["generated_at"]), _when(cur["generated_at"])
    if ti and tc and ti < tc and inc["notes"] <= cur["notes"]:
        why.append(f"older ({inc['generated_at']} < {cur['generated_at']})")
    if why:
        return False, "REJECTED: incoming has " + " and ".join(why) + "; live kept"
    return True, f"incoming is as new or newer ({inc['notes']} notes, {inc['generated_at'] or 'no timestamp'})"


def should_save(new, dest):
    """May we write new over the disk copy dest? Same empty-file rule, in the save direction."""
    inc, cur = stats(new), stats(dest)
    if not inc["ok"]:
        return False, "REJECTED: not saving an empty or invalid story_reports.json over the disk copy"
    if not cur["ok"]:
        return True, f"no disk copy; saving {inc['notes']} notes"
    why = []
    if inc["notes"] < cur["notes"]:
        why.append(f"fewer notes ({inc['notes']} < {cur['notes']})")
    ti, tc = _when(inc["generated_at"]), _when(cur["generated_at"])
    if ti and tc and ti < tc and inc["notes"] <= cur["notes"]:
        why.append(f"older ({inc['generated_at']} < {cur['generated_at']})")
    if why:
        return False, "REJECTED: not saving a copy that has " + " and ".join(why)
    return True, f"saving {inc['notes']} notes ({inc['generated_at'] or 'no timestamp'})"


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
