"""Findings of the pipeline audit: what is removed is listed, and each guard has its own key.

Every guard here has been seen to refuse a planted fault (a check that has never failed is
unproven), and the narrow ``--accept-...`` keys are held not to switch off the others.
"""

import io
import shutil
import signal

import pandas as pd
import pytest

import checks
import context
import extract
import history
import market
import pipeline
from test_pipeline import REAL, Fake, checksums, edit, first, held, refused  # noqa: F401
from test_guards import rows

LATER = "2027-03-01T08:00:00"


def gold(root, name):
    return pd.read_csv(root / "gold" / name, dtype={"area_code": str, "property_code": str, "postcode": str})


# --- E-5: a figure that is removed is listed, with an empty new value ----------------------

def test_removed_yearly_figures_are_listed_with_no_new_value(held):  # noqa: F811
    old = gold(held, history.FACT)
    trimmed = old[~((old.indicator == "income") & (old.year == old.year.min()))]
    with pytest.raises(context.Bad, match="now missing"):
        history.compare(old, trimmed)
    listed = history.compare(old, trimmed, accept=True, accept_trim=True)
    gone = listed[listed.new.isna()]
    assert len(gone) == len(old) - len(trimmed) > 0
    assert set(gone.measure) == {"income"} and gone.old.notna().all()


def test_removed_counts_and_rates_are_listed_too(held):  # noqa: F811
    stock = gold(held, pipeline.HOME_STOCK)
    listed = context.compare_home_stock(stock, stock[stock.year != stock.year.min()], accept=True)
    assert listed.new.isna().sum() == (stock.year == stock.year.min()).sum()
    taxes = gold(held, pipeline.TAX_RATES)
    listed = context.compare_taxes(taxes, taxes[taxes.year != taxes.year.min()], accept=True)
    assert listed.new.isna().sum() == (taxes.year == taxes.year.min()).sum()
    areas, economy = gold(held, pipeline.AREA_FACTS), gold(held, pipeline.ECONOMY)
    towns = set(gold(held, "dim_municipality.csv").area_code)
    gone = areas[areas.indicator == "income"].area_code.iloc[0]
    listed = context.compare(areas, areas[~((areas.area_code == gone) & (areas.indicator == "income"))],
                             economy, economy, towns, accept=True)
    assert (listed[listed.new.isna()].area_code == gone).all() and listed.new.isna().any()


def trim_history(monkeypatch):
    """The first year of one measure leaves the history, as when a publisher's window moves on."""
    build = history.build

    def trimmed(raw, areas):
        frame = build(raw, areas)
        return frame[~((frame.indicator == "income") & (frame.year == frame.year.min()))]

    monkeypatch.setattr(history, "build", trimmed)


def test_trimmed_history_is_refused_then_published_and_listed_on_its_own_key(held, monkeypatch):  # noqa: F811
    before = gold(held, history.FACT)
    trim_history(monkeypatch)
    refused(held, REAL, "now missing")
    pipeline.run(held, Fake(stamp=LATER), accept=("trimmed-history",))
    listed = pd.read_csv(held / "gold/revisions.csv", dtype={"area_code": str})
    gone = listed[listed.new.isna() & (listed.table == history.FACT)]
    assert len(gone) == len(before) - len(gold(held, history.FACT)) > 0
    assert set(gone.measure) == {"income"}


def test_the_older_release_guard_still_stands_when_history_is_trimmed(held, monkeypatch):  # noqa: F811
    trim_history(monkeypatch)
    before = checksums(held)
    with pytest.raises(checks.Refused, match="older release"):
        pipeline.run(held, Fake(stamp="2025-11-30T08:00:00"), accept=("trimmed-history",))
    assert checksums(held) == before
    pipeline.run(held, Fake(stamp="2025-11-30T08:00:00"), accept=("trimmed-history", "older-release"))


def test_the_lost_category_guard_still_stands_when_history_is_trimmed(held, monkeypatch):  # noqa: F811
    trim_history(monkeypatch)
    files = edit("folk1a_ages.csv", lambda t: rows(t, lambda f: f[f.ALDER != "80"]))
    before = checksums(held)
    with pytest.raises(checks.Refused, match="no longer holds"):
        pipeline.run(held, Fake(files, stamp=LATER), accept=("trimmed-history",))
    assert checksums(held) == before


