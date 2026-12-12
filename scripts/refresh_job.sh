#!/bin/bash
# The data refresh, run by launchd from a checkout of its own (.worktrees/refresh_job).
# It asks the publishers whether anything is new. If the data changed and the tests pass, it
# commits and pushes, which redeploys the dashboard. A failure notifies the owner and stays in
# the log. A run that fails leaves the published data as they were and is tried again at the next run.
# A notification says what failed (the last line of the log) and is sent once per cause per day.
# scripts/health_check.py, a job of its own, notices when this one has stopped running.
set -uo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.." || exit 1
# This script discards local changes, so it only ever runs in its own checkout.
if [ "$(basename "$PWD")" != "refresh_job" ]; then
    echo "refresh_job.sh runs only from .worktrees/refresh_job; here use: uv run python pipeline.py" >&2
    exit 1
fi
LOG="${HOUSING_LOG:-$HOME/Library/Logs/danish_housing_refresh.log}"

SEEN="${HOUSING_NOTIFIED:-$HOME/Library/Logs/danish_housing_notified.txt}"
START=$SECONDS

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"; }
notify() {
    osascript -e "display notification \"$1\" with title \"Housing data refresh\"" >/dev/null 2>&1 || true
}
# notify_once TEXT: the same cause is sent once a day, so a standing fault is one message, not three.
notify_once() {
    local line
    line="$(date +%F)"$'\t'"$1"
    if grep -qxF -- "$line" "$SEEN" 2>/dev/null; then return 0; fi
    echo "$line" >> "$SEEN"
    notify "$1"
}
# The last line of the log without its time, for a notification (quotes would break it).
last_line() { tail -n 1 "$LOG" | sed -E 's/^\[[^]]*\] //' | tr -d '"\\' | cut -c1-220; }
fail() { log "failed: $1"; notify_once "$1"; exit 1; }

# limit SECONDS COMMAND...: stop a step that hangs, so that it cannot block every later run.
limit() { perl -e 'alarm shift; exec @ARGV' "$@"; }

# One run at a time. shlock takes over a lock whose process is gone, and only one run can.
LOCK="$(git rev-parse --absolute-git-dir)/refresh.pid"
if ! shlock -f "$LOCK" -p $$; then
    log "skipped: another run is going"
    exit 0
fi
trap 'rm -f "$LOCK"; log "run finished after $((SECONDS - START)) s"' EXIT
log "run started"

# A Mac that has just woken, or a home network that drops for a quarter of an hour, has no
# network yet: try five times over about 22 minutes before calling it a failure. The lock above
# makes a later slot skip while this run waits, and a stopped run is still caught by health_check.
reach_github() {
    local pause
    for pause in 0 30 90 300 900; do
        [ "$pause" -gt 0 ] && log "no connection to GitHub; trying again in $pause s"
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
    notify_once "The refresh failed, the published data are unchanged: $(last_line)"
    exit 1
fi

if [ -z "$(git status --porcelain -- data/bronze data/gold)" ]; then
    log "ok: nothing to publish"
    exit 0
fi
# The suite takes 200 to 500 s on this Mac; 1500 s leaves room to grow, and its time is logged.
TEST_LIMIT=1500
tests_began=$SECONDS
limit $TEST_LIMIT uv run pytest -q >>"$LOG" 2>&1
tests_status=$?
log "tests: exit $tests_status after $((SECONDS - tests_began)) s of the $TEST_LIMIT s allowed"
if [ "$tests_status" -ne 0 ]; then
    git checkout -q -- data
    if [ "$tests_status" -eq 142 ]; then
        fail "the tests ran out of time ($TEST_LIMIT s), so the new data were not published"
    fi
    fail "the new data failed the tests and were not published"
fi
git add data/bronze data/gold
# Downloads kept while a quarter is incomplete change bronze only: committed, but not announced.
if git diff --cached --quiet -- data/gold; then
    message="data: downloads kept while a quarter is completed"
else
    message="data: new release from the publishers"
fi
git commit -q -m "$message" 2>>"$LOG" || fail "could not commit the new data"
limit 600 git push -q origin HEAD:main >>"$LOG" 2>&1 || fail "the new data could not be pushed"
# The live page itself cannot be read without a browser (the host runs it in JavaScript), so the
# job checks the repository, which the host redeploys from, and the readme says to look at the page.
pushed="$(git rev-parse HEAD)"
remote="$(limit 120 git ls-remote origin refs/heads/main 2>>"$LOG" | cut -f1)"
if [ "$remote" != "$pushed" ]; then
    limit 120 git fetch -q origin main 2>>"$LOG"
    git merge-base --is-ancestor "$pushed" origin/main 2>>"$LOG" ||
        fail "pushed ${pushed:0:7} but origin/main is ${remote:0:7}, which does not contain it"
fi
if [ "$message" = "data: new release from the publishers" ]; then
    log "published and pushed: ${pushed:0:7}; origin/main holds it"
    notify "New housing figures are published."
else
    log "ok: downloads kept and pushed: ${pushed:0:7}; origin/main holds them, nothing new is shown yet"
fi
