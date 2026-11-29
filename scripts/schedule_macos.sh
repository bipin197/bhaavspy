#!/usr/bin/env bash
# Collect mandi prices on this Mac (when it is on, at most every 6 hours) and publish them to
# the cloud pipeline (data.gov.in blocks GitHub/AWS servers, so only a machine
# like this one can fetch them). See scripts/mac_collect.sh.
#
#   scripts/schedule_macos.sh install               collect + publish when due (free, no Claude call)
#   scripts/schedule_macos.sh status                is it loaded? when did data last arrive?
#   scripts/schedule_macos.sh run-now               trigger one run right now
#   scripts/schedule_macos.sh logs                  show the latest log output
#   scripts/schedule_macos.sh uninstall             remove the schedule
#   scripts/schedule_macos.sh plist                 print the launchd file without installing
#
# launchd wakes the job at login, after the Mac wakes from sleep, and hourly while it
# is on; the script then collects only if 6+ hours have passed since the last
# successful collection. data.gov.in serves only today's prices and resets after
# midnight, so a day with the Mac off all day is a permanent gap in mandi data.
set -euo pipefail

LABEL="com.bhaavspy.collect"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
LOGDIR="$ROOT/logs"
DOMAIN="gui/$(id -u)"

make_plist() {
  cat <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$ROOT/scripts/mac_collect.sh</string>
    <string>--if-due</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin</string></dict>
  <key>StartInterval</key><integer>3600</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$LOGDIR/schedule.log</string>
  <key>StandardErrorPath</key><string>$LOGDIR/schedule.log</string>
</dict>
</plist>
PL
}

need_macos() { [ "$(uname)" = "Darwin" ] || { echo "This script is for macOS (launchd)."; exit 1; }; }

case "${1:-}" in
  install)
    need_macos
    [ -x "$PY" ] || { echo "No .venv found. Run ./run_local.sh once first to set it up."; exit 1; }
    grep -Eq '^DATA_GOV_API_KEY=.+' "$ROOT/.env" 2>/dev/null || { echo "DATA_GOV_API_KEY is empty in .env — add it first."; exit 1; }
    git -C "$ROOT" remote get-url origin >/dev/null 2>&1 || { echo "This folder has no GitHub 'origin' remote — push it to GitHub first."; exit 1; }
    gh auth status >/dev/null 2>&1 || { echo "Run 'gh auth login' first (the job publishes through it)."; exit 1; }
    mkdir -p "$LOGDIR" "$HOME/Library/LaunchAgents"
    make_plist > "$PLIST"
    plutil -lint "$PLIST" >/dev/null
    launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || true     # replace any older copy
    launchctl bootstrap "$DOMAIN" "$PLIST"
    echo "Installed. Mandi prices are collected when this Mac is on and 6+ hours have passed since the last collection."
    echo "Logs: $LOGDIR/schedule.log   Check: scripts/schedule_macos.sh status"
    ;;
  uninstall)
    need_macos
    launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Schedule removed. Nothing else is touched."
    ;;
  status)
    need_macos
    if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
      echo "Schedule: installed and loaded"
      launchctl print "$DOMAIN/$LABEL" | grep -E "last exit code|runs =|state =" | sed 's/^[[:space:]]*/  /' || true
    else
      echo "Schedule: NOT installed (run: scripts/schedule_macos.sh install)"
    fi
    if [ -f "$ROOT/data/bhaavspy.db" ] && [ -x "$PY" ]; then
      (cd "$ROOT" && "$PY" -W ignore - <<'PYEOF'
import sqlite3
c = sqlite3.connect("file:data/bhaavspy.db?mode=ro", uri=True)
q = lambda s: c.execute(s).fetchone()[0]
print("Last price reading :", q("select max(fetched_at) from price_readings"), "UTC")
try:
    print("Mandi days stored  :", q("select count(distinct arrival_date) from mandi_prices"),
          "| market prices:", q("select count(*) from mandi_prices"))
except sqlite3.OperationalError:
    print("Mandi days stored  : none yet")
PYEOF
      )
    fi
    ;;
  run-now)
    need_macos
    launchctl kickstart -k "$DOMAIN/$LABEL" && echo "Started. Follow it with: scripts/schedule_macos.sh logs"
    ;;
  logs)
    tail -n 40 "$LOGDIR/schedule.log" 2>/dev/null || echo "No log yet."
    ;;
  plist)
    make_plist
    ;;
  *)
    sed -n '2,15p' "$0"; exit 1 ;;
esac