def test_the_price_guards_still_stand_when_history_is_trimmed(held, monkeypatch):  # noqa: F811
    trim_history(monkeypatch)

    def rebased(text):
        frame = pd.read_csv(io.StringIO(text), sep=";", dtype=str)
        index = (frame.TAL == "100") & (frame.INDHOLD != "..")
        frame.loc[index, "INDHOLD"] = (frame.loc[index, "INDHOLD"].astype(float) * 0.9).round(1).astype(str)
        return frame.to_csv(sep=";", index=False, lineterminator="\n")

    files = edit("ej56.csv", rebased)
    before = checksums(held)
    with pytest.raises(checks.Refused, match="accept-rewritten-prices"):
        pipeline.run(held, Fake(files, stamp=LATER), accept=("trimmed-history",))
    assert checksums(held) == before
    pipeline.run(held, Fake(files, stamp=LATER), accept=("trimmed-history", "rewritten-prices"))


def test_accept_revisions_still_means_all_of_them(held, monkeypatch):  # noqa: F811
    trim_history(monkeypatch)
    pipeline.run(held, Fake(stamp="2025-11-30T08:00:00"), accept_revisions=True)


def test_an_unknown_key_is_an_error_not_silence(held):  # noqa: F811
    with pytest.raises(ValueError, match="accept-trimmed"):
        pipeline.run(held, Fake(stamp=LATER), accept=("trimmed",))


def test_every_key_has_a_command_line_flag_and_a_line_in_the_readme():
    from pathlib import Path
    readme = (Path(__file__).resolve().parent.parent / "readme.md").read_text(encoding="utf-8")
    for key in checks.ACCEPTS:
        assert f"--accept-{key}" in readme, key


# --- E-4: the reference tables are held against what is published --------------------------

import json
from pathlib import Path

import climate
import distances
import reference

REFERENCE = Path(__file__).resolve().parent.parent / "data" / "reference"


def plant(monkeypatch, tmp_path, which, change):
    """Point the pipeline at a changed copy of a reference table."""
    source = REFERENCE / ("distances_postcode.csv" if which == "distances" else "climate_outlook.csv")
    frame = pd.read_csv(source, dtype={"postcode": str, "area_code": str})
    target = tmp_path / source.name
    change(frame).to_csv(target, index=False, lineterminator="\n")
    monkeypatch.setattr(pipeline, "DISTANCES_SOURCE" if which == "distances" else "OUTLOOK_SOURCE", target)


def offline(held, **keys):
    return pipeline.run(held, None, offline=True, **keys)


def scaled(factor, columns, only=None):
    def change(frame):
        frame = frame.copy()
        frame[columns] = frame[columns].astype("float64")
        where = frame.kind == only if only else frame.index == frame.index
        frame.loc[where, columns] = (frame.loc[where, columns] * factor).round(2)
        if "mean_m" in columns:
            frame["mean_m"] = frame.mean_m.clip(upper=59_000)
        return frame
    return change


DIST = ["mean_m", "median_m", "p10_m", "p90_m"]


def test_an_unchanged_reference_table_is_published_as_it_is(held):  # noqa: F811
    assert offline(held).startswith("published")


def test_the_rebuild_of_december_2026_would_pass_without_a_key(held, monkeypatch, tmp_path):  # noqa: F811
    """The day-care distances moved to 0.81 times the earlier typical figure; that is ordinary."""
    plant(monkeypatch, tmp_path, "distances", scaled(0.81, DIST, only="daycare"))
    assert offline(held).startswith("published")


@pytest.mark.parametrize("which, change, match", [
    ("distances", lambda f: f.assign(map_date="2019-01-01"), "older than the published"),
    ("distances", lambda f: f[~f.postcode.isin(sorted(f.postcode.unique())[:16])], "fewer than"),
    ("distances", scaled(0.5, DIST, only="daycare"), "0.50 times"),
    ("outlook", lambda f: f.assign(version="v2024a"), "older than the published"),
    ("outlook", lambda f: f[f.area_code != "101"], "fewer than"),
    ("outlook", lambda f: f.iloc[::2], "broken"),
    ("outlook", lambda f: f.assign(value=f.value.where(f.measure != "rain", f.value * 0.5)), "0.50 times"),
])
def test_a_reference_table_that_is_older_smaller_or_halved_is_refused(  # noqa: F811
        held, monkeypatch, tmp_path, which, change, match):
    plant(monkeypatch, tmp_path, which, change)
    before = checksums(held)
    with pytest.raises(checks.Refused, match=match):
        offline(held)
    assert checksums(held) == before, "a refused table must change nothing"


