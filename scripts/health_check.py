"""An independent check that the refresh is still running and nothing has gone quiet.

    uv run python scripts/health_check.py            # prints problems; exit 1 if there are any
    uv run python scripts/health_check.py --notify   # also a notification, once per cause per day

The refresh job reports a failure, but a job that has stopped, or a publisher that has stopped
releasing, reports nothing. This script is run by its own launchd job (``install_schedule.sh``) and
looks at six things: the last run that ended well (in the log) is not older than
``checks.QUIET_DAYS``; no source in the published ``sources.json`` is overdue by ``checks.overdue``;
no source refreshed by hand is older than its rhythm in ``checks.MANUAL``; and the tax and fee rules
in ``rules.py`` still cover the year; and the rebuilds of the hand-built sources (``reference_jobs.py``)
have not failed, are not waiting for a person, and their publishers can still be asked; and the
tests of the latest run are not nearing the job's time limit.
"""

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import checks  # noqa: E402
import reference_jobs  # noqa: E402
import rules  # noqa: E402

LOG = Path(os.environ.get("HOUSING_LOG", Path.home() / "Library/Logs/danish_housing_refresh.log"))
SEEN = Path(os.environ.get("HOUSING_NOTIFIED", Path.home() / "Library/Logs/danish_housing_notified.txt"))


def problems(root: Path, log: Path, now: dt.datetime, state: Path | None = None) -> list[str]:
    """Every cause for concern, each one a sentence that names what to look at."""
    found = []
    last = checks.last_success(log.read_text(encoding="utf-8", errors="replace")) if log.exists() else None
    if last is None:
        found.append(f"the refresh has no run that ended well in its log ({log})")
    elif now - last > dt.timedelta(days=checks.QUIET_DAYS):
        found.append(f"the last refresh that ended well was on {last:%Y-%m-%d %H:%M}, more than "
                     f"{checks.QUIET_DAYS} days ago: see launchctl print gui/$(id -u)/com.kwametutu.housing-refresh")
    took = checks.suite_seconds(log.read_text(encoding="utf-8", errors="replace")) if log.exists() else None
    if took and took[0] > checks.TEST_SECONDS_WARN:
        found.append(f"the refresh's tests took {took[0]} s of the {took[1]} s allowed: make them faster "
                     "or raise TEST_LIMIT before a run is lost")
    releases = json.loads((root / "data/gold/sources.json").read_text(encoding="utf-8"))
    for source, days in checks.overdue(releases, now.date()):
        found.append(f"{source} has released nothing for {days} days ({checks.RHYTHM.get(source, 'quarterly')})")
    try:
        for source, days in checks.manual_overdue(root / "data/reference", now.date()):
            if source in reference_jobs.BY_HAND:
                found.append(f"{source} is {days} days old and is rebuilt by hand ({checks.MANUAL[source][2]}): "
                             "see Upkeep once a year in the readme")
            else:
                found.append(f"{source} is {days} days old and is refreshed by hand "
                             f"({checks.MANUAL[source][2]}) and the rebuild job has not renewed it: see Reference rebuilds in the readme")
    except (OSError, KeyError, ValueError) as error:  # one unreadable date must not hide the other checks
        found.append(f"the date of a hand-built source cannot be read ({type(error).__name__}: {error}): "
                     "see data/reference/*_source.json")
    if state is not None:
        found += reference_jobs.problems(reference_jobs.load_state(state), now.date())
    if rules.out_of_date(now.date()):
        found.append(f"the tax and fee rules in rules.py cover up to {rules.LAST_YEAR}")
    return found


def notify_once(cause: str, today: dt.date, seen: Path = SEEN) -> bool:
    """Send a notification unless this cause was sent today; return whether it was sent."""
    line = f"{today.isoformat()}\t{cause}"
    if seen.exists() and line in seen.read_text(encoding="utf-8").splitlines():
        return False
    seen.parent.mkdir(parents=True, exist_ok=True)
    with seen.open("a", encoding="utf-8") as file:
        file.write(line + "\n")
    text = cause.replace("\\", "").replace('"', "'")[:240]
    subprocess.run(["osascript", "-e",
                    f'display notification "{text}" with title "Housing data check"'],
                   capture_output=True, check=False)
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--notify", action="store_true", help="send a notification for each cause")
    parser.add_argument("--data-root", type=Path, default=REPO, help="repository root")
    parser.add_argument("--log", type=Path, default=LOG, help="the refresh's log")
    parser.add_argument("--state", type=Path, default=reference_jobs.STATE_FILE, help="the reference rebuilds' state")
    options = parser.parse_args(argv)
    now = dt.datetime.now()
    found = problems(options.data_root, options.log, now, options.state)
    for cause in found:
        print(f"problem: {cause}", flush=True)
        if options.notify:
            notify_once(cause, now.date())
    if not found:
        print("ok: the refresh ran, no source is overdue and the rules cover this year")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
