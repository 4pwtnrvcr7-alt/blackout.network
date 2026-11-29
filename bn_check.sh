#!/bin/bash
# BLACKOUT.NETWORK read-only latency check. Changes nothing. Shows: how long each scan takes, how fast a finished scan reaches the site, and what the Mac logged.
ROOT="${BN_ROOT:-$HOME/blackout_mac}"; LOG="$ROOT/logs/scanner.log"; PY=""; [ -f "$ROOT/bin/common.sh" ] && source "$ROOT/bin/common.sh" 2>/dev/null; [ -x "${PY:-}" ] || PY=$(command -v python3)
echo "== site view (scan finished -> site received it)"
curl -s -m 30 "https://blackout.network/api/rt/since?seq=0" -o /tmp/bn_since.json; curl -s -m 30 "https://blackout.network/api/sync_status" -o /tmp/bn_sync.json
"$PY" - <<'PYE'
import json, datetime as dt
P = lambda s: dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
ET = lambda t: (t - dt.timedelta(hours=5)).strftime("%I:%M:%S %p ET")
try: sc = json.load(open("/tmp/bn_sync.json"))["scans"]
except Exception as e: sc = []; print("  no scan list:", e)
try: ev = json.load(open("/tmp/bn_since.json"))["events"]
except Exception as e: ev = []; print("  no event list:", e)
first = {}
for e in ev:
    if e.get("src") == "push" and e.get("last_scan") and e["last_scan"] not in first: first[e["last_scan"]] = e["at"]
for s in sc[:8]:
    if s["trigger"] == "scheduled-slow": continue
    f = s["finished"]; at = first.get(f)
    lag = f"{(P(at) - P(f)).total_seconds():.0f} s" if at else "n/a (older than the event buffer)"
    print(f"  scan {ET(P(s['started']))} -> {ET(P(f))}  took {s.get('duration_s', 0) / 60:.1f} min, {s['fetched']} fetched, {s['new']} new | on the site +{lag} after it finished")
PYE
curl -s -m 20 "https://blackout.network/api/signal/feed-health" | "$PY" -c "import sys,json;d=json.load(sys.stdin);print('  site now: last scan finished',d.get('last_scan_et'),'(',d.get('last_scan_age_s'),'s ago ), last push received',d.get('last_push_age_s'),'s ago')" 2>/dev/null
echo "== Mac log"
grep -E 'scan_speed:' "$LOG" 2>/dev/null | tail -8 | cut -c1-330
grep -E 'rt_push:' "$LOG" 2>/dev/null | tail -4 | cut -c1-200
echo "== done"
