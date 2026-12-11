#!/bin/bash
# Sets up the refresh on this Mac: a checkout of its own, so work in progress cannot break
# the job, and a launchd job three times a day (run on waking if the Mac was asleep).
# Statistics Denmark releases at 08:00, so a new figure is on the page the same morning.
# A run with nothing new asks about twenty short questions and stops.
# Remove it with: launchctl bootout gui/$(id -u)/com.kwametutu.housing-refresh
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"
JOB="$REPO/.worktrees/refresh_job"
LABEL="com.kwametutu.housing-refresh"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

git -C "$REPO" fetch -q origin main
[ -d "$JOB" ] || git -C "$REPO" worktree add -q --detach "$JOB" origin/main
git -C "$JOB" checkout -q --force --detach origin/main
if [ ! -f "$JOB/scripts/refresh_job.sh" ]; then
    echo "not installed: origin/main has no scripts/refresh_job.sh yet. Push the code first." >&2
    exit 1
fi

cat > "$PLIST" <<PLIST_END
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>$JOB/scripts/refresh_job.sh</string></array>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>20</integer></dict>
    <dict><key>Hour</key><integer>12</integer><key>Minute</key><integer>20</integer></dict>
    <dict><key>Hour</key><integer>18</integer><key>Minute</key><integer>20</integer></dict>
  </array>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>/tmp/housing-refresh.out</string>
  <key>StandardErrorPath</key><string>/tmp/housing-refresh.err</string>
</dict>
</plist>
PLIST_END

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "installed: $LABEL, daily at 08:20, 12:20 and 18:20; log in ~/Library/Logs/danish_housing_refresh.log"