@pytest.mark.parametrize("which, change", [
    ("distances", scaled(10, DIST)),
    ("outlook", lambda f: f.assign(value=(f.value * 100).round(2))),
])
def test_a_table_on_the_wrong_scale_is_refused_whatever_is_accepted(  # noqa: F811
        held, monkeypatch, tmp_path, which, change):
    plant(monkeypatch, tmp_path, which, change)
    for keys in ({}, {"accept_revisions": True}, {"accept": tuple(checks.ACCEPTS)}):
        with pytest.raises(checks.Refused, match="wrong unit|vanished|outside|beyond"):
            offline(held, **keys)


def test_a_rebuild_that_is_meant_is_published_on_its_own_key(held, monkeypatch, tmp_path):  # noqa: F811
    plant(monkeypatch, tmp_path, "distances", scaled(0.5, DIST, only="daycare"))
    with pytest.raises(checks.Refused, match="accept-reference-rebuild"):
        offline(held, accept=("older-release", "trimmed-history"))
    assert offline(held, accept=("reference-rebuild",)).startswith("published")


def test_an_older_reference_table_is_accepted_only_on_its_own_key(held, monkeypatch, tmp_path):  # noqa: F811
    plant(monkeypatch, tmp_path, "outlook", lambda f: f.assign(version="v2024a"))
    with pytest.raises(checks.Refused, match="accept-older-release"):
        offline(held, accept=("reference-rebuild",))
    assert offline(held, accept=("older-release",)).startswith("published")


def test_a_larger_table_with_new_places_is_published(held):  # noqa: F811
    held_table = gold(held, distances.FACT)
    bigger = pd.concat([held_table, held_table.iloc[:2].assign(postcode="9999")], ignore_index=True)
    assert "rows from" in reference.hold(reference.DISTANCES, held_table, bigger)


def test_the_guard_is_what_refuses_each_fault_not_another_check(held):  # noqa: F811
    """Planted directly: half of the postcodes, and 16 of them (inside distances.check's 2%)."""
    table = gold(held, distances.FACT)
    codes = sorted(table.postcode.unique())
    with pytest.raises(checks.Refused, match="broken"):
        reference.hold(reference.DISTANCES, table, table[table.postcode.isin(codes[::2])], rebuilt=True)
    renamed = table.assign(postcode=table.postcode.where(~table.postcode.isin(codes[:16]), "9" + table.postcode.str[1:]))
    with pytest.raises(checks.Refused, match="16 published postcode values vanished"):
        reference.hold(reference.DISTANCES, table, renamed)
    assert reference.hold(reference.DISTANCES, table, renamed, rebuilt=True)
    with pytest.raises(checks.Refused, match="fewer than"):
        reference.hold(reference.DISTANCES, table, table[~table.postcode.isin(codes[:16])])


def test_a_table_published_before_it_had_a_version_has_none_to_be_older_than():
    held = pd.read_csv(REFERENCE / "climate_outlook.csv", dtype={"area_code": str}).drop(columns="version")
    new = pd.read_csv(REFERENCE / "climate_outlook.csv", dtype={"area_code": str})
    assert "rows from v2025a" in reference.hold(reference.OUTLOOK, held, new)


def test_the_outlook_version_is_the_same_in_the_table_the_source_file_and_the_page():
    source = json.loads((REFERENCE / "outlook_source.json").read_text(encoding="utf-8"))
    table = pd.read_csv(REFERENCE / "climate_outlook.csv", usecols=["version"])
    assert set(table.version) == {source["version"]} == {climate.VERSION}
    assert climate.RETRIEVED.endswith(pd.Timestamp(source["retrieved"]).strftime("%B %Y"))


def test_each_flag_is_on_the_command_line(tmp_path):
    rc = pipeline.main(["--offline", "--data", str(tmp_path), "--accept-reference-rebuild",
                        "--accept-older-release"])
    assert rc == 1  # no data folder to rebuild from, but the flags were understood


# --- E-6 and W-2: a check that does not depend on the refresh running ----------------------

import datetime as dt
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import health_check  # noqa: E402

NOW = dt.datetime(2026, 12, 12, 12, 0)
GOOD = "[2026-12-12 08:21:00] ok: nothing to publish\n"


