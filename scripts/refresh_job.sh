#!/bin/bash
# The daily data refresh, run by launchd from a checkout of its own (.worktrees/refresh_job).
# It asks the publishers whether anything is new. If the data changed and the tests pass, it
# commits and pushes, which redeploys the dashboard. A failure notifies the owner and stays in
# the log. A run that fails leaves the published data as they were and is tried again tomorrow.
set -uo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.." || exit 1
LOG="${HOUSING_LOG:-$HOME/Library/Logs/danish_housing_refresh.log}"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"; }
notify() {
    osascript -e "display notification \"$1\" with title \"Housing data refresh\"" >/dev/null 2>&1 || true
}
fail() { log "failed: $1"; notify "$1"; exit 1; }

# One run at a time. A lock older than two hours was left by a run that was killed.
LOCK="$(git rev-parse --git-dir)/refresh.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
    if [ -z "$(find "$LOCK" -maxdepth 0 -mmin +120 2>/dev/null)" ]; then
        log "skipped: another run is going"
        exit 0
    fi
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

git fetch -q origin main 2>>"$LOG" || fail "could not reach GitHub"
git checkout -q --force --detach origin/main 2>>"$LOG" || fail "could not update the code"
uv sync -q --frozen 2>>"$LOG" || fail "could not set up Python"

# pipeline.py writes its own line to the log, with the reason when it fails.
if ! uv run python pipeline.py >>"$LOG" 2>&1; then
    notify "The refresh failed. The published data are unchanged. See $LOG"
    exit 1
fi

if [ -z "$(git status --porcelain -- data/bronze data/gold)" ]; then
    log "ok: nothing to publish"
    exit 0
fi
if ! uv run pytest -q >>"$LOG" 2>&1; then
    git checkout -q -- data
    fail "the new data failed the tests and were not published"
fi
git add data/bronze data/gold
git commit -q -m "data: new release from the publishers" 2>>"$LOG" || fail "could not commit the new data"
git push -q origin HEAD:main >>"$LOG" 2>&1 || fail "the new data could not be pushed"
log "published and pushed: $(git rev-parse --short HEAD)"
notify "New housing figures are published."
