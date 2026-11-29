#!/bin/bash
# BLACKOUT.NETWORK Mac patch: registry v5.4 (v5.3 + hook) and scan_speed.py (same clustering results, less CPU, timing log lines).
# Fail closed: sha256-pinned downloads, backs up first, py_compile, restarts only the scanner job, restores the old files if it does not come up clean.
# Touches only app/sources_registry.py (backed up) and app/scan_speed.py (new). Not scanner.py, push.py, jets.py, config.json, aviation_watch.py.
ROOT="${BN_ROOT:-$HOME/blackout_mac}"; A="$ROOT/app"; TS=$(date +%Y%m%d%H%M%S); LOG="$ROOT/logs/scanner.log"
PIN="2bfe4c4c4fc1e28eda9d9fc3b98b0c2adf37aa1a"; RAW="https://raw.githubusercontent.com/4pwtnrvcr7-alt/blackout.network/$PIN"
REG_SHA="453e99b1777a695fe91fa8a08230a502cd1da31792ee3f67d00a8f3024ff22d5"; SS_SHA="6c9c35f2e06f7d77b3c4227314999d235195e471ba1420b77fc62881568b4dd6"
cd "$ROOT" 2>/dev/null || { echo "STOPPED: $ROOT not found"; exit 1; }
[ -f "$A/scanner.py" ] && [ -f "$A/sources_registry.py" ] || { echo "STOPPED: missing app/scanner.py or app/sources_registry.py"; exit 1; }
PY=""; [ -f "$ROOT/bin/common.sh" ] && source "$ROOT/bin/common.sh" 2>/dev/null; [ -x "${PY:-}" ] || PY=$(command -v python3)
BK="$A/.pre_scan_speed_$TS"; mkdir -p "$BK"; cp -p "$A/sources_registry.py" "$BK/sources_registry.py"
HAD_SS=0; [ -f "$A/scan_speed.py" ] && { HAD_SS=1; cp -p "$A/scan_speed.py" "$BK/scan_speed.py"; }
LBL="network.blackout.scanner"; DOM="gui/$(id -u)"
launchctl list 2>/dev/null | awk '{print $3}' | grep -qx "$LBL" || { L2=$(launchctl list 2>/dev/null | awk '{print $3}' | grep -E 'blackout.*scanner$' | head -1); [ -n "$L2" ] && LBL="$L2"; }
restart_job() { launchctl kickstart -k "$DOM/$LBL" >/dev/null 2>&1 && echo "    launchctl kickstart -k $DOM/$LBL" || { [ -f "$ROOT/bin/common.sh" ] && { source "$ROOT/bin/common.sh"; load_job scanner; }; }; }
restore() { cp -p "$BK/sources_registry.py" "$A/sources_registry.py"; if [ "$HAD_SS" = 1 ]; then cp -p "$BK/scan_speed.py" "$A/scan_speed.py"; else rm -f "$A/scan_speed.py"; fi; echo "    restored the previous files from $BK"; }
fail() { echo "STOPPED: $*"; restore; restart_job; exit 1; }
echo "==> 1/4 Downloading (pinned sha256)"
T=$(mktemp -d)
curl -fsSL -m 60 "$RAW/sources_registry.py" -o "$T/sources_registry.py" || fail "cannot download sources_registry.py"
curl -fsSL -m 60 "$RAW/scan_speed.py" -o "$T/scan_speed.py" || fail "cannot download scan_speed.py"
[ "$(shasum -a 256 "$T/sources_registry.py" | cut -d' ' -f1)" = "$REG_SHA" ] || fail "sources_registry.py checksum mismatch"
[ "$(shasum -a 256 "$T/scan_speed.py" | cut -d' ' -f1)" = "$SS_SHA" ] || fail "scan_speed.py checksum mismatch"
"$PY" -m py_compile "$T/sources_registry.py" "$T/scan_speed.py" || fail "py_compile failed"
echo "==> 2/4 Installing (backup: $BK)"
cp "$T/sources_registry.py" "$A/sources_registry.py"; cp "$T/scan_speed.py" "$A/scan_speed.py"
echo "==> 3/4 Restarting only the scanner job"
MARK=0; [ -f "$LOG" ] && MARK=$(wc -c < "$LOG" | tr -d ' ')
restart_job
echo "==> 4/4 Waiting up to 120 s for the scanner to log in"
SECONDS=0; ok=""; NEW=""
while [ "$SECONDS" -lt 120 ]; do
  sleep 3; NEW=$(tail -c +"$((MARK + 1))" "$LOG" 2>/dev/null)
  echo "$NEW" | grep -Eq 'Traceback|SyntaxError|ImportError' && fail "error in the scanner log after restart"
  echo "$NEW" | grep -q 'scan_speed: ss1 installed' && { ok=1; break; }
  echo "$NEW" | grep -q 'scan_speed: not installed' && break
done
echo "$NEW" | grep -E 'scan_speed:|registry: (feed thread|jetstream starting)' | head -6 | sed 's/^/    /'
if [ -z "$ok" ]; then
  echo "$NEW" | grep -Eq 'registry: |registry cycle' || fail "no registry or scan_speed line in the scanner log within 120 s (previous files are back)"
  echo "==> PARTLY OK: registry v5.4 is running but scan_speed is not active (reason above). Nothing is broken."
else
  echo "==> OK  registry v5.4 + scan_speed running. The first scan after this logs how long ingest took and where."
fi
echo "    Undo:  cp -p \"$BK/sources_registry.py\" \"$A/sources_registry.py\"; rm -f \"$A/scan_speed.py\"; launchctl kickstart -k $DOM/$LBL"
echo "    Check after the first full scan (about 10 min):  grep 'scan_speed:' ~/blackout_mac/logs/scanner.log | tail -8"
