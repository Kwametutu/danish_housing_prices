#!/bin/bash
# The data refresh, run by launchd from a checkout of its own (.worktrees/refresh_job).
# It asks the publishers whether anything is new. If the data changed and the tests pass, it
# commits and pushes, which redeploys the dashboard. A failure notifies the owner and stays in
# the log. A run that fails leaves the published data as they were and is tried again at the next run.
set -uo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.." || exit 1
# This script discards local changes, so it only ever runs in its own checkout.
if [ "$(basename "$PWD")" != "refresh_job" ]; then
    echo "refresh_job.sh runs only from .worktrees/refresh_job; here use: uv run python pipeline.py" >&2
    exit 1
fi
LOG="${HOUSING_LOG:-$HOME/Library/Logs/danish_housing_refresh.log}"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"; }
notify() {
    osascript -e "display notification \"$1\" with title \"Housing data refresh\"" >/dev/null 2>&1 || true
}
fail() { log "failed: $1"; notify "$1"; exit 1; }

# limit SECONDS COMMAND...: stop a step that hangs, so that it cannot block every later run.
limit() { perl -e 'alarm shift; exec @ARGV' "$@"; }

# One run at a time. shlock takes over a lock whose process is gone, and only one run can.
LOCK="$(git rev-parse --absolute-git-dir)/refresh.pid"
if ! shlock -f "$LOCK" -p $$; then
    log "skipped: another run is going"
    exit 0
fi
trap 'rm -f "$LOCK"' EXIT

# A Mac that has just woken may not have its network yet, so try three times.
reach_github() {
    local pause
    for pause in 0 30 90; do
        sleep "$pause"
        limit 120 git fetch -q origin main 2>>"$LOG" && return 0
    done
    return 1
}
reach_github || fail "could not reach GitHub"
git checkout -q --force --detach origin/main 2>>"$LOG" || fail "could not update the code"
limit 600 uv sync -q --frozen 2>>"$LOG" || fail "could not set up Python"

# pipeline.py writes its own line to the log, with the reason when it fails.
if ! limit 1500 uv run python pipeline.py >>"$LOG" 2>&1; then
    notify "The refresh failed. The published data are unchanged. See $LOG"
    exit 1
fi

if [ -z "$(git status --porcelain -- data/bronze data/gold)" ]; then
    log "ok: nothing to publish"
    exit 0
fi
if ! limit 600 uv run pytest -q >>"$LOG" 2>&1; then
    git checkout -q -- data
    fail "the new data failed the tests and were not published"
fi
git add data/bronze data/gold
git commit -q -m "data: new release from the publishers" 2>>"$LOG" || fail "could not commit the new data"
limit 600 git push -q origin HEAD:main >>"$LOG" 2>&1 || fail "the new data could not be pushed"
log "published and pushed: $(git rev-parse --short HEAD)"
notify "New housing figures are published."
