#!/bin/bash
# The data refresh, run by launchd from a checkout of its own (.worktrees/refresh_job).
# It asks the publishers whether anything is new. If the data changed and the tests pass, it
# commits and pushes, which redeploys the dashboard. A failure notifies the owner and stays in
# the log. A run that fails leaves the published data as they were and is tried again at the next run.
# After the statistical tables it rebuilds, one at a time, the sources that no publisher delivers
# as a table (reference_jobs.py: distances, climate outlook, railway, forest and beaches) when one is due.
# A notification says what failed (the last line of the log) and is sent once per cause per day.
# scripts/health_check.py, a job of its own, notices when this one has stopped running.
set -uo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
# The builder tests (tests/test_builders.py) gate what is published, so a missing shapely or openpyxl
# fails the suite instead of skipping 54 tests; they come from the "builders" group of pyproject.toml.
export HOUSING_REQUIRE_BUILDER_DEPS=1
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
# problem TEXT: the same for a stage that must not stop the other one; it returns 1 instead of leaving.
problem() { log "failed: $1"; notify_once "$1"; return 1; }
# Back to the published files, and nothing left that a failed rebuild added.
put_back() { git checkout -q -- data; git clean -fdq -- data/reference data/geo; }

# limit SECONDS COMMAND...: stop a step that hangs, so that it cannot block every later run.
limit() { perl -e 'alarm shift; exec @ARGV' "$@"; }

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
# publish_changes MESSAGE [MESSAGE_WHEN_GOLD_IS_UNCHANGED]: test, commit, push and check origin.
# Returns 1, after saying why, and leaves the published data as they were.
publish_changes() {
    local message="$1" quiet="${2:-}" tests_began tests_status pushed remote
    tests_began=$SECONDS
    # Four workers, as in the pre-push hook: in one process the suite overran the limit on a busy
    # Mac (1,527 s, 19 December 2026). Its time is logged.
    TEST_LIMIT=1500
    limit $TEST_LIMIT uv run --group builders --with pytest-xdist pytest -q -n 4 >>"$LOG" 2>&1
    tests_status=$?
    log "tests: exit $tests_status after $((SECONDS - tests_began)) s of the $TEST_LIMIT s allowed"
    if [ "$tests_status" -ne 0 ]; then
        put_back
        if [ "$tests_status" -eq 142 ]; then
            problem "the tests ran out of time ($TEST_LIMIT s), so the new data were not published"
        else
            problem "the new data failed the tests and were not published"
        fi
        return 1
    fi
    git add data/bronze data/gold data/reference data/geo
    # Downloads kept while a quarter is incomplete change bronze only: committed, but not announced.
    if [ -n "$quiet" ] && git diff --cached --quiet -- data/gold; then
        message="$quiet"
    fi
    git commit -q -m "$message" 2>>"$LOG" || { problem "could not commit the new data"; return 1; }
    # The push runs the suite again (the pre-push hook), so it gets the same time as the tests.
    if ! limit $TEST_LIMIT git push -q origin HEAD:main >>"$LOG" 2>&1; then
        # Another session pushed while this run built or tested. The data commit goes on top of it, once;
        # without this a rebuild that took an hour waits for the next slot, or the one after.
        limit 120 git fetch -q origin main 2>>"$LOG" && git rebase -q origin/main >>"$LOG" 2>&1 &&
            limit $TEST_LIMIT git push -q origin HEAD:main >>"$LOG" 2>&1 ||
            { git rebase --abort >/dev/null 2>&1; problem "the new data could not be pushed"; return 1; }
    fi
    # The live page itself cannot be read without a browser (the host runs it in JavaScript), so the
    # job checks the repository, which the host redeploys from, and the readme says to look at the page.
    pushed="$(git rev-parse HEAD)"
    remote="$(limit 120 git ls-remote origin refs/heads/main 2>>"$LOG" | cut -f1)"
    if [ "$remote" != "$pushed" ]; then
        limit 120 git fetch -q origin main 2>>"$LOG"
        git merge-base --is-ancestor "$pushed" origin/main 2>>"$LOG" ||
            { problem "pushed ${pushed:0:7} but origin/main is ${remote:0:7}, which does not contain it"; return 1; }
    fi
    PUBLISHED="$message"
    PUSHED_SHA="${pushed:0:7}"
    return 0
}

statistics_stage() {
    # pipeline.py writes its own line to the log, with the reason when it fails.
    if ! limit 1500 uv run python pipeline.py >>"$LOG" 2>&1; then
        notify_once "The refresh failed, the published data are unchanged: $(last_line)"
        return 1
    fi
    if [ -z "$(git status --porcelain -- data/bronze data/gold)" ]; then
        log "ok: nothing to publish"
        return 0
    fi
    publish_changes "data: new release from the publishers" "data: downloads kept while a quarter is completed" || return 1
    if [ "$PUBLISHED" = "data: new release from the publishers" ]; then
        log "published and pushed: $PUSHED_SHA; origin/main holds it"
        notify "New housing figures are published."
    else
        log "ok: downloads kept and pushed: $PUSHED_SHA; origin/main holds them, nothing new is shown yet"
    fi
}

# The sources built from open data that is not a table (reference_jobs.py). It builds the first one
# that is due, in a time limit of its own, and puts every file back on any fault; this stage tests,
# commits and pushes it as one commit. Several due at once are taken in turn, one commit each.
reference_stage() {
    local round code title status=0
    for round in 1 2 3 4 5; do
        # Its own time limits sum to less than this one, which only catches a hang; a stopped build
        # is put back from git and the builders it started are stopped.
        limit 9600 uv run python reference_jobs.py --run >>"$LOG" 2>&1
        code=$?
        case "$code" in
            0) return "$status" ;;
            10)
                title="$(last_line | sed -E 's/; ready to test and publish//; s/^rebuilt: //')"
                if publish_changes "data: rebuilt $title from its publisher"; then
                    log "reference rebuild pushed: $title, $PUSHED_SHA; origin/main holds it"
                    notify "Rebuilt $title."
                else
                    uv run python reference_jobs.py --settle failed "$(last_line)" >>"$LOG" 2>&1
                    status=1
                fi ;;
            1|2)
                notify_once "A rebuild did not publish, the published data are unchanged: $(last_line)"
                status=1 ;;
            *)
                put_back
                pkill -f 'python scripts/(build_(distances|green|transport|outlook)|fetch_overture)\.py' 2>/dev/null
                problem "the rebuild of a reference source stopped (exit $code) and was put back"
                return 1 ;;
        esac
    done
    return "$status"
}

# The whole run is one function, read to its end before it starts: the checkout below replaces this
# file, and a shell that reads on from a file that has changed under it runs the wrong lines.
run_job() {
    # One run at a time. shlock takes over a lock whose process is gone, and only one run can.
    LOCK="$(git rev-parse --absolute-git-dir)/refresh.pid"
    if ! shlock -f "$LOCK" -p $$; then
        log "skipped: another run is going"
        exit 0
    fi
    trap 'rm -f "$LOCK"; log "run finished after $((SECONDS - START)) s"' EXIT
    log "run started"

    reach_github || fail "could not reach GitHub"
    git checkout -q --force --detach origin/main 2>>"$LOG" || fail "could not update the code"
    limit 600 uv sync -q --frozen --group builders 2>>"$LOG" || fail "could not set up Python"
    local status=0
    statistics_stage || status=1
    reference_stage || status=1
    exit "$status"
}
run_job