@pytest.fixture
def repo(tmp_path):
    """A copy of what the check reads: the published release dates and the reference sources."""
    (tmp_path / "data/gold").mkdir(parents=True)
    (tmp_path / "data/gold/sources.json").write_text((REPO / "data/gold/sources.json").read_text())
    (tmp_path / "data/reference").mkdir()
    for name in sorted({file for file, _, _ in checks.MANUAL.values()}):  # a source added to MANUAL is copied too
        (tmp_path / "data/reference" / name).write_text((REFERENCE / name).read_text())
    (tmp_path / "log.txt").write_text(GOOD)
    return tmp_path


def causes(repo, now=NOW):
    return health_check.problems(repo, repo / "log.txt", now)


def test_a_healthy_refresh_has_nothing_to_report(repo):
    assert causes(repo) == []


def test_a_job_that_stopped_is_named_by_its_last_good_run(repo):
    (repo / "log.txt").write_text("[2026-12-09 08:21:00] ok: nothing to publish\n[2026-12-09 12:20:00] failed: refused, y\n")
    found = causes(repo)
    assert len(found) == 1 and "2026-12-09 08:21" in found[0] and "more than 2 days" in found[0]


def test_tests_that_near_their_time_limit_are_reported_before_they_reach_it(repo):
    line = "[2026-12-12 08:{m}:00] tests: exit 0 after {s} s of the 1500 s allowed\n"
    (repo / "log.txt").write_text(line.format(m=10, s=1100) + GOOD)
    found = causes(repo)
    assert len(found) == 1 and "1100 s" in found[0] and "1500 s" in found[0]
    (repo / "log.txt").write_text(line.format(m=10, s=1100) + line.format(m=15, s=412) + GOOD)
    assert causes(repo) == [], "only the latest run of the tests counts"


def test_a_log_with_no_good_run_or_no_log_is_a_problem(repo):
    (repo / "log.txt").write_text("[2026-12-12 08:21:00] failed: could not reach GitHub\n")
    assert "no run that ended well" in causes(repo)[0]
    (repo / "log.txt").unlink()
    assert "no run that ended well" in causes(repo)[0]


@pytest.mark.parametrize("line", ["ok: nothing to publish", "ok: downloads kept and pushed: abc1234; origin/main holds them",
                                  "published and pushed: abc1234; origin/main holds it"])
def test_every_way_a_run_can_end_well_counts(repo, line):
    (repo / "log.txt").write_text(f"[2026-12-12 08:21:00] {line}\n[2026-12-12 08:21:02] run finished after 2 s\n")
    assert causes(repo) == []


@pytest.mark.parametrize("line", ["published: 7,038 and 47,610 rows; 0 earlier figures revised or removed (0 removed)",
                                  "waiting: the postcode prices are not there yet; nothing published yet",
                                  "no change: no publisher has released anything new"])
def test_what_the_pipeline_says_before_the_tests_and_the_push_does_not_count(repo, line):
    """Only the job's own closing line does: the tests can still fail after these (audit of 16 Dec 2026)."""
    (repo / "log.txt").write_text(f"[2026-12-12 08:21:00] {line}\n[2026-12-12 08:21:02] run finished after 2 s\n")
    assert "no run that ended well" in causes(repo)[0]


def test_a_source_that_has_stopped_releasing_is_named(repo):
    found = causes(repo, dt.datetime(2027, 6, 1, 12, 0))
    assert any(c.startswith("PRIS01 has released nothing for") for c in found)
    assert len([c for c in found if "has released nothing" in c]) == len(checks.overdue(
        json.loads((repo / "data/gold/sources.json").read_text()), dt.date(2027, 6, 1)))


def test_a_manual_source_older_than_its_rhythm_is_named(repo):
    source = repo / "data/reference/distances_source.json"
    record = json.loads(source.read_text())
    record["extract_timestamp"] = "2025-01-02T10:00:00Z"
    source.write_text(json.dumps(record))
    found = causes(repo)
    assert len(found) == 1 and found[0].startswith("OpenStreetMap extract is ") and "readme" in found[0]
    overture = repo / "data/reference/overture_source.json"
    overture.write_text(json.dumps({**json.loads(overture.read_text()), "release": "2025-06-18.0"}))
    outlook = repo / "data/reference/outlook_source.json"
    outlook.write_text(json.dumps({**json.loads(outlook.read_text()), "retrieved": "2025-06-18"}))
    assert sorted(c.split(" is ")[0] for c in causes(repo)) == [
        "DMI Climate Atlas", "OpenStreetMap extract", "Overture Maps release"]


