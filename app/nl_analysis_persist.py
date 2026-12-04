"""Keep newsletter_analysis.json (the analyst notes the 7 AM / 7 PM briefs and /wire pages read) across Render deploys (Dec 4 2026).

The 6:07 PM ET deploy wiped it: the file lives on the ephemeral disk and only the box's next push brought it back. Same pattern as
story_reports_persist: a copy on the persistent disk (/var/data/newsletter_analysis/newsletter_analysis.json) is mirrored after every
accepted install and restored at boot, before the deploy handoff and before the port opens.

Rules (story_reports_persist.decide): empty/invalid (no "items") never replaces a good file in either direction; a strictly newer
generated_at wins even with fewer items (an evening issue can carry fewer stories than the morning one); older files never win.
There is no "drops more than half" rule here because a new issue legitimately has a different story count.
No network, no Postgres, no blob push (#613's startup push is NOT reintroduced). Active when /var/data is a real mount or
BN_NL_ANALYSIS_DISK is a path; BN_NL_ANALYSIS_DISK=0 turns it off.
"""
from __future__ import annotations

import os

import story_reports_persist as SRP

REL = "newsletter_analysis.json"
BASE = os.path.dirname(os.path.abspath(__file__))
STATE = {"on": False, "disk": None, "restored": False, "saved": None, "last_error": None, "last_why": ""}


def live_path():
    return os.path.join(BASE, REL)


def disk_path():
    v = os.environ.get("BN_NL_ANALYSIS_DISK", "")
    if v == "0": return None
    if v and v != "1": return v
    try:
        import disk_persist
        if disk_persist.on(): return os.path.join(disk_persist.DIR, "newsletter_analysis", "newsletter_analysis.json")
    except Exception:
        pass
    return None


def on():
    return disk_path() is not None


def stats(path):
    return SRP.stats(path, key="items")


def should_restore(live, src):
    return SRP.decide(stats(src), stats(live), what=REL, count="items", max_drop=None)


def should_save(new, dest):
    ok, why = SRP.decide(stats(new), stats(dest), what=REL, count="items", max_drop=None, verb="sav")
    return ok, (why.replace("incoming", "new copy", 1) if not ok else why)


def restore_on_boot():
    STATE["disk"] = disk_path(); STATE["on"] = bool(STATE["disk"]); STATE["restored"] = False
    if not STATE["on"]:
        print("newsletter_analysis persist: off (no persistent disk)", flush=True); return False
    src, dest = STATE["disk"], live_path()
    ok, why = should_restore(dest, src)
    STATE["last_why"] = why
    print("newsletter_analysis persist restore: " + why, flush=True)
    if not ok: return False
    try:
        SRP._atomic_copy(src, dest)
        STATE["restored"] = True
        print(f"newsletter_analysis persist: restored {stats(dest)['notes']} items from {src}", flush=True)
        return True
    except Exception as ex:
        STATE["last_error"] = f"restore: {ex}"
        print("newsletter_analysis persist restore failed: " + str(ex)[:200], flush=True)
        return False


def save_once(src=None):
    if not on(): return False
    src = src or live_path(); dest = disk_path()
    ok, why = should_save(src, dest)
    STATE["last_why"] = why
    if not ok:
        print("newsletter_analysis persist save: " + why, flush=True)
        return False
    try:
        SRP._atomic_copy(src, dest)
        STATE["saved"] = dest
        print(f"newsletter_analysis persist: saved {stats(dest)['notes']} items to {dest}", flush=True)
        return True
    except Exception as ex:
        STATE["last_error"] = f"save: {ex}"
        print("newsletter_analysis persist save failed: " + str(ex)[:200], flush=True)
        return False