def test_the_rules_that_run_out_with_the_year_are_named(repo):
    found = causes(repo, dt.datetime(2028, 1, 3, 12, 0))
    assert any("rules.py cover up to" in c for c in found)


def test_every_manual_source_has_its_file_field_and_a_rhythm_that_has_a_patience():
    for name, (file, field, rhythm) in checks.MANUAL.items():
        record = json.loads((REFERENCE / file).read_text(encoding="utf-8"))
        assert dt.date.fromisoformat(record[field][:10]), name
        assert rhythm in checks.PATIENCE
    assert checks.manual_overdue(REFERENCE, dt.date(2026, 12, 12)) == []


def test_the_command_exits_with_an_error_and_names_the_cause(repo, capsys):
    (repo / "log.txt").write_text("[2020-01-01 08:21:00] ok: nothing to publish\n")
    code = health_check.main(["--data-root", str(repo), "--log", str(repo / "log.txt")])
    assert code == 1 and capsys.readouterr().out.startswith("problem: the last refresh that ended well")


def test_a_cause_is_notified_once_a_day(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(health_check.subprocess, "run", lambda *a, **k: sent.append(a[0][-1]))
    seen = tmp_path / "seen.txt"
    day = dt.date(2026, 12, 12)
    assert health_check.notify_once("PRIS01 has released nothing for 90 days", day, seen)
    assert not health_check.notify_once("PRIS01 has released nothing for 90 days", day, seen)
    assert health_check.notify_once("another cause", day, seen)
    assert health_check.notify_once("PRIS01 has released nothing for 90 days", day + dt.timedelta(days=1), seen)
    assert len(sent) == 3 and "PRIS01" in sent[0]


def job_function(name):
    script = (REPO / "scripts/refresh_job.sh").read_text(encoding="utf-8")
    return re.search(rf"^{name}\(\) \{{.*?^\}}|^{name}\(\) \{{[^\n]*\}}$", script, re.S | re.M)[0]


def test_the_job_sends_a_cause_once_a_day_and_says_what_failed(tmp_path):
    log = tmp_path / "log.txt"
    log.write_text('[2026-12-12 08:20:01] fetching 3 of 65 files\n'
                   '[2026-12-12 08:20:09] failed: refused, "history" ends in 2026, raise HISTORY_LAST\n')
    shell = f"""
LOG='{log}'; SEEN='{tmp_path}/seen.txt'
osascript() {{ echo "$2" >> '{tmp_path}/sent.txt'; }}
{job_function("notify")}
{job_function("notify_once")}
{job_function("last_line")}
cause="The refresh failed, the published data are unchanged: $(last_line)"
notify_once "$cause"; notify_once "$cause"; notify_once "$cause"
notify_once "another cause"
"""
    subprocess.run(["bash", "-c", shell], check=True, capture_output=True)
    sent = (tmp_path / "sent.txt").read_text().splitlines()
    assert len(sent) == 2, sent
    assert "refused, history ends in 2026, raise HISTORY_LAST" in sent[0]
    assert "08:20" not in sent[0], "the time of the log line is not part of the cause"


def test_the_job_logs_its_test_time_and_allows_enough_of_it():
    script = (REPO / "scripts/refresh_job.sh").read_text(encoding="utf-8")
    assert "TEST_LIMIT=1500" in script and "tests: exit" in script
    assert "limit 600 uv run pytest" not in script


def test_the_warning_about_slow_tests_uses_the_job_s_own_limit():
    script = (REPO / "scripts/refresh_job.sh").read_text(encoding="utf-8")
    limit = int(re.search(r"TEST_LIMIT=(\d+)", script)[1])
    assert checks.TEST_SECONDS_WARN == limit * 3 // 5


def test_the_job_checks_that_origin_holds_what_it_pushed():
    script = (REPO / "scripts/refresh_job.sh").read_text(encoding="utf-8")
    assert "git ls-remote origin refs/heads/main" in script
    assert script.index("git push") < script.index("git ls-remote") < script.index("published and pushed")


def test_the_second_job_is_installed_by_the_script_but_never_loaded_here():
    script = (REPO / "scripts/install_schedule.sh").read_text(encoding="utf-8")
    assert "com.kwametutu.housing-health" in script and "health_check.py --notify" in script
    assert subprocess.run(["bash", "-n", str(REPO / "scripts/install_schedule.sh")]).returncode == 0
    assert subprocess.run(["bash", "-n", str(REPO / "scripts/refresh_job.sh")]).returncode == 0


# --- W-3: the run says when it began, ended and how much it built ---------------------------

def test_the_run_log_has_a_start_an_end_a_duration_and_rows_per_table(tmp_path, capsys):
    shutil.copytree(REPO / "data", tmp_path / "data")
    assert pipeline.main(["--offline", "--data", str(tmp_path / "data")]) == 0
    out = capsys.readouterr().out
    assert re.search(r"started \(limit 20 minutes\)", out)
    assert re.search(r"rows: .*fact_housing_prices [\d,]+, fact_square_metre_prices [\d,]+", out)
    assert re.search(r"finished after \d+ s", out)
    assert out.rstrip().splitlines()[-1].split("] ", 1)[1].startswith("published")


# --- audit of 16 December 2026: the cause is the last line, and a run ends well only when the job says so ---

def test_a_refusal_ends_the_log_with_its_cause_and_the_job_sends_exactly_that(tmp_path, capsys, monkeypatch):
    """The notification once said 'finished after 2 s': the real pipeline wrote that line last."""
    def refuse(*args, **kwargs):
        raise checks.Refused("half the rows are missing")
    monkeypatch.setattr(pipeline, "run", refuse)
    assert pipeline.main(["--offline", "--data", str(tmp_path)]) == 1
    log = tmp_path / "log.txt"
    log.write_text(capsys.readouterr().out)
    shell = f"""
LOG='{log}'
{job_function("last_line")}
last_line
"""
    sent = subprocess.run(["bash", "-c", shell], capture_output=True, text=True).stdout.strip()
    assert sent == "failed: refused, half the rows are missing"


def test_a_crash_ends_the_log_with_its_cause_too(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(pipeline, "run", lambda *a, **k: 1 / 0)
    assert pipeline.main(["--offline", "--data", str(tmp_path)]) == 1
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.endswith("failed: ZeroDivisionError: division by zero")


@pytest.mark.parametrize("run", [lambda *a, **k: "published", lambda *a, **k: 1 / 0])
def test_a_run_leaves_no_alarm_handler_behind(tmp_path, monkeypatch, run):
    """Left installed, it answered the job's own time limit inside whichever test was running, so a
    suite that was only slow (1,527 s of 1,500 s, 19 December 2026) read as data failing a test."""
    monkeypatch.setattr(pipeline, "run", run)
    # A known handler to start from: an earlier test's leftover would otherwise pass as "unchanged".
    before = signal.signal(signal.SIGALRM, signal.SIG_DFL)
    try:
        pipeline.main(["--offline", "--data", str(tmp_path)])
        assert signal.getsignal(signal.SIGALRM) == signal.SIG_DFL
    finally:
        signal.signal(signal.SIGALRM, before)


def test_the_job_runs_the_suite_the_way_the_pre_push_hook_does():
    """In one process it took up to 25 minutes on a busy Mac; on four workers, a few."""
    hook = (REPO / ".githooks/pre-push").read_text(encoding="utf-8")
    command = re.search(r"^exec (uv run .*pytest .*)$", hook, re.M).group(1)
    assert command in (REPO / "scripts/refresh_job.sh").read_text(encoding="utf-8")


def test_a_published_line_followed_by_failing_tests_is_not_a_run_that_ended_well():
    log = ("[2026-12-16 08:20:01] run started\n[2026-12-16 08:21:00] published: 10 and 20 rows; 0 earlier figures revised\n"
           "[2026-12-16 08:25:00] tests: exit 1 after 280 s of the 1500 s allowed\n"
           "[2026-12-16 08:25:00] failed: the new data failed the tests and were not published\n")
    assert checks.last_success(log) is None
    assert checks.last_success(log + "[2026-12-16 12:20:09] ok: nothing to publish\n") == dt.datetime(2026, 12, 16, 12, 20, 9)
    assert checks.last_success("[2026-12-16 12:20:09] published and pushed: abc1234; origin/main holds it\n")


def test_one_unreadable_date_does_not_hide_the_other_checks(repo):
    (repo / "data/reference/distances_source.json").write_text(json.dumps({"extract_timestamp": ""}))
    found = causes(repo)
    assert any("cannot be read" in c for c in found)
    assert health_check.problems(repo, repo / "log.txt", NOW) == found


def test_a_missed_yearly_rebuild_of_the_map_layers_is_named(repo):
    """Planted fault (17 Dec 2026): the layers made from maps had no date and no watcher."""
    source = repo / "data/reference/environment_source.json"
    record = json.loads(source.read_text())
    assert causes(repo) == []  # as published, nothing is late
    for layer in record["layers"].values():
        layer["built"] = "2025-01-02"
    record["built"] = "2025-01-02"
    source.write_text(json.dumps(record))
    found = causes(repo)
    assert len(found) == 1 and found[0].startswith("Environment layers is ")
    assert "by hand" in found[0] and "Upkeep once a year" in found[0]


def test_one_layer_left_out_of_a_rebuild_is_what_makes_the_source_late(repo):
    source = repo / "data/reference/environment_source.json"
    record = json.loads(source.read_text())
    record["layers"]["no2"]["built"] = "2025-01-02"
    record["built"] = "2025-01-02"  # what environment.update_source would have written
    source.write_text(json.dumps(record))
    assert any(c.startswith("Environment layers is ") for c in causes(repo))


# --- a Finans Danmark table that offers no file is held at its last copy -------------------


class NoFileForOneTable(Fake):
    """Finans Danmark answers for every table but BM021, as on 17 December 2026 (HTTP 429, then no file)."""

    def releases(self):
        found = super().releases()
        found["finans_danmark_tables"] = {**found["finans_danmark_tables"], "BM021": None}
        return found


def test_a_finans_danmark_table_that_offers_no_file_keeps_its_last_copy_and_the_run_goes_on(held):  # noqa: F811
    source = NoFileForOneTable(stamp=LATER)
    assert not pipeline.run(held, source).startswith("failed")
    asked = {name for names in source.asked for name in names}
    assert any(name.startswith("bm011_") for name in asked), "the other tables still refresh"
    assert not any(name.startswith("bm021_") for name in asked), "the missing table is not asked for again"
    published = pd.read_json(held / "gold" / "sources.json", typ="series")["finans_danmark_tables"]
    assert published["BM021"] == "2026-09-18" and published["BM011"] == LATER[:10]


def test_the_publishers_hold_a_table_whose_file_was_not_offered_and_say_so(monkeypatch, capsys):
    monkeypatch.setattr(extract, "_updated", lambda table: "2026-11-30T08:00:00")
    monkeypatch.setattr(extract, "_power", lambda: "")
    monkeypatch.setattr(extract, "power_month", lambda text: "2026-11")
    monkeypatch.setattr(market, "released", lambda text: "2026-09-18")

    def offered(table, category, areas):
        if table == "BM021":
            raise RuntimeError("BM021: Finans Danmark offered no file")
        return "px"

    monkeypatch.setattr(extract, "_px", offered)
    found = extract.Publishers().releases()
    assert found["finans_danmark_tables"]["BM021"] is None
    assert found["finans_danmark_tables"]["BM011"] == "2026-09-18" and found["finans_danmark_released"] == "2026-09-18"
    said = capsys.readouterr().out
    assert "warning:" in said and "BM021" in said and "kept" in said

    monkeypatch.setattr(extract, "_px", lambda *a: (_ for _ in ()).throw(RuntimeError("no file at all")))
    with pytest.raises(RuntimeError):  # nothing known about any table: there is no copy to hold
        extract.Publishers().releases()


def test_a_held_table_that_stays_silent_is_reported_late_on_its_own():
    import datetime as dt
    found = checks.overdue({"finans_danmark_released": "2027-03-01",
                            "finans_danmark_tables": {"BM010": "2027-03-01", "BM021": "2026-09-18"}},
                           dt.date(2027, 3, 2))
    assert ("BM021", 165) in found and not any(name == "BM010" for name, _ in found)


def test_the_push_is_given_as_long_as_the_tests():
    """The push runs the whole suite again (the pre-push hook): 361 to 527 s on 19 December 2026,
    too close to the 600 s it was allowed."""
    script = (REPO / "scripts/refresh_job.sh").read_text(encoding="utf-8")
    assert re.findall(r"limit (\S+) git push", script) == ["$TEST_LIMIT", "$TEST_LIMIT"]


def test_passing_tests_leave_no_copy_of_the_data_behind(pytestconfig):
    """About 3 GB a run stayed in the temp folder, 18.7 GB by 19 December 2026."""
    assert pytestconfig.getini("tmp_path_retention_policy") == "failed"
